#!/usr/bin/env python3
"""Cross-platform declarative platform deployment module (replaces infra/scripts/deploy.sh).

Invoked via ``python -m infra.cli deploy`` (or ``python infra/cli.py deploy --delta``).
Uses bounded parallelism (max_workers=2) tailored for 4 vCPU / 20 GB RAM workstations.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml
from rich.console import Console

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSIONS_FILE = REPO_ROOT / "infra" / "versions.yaml"
MAX_PARALLEL_WORKERS = 2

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
    ("teastore-data", "teastore-mysql-secret"),
    ("monitoring", "teastore-mysql-secret"),
]

HUB_HELM_WAVE_1: list[str] = ["kube-prometheus-stack"]
HUB_HELM_WAVE_2: list[str] = ["thanos", "loki", "tempo", "grafana", "pyrra", "alertmanager", "robusta"]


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


def _run_parallel(tasks: list[Callable[[], None]], max_workers: int = MAX_PARALLEL_WORKERS) -> None:
    """Execute callables concurrently with a strict worker cap for 4 vCPU hosts."""
    if not tasks:
        return
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(fn) for fn in tasks]
        for fut in as_completed(futures):
            fut.result()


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


def wait_workloads_ready(
    run_cmd: Callable[..., subprocess.CompletedProcess[str]],
    hub_ctx: str,
) -> None:
    """Consolidate readiness checks at the end of Hub deployment waves."""
    targets = [
        "deployment/grafana",
        "deployment/alertmanager-loki-bridge",
        "deployment/otel-collector-hub",
    ]
    tasks = [
        lambda t=target: _exec_or_fail(
            run_cmd,
            ["kubectl", "--context", hub_ctx, "-n", "monitoring", "rollout", "status", t, "--timeout=300s"],
            f"Wait for {t} rollout",
        )
        for target in targets
    ]
    _run_parallel(tasks, max_workers=MAX_PARALLEL_WORKERS)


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
    check_teastore_fn: Callable[..., dict[str, str]] | None = None,
    skip_secrets: bool = False,
    delta: bool = False,
) -> None:
    """Execute ordered declarative push-based deployment across Hub, AWS, and Azure k3d clusters."""
    versions = load_versions(versions_path)
    helm_charts: dict[str, dict] = versions["helm_charts"]
    resolved_charts_dir = charts_dir or (repo_root / ".cache" / "charts")
    resolved_env = env_file or (repo_root / ".env.enc")

    mode_label = "DELTA CD (Skip Static Bootstrap)" if delta else "FULL BOOTSTRAP"
    console.print("=" * 70)
    console.print(f" Direct Multi-Cloud Platform Deployment [{mode_label}]")
    console.print(" Server-Side Apply (--server-side) | SOPS RAM | Bounded Parallel (workers=2)")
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
    if delta:
        console.print(f"\n[Step 1/4] Delta Secret Sync ({hub_ctx}) [Skipping cert-manager/PKI/sync-certs]...")
    else:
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
        kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/workloads/teastore/data-namespace")

        _exec_or_fail(
            run_cmd,
            [
                "kubectl", "--context", hub_ctx, "-n", "cert-manager",
                "rollout", "status", "deployment/cert-manager-webhook", "--timeout=180s",
            ],
            "Wait for cert-manager-webhook readiness",
        )
        kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/platform/security/pki")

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

    # Always keep SOPS RAM secrets idempotently synchronized via SSA in both bootstrap & delta modes
    if not skip_secrets:
        if apply_secrets_fn is not None:
            apply_secrets_fn(env_file=resolved_env, target_cluster=None)
        else:
            from infra.cli import apply_secrets_cmd

            apply_secrets_cmd(env_file=resolved_env, target_cluster=None)

    for ns, sec in HUB_REQUIRED_SECRETS:
        if not wait_for_secret(run_cmd, hub_ctx, ns, sec, timeout=30):
            raise RuntimeError(f"Required Hub Secret/{sec} missing in namespace '{ns}' on {hub_ctx}")

    # [Step 2/4] Hub Storage (MinIO 4 buckets) & Observability Stack (2 bounded waves)
    console.print(f"\n[Step 2/4] Hub Storage & Observability ({hub_ctx})...")
    if not delta:
        run_cmd(["kubectl", "--context", hub_ctx, "-n", "storage", "delete", "job", "minio-init-buckets", "--ignore-not-found"])
        for minio_manifest in (
            "03-pvc.yaml",
            "04-statefulset.yaml",
            "05-service-api.yaml",
            "06-service-ui.yaml",
            "07-job-init-buckets.yaml",
        ):
            kubectl_apply_file(run_cmd, hub_ctx, repo_root / "deploy/platform/storage/minio" / minio_manifest)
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
    else:
        console.print("[blue][INFO] Delta mode: preserving existing MinIO StatefulSet & bucket init Job.[/blue]")

    # Wave 1: Prometheus Operator CRDs + Thanos (max_workers=2, no per-chart --wait)
    _run_parallel(
        [
            lambda rel=rel: _helm_install_release(
                run_cmd, hub_ctx, rel, helm_charts[rel], resolved_charts_dir, repo_root, wait=False
            )
            for rel in HUB_HELM_WAVE_1
        ],
        max_workers=MAX_PARALLEL_WORKERS,
    )
    # Ensure Robusta ConfigMaps (scheduled-jobs, custom-playbooks) exist before Wave 2 Helm upgrade
    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/platform/alerting/robusta")

    # Wave 2: Loki, Tempo, Grafana, Pyrra, Alertmanager, Robusta (max_workers=2, no per-chart --wait)
    _run_parallel(
        [
            lambda rel=rel: _helm_install_release(
                run_cmd, hub_ctx, rel, helm_charts[rel], resolved_charts_dir, repo_root, wait=False
            )
            for rel in HUB_HELM_WAVE_2
        ],
        max_workers=MAX_PARALLEL_WORKERS,
    )

    # [Step 3/4] Hub Telemetry Gateway, Alertmanager->Loki Bridge, Configs & NetworkPolicies
    console.print(f"\n[Step 3/4] Hub Telemetry Gateway, Loki Bridge, Configs & NetworkPolicies ({hub_ctx})...")
    for rel_path in (
        "deploy/platform/alerting/loki-bridge",
        "deploy/platform/telemetry/otel-collector/gateway",
        "deploy/platform/observability/grafana/datasources",
        "deploy/platform/observability/grafana/dashboards",
        "deploy/platform/observability/prometheus/rules",
        "deploy/platform/observability/loki",
        "deploy/platform/observability/tempo",
        "deploy/platform/slo/pyrra/slos",
    ):
        kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / rel_path)

    for netpol_rel in (
        "deploy/platform/storage/minio/servicemonitor.yaml",
        "deploy/platform/observability/prometheus/03-servicemonitor-pki.yaml",
        "deploy/policies/network/common/12-default-deny-monitoring-networkpolicy.yaml",
        "deploy/policies/network/common/13-allow-monitoring-traffic-networkpolicy.yaml",
        "deploy/policies/network/common/14-allow-robusta-egress-networkpolicy.yaml",
    ):
        kubectl_apply_file(run_cmd, hub_ctx, repo_root / netpol_rel)
    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/policies/network/hub")

    if not delta:
        _exec_or_fail(
            run_cmd,
            ["kubectl", "--context", hub_ctx, "-n", "monitoring", "rollout", "restart", "deployment/otel-collector-hub"],
            "Restart otel-collector-hub",
        )
    wait_workloads_ready(run_cmd, hub_ctx)
    kubectl_apply_kustomize(run_cmd, hub_ctx, repo_root / "deploy/policies/admission-cel")

    # [Step 4/4] Spoke Clusters (AWS & Azure)
    console.print(f"\n[Step 4/4] Spoke Clusters ({aws_ctx} & {azure_ctx})...")
    for ns, sec in AZURE_REQUIRED_SECRETS:
        if not wait_for_secret(run_cmd, azure_ctx, ns, sec, timeout=30):
            raise RuntimeError(f"Required Azure Secret/{sec} missing in namespace '{ns}' on {azure_ctx}")

    _run_parallel(
        [
            lambda: kubectl_apply_kustomize(run_cmd, aws_ctx, repo_root / "deploy/clusters/aws"),
            lambda: kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/clusters/azure"),
        ],
        max_workers=MAX_PARALLEL_WORKERS,
    )

    for spoke_ctx in (aws_ctx, azure_ctx):
        if not delta:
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
        for spoke_policy in (
            "deploy/policies/spokes/16-dynamic-ip-blocklist-networkpolicy.yaml",
            "deploy/policies/spokes/17-allow-teastore-wan-ingress-networkpolicy.yaml",
            "deploy/policies/spokes/20-soar-remediator-sa.yaml",
            "deploy/policies/spokes/21-soar-remediator-role.yaml",
            "deploy/policies/spokes/22-soar-remediator-rolebinding.yaml",
        ):
            kubectl_apply_file(run_cmd, spoke_ctx, repo_root / spoke_policy)
        kubectl_apply_kustomize(run_cmd, spoke_ctx, repo_root / "deploy/policies/admission-cel")

    kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/policies/network/azure-data")
    kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/workloads/teastore/azure-spoke-data")
    _exec_or_fail(
        run_cmd,
        ["kubectl", "--context", azure_ctx, "-n", "teastore-data", "rollout", "status", "statefulset/teastore-db", "--timeout=300s"],
        "Wait for TeaStore MySQL StatefulSet ready",
    )
    kubectl_apply_kustomize(run_cmd, azure_ctx, repo_root / "deploy/workloads/teastore/azure-spoke")

    kubectl_apply_kustomize(run_cmd, aws_ctx, repo_root / "deploy/workloads/teastore/aws-spoke")
    _run_parallel(
        [
            lambda: _exec_or_fail(
                run_cmd,
                ["kubectl", "--context", aws_ctx, "-n", "teastore", "rollout", "status", "deployment/teastore-registry", "--timeout=300s"],
                "Wait for teastore-registry ready",
            ),
            lambda: _exec_or_fail(
                run_cmd,
                ["kubectl", "--context", azure_ctx, "-n", "teastore", "rollout", "status", "deployment/teastore-persistence", "--timeout=300s"],
                "Wait for teastore-persistence ready",
            ),
        ],
        max_workers=MAX_PARALLEL_WORKERS,
    )
    _run_parallel(
        [
            lambda dep=dep: _exec_or_fail(
                run_cmd,
                ["kubectl", "--context", aws_ctx, "-n", "teastore", "rollout", "status", f"deployment/{dep}", "--timeout=300s"],
                f"Wait for {dep} ready",
            )
            for dep in ("teastore-auth", "teastore-image", "teastore-recommender", "teastore-webui")
        ],
        max_workers=MAX_PARALLEL_WORKERS,
    )

    if check_teastore_fn is not None:
        check_teastore_fn(fix_offline=True)
    else:
        from infra.cli import check_teastore_services

        check_teastore_services(fix_offline=True)
    console.print("\n[bold green]Direct Deployment Completed Successfully![/bold green]")
