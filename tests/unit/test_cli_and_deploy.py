"""Unit tests for infra/cli.py and infra/deploy.py (mocked subprocess, never touches live clusters)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from infra import cli
from infra.deploy import deploy_platform, load_versions

runner = CliRunner()


def _ok(stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def test_up_cmd_enables_secrets_encryption_registry_and_sequential_kubeconfig_merge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        recorded.append(cmd)
        if cmd[:3] == ["k3d", "cluster", "list"]:
            return _ok("[]")
        return _ok()

    monkeypatch.setattr(cli, "run_cmd", fake_run)
    result = runner.invoke(cli.app, ["up"])
    assert result.exit_code == 0, result.output

    create_cmds = [c for c in recorded if c[:3] == ["k3d", "cluster", "create"]]
    assert len(create_cmds) == 3
    for cmd in create_cmds:
        assert "--secrets-encryption@server:*" in cmd
        assert "--disable=traefik@server:0" in cmd
        assert "--kubeconfig-update-default=false" in cmd
        assert "--registry-config" in cmd

    merge_cmds = [c for c in recorded if c[:3] == ["k3d", "kubeconfig", "merge"]]
    assert len(merge_cmds) == 3


def test_setup_mirrors_creates_network_first_and_three_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        recorded.append(cmd)
        if cmd[:3] == ["docker", "network", "inspect"]:
            return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="not found")
        return _ok()

    monkeypatch.setattr(cli, "run_cmd", fake_run)
    result = runner.invoke(cli.app, ["setup-mirrors"])
    assert result.exit_code == 0, result.output

    net_create_idx = next(i for i, c in enumerate(recorded) if c[:3] == ["docker", "network", "create"])
    run_mirror_indices = [i for i, c in enumerate(recorded) if c[:3] == ["docker", "run", "-d"]]
    assert len(run_mirror_indices) == 3
    assert all(net_create_idx < idx for idx in run_mirror_indices)
    joined = [" ".join(c) for c in (recorded[i] for i in run_mirror_indices)]
    assert any("https://registry-1.docker.io" in s for s in joined)
    assert any("https://quay.io" in s for s in joined)
    assert any("https://ghcr.io" in s for s in joined)


def test_down_cmd_preserves_registry_mirrors_and_cache_volumes(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        recorded.append(cmd)
        if cmd[:3] == ["docker", "ps", "-q"] and "name=mc-registry-" in cmd:
            return _ok("abc123\n")
        return _ok()

    monkeypatch.setattr(cli, "run_cmd", fake_run)
    result = runner.invoke(cli.app, ["down"])
    assert result.exit_code == 0, result.output

    joined = [" ".join(c) for c in recorded]
    assert any("label=app=k3d" in s for s in joined)
    assert not any("name=k3d-" in s for s in joined)
    assert not any("docker network rm" in s for s in joined)


def test_apply_secrets_decrypts_in_ram_and_uses_server_side_apply(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[tuple[list[str], str | None]] = []
    fake_env = (
        "MINIO_ROOT_USER=admin\n"
        "MINIO_ROOT_PASSWORD=secret-minio\n"
        "AWS_ACCESS_KEY_ID=admin\n"
        "AWS_SECRET_ACCESS_KEY=secret-minio\n"
        "GRAFANA_ADMIN_USER=admin\n"
        "GRAFANA_ADMIN_PASSWORD=secret-graf\n"
        "TELEGRAM_BOT_TOKEN=tok\n"
        "TELEGRAM_CHAT_ID=123\n"
        "TELEGRAM_ALLOWED_USER_IDS=999\n"
        "ROBUSTA_SIGNING_KEY=rk\n"
        "GITHUB_REPO=org/repo\n"
        "GITHUB_PAT=ghp_dummy\n"
        "MYSQL_ROOT_PASSWORD=mysql-pw"
    )

    def fake_run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        recorded.append((cmd, kwargs.get("stdin_data")))
        if cmd[:2] == ["sops", "-d"]:
            return _ok(fake_env)
        return _ok()

    monkeypatch.setattr(cli, "run_cmd", fake_run)
    result = runner.invoke(cli.app, ["apply-secrets", "--env-file", ".env.enc"])
    assert result.exit_code == 0, result.output

    apply_calls = [(c, s) for c, s in recorded if "apply" in c]
    assert len(apply_calls) == 2
    for cmd, stdin_data in apply_calls:
        assert "--server-side" in cmd
        assert "--force-conflicts" in cmd
        assert "-f" in cmd and "-" in cmd
        assert stdin_data and "kind: Secret" in stdin_data


def test_deploy_platform_enforces_strict_initialization_order(tmp_path: Path) -> None:
    for cfg in load_versions()["helm_charts"].values():
        (tmp_path / cfg["tgz"]).write_bytes(b"")

    calls: list[list[str]] = []
    synced: list[bool] = []
    applied_secrets: list[bool] = []

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return _ok()

    deploy_platform(
        charts_dir=tmp_path,
        run_cmd=fake_run,
        sync_certs_fn=lambda **_kw: synced.append(True),
        apply_secrets_fn=lambda **_kw: applied_secrets.append(True),
        check_teastore_fn=lambda **_kw: {},
    )

    assert synced == [True]
    assert applied_secrets == [True]

    joined = [" ".join(c) for c in calls]
    idx_cm = next(i for i, s in enumerate(joined) if "helm upgrade --install cert-manager" in s)
    idx_data_ns = next(i for i, s in enumerate(joined) if "data-namespace" in s and "apply" in s)
    idx_webhook = next(i for i, s in enumerate(joined) if "deployment/cert-manager-webhook" in s)
    idx_pki = next(i for i, s in enumerate(joined) if "security" in s and "pki" in s)
    idx_minio_job = next(i for i, s in enumerate(joined) if "job/minio-init-buckets" in s and "wait" in s)
    idx_thanos = next(i for i, s in enumerate(joined) if "helm upgrade --install thanos" in s)
    idx_bridge = next(i for i, s in enumerate(joined) if "loki-bridge" in s and "apply" in s)
    idx_hub_cel = next(i for i, s in enumerate(joined) if "k3d-hub-k3d" in s and "admission-cel" in s)
    idx_aws_cel = next(i for i, s in enumerate(joined) if "k3d-aws-k3d" in s and "admission-cel" in s)
    idx_azure_cel = next(i for i, s in enumerate(joined) if "k3d-azure-k3d" in s and "admission-cel" in s)
    idx_mysql_netpol = next(i for i, s in enumerate(joined) if "azure-data" in s and "network" in s)
    idx_mysql_apply = next(i for i, s in enumerate(joined) if "azure-spoke-data" in s and "apply" in s)
    idx_mysql = next(i for i, s in enumerate(joined) if "-n teastore-data" in s and "statefulset/teastore-db" in s)
    idx_registry = next(i for i, s in enumerate(joined) if "deployment/teastore-registry" in s)

    assert (
        idx_cm
        < idx_data_ns
        < idx_webhook
        < idx_pki
        < idx_minio_job
        < idx_thanos
        < idx_bridge
        < idx_hub_cel
        < idx_aws_cel
        < idx_azure_cel
        < idx_mysql_netpol
        < idx_mysql_apply
        < idx_mysql
        < idx_registry
    )
    apply_cmds = [c for c in calls if "kubectl" in c and "apply" in c]
    assert apply_cmds and all("--server-side" in c for c in apply_cmds)
    assert not any("sealed-secrets" in s for s in joined)


def test_deploy_platform_delta_skips_bootstrap_and_preserves_pod_age(tmp_path: Path) -> None:
    for cfg in load_versions()["helm_charts"].values():
        (tmp_path / cfg["tgz"]).write_bytes(b"")

    calls: list[list[str]] = []
    synced: list[bool] = []
    applied_secrets: list[bool] = []

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return _ok()

    deploy_platform(
        charts_dir=tmp_path,
        run_cmd=fake_run,
        sync_certs_fn=lambda **_kw: synced.append(True),
        apply_secrets_fn=lambda **_kw: applied_secrets.append(True),
        check_teastore_fn=lambda **_kw: {},
        delta=True,
    )

    assert synced == []
    assert applied_secrets == [True]

    joined = [" ".join(c) for c in calls]
    assert not any("cert-manager" in s for s in joined)
    assert not any("minio-init-buckets" in s for s in joined)
    assert not any("rollout restart" in s for s in joined)
    assert any("helm upgrade --install grafana" in s for s in joined)


def test_status_cmd_prints_mirrors_pods_probes_and_diagnostics(monkeypatch: pytest.MonkeyPatch) -> None:
    pods_payload = {
        "items": [
            {
                "metadata": {"namespace": "monitoring", "name": "grafana-0"},
                "spec": {"containers": [{"name": "grafana", "readinessProbe": {}, "livenessProbe": {}}]},
                "status": {
                    "phase": "Running",
                    "conditions": [{"type": "Ready", "status": "True"}],
                    "containerStatuses": [{"name": "grafana", "ready": True, "started": True, "restartCount": 0, "state": {"running": {}}}],
                },
            },
            {
                "metadata": {"namespace": "storage", "name": "minio-init-buckets-abc"},
                "spec": {"containers": [{"name": "mc"}]},
                "status": {
                    "phase": "Succeeded",
                    "conditions": [{"type": "Ready", "status": "False"}],
                    "containerStatuses": [{"name": "mc", "ready": False, "started": False, "restartCount": 0, "state": {"terminated": {"reason": "Completed"}}}],
                },
            },
            {
                "metadata": {"namespace": "teastore", "name": "teastore-webui-xyz"},
                "spec": {"containers": [{"name": "webui", "startupProbe": {}, "readinessProbe": {}, "livenessProbe": {}}]},
                "status": {
                    "phase": "Running",
                    "conditions": [{"type": "Ready", "status": "False"}],
                    "containerStatuses": [
                        {
                            "name": "webui",
                            "ready": False,
                            "started": False,
                            "restartCount": 2,
                            "state": {"waiting": {"reason": "CrashLoopBackOff"}},
                            "lastState": {"terminated": {"reason": "OOMKilled"}},
                        }
                    ],
                },
            },
        ]
    }
    events_payload = {
        "items": [
            {
                "reason": "Unhealthy",
                "involvedObject": {"kind": "Pod", "namespace": "teastore", "name": "teastore-webui-xyz"},
                "message": "Readiness probe failed: connection refused",
            }
        ]
    }

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["docker", "inspect"]:
            return _ok("running\n")
        if cmd[:3] == ["k3d", "cluster", "list"]:
            return _ok("NAME\nhub-k3d\n")
        if "nodes" in cmd:
            return _ok(json.dumps({"items": [{"metadata": {"name": "n1"}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}}]}))
        if "pods" in cmd:
            return _ok(json.dumps(pods_payload))
        if "events" in cmd:
            return _ok(json.dumps(events_payload))
        return _ok("")

    monkeypatch.setattr(cli, "run_cmd", fake_run)
    res_full = runner.invoke(cli.app, ["status"])
    assert res_full.exit_code == 0, res_full.output
    assert "mc-registry-dockerhub" in res_full.output
    assert "Ready / Active: 1/2 (Completed Jobs: 1)" in res_full.output
    assert "S/R/L" in res_full.output
    assert "last=OOMKilled" in res_full.output
    assert "Readiness probe failed" in res_full.output

    res_issues = runner.invoke(cli.app, ["status", "--only-issues"])
    assert res_issues.exit_code == 0, res_issues.output
    assert "teastore-webui-xyz" in res_issues.output
    assert "grafan" not in res_issues.output
    assert "minio-" not in res_issues.output


def test_export_remediation_kubeconfig_scoped_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_cfg = {
        "clusters": [
            {
                "name": "k3d-aws-k3d",
                "cluster": {
                    "server": "https://127.0.0.1:6443",
                    "certificate-authority-data": "ZmFrZS1jYQ==",
                },
            }
        ]
    }

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        if "config" in cmd and "view" in cmd:
            return _ok(json.dumps(fake_cfg))
        if "create" in cmd and "token" in cmd:
            return _ok("fake-scoped-jwt-token\n")
        return _ok("")

    monkeypatch.setattr(cli, "run_cmd", fake_run)
    out_file = tmp_path / "remediation.kubeconfig"
    res = runner.invoke(
        cli.app,
        ["export-remediation-kubeconfig", "--cluster", "k3d-aws-k3d", "--output", str(out_file), "--duration", "12h"],
    )
    assert res.exit_code == 0, res.output
    content = out_file.read_text(encoding="utf-8")
    assert "soar-remediator" in content
    assert "fake-scoped-jwt-token" in content
    assert "namespace: teastore" in content
    assert "cluster-admin" not in content
