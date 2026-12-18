"""Unit tests for infra/scripts/verify_deploy_metrics.py."""

from __future__ import annotations

import subprocess

import pytest

from infra.scripts.verify_deploy_metrics import (
    DEFAULT_ALLOWLIST_DEPLOYMENTS,
    evaluate_metrics,
    rollback_deployments,
)


def _scalar(val: str) -> list[dict]:
    return [{"value": [1700000000, val]}]


def test_evaluate_metrics_handles_no_traffic_and_nan_without_rollback() -> None:
    def fake_query(_url: str, expr: str) -> list[dict]:
        if "up{" in expr:
            return _scalar("1")
        return _scalar("NaN")

    status, _ = evaluate_metrics(thanos_url="http://localhost:9090", query_fn=fake_query)
    assert status == "NoTraffic"


def test_evaluate_metrics_healthy() -> None:
    def fake_query(_url: str, expr: str) -> list[dict]:
        if "up{" in expr:
            return _scalar("1")
        if "error_ratio" in expr:
            return _scalar("0.002")
        return _scalar("120.5")

    status, _ = evaluate_metrics(thanos_url="http://localhost:9090", query_fn=fake_query)
    assert status == "Healthy"


def test_evaluate_metrics_regression_and_allowlisted_rollback() -> None:
    def fake_query(_url: str, expr: str) -> list[dict]:
        if "up{" in expr:
            return _scalar("1")
        if "error_ratio" in expr:
            return _scalar("0.12")
        return _scalar("850.0")

    status, detail = evaluate_metrics(thanos_url="http://localhost:9090", query_fn=fake_query)
    assert status == "MetricRegression"
    assert "error_ratio=" in detail

    cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **_kw) -> subprocess.CompletedProcess[str]:
        cmds.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    rollback_deployments(list(DEFAULT_ALLOWLIST_DEPLOYMENTS), context="k3d-aws-k3d", namespace="teastore", run_cmd=fake_run)
    assert len(cmds) == 4
    assert all(c[-2:] == ["undo", f"deployment/{dep}"] for c, dep in zip(cmds, DEFAULT_ALLOWLIST_DEPLOYMENTS, strict=True))

    with pytest.raises(ValueError, match="outside the auto-rollback allowlist"):
        rollback_deployments(["minio"], context="k3d-hub-k3d", namespace="storage", run_cmd=fake_run)


def test_evaluate_metrics_infra_timeout_never_triggers_rollback() -> None:
    def fake_query(_url: str, _expr: str) -> list[dict]:
        raise TimeoutError("connection timed out")

    status, _ = evaluate_metrics(thanos_url="http://localhost:9090", query_fn=fake_query)
    assert status == "InfraTimeout"
