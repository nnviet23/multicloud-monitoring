#!/usr/bin/env python3
"""Publish DevSecOps SARIF v2.1.0 security reports into Loki (90d) and Hub OTel OTLP/HTTP (:4318).

Security guarantees:
  - Never persists private keys/certificates into Git or CI artifacts.
  - Supports custom TLS SNI (`--otel-sni`, default `hub-gateway.hub.multicloud.local`) so mTLS
    hostname verification succeeds even when tunneling via `kubectl port-forward 127.0.0.1:14318:4318`.
  - Attaches deterministic `fingerprint`, `run_id`, `commit_sha`, and `branch` so Grafana Row 3
    can deduplicate open findings by latest `run_id` on `branch="main"`.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import ssl
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any


def parse_sarif_file(
    sarif_path: Path,
    *,
    commit_sha: str,
    run_id: str,
    branch: str,
) -> list[dict[str, Any]]:
    """Parse a single SARIF v2.1.0 file into normalized DevSecOps finding records."""
    doc = json.loads(sarif_path.read_text(encoding="utf-8"))
    findings: list[dict[str, Any]] = []

    for run in doc.get("runs") or []:
        driver = (run.get("tool") or {}).get("driver") or {}
        tool_name = str(driver.get("name") or sarif_path.stem).lower()
        rules_index = {
            r.get("id"): r for r in (driver.get("rules") or []) if isinstance(r, dict) and r.get("id")
        }

        for result in run.get("results") or []:
            rule_id = str(result.get("ruleId") or "unknown")
            level = str(result.get("level") or "").lower()
            if not level:
                rule_cfg = (rules_index.get(rule_id) or {}).get("defaultConfiguration") or {}
                level = str(rule_cfg.get("level") or "warning").lower()

            severity = {"error": "HIGH", "warning": "MEDIUM", "note": "LOW"}.get(level, level.upper())
            locations = result.get("locations") or []
            file_path = "unknown"
            line = 0
            if locations:
                phys = (locations[0].get("physicalLocation") or {})
                file_path = str((phys.get("artifactLocation") or {}).get("uri") or "unknown")
                line = int((phys.get("region") or {}).get("startLine") or 0)

            partial_fps = result.get("partialFingerprints") or {}
            fp_raw = next(iter(partial_fps.values()), None) or f"{tool_name}:{rule_id}:{file_path}:{line}"
            fingerprint = hashlib.sha256(str(fp_raw).encode("utf-8")).hexdigest()[:16]

            findings.append(
                {
                    "tool_name": tool_name,
                    "rule_id": rule_id,
                    "severity": severity,
                    "file_path": file_path,
                    "line": line,
                    "commit_sha": commit_sha,
                    "run_id": run_id,
                    "branch": branch,
                    "fingerprint": fingerprint,
                    "message": str((result.get("message") or {}).get("text") or "")[:300],
                }
            )

    return findings


def build_loki_streams(findings: list[dict[str, Any]], now_ns_fn=time.time_ns) -> dict[str, Any]:
    """Group findings into low-cardinality Loki streams (job='cicd-security')."""
    base_ns = int(now_ns_fn())
    grouped: dict[tuple[str, str], list[list[str]]] = {}
    for idx, item in enumerate(findings):
        key = (str(item["branch"]), str(item["tool_name"]))
        grouped.setdefault(key, []).append([str(base_ns + idx), json.dumps(item, ensure_ascii=False)])

    return {
        "streams": [
            {
                "stream": {
                    "job": "cicd-security",
                    "branch": branch,
                    "tool_name": tool_name,
                },
                "values": values,
            }
            for (branch, tool_name), values in grouped.items()
        ]
    }


def build_otlp_metric_payload(
    findings: list[dict[str, Any]],
    *,
    commit_sha: str,
    run_id: str,
    branch: str,
    now_ns_fn=time.time_ns,
) -> dict[str, Any]:
    """Build OTLP/HTTP JSON ExportMetricsServiceRequest summarizing findings per tool & severity."""
    ts_ns = str(int(now_ns_fn()))
    counts: dict[tuple[str, str], int] = {}
    for item in findings:
        key = (str(item["tool_name"]), str(item["severity"]))
        counts[key] = counts.get(key, 0) + 1

    data_points = [
        {
            "attributes": [
                {"key": "tool.name", "value": {"stringValue": tool}},
                {"key": "finding.severity", "value": {"stringValue": sev}},
                {"key": "vcs.ref.head.name", "value": {"stringValue": branch}},
                {"key": "vcs.ref.head.revision", "value": {"stringValue": commit_sha}},
                {"key": "cicd.pipeline.run.id", "value": {"stringValue": run_id}},
            ],
            "startTimeUnixNano": ts_ns,
            "timeUnixNano": ts_ns,
            "asInt": str(cnt),
        }
        for (tool, sev), cnt in sorted(counts.items())
    ]

    return {
        "resourceMetrics": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "cicd-security-publisher"}},
                        {"key": "k8s.cluster.name", "value": {"stringValue": "hub-k3d"}},
                        {"key": "cloud.provider", "value": {"stringValue": "hub"}},
                        {"key": "deployment.environment.name", "value": {"stringValue": "production"}},
                    ]
                },
                "scopeMetrics": [
                    {
                        "scope": {"name": "multicloud.cicd.security"},
                        "metrics": [
                            {
                                "name": "cicd.security.findings",
                                "unit": "{finding}",
                                "sum": {
                                    "aggregationTemporality": 1,
                                    "isMonotonic": True,
                                    "dataPoints": data_points,
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    }


def _create_mtls_ssl_context(ca_pem: bytes, cert_pem: bytes, key_pem: bytes) -> tuple[ssl.SSLContext, list[Path]]:
    """Create a strict TLS 1.3 mTLS context using ephemeral 0600 temp files cleaned up by caller."""
    temp_paths: list[Path] = []
    try:
        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_verify_locations(cadata=ca_pem.decode("utf-8"))

        with tempfile.NamedTemporaryFile(mode="wb", prefix="otel-cert-", suffix=".pem", delete=False) as cf:
            cf.write(cert_pem)
            cert_path = Path(cf.name)
            temp_paths.append(cert_path)
        with tempfile.NamedTemporaryFile(mode="wb", prefix="otel-key-", suffix=".pem", delete=False) as kf:
            kf.write(key_pem)
            key_path = Path(kf.name)
            temp_paths.append(key_path)

        os.chmod(cert_path, 0o600)
        os.chmod(key_path, 0o600)
        ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
        return ctx, temp_paths
    except Exception:
        for p in temp_paths:
            p.unlink(missing_ok=True)
        raise


def _load_mtls_secret_from_cluster(kube_context: str, namespace: str, secret_name: str) -> tuple[bytes, bytes, bytes]:
    raw = subprocess.check_output(
        ["kubectl", "--context", kube_context, "-n", namespace, "get", "secret", secret_name, "-o", "json"],
        text=True,
    )
    data = (json.loads(raw).get("data") or {})
    return (
        base64.b64decode(data["ca.crt"]),
        base64.b64decode(data["tls.crt"]),
        base64.b64decode(data["tls.key"]),
    )


class _SNIHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection allowing explicit TLS SNI hostname when connecting via loopback port-forward."""

    def __init__(self, host: str, port: int, *, context: ssl.SSLContext, sni_hostname: str, timeout: float = 10.0):
        super().__init__(host, port, context=context, timeout=timeout)
        self._sni_hostname = sni_hostname

    def connect(self) -> None:
        raw_sock = http.client.socket.create_connection((self.host, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(raw_sock, server_hostname=self._sni_hostname)


def post_otlp_mtls(
    endpoint: str,
    payload: dict[str, Any],
    *,
    ca_pem: bytes,
    cert_pem: bytes,
    key_pem: bytes,
    sni_hostname: str = "hub-gateway.hub.multicloud.local",
) -> int:
    parsed = urllib.parse.urlparse(endpoint)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 4318
    path = parsed.path or "/v1/metrics"
    body = json.dumps(payload).encode("utf-8")

    ctx, temp_paths = _create_mtls_ssl_context(ca_pem, cert_pem, key_pem)
    try:
        conn = _SNIHTTPSConnection(host, port, context=ctx, sni_hostname=sni_hostname)
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        resp.read()
        conn.close()
        return int(resp.status)
    finally:
        for p in temp_paths:
            p.unlink(missing_ok=True)


def post_loki(loki_url: str, payload: dict[str, Any], timeout: float = 10.0) -> int:
    if not payload.get("streams"):
        return 204
    parsed = urllib.parse.urlparse(loki_url.rstrip("/"))
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Unsupported or invalid Loki URL scheme/host: {loki_url!r}")
    base_path = parsed.path.rstrip("/")
    path = f"{base_path}/loki/api/v1/push"
    body = json.dumps(payload).encode("utf-8")
    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    conn = conn_cls(parsed.hostname, port, timeout=timeout)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        resp.read()
        return int(resp.status)
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish SARIF security findings to Loki & Hub OTel (:4318 mTLS)")
    parser.add_argument("--reports-dir", type=Path, required=True, help="Directory containing *.sarif files")
    parser.add_argument("--loki-url", default=os.getenv("LOKI_URL", "http://127.0.0.1:3100"))
    parser.add_argument("--otel-endpoint", default=os.getenv("OTEL_HTTP_ENDPOINT", "https://127.0.0.1:4318/v1/metrics"))
    parser.add_argument("--otel-sni", default=os.getenv("OTEL_TLS_SNI", "hub-gateway.hub.multicloud.local"))
    parser.add_argument("--hub-context", default=os.getenv("HUB_CTX", "k3d-hub-k3d"))
    parser.add_argument("--cert-secret", default="otel-cicd-client-tls")
    parser.add_argument("--commit-sha", default=os.getenv("GITHUB_SHA", "local-dev"))
    parser.add_argument("--run-id", default=os.getenv("GITHUB_RUN_ID", "0"))
    parser.add_argument("--branch", default=os.getenv("GITHUB_REF_NAME", "main"))
    parser.add_argument("--dry-run", action="store_true", help="Parse and build payloads without sending network traffic")
    args = parser.parse_args()

    sarif_files = sorted(args.reports_dir.glob("*.sarif"))
    all_findings: list[dict[str, Any]] = []
    for sf in sarif_files:
        all_findings.extend(
            parse_sarif_file(sf, commit_sha=args.commit_sha, run_id=args.run_id, branch=args.branch)
        )

    loki_payload = build_loki_streams(all_findings)
    otlp_payload = build_otlp_metric_payload(
        all_findings, commit_sha=args.commit_sha, run_id=args.run_id, branch=args.branch
    )

    if args.dry_run:
        print(
            json.dumps(
                {
                    "sarif_files": len(sarif_files),
                    "findings": len(all_findings),
                    "loki_streams": len(loki_payload["streams"]),
                    "otlp_datapoints": len(
                        otlp_payload["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["sum"]["dataPoints"]
                    ),
                },
                indent=2,
            )
        )
        return 0

    loki_status = post_loki(args.loki_url, loki_payload)
    ca_pem, cert_pem, key_pem = _load_mtls_secret_from_cluster(args.hub_context, "monitoring", args.cert_secret)
    otlp_status = post_otlp_mtls(
        args.otel_endpoint,
        otlp_payload,
        ca_pem=ca_pem,
        cert_pem=cert_pem,
        key_pem=key_pem,
        sni_hostname=args.otel_sni,
    )
    print(f"[OK] Published {len(all_findings)} findings -> Loki HTTP {loki_status}, OTel :4318 mTLS HTTP {otlp_status}")
    return 0 if (loki_status < 300 and otlp_status < 300) else 1


if __name__ == "__main__":
    raise SystemExit(main())
