"""Unit tests for infra/cli.py and infra/deploy.py (mocked subprocess, never touches live clusters)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from infra import cli
from infra.deploy import deploy_platform, load_versions

runner = CliRunner()


def _ok(stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def test_up_cmd_enables_secrets_encryption_and_disables_traefik(monkeypatch: pytest.MonkeyPatch) -> None:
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
    )

    assert synced == [True]
    assert applied_secrets == [True]

    joined = [" ".join(c) for c in calls]
    idx_cm = next(i for i, s in enumerate(joined) if "helm upgrade --install cert-manager" in s)
    idx_webhook = next(i for i, s in enumerate(joined) if "deployment/cert-manager-webhook" in s)
    idx_pki = next(i for i, s in enumerate(joined) if "security" in s and "pki" in s)
    idx_minio_job = next(i for i, s in enumerate(joined) if "job/minio-init-buckets" in s and "wait" in s)
    idx_thanos = next(i for i, s in enumerate(joined) if "helm upgrade --install thanos" in s)
    idx_bridge = next(i for i, s in enumerate(joined) if "loki-bridge" in s and "apply" in s)
    idx_mysql = next(i for i, s in enumerate(joined) if "statefulset/teastore-db" in s)
    idx_registry = next(i for i, s in enumerate(joined) if "deployment/teastore-registry" in s)

    assert idx_cm < idx_webhook < idx_pki < idx_minio_job < idx_thanos < idx_bridge < idx_mysql < idx_registry
    apply_cmds = [c for c in calls if "kubectl" in c and "apply" in c]
    assert apply_cmds and all("--server-side" in c for c in apply_cmds)
    assert not any("sealed-secrets" in s for s in joined)
