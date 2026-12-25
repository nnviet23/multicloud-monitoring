"""Locust load & ablation benchmark harness (300-500 users, 5-15m, 0 MiB permanent RAM).

Coordinates headless Locust against tests/locust/locustfile.py, collects Hub/Spoke metrics
from Prometheus/Thanos and Loki (or mock fixtures in --dry-run mode), and writes:
  - results.json
  - summary.csv
  - report.md
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SUPPORTED_MODES = ("split-pipeline", "baseline-unfiltered")
PRESETS: dict[str, dict[str, int]] = {
    "steady-300": {"users": 300, "spawn_rate": 10, "duration_sec": 300},
    "soak-500": {"users": 500, "spawn_rate": 10, "duration_sec": 900},
}
DEFAULT_LOCUSTFILE = Path("tests/locust/locustfile.py")

PROMQL_QUERIES: dict[str, str] = {
    "hub_spoke_mem_bytes": "sum by (k8s_cluster_name) (container_memory_working_set_bytes)",
    "hub_spoke_cpu_cores": "sum by (k8s_cluster_name) (rate(container_cpu_usage_seconds_total[1m]))",
    "span_send_failed_total": "sum(otelcol_exporter_send_failed_spans_total)",
    "span_refused_total": "sum(otelcol_processor_refused_spans_total)",
    "webui_p50_ms": (
        'histogram_quantile(0.50, sum by (le) '
        '(rate(traces_spanmetrics_duration_milliseconds_bucket{service_name="teastore-webui"}[5m])))'
    ),
    "webui_p95_ms": (
        'histogram_quantile(0.95, sum by (le) '
        '(rate(traces_spanmetrics_duration_milliseconds_bucket{service_name="teastore-webui"}[5m])))'
    ),
    "webui_p99_ms": (
        'histogram_quantile(0.99, sum by (le) '
        '(rate(traces_spanmetrics_duration_milliseconds_bucket{service_name="teastore-webui"}[5m])))'
    ),
    "oom_events_total": 'sum(ALERTS{alertname="PodOOMKilled"})',
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def resolve_run_config(
    *,
    preset: str | None,
    users: int | None,
    spawn_rate: int | None,
    duration_sec: int | None,
) -> dict[str, int]:
    base = PRESETS[preset] if preset else PRESETS["steady-300"]
    cfg = {
        "users": base["users"] if users is None else users,
        "spawn_rate": base["spawn_rate"] if spawn_rate is None else spawn_rate,
        "duration_sec": base["duration_sec"] if duration_sec is None else duration_sec,
    }
    if cfg["users"] < 1 or cfg["users"] > 2000:
        raise ValueError(f"users must be between 1 and 2000 (got {cfg['users']})")
    if cfg["spawn_rate"] < 1 or cfg["spawn_rate"] > 200:
        raise ValueError(f"spawn_rate must be between 1 and 200 (got {cfg['spawn_rate']})")
    if cfg["duration_sec"] < 10 or cfg["duration_sec"] > 7200:
        raise ValueError(f"duration_sec must be between 10 and 7200 (got {cfg['duration_sec']})")
    return cfg


def build_locust_cmd(
    *,
    locustfile: Path,
    host: str,
    users: int,
    spawn_rate: int,
    duration_sec: int,
    csv_prefix: Path,
) -> list[str]:
    return [
        "locust",
        "-f",
        str(locustfile),
        "--host",
        host,
        "--users",
        str(users),
        "--spawn-rate",
        str(spawn_rate),
        "--run-time",
        f"{duration_sec}s",
        "--headless",
        "--csv",
        str(csv_prefix),
    ]


def _query_prom(prom_url: str, expr: str) -> list[dict[str, Any]]:
    parsed = urllib.parse.urlparse(prom_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported prom_url scheme: {parsed.scheme}")
    q = urllib.parse.urlencode({"query": expr})
    url = f"{prom_url.rstrip('/')}/api/v1/query?{q}"
    with urllib.request.urlopen(url, timeout=10) as resp:  # nosec B310
        data = json.loads(resp.read().decode("utf-8"))
    return list(data.get("data", {}).get("result") or [])


def _query_loki_alert_latency_ms(loki_url: str) -> float:
    parsed = urllib.parse.urlparse(loki_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported loki_url scheme: {parsed.scheme}")
    q = urllib.parse.urlencode({"query": '{job="alertmanager-history"}', "limit": 20})
    url = f"{loki_url.rstrip('/')}/loki/api/v1/query_range?{q}"
    with urllib.request.urlopen(url, timeout=10) as resp:  # nosec B310
        data = json.loads(resp.read().decode("utf-8"))
    streams = data.get("data", {}).get("result") or []
    latencies: list[float] = []
    for stream in streams:
        for ts_ns_str, line in stream.get("values") or []:
            try:
                entry = json.loads(line)
                starts_at = str(entry.get("startsAt") or "").replace("Z", "+00:00")
                if not starts_at:
                    continue
                t_alert_ms = datetime.fromisoformat(starts_at).timestamp() * 1000.0
                t_ingested_ms = int(ts_ns_str) / 1_000_000.0
                if t_ingested_ms >= t_alert_ms:
                    latencies.append(t_ingested_ms - t_alert_ms)
            except (ValueError, TypeError):
                continue
    return round(sum(latencies) / len(latencies), 2) if latencies else 0.0


def _first_scalar(result: list[dict[str, Any]]) -> float:
    if not result:
        return 0.0
    val = result[0].get("value") or [0, "0"]
    try:
        return round(float(val[1]), 3)
    except (ValueError, TypeError, IndexError):
        return 0.0


def parse_locust_stats_csv(csv_path: Path) -> dict[str, float]:
    if not csv_path.exists():
        return {"p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "error_rate_pct": 0.0, "requests_total": 0.0}
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    agg = next((r for r in rows if r.get("Name") == "Aggregated"), None)
    if not agg:
        return {"p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "error_rate_pct": 0.0, "requests_total": 0.0}
    req_count = float(agg.get("Request Count") or 0.0)
    fail_count = float(agg.get("Failure Count") or 0.0)
    err_pct = round((fail_count / req_count) * 100.0, 3) if req_count > 0 else 0.0
    return {
        "p50_ms": float(agg.get("50%") or 0.0),
        "p95_ms": float(agg.get("95%") or 0.0),
        "p99_ms": float(agg.get("99%") or 0.0),
        "error_rate_pct": err_pct,
        "requests_total": req_count,
    }


def collect_mock_metrics(*, mode: str, users: int, duration_sec: int) -> dict[str, Any]:
    """Deterministic fixture metrics used in --dry-run offline validation."""
    factor = 1.0 if mode == "split-pipeline" else 1.45
    return {
        "hub_spoke_mem_bytes": {"hub-k3d": round(2_800_000_000 * factor), "aws-k3d": round(900_000_000 * factor), "azure-k3d": round(1_050_000_000 * factor)},
        "hub_spoke_cpu_cores": {"hub-k3d": round(1.25 * factor, 3), "aws-k3d": round(0.65 * factor, 3), "azure-k3d": round(0.75 * factor, 3)},
        "span_send_failed_total": 0.0 if mode == "split-pipeline" else 18.0,
        "span_refused_total": 0.0 if mode == "split-pipeline" else 42.0,
        "webui_p50_ms": round(42.0 * factor, 2),
        "webui_p95_ms": round(185.0 * factor, 2),
        "webui_p99_ms": round(310.0 * factor, 2),
        "http_error_rate_pct": 0.05 if mode == "split-pipeline" else 0.85,
        "oom_events_total": 0 if mode == "split-pipeline" else 1,
        "alert_ingest_latency_ms": 1240.0,
        "requests_total": float(users * max(1, duration_sec // 2)),
    }


def collect_live_metrics(prom_url: str, loki_url: str, locust_csv: Path) -> dict[str, Any]:
    mem_res = _query_prom(prom_url, PROMQL_QUERIES["hub_spoke_mem_bytes"])
    cpu_res = _query_prom(prom_url, PROMQL_QUERIES["hub_spoke_cpu_cores"])
    mem_by_cluster = {str(r.get("metric", {}).get("k8s_cluster_name", "unknown")): float((r.get("value") or [0, 0])[1]) for r in mem_res}
    cpu_by_cluster = {str(r.get("metric", {}).get("k8s_cluster_name", "unknown")): round(float((r.get("value") or [0, 0])[1]), 3) for r in cpu_res}
    locust_stats = parse_locust_stats_csv(locust_csv)
    return {
        "hub_spoke_mem_bytes": mem_by_cluster,
        "hub_spoke_cpu_cores": cpu_by_cluster,
        "span_send_failed_total": _first_scalar(_query_prom(prom_url, PROMQL_QUERIES["span_send_failed_total"])),
        "span_refused_total": _first_scalar(_query_prom(prom_url, PROMQL_QUERIES["span_refused_total"])),
        "webui_p50_ms": locust_stats["p50_ms"] or _first_scalar(_query_prom(prom_url, PROMQL_QUERIES["webui_p50_ms"])),
        "webui_p95_ms": locust_stats["p95_ms"] or _first_scalar(_query_prom(prom_url, PROMQL_QUERIES["webui_p95_ms"])),
        "webui_p99_ms": locust_stats["p99_ms"] or _first_scalar(_query_prom(prom_url, PROMQL_QUERIES["webui_p99_ms"])),
        "http_error_rate_pct": locust_stats["error_rate_pct"],
        "oom_events_total": int(_first_scalar(_query_prom(prom_url, PROMQL_QUERIES["oom_events_total"]))),
        "alert_ingest_latency_ms": _query_loki_alert_latency_ms(loki_url),
        "requests_total": locust_stats["requests_total"],
    }


def write_outputs(output_dir: Path, payload: dict[str, Any]) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "results.json"
    csv_path = output_dir / "summary.csv"
    md_path = output_dir / "report.md"

    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    m = payload["metrics"]
    flat_row = {
        "timestamp": payload["timestamp"],
        "mode": payload["mode"],
        "preset": payload["preset"] or "custom",
        "users": payload["users"],
        "spawn_rate": payload["spawn_rate"],
        "duration_sec": payload["duration_sec"],
        "dry_run": payload["dry_run"],
        "span_send_failed_total": m["span_send_failed_total"],
        "span_refused_total": m["span_refused_total"],
        "webui_p50_ms": m["webui_p50_ms"],
        "webui_p95_ms": m["webui_p95_ms"],
        "webui_p99_ms": m["webui_p99_ms"],
        "http_error_rate_pct": m["http_error_rate_pct"],
        "oom_events_total": m["oom_events_total"],
        "alert_ingest_latency_ms": m["alert_ingest_latency_ms"],
        "requests_total": m["requests_total"],
    }
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(flat_row.keys()))
        writer.writeheader()
        writer.writerow(flat_row)

    mem_lines = ", ".join(f"{k}: {v / (1024 ** 2):.1f} MiB" for k, v in sorted(m["hub_spoke_mem_bytes"].items()))
    cpu_lines = ", ".join(f"{k}: {v:.3f} cores" for k, v in sorted(m["hub_spoke_cpu_cores"].items()))
    md_content = "\n".join([
        "# Ablation Benchmark Report",
        "",
        f"- **Timestamp (UTC):** {payload['timestamp']}",
        f"- **Mode:** `{payload['mode']}`",
        f"- **Preset:** `{payload['preset'] or 'custom'}` ({payload['users']} users, spawn-rate {payload['spawn_rate']}/s, {payload['duration_sec']}s)",
        f"- **Dry Run:** `{payload['dry_run']}`",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Hub/Spoke Memory | {mem_lines or 'n/a'} |",
        f"| Hub/Spoke CPU | {cpu_lines or 'n/a'} |",
        f"| Span Send Failed | {m['span_send_failed_total']} |",
        f"| Span Refused | {m['span_refused_total']} |",
        f"| WebUI P50 / P95 / P99 (ms) | {m['webui_p50_ms']} / {m['webui_p95_ms']} / {m['webui_p99_ms']} |",
        f"| HTTP Error Rate (%) | {m['http_error_rate_pct']} |",
        f"| PodOOMKilled Events | {m['oom_events_total']} |",
        f"| Alert Ingest Latency (ms) | {m['alert_ingest_latency_ms']} |",
        f"| Total Requests | {m['requests_total']} |",
        "",
    ])
    md_path.write_text(md_content, encoding="utf-8")
    return json_path, csv_path, md_path


def run_benchmark(
    *,
    mode: str,
    preset: str | None,
    users: int | None,
    spawn_rate: int | None,
    duration_sec: int | None,
    host: str,
    prom_url: str,
    loki_url: str,
    output_dir: Path,
    locustfile: Path = DEFAULT_LOCUSTFILE,
    dry_run: bool = False,
) -> dict[str, Any]:
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {SUPPORTED_MODES}")
    cfg = resolve_run_config(preset=preset, users=users, spawn_rate=spawn_rate, duration_sec=duration_sec)
    csv_prefix = output_dir / f"locust-{mode}"
    cmd = build_locust_cmd(
        locustfile=locustfile,
        host=host,
        users=cfg["users"],
        spawn_rate=cfg["spawn_rate"],
        duration_sec=cfg["duration_sec"],
        csv_prefix=csv_prefix,
    )

    if dry_run:
        print(f"[DRY-RUN] {' '.join(cmd)}")
        metrics = collect_mock_metrics(mode=mode, users=cfg["users"], duration_sec=cfg["duration_sec"])
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"Locust exited with code {res.returncode}: {res.stderr.strip()}")
        metrics = collect_live_metrics(prom_url, loki_url, Path(f"{csv_prefix}_stats.csv"))

    payload: dict[str, Any] = {
        "timestamp": _utc_now_iso(),
        "mode": mode,
        "preset": preset,
        "users": cfg["users"],
        "spawn_rate": cfg["spawn_rate"],
        "duration_sec": cfg["duration_sec"],
        "dry_run": dry_run,
        "locust_cmd": cmd,
        "metrics": metrics,
    }
    write_outputs(output_dir, payload)
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run 300-500 user TeaStore ablation benchmark and export reports.")
    parser.add_argument("--mode", choices=SUPPORTED_MODES, default="split-pipeline", help="Ablation mode")
    parser.add_argument("--preset", choices=sorted(PRESETS), default="steady-300", help="Load preset")
    parser.add_argument("--users", type=int, default=None, help="Override concurrent users")
    parser.add_argument("--spawn-rate", type=int, default=None, help="Override spawn rate (users/sec)")
    parser.add_argument("--duration-sec", type=int, default=None, help="Override run duration in seconds")
    parser.add_argument("--host", default="http://localhost:8080", help="Target TeaStore host URL")
    parser.add_argument("--prom-url", default="http://localhost:9090", help="Prometheus/Thanos Query URL")
    parser.add_argument("--loki-url", default="http://localhost:3100", help="Loki URL")
    parser.add_argument("--output-dir", default=".out/bench", help="Output directory for JSON/CSV/Markdown reports")
    parser.add_argument("--locustfile", default=str(DEFAULT_LOCUSTFILE), help="Path to locustfile.py")
    parser.add_argument("--dry-run", action="store_true", help="Skip Locust execution and use deterministic mock metrics")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = run_benchmark(
            mode=args.mode,
            preset=args.preset,
            users=args.users,
            spawn_rate=args.spawn_rate,
            duration_sec=args.duration_sec,
            host=args.host,
            prom_url=args.prom_url,
            loki_url=args.loki_url,
            output_dir=Path(args.output_dir),
            locustfile=Path(args.locustfile),
            dry_run=args.dry_run,
        )
        print(json.dumps({"status": "ok", "output_dir": args.output_dir, "mode": payload["mode"], "dry_run": payload["dry_run"]}))
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
