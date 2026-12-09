#!/usr/bin/env python3
"""Multi-Cloud Monitoring Platform Infrastructure CLI.

Native, cross-platform CLI tool managing k3d multi-cluster lifecycle,
WAN emulation, PKI certificates, SealedSecrets sealing, and DNS synchronization.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Annotated, Optional

import typer
import yaml
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="platform-cli",
    help="Multi-Cloud Monitoring Platform Infrastructure Management CLI",
    add_completion=False,
)
console = Console()

NETWORK_NAME = "mc-monitoring-net"
NETWORK_SUBNET = "172.28.0.0/16"
K3S_IMAGE_DEFAULT = "rancher/k3s:v1.37.2-k3s1"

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
            "8080:8080@loadbalancer",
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

PINNED_IMAGES = {
    "aws-k3d": [
        "descartesresearch/teastore-webui:1.4.1",
        "descartesresearch/teastore-registry:1.4.1",
        "descartesresearch/teastore-auth:1.4.1",
        "descartesresearch/teastore-image:1.4.1",
        "descartesresearch/teastore-recommender:1.4.1",
        "ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0",
        "otel/opentelemetry-collector-contrib:0.166.0",
        "bitnami/sealed-secrets-controller:0.41.2",
    ],
    "azure-k3d": [
        "descartesresearch/teastore-persistence:1.4.1",
        "descartesresearch/teastore-db:1.4.1",
        "ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0",
        "otel/opentelemetry-collector-contrib:0.166.0",
        "bitnami/sealed-secrets-controller:0.41.2",
    ],
    "hub-k3d": [
        "otel/opentelemetry-collector-contrib:0.166.0",
        "cgr.dev/chainguard/minio@sha256:37919418497f2f8ac6ef5c18760fcd01d1c8f2d17d36723fae0cb2fae67d8093",
        "cgr.dev/chainguard/minio-client@sha256:7ef91570af4952075a0443f8f936a6e4360066a78f022ab12b4d27a2004bb44b",
        "prom/prometheus:v3.16.0",
        "prom/alertmanager:v0.35.1",
        "quay.io/thanos/thanos:v0.42.0",
        "grafana/loki:3.7.11",
        "grafana/tempo:3.1.1",
        "grafana/grafana:13.3.2",
        "kiwigrid/k8s-sidecar:2.14.3",
        "ghcr.io/pyrra-dev/pyrra:v0.10.2",
        "robustadev/robusta-runner:0.53.0",
        "robustadev/kubewatch:v2.16.1",
        "bitnami/sealed-secrets-controller:0.41.2",
        "quay.io/jetstack/cert-manager-controller:v1.21.3",
        "quay.io/jetstack/cert-manager-webhook:v1.21.3",
        "quay.io/jetstack/cert-manager-cainjector:v1.21.3",
    ],
}

KYVERNO_IMAGES = [
    "ghcr.io/kyverno/kyverno:v1.20.0",
    "ghcr.io/kyverno/kyvernopre:v1.20.0",
    "ghcr.io/kyverno/background-controller:v1.20.0",
    "ghcr.io/kyverno/cleanup-controller:v1.20.0",
    "ghcr.io/kyverno/reports-controller:v1.20.0",
]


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


@app.command("up")
def up_cmd(
    network_name: Annotated[str, typer.Option("--network", help="Docker bridge network name")] = NETWORK_NAME,
    subnet: Annotated[str, typer.Option("--subnet", help="Subnet CIDR for bridge network")] = NETWORK_SUBNET,
    k3s_image: Annotated[str, typer.Option("--k3s-image", help="Pinned k3s container image")] = K3S_IMAGE_DEFAULT,
) -> None:
    """Provision Docker network and 3 k3d clusters (hub-k3d, aws-k3d, azure-k3d)."""
    console.print(f"[bold cyan]>>> Provisioning Docker network '{network_name}' ({subnet})...[/bold cyan]")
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

    # List existing k3d clusters
    clusters_raw = run_cmd(["k3d", "cluster", "list", "-o", "json"])
    existing_clusters: list[str] = []
    if clusters_raw.returncode == 0 and clusters_raw.stdout.strip():
        try:
            parsed = json.loads(clusters_raw.stdout)
            if isinstance(parsed, list):
                existing_clusters = [c.get("name", "") for c in parsed]
        except Exception as e:
            console.print(f"[red][ERROR] Failed to parse k3d cluster list JSON: {e}[/red]")
            raise typer.Exit(code=1)

    for cluster_name, cfg in CLUSTER_CONFIGS.items():
        if cluster_name in existing_clusters:
            console.print(f"[blue][INFO] Cluster {cluster_name} already exists. Skipping create.[/blue]")
            continue

        console.print(f"[bold cyan]>>> Creating k3d cluster: {cluster_name}...[/bold cyan]")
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
            "--k3s-arg",
            "--disable=traefik@server:0",
            "--k3s-arg",
            "--disable=metrics-server@server:0",
        ]
        for port in cfg["ports"]:
            cmd.extend(["-p", port])

        create_res = run_cmd(cmd)
        if create_res.returncode == 0:
            console.print(f"[green][OK] Cluster {cluster_name} provisioned successfully.[/green]")
        else:
            console.print(f"[red][ERROR] Failed to create cluster {cluster_name}: {create_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

    # Wait for nodes condition=Ready
    for cluster_name in CLUSTER_CONFIGS.keys():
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
            except Exception:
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
    for cluster_name in CLUSTER_CONFIGS.keys():
        del_res = run_cmd(["k3d", "cluster", "delete", cluster_name])
        if del_res.returncode == 0:
            console.print(f"[green][OK] Deleted cluster {cluster_name}[/green]")
        else:
            console.print(f"[blue][INFO] Cluster {cluster_name} delete: {del_res.stderr.strip()}[/blue]")

    # Clean leftover containers
    ps_res = run_cmd(["docker", "ps", "-a", "-q", "--filter", "name=k3d-"])
    containers = [c.strip() for c in ps_res.stdout.splitlines() if c.strip()]
    if containers:
        console.print(f"[yellow]Removing lingering k3d containers: {len(containers)}...[/yellow]")
        run_cmd(["docker", "rm", "-f"] + containers)

    # Remove Docker bridge network
    console.print(f"[bold yellow]>>> Removing Docker network '{network_name}'...[/bold yellow]")
    net_rm = run_cmd(["docker", "network", "rm", network_name])
    if net_rm.returncode == 0:
        console.print(f"[green][OK] Removed network {network_name}[/green]")

    # Prune dangling k3d volumes only
    run_cmd(["docker", "volume", "prune", "-f", "--filter", "label=app=k3d"])

    if clean_certs:
        for pattern in ["certs-*", "ca"]:
            for item in Path(".").glob(pattern):
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
        console.print("[green][OK] In-cluster and local PKI certs cleaned.[/green]")

    console.print("[bold green]Teardown complete.[/bold green]")


@app.command("wan")
def wan_cmd(
    latency: Annotated[str, typer.Option("--latency", help="Base WAN latency (e.g. 10ms)")] = "10ms",
    jitter: Annotated[str, typer.Option("--jitter", help="Latency jitter (e.g. 2ms)")] = "2ms",
    loss: Annotated[str, typer.Option("--loss", help="Packet loss percentage (e.g. 0.1%)")] = "0.1%",
    reset: Annotated[bool, typer.Option("--reset", help="Reset WAN emulation to default (remove qdisc)")] = False,
) -> None:
    """Emulate or reset cross-cloud WAN network characteristics (latency & loss)."""
    spoke_containers = ["k3d-aws-k3d-server-0", "k3d-azure-k3d-server-0"]
    for container in spoke_containers:
        if reset:
            console.print(f"[bold yellow]>>> Resetting WAN netem on {container}...[/bold yellow]")
            tc_cmd = [
                "docker", "run", "--rm", "--cap-add=NET_ADMIN", f"--net=container:{container}",
                "nicolaka/netshoot:v0.13", "tc", "qdisc", "del", "dev", "eth0", "root",
            ]
        else:
            console.print(
                f"[bold cyan]>>> Applying WAN netem on {container} (delay {latency} {jitter} loss {loss})...[/bold cyan]"
            )
            tc_cmd = [
                "docker", "run", "--rm", "--cap-add=NET_ADMIN", f"--net=container:{container}",
                "nicolaka/netshoot:v0.13", "tc", "qdisc", "replace", "dev", "eth0", "root",
                "netem", "delay", latency, jitter, "loss", loss,
            ]

        res = run_cmd(tc_cmd)
        if res.returncode != 0:
            console.print(f"[red][ERROR] Failed to configure WAN netem on {container}: {res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

        # Display current qdisc
        show_cmd = [
            "docker", "run", "--rm", "--cap-add=NET_ADMIN", f"--net=container:{container}",
            "nicolaka/netshoot:v0.13", "tc", "qdisc", "show", "dev", "eth0",
        ]
        status_res = run_cmd(show_cmd)
        console.print(f"    - {container}: {status_res.stdout.strip() or res.stdout.strip()}")

    console.print("[bold green]WAN network emulation updated successfully.[/bold green]")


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
            _make_k8s_secret("teastore-mysql-secret", "teastore", {"root-password": mysql_pw}),
        ],
    }


@app.command("seal-secrets")
def seal_secrets_cmd(
    env_file: Annotated[Path, typer.Option("--env-file", help="Path to SOPS-encrypted .env.enc file")] = Path(".env.enc"),
    cert_dir: Annotated[
        Optional[Path],
        typer.Option("--cert-dir", help="Optional directory containing offline sealed-secrets-{hub,azure}.crt files"),
    ] = None,
    target_cluster: Annotated[
        Optional[str],
        typer.Option("--cluster", help="Optional single cluster to seal (hub or azure); default seals both"),
    ] = None,
) -> None:
    """Decrypt .env.enc in memory via SOPS and seal per-cluster Secrets using kubeseal."""
    import tempfile

    console.print(f"[bold cyan]>>> Decrypting {env_file} in memory via SOPS...[/bold cyan]")
    sops_res = run_cmd(["sops", "-d", str(env_file)])
    if sops_res.returncode != 0:
        console.print(f"[red][ERROR] Failed to decrypt {env_file}: {sops_res.stderr.strip()}[/red]")
        raise typer.Exit(code=1)

    secrets_dict: dict[str, str] = {}
    for raw_line in sops_res.stdout.splitlines():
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

    if not secrets_dict:
        console.print(f"[red][ERROR] No KEY=VALUE pairs found in {env_file}.[/red]")
        raise typer.Exit(code=1)

    try:
        cluster_secrets_map = _build_cluster_secrets(secrets_dict)
    except ValueError as exc:
        console.print(f"[red][ERROR] {exc}[/red]")
        raise typer.Exit(code=1)

    console.print("[blue][INFO] Skipping aws-k3d (no runtime SealedSecrets required).[/blue]")

    if target_cluster is not None:
        if target_cluster not in cluster_secrets_map:
            console.print(f"[red][ERROR] Invalid --cluster '{target_cluster}'. Expected one of: {', '.join(cluster_secrets_map.keys())}[/red]")
            raise typer.Exit(code=1)
        cluster_secrets_map = {target_cluster: cluster_secrets_map[target_cluster]}

    for cluster, secrets_list in cluster_secrets_map.items():
        ctx = f"k3d-{cluster}-k3d"
        secrets_yaml = yaml.safe_dump_all(secrets_list, sort_keys=False)

        offline_cert = cert_dir / f"sealed-secrets-{cluster}.crt" if cert_dir else None
        temp_cert_path: str | None = None
        if offline_cert and offline_cert.is_file():
            console.print(f"[bold cyan]>>> Using offline SealedSecrets cert {offline_cert} for {cluster}...[/bold cyan]")
            cert_path = str(offline_cert)
        else:
            console.print(f"[bold cyan]>>> Fetching SealedSecrets cert for {cluster} ({ctx})...[/bold cyan]")
            cert_res = run_cmd([
                "kubeseal",
                "--fetch-cert",
                "--controller-name=sealed-secrets-controller",
                "--controller-namespace=kube-system",
                f"--context={ctx}",
            ])
            if cert_res.returncode != 0 or not cert_res.stdout.strip():
                console.print(f"[red][ERROR] Failed to fetch kubeseal cert for {ctx}: {cert_res.stderr.strip()}[/red]")
                raise typer.Exit(code=1)

            with tempfile.NamedTemporaryFile(mode="w", suffix=".crt", delete=False, encoding="utf-8") as cert_tmp:
                cert_tmp.write(cert_res.stdout)
                temp_cert_path = cert_tmp.name
            cert_path = temp_cert_path

        try:
            seal_res = run_cmd(
                ["kubeseal", "--format=yaml", f"--cert={cert_path}"],
                stdin_data=secrets_yaml,
            )
        finally:
            if temp_cert_path:
                try:
                    Path(temp_cert_path).unlink(missing_ok=True)
                except OSError:
                    pass

        if seal_res.returncode != 0:
            console.print(f"[red][ERROR] Failed to seal secrets for {cluster}: {seal_res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

        cleaned_lines = [
            line for line in seal_res.stdout.splitlines() if line.strip() != "creationTimestamp: null"
        ]
        cleaned_yaml = "\n".join(cleaned_lines) + "\n"

        out_path = Path(f"deploy/clusters/{cluster}/sealed-secrets.yaml")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(cleaned_yaml, encoding="utf-8")
        console.print(f"[green][OK] Rendered {out_path} ({len(secrets_list)} SealedSecrets)[/green]")

    console.print("[bold green]All cluster SealedSecrets rendered successfully.[/bold green]")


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
        except Exception as exc:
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
            ["kubectl", "--context", spoke_ctx, "-n", namespace, "apply", "-f", "-"],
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
    target_cluster: Annotated[Optional[str], typer.Option("--cluster", help="Target cluster name (default: all)")] = None,
) -> None:
    """Pre-pull all version-pinned container images onto the local Docker daemon."""
    clusters_to_process = [target_cluster] if target_cluster else list(PINNED_IMAGES.keys())
    unique_images: list[str] = [K3S_IMAGE_DEFAULT, "nicolaka/netshoot:v0.13", "locustio/locust:2.24.0"]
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
    target_cluster: Annotated[Optional[str], typer.Option("--cluster", help="Target cluster name (default: all)")] = None,
    include_kyverno: Annotated[bool, typer.Option("--include-kyverno", help="Also preload Kyverno controller images")] = False,
) -> None:
    """Preload/import container images into k3d clusters' containerd runtime."""
    clusters_to_process = [target_cluster] if target_cluster else list(PINNED_IMAGES.keys())

    for cluster in clusters_to_process:
        images = list(PINNED_IMAGES.get(cluster, []))
        if include_kyverno and cluster in PINNED_IMAGES:
            images.extend(KYVERNO_IMAGES)
        if not images:
            console.print(f"[yellow]No pinned images defined for cluster {cluster}[/yellow]")
            continue

        console.print(f"[bold cyan]>>> Importing {len(images)} images into {cluster}...[/bold cyan]")
        # k3d image import <images> -c <cluster>
        cmd = ["k3d", "image", "import"] + images + ["-c", cluster]
        res = run_cmd(cmd)
        if res.returncode == 0:
            console.print(f"[green][OK] Images imported into {cluster}[/green]")
        else:
            console.print(f"[red][ERROR] k3d image import failed for {cluster}: {res.stderr.strip()}[/red]")
            raise typer.Exit(code=1)

    console.print("[bold green]Image preload process completed.[/bold green]")


@app.command("status")
def status_cmd() -> None:
    """Inspect and display k3d cluster status, nodes, and WAN latency status."""
    console.print("[bold cyan]======================================================================[/bold cyan]")
    console.print("[bold cyan] Multi-Cloud Platform Status Inspection[/bold cyan]")
    console.print("[bold cyan]======================================================================[/bold cyan]")

    # 1. k3d cluster list
    console.print("\n[bold]1. k3d Clusters:[/bold]")
    k3d_list = run_cmd(["k3d", "cluster", "list"])
    console.print(k3d_list.stdout if k3d_list.returncode == 0 else "[yellow]No k3d clusters found.[/yellow]")

    # 2. Kubernetes Nodes
    table = Table(title="Kubernetes Cluster Nodes")
    table.add_column("Cluster", style="cyan")
    table.add_column("Node Name", style="magenta")
    table.add_column("Status", style="green")
    table.add_column("Roles", style="white")

    for cluster_name in CLUSTER_CONFIGS.keys():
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
            except Exception:
                table.add_row(cluster_name, "error parsing", "unknown", "")
        else:
            table.add_row(cluster_name, "unreachable", "NotReady", "-")

    console.print(table)

    # 3. WAN Netem Status
    console.print("\n[bold]3. WAN Latency Emulation (tc netem):[/bold]")
    for container in ["k3d-aws-k3d-server-0", "k3d-azure-k3d-server-0"]:
        show_cmd = [
            "docker", "run", "--rm", "--cap-add=NET_ADMIN", f"--net=container:{container}",
            "nicolaka/netshoot:v0.13", "tc", "qdisc", "show", "dev", "eth0",
        ]
        tc_res = run_cmd(show_cmd)
        console.print(f"  - [bold]{container}[/bold]: {tc_res.stdout.strip() if tc_res.returncode == 0 else 'unreachable'}")

    console.print("\n[bold green]Status inspection complete.[/bold green]")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
