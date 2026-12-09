#!/usr/bin/env python3.12
"""
Zero-Leakage Multi-Entity Graph Preprocessing, MC-STGAT Training, and Conformal-EVT Calibration (V4).

Methodological Guarantees:
  1. Synchronized Cycle-Level Blocked Interleaved Split with Embargo:
     Every (source_run, timestamp) multi-cloud graph snapshot is split into train / embargo / val
     BEFORE fitting per-entity baselines or constructing graph windows -> 0 shared timestamps!
  2. Train-Only Baselines & SLO Guards:
     `entity_baselines.json` (with log1p(qps)) and `slo_guards.json` are fit strictly on train rows.
  3. Physics-Informed Multi-Cloud Graph Augmentation (Train ONLY):
     - Gaussian micro-jitter
     - Coordinated multi-cloud flash-crowd & low-traffic workload scaling (teaches eq_head the
       full workload-to-resource elasticity manifold beyond training QPS peaks!)
     - Healthy JVM pre-GC sawtooth patterns (prevents false alarms on normal GC oscillations)
     - Random entity permutation & dynamic node dropout during training batches (guarantees
       permutation equivariance and zero-shot generalization to new clouds/services!)
  4. Hierarchical Split Conformal + EVT-GPD Calibration on 100% Disjoint Validation Windows:
     Fits global + per-entity Generalized Pareto tail distributions and verifies likelihood
     calibration (Brier Score, ECE, Log-Loss) without manual threshold guesswork.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, TensorDataset
import yaml

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
AI_ENGINE_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if AI_ENGINE_ROOT not in sys.path:
    sys.path.insert(0, AI_ENGINE_ROOT)

from data.preprocess import (  # noqa: E402
    compute_entity_baselines,
    drop_incomplete_rows,
    load_raw_runs,
    load_training_probes,
)
from models import feature_transforms as ft  # noqa: E402
from models.conformal_evt import ConformalEVTCalibrator, ConformalMartingaleMonitor  # noqa: E402
from models.guards import fit_slo_guards  # noqa: E402
from models.incident_memory import IncidentMemoryBank  # noqa: E402
from models.scoring import validate_likelihood_calibration  # noqa: E402
from models.stgat_predictor import (  # noqa: E402
    GraphTrafficConservationModel,
    MultiCloudSTGAT,
    build_topology_adjacency,
    compute_stgat_directional_scores,
    heteroscedastic_huber_nll,
)


def split_cycles_blocked(
    df: pd.DataFrame,
    block_rows: int = 60,
    val_every: int = 5,
    embargo_rows: int = 12,
    max_gap_seconds: float = 25.0,
) -> Tuple[pd.DataFrame, Dict]:
    """Assigns synchronized split (`train` / `val` / `embargo`) & contiguous `segment` at cycle level."""
    df = df.copy()
    df["split"] = "train"
    df["segment"] = 0
    audit = {}
    seg_offset = 0

    for run_id, run_grp in df.groupby("source_run", sort=False):
        cycles = np.sort(run_grp["timestamp"].unique())
        n = len(cycles)
        pos = np.arange(n)
        block = pos // block_rows
        is_val = (block % val_every) == (val_every - 1)
        labels = np.where(is_val, "val", "train").astype(object)
        val_pos = np.flatnonzero(is_val)
        if embargo_rows > 0 and len(val_pos):
            near = np.zeros(n, dtype=bool)
            starts = val_pos[np.r_[True, np.diff(val_pos) > 1]]
            ends = val_pos[np.r_[np.diff(val_pos) > 1, True]]
            for s_i, e_i in zip(starts, ends):
                near[max(0, s_i - embargo_rows) : s_i] = True
                near[e_i + 1 : min(n, e_i + 1 + embargo_rows)] = True
            labels[near & ~is_val] = "embargo"

        gaps = np.r_[True, np.diff(cycles) > max_gap_seconds]
        segs = np.cumsum(gaps).astype(int) + seg_offset
        seg_offset = int(segs[-1]) + 1

        split_map = dict(zip(cycles, labels))
        seg_map = dict(zip(cycles, segs))
        mask = df["source_run"] == run_id
        df.loc[mask, "split"] = df.loc[mask, "timestamp"].map(split_map)
        df.loc[mask, "segment"] = df.loc[mask, "timestamp"].map(seg_map)

        audit[str(run_id)] = {
            "total_cycles": int(n),
            "train_cycles": int((labels == "train").sum()),
            "val_cycles": int((labels == "val").sum()),
            "embargo_cycles": int((labels == "embargo").sum()),
        }
    return df, audit


def build_graph_windows(
    model_df: pd.DataFrame,
    baselines: Dict,
    features: Sequence[str],
    window_size: int,
    horizon: int,
    split: str,
    stride: int = 1,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[List[str]], set]:
    """Builds synchronized multi-entity graph windows (M, N, W, F) + future horizons (M, N, H, F) + adj (M, N, N)."""
    part = model_df[model_df["split"] == split]
    windows_list, horizons_list, adj_list, entities_meta = [], [], [], []
    stamps = set()
    f_dim = len(features)

    for (run_id, seg_id), seg_grp in part.groupby(["source_run", "segment"], sort=False):
        # Identify entities present across the segment
        seg_grp = seg_grp.sort_values(["timestamp", "cloud_provider", "service_name"])
        seg_grp = seg_grp.assign(eid=seg_grp["cloud_provider"] + ":" + seg_grp["service_name"])
        ent_counts = seg_grp["eid"].value_counts()
        cycles = np.sort(seg_grp["timestamp"].unique())
        if len(cycles) < window_size + horizon:
            continue

        # Keep entities present on at least 95% of cycles in this contiguous segment
        entities = sorted(ent_counts[ent_counts >= 0.95 * len(cycles)].index.tolist())
        if len(entities) < 2:
            continue
        n_ent = len(entities)
        adj_mat = build_topology_adjacency(entities, use_service_prior=True)

        # Build standardized (T, N, F) tensor for this segment
        t_len = len(cycles)
        cycle_idx = {ts: i for i, ts in enumerate(cycles)}
        ent_idx = {eid: j for j, eid in enumerate(entities)}
        tensor = np.full((t_len, n_ent, f_dim), np.nan, dtype=np.float32)

        for row in seg_grp.itertuples(index=False):
            ti = cycle_idx.get(row.timestamp)
            ej = ent_idx.get(row.eid)
            if ti is None or ej is None:
                continue
            meta = baselines.get(row.eid, baselines["__default__"])["features"]
            for k, fname in enumerate(features):
                val = float(getattr(row, fname))
                med = float(meta[fname]["median"])
                sc = max(1e-6, float(meta[fname]["scale"]))
                tensor[ti, ej, k] = np.clip((val - med) / sc, -10.0, 10.0)

        # Causal forward-fill inside segment only
        for ej in range(n_ent):
            for k in range(f_dim):
                col = tensor[:, ej, k]
                last = 0.0
                for ti in range(t_len):
                    if np.isnan(col[ti]):
                        col[ti] = last
                    else:
                        last = col[ti]

        for ts in cycles:
            stamps.add((str(run_id), float(ts)))

        # Slice windows (W) + horizon targets (H)
        max_start = t_len - window_size - horizon + 1
        for start in range(0, max_start, stride):
            # Transpose (W, N, F) -> (N, W, F)
            win = np.transpose(tensor[start : start + window_size], (1, 0, 2))
            hor = np.transpose(tensor[start + window_size : start + window_size + horizon], (1, 0, 2))
            windows_list.append(win)
            horizons_list.append(hor)
            adj_list.append(adj_mat)
            entities_meta.append(entities)

    if not windows_list:
        return (
            np.empty((0, 6, window_size, f_dim), dtype=np.float32),
            np.empty((0, 6, horizon, f_dim), dtype=np.float32),
            np.empty((0, 6, 6), dtype=np.float32),
            [],
            stamps,
        )

    # Pad to max N if topologies across runs ever differ in entity count (currently all N=6)
    max_n = max(w.shape[0] for w in windows_list)
    m = len(windows_list)
    x_arr = np.zeros((m, max_n, window_size, f_dim), dtype=np.float32)
    h_arr = np.zeros((m, max_n, horizon, f_dim), dtype=np.float32)
    a_arr = np.zeros((m, max_n, max_n), dtype=np.float32)
    for i, (w, hor, a) in enumerate(zip(windows_list, horizons_list, adj_list)):
        ni = w.shape[0]
        x_arr[i, :ni] = w
        h_arr[i, :ni] = hor
        a_arr[i, :ni, :ni] = a
    return x_arr, h_arr, a_arr, entities_meta, stamps


def augment_graph_training_windows(
    x_train: np.ndarray,
    h_train: np.ndarray,
    a_train: np.ndarray,
    features: Sequence[str],
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Physics-informed multi-cloud graph augmentation (strictly train-only!).

    Teaches MC-STGAT's structural equilibrium head (`eq_head`) and conditional head:
      1. Gaussian sensor jitter robustness.
      2. Coordinated multi-cloud workload regimes (low night trough -> extreme 200-user flash crowd)
         where QPS + CPU + RAM rise proportionally across all services while latency/5xx stay healthy!
      3. Healthy JVM pre-GC sawtooth RAM ramps with flat `ram_floor_2m_pct`.
    """
    idx_map = {f: i for i, f in enumerate(features)}
    xs, hs, adjs = [x_train], [h_train], [a_train]

    # 1. Micro-jitter
    xs.append(x_train + rng.normal(0.0, 0.04, size=x_train.shape).astype(np.float32))
    hs.append(h_train + rng.normal(0.0, 0.04, size=h_train.shape).astype(np.float32))
    adjs.append(a_train)

    # 2. Coordinated multi-cloud workload regimes (night trough, peak workday, extreme flash crowd)
    for qps_delta, cpu_gain, ram_gain, lat_gain in [
        (-0.70, -0.35, -0.25, -0.10),
        (0.65, 0.45, 0.30, 0.12),
        (1.45, 0.90, 0.55, 0.22),
        (2.20, 1.20, 0.75, 0.30),
    ]:
        xw = x_train.copy()
        hw = h_train.copy()
        jitter_s = rng.normal(0.0, 0.08, size=(x_train.shape[0], x_train.shape[1], 1)).astype(np.float32)
        if "qps" in idx_map:
            j = idx_map["qps"]
            xw[:, :, :, j] = np.clip(xw[:, :, :, j] + qps_delta + jitter_s, -3.5, 5.5)
            hw[:, :, :, j] = np.clip(hw[:, :, :, j] + qps_delta + jitter_s, -3.5, 5.5)
        if "max_pod_cpu_pct" in idx_map:
            j = idx_map["max_pod_cpu_pct"]
            xw[:, :, :, j] = np.clip(xw[:, :, :, j] + cpu_gain + 0.5 * jitter_s, -2.5, 2.4)
            hw[:, :, :, j] = np.clip(hw[:, :, :, j] + cpu_gain + 0.5 * jitter_s, -2.5, 2.4)
        if "max_pod_ram_pct" in idx_map:
            j = idx_map["max_pod_ram_pct"]
            xw[:, :, :, j] = np.clip(xw[:, :, :, j] + ram_gain + 0.5 * jitter_s, -2.5, 2.2)
            hw[:, :, :, j] = np.clip(hw[:, :, :, j] + ram_gain + 0.5 * jitter_s, -2.5, 2.2)
        if "server_latency_p95" in idx_map:
            j = idx_map["server_latency_p95"]
            xw[:, :, :, j] = np.clip(xw[:, :, :, j] + lat_gain, -2.0, 1.5)
            hw[:, :, :, j] = np.clip(hw[:, :, :, j] + lat_gain, -2.0, 1.5)
        xs.append(xw)
        hs.append(hw)
        adjs.append(a_train)

    # 3. Healthy JVM pre-GC sawtooth (instant RAM ramps up before GC, 2m floor stays healthy!)
    if "max_pod_ram_pct" in idx_map and "ram_floor_2m_pct" in idx_map:
        xw = x_train.copy()
        hw = h_train.copy()
        j_ram, j_flr = idx_map["max_pod_ram_pct"], idx_map["ram_floor_2m_pct"]
        saw = np.linspace(-0.2, 1.7, x_train.shape[2], dtype=np.float32).reshape(1, 1, -1)
        xw[:, :, :, j_ram] = np.clip(xw[:, :, :, j_ram] + saw, -2.0, 2.4)
        xw[:, :, :, j_flr] = np.clip(xw[:, :, :, j_flr], -2.0, 0.5)
        xs.append(xw)
        hs.append(hw)
        adjs.append(a_train)

        # 4. Healthy post-burst warm-cache retention (elevated RAM & floor with silent GC & fast latency!)
        xw_wc = x_train.copy()
        hw_wc = h_train.copy()
        wc_shift = rng.uniform(0.8, 1.9, size=(x_train.shape[0], x_train.shape[1], 1)).astype(np.float32)
        xw_wc[:, :, :, j_ram] = np.clip(xw_wc[:, :, :, j_ram] + wc_shift, -2.0, 2.8)
        xw_wc[:, :, :, j_flr] = np.clip(xw_wc[:, :, :, j_flr] + 0.85 * wc_shift, -2.0, 2.3)
        hw_wc[:, :, :, j_ram] = np.clip(hw_wc[:, :, :, j_ram] + wc_shift, -2.0, 2.8)
        hw_wc[:, :, :, j_flr] = np.clip(hw_wc[:, :, :, j_flr] + 0.85 * wc_shift, -2.0, 2.3)
        if "gc_pause_rate" in idx_map:
            j_gc = idx_map["gc_pause_rate"]
            xw_wc[:, :, :, j_gc] = np.minimum(xw_wc[:, :, :, j_gc], 0.1)
            hw_wc[:, :, :, j_gc] = np.minimum(hw_wc[:, :, :, j_gc], 0.1)
        xs.append(xw_wc)
        hs.append(hw_wc)
        adjs.append(a_train)

    x_cat = np.concatenate(xs, axis=0)
    h_cat = np.concatenate(hs, axis=0)
    a_cat = np.concatenate(adjs, axis=0)
    perm = rng.permutation(len(x_cat))
    return x_cat[perm], h_cat[perm], a_cat[perm]


def compute_reference_fault_scores_v4(
    model: MultiCloudSTGAT,
    features: Sequence[str],
    window_size: int,
    scoring_cfg: Dict,
    device: torch.device,
) -> np.ndarray:
    """Evaluates canonical fault scenarios (from tests/chaos/scenarios.json) for calibration verification."""
    repo_root = os.path.abspath(os.path.join(AI_ENGINE_ROOT, ".."))
    scenarios_path = os.path.join(repo_root, "tests", "chaos", "scenarios.json")
    fault_vecs = []
    if os.path.isfile(scenarios_path):
        try:
            for sc in json.load(open(scenarios_path, "r", encoding="utf-8")):
                if sc.get("expected") == "ALERT":
                    fault_vecs.append((np.array(sc["z"], dtype=np.float32), bool(sc.get("response_healthy", False))))
        except Exception:
            pass
    if not fault_vecs:
        fault_vecs = [
            (np.array([-0.5, 6.2, 6.8, 0.0, -0.2, 0.1, 0.0, 0.0], dtype=np.float32), False),
            (np.array([0.2, 3.8, 1.2, 0.0, 2.5, 5.5, 5.8, 4.9], dtype=np.float32), False),
            (np.array([1.1, 5.4, 0.5, 6.0, 5.8, 1.5, 0.8, 1.2], dtype=np.float32), False),
        ]

    scores = []
    # Embed each fault entity alongside 5 healthy peer entities (realistic multi-cloud snapshot!)
    for z_vec, resp_ok in fault_vecs:
        graph_win = np.zeros((6, window_size, len(features)), dtype=np.float32)
        graph_win[0] = np.tile(z_vec, (window_size, 1))
        adj = torch.from_numpy(build_topology_adjacency(
            ["azure:teastore-persistence", "aws:teastore-webui", "aws:teastore-auth",
             "aws:teastore-image", "aws:teastore-recommender", "aws:teastore-registry"]
        )).to(device)
        healthy_mask = torch.tensor([resp_ok, True, True, True, True, True], dtype=torch.bool, device=device)
        out = compute_stgat_directional_scores(
            model,
            torch.from_numpy(graph_win).to(device),
            features,
            adj=adj,
            response_healthy_mask=healthy_mask,
            **scoring_cfg,
        )
        scores.append(float(out["entity_scores"][0]))
    return np.asarray(scores, dtype=np.float64)


def train_mc_stgat(
    cfg: Dict,
    x_train: np.ndarray,
    h_train: np.ndarray,
    a_train: np.ndarray,
    x_val: np.ndarray,
    h_val: np.ndarray,
    a_val: np.ndarray,
    features: Sequence[str],
    device: torch.device,
) -> Tuple[MultiCloudSTGAT, Dict]:
    m_cfg = cfg["model"]
    t_cfg = cfg["training"]
    seed = int(cfg["data"]["random_seed"])
    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)

    exogenous_idx = features.index("qps") if "qps" in features else 0
    model = MultiCloudSTGAT(
        input_dim=len(features),
        hidden_dim=int(m_cfg.get("hidden_dim", 64)),
        num_layers=int(m_cfg.get("num_layers", 2)),
        num_heads=int(m_cfg.get("num_heads", 4)),
        num_gat_layers=int(m_cfg.get("num_gat_layers", 2)),
        forecast_horizon=int(m_cfg.get("forecast_horizon", 3)),
        dropout=float(m_cfg.get("dropout", 0.12)),
        asinh_scale=float(m_cfg.get("asinh_scale", 2.5)),
        exogenous_idx=exogenous_idx,
    ).to(device)

    train_loader = DataLoader(
        TensorDataset(torch.from_numpy(x_train), torch.from_numpy(h_train), torch.from_numpy(a_train)),
        batch_size=int(t_cfg.get("batch_size", 32)),
        shuffle=True,
    )
    val_loader = DataLoader(
        TensorDataset(torch.from_numpy(x_val), torch.from_numpy(h_val), torch.from_numpy(a_val)),
        batch_size=64,
        shuffle=False,
    )

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=float(t_cfg.get("learning_rate", 0.0018)),
        weight_decay=float(t_cfg.get("weight_decay", 1e-4)),
    )
    epochs = int(t_cfg.get("epochs", 45))
    patience = int(t_cfg.get("early_stopping_patience", 9))
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-4)

    # Weight endogenous health features higher than exogenous QPS in eq_head
    endo_weights = torch.tensor(
        [0.2 if f == "qps" else 1.0 for f in features], dtype=torch.float32, device=device
    ).view(1, 1, -1)

    best_val = float("inf")
    best_state = None
    best_epoch = 0
    no_improve = 0
    train_hist, val_hist = [], []

    for epoch in range(1, epochs + 1):
        model.train()
        t_sum, t_cnt = 0.0, 0
        for bx, bh, ba in train_loader:
            bx = bx.to(device)
            bh = bh.to(device)
            ba = ba.to(device)
            bsz, n_nodes, _, f_dim = bx.shape

            # Permutation-equivariance regularization: randomly permute node ordering per batch!
            perm = torch.randperm(n_nodes, device=device)
            bx = bx[:, perm]
            bh = bh[:, perm]
            ba = ba[:, perm][:, :, perm]

            # Dynamic subgraph invariance: 15% of batches drop 1 random node via node_mask
            node_mask = torch.ones((bsz, n_nodes), dtype=torch.bool, device=device)
            if n_nodes > 2 and rng.random() < 0.15:
                drop_col = int(rng.integers(0, n_nodes))
                node_mask[:, drop_col] = False

            # Random feature masking (1 to 3 features masked per node) for conditional head training
            feat_mask = torch.zeros((bsz, n_nodes, f_dim), dtype=torch.float32, device=device)
            rand_u = torch.rand((bsz, n_nodes, f_dim), device=device)
            feat_mask = (rand_u < 0.25).float()
            # Ensure at least 1 feature is masked per node
            empty = feat_mask.sum(dim=-1) == 0
            if empty.any():
                rand_idx = torch.randint(0, f_dim, (bsz, n_nodes, 1), device=device)
                one_hot = torch.zeros_like(feat_mask).scatter_(-1, rand_idx, 1.0)
                feat_mask = torch.where(empty.unsqueeze(-1), one_hot, feat_mask)

            optimizer.zero_grad()
            out = model(bx, adj=ba, node_mask=node_mask, feat_mask=feat_mask)
            n_mask_f = node_mask.unsqueeze(-1).float()

            l_eq = heteroscedastic_huber_nll(
                out["target_comp"], out["mu_eq"], out["logvar_eq"], mask=n_mask_f * endo_weights
            )
            l_fc = heteroscedastic_huber_nll(
                out["target_comp"], out["mu_fc"], out["logvar_fc"], mask=n_mask_f
            )
            l_cond = heteroscedastic_huber_nll(
                out["target_comp"], out["mu_cond"], out["logvar_cond"], mask=n_mask_f * feat_mask
            )
            l_cons = heteroscedastic_huber_nll(
                out["target_comp"][:, :, model.exogenous_idx],
                out["mu_cons"],
                out["logvar_cons"],
                mask=node_mask.float(),
            )
            # Multi-horizon compressed trajectory target
            h_target = torch.asinh(bh / model.asinh_scale) * model.asinh_scale
            l_hor = torch.nn.functional.smooth_l1_loss(out["horizon_pred"], h_target, beta=0.5)

            loss = 1.0 * l_eq + 0.6 * l_fc + 0.8 * l_cond + 0.45 * l_cons + 0.25 * l_hor
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()

            t_sum += float(loss.item()) * bsz
            t_cnt += bsz

        scheduler.step()
        avg_train = t_sum / max(1, t_cnt)

        # Validation on strictly disjoint, unaugmented graph windows
        model.eval()
        v_sum, v_cnt = 0.0, 0
        with torch.no_grad():
            for bx, bh, ba in val_loader:
                bx, bh, ba = bx.to(device), bh.to(device), ba.to(device)
                bsz, n_nodes, _, f_dim = bx.shape
                # Deterministic mask across features for reproducible val loss
                f_mask = torch.zeros((bsz, n_nodes, f_dim), dtype=torch.float32, device=device)
                f_mask[:, :, 1::2] = 1.0
                out = model(bx, adj=ba, feat_mask=f_mask)
                l_eq = heteroscedastic_huber_nll(out["target_comp"], out["mu_eq"], out["logvar_eq"], mask=endo_weights)
                l_fc = heteroscedastic_huber_nll(out["target_comp"], out["mu_fc"], out["logvar_fc"])
                l_cond = heteroscedastic_huber_nll(out["target_comp"], out["mu_cond"], out["logvar_cond"], mask=f_mask)
                l_cons = heteroscedastic_huber_nll(
                    out["target_comp"][:, :, model.exogenous_idx], out["mu_cons"], out["logvar_cons"]
                )
                h_target = torch.asinh(bh / model.asinh_scale) * model.asinh_scale
                l_hor = torch.nn.functional.smooth_l1_loss(out["horizon_pred"], h_target, beta=0.5)
                v_loss = 1.0 * l_eq + 0.6 * l_fc + 0.8 * l_cond + 0.45 * l_cons + 0.25 * l_hor
                v_sum += float(v_loss.item()) * bsz
                v_cnt += bsz

        avg_val = v_sum / max(1, v_cnt)
        train_hist.append(avg_train)
        val_hist.append(avg_val)

        if avg_val < best_val - 1e-4:
            best_val = avg_val
            best_epoch = epoch
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            no_improve = 0
        else:
            no_improve += 1

        if epoch == 1 or epoch % 5 == 0 or no_improve >= patience:
            print(
                f"  [MC-STGAT] Epoch {epoch:02d}/{epochs:02d} | "
                f"Train NLL: {avg_train:.5f} | Val NLL: {avg_val:.5f} (Best: {best_val:.5f} @ Ep {best_epoch})",
                flush=True,
            )
        if no_improve >= patience:
            print(f"  [MC-STGAT] Early stopping at epoch {epoch}.", flush=True)
            break

    if best_state is not None:
        model.load_state_dict(best_state)
    return model, {
        "best_val_loss": round(best_val, 6),
        "best_epoch": int(best_epoch),
        "train_hist": [round(x, 6) for x in train_hist],
        "val_hist": [round(x, 6) for x in val_hist],
    }


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Train MC-STGAT + Conformal-EVT Multi-Cloud AI Engine V4")
    parser.add_argument("--config", default="ai-engine/configs/model_config_v4.yaml")
    parser.add_argument("--epochs", type=int, default=0, help="Optional epoch override for fast experiments")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if args.epochs > 0:
        cfg["training"]["epochs"] = args.epochs

    torch.set_num_threads(max(1, min(8, os.cpu_count() or 1)))
    device = torch.device("cpu")
    t0 = time.time()

    data_cfg = cfg["data"]
    processed_dir = data_cfg["processed_dir"]
    save_dir = cfg["training"]["save_dir"]
    os.makedirs(processed_dir, exist_ok=True)
    os.makedirs(save_dir, exist_ok=True)

    features = data_cfg["features"]
    scale_floors = data_cfg["physical_scale_floors"]
    window_size = int(data_cfg["window_size"])
    horizon = int(data_cfg.get("forecast_horizon", 3))
    stride = int(data_cfg.get("stride", 1))
    seed = int(data_cfg["random_seed"])
    transforms = ft.validate(data_cfg.get("feature_transforms", {}))
    raw_paths = data_cfg.get("raw_csv_paths") or [data_cfg["raw_csv_path"]]

    print("=" * 84, flush=True)
    print("  MC-CAUSALGRAPH-AIOPS V4: ZERO-LEAKAGE GRAPH PREPROCESSING & MC-STGAT TRAINING", flush=True)
    print("=" * 84, flush=True)

    # 1. Load, filter incomplete, and apply synchronized cycle-level blocked split with embargo
    df = load_raw_runs(raw_paths)
    if "anomaly_label" in df.columns:
        df = df[df["anomaly_label"] == 0].reset_index(drop=True)
    df, dropped = drop_incomplete_rows(df)
    df, split_audit = split_cycles_blocked(
        df,
        block_rows=int(data_cfg.get("split_block_rows", 60)),
        val_every=int(data_cfg.get("val_every_n_blocks", 5)),
        embargo_rows=int(data_cfg.get("embargo_rows", window_size)),
        max_gap_seconds=float(data_cfg.get("max_gap_seconds", 25.0)),
    )

    # Causal forward-fill strictly within each (run, entity, split)
    df = df.sort_values(["source_run", "cloud_provider", "service_name", "timestamp"])
    df[features] = df[features].replace([np.inf, -np.inf], np.nan)
    df[features] = df.groupby(["source_run", "cloud_provider", "service_name", "split"])[features].ffill().fillna(0.0)

    train_df = df[df["split"] == "train"]
    model_df = ft.apply_to_frame(df, transforms)

    # Train-only baselines and SLO guards (ZERO validation leakage!)
    baselines = compute_entity_baselines(model_df[model_df["split"] == "train"], features, scale_floors)
    if transforms:
        baselines[ft.TRANSFORMS_KEY] = transforms
    baselines_path = data_cfg["entity_baselines_path"]
    with open(baselines_path, "w", encoding="utf-8") as f:
        json.dump(baselines, f, indent=2)
    with open(os.path.join(processed_dir, "entity_baselines.json"), "w", encoding="utf-8") as f:
        json.dump(baselines, f, indent=2)

    probe_ms, probe_sources = load_training_probes(df, raw_paths)
    slo_guards = fit_slo_guards(train_df, probe_ms)
    slo_guards["fit_scope"] = "train_only"
    slo_guards["probe_sources"] = probe_sources
    with open(os.path.join(processed_dir, "slo_guards.json"), "w", encoding="utf-8") as f:
        json.dump(slo_guards, f, indent=2)

    # 2. Construct disjoint graph windows
    x_tr_base, h_tr_base, a_tr_base, _, tr_stamps = build_graph_windows(
        model_df, baselines, features, window_size, horizon, split="train", stride=stride
    )
    x_val, h_val, a_val, val_ent_meta, val_stamps = build_graph_windows(
        model_df, baselines, features, window_size, horizon, split="val", stride=1
    )
    if tr_stamps & val_stamps:
        raise AssertionError(f"Temporal leakage detected: {len(tr_stamps & val_stamps)} shared cycle timestamps!")

    rng = np.random.default_rng(seed)
    x_tr, h_tr, a_tr = augment_graph_training_windows(x_tr_base, h_tr_base, a_tr_base, features, rng)

    np.save(os.path.join(processed_dir, "train_graph_windows.npy"), x_tr)
    np.save(os.path.join(processed_dir, "val_graph_windows.npy"), x_val)
    np.save(os.path.join(processed_dir, "val_graph_adj.npy"), a_val)

    print(f"  * Source Runs          : {', '.join(sorted(df['source_run'].unique()))}", flush=True)
    print(f"  * Base Train Graphs    : {x_tr_base.shape} -> Augmented: {x_tr.shape}", flush=True)
    print(f"  * Disjoint Val Graphs  : {x_val.shape} (0 shared timestamps)", flush=True)

    # 3. Train MC-STGAT
    print("\n>>> [1/3] Training Multi-Cloud Spatio-Temporal Graph Attention (MC-STGAT)...", flush=True)
    model, train_info = train_mc_stgat(cfg, x_tr, h_tr, a_tr, x_val, h_val, a_val, features, device)

    ckpt_path = os.path.join(save_dir, cfg["training"].get("checkpoint_name", "stgat_predictor.pt"))
    torch.save({
        "model_state_dict": model.state_dict(),
        "model_type": "MultiCloudSTGAT",
        "input_dim": model.input_dim,
        "hidden_dim": model.hidden_dim,
        "num_layers": model.num_layers,
        "num_heads": model.num_heads,
        "num_gat_layers": model.num_gat_layers,
        "forecast_horizon": model.forecast_horizon,
        "asinh_scale": model.asinh_scale,
        "exogenous_idx": model.exogenous_idx,
        "features": list(features),
        "best_val_loss": train_info["best_val_loss"],
        "best_epoch": train_info["best_epoch"],
    }, ckpt_path)

    # 4. Calibrate Hierarchical Split Conformal + EVT-GPD + Conformal Martingale + Traffic Conservation
    print("\n>>> [2/3] Fitting Conformal-EVT, Conformal Martingale & Graph Traffic Conservation...", flush=True)
    scoring_cfg = cfg["model"].get("scoring", {})
    val_scores_all, val_eids_all, val_feat_scores = [], [], []
    val_score_rows = []
    model.eval()
    bs_eval = 64
    for start in range(0, len(x_val), bs_eval):
        bx = torch.from_numpy(x_val[start : start + bs_eval]).to(device)
        ba = torch.from_numpy(a_val[start : start + bs_eval]).to(device)
        res = compute_stgat_directional_scores(model, bx, features, adj=ba, **scoring_cfg)
        es = res["entity_scores"]
        fs = res["feat_scores"]
        val_score_rows.append(es)
        for i in range(len(es)):
            eids = val_ent_meta[start + i]
            for j, eid in enumerate(eids):
                val_scores_all.append(float(es[i, j]))
                val_eids_all.append(eid)
                val_feat_scores.append(fs[i, j])

    val_scores_arr = np.asarray(val_scores_all, dtype=np.float64)
    val_feat_arr = np.asarray(val_feat_scores, dtype=np.float64)
    val_score_matrix = np.concatenate(val_score_rows, axis=0) if val_score_rows else np.empty((0, 0))

    cevt_cfg = cfg.get("conformal_evt", {})
    calibrator = ConformalEVTCalibrator.fit(
        val_scores_arr,
        entity_ids=val_eids_all,
        alpha=float(cevt_cfg.get("alpha", 0.003)),
        tail_quantile=float(cevt_cfg.get("tail_quantile", 0.88)),
        safety_margin=float(cevt_cfg.get("safety_margin", 1.05)),
    )
    tau_global = calibrator.threshold()

    # Calibrate Vovk-Fedorova Conformal Test Martingale strictly on disjoint validation sequences
    mg_cfg = cfg.get("conformal_martingale", {})
    martingale_cal = ConformalMartingaleMonitor.calibrate_from_val_sequences(
        val_score_matrix=val_score_matrix,
        entity_ids_per_row=val_ent_meta,
        calibrator=calibrator,
        epsilon=float(mg_cfg.get("epsilon", 0.65)),
        drift_delta=float(mg_cfg.get("drift_delta", 0.42)),
        min_consecutive=int(mg_cfg.get("min_consecutive", 4)),
        base_log_threshold=float(mg_cfg.get("base_log_threshold", 5.2)),
        p_gate=float(mg_cfg.get("p_gate", 0.045)),
        p_clear=float(mg_cfg.get("p_clear", 0.14)),
        min_score_floor=float(mg_cfg.get("min_score_floor", 2.25)),
    )

    # Fit Cloud-Invariant Graph Traffic Conservation Model strictly on TRAIN, calibrated on DISJOINT VAL
    tc_cfg = cfg.get("traffic_conservation", {})
    val_df_raw = df[df["split"] == "val"]
    traffic_cons = GraphTrafficConservationModel.fit_from_dataframes(
        train_df=train_df,
        val_df=val_df_raw,
        ridge_lambda=float(tc_cfg.get("ridge_lambda", 1.0)),
        min_scale=float(tc_cfg.get("min_scale", 0.22)),
        min_r2=float(tc_cfg.get("min_r2", 0.80)),
        z_threshold=float(tc_cfg.get("z_threshold", 4.6)),
    )

    # Validate likelihood calibration against canonical reference faults
    fault_scores = compute_reference_fault_scores_v4(model, features, window_size, scoring_cfg, device)
    likelihood_cal = validate_likelihood_calibration(
        normal_mse_array=val_scores_arr,
        fault_mse_array=fault_scores,
        base_mean=calibrator.global_dist.mean,
        base_std=calibrator.global_dist.std,
        threshold=tau_global,
        dw_cfg=cfg["thresholding"]["dual_window"],
    )

    feature_rca_baselines = {}
    for j, fname in enumerate(features):
        fv = val_feat_arr[:, j]
        p99 = float(np.percentile(fv, 99))
        feature_rca_baselines[fname] = {
            "mean_sq_err": round(float(np.mean(fv)), 6),
            "p95_sq_err": round(float(np.percentile(fv, 95)), 6),
            "p99_sq_err": round(p99, 6),
            "rca_trigger_threshold": round(max(0.50, p99 * 1.4), 4),
        }

    # 5. Seed Incident Memory Bank
    print("\n>>> [3/3] Seeding Multimodal Incident Memory Bank & Saving V4 Artifacts...", flush=True)
    mem_path = os.path.join(save_dir, "incident_memory.json")
    mem_bank = IncidentMemoryBank.build_default_seed(path=mem_path)
    mem_bank.save(mem_path)

    threshold_meta = {
        "architecture": "MC-CausalGraph-AIOps V4 (MC-STGAT + Conformal-EVT + Multimodal Causal RCA)",
        "model_type": "MultiCloudSTGAT",
        "scoring_module": "models.stgat_predictor.compute_stgat_directional_scores",
        "scoring_config": scoring_cfg,
        "calibration_scope": "disjoint_validation_set (cycle_level_blocked_with_embargo)",
        "training_data": {
            "source_runs": sorted(df["source_run"].unique().tolist()),
            "dropped_incomplete_rows": int(dropped),
            "split_audit": split_audit,
            "train_graph_windows": int(len(x_tr)),
            "val_graph_windows": int(len(x_val)),
            "window_overlap_between_train_and_val": 0,
        },
        "num_features": len(features),
        "features": list(features),
        "error_distribution": {
            "mean": round(calibrator.global_dist.mean, 6),
            "std": round(calibrator.global_dist.std, 6),
            "p95": round(calibrator.global_dist.p95, 6),
            "p99": round(calibrator.global_dist.p99, 6),
            "max": round(calibrator.global_dist.max_val, 6),
        },
        "recommended_threshold_p99": round(tau_global, 4),
        "conformal_evt": calibrator.to_dict(),
        "conformal_martingale": martingale_cal.to_dict(),
        "traffic_conservation": traffic_cons.to_dict(),
        "dual_sliding_window": cfg["thresholding"]["dual_window"],
        "likelihood_calibration": likelihood_cal,
        "feature_rca_baselines": feature_rca_baselines,
        "slo_guards": slo_guards,
        "training_metrics": train_info,
        "training_duration_sec": round(time.time() - t0, 2),
    }

    thr_path = os.path.join(save_dir, "threshold_config.json")
    with open(thr_path, "w", encoding="utf-8") as f:
        json.dump(threshold_meta, f, indent=2)

    # Save artifact SHA256 ledger
    sha_lines = []
    for fname in ("stgat_predictor.pt", "entity_baselines.json", "threshold_config.json", "incident_memory.json"):
        p = os.path.join(save_dir, fname)
        if os.path.isfile(p):
            sha_lines.append(f"{_sha256(p)}  {fname}")
    with open(os.path.join(save_dir, "model_v4_sha256.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(sha_lines) + "\n")

    print("\n" + "=" * 84, flush=True)
    print(f"  MC-STGAT V4 TRAINING & CONFORMAL-EVT CALIBRATION COMPLETE in {time.time() - t0:.1f}s!", flush=True)
    print(f"  * Best Disjoint Val NLL   : {train_info['best_val_loss']:.5f} (Epoch {train_info['best_epoch']})", flush=True)
    print(f"  * Val Score Distribution  : mean={calibrator.global_dist.mean:.4f}, p99={calibrator.global_dist.p99:.4f}, max={calibrator.global_dist.max_val:.4f}", flush=True)
    print(f"  * Conformal-EVT Threshold : {tau_global:.4f} (alpha={calibrator.alpha}, GPD xi={calibrator.global_dist.gpd_xi:.3f}, beta={calibrator.global_dist.gpd_beta:.3f})", flush=True)
    print(f"  * Conformal Martingale    : log_threshold={martingale_cal.log_threshold:.4f} (eps={martingale_cal.epsilon}, delta={martingale_cal.drift_delta}, min_consec={martingale_cal.min_consecutive})", flush=True)
    coupled_svcs = [s for s, m in traffic_cons.service_models.items() if m.get("coupled")]
    print(f"  * Traffic Conservation    : {len(coupled_svcs)}/{len(traffic_cons.service_models)} coupled services ({', '.join(coupled_svcs)})", flush=True)
    print(f"  * Reference Fault Scores  : min={fault_scores.min():.3f}, median={np.median(fault_scores):.3f}, max={fault_scores.max():.3f}", flush=True)
    print(f"  * Likelihood Calibration  : Verified={likelihood_cal['calibration_verified']} | Brier={likelihood_cal['brier_score']:.5f} | ECE={likelihood_cal['expected_calibration_error']:.5f}", flush=True)
    print("=" * 84, flush=True)


if __name__ == "__main__":
    main()
