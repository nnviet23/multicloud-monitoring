"""Unit tests for infra/cli.py error handling and command construction."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest
import typer

from infra import cli


def _completed(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def test_up_cmd_exits_nonzero_on_network_create_failure() -> None:
    def fake_run(cmd: list[str], **kwargs):
        if cmd[:3] == ["docker", "network", "inspect"]:
            return _completed(returncode=1, stderr="not found")
        if cmd[:3] == ["docker", "network", "create"]:
            return _completed(returncode=1, stderr="permission denied")
        return _completed(returncode=0)

    with patch("infra.cli.subprocess.run", side_effect=fake_run):
        with pytest.raises(typer.Exit) as exc_info:
            cli.up_cmd()
        assert exc_info.value.exit_code == 1


def test_pull_images_cmd_exits_nonzero_on_failure() -> None:
    with patch("infra.cli.subprocess.run", return_value=_completed(returncode=1, stderr="pull access denied")):
        with pytest.raises(typer.Exit) as exc_info:
            cli.pull_images_cmd(target_cluster="hub-k3d")
        assert exc_info.value.exit_code == 1


def test_preload_images_cmd_exits_nonzero_on_failure() -> None:
    with patch("infra.cli.subprocess.run", return_value=_completed(returncode=1, stderr="import failed")):
        with pytest.raises(typer.Exit) as exc_info:
            cli.preload_images_cmd(target_cluster="hub-k3d")
        assert exc_info.value.exit_code == 1


def test_sync_hosts_cmd_exits_nonzero_on_docker_inspect_failure() -> None:
    with patch("infra.cli.subprocess.run", return_value=_completed(returncode=1, stderr="no such container")):
        with pytest.raises(typer.Exit) as exc_info:
            cli.sync_hosts_cmd()
        assert exc_info.value.exit_code == 1


def test_wan_cmd_no_apk_add_and_exits_nonzero_on_tc_failure() -> None:
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs):
        recorded_cmds.append(cmd)
        return _completed(returncode=1, stderr="RTNETLINK answers: Operation not permitted")

    with patch("infra.cli.subprocess.run", side_effect=fake_run):
        with pytest.raises(typer.Exit) as exc_info:
            cli.wan_cmd()
        assert exc_info.value.exit_code == 1

    assert len(recorded_cmds) >= 1
    for cmd in recorded_cmds:
        joined = " ".join(cmd)
        assert "apk add" not in joined


def test_status_cmd_no_apk_add() -> None:
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs):
        recorded_cmds.append(cmd)
        return _completed(returncode=0, stdout="")

    with patch("infra.cli.subprocess.run", side_effect=fake_run):
        cli.status_cmd()

    for cmd in recorded_cmds:
        joined = " ".join(cmd)
        assert "apk add" not in joined


def test_sync_certs_cmd_waits_for_ready_and_strips_metadata() -> None:
    import json
    import yaml

    recorded: list[tuple[list[str], str | None]] = []
    hub_secret = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": "aws-spoke-collector-tls",
            "namespace": "monitoring",
            "uid": "12345",
            "resourceVersion": "999",
            "annotations": {"cert-manager.io/certificate-name": "aws-spoke-collector-tls"},
        },
        "type": "kubernetes.io/tls",
        "data": {"ca.crt": "Q0E=", "tls.crt": "Q1JU", "tls.key": "S0VZ"},
    }

    def fake_run(cmd: list[str], **kwargs):
        recorded.append((cmd, kwargs.get("input")))
        if cmd[:5] == ["kubectl", "--context", "k3d-hub-k3d", "-n", "monitoring"] and "secret" in cmd:
            name = cmd[cmd.index("secret") + 1]
            payload = {**hub_secret, "metadata": {**hub_secret["metadata"], "name": name}}
            return _completed(returncode=0, stdout=json.dumps(payload))
        return _completed(returncode=0)

    with patch("infra.cli.subprocess.run", side_effect=fake_run):
        cli.sync_certs_cmd()

    applied_docs = [yaml.safe_load(stdin) for cmd, stdin in recorded if "apply" in cmd and stdin]
    assert len(applied_docs) == 2
    for doc, expected_name in zip(applied_docs, ["aws-spoke-collector-tls", "azure-spoke-collector-tls"]):
        assert doc["metadata"]["name"] == expected_name
        assert doc["metadata"]["namespace"] == "monitoring"
        assert "uid" not in doc["metadata"]
        assert "resourceVersion" not in doc["metadata"]
        assert "annotations" not in doc["metadata"]
        assert set(doc["data"].keys()) == {"ca.crt", "tls.crt", "tls.key"}


def test_down_cmd_deletes_secrets_before_cluster_delete() -> None:
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs):
        recorded_cmds.append(cmd)
        if cmd[:3] == ["k3d", "cluster", "list"]:
            return _completed(returncode=0, stdout='[{"name":"hub-k3d"},{"name":"aws-k3d"}]')
        return _completed(returncode=0)

    with patch("infra.cli.subprocess.run", side_effect=fake_run):
        cli.down_cmd(clean_certs=True)

    secret_del_idx = next(i for i, c in enumerate(recorded_cmds) if "delete" in c and "secret" in c)
    cluster_del_idx = next(i for i, c in enumerate(recorded_cmds) if c[:3] == ["k3d", "cluster", "delete"])
    assert secret_del_idx < cluster_del_idx
