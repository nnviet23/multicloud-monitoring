#!/usr/bin/env python3.12
"""
Head-to-Head Evaluation on REAL Recorded Live Stealth / Beyond-Rules Fault Telemetry.

Takes a live stealth fault-injection directory (`detector.json` + `events.json` produced by
`tests/chaos/run_stealth_faults.py`) and evaluates 8 detection methods on the EXACT SAME real
multi-cloud Prometheus + Tempo + Loki telemetry:
  1. Raw Container Logs (Loki ERROR/FATAL rule)
  2. Static Threshold Rules (PromQL SLO thresholds)
  3. Robust 3.5-Sigma Z-Score Rule (univariate statistical rule)
  4. Multivariate Mahalanobis Distance (classical covariance math)
  5. Isolation Forest (classical ML baseline)
  6. AI Engine V3 (Isolated GRU + TCN Autoencoder)
  7. AI Engine V4-Core Ablation (w/o Conformal Martingale & w/o Graph Traffic Conservation)
  8. AI Engine V4.5 Full (MC-STGAT + Per-Entity Conformal-EVT + Conformal Martingale
     + Graph Traffic Conservation + Proactive Pre-Failure Forecaster)

Also audits physical stealthiness of every injected fault (observed max CPU%, max P95 ms,
max client P95 ms, max RAM floor %, max GC s/s, total Loki ERROR lines) so claims are 100%
backed by real cluster telemetry.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
AI_ENGINE_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
REPO_ROOT = os.path.abspath(os.path.join(AI_ENGINE_ROOT, ".."))
if AI_ENGINE_ROOT not in sys.path:
    sys.path.insert(0, AI_ENGINE_ROOT)

from evaluation.benchmark_suite import (  # noqa: E402
    MahalanobisBaseline,
    _load_v4_baselines,
    replay_isolation_forest,
    replay_static_rules,
    replay_v4,
    replay_zscore_rule,
)
from inference.replay_eval import ModelBundle, epoch, replay as replay_v3, samples_from_chaos  # noqa: E402
from inference.v4_engine import MultiCloudAIOpsV4Engine  # noqa: E402

STEALTH_TARGETS = {
    "stealth_cpu_miner": {"aws:teastore-recommender"},
    "stealth_gray_wan": {"azure:teastore-persistence", "aws:teastore-webui"},
    "stealth_subtle_db_contention": {"azure:teastore-persistence"},
    "stealth_traffic_amplification": {"azure:teastore-persistence"},
    "stealth_silent_blackhole": {"aws:teastore-recommender"},
    "stealth_slow_mem_creep": {"azure:teastore-persistence"},
    "stealth_dual_simultaneous": {"aws:teastore-recommender", "azure:teastore-persistence"},
}


def replay_raw_log_rule(raw_records: List[Dict], phases: List[Dict], settle: int = 20, min_consec: int = 2) -> List[Dict]:
    """Baseline 0: Raw container log ERROR-burst rule (`error_lines >= 2` for 2 consecutive ticks)."""
    streaks: Dict[str, int] = {}
    out = []
    for r in raw_records:
        ts = epoch(r["timestamp"])
        phase_id = "unlabeled"
        label = -1
        for ph in phases:
            st, en = epoch(ph["start"]), epoch(ph["end"])
            if st <= ts < en:
                phase_id = ph["id"]
                is_fault = phase_id in STEALTH_TARGETS
                if ts >= st + settle:
                    label = 1 if is_fault else 0
                break
        err_map = r.get("log_error_lines", {}) or {}
        sustained = []
        max_err = 0.0
        worst = "none"
        for eid, cnt in sorted(err_map.items()):
            c = float(cnt or 0)
            if c > max_err:
                max_err = c
                worst = eid
            if c >= 2.0:
                streaks[eid] = streaks.get(eid, 0) + 1
            else:
                streaks[eid] = 0
            if streaks[eid] >= min_consec:
                sustained.append(eid)
        out.append({
            "t": ts, "label": label, "phase": phase_id,
            "alert": bool(sustained), "entities": sustained, "max_mse": max_err, "worst": worst,
            "early_warnings": [],
        })
    return out


def summarize_stealth_run(name: str, scored: List[Dict], phases: List[Dict], settle: int = 20, count_early_warning: bool = False) -> Dict:
    fault_rows = []
    normal_samples = 0
    normal_alerts = 0
    normal_ew_fps = 0
    for ph in phases:
        pid = ph["id"]
        st, en = epoch(ph["start"]), epoch(ph["end"])
        in_ph = [r for r in scored if st <= r["t"] < en]
        sel = [r for r in scored if st + settle <= r["t"] < en]
        is_fault = pid in STEALTH_TARGETS
        if not is_fault:
            normal_samples += len(sel)
            normal_alerts += sum(bool(r["alert"]) for r in sel)
            normal_ew_fps += sum(bool(r.get("early_warnings")) for r in sel)
            continue

        targets = STEALTH_TARGETS[pid]
        alert_hits = [r for r in in_ph if r["alert"]]
        # Only credit proactive early warnings that explicitly name one of the actual faulty targets!
        ew_target_hits = [
            r for r in in_ph
            if r.get("early_warnings")
            and any(any(t in str(w.get("message", "")) for t in targets) for w in r.get("early_warnings", []))
        ]
        detected = bool(alert_hits) or (bool(count_early_warning) and bool(ew_target_hits))
        first_t = alert_hits[0]["t"] - st if alert_hits else None
        ew_t = ew_target_hits[0]["t"] - st if ew_target_hits else None
        if count_early_warning and ew_t is not None:
            first_t = ew_t if first_t is None else min(first_t, ew_t)

        # For simultaneous multi-target faults, track BOTH any-target and ALL-target localization
        hit_targets = set()
        for r in alert_hits:
            hit_targets |= set(r.get("entities", [])) & targets
            if r.get("causal_root") in targets:
                hit_targets.add(r["causal_root"])
            if r.get("worst") in targets:
                hit_targets.add(r["worst"])
        if count_early_warning:
            for r in ew_target_hits:
                for t in targets:
                    if any(t in str(w.get("message", "")) for w in r.get("early_warnings", [])):
                        hit_targets.add(t)

        localized = bool(hit_targets)
        all_targets_localized = targets.issubset(hit_targets)

        fault_rows.append({
            "fault": pid,
            "samples": len(sel),
            "detected": bool(detected),
            "detected_via_alert": bool(alert_hits),
            "detected_via_proactive_ew": bool(ew_target_hits),
            "localized": bool(localized),
            "all_targets_localized": bool(all_targets_localized),
            "localized_targets": sorted(hit_targets),
            "ttd_seconds": round(float(first_t), 1) if first_t is not None else None,
            "proactive_ew_ttd_seconds": round(float(ew_t), 1) if ew_t is not None else None,
        })

    n_tot = len(fault_rows)
    n_det = sum(f["detected"] for f in fault_rows)
    n_loc = sum(f["localized"] for f in fault_rows)
    eff_fp = normal_alerts + (normal_ew_fps if count_early_warning else 0)
    return {
        "method": name,
        "normal_samples": normal_samples,
        "normal_fp_samples": normal_alerts,
        "normal_ew_fp_samples": normal_ew_fps,
        "normal_fpr_pct": round(100.0 * eff_fp / max(1, normal_samples), 2),
        "faults_detected": n_det,
        "faults_total": n_tot,
        "recall_pct": round(100.0 * n_det / max(1, n_tot), 1),
        "faults_localized": n_loc,
        "localization_pct": round(100.0 * n_loc / max(1, n_tot), 1),
        "per_fault": fault_rows,
    }


def audit_physical_stealthiness(raw_records: List[Dict], phases: List[Dict]) -> List[Dict]:
    """Reports exact observed telemetry ranges during each injected stealth fault."""
    audits = []
    for ph in phases:
        pid = ph["id"]
        if pid not in STEALTH_TARGETS:
            continue
        st, en = epoch(ph["start"]), epoch(ph["end"])
        in_ph = [r for r in raw_records if st <= epoch(r["timestamp"]) < en]
        targets = sorted(STEALTH_TARGETS[pid])
        primary = targets[0]
        feats = [r.get("entity_features", {}).get(primary, {}) for r in in_ph if primary in r.get("entity_features", {})]
        err_lines = sum(int((r.get("log_error_lines") or {}).get(primary, 0)) for r in in_ph)
        probe_fails = sum(not bool(r.get("probe_ok", True)) for r in in_ph)
        if not feats:
            continue
        audits.append({
            "fault": pid,
            "target": primary,
            "cycles": len(feats),
            "qps_min_max": [round(min(f["qps"] for f in feats), 2), round(max(f["qps"] for f in feats), 2)],
            "srv_p95_max_ms": round(max(f["server_latency_p95"] for f in feats) * 1000.0, 1),
            "cli_p95_max_ms": round(max(f["client_latency_p95"] for f in feats) * 1000.0, 1),
            "cpu_max_pct": round(max(f["max_pod_cpu_pct"] for f in feats), 1),
            "ram_floor_max_pct": round(max(f["ram_floor_2m_pct"] for f in feats), 1),
            "gc_max_s_per_s": round(max(f["gc_pause_rate"] for f in feats), 4),
            "err_5xx_max": round(max(f["error_rate_5xx"] for f in feats), 4),
            "loki_error_lines_total": err_lines,
            "http_probe_failures": probe_fails,
        })
    return audits


def main():
    parser = argparse.ArgumentParser(description="Evaluate 8 methods head-to-head on live stealth fault telemetry")
    parser.add_argument("campaign_dir", help="Path to live stealth campaign directory containing detector.json & events.json")
    parser.add_argument("--v4-config", default="ai-engine/configs/model_config_v4.yaml")
    parser.add_argument("--v3-config", default="ai-engine/configs/model_config_v3.yaml")
    parser.add_argument("--settle", type=int, default=20)
    parser.add_argument("--output", default="experiments/processed/benchmark_stealth_live.json")
    args = parser.parse_args()

    cdir = os.path.abspath(args.campaign_dir)
    raw_records = json.load(open(os.path.join(cdir, "detector.json"), encoding="utf-8")).get("records", [])
    events = json.load(open(os.path.join(cdir, "events.json"), encoding="utf-8"))
    phases = events["phases"]
    _, samples, _ = samples_from_chaos(cdir, settle=args.settle)

    cfg_v4, baselines_v4, transforms_v4, features, floors_v4 = _load_v4_baselines(args.v4_config)
    v4_engine = MultiCloudAIOpsV4Engine(args.v4_config, enable_loki=False)
    v3_bundle = ModelBundle(args.v3_config)

    x_tr = np.load(os.path.join(REPO_ROOT, cfg_v4["data"]["processed_dir"], "train_graph_windows.npy"))
    x_val = np.load(os.path.join(REPO_ROOT, cfg_v4["data"]["processed_dir"], "val_graph_windows.npy"))
    mahal = MahalanobisBaseline(
        x_tr[:, :, -1, :].reshape(-1, len(features)),
        x_val[:, :, -1, :].reshape(-1, len(features)),
        features,
    )
    iso_path = os.path.join(REPO_ROOT, "ai-engine/models/saved_v3/isolation_forest.joblib")

    audits = audit_physical_stealthiness(raw_records, phases)
    print("=" * 114)
    print("  PHYSICAL STEALTHINESS AUDIT (REAL OBSERVED TELEMETRY ON 3-CLUSTER KUBERNETES LAB)")
    print("=" * 114)
    for a in audits:
        print(
            f"  {a['fault']:30s} | tgt={a['target']:26s} | QPS={a['qps_min_max']} | "
            f"srv={a['srv_p95_max_ms']:5.1f}ms | cli={a['cli_p95_max_ms']:5.1f}ms | "
            f"CPU={a['cpu_max_pct']:4.1f}% | RAMflr={a['ram_floor_max_pct']:4.1f}% | "
            f"GC={a['gc_max_s_per_s']:.3f} | 5xx={a['err_5xx_max']:.2f} | LokiErr={a['loki_error_lines_total']} | ProbeFail={a['http_probe_failures']}"
        )

    methods = [
        ("1. Raw Loki Log ERROR Rule", lambda: replay_raw_log_rule(raw_records, phases, settle=args.settle), False),
        ("2. Static Threshold Rules (PromQL SLO)", lambda: replay_static_rules(samples), False),
        ("3. Robust 3.5-Sigma Z-Score Rule", lambda: replay_zscore_rule(samples, baselines_v4, transforms_v4, features, floors_v4, z_thresh=3.5), False),
        ("4. Mahalanobis Distance (Classical Math)", lambda: mahal.replay(samples, baselines_v4, transforms_v4, features, floors_v4), False),
        ("5. Isolation Forest (Classical ML)", lambda: replay_isolation_forest(samples, iso_path, baselines_v4, transforms_v4, features, floors_v4), False),
        ("6. AI Engine V3 (Isolated GRU+TCN AE)", lambda: replay_v3(v3_bundle, samples), False),
        ("7. AI V4-Core (w/o Martingale & Cons)", lambda: replay_v4(v4_engine, samples, baselines_v4, transforms_v4, floors_v4, scoring_overrides=dict(use_martingale=False, use_traffic_conservation=False)), False),
        ("8. AI Engine V4.6 Full (MC-CausalGraph)", lambda: replay_v4(v4_engine, samples, baselines_v4, transforms_v4, floors_v4), False),
    ]

    print("\n" + "=" * 114)
    print("  HEAD-TO-HEAD EVALUATION ON REAL LIVE STEALTH / BEYOND-RULES FAULTS")
    print("=" * 114)
    fault_names = [ph["id"] for ph in phases if ph["id"] in STEALTH_TARGETS]
    col_hdr = " | ".join(f"{fn.replace('stealth_', ''):>13s}" for fn in fault_names)
    print(f"{'Method':40s} | {'Norm FP':>7s} | {'Det':>5s} | {'Loc':>5s} | {col_hdr}")
    print("-" * 114)

    summaries = []
    for name, fn, count_ew in methods:
        scored = fn()
        s = summarize_stealth_run(name, scored, phases, settle=args.settle, count_early_warning=count_ew)
        summaries.append(s)
        cells = []
        for f in s["per_fault"]:
            if f["detected"]:
                tag = "EW" if (not f["detected_via_alert"] and f["detected_via_proactive_ew"]) else ("OK" if f["localized"] else "DET")
                cells.append(f"{tag}({f['ttd_seconds']:.0f}s)")
            else:
                cells.append("MISS")
        cell_str = " | ".join(f"{c:>13s}" for c in cells)
        print(
            f"{name:40s} | {s['normal_fpr_pct']:6.2f}% | {s['faults_detected']:2d}/{s['faults_total']:<2d} | "
            f"{s['faults_localized']:2d}/{s['faults_total']:<2d} | {cell_str}"
        )

    out_path = os.path.join(REPO_ROOT, args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "campaign_dir": os.path.relpath(cdir, REPO_ROOT),
                "physical_stealthiness_audit": audits,
                "methods": summaries,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"\nSaved stealth evaluation benchmark to {out_path}")


if __name__ == "__main__":
    main()
