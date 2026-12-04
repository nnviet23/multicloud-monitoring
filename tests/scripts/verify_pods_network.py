#!/usr/bin/env python3
"""Non-interactive 6-step pod & network verification across all 3 k3d clusters."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class WorkloadTarget:
    context: str
    namespace: str
    app_label: str
    service: str
    port: int
    health_path: str | None = None
    label_selector: str | None = None


TARGETS: list[WorkloadTarget] = [
    # Hub Cluster (k3d-hub-k3d)
    WorkloadTarget("k3d-hub-k3d", "storage", "minio", "minio", 9000, "/minio/health/live"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "prometheus", "kube-prometheus-stack-prometheus", 9090, "/-/ready", "app.kubernetes.io/name=prometheus"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "thanos-query", "thanos-query", 9090, "/-/ready"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "thanos-store", "thanos-store", 10902, "/-/ready"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "loki", "loki", 3100, "/ready"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "tempo", "tempo", 3200, "/ready"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "grafana", "grafana", 3000, "/api/health"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "pyrra", "pyrra", 9099, "/metrics"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "robusta-runner", "robusta-runner", 5000, "/healthz"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "alertmanager", "alertmanager", 9093, "/-/ready"),
    WorkloadTarget("k3d-hub-k3d", "monitoring", "otel-collector-hub", "otel-collector-hub", 4317, None),
    WorkloadTarget("k3d-hub-k3d", "kube-system", "sealed-secrets-controller", "sealed-secrets-controller", 8080, "/healthz", "app.kubernetes.io/name=sealed-secrets"),
    WorkloadTarget("k3d-hub-k3d", "cert-manager", "cert-manager", "cert-manager", 9402, None, "app.kubernetes.io/name=cert-manager"),
    WorkloadTarget("k3d-hub-k3d", "cert-manager", "cert-manager-cainjector", "cert-manager-cainjector", 9402, None, "app.kubernetes.io/name=cainjector"),
    WorkloadTarget("k3d-hub-k3d", "cert-manager", "cert-manager-webhook", "cert-manager-webhook", 443, None, "app.kubernetes.io/name=webhook"),
    WorkloadTarget("k3d-hub-k3d", "argocd", "argocd-server", "argocd-server", 443, None),
    # AWS Spoke (k3d-aws-k3d)
    WorkloadTarget("k3d-aws-k3d", "teastore", "teastore-registry", "teastore-registry", 8080, "/tools.descartes.teastore.registry/rest/ready/isready"),
    WorkloadTarget("k3d-aws-k3d", "teastore", "teastore-auth", "teastore-auth", 8080, "/tools.descartes.teastore.auth/rest/ready/isready"),
    WorkloadTarget("k3d-aws-k3d", "teastore", "teastore-image", "teastore-image", 8080, "/tools.descartes.teastore.image/rest/ready/isready"),
    WorkloadTarget("k3d-aws-k3d", "teastore", "teastore-recommender", "teastore-recommender", 8080, "/tools.descartes.teastore.recommender/rest/ready/isready"),
    WorkloadTarget("k3d-aws-k3d", "teastore", "teastore-webui", "teastore-webui", 8080, "/tools.descartes.teastore.webui/"),
    WorkloadTarget("k3d-aws-k3d", "monitoring", "otel-collector-spoke", "otel-collector-spoke", 4317, None),
    # Azure Spoke (k3d-azure-k3d)
    WorkloadTarget("k3d-azure-k3d", "teastore", "teastore-db", "teastore-db", 3306, None),
    WorkloadTarget("k3d-azure-k3d", "teastore", "teastore-persistence", "teastore-persistence", 8080, "/tools.descartes.teastore.persistence/rest/ready/isready"),
    WorkloadTarget("k3d-azure-k3d", "monitoring", "otel-collector-spoke", "otel-collector-spoke", 4317, None),
]

HOST_UI_PORTS: list[tuple[str, int, str | None]] = [
    ("Grafana", 3000, "/api/health"),
    ("TeaStore WebUI", 8080, "/tools.descartes.teastore.webui/"),
    ("MinIO Console", 9001, "/"),
    ("Thanos Query", 9090, "/-/ready"),
    ("Pyrra SLO", 9099, "/metrics"),
]


def run_kubectl(args: list[str], timeout: int = 8) -> tuple[int, str]:
    try:
        res = subprocess.run(
            ["kubectl", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.returncode, (res.stdout or res.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "kubectl timeout"
    except FileNotFoundError:
        return 127, "kubectl not found"


def check_pod_and_endpoints(t: WorkloadTarget) -> tuple[bool, str]:
    selector = t.label_selector or f"app={t.app_label}"
    rc, out = run_kubectl([
        "--context", t.context, "-n", t.namespace,
        "get", "pods", "-l", selector, "-o", "json",
    ])
    if rc != 0:
        return False, f"pod query failed: {out}"
    items = json.loads(out).get("items", [])
    if not items:
        return False, "no pods found"
    ready = any(
        c.get("type") == "Ready" and c.get("status") == "True"
        for p in items
        for c in p.get("status", {}).get("conditions", [])
    )
    if not ready:
        phase = items[0].get("status", {}).get("phase", "Unknown")
        return False, f"pod not Ready (phase={phase})"

    rc_ep, out_ep = run_kubectl([
        "--context", t.context, "-n", t.namespace,
        "get", "endpoints", t.service, "-o", "json",
    ])
    if rc_ep != 0:
        return False, f"endpoints missing: {out_ep}"
    subsets = json.loads(out_ep).get("subsets", [])
    if not any(s.get("addresses") for s in subsets):
        return False, "no ready endpoint addresses (check selector/NetworkPolicy)"
    return True, "Pod Ready + Endpoints OK"


def check_host_port(name: str, port: int, path: str | None) -> tuple[bool, str]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(3)
        if sock.connect_ex(("127.0.0.1", port)) != 0:
            return False, f"localhost:{port} unreachable"
    if path:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="GET")
            with urllib.request.urlopen(req, timeout=4) as resp:
                if resp.status >= 400:
                    return False, f"HTTP {resp.status}"
        except Exception as exc:
            return False, f"HTTP error: {exc}"
    return True, f"localhost:{port} OK"


def main() -> int:
    failures = 0
    print(f"{'CLUSTER':<14} {'NAMESPACE':<12} {'SERVICE':<26} {'STATUS':<6} DETAIL")
    print("-" * 88)
    for t in TARGETS:
        ok, detail = check_pod_and_endpoints(t)
        status = "PASS" if ok else "FAIL"
        if not ok:
            failures += 1
        print(f"{t.context:<14} {t.namespace:<12} {t.service:<26} {status:<6} {detail}")

    print("\nHost LoadBalancer / UI Ports:")
    print("-" * 88)
    for name, port, path in HOST_UI_PORTS:
        ok, detail = check_host_port(name, port, path)
        status = "PASS" if ok else "FAIL"
        if not ok:
            failures += 1
        print(f"{name:<26} {status:<6} {detail}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
