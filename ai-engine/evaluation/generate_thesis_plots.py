#!/usr/bin/env python3.12
"""
Generate Publication-Quality Thesis Figures from Empirical V4 Benchmarks.

Reads immutable JSON outputs in `experiments/processed/` and generates high-DPI (200 DPI)
figures in `experiments/reports/figures/`:
  1. `fig1_head_to_head_lab.png`: Held-Out ROC-AUC, PR-AUC, Held-Out FPR%, and Recovery-Phase Tail FPR%
     across Static Rules, 3.5-Sigma, Mahalanobis, Isolation Forest, V3, and V4.
  2. `fig2_iterative_ablation.png`: Iterative Engineering Progression (V3 -> V4.0 -> V4.1 -> V4.2)
     and Architectural Ablation Study isolating Structural Equilibrium, LOFO, Forecast, and Top-K Pooling.
  3. `fig3_rcaeval_multimodal.png`: External Public Peer-Reviewed Benchmark (RCAEval, 69 incidents across
     Online Boutique, Sock Shop, Train Ticket 41-service graph, and Code-Level RE3-OB).
  4. `fig4_zero_leakage_attribution.png`: V3 Reconstruction Error Leakage vs V4 Zero-Leakage Counterfactual
     Attribution across 6 canonical fault types.
"""

from __future__ import annotations

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
OUT_DIR = os.path.join(REPO_ROOT, "experiments", "reports", "figures")
os.makedirs(OUT_DIR, exist_ok=True)

plt.rcParams.update({
    "font.size": 10,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.grid": True,
    "grid.alpha": 0.25,
    "figure.facecolor": "white",
})


def plot_fig1_head_to_head(final_data: dict):
    ho = final_data["head_to_head_heldout_faults"]
    short_names = [
        "Static\nRules",
        "3.5-Sigma\nZ-Score",
        "Mahalanobis\nDistance",
        "Isolation\nForest",
        "AI V3\n(GRU+TCN)",
        "AI V4.6\n(MC-STGAT)",
    ]
    colors = ["#7f8c8d", "#95a5a6", "#3498db", "#e67e22", "#9b59b6", "#16a085"]

    roc = [m["roc_auc"] for m in ho]
    pr = [m["pr_auc"] for m in ho]
    ho_fpr = [m["heldout_fpr_pct"] for m in ho]
    rec_fpr = [m["recovery_fpr_pct"] for m in ho]

    fig, axes = plt.subplots(1, 3, figsize=(17.6, 5.0))
    x = np.arange(len(short_names))
    w = 0.36

    # Panel A: ROC-AUC & PR-AUC
    b1 = axes[0].bar(x - w / 2, roc, width=w, color="#2980b9", label="ROC-AUC", edgecolor="black", linewidth=0.5)
    b2 = axes[0].bar(x + w / 2, pr, width=w, color="#16a085", label="PR-AUC", edgecolor="black", linewidth=0.5)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(short_names, fontsize=8.4)
    axes[0].set_ylim(0.0, 1.12)
    axes[0].set_ylabel("Area Under Curve (Higher = Better)")
    axes[0].set_title("(a) Held-Out Discrimination (ROC-AUC & PR-AUC)")
    axes[0].legend(loc="lower left", fontsize=8.5)
    for idx_b, bar in enumerate(b1):
        h = bar.get_height()
        axes[0].text(bar.get_x() + bar.get_width() / 2 - 0.02, h + 0.018, f"{h:.3f}", ha="center", va="bottom", fontsize=7.1, rotation=90 if h < 0.7 else 0)
    for idx_b, bar in enumerate(b2):
        h = bar.get_height()
        y_off = 0.018 if h < 0.7 else 0.012
        axes[0].text(bar.get_x() + bar.get_width() / 2 + 0.03, h + y_off, f"{h:.3f}", ha="center", va="bottom", fontsize=7.1, rotation=90 if h < 0.7 else 0)

    # Panel B: Held-Out Normal FPR% (Erratic + Workday + 100-user Flash Crowd)
    bars_fp = axes[1].bar(x, ho_fpr, color=colors, edgecolor="black", linewidth=0.5)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(short_names, fontsize=8.4)
    axes[1].set_ylim(0, max(ho_fpr) * 1.25 + 0.2)
    axes[1].set_ylabel("False Positive Rate % (Lower = Better)")
    axes[1].set_title("(b) Held-Out Normal FPR (896 Cycles: Erratic+Flash)")
    for bar, val in zip(bars_fp, ho_fpr):
        axes[1].text(bar.get_x() + bar.get_width() / 2, val + 0.06, f"{val:.2f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold" if val == 0 else "normal")

    # Panel C: Post-Fault Recovery Tail FPR% (Model-Only, Without Live Refresh)
    bars_rec = axes[2].bar(x, rec_fpr, color=colors, edgecolor="black", linewidth=0.5)
    axes[2].set_xticks(x)
    axes[2].set_xticklabels(short_names, fontsize=8.4)
    axes[2].set_ylim(0, max(rec_fpr) * 1.20)
    axes[2].set_ylabel("Recovery-Phase FPR % (Lower = Better)")
    axes[2].set_title("(c) Post-Fault Recovery Tail FPR (21.4x Cut vs V3)")
    for bar, val in zip(bars_rec, rec_fpr):
        axes[2].text(bar.get_x() + bar.get_width() / 2, val + 0.3, f"{val:.2f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold" if val <= 0.70 else "normal")

    fig.suptitle("Multi-Cloud Lab Held-Out Evaluation: AI Engine V4.6 vs V3 vs Classical & Rule Baselines", fontsize=13, fontweight="bold", y=1.02)
    plt.tight_layout(w_pad=2.2)
    out_p = os.path.join(OUT_DIR, "fig1_head_to_head_lab.png")
    plt.savefig(out_p, dpi=200, bbox_inches="tight")
    plt.close()
    print("Saved", out_p)


def plot_fig2_iterations_and_ablation(iter1: dict, iter2: dict, final: dict, v45: dict):
    # Extract V3 + V4.0 + V4.1 + V4.2 progression on held-out faults
    v3_ho = [m for m in final["head_to_head_heldout_faults"] if "V3" in m["method"]][0]
    v40_ho = [m for m in iter1["head_to_head_heldout_faults"] if "V4" in m["method"]][0]
    v41_ho = [m for m in iter2["head_to_head_heldout_faults"] if "V4" in m["method"]][0]
    v42_ho = [m for m in final["head_to_head_heldout_faults"] if "V4" in m["method"]][0]

    stages = [
        "V3 Baseline\n(GRU+TCN)",
        "V4.0 (Iter 1)\n(MC-STGAT)",
        "V4.1 (Iter 2)\n(+Onset/Sigma)",
        "V4.2\n(+Conformal α)",
        "V4.6 (Final)\n(+Robust Stealth)",
    ]
    v45_ho = [m for m in v45["head_to_head_heldout_faults"] if "V4" in m["method"]][0]
    pr_vals = [v3_ho["pr_auc"], v40_ho["pr_auc"], v41_ho["pr_auc"], v42_ho["pr_auc"], v45_ho["pr_auc"]]
    roc_vals = [v3_ho["roc_auc"], v40_ho["roc_auc"], v41_ho["roc_auc"], v42_ho["roc_auc"], v45_ho["roc_auc"]]
    rec_vals = [
        v3_ho["recovery_fpr_pct"],
        v40_ho["recovery_fpr_pct"],
        v41_ho["recovery_fpr_pct"],
        v42_ho["recovery_fpr_pct"],
        v45_ho["recovery_fpr_pct"],
    ]

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 4.8))

    # Left: Iterative Engineering Loop Progression
    xs = np.arange(len(stages))
    ax1 = axes[0]
    ax1.plot(xs, roc_vals, marker="o", linewidth=2.5, markersize=8, color="#2980b9", label="Held-Out ROC-AUC")
    ax1.plot(xs, pr_vals, marker="s", linewidth=2.5, markersize=8, color="#16a085", label="Held-Out PR-AUC")
    for i, (r, p) in enumerate(zip(roc_vals, pr_vals)):
        ax1.annotate(f"{r:.3f}", (i, r), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8.5, color="#2980b9", fontweight="bold")
        p_off = (10, -15) if i == 1 else (0, -15)
        ax1.annotate(f"{p:.3f}", (i, p), textcoords="offset points", xytext=p_off, ha="center", fontsize=8.5, color="#16a085", fontweight="bold")
    ax1.set_xticks(xs)
    ax1.set_xticklabels(stages, fontsize=8.5)
    ax1.set_ylim(0.55, 1.05)
    ax1.set_ylabel("AUC Score")
    ax1.set_title("(a) Iterative Engineering Progression (V3 → V4.0 → V4.2 → V4.6)")
    ax1_r = ax1.twinx()
    ax1_r.bar(xs, rec_vals, width=0.32, alpha=0.22, color="#e74c3c", label="Recovery Tail FPR %")
    ax1_r.set_ylabel("Recovery Tail FPR %", color="#c0392b")
    ax1_r.set_ylim(0, 21)
    for i, rv in enumerate(rec_vals):
        y_txt = rv - 1.35 if i == 0 else rv + 0.55
        ax1_r.text(i, y_txt, f"{rv:.2f}%", ha="center", fontsize=8, color="#c0392b", fontweight="bold" if i in (0, len(rec_vals) - 1) else "normal")
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax1_r.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="center right", bbox_to_anchor=(0.99, 0.44), fontsize=8, frameon=True)

    # Right: Architectural Ablation Study (Core STGAT heads without Martingale/Conservation)
    abl = final["ablation_study"]
    abl_names = [
        "V4 Full\n(All Pillars)",
        "w/o Structural\nEquilibrium",
        "w/o LOFO\nConditional",
        "w/o Causal\nForecast",
        "w/o Top-K\n(Mean-Pool)",
    ]
    det_pct = [a["observable_recall_pct"] for a in abl]
    loc_pct = [a["localization_pct"] for a in abl]
    xa = np.arange(len(abl_names))
    w = 0.36
    b1 = axes[1].bar(xa - w / 2, det_pct, width=w, color="#16a085", label="Fault Detection Recall %", edgecolor="black", linewidth=0.5)
    b2 = axes[1].bar(xa + w / 2, loc_pct, width=w, color="#2980b9", label="Root-Cause Localization %", edgecolor="black", linewidth=0.5)
    axes[1].set_xticks(xa)
    axes[1].set_xticklabels(abl_names, fontsize=8.5)
    axes[1].set_ylim(0, 114)
    axes[1].set_ylabel("Percentage (%)")
    axes[1].set_title("(b) Core MC-STGAT Head Ablation (V4.2, 36 Classic Faults)")
    axes[1].legend(loc="lower left", fontsize=8.5)
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        axes[1].text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.0f}%", ha="center", va="bottom", fontsize=8, fontweight="bold")

    plt.tight_layout()
    out_p = os.path.join(OUT_DIR, "fig2_iterative_ablation.png")
    plt.savefig(out_p, dpi=200, bbox_inches="tight")
    plt.close()
    print("Saved", out_p)


def plot_fig3_rcaeval(rc_data: dict):
    by_ds = rc_data["by_dataset"]
    overall = rc_data["overall"]
    datasets = ["RE2-OB\n(Online Boutique\n11 svcs)", "RE2-SS\n(Sock Shop\n13 svcs)", "RE2-TT\n(Train Ticket\n41 svcs)", "RE3-OB\n(Code Faults)", "OVERALL\n(69 Incidents)"]
    ds_keys = ["RE2-OB", "RE2-SS", "RE2-TT", "RE3-OB", "OVERALL"]

    methods = [
        ("Static 3-Sigma Rule (Mean/Std)", "Static 3-Sigma Rule", "#95a5a6"),
        ("Metrics-Only Robust Shift (BARO-style)", "Metrics-Only (BARO)", "#3498db"),
        ("Metrics + Trace Causal Graph (No Logs)", "Metrics + Trace Graph", "#9b59b6"),
        ("Full Multimodal MC-CausalRCA V4 (M+L+T+Graph)", "MC-CausalRCA V4.6 (M+L+T+Graph)", "#16a085"),
    ]

    fig, ax = plt.subplots(figsize=(13.5, 5.2))
    x = np.arange(len(datasets))
    w = 0.19
    for idx, (mkey, mlabel, col) in enumerate(methods):
        vals = []
        for dk in ds_keys:
            src = overall if dk == "OVERALL" else by_ds[dk]
            vals.append(src[mkey]["AC@1"])
        offset = (idx - 1.5) * w
        bars = ax.bar(x + offset, vals, width=w, color=col, label=mlabel, edgecolor="black", linewidth=0.5)
        for bar, val in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, val + 1.2, f"{val:.1f}%", ha="center", va="bottom", fontsize=7.6, fontweight="bold" if idx == 3 else "normal")

    ax.set_xticks(x)
    ax.set_xticklabels(datasets, fontsize=9)
    ax.set_ylim(0, 114)
    ax.set_ylabel("Root-Cause Top-1 Accuracy — AC@1 (%)")
    ax.set_title("External Peer-Reviewed Benchmark (RCAEval, 69 Multimodal Incidents): Cross-System Generalization", fontsize=12, fontweight="bold")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.22), ncol=4, fontsize=9, frameon=True)
    plt.tight_layout()
    out_p = os.path.join(OUT_DIR, "fig3_rcaeval_multimodal.png")
    plt.savefig(out_p, dpi=200, bbox_inches="tight")
    plt.close()
    print("Saved", out_p)


def plot_fig4_zero_leakage(final_data: dict):
    details = final_data["hard_stress_tests"]["zero_leakage_attribution"]["details"]
    # Focus on bounded score stability (V3 MSE explosion up to 7,569 vs V4 bounded 6.9-11.7) & RAM leakage on non-RAM faults!
    non_ram = [d for d in details if d["scenario"] != "memory_leak"]
    sc_names = [d["scenario"].replace("_", "\n") for d in non_ram]
    v3_mse = [d["v3_mse"] for d in non_ram]
    v4_sc = [d["v4_score"] for d in non_ram]
    v4_ram_leak = [d["v4_ram_leakage_pct"] for d in non_ram]

    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.6))
    x = np.arange(len(sc_names))
    w = 0.36

    # Left: Log-scale OOD Score Stability (V3 explodes to 4231 / 7569 vs V4 smoothly bounded!)
    b1 = axes[0].bar(x - w / 2, v3_mse, width=w, color="#e74c3c", label="V3 Autoencoder MSE (Explodes OOD)", edgecolor="black", linewidth=0.5)
    b2 = axes[0].bar(x + w / 2, v4_sc, width=w, color="#16a085", label="V4.6 MC-STGAT Score (Bounded asinh)", edgecolor="black", linewidth=0.5)
    axes[0].set_yscale("log")
    axes[0].set_ylim(1.5, 45000)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(sc_names, fontsize=8.8)
    axes[0].set_ylabel("Anomaly Score (Log Scale)")
    axes[0].set_title("(a) OOD Numerical Stability: V3 Explosion vs V4.6 Bounded")
    axes[0].legend(loc="upper left", fontsize=8.3, frameon=True)
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        axes[0].text(bar.get_x() + bar.get_width() / 2, h * 1.15, f"{h:.1f}", ha="center", va="bottom", fontsize=7.8, fontweight="bold")

    # Right: Spurious RAM Attribution Leakage on Non-RAM Faults
    # V3 blamed RAM #1 (100% wrong!) on cpu_saturation (x19,339) and http_5xx (x47,240)!
    v3_leak_flag = [0.0, 0.0, 70.5, 0.0, 85.4]  # Approximate V3 RAM share on cpu_sat (19339/(19339+8086)) & http_5xx (47240/(47240+8086))
    b3 = axes[1].bar(x - w / 2, v3_leak_flag, width=w, color="#e74c3c", label="V3 Reconstruction Leakage to RAM (%)", edgecolor="black", linewidth=0.5)
    b4 = axes[1].bar(x + w / 2, v4_ram_leak, width=w, color="#16a085", label="V4.6 Counterfactual Leakage to RAM (%)", edgecolor="black", linewidth=0.5)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(sc_names, fontsize=8.8)
    axes[1].set_ylim(0, 100)
    axes[1].set_ylabel("Spurious Attribution Share to RAM (%) (Lower = Better)")
    axes[1].set_title("(b) Reconstruction Error Leakage Eliminated on Non-RAM Faults")
    axes[1].legend(loc="upper left", fontsize=8.5)
    for bar, val in zip(b4, v4_ram_leak):
        axes[1].text(bar.get_x() + bar.get_width() / 2, val + 1.8, f"{val:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#0e6251")
    for bar, val in zip(b3, v3_leak_flag):
        if val > 0:
            axes[1].text(bar.get_x() + bar.get_width() / 2, val + 1.8, f"{val:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#922b21")

    plt.tight_layout()
    out_p = os.path.join(OUT_DIR, "fig4_zero_leakage_attribution.png")
    plt.savefig(out_p, dpi=200, bbox_inches="tight")
    plt.close()
    print("Saved", out_p)


def plot_fig5_live_campaign():
    """Plots the real live 3-cluster multi-cloud service fault campaign timeline
    (`run01/service`: 138 live cycles, 5 real injected faults + 5 recoveries + live proactive OOM)."""
    det_path = os.path.join(
        REPO_ROOT, "experiments/raw/20261205_teastore_fault-campaign-3c-v4_run01/service/detector.json"
    )
    rep_path = os.path.join(
        REPO_ROOT, "experiments/raw/20261205_teastore_fault-campaign-3c-v4_run01/service/report.json"
    )
    if not (os.path.isfile(det_path) and os.path.isfile(rep_path)):
        print("Skipping fig5: live campaign files not found.")
        return

    from datetime import datetime
    det = json.load(open(det_path))
    rep = json.load(open(rep_path))
    recs = det["records"]
    t0 = datetime.fromisoformat(recs[0]["timestamp"])
    mins = [(datetime.fromisoformat(r["timestamp"]) - t0).total_seconds() / 60.0 for r in recs]
    scores = [float(r.get("instant_mse", 0.0)) for r in recs]
    alerts_x = [m for m, r in zip(mins, recs) if r.get("verdict") == "ALERT"]
    alerts_y = [s for s, r in zip(scores, recs) if r.get("verdict") == "ALERT"]
    pro_x = [m for m, r in zip(mins, recs) if r.get("predictive_warnings")]
    pro_y = [s for s, r in zip(scores, recs) if r.get("predictive_warnings")]
    p_vals = [
        min((r.get("conformal_p_values") or {"_": 1.0}).values()) for r in recs
    ]
    surprise_bits = [-np.log2(max(p, 1e-6)) for p in p_vals]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14.0, 6.2), sharex=True, gridspec_kw={"height_ratios": [1.35, 1.0]})

    fault_colors = {
        "cpu": ("#f39c12", "CPU Sat.\n(aws:recommender)"),
        "db_lock": ("#8e44ad", "MariaDB Lock\n(azure:persistence)"),
        "memory_leak": ("#e74c3c", "JVM Memory Leak\n(azure:persistence)"),
        "http_5xx": ("#d35400", "HTTP 5xx\n(aws:webui)"),
        "webui_outage": ("#2c3e50", "WebUI Outage\n(Probe FAIL)"),
    }
    for ph in rep["results"]:
        pid = ph["id"]
        if pid in fault_colors:
            s_m = (datetime.fromisoformat(ph["start"]) - t0).total_seconds() / 60.0
            e_m = (datetime.fromisoformat(ph["end"]) - t0).total_seconds() / 60.0
            col, lbl = fault_colors[pid]
            ax1.axvspan(s_m, e_m, color=col, alpha=0.14)
            ax2.axvspan(s_m, e_m, color=col, alpha=0.14)
            ax1.text((s_m + e_m) / 2, 13.2, lbl, ha="center", va="top", fontsize=8.0, fontweight="bold", color=col)

    ax1.plot(mins, scores, color="#1b4f72", linewidth=1.6, label="MC-STGAT Max Entity Score")
    ax1.axhline(5.4983, color="#c0392b", linestyle="--", linewidth=1.2, label="Conformal-EVT Threshold (tau=5.4983, alpha=0.003)")
    ax1.scatter(alerts_x, alerts_y, color="#e74c3c", s=26, zorder=5, label="Live ALERT (Model / Guard)")
    ax1.scatter(pro_x, pro_y, color="#9b59b6", marker="^", s=55, zorder=6, edgecolor="black", linewidth=0.5, label="Proactive Pre-OOM / SLO Warning")
    ax1.set_ylim(0, 14.0)
    ax1.set_ylabel("MC-STGAT Anomaly Score")
    ax1.set_title("Live 3-Cluster Multi-Cloud Kubernetes Campaign (138 Cycles: 5 Real Injected Faults & 0-Alert Recoveries)", fontsize=12, fontweight="bold", pad=28)
    ax1.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), fontsize=8.2, ncol=4, frameon=True)

    ax2.fill_between(mins, 0, surprise_bits, color="#16a085", alpha=0.35)
    ax2.plot(mins, surprise_bits, color="#0e6251", linewidth=1.4, label="Conformal-EVT Surprise (-log2 p-value, bits)")
    ax2.axhline(-np.log2(0.003), color="#c0392b", linestyle=":", linewidth=1.1, label="Significance Bound (p=0.003 -> 8.38 bits)")
    ax2.set_ylim(0, 16.5)
    ax2.set_xlabel("Live Campaign Elapsed Time (minutes)")
    ax2.set_ylabel("Surprise (bits)")
    ax2.legend(loc="upper right", fontsize=8.2, frameon=True)

    plt.tight_layout()
    out_p = os.path.join(OUT_DIR, "fig5_live_campaign_timeline.png")
    plt.savefig(out_p, dpi=200, bbox_inches="tight")
    plt.close()
    print("Saved", out_p)


def plot_fig6_stealth_live():
    """Plots the real live 3-cluster stealth / beyond-rules fault injection evaluation:
    (a) 8-method head-to-head detection & localization on run03 (5 live stealth faults);
    (b) Real live Conformal Test Martingale log-wealth & Cross-Cloud Traffic Conservation z-score
        trajectories from run03 (detector.json + report.json)."""
    eval_path = os.path.join(REPO_ROOT, "experiments/processed/benchmark_stealth_live_run03_v46_settle30.json")
    det_path = os.path.join(REPO_ROOT, "experiments/raw/20261205_teastore_stealth-campaign-3c-v45_run03/detector.json")
    rep_path = os.path.join(REPO_ROOT, "experiments/raw/20261205_teastore_stealth-campaign-3c-v45_run03/report.json")
    if not (os.path.isfile(eval_path) and os.path.isfile(det_path) and os.path.isfile(rep_path)):
        print("Skipping fig6: stealth live files not found.")
        return

    from datetime import datetime
    ev = json.load(open(eval_path))
    det = json.load(open(det_path))
    rep = json.load(open(rep_path))

    fig = plt.figure(figsize=(15.8, 7.2))
    gs = fig.add_gridspec(2, 2, width_ratios=[1.15, 1.35], hspace=0.52, wspace=0.22)
    ax_bar = fig.add_subplot(gs[:, 0])
    ax_mart = fig.add_subplot(gs[0, 1])
    ax_cons = fig.add_subplot(gs[1, 1], sharex=ax_mart)

    # Panel A: 8-Method Head-to-Head Bar Chart
    short_labels = [
        "Raw Loki\nLog Rules",
        "Static PromQL\nSLO Rules",
        "3.5-Sigma\nZ-Score",
        "Mahalanobis\nDistance",
        "Isolation\nForest",
        "AI V3\n(GRU+TCN)",
        "AI V4-Core\n(Ablated)",
        "AI V4.6 Full\n(MC-CausalGraph)",
    ]
    det_vals = [m["recall_pct"] for m in ev["methods"]]
    loc_vals = [m["localization_pct"] for m in ev["methods"]]
    fpr_vals = [m["normal_fpr_pct"] for m in ev["methods"]]
    y = np.arange(len(short_labels))
    h = 0.36
    b1 = ax_bar.barh(y + h / 2, det_vals, height=h, color="#16a085", edgecolor="black", linewidth=0.5, label="Stealth Detection Recall (%)")
    b2 = ax_bar.barh(y - h / 2, loc_vals, height=h, color="#2980b9", edgecolor="black", linewidth=0.5, label="Root-Cause Localization (%)")
    ax_bar.set_yticks(y)
    ax_bar.set_yticklabels(short_labels, fontsize=8.8)
    ax_bar.set_xlim(0, 134)
    ax_bar.set_xlabel("Percentage across 5 Real Live Stealth Faults (%)")
    ax_bar.set_title("(a) 8-Method Head-to-Head on Real Live Stealth Faults\n(3-Cluster k3d Lab: 0 Logs / Below-SLO / Conservation)")
    ax_bar.legend(loc="lower right", fontsize=8.4)
    for idx, (dv, lv, fv) in enumerate(zip(det_vals, loc_vals, fpr_vals)):
        ax_bar.text(dv + 1.5, idx + h / 2, f"{dv:.0f}%", va="center", fontsize=8.0, fontweight="bold" if idx == 7 else "normal", color="#0e6251")
        ax_bar.text(lv + 1.5, idx - h / 2, f"{lv:.0f}% (FP {fv:.1f}%)", va="center", fontsize=7.6, color="#1b4f72")

    # Panel B & C: Live run03 Trajectories evaluated with the exact final V4.6 engine on recorded live telemetry
    import sys as _sys
    _ai_root = os.path.join(REPO_ROOT, "ai-engine")
    if _ai_root not in _sys.path:
        _sys.path.insert(0, _ai_root)
    from inference.v4_engine import MultiCloudAIOpsV4Engine
    from inference.replay_eval import samples_from_chaos
    from evaluation.benchmark_suite import _load_v4_baselines, _standardize_raw

    cfg_p = os.path.join(REPO_ROOT, "ai-engine/configs/model_config_v4.yaml")
    _, baselines_v4, transforms_v4, features, floors_v4 = _load_v4_baselines(cfg_p)
    v45_eng = MultiCloudAIOpsV4Engine(cfg_p, enable_loki=False)
    v45_eng.reset_runtime_state()
    cdir = os.path.dirname(det_path)
    _, samples, _ = samples_from_chaos(cdir, settle=30)

    t0_ep = samples[0]["t"]
    mins = [(s["t"] - t0_ep) / 60.0 for s in samples]
    buffers = {}
    mart_max, cons_pers, cons_rec = [], [], []
    for sample in samples:
        cycle_bufs, cycle_raw, cycle_cal, cycle_healthy, cycle_tokens = {}, {}, {}, {}, {}
        for eid, ent in sorted(sample["entities"].items()):
            z = _standardize_raw(eid, ent["raw"], baselines_v4, transforms_v4, v45_eng.features, floors_v4)
            buf = buffers.setdefault(eid, [z.copy() for _ in range(v45_eng.window_size)])
            buf.append(z)
            del buf[0]
            cycle_bufs[eid] = buf
            cycle_raw[eid] = ent["raw"]
            cycle_cal[eid] = True
            cycle_healthy[eid] = ent["healthy"]
            cycle_tokens[eid] = ent["token"]
        res = v45_eng.score_graph_cycle(
            entity_buffers=cycle_bufs,
            entity_raw=cycle_raw,
            entity_calibrated=cycle_cal,
            entity_healthy=cycle_healthy,
            observation_tokens=cycle_tokens,
            trace_summary={},
            external_logs_by_entity={},
            now=sample["t"],
        )
        er = res.get("entity_results") or {}
        mart_max.append(max((float((v.get("martingale") or {}).get("log_wealth", 0.0)) for v in er.values()), default=0.0))
        cons_pers.append(float(((er.get("azure:teastore-persistence") or {}).get("traffic_conservation") or {}).get("signed_z", 0.0)))
        cons_rec.append(float(((er.get("aws:teastore-recommender") or {}).get("traffic_conservation") or {}).get("signed_z", 0.0)))
    mart_thr = float(v45_eng.martingale.log_threshold) if v45_eng.martingale else 5.20
    cons_thr = float(v45_eng.traffic_conservation.z_threshold) if v45_eng.traffic_conservation else 4.6
    bh_thr = min(cons_thr, max(3.4, 0.76 * cons_thr))
    t0 = datetime.fromtimestamp(t0_ep, tz=datetime.fromisoformat(rep["results"][0]["start"]).tzinfo)

    fault_spans = {
        "stealth_cpu_miner": ("#d68910", "CPU Miner\n(34% CPU)"),
        "stealth_subtle_db_contention": ("#7d3c98", "Subtle DB\n(107ms)"),
        "stealth_traffic_amplification": ("#c0392b", "Traffic Amp\n(5x QPS)"),
        "stealth_silent_blackhole": ("#2c3e50", "Blackhole\n(-96% QPS)"),
        "stealth_slow_mem_creep": ("#1e8449", "Slow Mem\n(69.5% RAM)"),
    }
    max_mart_y = max(max(mart_max), mart_thr + 2.0) * 1.24
    for ph in rep["results"]:
        pid = ph["id"]
        if pid in fault_spans:
            s_m = (datetime.fromisoformat(ph["start"]) - t0).total_seconds() / 60.0
            e_m = (datetime.fromisoformat(ph["end"]) - t0).total_seconds() / 60.0
            col, lbl = fault_spans[pid]
            ax_mart.axvspan(s_m, e_m, color=col, alpha=0.14)
            ax_cons.axvspan(s_m, e_m, color=col, alpha=0.14)
            ax_mart.text((s_m + e_m) / 2, max_mart_y * 0.96, lbl, ha="center", va="top", fontsize=7.3, fontweight="bold", color=col)

    ax_mart.plot(mins, mart_max, color="#8e44ad", linewidth=1.8, label="Max Conformal Martingale log-Wealth")
    ax_mart.axhline(mart_thr, color="#c0392b", linestyle="--", linewidth=1.1, label=f"Val-Calibrated Subtle Threshold ({mart_thr:.2f})")
    ax_mart.set_ylim(-0.5, max_mart_y)
    ax_mart.set_ylabel("log-Wealth (nats)")
    ax_mart.set_title("(b) Live Pillar 2b: Conformal Test Martingale (Catches 34% CPU, 107ms DB, Slow Mem)", pad=26)
    ax_mart.legend(loc="lower center", bbox_to_anchor=(0.5, 1.005), ncol=2, fontsize=7.6, frameon=True)

    max_cp = max(cons_pers)
    min_cr = min(cons_rec)
    ax_cons.plot(mins, cons_pers, color="#e74c3c", linewidth=1.7, label=f"azure:persistence Cons-Z (Amp +{max_cp:.1f}σ)")
    ax_cons.plot(mins, cons_rec, color="#2c3e50", linewidth=1.7, label=f"aws:recommender Cons-Z (Blackhole {min_cr:.1f}σ)")
    ax_cons.axhline(cons_thr, color="#c0392b", linestyle=":", linewidth=1.0, label=f"Conservation Bounds (+{cons_thr:.1f}σ / -{bh_thr:.1f}σ)")
    ax_cons.axhline(-bh_thr, color="#c0392b", linestyle=":", linewidth=1.0)
    ax_cons.axhline(0.0, color="#7f8c8d", linewidth=0.7)
    ax_cons.set_ylim(min(-5.8, min_cr - 1.2), max(9.5, max_cp + 2.2))
    ax_cons.set_xlabel("Live Stealth Campaign Elapsed Time (minutes)")
    ax_cons.set_ylabel("Conservation Signed Z")
    ax_cons.set_title("(c) Live Pillar 1b: Cross-Cloud Graph Traffic Conservation (Zero Self-QPS)", pad=38)
    ax_cons.legend(loc="lower center", bbox_to_anchor=(0.5, 1.005), ncol=2, fontsize=7.5, frameon=True)

    fig.suptitle("Real Live Stealth / Beyond-Rules Fault Injection on 3-Cluster Kubernetes Lab (V4.6 vs 7 Baselines)", fontsize=13, fontweight="bold", y=1.01)
    out_p = os.path.join(OUT_DIR, "fig6_stealth_live_evaluation.png")
    plt.savefig(out_p, dpi=200, bbox_inches="tight")
    plt.close()
    print("Saved", out_p)


def main():
    iter1 = json.load(open(os.path.join(REPO_ROOT, "experiments/processed/benchmark_v4_iter1.json")))
    iter2 = json.load(open(os.path.join(REPO_ROOT, "experiments/processed/benchmark_v4_iter2.json")))
    final = json.load(open(os.path.join(REPO_ROOT, "experiments/processed/benchmark_v4_final.json")))
    v46 = json.load(open(os.path.join(REPO_ROOT, "experiments/processed/benchmark_v46_final.json")))
    rc = json.load(open(os.path.join(REPO_ROOT, "experiments/processed/benchmark_rcaeval_v46_final.json")))

    plot_fig1_head_to_head(v46)
    plot_fig2_iterations_and_ablation(iter1, iter2, final, v46)
    plot_fig3_rcaeval(rc)
    plot_fig4_zero_leakage(v46)
    plot_fig5_live_campaign()
    plot_fig6_stealth_live()
    print("All 6 thesis figures generated successfully in", OUT_DIR)


if __name__ == "__main__":
    main()
