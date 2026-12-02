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
