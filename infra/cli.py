#!/usr/bin/env python3
"""Multi-Cloud Monitoring Platform Infrastructure CLI.

Native, cross-platform CLI tool managing k3d multi-cluster lifecycle,
declarative push-based deployment, PKI certificates, SOPS RAM secret delivery,
and DNS synchronization.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
import yaml
from rich.console import Console
from rich.table import Table

from infra.deploy import VERSIONS_FILE, deploy_platform, load_versions

app = typer.Typer(
    name="platform-cli",
    help="Multi-Cloud Monitoring Platform Infrastructure Management CLI",
    add_completion=False,
)
console = Console()

NETWORK_NAME = "mc-monitoring-net"
NETWORK_SUBNET = "172.28.0.0/16"

_VERSIONS = load_versions(VERSIONS_FILE)
K3S_IMAGE_DEFAULT: str = _VERSIONS["host_runtime"]["k3s_image"]
LOCUST_IMAGE_DEFAULT: str = _VERSIONS["images"]["locust"]
REGISTRY_CONFIG_PATH = Path("infra/k3d/registries.yaml")
REGISTRY_MIRROR_IMAGE: str = _VERSIONS["images"]["registry_mirror"]
REGISTRY_MIRRORS: list[tuple[str, str, str]] = [
    ("mc-registry-dockerhub", "https://registry-1.docker.io", "mc-registry-dockerhub-data"),
    ("mc-registry-quay", "https://quay.io", "mc-registry-quay-data"),
    ("mc-registry-ghcr", "https://ghcr.io", "mc-registry-ghcr-data"),
]

CLUSTER_CONFIGS = {
    "hub-k3d": {
        "ports": [
            "3000:3000@loadbalancer",
            "9000:9000@loadbalancer",
            "9001:9001@loadbalancer",
            "9090:9090@loadbalancer",
            "9099:9099@loadbalancer",
            "4317:4317@loadbalancer",
            "4318:4318@loadbalancer",
        ]
    },
    "aws-k3d": {
        "ports": [
            "8080:30088@server:0",
            "30080:30080@server:0",
            "8089:8089@loadbalancer",
        ]
    },
    "azure-k3d": {
        "ports": [
            "31111:31111@loadbalancer",
        ]
    },
}

PINNED_IMAGES: dict[str, list[str]] = {
    cluster: [_VERSIONS["images"][key] for key in keys]
    for cluster, keys in _VERSIONS["cluster_preload_images"].items()
}


def run_cmd(
    cmd: list[str],
    check: bool = False,
    capture: bool = True,
    stdin_data: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run an external CLI command safely."""
    return subprocess.run(
        cmd,
        input=stdin_data,
        capture_output=capture,
        text=True,
        check=check,
    )


def _ensure_network(network_name: str, subnet: str) -> None:
    """Ensure the isolated Docker bridge network exists before creating mirrors or clusters."""
    console.print(f"[bold cyan]>>> Ensuring Docker network '{network_name}' ({subnet})...[/bold cyan]")
    net_check = run_cmd(["docker", "network", "inspect", network_name])
    if net_check.returncode != 0:
        res = run_cmd(["docker", "network", "create", "--driver", "bridge", "--subnet", subnet, network_name])
        if res.returncode == 0:
            console.print(f"[green][OK] Created Docker network {network_name}[/green]")
        else:
            console.print(f"[red][ERROR] Docker network create failed: {res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)
    else:
        console.print(f"[blue][INFO] Docker network {network_name} already exists.[/blue]")


@app.command("setup-mirrors")
def setup_mirrors_cmd(
    network_name: Annotated[str, typer.Option("--network", help="Docker bridge network name")] = NETWORK_NAME,
    subnet: Annotated[str, typer.Option("--subnet", help="Subnet CIDR for bridge network")] = NETWORK_SUBNET,
) -> None:
    """Start persistent local pull-through registry mirrors on mc-monitoring-net."""
    _ensure_network(network_name, subnet)
    for name, remote_url, volume in REGISTRY_MIRRORS:
        ps_res = run_cmd(["docker", "ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.State}}"])
        state = (ps_res.stdout or "").strip().lower()
        if state == "running":
            console.print(f"[blue][INFO] Registry mirror {name} already running.[/blue]")
            continue
        if state:
            start_res = run_cmd(["docker", "start", name])
            if start_res.returncode != 0:
                console.print(f"[red][ERROR] Failed to start mirror {name}: {start_res.stderr.strip()}[/red]")
                raise typer.Exit(code=1)
            console.print(f"[green][OK] Started existing registry mirror {name}[/green]")
            continue

        run_res = run_cmd([
            "docker", "run", "-d",
            "--name", name,
            "--restart", "unless-stopped",
            "--network", network_name,
            "-e", f"REGISTRY_PROXY_REMOTEURL={remote_url}",
            "-v", f"{volume}:/var/lib/registry",
            REGISTRY_MIRROR_IMAGE,
        ])
        if run_res.returncode != 0:
            console.print(f"[red][ERROR] Failed to create mirror {name}: {run_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)
        console.print(f"[green][OK] Created pull-through mirror {name} -> {remote_url}[/green]")


@app.command("up")
def up_cmd(
    network_name: Annotated[str, typer.Option("--network", help="Docker bridge network name")] = NETWORK_NAME,
    subnet: Annotated[str, typer.Option("--subnet", help="Subnet CIDR for bridge network")] = NETWORK_SUBNET,
    k3s_image: Annotated[str, typer.Option("--k3s-image", help="Pinned k3s container image")] = K3S_IMAGE_DEFAULT,
) -> None:
    """Provision Docker network and 3 k3d clusters (hub-k3d, aws-k3d, azure-k3d)."""
    _ensure_network(network_name, subnet)

    # List existing k3d clusters
    clusters_raw = run_cmd(["k3d", "cluster", "list", "-o", "json"])
    existing_clusters: list[str] = []
    if clusters_raw.returncode == 0 and clusters_raw.stdout.strip():
        try:
            parsed = json.loads(clusters_raw.stdout)
            if isinstance(parsed, list):
                existing_clusters = [c.get("name", "") for c in parsed]
        except (json.JSONDecodeError, ValueError, TypeError) as e:
            console.print(f"[red][ERROR] Failed to parse k3d cluster list JSON: {e}[/red]")
            raise typer.Exit(code=1)

    missing_clusters = [name for name in CLUSTER_CONFIGS if name not in existing_clusters]
    for cluster_name in CLUSTER_CONFIGS:
        if cluster_name in existing_clusters:
            console.print(f"[blue][INFO] Cluster {cluster_name} already exists. Skipping create.[/blue]")

    def _create_single_cluster(cluster_name: str) -> str:
        cfg = CLUSTER_CONFIGS[cluster_name]
        cmd = [
            "k3d",
            "cluster",
            "create",
            cluster_name,
            "--image",
            k3s_image,
            "--network",
            network_name,
            "--agents",
            "0",
            "--kubeconfig-update-default=false",
            "--k3s-arg",
            "--secrets-encryption@server:*",
            "--k3s-arg",
            "--disable=traefik@server:0",
            "--k3s-arg",
            "--disable=metrics-server@server:0",
        ]
        for port in cfg["ports"]:
            cmd.extend(["-p", port])
        if REGISTRY_CONFIG_PATH.is_file():
            cmd.extend(["--registry-config", str(REGISTRY_CONFIG_PATH)])
        create_res = run_cmd(cmd)
        if create_res.returncode != 0:
            raise RuntimeError(f"Failed to create cluster {cluster_name}: {create_res.stderr.strip()}")
        return cluster_name

    if missing_clusters:
        console.print(f"[bold cyan]>>> Creating {len(missing_clusters)} k3d clusters (max_workers=2)...[/bold cyan]")
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {pool.submit(_create_single_cluster, name): name for name in missing_clusters}
            for fut in as_completed(futures):
                created = fut.result()
                console.print(f"[green][OK] Cluster {created} provisioned successfully.[/green]")

        # Merge kubeconfig sequentially to avoid ~/.kube/config lock/race conditions
        for cluster_name in missing_clusters:
            merge_res = run_cmd([
                "k3d",
                "kubeconfig",
                "merge",
                cluster_name,
                "--kubeconfig-merge-default",
                "--kubeconfig-switch-context=false",
            ])
            if merge_res.returncode != 0:
                console.print(
                    f"[red][ERROR] Failed to merge kubeconfig for {cluster_name}: {merge_res.stderr.strip()}[/red]"
                )
                raise typer.Exit(code=1)

    # Wait for nodes condition=Ready
    for cluster_name in CLUSTER_CONFIGS:
        ctx = f"k3d-{cluster_name}"
        console.print(f"[bold cyan]>>> Waiting for {cluster_name} nodes to report Ready...[/bold cyan]")
        wait_res = run_cmd(
            ["kubectl", "--context", ctx, "wait", "--for=condition=Ready", "node", "--all", "--timeout=120s"]
        )
        if wait_res.returncode == 0:
            console.print(f"[green][OK] Nodes in {cluster_name} are Ready.[/green]")
        else:
            console.print(f"[yellow][WARN] Node wait warning for {cluster_name}: {wait_res.stderr.strip()}[/yellow]")

    console.print("[bold green]All 3 k3d clusters provisioned and healthy![/bold green]")


@app.command("down")
def down_cmd(
    network_name: Annotated[str, typer.Option("--network", help="Docker bridge network name")] = NETWORK_NAME,
    clean_certs: Annotated[bool, typer.Option("--clean-certs", help="Remove generated PKI certificates")] = True,
) -> None:
    """Delete k3d clusters, Docker network, and clean up resources."""
    if clean_certs:
        console.print("[yellow]Cleaning in-cluster PKI secrets across existing clusters...[/yellow]")
        clusters_raw = run_cmd(["k3d", "cluster", "list", "-o", "json"])
        active_clusters: set[str] = set()
        if clusters_raw.returncode == 0 and clusters_raw.stdout.strip():
            try:
                parsed = json.loads(clusters_raw.stdout)
                if isinstance(parsed, list):
                    active_clusters = {c.get("name", "") for c in parsed if c.get("name")}
            except (json.JSONDecodeError, ValueError, TypeError):
                active_clusters = set()

        for cluster_name, ctx in [("hub-k3d", "k3d-hub-k3d"), ("aws-k3d", "k3d-aws-k3d"), ("azure-k3d", "k3d-azure-k3d")]:
            if active_clusters and cluster_name not in active_clusters:
                continue
            run_cmd([
                "kubectl", "--context", ctx, "-n", "monitoring", "delete", "secret",
                "hub-otel-gateway-tls", "otel-hub-certs", "otel-spoke-certs",
                "otel-spoke-client-cert", "aws-spoke-collector-tls", "azure-spoke-collector-tls",
                "--ignore-not-found=true"
            ])

    console.print("[bold yellow]>>> Tearing down k3d clusters...[/bold yellow]")
    for cluster_name in CLUSTER_CONFIGS:
        del_res = run_cmd(["k3d", "cluster", "delete", cluster_name])
        if del_res.returncode == 0:
            console.print(f"[green][OK] Deleted cluster {cluster_name}[/green]")
        else:
            console.print(f"[blue][INFO] Cluster {cluster_name} delete: {del_res.stderr.strip()}[/blue]")

    # Clean leftover k3d containers ONLY (preserve mc-registry-* pull-through cache containers)
    ps_res = run_cmd(["docker", "ps", "-a", "-q", "--filter", "label=app=k3d"])
    containers = [c.strip() for c in ps_res.stdout.splitlines() if c.strip()]
    if containers:
        console.print(f"[yellow]Removing lingering k3d containers: {len(containers)}...[/yellow]")
        run_cmd(["docker", "rm", "-f"] + containers)

    # Prune dangling k3d volumes only (never removes mc-registry-*-data cache volumes)
    run_cmd(["docker", "volume", "prune", "-f", "--filter", "label=app=k3d"])

    # Remove Docker bridge network only if no persistent registry mirrors remain attached
    mirrors_res = run_cmd(["docker", "ps", "-q", "--filter", "name=mc-registry-"])
    if (mirrors_res.stdout or "").strip():
        console.print(f"[blue][INFO] Preserving network {network_name} for persistent registry mirrors.[/blue]")
    else:
        console.print(f"[bold yellow]>>> Removing Docker network '{network_name}'...[/bold yellow]")
        net_rm = run_cmd(["docker", "network", "rm", network_name])
        if net_rm.returncode == 0:
            console.print(f"[green][OK] Removed network {network_name}[/green]")

    if clean_certs:
        for pattern in ["certs-*", "ca"]:
            for item in Path(".").glob(pattern):
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
        console.print("[green][OK] In-cluster and local PKI certs cleaned.[/green]")

    console.print("[bold green]Teardown complete.[/bold green]")


def _make_k8s_secret(name: str, namespace: str, string_data: dict[str, str]) -> dict[str, object]:
    """Build an in-memory Kubernetes Opaque Secret manifest."""
    return {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": name,
            "namespace": namespace,
        },
        "type": "Opaque",
        "stringData": string_data,
    }


def _require_secret_keys(secrets_dict: dict[str, str], keys: list[str], secret_name: str) -> dict[str, str]:
    """Extract required keys for a target Secret or raise ValueError if any are missing."""
    missing = [k for k in keys if not secrets_dict.get(k)]
    if missing:
        raise ValueError(f"Missing required key(s) {missing} for Secret '{secret_name}'")
    return {k: secrets_dict[k] for k in keys}


def _build_cluster_secrets(secrets_dict: dict[str, str]) -> dict[str, list[dict[str, object]]]:
    """Map flat KEY=VALUE env pairs into per-cluster Kubernetes Secret lists."""
    minio_data = _require_secret_keys(secrets_dict, ["MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD"], "minio-creds")
    grafana_data = _require_secret_keys(
        secrets_dict, ["GRAFANA_ADMIN_USER", "GRAFANA_ADMIN_PASSWORD"], "grafana-admin-creds"
    )
    thanos_aws = _require_secret_keys(
        secrets_dict, ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"], "thanos-s3-creds"
    )
    objstore_yml = yaml.safe_dump(
        {
            "type": "S3",
            "config": {
                "bucket": "thanos",
                "endpoint": "minio.storage.svc.cluster.local:9000",
                "access_key": thanos_aws["AWS_ACCESS_KEY_ID"],
                "secret_key": thanos_aws["AWS_SECRET_ACCESS_KEY"],
                "insecure": True,
            },
        },
        sort_keys=False,
    )
    robusta_data = _require_secret_keys(
        secrets_dict,
        ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "ROBUSTA_SIGNING_KEY", "GITHUB_REPO", "GITHUB_PAT"],
        "robusta-secrets",
    )
    robusta_data["TELEGRAM_ALLOWED_USER_IDS"] = secrets_dict.get("TELEGRAM_ALLOWED_USER_IDS", "0")
    mysql_pw = _require_secret_keys(secrets_dict, ["MYSQL_ROOT_PASSWORD"], "teastore-mysql-secret")[
        "MYSQL_ROOT_PASSWORD"
    ]

    return {
        "hub": [
            _make_k8s_secret("minio-creds", "storage", dict(minio_data)),
            _make_k8s_secret("grafana-admin-creds", "monitoring", grafana_data),
            _make_k8s_secret("loki-s3-creds", "monitoring", dict(minio_data)),
            _make_k8s_secret("tempo-s3-creds", "monitoring", dict(minio_data)),
            _make_k8s_secret(
                "thanos-s3-creds",
                "monitoring",
                {
                    **thanos_aws,
                    "objstore.yml": objstore_yml,
                },
            ),
            _make_k8s_secret("robusta-secrets", "monitoring", robusta_data),
        ],
        "azure": [
            _make_k8s_secret("teastore-mysql-secret", "monitoring", {"root-password": mysql_pw}),
            _make_k8s_secret("teastore-mysql-secret", "teastore-data", {"root-password": mysql_pw}),
        ],
    }


def _parse_dotenv_lines(raw_text: str) -> dict[str, str]:
    """Parse KEY=VALUE dotenv text decrypted in RAM without writing to disk."""
    secrets_dict: dict[str, str] = {}
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        if key:
            secrets_dict[key] = val
    return secrets_dict


@app.command("apply-secrets")
def apply_secrets_cmd(
    env_file: Annotated[Path, typer.Option("--env-file", help="Path to SOPS-encrypted .env.enc file")] = Path(".env.enc"),
    target_cluster: Annotated[
        str | None,
        typer.Option("--cluster", help="Optional single cluster to apply (hub or azure); default applies both"),
    ] = None,
) -> None:
    """Decrypt .env.enc strictly in RAM via SOPS and pipe Secrets with kubectl apply --server-side."""
    console.print(f"[bold cyan]>>> Decrypting {env_file} in memory via SOPS...[/bold cyan]")
    sops_res = run_cmd(["sops", "-d", "--input-type", "dotenv", "--output-type", "dotenv", str(env_file)])
    if sops_res.returncode != 0:
        console.print(f"[red][ERROR] Failed to decrypt {env_file}: {sops_res.stderr.strip()}[/red]")
        raise typer.Exit(code=1)

    secrets_dict = _parse_dotenv_lines(sops_res.stdout)
    if not secrets_dict:
        console.print(f"[red][ERROR] No KEY=VALUE pairs found in {env_file}.[/red]")
        raise typer.Exit(code=1)

    try:
        cluster_secrets_map = _build_cluster_secrets(secrets_dict)
    except ValueError as exc:
        console.print(f"[red][ERROR] {exc}[/red]")
        raise typer.Exit(code=1)

    console.print("[blue][INFO] Skipping aws-k3d (no runtime Secrets required beyond synced mTLS cert).[/blue]")

    if target_cluster is not None:
        if target_cluster not in cluster_secrets_map:
            console.print(
                f"[red][ERROR] Invalid --cluster '{target_cluster}'. Expected one of: {', '.join(cluster_secrets_map.keys())}[/red]"
            )
            raise typer.Exit(code=1)
        cluster_secrets_map = {target_cluster: cluster_secrets_map[target_cluster]}

    for cluster, secrets_list in cluster_secrets_map.items():
        ctx = f"k3d-{cluster}-k3d"
        namespaces = sorted({str(sec["metadata"]["namespace"]) for sec in secrets_list})  # type: ignore[index]
        for ns in namespaces:
            ns_check = run_cmd(["kubectl", "--context", ctx, "get", "namespace", ns])
            if ns_check.returncode != 0:
                run_cmd(["kubectl", "--context", ctx, "create", "namespace", ns])

        secrets_yaml = yaml.safe_dump_all(secrets_list, sort_keys=False)
        apply_res = run_cmd(
            ["kubectl", "--context", ctx, "apply", "--server-side", "--force-conflicts", "-f", "-"],
            stdin_data=secrets_yaml,
        )
        if apply_res.returncode != 0:
            console.print(f"[red][ERROR] Failed to apply Secrets on {ctx}: {apply_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)
        console.print(
            f"[green][OK] Applied {len(secrets_list)} Secrets via Server-Side Apply on {ctx} (RAM only).[/green]"
        )

    console.print("[bold green]All cluster Secrets applied safely via SOPS RAM + Server-Side Apply.[/bold green]")


@app.command("deploy")
def deploy_cmd(
    hub_context: Annotated[str, typer.Option("--hub-context", help="Hub kubectl context")] = os.getenv("HUB_CTX", "k3d-hub-k3d"),
    aws_context: Annotated[str, typer.Option("--aws-context", help="AWS Spoke kubectl context")] = os.getenv("AWS_CTX", "k3d-aws-k3d"),
    azure_context: Annotated[str, typer.Option("--azure-context", help="Azure Spoke kubectl context")] = os.getenv("AZURE_CTX", "k3d-azure-k3d"),
    env_file: Annotated[Path, typer.Option("--env-file", help="Path to SOPS-encrypted .env.enc file")] = Path(".env.enc"),
    skip_secrets: Annotated[bool, typer.Option("--skip-secrets", help="Skip SOPS apply-secrets (use existing cluster Secrets)")] = False,
    delta: Annotated[bool, typer.Option("--delta", help="Fast delta deploy skipping static bootstrap & keeping Pod AGE")] = False,
) -> None:
    """Execute ordered push-based platform deployment across Hub, AWS, and Azure k3d clusters."""
    try:
        deploy_platform(
            hub_ctx=hub_context,
            aws_ctx=aws_context,
            azure_ctx=azure_context,
            env_file=env_file,
            run_cmd=run_cmd,
            apply_secrets_fn=apply_secrets_cmd,
            sync_certs_fn=sync_certs_cmd,
            skip_secrets=skip_secrets,
            delta=delta,
        )
    except (RuntimeError, OSError, ValueError, FileNotFoundError) as exc:
        console.print(f"[red][ERROR] Deployment failed: {exc}[/red]")
        raise typer.Exit(code=1)


@app.command("sync-certs")
def sync_certs_cmd(
    hub_context: Annotated[str, typer.Option("--hub-context", help="Hub kubectl context")] = "k3d-hub-k3d",
    aws_context: Annotated[str, typer.Option("--aws-context", help="AWS Spoke kubectl context")] = os.getenv("AWS_CTX", "k3d-aws-k3d"),
    azure_context: Annotated[str, typer.Option("--azure-context", help="Azure Spoke kubectl context")] = os.getenv("AZURE_CTX", "k3d-azure-k3d"),
    namespace: Annotated[str, typer.Option("--namespace", help="Namespace containing mTLS TLS secrets")] = "monitoring",
    timeout: Annotated[int, typer.Option("--timeout", help="Seconds to wait for cert-manager Certificates")] = 300,
    no_restart: Annotated[bool, typer.Option("--no-restart", help="Skip rolling restart of OTel Collectors after syncing secrets")] = False,
) -> None:
    """Wait for cert-manager Certificates on Hub and sync Spoke client TLS Secrets cleanly."""
    required_certs = [
        "hub-otel-gateway-tls",
        "aws-spoke-collector-tls",
        "azure-spoke-collector-tls",
        "otel-cicd-client-tls",
    ]
    spoke_targets = [
        ("aws-spoke-collector-tls", aws_context),
        ("azure-spoke-collector-tls", azure_context),
    ]

    deadline = time.monotonic() + timeout
    for cert_name in required_certs:
        console.print(f"[bold cyan]>>> Waiting for Certificate/{cert_name} Ready=True on {hub_context}...[/bold cyan]")
        while True:
            get_res = run_cmd([
                "kubectl", "--context", hub_context, "-n", namespace,
                "get", "certificate", cert_name, "-o", "name",
            ])
            if get_res.returncode == 0:
                break
            if time.monotonic() >= deadline:
                console.print(f"[red][ERROR] Timed out waiting for Certificate/{cert_name} to be created on {hub_context}.[/red]")
                raise typer.Exit(code=1)
            time.sleep(3)

        remaining = max(5, int(deadline - time.monotonic()))
        wait_res = run_cmd([
            "kubectl", "--context", hub_context, "-n", namespace,
            "wait", "--for=condition=Ready", f"certificate/{cert_name}", f"--timeout={remaining}s",
        ])
        if wait_res.returncode != 0:
            console.print(f"[red][ERROR] Certificate/{cert_name} did not become Ready: {wait_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)
        console.print(f"[green][OK] Certificate/{cert_name} is Ready=True.[/green]")

    for secret_name, spoke_ctx in spoke_targets:
        console.print(f"[bold cyan]>>> Syncing Secret/{secret_name} from {hub_context} -> {spoke_ctx} ({namespace})...[/bold cyan]")
        sec_res = run_cmd([
            "kubectl", "--context", hub_context, "-n", namespace,
            "get", "secret", secret_name, "-o", "json",
        ])
        if sec_res.returncode != 0 or not sec_res.stdout.strip():
            console.print(f"[red][ERROR] Failed to read Secret/{secret_name} from {hub_context}: {sec_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

        try:
            src_secret = json.loads(sec_res.stdout)
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            console.print(f"[red][ERROR] Failed to parse Secret/{secret_name} JSON: {exc}[/red]")
            raise typer.Exit(code=1)

        data = src_secret.get("data") or {}
        missing_keys = [k for k in ("ca.crt", "tls.crt", "tls.key") if not data.get(k)]
        if missing_keys:
            console.print(f"[red][ERROR] Secret/{secret_name} missing TLS keys {missing_keys}.[/red]")
            raise typer.Exit(code=1)

        clean_secret = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": secret_name,
                "namespace": namespace,
                "labels": {
                    "app.kubernetes.io/managed-by": "platform-cli-sync-certs",
                    "multicloud.io/pki-source": "hub-k3d",
                },
            },
            "type": src_secret.get("type", "kubernetes.io/tls"),
            "data": {k: data[k] for k in ("ca.crt", "tls.crt", "tls.key")},
        }

        ns_check = run_cmd(["kubectl", "--context", spoke_ctx, "get", "namespace", namespace])
        if ns_check.returncode != 0:
            ns_create = run_cmd(["kubectl", "--context", spoke_ctx, "create", "namespace", namespace])
            if ns_create.returncode != 0:
                console.print(f"[red][ERROR] Failed to ensure namespace {namespace} on {spoke_ctx}: {ns_create.stderr.strip()}[/red]")
                raise typer.Exit(code=1)

        apply_res = run_cmd(
            ["kubectl", "--context", spoke_ctx, "-n", namespace, "apply", "--server-side", "--force-conflicts", "-f", "-"],
            stdin_data=yaml.safe_dump(clean_secret, sort_keys=False),
        )
        if apply_res.returncode != 0:
            console.print(f"[red][ERROR] Failed to apply Secret/{secret_name} on {spoke_ctx}: {apply_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)
        console.print(f"[green][OK] Synced Secret/{secret_name} -> {spoke_ctx}/{namespace}.[/green]")

    if not no_restart:
        hub_rollout = run_cmd([
            "kubectl", "--context", hub_context, "-n", namespace,
            "rollout", "restart", "deployment/otel-collector-hub",
        ])
        if hub_rollout.returncode == 0:
            console.print(f"[green][OK] Triggered rollout restart for deployment/otel-collector-hub on {hub_context}.[/green]")
            hub_status = run_cmd([
                "kubectl", "--context", hub_context, "-n", namespace,
                "rollout", "status", "deployment/otel-collector-hub", "--timeout=180s",
            ])
            if hub_status.returncode != 0:
                console.print(f"[red][ERROR] deployment/otel-collector-hub rollout failed on {hub_context}: {hub_status.stderr.strip()}[/red]")
                raise typer.Exit(code=1)
            console.print(f"[green][OK] deployment/otel-collector-hub ready on {hub_context}.[/green]")
        elif "NotFound" not in hub_rollout.stderr:
            console.print(f"[red][ERROR] Failed to restart deployment/otel-collector-hub on {hub_context}: {hub_rollout.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

        for _, spoke_ctx in spoke_targets:
            rollout_res = run_cmd([
                "kubectl", "--context", spoke_ctx, "-n", namespace,
                "rollout", "restart", "deployment/otel-collector-spoke",
            ])
            if rollout_res.returncode == 0:
                console.print(f"[green][OK] Triggered rollout restart for deployment/otel-collector-spoke on {spoke_ctx}.[/green]")
                spoke_status = run_cmd([
                    "kubectl", "--context", spoke_ctx, "-n", namespace,
                    "rollout", "status", "deployment/otel-collector-spoke", "--timeout=180s",
                ])
                if spoke_status.returncode != 0:
                    console.print(f"[red][ERROR] deployment/otel-collector-spoke rollout failed on {spoke_ctx}: {spoke_status.stderr.strip()}[/red]")
                    raise typer.Exit(code=1)
                console.print(f"[green][OK] deployment/otel-collector-spoke ready on {spoke_ctx}.[/green]")
            elif "NotFound" not in rollout_res.stderr:
                console.print(f"[red][ERROR] Failed to restart deployment/otel-collector-spoke on {spoke_ctx}: {rollout_res.stderr.strip()}[/red]")
                raise typer.Exit(code=1)

    console.print("[bold green]All Spoke mTLS Secrets synchronized successfully![/bold green]")


@app.command("sync-hosts")
def sync_hosts_cmd(
    host_gateway_ip: Annotated[str, typer.Option("--host-gateway-ip", help="Host gateway IP")] = os.getenv("DOCKER_HOST_GATEWAY_IP", "192.168.65.254"),
) -> None:
    """Synchronize CoreDNS NodeHosts across all 3 k3d clusters."""
    containers = [
        "k3d-hub-k3d-server-0",
        "k3d-hub-k3d-serverlb",
        "k3d-aws-k3d-server-0",
        "k3d-aws-k3d-serverlb",
        "k3d-azure-k3d-server-0",
        "k3d-azure-k3d-serverlb",
    ]

    console.print("[bold cyan]>>> Inspecting container IP addresses...[/bold cyan]")
    hosts_entries: list[str] = [f"{host_gateway_ip} host.k3d.internal"]

    for container in containers:
        inspect_res = run_cmd(
            ["docker", "inspect", "--format", f"{{{{(index .NetworkSettings.Networks \"{NETWORK_NAME}\").IPAddress}}}}", container]
        )
        if inspect_res.returncode != 0:
            console.print(f"[red][ERROR] Failed to inspect container {container}: {inspect_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)
        raw_ips = inspect_res.stdout.strip().split()
        ip = raw_ips[0] if raw_ips else ""
        if ip:
            hosts_entries.append(f"{ip} {container}")
            if container == "k3d-hub-k3d-serverlb":
                hosts_entries.append(f"{ip} hub-gateway.hub.multicloud.local")
                hosts_entries.append(f"{ip} thanos-query.hub.multicloud.local")

    node_hosts_content = "\n".join(hosts_entries) + "\n"
    console.print("[cyan]Assembled NodeHosts:[/cyan]")
    console.print(node_hosts_content)

    clusters = [
        ("hub-k3d", "k3d-hub-k3d"),
        ("aws-k3d", "k3d-aws-k3d"),
        ("azure-k3d", "k3d-azure-k3d"),
    ]

    patch_payload = json.dumps({"data": {"NodeHosts": node_hosts_content}})

    for name, ctx in clusters:
        console.print(f"[bold cyan]>>> Patching CoreDNS ConfigMap on {name} ({ctx})...[/bold cyan]")
        patch_res = run_cmd(
            ["kubectl", "--context", ctx, "-n", "kube-system", "patch", "configmap", "coredns", "--type", "merge", "-p", patch_payload]
        )
        if patch_res.returncode == 0:
            console.print(f"[green][OK] CoreDNS patched on {name}[/green]")
        else:
            console.print(f"[red][ERROR] CoreDNS patch failed on {name}: {patch_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

        # Restart rollout
        restart_res = run_cmd(["kubectl", "--context", ctx, "-n", "kube-system", "rollout", "restart", "deployment", "coredns"])
        if restart_res.returncode != 0:
            console.print(f"[yellow][WARN] CoreDNS rollout restart on {name}: {restart_res.stderr.strip()}[/yellow]")
        status_res = run_cmd(["kubectl", "--context", ctx, "-n", "kube-system", "rollout", "status", "deployment", "coredns", "--timeout=60s"])
        if status_res.returncode != 0:
            console.print(f"[yellow][WARN] CoreDNS rollout status on {name}: {status_res.stderr.strip()}[/yellow]")

    console.print("[bold green]CoreDNS NodeHosts synchronized across all 3 clusters![/bold green]")


@app.command("pull-images")
def pull_images_cmd(
    target_cluster: Annotated[str | None, typer.Option("--cluster", help="Target cluster name (default: all)")] = None,
) -> None:
    """Pre-pull all version-pinned container images onto the local Docker daemon."""
    clusters_to_process = [target_cluster] if target_cluster else list(PINNED_IMAGES.keys())
    unique_images: list[str] = [K3S_IMAGE_DEFAULT, LOCUST_IMAGE_DEFAULT]
    for cluster in clusters_to_process:
        for img in PINNED_IMAGES.get(cluster, []):
            if img not in unique_images:
                unique_images.append(img)

    console.print(f"[bold cyan]>>> Pulling {len(unique_images)} version-pinned images...[/bold cyan]")
    for img in unique_images:
        res = run_cmd(["docker", "pull", img])
        if res.returncode == 0:
            console.print(f"[green][OK] Pulled {img}[/green]")
        else:
            console.print(f"[red][ERROR] Failed to pull {img}: {res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

    console.print("[bold green]Image pull process completed.[/bold green]")


@app.command("preload-images")
def preload_images_cmd(
    target_cluster: Annotated[str | None, typer.Option("--cluster", help="Target cluster name (default: all)")] = None,
) -> None:
    """Preload/import container images into k3d clusters' containerd runtime."""
    clusters_to_process = [target_cluster] if target_cluster else list(PINNED_IMAGES.keys())

    for cluster in clusters_to_process:
        images = list(PINNED_IMAGES.get(cluster, []))
        if not images:
            console.print(f"[yellow]No pinned images defined for cluster {cluster}[/yellow]")
            continue

        console.print(f"[bold cyan]>>> Importing {len(images)} images into {cluster}...[/bold cyan]")
        cmd = ["k3d", "image", "import"] + images + ["-c", cluster]
        res = run_cmd(cmd)
        if res.returncode == 0:
            console.print(f"[green][OK] Images imported into {cluster}[/green]")
        else:
            console.print(f"[red][ERROR] k3d image import failed for {cluster}: {res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

    console.print("[bold green]Image preload process completed.[/bold green]")


def _parse_x509_not_after(pem_bytes: bytes) -> datetime | None:
    """Extract UTC notAfter timestamp from PEM certificate via cryptography or openssl fallback."""
    try:
        from cryptography import x509  # type: ignore[import-not-found]

        cert = x509.load_pem_x509_certificate(pem_bytes)
        not_after = getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after
        if not_after.tzinfo is None:
            not_after = not_after.replace(tzinfo=UTC)
        return not_after
    except (ImportError, ValueError, TypeError, OSError):
        return _parse_x509_not_after_openssl(pem_bytes)


def _parse_x509_not_after_openssl(pem_bytes: bytes) -> datetime | None:
    res = run_cmd(["openssl", "x509", "-noout", "-enddate"], stdin_data=pem_bytes.decode("utf-8", errors="ignore"))
    if res.returncode == 0 and "=" in res.stdout:
        raw = res.stdout.strip().split("=", 1)[1].strip()
        for fmt in ("%b %d %H:%M:%S %Y %Z", "%b  %d %H:%M:%S %Y %Z"):
            try:
                return datetime.strptime(raw, fmt).replace(tzinfo=UTC)
            except ValueError:
                continue
    return None


def inspect_mtls_cert_expiry(context: str, secret_name: str, namespace: str = "monitoring") -> tuple[str, float | None]:
    """Inspect mounted TLS Secret certificate expiration on a live cluster."""
    sec_res = run_cmd(["kubectl", "--context", context, "-n", namespace, "get", "secret", secret_name, "-o", "json"])
    if sec_res.returncode != 0 or not sec_res.stdout.strip():
        return ("missing/unreachable", None)
    try:
        payload = json.loads(sec_res.stdout)
        tls_b64 = (payload.get("data") or {}).get("tls.crt", "")
        if not tls_b64:
            return ("no tls.crt", None)
        pem_bytes = base64.b64decode(tls_b64)
        not_after = _parse_x509_not_after(pem_bytes)
        if not_after is None:
            return ("unparseable x509", None)
        days_left = (not_after - datetime.now(UTC)).total_seconds() / 86400.0
        state = "EXPIRING SOON (<7d)" if days_left < 7.0 else "OK"
        return (f"{state} ({days_left:.1f}d, expires {not_after.strftime('%Y-%m-%d')})", days_left)
    except (json.JSONDecodeError, ValueError, KeyError, OSError) as exc:
        return (f"error: {exc}", None)


def _summarize_pod(pod: dict) -> dict[str, object]:
    """Extract readiness, restart, probe, and issue diagnostics for a single Kubernetes Pod."""
    meta = pod.get("metadata") or {}
    spec = pod.get("spec") or {}
    status = pod.get("status") or {}

    namespace = str(meta.get("namespace") or "default")
    name = str(meta.get("name") or "unknown")
    phase = str(status.get("phase") or "Unknown")
    is_completed = phase == "Succeeded"

    c_statuses = status.get("containerStatuses") or []
    spec_containers = spec.get("containers") or []
    total_cnt = len(c_statuses) if c_statuses else len(spec_containers)
    ready_cnt = sum(1 for cs in c_statuses if cs.get("ready") is True)
    restarts = sum(int(cs.get("restartCount") or 0) for cs in c_statuses)
    started = "True" if (c_statuses and all(cs.get("started") is True for cs in c_statuses)) else "False"

    conditions = status.get("conditions") or []
    ready_cond = next((str(c.get("status") or "False") for c in conditions if c.get("type") == "Ready"), "False")

    probe_flags: list[str] = []
    if any("startupProbe" in c for c in spec_containers):
        probe_flags.append("S")
    if any("readinessProbe" in c for c in spec_containers):
        probe_flags.append("R")
    if any("livenessProbe" in c for c in spec_containers):
        probe_flags.append("L")
    probes = "/".join(probe_flags) if probe_flags else "-"

    reasons: list[str] = []
    state_label = ""
    for cs in c_statuses:
        state = cs.get("state") or {}
        if "waiting" in state and (state["waiting"] or {}).get("reason"):
            w_reason = str(state["waiting"]["reason"])
            state_label = state_label or w_reason
            reasons.append(f"waiting={w_reason}")
        elif "terminated" in state and (state["terminated"] or {}).get("reason"):
            t_reason = str(state["terminated"]["reason"])
            if not is_completed and t_reason != "Completed":
                state_label = state_label or t_reason
                reasons.append(f"terminated={t_reason}")
        last_term_info = (cs.get("lastState") or {}).get("terminated") or {}
        last_term = last_term_info.get("reason")
        if last_term:
            show_last = ready_cond != "True"
            if not show_last and last_term_info.get("finishedAt"):
                try:
                    age_sec = time.time() - datetime.fromisoformat(str(last_term_info["finishedAt"])).timestamp()
                    show_last = age_sec <= 900
                except ValueError:
                    pass
            if show_last:
                reasons.append(f"last={last_term}")

    status_str = "Completed" if is_completed else (state_label or phase)
    has_issue = (not is_completed and ready_cond != "True") or bool(reasons)

    return {
        "namespace": namespace,
        "name": name,
        "ready": f"{ready_cnt}/{total_cnt}",
        "status": status_str,
        "restarts": restarts,
        "started": started,
        "ready_cond": ready_cond,
        "probes": probes,
        "is_completed": is_completed,
        "has_issue": has_issue,
        "reasons": reasons,
    }


def _fetch_cluster_pods_and_events(cluster_name: str) -> tuple[str, list[dict[str, object]], dict[tuple[str, str], str], str | None]:
    """Query pods (and Warning events if any pod has issues) for one cluster."""
    ctx = f"k3d-{cluster_name}"
    pods_res = run_cmd(["kubectl", "--context", ctx, "get", "pods", "-A", "-o", "json"])
    if pods_res.returncode != 0 or not pods_res.stdout.strip():
        return (cluster_name, [], {}, pods_res.stderr.strip() or "unreachable")
    try:
        items = (json.loads(pods_res.stdout) or {}).get("items") or []
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        return (cluster_name, [], {}, f"parse error: {exc}")

    summaries = [_summarize_pod(p) for p in items]
    events_map: dict[tuple[str, str], str] = {}
    if any(bool(s["has_issue"]) for s in summaries):
        ev_res = run_cmd([
            "kubectl", "--context", ctx, "get", "events", "-A",
            "--field-selector", "type=Warning", "-o", "json",
        ])
        if ev_res.returncode == 0 and ev_res.stdout.strip():
            try:
                ev_items = (json.loads(ev_res.stdout) or {}).get("items") or []
                now_ts = time.time()
                for ev in ev_items:
                    reason = str(ev.get("reason") or "")
                    if reason not in {"Unhealthy", "Failed", "BackOff"}:
                        continue
                    obj = ev.get("involvedObject") or {}
                    if str(obj.get("kind") or "") != "Pod":
                        continue
                    ts_str = str(ev.get("lastTimestamp") or ev.get("eventTime") or (ev.get("metadata") or {}).get("creationTimestamp") or "")
                    age_min = 0
                    if ts_str:
                        try:
                            ev_dt = datetime.fromisoformat(ts_str)
                            age_sec = now_ts - ev_dt.timestamp()
                            if age_sec > 900:
                                continue
                            age_min = max(0, int(age_sec // 60))
                        except ValueError:
                            pass
                    count = int(ev.get("count") or 1)
                    key = (str(obj.get("namespace") or "default"), str(obj.get("name") or ""))
                    msg = str(ev.get("message") or "").strip().replace("\n", " ")[:120]
                    events_map[key] = f"{reason} [{age_min}m ago, x{count}]: {msg}"
            except (json.JSONDecodeError, ValueError, TypeError):
                pass
    return (cluster_name, summaries, events_map, None)


def _parse_teastore_status(webui_url: str = "http://localhost:8080/tools.descartes.teastore.webui/status") -> dict[str, str]:
    """Fetch TeaStore WebUI /status and return {service: 'Online'|'Offline'}."""
    import re

    import requests

    services = ["webui", "auth", "persistence", "recommender", "image"]
    result = {s: "Offline" for s in services}
    try:
        resp = requests.get(webui_url, timeout=5)
        resp.raise_for_status()
        html = resp.text
        for svc in services:
            m = re.search(rf"<td>\s*{svc}\s*</td>(.*?)</tr>", html, re.IGNORECASE | re.DOTALL)
            if m and re.search(r'<td\s+class="success">\s*OK\b', m.group(1), re.IGNORECASE):
                result[svc] = "Online"
    except (OSError, ValueError):
        return result
    return result


def check_teastore_services(*, fix_offline: bool = False) -> dict[str, str]:
    """Check TeaStore 6-service Online/Offline status and optionally rollout-restart Offline deployments."""
    statuses = _parse_teastore_status()
    reg = run_cmd(["kubectl", "--context", "k3d-aws-k3d", "-n", "teastore", "get", "pods", "-l", "app=teastore-registry", "-o", "jsonpath={.items[0].status.containerStatuses[0].ready}"])
    statuses["registry"] = "Online" if (reg.returncode == 0 and reg.stdout.strip() == "true") else "Offline"

    if fix_offline:
        offline_svcs = [s for s in ["persistence", "recommender", "auth", "image", "webui"] if statuses.get(s) == "Offline"]
        for svc in offline_svcs:
            ctx = "k3d-azure-k3d" if svc == "persistence" else "k3d-aws-k3d"
            dep = f"deployment/teastore-{svc}"
            console.print(f"[yellow]TeaStore '{svc}' is Offline — rolling out {dep} on {ctx}...[/yellow]")
            run_cmd(["kubectl", "--context", ctx, "-n", "teastore", "rollout", "restart", dep])
            run_cmd(["kubectl", "--context", ctx, "-n", "teastore", "rollout", "status", dep, "--timeout=120s"])
        if offline_svcs:
            deadline = time.time() + 60
            while time.time() < deadline:
                statuses = _parse_teastore_status()
                statuses["registry"] = "Online" if (reg.returncode == 0 and reg.stdout.strip() == "true") else "Offline"
                if all(statuses.get(s) == "Online" for s in offline_svcs):
                    break
                time.sleep(5)
    return statuses


@app.command("status")
def status_cmd(
    only_issues: Annotated[
        bool,
        typer.Option("--only-issues", help="Show only non-Ready or restarted pods (excluding Completed Jobs)"),
    ] = False,
    fix_teastore: Annotated[
        bool,
        typer.Option("--fix-teastore", help="Rollout-restart TeaStore services that report Offline on WebUI /status"),
    ] = False,
) -> None:
    """Inspect registry mirrors, k3d clusters, nodes, pod probes, and mounted mTLS cert expiry."""
    console.print("[bold cyan]======================================================================[/bold cyan]")
    console.print("[bold cyan] Multi-Cloud Platform Status Inspection[/bold cyan]")
    console.print("[bold cyan]======================================================================[/bold cyan]")

    # 1. Local Pull-Through Registry Mirrors
    mirror_table = Table(title="Pull-Through Registry Mirrors")
    mirror_table.add_column("Mirror", style="cyan")
    mirror_table.add_column("Upstream", style="magenta")
    mirror_table.add_column("Status", style="green")
    for mirror_name, remote_url, _volume in REGISTRY_MIRRORS:
        insp = run_cmd(["docker", "inspect", "--format", "{{.State.Status}}", mirror_name])
        state = insp.stdout.strip() if (insp.returncode == 0 and insp.stdout.strip()) else "missing/stopped"
        style = "green" if state == "running" else "yellow"
        mirror_table.add_row(mirror_name, remote_url, f"[{style}]{state}[/{style}]")
    console.print(mirror_table)

    # 2. k3d cluster list
    console.print("\n[bold]1. k3d Clusters:[/bold]")
    k3d_list = run_cmd(["k3d", "cluster", "list"])
    console.print(k3d_list.stdout if k3d_list.returncode == 0 else "[yellow]No k3d clusters found.[/yellow]")

    # 3. Kubernetes Nodes
    table = Table(title="Kubernetes Cluster Nodes")
    table.add_column("Cluster", style="cyan")
    table.add_column("Node Name", style="magenta")
    table.add_column("Status", style="green")
    table.add_column("Roles", style="white")

    for cluster_name in CLUSTER_CONFIGS:
        ctx = f"k3d-{cluster_name}"
        nodes_res = run_cmd(["kubectl", "--context", ctx, "get", "nodes", "-o", "json"])
        if nodes_res.returncode == 0 and nodes_res.stdout.strip():
            try:
                data = json.loads(nodes_res.stdout)
                for item in data.get("items", []):
                    name = item.get("metadata", {}).get("name", "unknown")
                    conditions = item.get("status", {}).get("conditions", [])
                    ready_cond = next((c for c in conditions if c.get("type") == "Ready"), {})
                    status = "Ready" if ready_cond.get("status") == "True" else "NotReady"
                    table.add_row(cluster_name, name, status, "control-plane")
            except (json.JSONDecodeError, ValueError, TypeError):
                table.add_row(cluster_name, "error parsing", "unknown", "")
        else:
            table.add_row(cluster_name, "unreachable", "NotReady", "-")

    console.print(table)

    # 4. Cluster Pods & Probe Diagnostics (parallel max_workers=2)
    cluster_names = list(CLUSTER_CONFIGS.keys())
    with ThreadPoolExecutor(max_workers=2) as pool:
        pod_results = {
            res[0]: res for res in pool.map(_fetch_cluster_pods_and_events, cluster_names)
        }

    for cluster_name in cluster_names:
        _, summaries, events_map, err = pod_results[cluster_name]
        if err is not None:
            console.print(f"\n[yellow][{cluster_name}] Pods unavailable: {err}[/yellow]")
            continue

        active = [s for s in summaries if not bool(s["is_completed"])]
        ready_active = sum(1 for s in active if s["ready_cond"] == "True")
        completed_jobs = sum(1 for s in summaries if bool(s["is_completed"]))
        console.print(
            f"\n[bold][{cluster_name}][/bold] Ready / Active: {ready_active}/{len(active)} "
            f"(Completed Jobs: {completed_jobs})"
        )

        rows = [s for s in summaries if bool(s["has_issue"])] if only_issues else summaries
        pod_table = Table(title=f"Pods — {cluster_name}" + (" (issues only)" if only_issues else ""))
        pod_table.add_column("NAMESPACE", style="cyan")
        pod_table.add_column("POD", style="magenta")
        pod_table.add_column("READY", style="white")
        pod_table.add_column("STATUS", style="green")
        pod_table.add_column("RESTARTS", style="yellow")
        pod_table.add_column("STARTED", style="white")
        pod_table.add_column("READY_COND", style="white")
        pod_table.add_column("PROBES", style="blue")

        for s in rows:
            pod_table.add_row(
                str(s["namespace"]),
                str(s["name"]),
                str(s["ready"]),
                str(s["status"]),
                str(s["restarts"]),
                str(s["started"]),
                str(s["ready_cond"]),
                str(s["probes"]),
            )
        if rows:
            console.print(pod_table)

        for s in summaries:
            if not bool(s["has_issue"]):
                continue
            key = (str(s["namespace"]), str(s["name"]))
            diag_parts = list(s["reasons"])  # type: ignore[arg-type]
            if key in events_map:
                diag_parts.append(events_map[key])
            diag_text = " | ".join(diag_parts) if diag_parts else f"status={s['status']}"
            console.print(f"  [bold red]![/bold red] {s['namespace']}/{s['name']}: {diag_text}")

    # 5. Mounted mTLS 1.3 Certificate Expiry on Hub & Spokes (ADR §3.2)
    cert_table = Table(title="mTLS 1.3 Certificate Expiry (Hub & Spokes)")
    cert_table.add_column("Cluster", style="cyan")
    cert_table.add_column("Secret", style="magenta")
    cert_table.add_column("Validity", style="green")

    for cluster_name, secret_name in (
        ("hub-k3d", "hub-otel-gateway-tls"),
        ("aws-k3d", "aws-spoke-collector-tls"),
        ("azure-k3d", "azure-spoke-collector-tls"),
    ):
        summary, days_left = inspect_mtls_cert_expiry(f"k3d-{cluster_name}", secret_name)
        style = "bold red" if (days_left is not None and days_left < 7.0) else "green"
        cert_table.add_row(cluster_name, secret_name, f"[{style}]{summary}[/{style}]")

    console.print(cert_table)
    ts_statuses = check_teastore_services(fix_offline=fix_teastore)
    ts_table = Table(title="TeaStore Service Status (WebUI /status)")
    ts_table.add_column("Service", style="cyan")
    ts_table.add_column("Status", style="bold")
    for svc in ["registry", "webui", "auth", "persistence", "recommender", "image"]:
        st = ts_statuses.get(svc, "Offline")
        color = "green" if st == "Online" else "red"
        ts_table.add_row(svc, f"[{color}]{st}[/{color}]")
    console.print(ts_table)

    console.print("\n[bold green]Status inspection complete.[/bold green]")


@app.command("export-remediation-kubeconfig")
def export_remediation_kubeconfig_cmd(
    cluster: Annotated[str, typer.Option("--cluster", help="Target kubectl context (e.g. k3d-aws-k3d)")],
    output: Annotated[Path, typer.Option("--output", help="Output path for scoped kubeconfig YAML")],
    namespace: Annotated[str, typer.Option("--namespace", help="Target namespace for ServiceAccount")] = "teastore",
    duration: Annotated[str, typer.Option("--duration", help="Token TTL duration (e.g. 24h)")] = "24h",
) -> None:
    """Export a minimal least-privilege kubeconfig scoped to ServiceAccount/soar-remediator."""
    cfg_res = run_cmd(["kubectl", "--context", cluster, "config", "view", "--minify", "--raw", "-o", "json"])
    if cfg_res.returncode != 0 or not cfg_res.stdout.strip():
        console.print(f"[red][ERROR] Failed to inspect cluster config for {cluster}: {cfg_res.stderr.strip()}[/red]")
        raise typer.Exit(code=1)
    try:
        cfg_data = json.loads(cfg_res.stdout)
        cluster_entry = cfg_data["clusters"][0]
        cluster_name = str(cluster_entry["name"])
        cluster_server = str(cluster_entry["cluster"]["server"])
        cluster_ca = str(cluster_entry["cluster"]["certificate-authority-data"])
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        console.print(f"[red][ERROR] Invalid kubeconfig structure from {cluster}: {exc}[/red]")
        raise typer.Exit(code=1)

    tok_res = run_cmd([
        "kubectl", "--context", cluster, "-n", namespace,
        "create", "token", "soar-remediator", f"--duration={duration}",
    ])
    if tok_res.returncode != 0 or not tok_res.stdout.strip():
        console.print(f"[red][ERROR] Failed to create token for soar-remediator: {tok_res.stderr.strip()}[/red]")
        raise typer.Exit(code=1)

    scoped_kubeconfig = {
        "apiVersion": "v1",
        "kind": "Config",
        "clusters": [
            {
                "name": cluster_name,
                "cluster": {
                    "server": cluster_server,
                    "certificate-authority-data": cluster_ca,
                },
            }
        ],
        "users": [
            {
                "name": "soar-remediator",
                "user": {"token": tok_res.stdout.strip()},
            }
        ],
        "contexts": [
            {
                "name": f"soar-remediator@{cluster_name}",
                "context": {
                    "cluster": cluster_name,
                    "user": "soar-remediator",
                    "namespace": namespace,
                },
            }
        ],
        "current-context": f"soar-remediator@{cluster_name}",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(scoped_kubeconfig, sort_keys=False), encoding="utf-8")
    console.print(f"[green][OK] Exported scoped remediation kubeconfig to {output} (TTL: {duration}).[/green]")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
