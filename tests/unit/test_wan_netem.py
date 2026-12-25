"""Offline unit tests for infra/scripts/wan_netem.py (no Docker daemon required)."""

from __future__ import annotations

import subprocess

import pytest

from infra.scripts import wan_netem


def test_default_image_is_pinned_not_latest() -> None:
    assert ":" in wan_netem.DEFAULT_IMAGE
    assert not wan_netem.DEFAULT_IMAGE.endswith(":latest")


def test_validation_accepts_valid_and_rejects_bad_inputs() -> None:
    assert wan_netem.validate_target("k3d-hub-k3d-serverlb") == "k3d-hub-k3d-serverlb"
    assert wan_netem.validate_iface("eth0") == "eth0"
    assert wan_netem.validate_netem_params(100, 10, 1.0) == (100.0, 10.0, 1.0)

    for bad_target in ("", "bad;rm -rf /", "-leading-dash", "space name"):
        with pytest.raises(ValueError):
            wan_netem.validate_target(bad_target)

    for bad_iface in ("", "eth0;id", "eth 0"):
        with pytest.raises(ValueError):
            wan_netem.validate_iface(bad_iface)

    for bad_img in ("", "nicolaka/netshoot:latest", "img with space:v1"):
        with pytest.raises(ValueError):
            wan_netem.validate_image(bad_img)

    for d, j, l_pct in ((-1, 0, 0), (2001, 0, 0), (10, -5, 0), (10, 501, 0), (10, 0, -0.1), (10, 0, 20.1)):
        with pytest.raises(ValueError):
            wan_netem.validate_netem_params(d, j, l_pct)


def test_build_commands_and_profiles() -> None:
    d, j, l_pct = wan_netem.resolve_profile_params(
        profile="intercontinental-wan", delay_ms=None, jitter_ms=None, loss_pct=None
    )
    assert (d, j, l_pct) == (150.0, 10.0, 1.0)

    apply_cmd = wan_netem.build_apply_cmd(
        target="k3d-hub-k3d-serverlb",
        iface="eth0",
        image=wan_netem.DEFAULT_IMAGE,
        delay_ms=d,
        jitter_ms=j,
        loss_pct=l_pct,
    )
    assert apply_cmd[:5] == ["docker", "run", "--rm", "--net=container:k3d-hub-k3d-serverlb", "--cap-add=NET_ADMIN"]
    assert "tc" in apply_cmd and "netem" in apply_cmd and "150ms" in apply_cmd and "10ms" in apply_cmd and "1%" in apply_cmd

    clear_cmd = wan_netem.build_clear_cmd(
        target="k3d-hub-k3d-serverlb", iface="eth0", image=wan_netem.DEFAULT_IMAGE
    )
    assert clear_cmd[-6:] == ["tc", "qdisc", "del", "dev", "eth0", "root"]


def test_run_cleans_up_in_finally_when_child_raises() -> None:
    recorded: list[list[str]] = []

    def fake_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        recorded.append(cmd)
        if cmd == ["boom"]:
            raise RuntimeError("simulated child failure")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    with pytest.raises(RuntimeError, match="simulated child failure"):
        wan_netem.run_with_netem(
            target="k3d-hub-k3d-serverlb",
            iface="eth0",
            image=wan_netem.DEFAULT_IMAGE,
            delay_ms=50,
            jitter_ms=5,
            loss_pct=0.2,
            child_cmd=["boom"],
            dry_run=False,
            run_cmd=fake_run,
        )

    assert len(recorded) == 3
    assert "replace" in recorded[0]
    assert recorded[1] == ["boom"]
    assert "del" in recorded[2]


def test_main_dry_run_apply_and_clear() -> None:
    assert wan_netem.main(["apply", "--profile", "regional-wan", "--dry-run"]) == 0
    assert wan_netem.main(["clear", "--dry-run"]) == 0
    assert wan_netem.main(["status", "--dry-run"]) == 0
    assert wan_netem.main(["run", "--delay-ms", "100", "--dry-run", "--", "echo", "ok"]) == 0
