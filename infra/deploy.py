#!/usr/bin/env python3
"""Cross-platform declarative platform deployment module (replaces infra/scripts/deploy.sh).

Invoked via ``python -m infra.cli deploy`` (or ``python infra/cli.py deploy``).
All external commands flow through ``run_cmd`` so unit tests can mock execution cleanly.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import yaml
from rich.console import Console

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_FILE = REPO_ROOT / "infra" / "versions.yaml"

console = Console()

HUB_REQUIRED_SECRETS: list[tuple[str, str]] = [
    ("monitoring", "grafana-admin-creds"),
    ("monitoring", "loki-s3-creds"),
    ("monitoring", "tempo-s3-creds"),
    ("monitoring", "thanos-s3-creds"),
    ("monitoring", "robusta-secrets"),
    ("storage", "minio-creds"),
]

AZURE_REQUIRED_SECRETS: list[tuple[str, str]] = [
    ("teastore", "teastore-mysql-secret"),
    ("monitoring", "teastore-mysql-secret"),
]

HUB_HELM_RELEASE_ORDER: list[tuple[str, bool]] = [
    ("kube-prometheus-stack", True),
    ("thanos", True),
    ("loki", False),
    ("tempo", False),
    ("grafana", False),
    ("pyrra", False),
    ("alertmanager", False),
    ("robusta", False),
]


def load_versions(versions_path: Path = VERSIONS_FILE) -> dict:
    """Load the single-source-of-truth version catalog from infra/versions.yaml."""
    return yaml.safe_load(versions_path.read_text(encoding="utf-8"))


def default_run_cmd(
    cmd: list[str],
    *,
    stdin_data: str | None = None,
    capture: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Execute an external command and return CompletedProcess."""
    return subprocess.run(
        cmd,
        input=stdin_data,
        capture_output=capture,
        text=True,
        check=False,
    )


def _exec_or_fail(
    run_cmd: Callable[..., subprocess.CompletedProcess[str]],
    cmd: list[str],
    description: str,
    *,
    stdin_data: str | None = None,
) -> subprocess.CompletedProcess[str]:
    res = run_cmd(cmd, stdin_data=stdin_data)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(f"{description} failed (rc={res.returncode}): {err}")
    return res


def kubectl_apply_kustomize(
    run_cmd: Callable[..., subprocess.CompletedProcess[str]],
    context: str,
    kustomize_path: Path,
) -> None:
    """Apply a Kustomize directory using Server-Side Apply (--server-side --force-conflicts)."""
    _exec_or_fail(
        run_cmd,
        [
            "kubectl",
            "--context",
            context,
            "apply",
            "--server-side",
            "--force-conflicts",
            "-k",
            str(kustomize_path),
        ],
        f"kubectl server-side apply -k {kustomize_path} on {context}",
    )


def kubectl_apply_file(
    run_cmd: Callable[..., subprocess.CompletedProcess[str]],
    context: str,
    manifest_path: Path,
) -> None:
    """Apply a single manifest file using Server-Side Apply (--server-side --force-conflicts)."""
    _exec_or_fail(
        run_cmd,
        [
            "kubectl",
            "--context",
            context,
            "apply",
            "--server-side",
            "--force-conflicts",
            "-f",
            str(manifest_path),
        ],
        f"kubectl server-side apply -f {manifest_path} on {context}",
    )


def wait_for_secret(
    run_cmd: Callable[..., subprocess.CompletedProcess[str]],
    context: str,
    namespace: str,
    secret_name: str,
    timeout: int = 30,
    poll_interval: float = 2.0,
) -> bool:
    """Poll until a Kubernetes Secret exists or timeout expires."""
    deadline = time.monotonic() + timeout
    while True:
        res = run_cmd(["kubectl", "--context", context, "-n", namespace, "get", "secret", secret_name])
        if res.returncode == 0:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_interval)


def _helm_install_release(
    run_cmd: Callable[..., subprocess.CompletedProcess[str]],
    context: str,
    release_name: str,
    chart_cfg: dict,
    charts_dir: Path,
    repo_root: Path,
    *,
    create_namespace: bool = False,
    wait: bool = False,
    timeout: str = "300s",
) -> None:
    chart_tgz = charts_dir / chart_cfg["tgz"]
    values_file = repo_root / chart_cfg["values"]
    cmd = [
        "helm",
        "upgrade",
        "--install",
        release_name,
        str(chart_tgz),
        "--kube-context",
        context,
        "--namespace",
        chart_cfg["namespace"],
        "-f",
        str(values_file),
        "--timeout",
        timeout,
    ]
    if create_namespace:
        cmd.append("--create-namespace")
    if wait:
        cmd.append("--wait")
    _exec_or_fail(run_cmd, cmd, f"helm upgrade --install {release_name} on {context}")


def deploy_platform(
    *,
    hub_ctx: str = "k3d-hub-k3d",
    aws_ctx: str = "k3d-aws-k3d",
    azure_ctx: str = "k3d-azure-k3d",
    env_file: Path | None = None,
    repo_root: Path = REPO_ROOT,
    versions_path: Path = VERSIONS_FILE,
    charts_dir: Path | None = None,
    run_cmd: Callable[..., subprocess.CompletedProcess[str]] = default_run_cmd,
    apply_secrets_fn: Callable[..., None] | None = None,
    sync_certs_fn: Callable[..., None] | None = None,
    skip_secrets: bool = False,
) -> None:
    """Execute ordered declarative push-based deployment across Hub, AWS, and Azure k3d clusters."""
    versions = load_versions(versions_path)
    helm_charts: dict[str, dict] = versions["helm_charts"]
    resolved_charts_dir = charts_dir or (repo_root / ".cache" / "charts")
    resolved_env = env_file or (repo_root / ".env.enc")

    console.print("=" * 70)
    console.print(" Direct Multi-Cloud Platform Deployment (Python Push-Based CD)")
    console.print(" Server-Side Apply (--server-side) | SOPS RAM Secrets | 9 Helm Charts")
    console.print("=" * 70)

    # 0. Pre-flight: cluster reachability & cached 9 charts
    for ctx in (hub_ctx, aws_ctx, azure_ctx):
        _exec_or_fail(run_cmd, ["kubectl", "--context", ctx, "get", "nodes"], f"Cluster reachability check ({ctx})")

    missing_charts = [
        str(resolved_charts_dir / cfg["tgz"])
        for cfg in helm_charts.values()
        if not (resolved_charts_dir / cfg["tgz"]).is_file()
    ]
    if missing_charts:
        raise FileNotFoundError(
            f"Missing cached Helm chart(s): {', '.join(missing_charts)}. Pre-warm .cache/charts/ first."
        )

    # [Step 1/4] Hub Core, PKI & SOPS Secrets
    console.print(f"\n[Step 1/4] Hub Core, PKI & SOPS Secrets ({hub_ctx})...")
    _helm_install_release(
        run_cmd,
        hub_ctx,
        "cert-manager",
        helm_charts["cert-manager"],
        resolved_charts_dir,
        repo_root,
        create_namespace=True,
        wait=True,
    )

    # Ensure core namespaces exist before applying PKI or Secrets
    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/platform/storage/namespace")
    kubectl_apply_file(
        run_cmd, hub_ctx, repo_root / "deploy/platform/telemetry/otel-collector/gateway/00-namespace.yaml"
    )
    kubectl_apply_kustomize(run_cmd, aws_ctx, repo_root / "deploy/workloads/teastore/namespace")
    kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/workloads/teastore/namespace")

    # Wait for cert-manager-webhook before creating Certificates
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", hub_ctx, "-n", "cert-manager", "rollout", "status", "deployment/cert-manager-webhook", "--timeout=180s"],
        "Wait for cert-manager-webhook readiness",
    )

    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/platform/security/pki")

    # Wait for Certificates Ready and sync Spoke mTLS Secrets
    if sync_certs_fn is not None:
        sync_certs_fn(
            hub_context=hub_ctx,
            aws_context=aws_ctx,
            azure_context=azure_ctx,
            no_restart=True,
        )
    else:
        from infra.cli import sync_certs_cmd

        sync_certs_cmd(
            hub_context=hub_ctx,
            aws_context=aws_ctx,
            azure_context=azure_ctx,
            no_restart=True,
        )

    # Apply SOPS-decrypted Secrets directly from RAM via server-side apply (Hub + Azure)
    if not skip_secrets:
        if apply_secrets_fn is not None:
            apply_secrets_fn(env_file=resolved_env, target_cluster=None)
        else:
            from infra.cli import apply_secrets_cmd

            apply_secrets_cmd(env_file=resolved_env, target_cluster=None)

    for ns, sec in HUB_REQUIRED_SECRETS:
        if not wait_for_secret(run_cmd, hub_ctx, ns, sec, timeout=30):
            raise RuntimeError(f"Required Hub Secret/{sec} missing in namespace '{ns}' on {hub_ctx}")

    # [Step 2/4] Hub Storage (MinIO 4 buckets) & Observability Stack
    console.print(f"\n[Step 2/4] Hub Storage & Observability ({hub_ctx})...")
    run_cmd(["kubectl", "--context", hub_ctx, "-n", "storage", "delete", "job", "minio-init-buckets", "--ignore-not-found"])
    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/platform/storage/minio")
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", hub_ctx, "-n", "storage", "rollout", "status", "statefulset/minio", "--timeout=300s"],
        "Wait for MinIO StatefulSet ready",
    )
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", hub_ctx, "-n", "storage", "wait", "--for=condition=Complete", "job/minio-init-buckets", "--timeout=300s"],
        "Wait for MinIO 4-bucket init Job completion",
    )

    for release_name, should_wait in HUB_HELM_RELEASE_ORDER:
        _helm_install_release(
            run_cmd,
            hub_ctx,
            release_name,
            helm_charts[release_name],
            resolved_charts_dir,
            repo_root,
            wait=should_wait,
        )

    # [Step 3/4] Hub Telemetry Gateway, Alertmanager->Loki Bridge, Configs & NetworkPolicies
    console.print(f"\n[Step 3/4] Hub Telemetry Gateway, Loki Bridge, Configs & NetworkPolicies ({hub_ctx})...")
    for rel_path in (
        "deploy/platform/alerting/loki-bridge",
        "deploy/platform/telemetry/otel-collector/gateway",
        "deploy/platform/observability/grafana/datasources",
        "deploy/platform/observability/grafana/dashboards",
        "deploy/platform/observability/prometheus/rules",
        "deploy/platform/slo/pyrra/slos",
    ):
        kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / rel_path)

    for netpol_rel in (
        "deploy/policies/network/common/12-default-deny-monitoring-networkpolicy.yaml",
        "deploy/policies/network/common/13-allow-monitoring-traffic-networkpolicy.yaml",
        "deploy/policies/network/common/14-allow-robusta-egress-networkpolicy.yaml",
    ):
        kubectl_apply_file(run_cmd, hub_ctx, repo_root / netpol_rel)
    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/policies/network/hub")

    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", hub_ctx, "-n", "monitoring", "rollout", "status", "deployment/alertmanager-loki-bridge", "--timeout=120s"],
        "Wait for alertmanager-loki-bridge rollout",
    )
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", hub_ctx, "-n", "monitoring", "rollout", "restart", "deployment/otel-collector-hub"],
        "Restart otel-collector-hub",
    )
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", hub_ctx, "-n", "monitoring", "rollout", "status", "deployment/otel-collector-hub", "--timeout=180s"],
        "Wait for otel-collector-hub rollout",
    )

    # [Step 4/4] Spoke Clusters (AWS & Azure)
    console.print(f"\n[Step 4/4] Spoke Clusters ({aws_ctx} & {azure_ctx})...")
    for ns, sec in AZURE_REQUIRED_SECRETS:
        if not wait_for_secret(run_cmd, azure_ctx, ns, sec, timeout=30):
            raise RuntimeError(f"Required Azure Secret/{sec} missing in namespace '{ns}' on {azure_ctx}")

    kubectl_apply_kustomize(run_cmd, aws_ctx, repo_root / "deploy/clusters/aws")
    kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/clusters/azure")

    for spoke_ctx in (aws_ctx, azure_ctx):
        _exec_or_fail(
            run_cmd,
            ["kubectl", "--context", spoke_ctx, "-n", "monitoring", "rollout", "restart", "deployment/otel-collector-spoke"],
            f"Restart otel-collector-spoke on {spoke_ctx}",
        )
        _exec_or_fail(
            run_cmd,
            ["kubectl", "--context", spoke_ctx, "-n", "monitoring", "rollout", "status", "deployment/otel-collector-spoke", "--timeout=180s"],
            f"Wait for otel-collector-spoke rollout on {spoke_ctx}",
        )
        kubectl_apply_kustomize(run_cmd, spoke_ctx, repo_root / "deploy/policies/network/common")

    kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/workloads/teastore/azure-spoke")
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", azure_ctx, "-n", "teastore", "rollout", "status", "statefulset/teastore-db", "--timeout=300s"],
        "Wait for TeaStore MySQL StatefulSet ready",
    )

    kubectl_apply_kustomize(run_cmd, aws_ctx, repo_root / "deploy/workloads/teastore/aws-spoke")
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", aws_ctx, "-n", "teastore", "rollout", "status", "deployment/teastore-registry", "--timeout=300s"],
        "Wait for teastore-registry ready",
    )
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", azure_ctx, "-n", "teastore", "rollout", "status", "deployment/teastore-persistence", "--timeout=300s"],
        "Wait for teastore-persistence ready",
    )
    for dep in ("teastore-auth", "teastore-image", "teastore-recommender", "teastore-webui"):
        _exec_or_fail(
            run_cmd,
            ["kubectl", "--context", aws_ctx, "-n", "teastore", "rollout", "status", f"deployment/{dep}", "--timeout=300s"],
            f"Wait for {dep} ready",
        )

    console.print("\n[bold green]Direct Deployment Completed Successfully![/bold green]")
