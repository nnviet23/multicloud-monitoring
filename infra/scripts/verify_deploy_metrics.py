#!/usr/bin/env python3
"""Post-Deploy Metric Verification & Guardrailed Auto-Rollback (ADR-v2 §5).

Queries Thanos Query for OTel Collector health, TeaStore error ratio, and P95 latency:
  - InfraTimeout: Thanos unreachable / query failed -> exit 2 WITHOUT rollback.
  - NoTraffic:    Empty vector or NaN (no active load) -> log warning & PASS (exit 0).
  - Healthy:      Thresholds respected -> exit 0.
  - MetricRegression: Threshold violated -> optionally run `kubectl rollout undo` ONLY
    against the explicit allowlisted TeaStore deployments, then exit 1.
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import subprocess
import sys
import urllib.parse

DEFAULT_ALLOWLIST_DEPLOYMENTS = (
    "teastore-webui",
    "teastore-auth",
    "teastore-image",
    "teastore-recommender",
)


def query_thanos_instant(thanos_url: str, expr: str, timeout: float = 8.0) -> list[dict]:
    """Query Thanos /api/v1/query using validated HTTP/HTTPS scheme (Bandit B310 safe)."""
    parsed = urllib.parse.urlparse(thanos_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid Thanos URL scheme/host: {thanos_url!r}")
    base_path = parsed.path.rstrip("/")
    query_str = urllib.parse.urlencode({"query": expr})
    req_path = f"{base_path}/api/v1/query?{query_str}"

    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    conn = conn_cls(parsed.hostname, port, timeout=timeout)
    try:
        conn.request("GET", req_path)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        if resp.status >= 400:
            raise OSError(f"Thanos HTTP {resp.status}: {body[:200]}")
        payload = json.loads(body)
        if payload.get("status") != "success":
            raise OSError(f"Thanos query unsuccessful: {payload}")
        return list((payload.get("data") or {}).get("result") or [])
    finally:
        conn.close()


def _extract_scalar(results: list[dict]) -> float | None:
    if not results:
        return None
    val_pair = results[0].get("value") or []
    if len(val_pair) < 2:
        return None
    try:
        num = float(val_pair[1])
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return num


def rollback_deployments(
    deployments: list[str],
    *,
    context: str,
    namespace: str,
    run_cmd=subprocess.run,
) -> None:
    """Execute kubectl rollout undo strictly on allowlisted Deployment names."""
    allowed = set(DEFAULT_ALLOWLIST_DEPLOYMENTS)
    for dep in deployments:
        if dep not in allowed:
            raise ValueError(f"Deployment '{dep}' is outside the auto-rollback allowlist {sorted(allowed)}")
        cmd = ["kubectl", "--context", context, "-n", namespace, "rollout", "undo", f"deployment/{dep}"]
        res = run_cmd(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            print(f"[WARN] rollout undo failed for {dep}: {res.stderr.strip()}", file=sys.stderr)
        else:
            print(f"[ROLLBACK] Rolled back {namespace}/deployment/{dep} on {context}")


def evaluate_metrics(
    *,
    thanos_url: str,
    max_error_ratio: float = 0.05,
    max_p95_ms: float = 500.0,
    query_fn=query_thanos_instant,
) -> tuple[str, str]:
    """Return (classification, detail) in {'Healthy', 'NoTraffic', 'MetricRegression', 'InfraTimeout'}."""
    try:
        up_res = query_fn(thanos_url, 'min(up{job=~".*otel-collector.*"})')
        err_res = query_fn(thanos_url, "max(teastore:error_ratio:5m)")
        p95_res = query_fn(thanos_url, "max(teastore:latency_p95_ms:5m)")
    except (OSError, ValueError, TimeoutError, json.JSONDecodeError) as exc:
        return ("InfraTimeout", f"Thanos unreachable or query error: {exc}")

    up_val = _extract_scalar(up_res)
    if up_val is not None and up_val < 1.0:
        return ("MetricRegression", f"OTel collector health min(up)={up_val} < 1.0")

    err_val = _extract_scalar(err_res)
    p95_val = _extract_scalar(p95_res)
    if err_val is None and p95_val is None:
        return ("NoTraffic", "No active TeaStore traffic/NaN in 5m window; skipping regression fail/rollback.")

    violations: list[str] = []
    if err_val is not None and err_val > max_error_ratio:
        violations.append(f"error_ratio={err_val:.4f} > {max_error_ratio:.4f}")
    if p95_val is not None and p95_val > max_p95_ms:
        violations.append(f"p95_ms={p95_val:.1f} > {max_p95_ms:.1f}")

    if violations:
        return ("MetricRegression", "; ".join(violations))
    return ("Healthy", f"error_ratio={err_val}, p95_ms={p95_val}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify post-deploy metrics via Thanos Query")
    parser.add_argument("--thanos-url", default=os.getenv("THANOS_URL", "http://localhost:9090"))
    parser.add_argument("--max-error-ratio", type=float, default=0.05)
    parser.add_argument("--max-p95-ms", type=float, default=500.0)
    parser.add_argument("--auto-rollback", action="store_true")
    parser.add_argument("--rollback-context", default=os.getenv("AWS_CTX", "k3d-aws-k3d"))
    parser.add_argument("--rollback-namespace", default="teastore")
    parser.add_argument(
        "--rollback-deployments",
        default=",".join(DEFAULT_ALLOWLIST_DEPLOYMENTS),
        help="Comma-separated allowlisted Deployment names to undo on MetricRegression",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.dry_run:
        print(json.dumps({"status": "dry-run", "thanos_url": args.thanos_url}))
        return 0

    status, detail = evaluate_metrics(
        thanos_url=args.thanos_url,
        max_error_ratio=args.max_error_ratio,
        max_p95_ms=args.max_p95_ms,
    )
    print(f"[{status}] {detail}")

    if status in ("Healthy", "NoTraffic"):
        return 0
    if status == "InfraTimeout":
        return 2

    if args.auto_rollback:
        deps = [d.strip() for d in args.rollback_deployments.split(",") if d.strip()]
        rollback_deployments(deps, context=args.rollback_context, namespace=args.rollback_namespace)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
