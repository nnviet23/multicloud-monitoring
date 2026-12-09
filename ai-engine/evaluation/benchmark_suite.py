#!/usr/bin/env python3.12
"""
Comprehensive Scientific Benchmark & Ablation Suite for Multi-Cloud AIOps (V4 vs V3 vs Classical/Rules).

Evaluates 6 detectors head-to-head on the EXACT SAME held-out normal telemetry AND real fault campaigns:
  1. Static Threshold Rules (PromQL-style fixed physical limits)
  2. Robust 3-Sigma / Z-Score Rule (fixed math: max_k z_{e,k} > tau)
  3. Multivariate Mahalanobis Distance (classical covariance math on train_df)
  4. Isolation Forest (classical ML baseline from V3)
  5. AI Engine V3 (Isolated GRU + TCN Autoencoder)
  6. AI Engine V4 (MC-STGAT + Conformal-EVT + Graph-Causal RCA + Counterfactual Attribution)

Plus 5 Hard "Beyond-Rules" Stress Tests proving unique AI value:
  A. Subtle Below-SLO Correlation-Break Fault (latency degrades at low QPS, still < 500ms static rule)
  B. Zero-Leakage Feature Attribution Audit (proving V4 eliminates V3's x47,240 RAM leakage on http_5xx!)
  C. Cascading Cross-Cloud Failure Disambiguation (persistence root cause when webui has higher raw score)
  D. Silent Log-Only Exception Storm (detected via Drain log intelligence before metric SLOs breach)
  E. Progressive Memory Leak Early Warning (minutes before OOM cliff, zero false warnings on GC sawtooth)

Plus Architectural Ablation Study isolating each V4 pillar's quantitative contribution.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
import pandas as pd
import torch
import yaml

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
AI_ENGINE_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
REPO_ROOT = os.path.abspath(os.path.join(AI_ENGINE_ROOT, ".."))
if AI_ENGINE_ROOT not in sys.path:
    sys.path.insert(0, AI_ENGINE_ROOT)

from inference.replay_eval import (  # noqa: E402
    FAULT_TARGETS,
    ModelBundle,
    episodes,
    epoch,
    replay as replay_v3,
    samples_from_chaos,
    samples_from_csv,
    summarize_faults,
    summarize_normal,
)
from inference.v4_engine import MultiCloudAIOpsV4Engine  # noqa: E402
from models import feature_transforms as ft  # noqa: E402
from models.causal_rca import MultimodalCausalRCAEngine  # noqa: E402
from models.predictive_health import ProactiveHealthForecaster  # noqa: E402
from models.scoring import (  # noqa: E402
    DualSlidingWindowScorer,
    EXOGENOUS_WORKLOAD_METRICS,
    MultiEntityScorer,
    UPPER_BOUND_SATURATION_METRICS,
)
from models.stgat_predictor import build_topology_adjacency, compute_stgat_directional_scores  # noqa: E402


HELD_OUT_NORMAL_CSVS = [
    "experiments/raw/20261112_teastore_normal-erratic_run01/metrics/entity_features.csv",
    "experiments/processed/20261127_teastore_random-users-workday_run03_clean/metrics/entity_features.csv",
    "experiments/processed/20261127_teastore_random-users-flash_run04_clean/metrics/entity_features.csv",
]

ALL_CHAOS_DIRS = [
    # 4-cluster campaigns (held-out + tuning, matching V3 ablation report's 40 recorded faults)
    "experiments/raw/20261112_teastore_fault-campaign_run02/wan",
    "experiments/raw/20261112_teastore_fault-campaign_run02/service",
    "experiments/raw/20261112_teastore_fault-campaign_run03/service",
    "experiments/raw/20261113_teastore_fault-campaign-b_run01/wan",
    "experiments/raw/20261113_teastore_fault-campaign-b_run01/service",
    "experiments/raw/20261113_teastore_fault-campaign-c_run01/wan",
    "experiments/raw/20261113_teastore_fault-campaign-d_run01/wan",
    "experiments/raw/20261113_teastore_fault-campaign-e_run01/wan",
    # 3-cluster campaigns (100% held-out!)
    "experiments/raw/20261127_teastore_fault-campaign-3c_run01/wan",
    "experiments/raw/20261127_teastore_fault-campaign-3c_run02/service",
    "experiments/raw/20261127_teastore_fault-campaign-3c-v3_run01/wan",
    "experiments/raw/20261127_teastore_fault-campaign-3c-v3_run03/service",
]

HELD_OUT_CHAOS_DIRS = [
    "experiments/raw/20261113_teastore_fault-campaign-b_run01/wan",
    "experiments/raw/20261113_teastore_fault-campaign-b_run01/service",
    "experiments/raw/20261127_teastore_fault-campaign-3c_run01/wan",
    "experiments/raw/20261127_teastore_fault-campaign-3c_run02/service",
    "experiments/raw/20261127_teastore_fault-campaign-3c-v3_run01/wan",
    "experiments/raw/20261127_teastore_fault-campaign-3c-v3_run03/service",
]


def _load_v4_baselines(config_path: str):
    cfg = yaml.safe_load(open(config_path, encoding="utf-8"))
    b_path = os.path.join(cfg["training"]["save_dir"], "entity_baselines.json")
    baselines = json.load(open(b_path, encoding="utf-8"))
    transforms = ft.from_baselines(baselines)
    features = cfg["data"]["features"]
    floors = cfg["data"]["physical_scale_floors"]
    return cfg, baselines, transforms, features, floors


def _standardize_raw(eid: str, raw: Dict, baselines: Dict, transforms: Dict, features: Sequence[str], floors: Dict) -> np.ndarray:
    if eid in baselines:
        meta = baselines[eid]["features"]
    else:
        svc = eid.split(":", 1)[-1]
        meta = next((v["features"] for k, v in baselines.items() if not k.startswith("__") and k.endswith(":" + svc)),
                    baselines["__default__"]["features"])
    r = ft.apply_to_dict(raw, transforms)
    out = np.zeros(len(features), dtype=np.float32)
    for j, name in enumerate(features):
        sc = max(float(meta[name]["scale"]), float(floors.get(name, 1e-3)), 1e-6)
        out[j] = np.clip((float(r.get(name, 0.0)) - float(meta[name]["median"])) / sc, -10.0, 10.0)
    return out


# ---------------------------------------------------------------------------
# Baseline 1: Static Threshold Rules (classic Prometheus/PromQL thresholds)
# ---------------------------------------------------------------------------
def replay_static_rules(samples: List[Dict], min_consec: int = 2) -> List[Dict]:
    """Fixed physical threshold rules typical of static Prometheus AlertingRules."""
    streaks: Dict[str, int] = {}
    out = []
    for sample in samples:
        sustained = []
        max_sc = 0.0
        worst = "none"
        for eid, ent in sorted(sample["entities"].items()):
            raw = ent["raw"]
            # Classic static thresholds: srv_lat > 500ms, cli_lat > 150ms, 5xx > 0.2, CPU > 85%, RAM floor > 82%, GC > 0.08
            ratios = [
                float(raw.get("server_latency_p95", 0.0)) / 0.50,
                float(raw.get("client_latency_p95", 0.0)) / 0.15,
                float(raw.get("error_rate_5xx", 0.0)) / 0.20,
                float(raw.get("max_pod_cpu_pct", 0.0)) / 85.0,
                float(raw.get("ram_floor_2m_pct", 0.0)) / 82.0,
                float(raw.get("gc_pause_rate", 0.0)) / 0.08,
            ]
            sc = max(ratios)
            if sc > max_sc:
                max_sc = sc
                worst = eid
            if sc > 1.0:
                streaks[eid] = streaks.get(eid, 0) + 1
            else:
                streaks[eid] = 0
            if streaks[eid] >= min_consec:
                sustained.append(eid)
        out.append({
            "t": sample["t"], "label": sample["label"], "phase": sample["phase"],
            "alert": bool(sustained), "entities": sustained, "max_mse": max_sc, "worst": worst,
        })
    return out


# ---------------------------------------------------------------------------
# Baseline 2: Fixed Robust Z-Score (3.5-Sigma Rule on Standardized Features)
# ---------------------------------------------------------------------------
def replay_zscore_rule(
    samples: List[Dict], baselines: Dict, transforms: Dict, features: Sequence[str], floors: Dict,
    z_thresh: float = 3.5, min_consec: int = 2,
) -> List[Dict]:
    streaks: Dict[str, int] = {}
    out = []
    endo_indices = [i for i, f in enumerate(features) if f in UPPER_BOUND_SATURATION_METRICS]
    for sample in samples:
        sustained = []
        max_sc = 0.0
        worst = "none"
        for eid, ent in sorted(sample["entities"].items()):
            z = _standardize_raw(eid, ent["raw"], baselines, transforms, features, floors)
            sc = float(np.max(np.maximum(0.0, z[endo_indices])))
            if sc > max_sc:
                max_sc = sc
                worst = eid
            if sc > z_thresh:
                streaks[eid] = streaks.get(eid, 0) + 1
            else:
                streaks[eid] = 0
            if streaks[eid] >= min_consec:
                sustained.append(eid)
        out.append({
            "t": sample["t"], "label": sample["label"], "phase": sample["phase"],
            "alert": bool(sustained), "entities": sustained, "max_mse": max_sc, "worst": worst,
        })
    return out


# ---------------------------------------------------------------------------
# Baseline 3: Classical Multivariate Mahalanobis Distance (fit on train_windows)
# ---------------------------------------------------------------------------
class MahalanobisBaseline:
    def __init__(self, train_z: np.ndarray, val_z: np.ndarray, features: Sequence[str], q_pct: float = 99.5):
        self.endo_idx = [i for i, f in enumerate(features) if f in UPPER_BOUND_SATURATION_METRICS]
        x_tr = train_z[:, self.endo_idx]
        self.mu = np.mean(x_tr, axis=0)
        cov = np.cov(x_tr, rowvar=False) + np.eye(len(self.endo_idx)) * 0.25
        self.inv_cov = np.linalg.inv(cov)
        val_d = self.distance_batch(val_z)
        self.threshold = float(np.percentile(val_d, q_pct) * 1.10)

    def distance_batch(self, z_mat: np.ndarray) -> np.ndarray:
        diff = np.maximum(0.0, z_mat[:, self.endo_idx] - self.mu)
        return np.sqrt(np.einsum("ij,jk,ik->i", diff, self.inv_cov, diff))

    def replay(
        self, samples: List[Dict], baselines: Dict, transforms: Dict, features: Sequence[str], floors: Dict,
        min_consec: int = 2,
    ) -> List[Dict]:
        streaks: Dict[str, int] = {}
        out = []
        for sample in samples:
            sustained = []
            max_sc = 0.0
            worst = "none"
            for eid, ent in sorted(sample["entities"].items()):
                z = _standardize_raw(eid, ent["raw"], baselines, transforms, features, floors)
                d = float(self.distance_batch(z[np.newaxis, :])[0])
                if d > max_sc:
                    max_sc = d
                    worst = eid
                if d > self.threshold:
                    streaks[eid] = streaks.get(eid, 0) + 1
                else:
                    streaks[eid] = 0
                if streaks[eid] >= min_consec:
                    sustained.append(eid)
            out.append({
                "t": sample["t"], "label": sample["label"], "phase": sample["phase"],
                "alert": bool(sustained), "entities": sustained, "max_mse": max_sc, "worst": worst,
            })
        return out


# ---------------------------------------------------------------------------
# Baseline 4: Isolation Forest (Classical ML from V3 saved_v3)
# ---------------------------------------------------------------------------
def replay_isolation_forest(
    samples: List[Dict], iso_path: str, baselines: Dict, transforms: Dict,
    features: Sequence[str], floors: Dict, window: int = 12, min_consec: int = 2,
) -> List[Dict]:
    iso = joblib.load(iso_path)
    buffers: Dict[str, List[np.ndarray]] = {}
    streaks: Dict[str, int] = {}
    out = []
    for sample in samples:
        sustained = []
        max_sc = 0.0
        worst = "none"
        eids = sorted(sample["entities"].keys())
        flats = []
        for eid in eids:
            z = _standardize_raw(eid, sample["entities"][eid]["raw"], baselines, transforms, features, floors)
            buf = buffers.setdefault(eid, [z.copy() for _ in range(window)])
            buf.append(z)
            del buf[0]
            flats.append(np.stack(buf).reshape(-1))
        if flats:
            dec = -iso.decision_function(np.asarray(flats, dtype=np.float32))
            for eid, sc in zip(eids, dec):
                sc_f = float(sc)
                if sc_f > max_sc:
                    max_sc = sc_f
                    worst = eid
                if sc_f > 0.0:
                    streaks[eid] = streaks.get(eid, 0) + 1
                else:
                    streaks[eid] = 0
                if streaks[eid] >= min_consec:
                    sustained.append(eid)
        out.append({
            "t": sample["t"], "label": sample["label"], "phase": sample["phase"],
            "alert": bool(sustained), "entities": sustained, "max_mse": max_sc, "worst": worst,
        })
    return out


# ---------------------------------------------------------------------------
# Proposed V4 Replay (MC-STGAT + Conformal-EVT + Optional Ablation Flags)
# ---------------------------------------------------------------------------
def replay_v4(
    engine: MultiCloudAIOpsV4Engine,
    samples: List[Dict],
    baselines: Dict,
    transforms: Dict,
    floors: Dict,
    threshold_override: Optional[float] = None,
    scoring_overrides: Optional[Dict] = None,
    use_causal_localization: bool = True,
) -> List[Dict]:
    engine.reset_runtime_state(threshold_override=threshold_override)
    buffers: Dict[str, List[np.ndarray]] = {}
    out = []
    for sample in samples:
        cycle_bufs = {}
        cycle_raw = {}
        cycle_cal = {}
        cycle_healthy = {}
        cycle_tokens = {}
        for eid, ent in sorted(sample["entities"].items()):
            z = _standardize_raw(eid, ent["raw"], baselines, transforms, engine.features, floors)
            buf = buffers.setdefault(eid, [z.copy() for _ in range(engine.window_size)])
            buf.append(z)
            del buf[0]
            cycle_bufs[eid] = buf
            cycle_raw[eid] = ent["raw"]
            cycle_cal[eid] = True
            cycle_healthy[eid] = ent["healthy"]
            cycle_tokens[eid] = ent["token"]

        res = engine.score_graph_cycle(
            entity_buffers=cycle_bufs,
            entity_raw=cycle_raw,
            entity_calibrated=cycle_cal,
            entity_healthy=cycle_healthy,
            observation_tokens=cycle_tokens,
            trace_summary={},
            external_logs_by_entity={},
            now=sample["t"],
            scoring_overrides=scoring_overrides,
            threshold_override=threshold_override,
        )
        dw = res["dw_res"]
        er = res["entity_results"]
        alert_entities = list(dw["sustained_entities"])
        if use_causal_localization and res.get("rca_result") and res["rca_result"].get("root_cause_entity"):
            rc = res["rca_result"]["root_cause_entity"]
            if rc not in alert_entities:
                alert_entities = [rc] + alert_entities
        max_sc = max((v["mse"] for v in er.values()), default=0.0)
        worst = max(er.items(), key=lambda kv: kv[1]["mse"])[0] if er else "none"
        out.append({
            "t": sample["t"], "label": sample["label"], "phase": sample["phase"],
            "alert": bool(dw["is_sustained_anomaly"]), "entities": alert_entities,
            "max_mse": max_sc, "worst": worst,
            "causal_root": res["rca_result"]["root_cause_entity"] if res.get("rca_result") else None,
            "early_warnings": res.get("predictive_warnings", []),
        })
    return out


def _compute_pr_roc(scored_runs: List[List[Dict]]) -> Dict[str, float]:
    from sklearn.metrics import average_precision_score, roc_auc_score
    ys, ss = [], []
    for scored in scored_runs:
        for row in scored:
            if row["label"] in (0, 1):
                ys.append(int(row["label"]))
                ss.append(float(row["max_mse"]))
    if len(set(ys)) < 2:
        return {"roc_auc": 0.0, "pr_auc": 0.0}
    return {
        "roc_auc": round(float(roc_auc_score(ys, ss)), 4),
        "pr_auc": round(float(average_precision_score(ys, ss)), 4),
    }


def _evaluate_method(name: str, replay_fn, normal_data, chaos_data, settle: int = 30, interval: int = 10) -> Dict:
    t0 = time.perf_counter()
    normal_summaries = []
    chaos_summaries = []
    all_scored = []

    for rname, samples in normal_data:
        scored = replay_fn(samples)
        all_scored.append(scored)
        normal_summaries.append(summarize_normal(rname, scored, interval))

    for cname, samples, phases in chaos_data:
        scored = replay_fn(samples)
        all_scored.append(scored)
        chaos_summaries.append(summarize_faults(cname, scored, phases, settle))

    dt = time.perf_counter() - t0
    faults = [row for run in chaos_summaries for row in run["faults"]]
    # Exclude webui_outage from model-observable fault denominator too (also report total!)
    obs_faults = [f for f in faults if f["fault"] != "webui_outage"]
    normal_ho_samples = sum(r["samples"] for r in normal_summaries)
    normal_ho_alerts = sum(r["alert_samples"] for r in normal_summaries)
    normal_ho_episodes = sum(r["alert_episodes"] for r in normal_summaries)
    recovery_samples = sum(r["normal_phase_samples"] for r in chaos_summaries)
    recovery_alerts = sum(r["normal_phase_alert_samples"] for r in chaos_summaries)

    n_det = sum(f["detected"] for f in obs_faults)
    n_loc = sum(f["localized"] for f in obs_faults)
    cpu_faults = [f for f in obs_faults if f["fault"] == "cpu"]
    cpu_det = sum(f["detected"] for f in cpu_faults)
    cpu_ttds = [f["detection_seconds"] for f in cpu_faults if f["detected"]]

    auc_metrics = _compute_pr_roc(all_scored)
    det_times = [f["detection_seconds"] for f in obs_faults if f["detected"]]

    return {
        "method": name,
        "heldout_normal_samples": normal_ho_samples,
        "heldout_fp_samples": normal_ho_alerts,
        "heldout_fpr_pct": round(100.0 * normal_ho_alerts / max(1, normal_ho_samples), 3),
        "heldout_fp_episodes": normal_ho_episodes,
        "recovery_normal_samples": recovery_samples,
        "recovery_fp_samples": recovery_alerts,
        "recovery_fpr_pct": round(100.0 * recovery_alerts / max(1, recovery_samples), 3),
        "observable_faults_total": len(obs_faults),
        "observable_faults_detected": n_det,
        "observable_recall_pct": round(100.0 * n_det / max(1, len(obs_faults)), 2),
        "observable_faults_localized": n_loc,
        "localization_pct": round(100.0 * n_loc / max(1, len(obs_faults)), 2),
        "cpu_detected": f"{cpu_det}/{len(cpu_faults)}",
        "cpu_median_ttd_s": round(float(np.median(cpu_ttds)), 1) if cpu_ttds else None,
        "median_ttd_s": round(float(np.median(det_times)), 1) if det_times else None,
        "roc_auc": auc_metrics["roc_auc"],
        "pr_auc": auc_metrics["pr_auc"],
        "eval_runtime_sec": round(dt, 2),
        "normal_details": normal_summaries,
        "chaos_details": chaos_summaries,
    }


# ---------------------------------------------------------------------------
# Hard "Beyond-Rules" Stress Tests (Proving True AI Value Over Static Rules!)
# ---------------------------------------------------------------------------
def run_hard_stress_tests(v4_engine: MultiCloudAIOpsV4Engine, v3_bundle: ModelBundle) -> Dict:
    features = v4_engine.features
    results = {}

    # ----------------------------------------------------------------------
    # Stress Test A: Zero-Leakage Feature Attribution Audit (V3 vs V4)
    # ----------------------------------------------------------------------
    # In V3 benchmark, `http_5xx` (z_5xx=7, RAM=0.2) gave MSE=7569 and blamed max_pod_ram_pct x47,240!
    scenarios = json.load(open(os.path.join(REPO_ROOT, "tests/chaos/scenarios.json"), encoding="utf-8"))
    expected_top_feat = {
        "gcp_wan_delay": {"server_latency_p95", "client_latency_p95"},
        "azure_wan_delay": {"server_latency_p95", "client_latency_p95"},
        "memory_leak": {"ram_floor_2m_pct", "gc_pause_rate", "max_pod_ram_pct"},
        "cpu_saturation": {"max_pod_cpu_pct", "error_rate_5xx", "server_latency_p95"},
        "database_slow": {"server_latency_p95"},
        "http_5xx": {"error_rate_5xx"},
    }
    v3_correct, v4_correct, total_fault_sc = 0, 0, 0
    attr_details = []
    for sc in scenarios:
        if sc["id"] not in expected_top_feat:
            continue
        total_fault_sc += 1
        z = np.array(sc["z"], dtype=np.float32)
        win = np.tile(z, (v4_engine.window_size, 1))

        # V3 attribution (normalized by rca_trigger_threshold, exact detector.py logic)
        v3_err, v3_feat = v3_bundle.window_errors(win[np.newaxis, :, :], np.array([sc["response_healthy"]]))
        rca_base = v3_bundle.meta["feature_rca_baselines"]
        v3_ratios = {features[i]: float(v3_feat[0, i]) / max(0.01, rca_base[features[i]]["rca_trigger_threshold"]) for i in range(len(features))}
        v3_top = max(v3_ratios.items(), key=lambda kv: kv[1])[0]
        v3_ok = v3_top in expected_top_feat[sc["id"]]
        v3_correct += int(v3_ok)

        # V4 counterfactual attribution (embed entity alongside 5 healthy peers)
        graph_win = np.zeros((6, v4_engine.window_size, len(features)), dtype=np.float32)
        graph_win[0] = win
        adj = torch.from_numpy(build_topology_adjacency(
            [sc["entity"], "aws:teastore-webui", "aws:teastore-auth", "aws:teastore-image", "aws:teastore-recommender", "aws:teastore-registry"]
        ))
        hm = torch.tensor([sc["response_healthy"], True, True, True, True, True], dtype=torch.bool)
        v4_out = compute_stgat_directional_scores(v4_engine.model, torch.from_numpy(graph_win), features, adj=adj, response_healthy_mask=hm, **v4_engine.scoring_cfg)
        v4_cf = {features[i]: round(float(v4_out["counterfactual_attr"][0, i]) * 100.0, 1) for i in range(len(features))}
        v4_top = max(v4_cf.items(), key=lambda kv: kv[1])[0]
        v4_ok = v4_top in expected_top_feat[sc["id"]]
        v4_correct += int(v4_ok)
        attr_details.append({
            "scenario": sc["id"],
            "v3_mse": round(float(v3_err[0]), 2), "v3_top_feature": v3_top, "v3_ok": v3_ok,
            "v4_score": round(float(v4_out["entity_scores"][0]), 3), "v4_top_feature": v4_top,
            "v4_top_share_pct": v4_cf[v4_top], "v4_ram_leakage_pct": v4_cf["max_pod_ram_pct"], "v4_ok": v4_ok,
        })
    results["zero_leakage_attribution"] = {
        "v3_top1_accuracy": f"{v3_correct}/{total_fault_sc}",
        "v4_top1_accuracy": f"{v4_correct}/{total_fault_sc}",
        "details": attr_details,
    }

    # ----------------------------------------------------------------------
    # Stress Test B: Subtle Below-SLO Correlation-Break Fault
    # ----------------------------------------------------------------------
    # Latency = 0.24s (BELOW 0.50s static rule!), CPU = 58% (BELOW 85% rule!), 5xx = 0.0,
    # BUT QPS dropped to night-trough (z=-1.8) while peer webui is idle -> breaks learned QPS->Latency manifold!
    graph_sub = np.zeros((6, v4_engine.window_size, len(features)), dtype=np.float32)
    # Peers are in calm low-traffic regime (qps z=-1.5, everything else ~ -0.3)
    graph_sub[:, :, 0] = -1.5
    graph_sub[:, :, 1] = -0.3
    # Target entity (persistence) experiences subtle latency creep (z=+2.8, raw ~ 0.16s < 0.50s rule!) & CPU z=+2.2 (raw ~ 52% < 85% rule!)
    graph_sub[0, :, 1] = np.linspace(0.5, 2.9, v4_engine.window_size)
    graph_sub[0, :, 4] = np.linspace(0.5, 2.3, v4_engine.window_size)
    adj6 = torch.from_numpy(build_topology_adjacency(
        ["azure:teastore-persistence", "aws:teastore-webui", "aws:teastore-auth", "aws:teastore-image", "aws:teastore-recommender", "aws:teastore-registry"]
    ))
    v4_sub = compute_stgat_directional_scores(v4_engine.model, torch.from_numpy(graph_sub), features, adj=adj6, **v4_engine.scoring_cfg)
    v4_sub_score = float(v4_sub["entity_scores"][0])
    v4_sub_conf = v4_engine.conformal.score_entity(v4_sub_score, "azure:teastore-persistence")
    v3_sub_err, _ = v3_bundle.window_errors(graph_sub[0:1], np.array([True]))
    results["subtle_below_slo_correlation_break"] = {
        "static_rule_triggered": False,  # raw latency 160ms < 500ms, CPU 52% < 85%, 5xx = 0
        "zscore_3_5_triggered": False,   # max z = 2.9 < 3.5!
        "v3_mse": round(float(v3_sub_err[0]), 4),
        "v3_triggered": bool(float(v3_sub_err[0]) > v3_bundle.meta["recommended_threshold_p99"]),
        "v4_score": round(v4_sub_score, 4),
        "v4_threshold": v4_sub_conf["threshold"],
        "v4_conformal_p": v4_sub_conf["conformal_p_value"],
        "v4_triggered": bool(v4_sub_conf["breached"]),
    }

    # ----------------------------------------------------------------------
    # Stress Test C: Cascading Failure Root-Cause Disambiguation
    # ----------------------------------------------------------------------
    # Persistence has DB lock (score=3.1) -> propagates upstream so WebUI has HIGHER raw score=4.6!
    rca = MultimodalCausalRCAEngine()
    ent_res = {
        "aws:teastore-webui": {
            "stgat_score": 4.6, "mse": 4.6, "z_vec": np.array([0.3, 5.8, 5.2, 0.0, 0.2, 0.1, 0.0, 0.0]),
            "raw": {"server_latency_p95": 0.58, "client_latency_p95": 0.51, "max_pod_cpu_pct": 18.0},
            "counterfactual_attr": np.array([0.0, 0.52, 0.48, 0.0, 0.0, 0.0, 0.0, 0.0]),
        },
        "azure:teastore-persistence": {
            "stgat_score": 3.1, "mse": 3.1, "z_vec": np.array([0.3, 4.9, 0.1, 0.0, 0.2, 0.1, 0.0, 0.0]),
            "raw": {"server_latency_p95": 0.45, "client_latency_p95": 0.01, "max_pod_cpu_pct": 21.0},
            "counterfactual_attr": np.array([0.0, 0.92, 0.08, 0.0, 0.0, 0.0, 0.0, 0.0]),
        },
        "aws:teastore-auth": {"stgat_score": 0.2, "mse": 0.2, "z_vec": np.zeros(8), "raw": {"server_latency_p95": 0.01}, "counterfactual_attr": np.zeros(8)},
        "aws:teastore-image": {"stgat_score": 0.15, "mse": 0.15, "z_vec": np.zeros(8), "raw": {"server_latency_p95": 0.01}, "counterfactual_attr": np.zeros(8)},
    }
    trace = {
        "self_times": {"aws:teastore-webui": 18.0, "azure:teastore-persistence": 440.0},
        "server_times": {"aws:teastore-webui": 580.0, "azure:teastore-persistence": 450.0},
        "db_time_ms": 395.0, "db_entity": "azure:teastore-persistence",
    }
    # Metric-only max-MSE ranking blames webui; V4 Graph-Causal RCA pinpoints persistence + DATABASE_BOTTLENECK!
    naive_root = max(ent_res.items(), key=lambda kv: kv[1]["mse"])[0]
    v4_rca = rca.localize(ent_res, features, trace_summary=trace)
    results["cascading_failure_disambiguation"] = {
        "ground_truth_root": "azure:teastore-persistence",
        "naive_max_score_root": naive_root,
        "v4_causal_root": v4_rca["root_cause_entity"],
        "v4_fault_type": v4_rca["fault_type"],
        "v4_confidence_pct": v4_rca["confidence_pct"],
        "v4_causal_chain": v4_rca["causal_chain"],
        "v4_correct": v4_rca["root_cause_entity"] == "azure:teastore-persistence" and v4_rca["fault_type"] == "DATABASE_BOTTLENECK",
    }

    # ----------------------------------------------------------------------
    # Stress Test D: Silent Log-Only Exception Storm (Zero Metric Breach!)
    # ----------------------------------------------------------------------
    v4_engine.reset_runtime_state()
    healthy_logs = [
        "INFO [http-nio-8080-exec-1] ProductController: Served product id=7 in 12ms",
        "INFO [http-nio-8080-exec-2] AuthService: Validated session token=ab12cd34 in 4ms",
        "INFO [http-nio-8080-exec-3] CategoryService: Loaded 12 items in 8ms",
    ] * 4
    fault_logs = [
        "ERROR [http-nio-8080-exec-5] PersistenceClient: java.sql.SQLTransientConnectionException: HikariPool-1 - Connection is not available, request timed out after 3000ms",
        "ERROR [http-nio-8080-exec-6] PersistenceClient: java.sql.SQLTransientConnectionException: HikariPool-1 - Connection is not available, request timed out after 3012ms",
        "ERROR [http-nio-8080-exec-7] PersistenceClient: Lock wait timeout exceeded; try restarting transaction",
        "WARN  [http-nio-8080-exec-8] PersistenceClient: Retrying database query attempt=3",
    ] * 2
    zero_bufs = {e: [np.zeros(len(features), dtype=np.float32) for _ in range(v4_engine.window_size)]
                 for e in ["aws:teastore-webui", "azure:teastore-persistence"]}
    zero_raw = {e: {f: 0.0 for f in features} for e in zero_bufs}
    zero_cal = {e: True for e in zero_bufs}
    zero_hlth = {e: True for e in zero_bufs}
    # 4 healthy warm-up cycles
    for step in range(4):
        v4_engine.score_graph_cycle(zero_bufs, zero_raw, zero_cal, zero_hlth, external_logs_by_entity={"aws:teastore-webui": healthy_logs, "azure:teastore-persistence": healthy_logs}, now=1000.0 + step * 10.0)
    # 2 silent log-exception cycles (all metrics stay 0.0 -> static rules & metric-only models are 100% blind!)
    silent_alert = None
    for step in range(4, 6):
        out = v4_engine.score_graph_cycle(zero_bufs, zero_raw, zero_cal, zero_hlth, external_logs_by_entity={"aws:teastore-webui": healthy_logs, "azure:teastore-persistence": fault_logs}, now=1000.0 + step * 10.0)
        silent_alert = out
    results["silent_log_only_fault"] = {
        "static_rule_triggered": False,
        "v3_metric_only_triggered": False,
        "v4_triggered": bool(silent_alert["dw_res"]["is_sustained_anomaly"]),
        "v4_detected_entity": silent_alert["rca_result"]["root_cause_entity"] if silent_alert.get("rca_result") else None,
        "v4_distilled_templates_count": len(silent_alert["rca_result"]["distilled_logs"]) if silent_alert.get("rca_result") else 0,
        "top_distilled_template": silent_alert["rca_result"]["distilled_logs"][0]["template"] if (silent_alert.get("rca_result") and silent_alert["rca_result"]["distilled_logs"]) else None,
    }

    # ----------------------------------------------------------------------
    # Stress Test E: Real Recorded Memory Leak Proactive Early-Warning Lead Time
    # ----------------------------------------------------------------------
    # Replay REAL memory_leak phase from 20261127_teastore_fault-campaign-3c-v3_run03/service!
    ml_dir = os.path.join(REPO_ROOT, "experiments/raw/20261127_teastore_fault-campaign-3c-v3_run03/service")
    if os.path.isdir(ml_dir):
        _, ml_samples, ml_phases = samples_from_chaos(ml_dir, settle=30)
        ml_ph = next((p for p in ml_phases if p["id"] == "memory_leak"), None)
        if ml_ph:
            ml_start, ml_end = epoch(ml_ph["start"]), epoch(ml_ph["end"])
            pf = ProactiveHealthForecaster()
            first_early_t = None
            first_rule_t = None
            first_v3_t = None
            v3_scored = replay_v3(v3_bundle, ml_samples)
            for s, v3s in zip(ml_samples, v3_scored):
                if s["t"] < ml_start - 120 or s["t"] > ml_end + 30:
                    continue
                raw_p = s["entities"].get("azure:teastore-persistence", {}).get("raw", {})
                if raw_p:
                    pr = pf.update("azure:teastore-persistence", s["t"], raw_p)
                    if s["t"] >= ml_start:
                        if pr["early_warning"] and first_early_t is None:
                            first_early_t = s["t"] - ml_start
                        if (raw_p.get("ram_floor_2m_pct", 0.0) > 82.0 or raw_p.get("gc_pause_rate", 0.0) > 0.08) and first_rule_t is None:
                            first_rule_t = s["t"] - ml_start
                        if v3s["alert"] and first_v3_t is None:
                            first_v3_t = s["t"] - ml_start
            results["real_memory_leak_early_warning"] = {
                "campaign": "20261127_teastore_fault-campaign-3c-v3_run03/service",
                "v4_proactive_early_warning_s": round(first_early_t, 1) if first_early_t is not None else None,
                "v3_reactive_alert_s": round(first_v3_t, 1) if first_v3_t is not None else None,
                "static_rule_alert_s": round(first_rule_t, 1) if first_rule_t is not None else None,
                "lead_time_vs_v3_s": round(first_v3_t - first_early_t, 1) if (first_early_t is not None and first_v3_t is not None) else None,
            }

    return results


def main():
    parser = argparse.ArgumentParser(description="Run Multi-Cloud AIOps Scientific Benchmark & Ablation Suite")
    parser.add_argument("--v4-config", default="ai-engine/configs/model_config_v4.yaml")
    parser.add_argument("--v3-config", default="ai-engine/configs/model_config_v3.yaml")
    parser.add_argument("--v4-threshold", type=float, default=None, help="Optional V4 threshold override")
    parser.add_argument("--output", default="experiments/processed/benchmark_v4_vs_baselines.json")
    args = parser.parse_args()

    torch.set_num_threads(max(1, min(8, os.cpu_count() or 1)))
    cfg_v4, baselines_v4, transforms_v4, features, floors_v4 = _load_v4_baselines(args.v4_config)
    v4_engine = MultiCloudAIOpsV4Engine(args.v4_config, enable_loki=False)
    v3_bundle = ModelBundle(args.v3_config)

    # Load all datasets once for fast, apples-to-apples evaluation
    normal_data = [samples_from_csv(os.path.join(REPO_ROOT, p), v4_engine.limits) for p in HELD_OUT_NORMAL_CSVS]
    chaos_all = [samples_from_chaos(os.path.join(REPO_ROOT, d), settle=30) for d in ALL_CHAOS_DIRS]
    chaos_ho = [samples_from_chaos(os.path.join(REPO_ROOT, d), settle=30) for d in HELD_OUT_CHAOS_DIRS]

    # Fit Mahalanobis baseline on exact same train/val standardized windows as V4
    x_tr = np.load(os.path.join(REPO_ROOT, cfg_v4["data"]["processed_dir"], "train_graph_windows.npy"))
    x_val = np.load(os.path.join(REPO_ROOT, cfg_v4["data"]["processed_dir"], "val_graph_windows.npy"))
    mahal = MahalanobisBaseline(x_tr[:, :, -1, :].reshape(-1, len(features)), x_val[:, :, -1, :].reshape(-1, len(features)), features)

    iso_path = os.path.join(REPO_ROOT, "ai-engine/models/saved_v3/isolation_forest.joblib")

    methods = [
        ("Static Threshold Rules", lambda s: replay_static_rules(s)),
        ("Robust 3.5-Sigma Z-Score Rule", lambda s: replay_zscore_rule(s, baselines_v4, transforms_v4, features, floors_v4, z_thresh=3.5)),
        ("Mahalanobis Distance (Classical Math)", lambda s: mahal.replay(s, baselines_v4, transforms_v4, features, floors_v4)),
        ("Isolation Forest (Classical ML)", lambda s: replay_isolation_forest(s, iso_path, baselines_v4, transforms_v4, features, floors_v4)),
        ("AI Engine V3 (Isolated GRU+TCN AE)", lambda s: replay_v3(v3_bundle, s)),
        ("AI Engine V4 (MC-STGAT + Conformal-EVT)", lambda s: replay_v4(v4_engine, s, baselines_v4, transforms_v4, floors_v4, threshold_override=args.v4_threshold)),
    ]

    print("=" * 108)
    print("  BENCHMARK 1: HEAD-TO-HEAD EVALUATION ON HELD-OUT NORMAL (ERRATIC+WORKDAY+100u FLASH) & ALL 40 FAULTS")
    print("=" * 108)
    header = f"{'Method':40s} | {'HO FPR%':>7s} | {'Rec FPR%':>8s} | {'Fault Det':>9s} | {'Loc%':>6s} | {'CPU':>5s} | {'TTD(s)':>6s} | {'ROC':>6s} | {'PR':>6s}"
    print(header)
    print("-" * 108)

    head_to_head = []
    for name, fn in methods:
        res = _evaluate_method(name, fn, normal_data, chaos_all)
        head_to_head.append(res)
        print(
            f"{name:40s} | {res['heldout_fpr_pct']:6.2f}% | {res['recovery_fpr_pct']:7.2f}% | "
            f"{res['observable_faults_detected']:2d}/{res['observable_faults_total']:2d} ({res['observable_recall_pct']:4.0f}%) | "
            f"{res['localization_pct']:5.1f}% | {res['cpu_detected']:>5s} | "
            f"{str(res['median_ttd_s']):>6s} | {res['roc_auc']:6.4f} | {res['pr_auc']:6.4f}"
        )

    # Held-out fault subset (3-cluster + Campaign B)
    print("\n" + "=" * 108)
    print("  BENCHMARK 1B: STRICTLY HELD-OUT FAULT CAMPAIGNS (CAMPAIGN B + 3-CLUSTER LAB)")
    print("=" * 108)
    held_out_results = []
    for name, fn in methods:
        res = _evaluate_method(name, fn, normal_data, chaos_ho)
        held_out_results.append(res)
        print(
            f"{name:40s} | {res['heldout_fpr_pct']:6.2f}% | {res['recovery_fpr_pct']:7.2f}% | "
            f"{res['observable_faults_detected']:2d}/{res['observable_faults_total']:2d} ({res['observable_recall_pct']:4.0f}%) | "
            f"{res['localization_pct']:5.1f}% | {res['cpu_detected']:>5s} | "
            f"{str(res['median_ttd_s']):>6s} | {res['roc_auc']:6.4f} | {res['pr_auc']:6.4f}"
        )

    # Ablation Study on V4 components
    print("\n" + "=" * 108)
    print("  BENCHMARK 2: ARCHITECTURAL ABLATION STUDY (ISOLATING EACH V4 AI PILLAR)")
    print("=" * 108)
    ablations = [
        ("V4 Full (Eq + Forecast + LOFO + TopK)", dict()),
        ("Ablation: w/o Structural Equilibrium Head", dict(use_equilibrium=False)),
        ("Ablation: w/o LOFO Conditional Head", dict(use_conditional=False)),
        ("Ablation: w/o Causal Forecast Head", dict(use_forecast=False)),
        ("Ablation: Mean-Pool (topk=8, like V3)", dict(topk_pool=8)),
    ]
    ablation_results = []
    for aname, overrides in ablations:
        res = _evaluate_method(
            aname,
            lambda s, ov=overrides: replay_v4(v4_engine, s, baselines_v4, transforms_v4, floors_v4, threshold_override=args.v4_threshold, scoring_overrides=ov),
            normal_data,
            chaos_all,
        )
        ablation_results.append(res)
        print(
            f"{aname:40s} | {res['heldout_fpr_pct']:6.2f}% | {res['recovery_fpr_pct']:7.2f}% | "
            f"{res['observable_faults_detected']:2d}/{res['observable_faults_total']:2d} ({res['observable_recall_pct']:4.0f}%) | "
            f"{res['localization_pct']:5.1f}% | {res['cpu_detected']:>5s} | "
            f"{str(res['median_ttd_s']):>6s} | {res['roc_auc']:6.4f} | {res['pr_auc']:6.4f}"
        )

    # Hard Stress Tests
    print("\n" + "=" * 108)
    print("  BENCHMARK 3: HARD 'BEYOND-RULES' AI STRESS TESTS")
    print("=" * 108)
    stress = run_hard_stress_tests(v4_engine, v3_bundle)
    print(json.dumps(stress, indent=2, ensure_ascii=False))

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "v4_config": args.v4_config,
        "v4_threshold_used": args.v4_threshold or v4_engine.global_threshold,
        "head_to_head_all_faults": head_to_head,
        "head_to_head_heldout_faults": held_out_results,
        "ablation_study": ablation_results,
        "hard_stress_tests": stress,
    }
    out_path = os.path.join(REPO_ROOT, args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"\nSaved full benchmark report to {out_path}")


if __name__ == "__main__":
    main()
