#!/usr/bin/env python3
"""
Derive a fault-free training CSV from a random-users run (scripts/run_random_users_test.sh).

The random-users runs inject no faults, but the lab itself can fail during them (for example
the TeaStore image/auth pods were OOMKilled in run 20261127_..._run01 and users saw HTTP 500
bursts). Those periods are not "normal" and must not be learned as such. This script drops
collector rows that fall inside a user-visible incident, judged only from the load
generator's own record (workload/random_users_stats.jsonl), never from the detector:

    incident window  = 10 s load window with error_rate >= 5 % (and >= 5 requests)
                       or p95 >= 2000 ms
    excluded rows    = [incident_start - PRE_S, incident_end + POST_S]
                       (POST_S covers JVM warm-up after a pod restart)

Raw data is not modified. Output (derived dataset, with provenance):
    experiments/processed/<run_id>_clean/metrics/entity_features.csv
    experiments/processed/<run_id>_clean/provenance.json

Usage:
    python3 scripts/build_clean_training_set.py <run_id> [<run_id> ...]
"""

import csv
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

ERROR_RATE_MIN = 0.05
MIN_REQUESTS = 5
P95_MS_MIN = 2000.0
PRE_S = 30.0
POST_S = 180.0
STATS_WINDOW_S = 10.0


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def incident_intervals(stats_path):
    windows = []
    with open(stats_path, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            end = datetime.fromisoformat(rec["timestamp"]).timestamp()
            bad_err = (rec.get("requests") or 0) >= MIN_REQUESTS and (rec.get("error_rate") or 0.0) >= ERROR_RATE_MIN
            bad_lat = (rec.get("p95_ms") or 0.0) >= P95_MS_MIN
            if bad_err or bad_lat:
                windows.append((end - STATS_WINDOW_S, end, rec))
    # merge overlapping excluded intervals
    merged = []
    for start, end, rec in windows:
        lo, hi = start - PRE_S, end + POST_S
        if merged and lo <= merged[-1]["excluded_to"]:
            merged[-1]["excluded_to"] = max(merged[-1]["excluded_to"], hi)
            merged[-1]["windows"].append(rec["timestamp"])
        else:
            merged.append({"excluded_from": lo, "excluded_to": hi, "windows": [rec["timestamp"]]})
    return merged


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    for run_id in sys.argv[1:]:
        raw = os.path.join("experiments", "raw", run_id)
        src = os.path.join(raw, "metrics", "entity_features.csv")
        stats = os.path.join(raw, "workload", "random_users_stats.jsonl")
        out_dir = os.path.join("experiments", "processed", f"{run_id}_clean")
        dst = os.path.join(out_dir, "metrics", "entity_features.csv")
        if os.path.exists(dst):
            print(f"[clean] {dst} exists, refusing to overwrite")
            continue
        incidents = incident_intervals(stats)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        kept = dropped = 0
        with open(src, newline="", encoding="utf-8") as fin, open(dst, "w", newline="", encoding="utf-8") as fout:
            reader = csv.DictReader(fin)
            writer = csv.DictWriter(fout, fieldnames=reader.fieldnames)
            writer.writeheader()
            for row in reader:
                ts = float(row["timestamp"])
                if any(i["excluded_from"] <= ts <= i["excluded_to"] for i in incidents):
                    dropped += 1
                    continue
                writer.writerow(row)
                kept += 1
        prov = {
            "derived_dataset": f"{run_id}_clean",
            "source_run_ids": [run_id],
            "inputs": {src: sha256(src), stats: sha256(stats)},
            "output": {dst: sha256(dst)},
            "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "script": "scripts/build_clean_training_set.py",
            "transformation_steps": [
                f"read collector rows from {src}",
                f"mark 10 s load windows with error_rate >= {ERROR_RATE_MIN} (requests >= {MIN_REQUESTS}) "
                f"or p95 >= {P95_MS_MIN} ms as user-visible incidents (load generator record only)",
                f"drop collector rows within [incident_start - {PRE_S:.0f} s, incident_end + {POST_S:.0f} s]",
                "copy every other row unchanged (no value is modified)",
            ],
            "incidents": [{"excluded_from_utc": datetime.fromtimestamp(i["excluded_from"], timezone.utc).isoformat(),
                           "excluded_to_utc": datetime.fromtimestamp(i["excluded_to"], timezone.utc).isoformat(),
                           "bad_load_windows": i["windows"]} for i in incidents],
            "rows_kept": kept,
            "rows_dropped": dropped,
        }
        with open(os.path.join(out_dir, "provenance.json"), "w", encoding="utf-8") as f:
            json.dump(prov, f, indent=2)
        print(f"[clean] {run_id}: {len(incidents)} incident(s), kept {kept} rows, dropped {dropped} -> {dst}")


if __name__ == "__main__":
    main()
