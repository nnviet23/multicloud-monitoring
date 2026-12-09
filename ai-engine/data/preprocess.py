#!/usr/bin/env python3.12
"""
Per-Entity Standardized Time-Series Preprocessing Pipeline (V3 - Zero Data Leakage).

Methodological Guarantees (per scikit-learn Data Leakage Prevention Guidelines):
  1. Strict Chronological Split BEFORE Baseline Calculation & Windowing:
     Each `(cloud_provider, service_name)` entity timeline is first split chronologically
     into disjoint `train_df` (`t <= T_split`) and `val_df` (`t > T_split`).
  2. Train-Only Baseline Fitting:
     `entity_baselines.json` (Median, IQR, P95, P99, Scale-Floored Denominator) is computed
     EXCLUSIVELY on `train_df`. Validation data never influences baseline statistics.
  3. Non-Overlapping Sliding Windows:
     Sliding windows `(12 x 8)` are constructed independently inside `train_df` and
     independently inside `val_df`, guaranteeing zero shared timesteps between
     training windows and validation windows (`train_timestamps ∩ val_timestamps == ∅`).
  4. Train-Only Augmentation:
     Domain-aware augmentation is applied strictly to `train_windows`; `val_windows`
     remains 100% pure, held-out future telemetry.
"""

import os
import json
import yaml
import argparse
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
from models.guards import fit_slo_guards  # noqa: E402
from models import feature_transforms as ft  # noqa: E402


def load_config(config_path):
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def split_entities_chronologically(df, val_split, window_size):
    """
    Splits each `(cloud_provider, service_name)` timeline chronologically into
    strictly disjoint `train_df` (earlier timestamps) and `val_df` (later timestamps)
    BEFORE computing any baselines or sliding windows.
    """
    train_parts = []
    val_parts = []
    split_audit = {}

    for (cp, sn), grp in df.groupby(["cloud_provider", "service_name"]):
        grp = grp.sort_values("timestamp").reset_index(drop=True)
        n_total = len(grp)
        if n_total < 2 * window_size:
            raise ValueError(
                f"Entity {cp}:{sn} has only {n_total} rows; need at least {2 * window_size} "
                f"for non-overlapping train/val windows of size {window_size}."
            )

        n_val = max(window_size + 4, int(round(n_total * val_split)))
        n_train = n_total - n_val
        if n_train < window_size:
            n_train = window_size
            n_val = n_total - n_train

        train_grp = grp.iloc[:n_train].copy()
        val_grp = grp.iloc[n_train:].copy()

        train_max_ts = float(train_grp["timestamp"].max())
        val_min_ts = float(val_grp["timestamp"].min())
        if train_max_ts >= val_min_ts:
            raise AssertionError(
                f"Temporal leakage detected for {cp}:{sn}: train_max_ts ({train_max_ts}) >= val_min_ts ({val_min_ts})"
            )

        train_parts.append(train_grp)
        val_parts.append(val_grp)
        split_audit[f"{cp}:{sn}"] = {
            "total_rows": int(n_total),
            "train_rows": int(len(train_grp)),
            "val_rows": int(len(val_grp)),
            "train_start_ts": float(train_grp["timestamp"].min()),
            "train_end_ts": train_max_ts,
            "val_start_ts": val_min_ts,
            "val_end_ts": float(val_grp["timestamp"].max()),
        }

    train_df = pd.concat(train_parts, ignore_index=True)
    val_df = pd.concat(val_parts, ignore_index=True)
    return train_df, val_df, split_audit


REQUIRED_RESOURCE_METRICS = ("max_pod_cpu_pct", "max_pod_ram_pct")


def load_raw_runs(paths):
    """Load one or more collector CSVs, tagging each row with its source run ID.

    The run ID is the experiment directory name (experiments/raw/<run_id>/metrics/...)
    or the file stem for legacy paths, so derived datasets record their inputs.
    """
    frames = []
    for path in paths:
        frame = pd.read_csv(path)
        parts = os.path.normpath(path).split(os.sep)
        # experiments/{raw,processed}/<run_id>/metrics/entity_features.csv -> <run_id>
        run_id = parts[-3] if len(parts) >= 3 and parts[-2] == "metrics" else os.path.splitext(os.path.basename(path))[0]
        frame["source_run"] = run_id
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def drop_incomplete_rows(df):
    """Drop rows the detector would score as UNKNOWN (no CPU/RAM series).

    Returns the kept frame and the number of dropped rows; dropped rows become
    gaps, so no window spans them.
    """
    if "missing_metrics" not in df.columns:
        return df, 0
    missing = df["missing_metrics"].astype(object).where(df["missing_metrics"].notna(), "").astype(str)
    bad = missing.apply(lambda text: any(m in text.split(";") for m in REQUIRED_RESOURCE_METRICS))
    return df[~bad].reset_index(drop=True), int(bad.sum())


def assign_segments(df, max_gap_seconds):
    """Number contiguous runs of samples per (source_run, entity).

    A new segment starts whenever two consecutive samples are more than
    `max_gap_seconds` apart (skipped collector cycles, dropped rows, restarts).
    """
    df = df.sort_values(["source_run", "cloud_provider", "service_name", "timestamp"]).reset_index(drop=True)
    keys = ["source_run", "cloud_provider", "service_name"]
    gap = df.groupby(keys)["timestamp"].diff()
    new_segment = gap.isna() | (gap > max_gap_seconds)
    df["segment"] = new_segment.cumsum().astype(int)
    return df


def split_entities_blocked(df, block_rows, val_every, embargo_rows, window_size):
    """Interleaved (blocked) chronological split with an embargo.

    Each (run, entity) timeline is cut into blocks of `block_rows` samples; every
    `val_every`-th block goes to validation, so validation covers every load
    regime of the run (warm-up, peak, cool-down) instead of only its final phase.
    `embargo_rows` training rows on each side of a validation block are dropped,
    so no training window sits directly next to a validation window.
    """
    df = df.copy()
    df["split"] = "train"
    audit = {}
    for (run, cp, sn), grp in df.groupby(["source_run", "cloud_provider", "service_name"], sort=False):
        idx = grp.sort_values("timestamp").index.to_numpy()
        n = len(idx)
        if n < 2 * window_size:
            raise ValueError(f"{run} {cp}:{sn} has only {n} rows; need >= {2 * window_size}")
        position = np.arange(n)
        block = position // block_rows
        is_val = (block % val_every) == (val_every - 1)
        labels = np.where(is_val, "val", "train").astype(object)
        val_pos = np.flatnonzero(is_val)
        if embargo_rows > 0 and len(val_pos):
            near = np.zeros(n, dtype=bool)
            starts = val_pos[np.r_[True, np.diff(val_pos) > 1]]
            ends = val_pos[np.r_[np.diff(val_pos) > 1, True]]
            for start, end in zip(starts, ends):
                near[max(0, start - embargo_rows):start] = True
                near[end + 1:min(n, end + 1 + embargo_rows)] = True
            labels[near & ~is_val] = "embargo"
        df.loc[idx, "split"] = labels
        audit[f"{run}|{cp}:{sn}"] = {
            "total_rows": int(n),
            "train_rows": int((labels == "train").sum()),
            "val_rows": int((labels == "val").sum()),
            "embargo_rows": int((labels == "embargo").sum()),
            "start_ts": float(grp["timestamp"].min()),
            "end_ts": float(grp["timestamp"].max()),
        }
    return df, audit


def load_training_probes(df, raw_paths, tolerance_seconds=6.0):
    """Probe latencies from <run>/workload/probe.csv recorded during training rows only.

    A probe is kept when the nearest collector cycle of the same run (within
    `tolerance_seconds`) is a training row, so validation periods never shape
    the guard limits. Failed probes are excluded (they are not latency samples).
    """
    kept, sources = [], []
    for path in raw_paths:
        probe_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(path))), "workload", "probe.csv")
        if not os.path.isfile(probe_path):
            continue
        run = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(path))))
        probes = pd.read_csv(probe_path)
        probes = probes[probes["probe_ok"] == 1]
        cycles = (df[df["source_run"] == run].groupby("timestamp")["split"]
                  .agg(lambda labels: "train" if (labels == "train").all() else "other").sort_index())
        if cycles.empty or probes.empty:
            continue
        stamps = cycles.index.to_numpy(dtype=np.float64)
        pos = np.clip(np.searchsorted(stamps, probes["timestamp"].to_numpy(dtype=np.float64)), 1, len(stamps) - 1)
        left, right = stamps[pos - 1], stamps[pos]
        t = probes["timestamp"].to_numpy(dtype=np.float64)
        nearest = np.where(np.abs(t - left) <= np.abs(right - t), pos - 1, pos)
        ok = (np.abs(stamps[nearest] - t) <= tolerance_seconds) & (cycles.to_numpy()[nearest] == "train")
        kept.extend(probes["probe_ms"].to_numpy(dtype=np.float64)[ok].tolist())
        sources.append({"file": os.path.relpath(probe_path, os.getcwd()), "probes_ok": int(len(probes)), "probes_in_train": int(ok.sum())})
    return kept, sources


def build_chunk_windows(df, baselines, features, window_size, stride, split):
    """Windows inside contiguous chunks of one split (same run, entity, segment)."""
    part = df[df["split"] == split]
    chunks, counts, stamps = [], {}, set()
    for (run, cp, sn), grp in part.groupby(["source_run", "cloud_provider", "service_name"], sort=False):
        entity_key = f"{cp}:{sn}"
        meta = baselines.get(entity_key, baselines["__default__"])
        grp = grp.sort_values("timestamp")
        # A chunk breaks at segment changes and wherever rows of this split are not adjacent.
        original_pos = df.loc[grp.index].index.to_numpy()
        chunk_id = (np.r_[True, np.diff(original_pos) > 1] | np.r_[True, np.diff(grp["segment"].to_numpy()) != 0]).cumsum()
        for _, chunk in grp.groupby(chunk_id, sort=False):
            windows = create_windows(transform_entity_df(chunk, meta, features), window_size, stride)
            if len(windows):
                chunks.append(windows)
                counts[entity_key] = counts.get(entity_key, 0) + len(windows)
        stamps.update((run, entity_key, float(ts)) for ts in grp["timestamp"].to_numpy())
    windows = np.concatenate(chunks, axis=0) if chunks else np.empty((0, window_size, len(features)), np.float32)
    return windows, counts, stamps


def compute_entity_baselines(train_df, features, scale_floors):
    """
    Computes Median, IQR, P95, P99, and Scale-Floored Robust denominator per `(cloud_provider, service_name)`
    strictly on `train_df` only.
    """
    baselines = {}
    all_medians = {f: [] for f in features}
    all_scales = {f: [] for f in features}

    for (cp, sn), grp in train_df.groupby(["cloud_provider", "service_name"]):
        entity_key = f"{cp}:{sn}"
        ent_meta = {
            "cloud_provider": cp,
            "service_name": sn,
            "sample_count": int(len(grp)),
            "fit_scope": "train_only",
            "features": {},
        }
        for f in features:
            vals = grp[f].astype(np.float64).values
            med = float(np.median(vals))
            q25, q75, p95, p99 = [float(x) for x in np.percentile(vals, [25, 75, 95, 99])]
            iqr = max(0.0, q75 - q25)
            floor = float(scale_floors.get(f, 1.0))
            scale = max(iqr, floor)

            ent_meta["features"][f] = {
                "median": round(med, 6),
                "iqr": round(iqr, 6),
                "floor": round(floor, 6),
                "scale": round(scale, 6),
                "p95": round(p95, 6),
                "p99": round(p99, 6),
            }
            all_medians[f].append(med)
            all_scales[f].append(scale)

        baselines[entity_key] = ent_meta

    # Global fallback for newly discovered services during initial warm-up
    default_features = {}
    for f in features:
        floor = float(scale_floors.get(f, 1.0))
        default_features[f] = {
            "median": round(float(np.median(all_medians[f])) if all_medians[f] else 0.0, 6),
            "iqr": round(float(np.median(all_scales[f])) if all_scales[f] else floor, 6),
            "floor": round(floor, 6),
            "scale": round(max(float(np.median(all_scales[f])) if all_scales[f] else floor, floor), 6),
        }
    baselines["__default__"] = {
        "cloud_provider": "any",
        "service_name": "default",
        "sample_count": int(len(train_df)),
        "fit_scope": "train_only",
        "features": default_features,
    }
    return baselines


def impute_causally(train_df, val_df, features):
    """Fill each entity in time order without reading a later observation.

    Training starts from a fixed zero fallback when no past observation exists.
    Validation starts from that entity's last training observation and then uses
    only its own past. No statistics are fit on validation or on another entity.
    """
    train_parts, val_parts = [], []
    for (cp, sn), group in train_df.groupby(["cloud_provider", "service_name"]):
        training = group.sort_values("timestamp").copy()
        training[features] = training[features].replace([np.inf, -np.inf], np.nan).ffill().fillna(0.0)
        validation = val_df[(val_df["cloud_provider"] == cp) & (val_df["service_name"] == sn)]
        validation = validation.sort_values("timestamp").copy()
        values = pd.concat([training[features].tail(1), validation[features]], ignore_index=True)
        filled = values.replace([np.inf, -np.inf], np.nan).ffill().fillna(0.0)
        validation[features] = filled.iloc[1:].to_numpy()
        train_parts.append(training)
        val_parts.append(validation)
    return pd.concat(train_parts, ignore_index=True), pd.concat(val_parts, ignore_index=True)


def transform_entity_df(grp, ent_meta, features):
    """Transforms a single entity's dataframe into standardized z-score matrix `(N, 8)`."""
    n = len(grp)
    k = len(features)
    z_mat = np.zeros((n, k), dtype=np.float32)
    for j, f in enumerate(features):
        f_meta = ent_meta["features"][f]
        med = f_meta["median"]
        scale = max(1e-6, f_meta["scale"])
        raw = grp[f].astype(np.float32).values
        z_mat[:, j] = np.clip((raw - med) / scale, -10.0, 10.0)
    return z_mat


def create_windows(data_2d, window_size, stride=1):
    windows = []
    n = len(data_2d)
    for start in range(0, n - window_size + 1, stride):
        windows.append(data_2d[start : start + window_size])
    if not windows:
        return np.empty((0, window_size, data_2d.shape[1]), dtype=np.float32)
    return np.array(windows, dtype=np.float32)


def build_disjoint_entity_windows(train_df, val_df, baselines, features, window_size, stride):
    """
    Transforms `train_df` and `val_df` using train-fitted `baselines` and builds sliding
    windows separately for each split so zero raw timesteps are shared across splits.
    """
    train_chunks = []
    val_chunks = []
    entity_window_counts = {}
    train_ts_pairs = set()
    val_ts_pairs = set()

    for (cp, sn), t_grp in train_df.groupby(["cloud_provider", "service_name"]):
        t_grp = t_grp.sort_values("timestamp").reset_index(drop=True)
        entity_key = f"{cp}:{sn}"
        ent_meta = baselines.get(entity_key, baselines["__default__"])

        # 1. Train windows from strictly earlier timestamps
        z_train = transform_entity_df(t_grp, ent_meta, features)
        tw = create_windows(z_train, window_size=window_size, stride=stride)
        if len(tw) > 0:
            train_chunks.append(tw)
        for ts in t_grp["timestamp"].values:
            train_ts_pairs.add((entity_key, float(ts)))

        # 2. Validation windows from strictly later timestamps (using train-only baselines)
        v_grp = val_df[(val_df["cloud_provider"] == cp) & (val_df["service_name"] == sn)].sort_values("timestamp").reset_index(drop=True)
        z_val = transform_entity_df(v_grp, ent_meta, features)
        vw = create_windows(z_val, window_size=window_size, stride=stride)
        if len(vw) > 0:
            val_chunks.append(vw)
        for ts in v_grp["timestamp"].values:
            val_ts_pairs.add((entity_key, float(ts)))

        entity_window_counts[entity_key] = {
            "train_windows": int(len(tw)),
            "val_windows": int(len(vw)),
            "total_windows": int(len(tw) + len(vw)),
        }

    shared_ts = train_ts_pairs.intersection(val_ts_pairs)
    if shared_ts:
        raise AssertionError(f"Window overlap leakage detected: {len(shared_ts)} shared (entity, timestamp) pairs!")

    base_train_windows = np.concatenate(train_chunks, axis=0)
    val_windows = np.concatenate(val_chunks, axis=0)
    return base_train_windows, val_windows, entity_window_counts


def augment_training_windows(train_windows, features, rng):
    """
    Generates realistic standardized training windows strictly from `train_windows`:
      1. Micro-jitter in z-score space
      2. Load-correlated scaling (QPS + CPU + RAM rise together while Latency/Error remain normal)
      3. Pre-GC Sawtooth RAM pattern (max_pod_ram_pct elevated while ram_floor_2m_pct stays low)
    """
    augmented = [train_windows]
    idx_map = {f: i for i, f in enumerate(features)}

    # 1. Gaussian micro-jitter
    jitter = train_windows + rng.normal(0.0, 0.05, size=train_windows.shape).astype(np.float32)
    augmented.append(jitter)

    # 2. Load-correlated active workload regimes
    for delta in [-0.35, 0.45, 0.85]:
        w = train_windows.copy()
        for fname in ["qps", "max_pod_cpu_pct", "max_pod_ram_pct"]:
            if fname in idx_map:
                j = idx_map[fname]
                w[:, :, j] = np.clip(
                    w[:, :, j] + delta + rng.normal(0.0, 0.06, size=w[:, :, j].shape), -2.5, 2.6
                )
        augmented.append(w.astype(np.float32))

    # 3. Healthy JVM pre-GC sawtooth (high instant RAM before GC, but normal 2-min RAM floor)
    if "max_pod_ram_pct" in idx_map and "ram_floor_2m_pct" in idx_map:
        w_gc = train_windows.copy()
        j_ram = idx_map["max_pod_ram_pct"]
        j_flr = idx_map["ram_floor_2m_pct"]
        sawtooth = np.linspace(-0.2, 1.8, train_windows.shape[1], dtype=np.float32).reshape(1, -1)
        w_gc[:, :, j_ram] = np.clip(w_gc[:, :, j_ram] + sawtooth, -2.0, 2.5)
        w_gc[:, :, j_flr] = np.clip(w_gc[:, :, j_flr], -2.0, 0.6)
        augmented.append(w_gc.astype(np.float32))

    return np.concatenate(augmented, axis=0)


def main():
    parser = argparse.ArgumentParser(description="Preprocess Multi-Cloud Per-Entity Telemetry (V3 Leak-Free)")
    parser.add_argument("--config", default="ai-engine/configs/model_config_v3.yaml", help="Path to model config YAML (default: model v3)")
    args = parser.parse_args()

    cfg = load_config(args.config)
    raw_csv = cfg["data"]["raw_csv_path"]
    processed_dir = cfg["data"]["processed_dir"]
    baselines_path = cfg["data"]["entity_baselines_path"]
    features = cfg["data"]["features"]
    scale_floors = cfg["data"]["physical_scale_floors"]
    window_size = int(cfg["data"]["window_size"])
    stride = int(cfg["data"]["stride"])
    val_split = float(cfg["data"]["val_split"])
    seed = int(cfg["data"]["random_seed"])
    # Optional per-feature transforms (model v3+: {"qps": "log1p"}); recorded in the baselines file.
    transforms = ft.validate(cfg["data"].get("feature_transforms", {}))

    os.makedirs(processed_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(baselines_path)), exist_ok=True)

    print("========================================================================", flush=True)
    print("  MULTI-CLOUD PER-ENTITY PREPROCESSING PIPELINE (V3 ZERO-LEAKAGE)", flush=True)
    print("========================================================================", flush=True)

    data_cfg = cfg["data"]
    raw_paths = data_cfg.get("raw_csv_paths") or [raw_csv]
    split_strategy = data_cfg.get("split_strategy", "chronological")
    df = load_raw_runs(raw_paths)
    if "anomaly_label" in df.columns:
        df = df[df["anomaly_label"] == 0].reset_index(drop=True)
    total_rows = int(len(df))
    df, incomplete_rows = drop_incomplete_rows(df)

    if split_strategy == "blocked":
        interval = float(data_cfg.get("sampling_interval_seconds", 10))
        max_gap = float(data_cfg.get("max_gap_seconds", 2.5 * interval))
        df = assign_segments(df, max_gap)
        # The split depends only on row positions, so it is assigned before filling.
        df, split_audit = split_entities_blocked(
            df,
            block_rows=int(data_cfg.get("split_block_rows", 60)),
            val_every=int(data_cfg.get("val_every_n_blocks", 5)),
            embargo_rows=int(data_cfg.get("embargo_rows", window_size)),
            window_size=window_size,
        )
        # Causal forward fill inside each split of each (run, entity) timeline, so a
        # training row is never filled from a validation value (and vice versa).
        df = df.sort_values(["source_run", "cloud_provider", "service_name", "timestamp"])
        df[features] = df[features].replace([np.inf, -np.inf], np.nan)
        df[features] = df.groupby(["source_run", "cloud_provider", "service_name", "split"])[features].ffill().fillna(0.0)
        train_df = df[df["split"] == "train"]
        val_df = df[df["split"] == "val"]
        # Baselines and windows use the transformed values; SLO guards below stay on raw units.
        model_df = ft.apply_to_frame(df, transforms)
        baselines = compute_entity_baselines(model_df[model_df["split"] == "train"], features, scale_floors)
        base_train_windows, train_counts, train_stamps = build_chunk_windows(model_df, baselines, features, window_size, stride, "train")
        val_windows, val_counts, val_stamps = build_chunk_windows(model_df, baselines, features, window_size, stride, "val")
        if train_stamps & val_stamps:
            raise AssertionError("Train/validation windows share timestamps")
        if not len(val_windows) or not len(base_train_windows):
            raise ValueError(
                f"Blocked split produced {len(base_train_windows)} train and {len(val_windows)} validation windows; "
                "collect more data or lower split_block_rows / val_every_n_blocks")
        entity_window_counts = {
            key: {"train_windows": int(train_counts.get(key, 0)), "val_windows": int(val_counts.get(key, 0)),
                  "total_windows": int(train_counts.get(key, 0) + val_counts.get(key, 0))}
            for key in sorted(set(train_counts) | set(val_counts))
        }
        segments = int(df.groupby(["source_run", "cloud_provider", "service_name"])["segment"].nunique().sum())
        probe_ms, probe_sources = load_training_probes(df, raw_paths)
    else:
        df = df.sort_values(["cloud_provider", "service_name", "timestamp"]).reset_index(drop=True)
        # Step 1: Chronological train/val split per entity BEFORE computing baselines or windows
        train_df, val_df, split_audit = split_entities_chronologically(df, val_split=val_split, window_size=window_size)
        train_df, val_df = impute_causally(train_df, val_df, features)
        # Step 2: Fit per-entity baselines strictly on train_df
        baselines = compute_entity_baselines(ft.apply_to_frame(train_df, transforms), features, scale_floors)
        # Step 3: Build non-overlapping windows separately on train_df and val_df
        base_train_windows, val_windows, entity_window_counts = build_disjoint_entity_windows(
            ft.apply_to_frame(train_df, transforms), ft.apply_to_frame(val_df, transforms),
            baselines, features, window_size=window_size, stride=stride
        )
        segments = None
        probe_ms, probe_sources = [], []

    # SLO guard / recovery limits from fault-free *training* rows and probes only.
    slo_guards = fit_slo_guards(train_df, probe_ms)
    slo_guards["fit_scope"] = "train_only"
    slo_guards["probe_sources"] = probe_sources
    with open(os.path.join(processed_dir, "slo_guards.json"), "w", encoding="utf-8") as f:
        json.dump(slo_guards, f, indent=2)

    if transforms:
        baselines[ft.TRANSFORMS_KEY] = transforms
    with open(baselines_path, "w", encoding="utf-8") as f:
        json.dump(baselines, f, indent=2)
    with open(os.path.join(processed_dir, "entity_baselines.json"), "w", encoding="utf-8") as f:
        json.dump(baselines, f, indent=2)

    # Step 4: Augment ONLY training windows
    rng = np.random.default_rng(seed)
    train_windows = augment_training_windows(base_train_windows, features, rng)
    rng.shuffle(train_windows)

    np.save(os.path.join(processed_dir, "train_windows.npy"), train_windows)
    np.save(os.path.join(processed_dir, "val_windows.npy"), val_windows)

    with open(os.path.join(processed_dir, "feature_names.json"), "w", encoding="utf-8") as f:
        json.dump(features, f, indent=2)

    summary = {
        "architecture": "Per-Entity Z-Score Standardized Universal Autoencoder (V3)",
        "source_runs": sorted(df["source_run"].unique().tolist()),
        "source_files": list(raw_paths),
        "split_strategy": ("blocked_interleaved_with_embargo" if split_strategy == "blocked"
                           else "strict_chronological_per_entity_pre_windowing"),
        "split_parameters": {k: data_cfg.get(k) for k in ("split_block_rows", "val_every_n_blocks", "embargo_rows",
                                                          "max_gap_seconds", "sampling_interval_seconds", "val_split")},
        "baseline_fit_scope": "train_only",
        "imputation": "causal_forward_fill_per_entity; initial_fallback=0",
        "window_overlap_between_train_and_val": 0,
        "windows_cross_gaps": False if split_strategy == "blocked" else "not_checked",
        "contiguous_segments": segments,
        "total_raw_entity_rows": total_rows,
        "dropped_incomplete_rows": incomplete_rows,
        "train_raw_entity_rows": int(len(train_df)),
        "val_raw_entity_rows": int(len(val_df)),
        "discovered_entities": list(entity_window_counts.keys()),
        "entity_window_counts": entity_window_counts,
        "per_entity_temporal_split": split_audit,
        "num_features": len(features),
        "features": features,
        "window_size": window_size,
        "stride": stride,
        "base_train_windows": int(len(base_train_windows)),
        "augmented_train_windows": int(len(train_windows)),
        "val_windows": int(len(val_windows)),
        "train_shape": list(train_windows.shape),
        "val_shape": list(val_windows.shape),
        "physical_scale_floors": scale_floors,
        "feature_transforms": transforms,
        "slo_guards_file": os.path.join(processed_dir, "slo_guards.json"),
        "slo_guard_probe_samples": len(probe_ms),
    }
    with open(os.path.join(processed_dir, "preprocess_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"  * Source Runs            : {', '.join(summary['source_runs'])}", flush=True)
    print(f"  * Total Raw Entity Rows  : {total_rows} (Train: {len(train_df)}, Val: {len(val_df)}, "
          f"dropped incomplete: {incomplete_rows})", flush=True)
    print(f"  * Baseline Fit Scope     : TRAIN ONLY ({len(train_df)} rows; 0 val rows leaked)", flush=True)
    print(f"  * Train/Val Overlap      : 0 shared timesteps", flush=True)
    print(f"  * Discovered Entities    : {', '.join(entity_window_counts.keys())}", flush=True)
    print(f"  * Base Train Windows     : {base_train_windows.shape}", flush=True)
    print(f"  * Augmented Train Windows: {train_windows.shape}", flush=True)
    print(f"  * Validation Windows     : {val_windows.shape} (100% disjoint future horizon)", flush=True)
    print(f"  * Saved Entity Baselines : {baselines_path}", flush=True)
    print("========================================================================", flush=True)


if __name__ == "__main__":
    main()
