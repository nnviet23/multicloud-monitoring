#!/usr/bin/env python3
"""
Scores detector alerts of a fault-free run against the real user experience.

Inputs (one run directory, never modified):
    experiments/raw/<run_id>/detector/detector.json           detector cycles (--summary-out)
    experiments/raw/<run_id>/workload/random_users_stats.jsonl 10 s load windows (random_users.py)

Ground truth per detector cycle: the load-generator windows that overlap the detector's 120 s
context window [t - 120 s, t]. The cycle is
    degraded  if any overlapping window has error_rate >= 5 %  or p95 >= 2000 ms
    grey      if any overlapping window has error_rate >= 1 %  or p95 >= 1000 ms (and not degraded)
    healthy   otherwise
An ALERT on a healthy cycle is a false positive. Thresholds are this script's own choice (the
TeaStore SLO is p95 <= 500 ms, which the fault-free baseline already sits close to) and are written
to the output so they can be changed and re-run.

Output: experiments/processed/<run_id>_fp-analysis.json (source run id + transformation steps).

Usage: python3 scripts/analyze_detector_fp.py <run_id> [--window 120]
"""

import argparse
import collections
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEGRADED = {"error_rate": 0.05, "p95_ms": 2000.0}
GREY = {"error_rate": 0.01, "p95_ms": 1000.0}


def ts(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def label(windows):
    def hit(th):
        return any((w.get("error_rate") or 0) >= th["error_rate"] or (w.get("p95_ms") or 0) >= th["p95_ms"]
                   for w in windows)
    if not windows:
        return "no_load_data"
    if hit(DEGRADED):
        return "degraded"
    if hit(GREY):
        return "grey"
    return "healthy"


def alert_source(rec):
    """Which part of the detector produced the verdict."""
    srcs = []
    if rec.get("model_alert"):
        srcs.append("model")
    if rec.get("guard_reasons"):
        srcs.append("slo_guard")
    if rec.get("probe_ok") is False:
        srcs.append("probe")
    return "+".join(srcs) or "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id")
    ap.add_argument("--window", type=int, default=120, help="detector context window in seconds")
    ap.add_argument("--detector", default="detector/detector.json")
    ap.add_argument("--stats", default="workload/random_users_stats.jsonl")
    args = ap.parse_args()

    run = ROOT / "experiments" / "raw" / args.run_id
    det = json.loads((run / args.detector).read_text())
    records = det["records"] if isinstance(det, dict) else det
    loads = [json.loads(l) for l in (run / args.stats).read_text().splitlines() if l.strip()]
    for w in loads:
        w["_t"] = ts(w["timestamp"])

    per_phase = collections.defaultdict(lambda: collections.Counter())
    fps, rows = [], []
    for r in records:
        t = ts(r["timestamp"])
        win = [w for w in loads if t - timedelta(seconds=args.window) <= w["_t"] <= t + timedelta(seconds=10)]
        lab = label(win)
        phase = win[-1]["phase"] if win else "unknown"
        alert = r.get("verdict") == "ALERT"
        c = per_phase[phase]
        c["cycles"] += 1
        c[f"truth_{lab}"] += 1
        if alert:
            c["alerts"] += 1
            c[f"alerts_on_{lab}"] += 1
            c[f"source_{alert_source(r)}"] += 1
        if r.get("verdict") == "TRANSIENT_SPIKE_SUPPRESSED" or "TRANSIENT" in str(r.get("verdict")):
            c["transient"] += 1
        row = {
            "sample": r.get("sample"), "timestamp": r["timestamp"], "phase": phase, "truth": lab,
            "verdict": r.get("verdict"), "source": alert_source(r) if alert else None,
            "alert_entity": r.get("alert_entity"), "worst_entity": r.get("worst_entity"),
            "short_window_mse": r.get("short_window_mse"), "likelihood_pct": r.get("likelihood_pct"),
            "guard_reasons": r.get("guard_reasons"), "rca_causes": r.get("rca_causes"),
            "probe_ms": r.get("probe_ms"), "detector_p95_ms": r.get("latency_p95_ms"),
            "load_p95_ms_max": max((w.get("p95_ms") or 0) for w in win) if win else None,
            "load_error_rate_max": max((w.get("error_rate") or 0) for w in win) if win else None,
            "load_rps_mean": round(sum(w["rps"] for w in win) / len(win), 2) if win else None,
            "telemetry_complete": r.get("telemetry_complete"), "missing_entities": r.get("missing_entities"),
        }
        rows.append(row)
        if alert and lab == "healthy":
            fps.append(row)

    total = collections.Counter()
    for c in per_phase.values():
        total.update(c)

    # Episodes: consecutive ALERT cycles count once (what an operator is paged for).
    fp_episodes, prev_fp = 0, False
    for row in rows:
        is_fp = row["verdict"] == "ALERT" and row["truth"] == "healthy"
        fp_episodes += int(is_fp and not prev_fp)
        prev_fp = is_fp
    # User-visible incidents (load windows meeting the degraded rule) inside detector coverage,
    # merged when < 60 s apart; detected if an ALERT fires from the incident start to 60 s after it.
    first_t, last_t = (ts(rows[0]["timestamp"]), ts(rows[-1]["timestamp"])) if rows else (None, None)
    incidents = []
    for w in loads:
        bad = ((w.get("requests") or 0) >= 5 and (w.get("error_rate") or 0) >= DEGRADED["error_rate"]) \
            or (w.get("p95_ms") or 0) >= DEGRADED["p95_ms"]
        if not bad or first_t is None or not (first_t <= w["_t"] <= last_t):
            continue
        start = w["_t"] - timedelta(seconds=10)
        if incidents and start - incidents[-1]["end"] <= timedelta(seconds=60):
            incidents[-1]["end"] = w["_t"]
        else:
            incidents.append({"start": start, "end": w["_t"]})
    alert_times = [ts(r["timestamp"]) for r in rows if r["verdict"] == "ALERT"]
    incident_rows = []
    for inc in incidents:
        hits = [t for t in alert_times if inc["start"] <= t <= inc["end"] + timedelta(seconds=60)]
        incident_rows.append({
            "start": inc["start"].isoformat(), "end": inc["end"].isoformat(), "detected": bool(hits),
            "detection_delay_s": round((min(hits) - inc["start"]).total_seconds(), 1) if hits else None,
        })

    out = {
        "source_run_id": args.run_id,
        "inputs": [str((run / args.detector).relative_to(ROOT)), str((run / args.stats).relative_to(ROOT))],
        "transformation": [
            f"join each detector cycle with load windows in [t-{args.window}s, t+10s]",
            f"truth=degraded if error_rate>={DEGRADED['error_rate']} or p95>={DEGRADED['p95_ms']}ms; "
            f"grey if error_rate>={GREY['error_rate']} or p95>={GREY['p95_ms']}ms; else healthy",
            "false positive = verdict ALERT on a healthy cycle",
        ],
        "thresholds": {"degraded": DEGRADED, "grey": GREY, "window_s": args.window},
        "totals": dict(total),
        "per_phase": {k: dict(v) for k, v in per_phase.items()},
        "false_positive_episodes": fp_episodes,
        "incidents": incident_rows,
        "incidents_detected": sum(i["detected"] for i in incident_rows),
        "false_positive_rate_on_healthy": round(total["alerts_on_healthy"] / total["truth_healthy"], 4)
        if total["truth_healthy"] else None,
        "false_positives": fps,
        "fp_entities": dict(collections.Counter(f["alert_entity"] for f in fps)),
        "cycles": rows,
    }
    tag = Path(args.detector).stem
    suffix = "" if tag == "detector" else f"_{tag.removeprefix('detector_')}"
    dest = ROOT / "experiments" / "processed" / f"{args.run_id}{suffix}_fp-analysis.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False))

    print(f"run {args.run_id}: {total['cycles']} cycles, {total['alerts']} ALERT")
    print(f"truth: healthy={total['truth_healthy']} grey={total['truth_grey']} degraded={total['truth_degraded']}")
    print(f"FALSE POSITIVES (ALERT on healthy): {total['alerts_on_healthy']}  rate={out['false_positive_rate_on_healthy']}"
          f"  episodes={fp_episodes}")
    print(f"user-visible incidents detected: {out['incidents_detected']}/{len(incident_rows)} "
          f"delays_s={[i['detection_delay_s'] for i in incident_rows]}")
    print(f"alerts on grey={total['alerts_on_grey']} on degraded={total['alerts_on_degraded']}")
    for ph in per_phase:
        if True:
            c = per_phase[ph]
            print(f"  {ph:10s} cycles={c['cycles']:4d} alerts={c['alerts']:3d} fp={c['alerts_on_healthy']:3d} "
                  f"healthy={c['truth_healthy']:4d} grey={c['truth_grey']:3d} degraded={c['truth_degraded']:3d}")
    print("FP entities:", out["fp_entities"])
    print("written", dest.relative_to(ROOT))


if __name__ == "__main__":
    main()
