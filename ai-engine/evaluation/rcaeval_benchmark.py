#!/usr/bin/env python3.12
"""
External Peer-Reviewed Public Benchmark Evaluator: RCAEval (WWW'25 / ASE'24).

Downloads a reproducible stratified slice of real multimodal microservice incidents
from HuggingFace `phamquiluan/RCAEval` (RE2-OB Online Boutique, RE2-SS Sock Shop,
and RE3-OB Code-Level Faults — Metrics + Logs + Traces!) and benchmarks our
general-purpose Multimodal Graph-Causal RCA Engine (`MC-CausalRCA`) against:
  1. Static 3-Sigma Rule (max univariate z-score over metrics)
  2. Metrics-Only BARO-style Robust Shift (no logs, no traces, no causal graph)
  3. Metrics + Drain Log Intelligence (multimodal without traces)
  4. Metrics + Trace Call-Graph Causal PageRank (no logs)
  5. Full Multimodal MC-CausalRCA V4 (Metrics + Drain Logs + Trace Causal Graph)

Reports standard RCAEval paper metrics: AC@1, AC@3, AC@5, Avg@5 across fault categories!
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
import urllib.request
from typing import Dict, List, Sequence

import numpy as np
import pandas as pd

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
AI_ENGINE_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
REPO_ROOT = os.path.abspath(os.path.join(AI_ENGINE_ROOT, ".."))
if AI_ENGINE_ROOT not in sys.path:
    sys.path.insert(0, AI_ENGINE_ROOT)

from models.causal_rca import localize_multimodal_rcaeval_case, robust_change_point_score  # noqa: E402

HF_BASE = "https://huggingface.co/datasets/phamquiluan/RCAEval/resolve/main"
DATA_DIR = os.path.join(AI_ENGINE_ROOT, "data", "external", "rcaeval")


def download_case(case_id: str, include_traces: bool = True) -> str:
    case_dir = os.path.join(DATA_DIR, case_id)
    os.makedirs(case_dir, exist_ok=True)
    files = ["inject_time.txt", "metrics.parquet", "logs.parquet"]
    if include_traces:
        files.append("traces.parquet")
    for fn in files:
        dst = os.path.join(case_dir, fn)
        if not os.path.isfile(dst) or os.path.getsize(dst) == 0:
            urllib.request.urlretrieve(f"{HF_BASE}/{case_id}/{fn}", dst)
    return case_dir


def select_stratified_cases(datasets: Sequence[str], max_per_fault: int = 2) -> pd.DataFrame:
    idx_path = os.path.join(DATA_DIR, "cases.parquet")
    if not os.path.isfile(idx_path):
        os.makedirs(DATA_DIR, exist_ok=True)
        urllib.request.urlretrieve(f"{HF_BASE}/cases.parquet", idx_path)
    df = pd.read_parquet(idx_path)
    sub = df[df["dataset"].isin(datasets)].copy()
    picked = []
    for (ds, ft), grp in sub.groupby(["dataset", "fault"], sort=True):
        # Spread across distinct services where available
        grp = grp.sort_values(["repetition", "root_cause_service"])
        picked.append(grp.head(max_per_fault))
    return pd.concat(picked, ignore_index=True)


def naive_3sigma_rca(metrics_df: pd.DataFrame, inject_time: float) -> List[str]:
    """Static rule baseline: rank services by raw max |z-score| using classical mean/std."""
    time_col = "time" if "time" in metrics_df.columns else metrics_df.columns[0]
    ts = metrics_df[time_col].to_numpy(dtype=np.float64)
    n_mask = (ts >= inject_time - 300) & (ts < inject_time - 5)
    f_mask = (ts >= inject_time) & (ts <= inject_time + 180)
    if n_mask.sum() < 10:
        n_mask = ts < inject_time
    if f_mask.sum() < 5:
        f_mask = ts >= inject_time

    svc_scores: Dict[str, float] = {}
    for col in metrics_df.columns:
        if col == time_col or "_" not in col:
            continue
        svc = col.split("_", 1)[0]
        if svc in ("node", "cluster", "system"):
            continue
        vals = metrics_df[col].to_numpy(dtype=np.float64)
        nv, fv = vals[n_mask], vals[f_mask]
        nv = nv[np.isfinite(nv)]
        fv = fv[np.isfinite(fv)]
        if len(nv) < 3 or len(fv) < 1:
            continue
        mu, sd = float(np.mean(nv)), max(float(np.std(nv)), 1e-4)
        z_max = float(np.max(np.abs(fv - mu)) / sd)
        svc_scores[svc] = max(svc_scores.get(svc, 0.0), z_max)
    return [s for s, _ in sorted(svc_scores.items(), key=lambda kv: kv[1], reverse=True)]


def _match_gt(ranked: List[str], gt_service: str) -> int:
    gt = gt_service.strip().lower()
    gt_base = gt[:-7] if gt.endswith("service") else gt
    for pos, svc in enumerate(ranked, start=1):
        sl = svc.strip().lower()
        s_base = sl[:-7] if sl.endswith("service") else sl
        if sl == gt or s_base == gt_base or gt in sl or sl in gt:
            return pos
    return 999


def summarize_ranks(ranks: List[int]) -> Dict[str, float]:
    n = max(1, len(ranks))
    ac1 = sum(r <= 1 for r in ranks) / n
    ac3 = sum(r <= 3 for r in ranks) / n
    ac5 = sum(r <= 5 for r in ranks) / n
    # Avg@5 = mean of AC@1..AC@5 (official RCAEval metric!)
    avg5 = float(np.mean([sum(r <= k for r in ranks) / n for k in range(1, 6)]))
    mrr = float(np.mean([1.0 / r if r < 999 else 0.0 for r in ranks]))
    return {
        "cases": len(ranks),
        "AC@1": round(ac1 * 100.0, 2),
        "AC@3": round(ac3 * 100.0, 2),
        "AC@5": round(ac5 * 100.0, 2),
        "Avg@5": round(avg5 * 100.0, 2),
        "MRR": round(mrr, 4),
    }


def main():
    parser = argparse.ArgumentParser(description="Benchmark MC-CausalRCA V4 on External Public RCAEval (RE2 + RE3)")
    parser.add_argument("--datasets", nargs="+", default=["RE2-OB", "RE2-SS", "RE3-OB"])
    parser.add_argument("--max-per-fault", type=int, default=3, help="Stratified cases per (dataset, fault) pair")
    parser.add_argument("--output", default="experiments/processed/benchmark_rcaeval_multimodal.json")
    args = parser.parse_args()

    t0 = time.time()
    cases_df = select_stratified_cases(args.datasets, max_per_fault=args.max_per_fault)
    print(f"Selected {len(cases_df)} stratified multimodal RCAEval cases across {args.datasets}. Downloading missing files...", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(download_case, row["case"], True): row["case"] for _, row in cases_df.iterrows()}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            done += 1
            try:
                fut.result()
            except Exception as err:
                print(f"  [Warning] Failed downloading {futs[fut]}: {err}", flush=True)
            if done % 10 == 0 or done == len(futs):
                print(f"  Downloaded {done}/{len(futs)} cases...", flush=True)

    configs = [
        ("Static 3-Sigma Rule (Mean/Std)", "3sigma"),
        ("Metrics-Only Robust Shift (BARO-style)", dict(use_metrics=True, use_logs=False, use_traces=False, use_causal_graph=False)),
        ("Metrics + Drain Logs (No Traces)", dict(use_metrics=True, use_logs=True, use_traces=False, use_causal_graph=False)),
        ("Metrics + Trace Causal Graph (No Logs)", dict(use_metrics=True, use_logs=False, use_traces=True, use_causal_graph=True)),
        ("Full Multimodal MC-CausalRCA V4 (M+L+T+Graph)", dict(use_metrics=True, use_logs=True, use_traces=True, use_causal_graph=True)),
    ]

    ranks_by_method: Dict[str, List[int]] = {name: [] for name, _ in configs}
    ranks_by_dataset: Dict[str, Dict[str, List[int]]] = {ds: {name: [] for name, _ in configs} for ds in args.datasets}
    per_case_log = []

    for _, row in cases_df.iterrows():
        cid = row["case"]
        ds = row["dataset"]
        gt = row["root_cause_service"]
        cdir = os.path.join(DATA_DIR, cid)
        m_path = os.path.join(cdir, "metrics.parquet")
        if not os.path.isfile(m_path):
            continue
        inj = float(open(os.path.join(cdir, "inject_time.txt")).read().strip())
        m_df = pd.read_parquet(m_path)
        l_df = pd.read_parquet(os.path.join(cdir, "logs.parquet")) if os.path.isfile(os.path.join(cdir, "logs.parquet")) else None
        t_df = pd.read_parquet(os.path.join(cdir, "traces.parquet")) if os.path.isfile(os.path.join(cdir, "traces.parquet")) else None

        case_entry = {"case": cid, "dataset": ds, "fault": row["fault"], "gt": gt, "ranks": {}}
        for name, cfg_val in configs:
            if cfg_val == "3sigma":
                ranked = naive_3sigma_rca(m_df, inj)
            else:
                res = localize_multimodal_rcaeval_case(m_df, inj, l_df, t_df, **cfg_val)
                ranked = res["ranked_services"]
            rk = _match_gt(ranked, gt)
            ranks_by_method[name].append(rk)
            ranks_by_dataset[ds][name].append(rk)
            case_entry["ranks"][name] = rk
            if name.startswith("Full Multimodal"):
                case_entry["v4_top3"] = ranked[:3]
        per_case_log.append(case_entry)

    print("\n" + "=" * 96)
    print(f"  EXTERNAL PUBLIC BENCHMARK: RCAEval ({len(per_case_log)} Multimodal Cases: {', '.join(args.datasets)})")
    print("=" * 96)
    print(f"{'Method':48s} | {'AC@1':>7s} | {'AC@3':>7s} | {'AC@5':>7s} | {'Avg@5':>7s} | {'MRR':>6s}")
    print("-" * 96)
    overall_summary = {}
    for name, _ in configs:
        st = summarize_ranks(ranks_by_method[name])
        overall_summary[name] = st
        print(f"{name:48s} | {st['AC@1']:6.1f}% | {st['AC@3']:6.1f}% | {st['AC@5']:6.1f}% | {st['Avg@5']:6.1f}% | {st['MRR']:6.4f}")

    ds_summary = {}
    for ds in args.datasets:
        ds_summary[ds] = {}
        print(f"\n--- Breakdown: {ds} ---")
        for name, _ in configs:
            st = summarize_ranks(ranks_by_dataset[ds][name])
            ds_summary[ds][name] = st
            print(f"  {name:46s} | AC@1={st['AC@1']:5.1f}% | AC@3={st['AC@3']:5.1f}% | Avg@5={st['Avg@5']:5.1f}%")

    out_payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "runtime_sec": round(time.time() - t0, 1),
        "datasets": list(args.datasets),
        "total_cases": len(per_case_log),
        "overall": overall_summary,
        "by_dataset": ds_summary,
        "cases": per_case_log,
    }
    out_path = os.path.join(REPO_ROOT, args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out_payload, f, indent=2)
    print(f"\nSaved RCAEval benchmark to {out_path} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
