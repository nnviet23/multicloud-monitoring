"""Unit tests for alertmanager-loki-bridge and publish_security_reports.py."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from infra.scripts.publish_security_reports import (
    build_loki_streams,
    build_otlp_metric_payload,
    parse_sarif_file,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_bridge_namespace() -> dict:
    cm = yaml.safe_load(
        (REPO_ROOT / "deploy/platform/alerting/loki-bridge/01-configmap.yaml").read_text(encoding="utf-8")
    )
    ns: dict = {}
    exec(compile(cm["data"]["bridge.py"], "bridge.py", "exec"), ns)  # noqa: S102
    return ns


def test_alertmanager_loki_bridge_handles_batched_firing_and_resolved() -> None:
    ns = _load_bridge_namespace()
    webhook = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {"alertname": "MySQLDown", "severity": "critical", "k8s_cluster_name": "azure-k3d"},
                "annotations": {"summary": "MySQL unreachable"},
                "startsAt": "2026-12-17T10:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
                "fingerprint": "abc123",
            },
            {
                "status": "resolved",
                "labels": {"alertname": "MySQLDown", "severity": "critical", "k8s_cluster_name": "azure-k3d"},
                "annotations": {"summary": "MySQL recovered"},
                "startsAt": "2026-12-17T10:00:00Z",
                "endsAt": "2026-12-17T10:06:00Z",
                "fingerprint": "abc123",
            },
        ],
    }

    payload = ns["build_loki_payload"](webhook, now_ns_fn=lambda: 1700000000000000000)
    streams = payload["streams"]
    assert len(streams) == 2

    statuses = set()
    for st in streams:
        assert set(st["stream"].keys()) == {"job", "severity", "status"}
        assert st["stream"]["job"] == "alertmanager-history"
        statuses.add(st["stream"]["status"])
        ts, line = st["values"][0]
        assert ts.startswith("170000000000000000")
        body = json.loads(line)
        assert body["alertname"] == "MySQLDown"
        assert "startsAt" in body and "endsAt" in body
    assert statuses == {"firing", "resolved"}


def test_publish_security_reports_parses_sarif_and_builds_payloads(tmp_path: Path) -> None:
    sample_sarif = {
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "gitleaks", "rules": [{"id": "aws-access-token"}]}},
                "results": [
                    {
                        "ruleId": "aws-access-token",
                        "level": "error",
                        "message": {"text": "Detected dummy AWS key"},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": "infra/demo.py"},
                                    "region": {"startLine": 42},
                                }
                            }
                        ],
                    }
                ],
            }
        ],
    }
    sarif_file = tmp_path / "gitleaks.sarif"
    sarif_file.write_text(json.dumps(sample_sarif), encoding="utf-8")

    findings = parse_sarif_file(sarif_file, commit_sha="deadbeef", run_id="1001", branch="main")
    assert len(findings) == 1
    f0 = findings[0]
    assert f0["tool_name"] == "gitleaks"
    assert f0["severity"] == "HIGH"
    assert f0["file_path"] == "infra/demo.py"
    assert f0["line"] == 42
    assert f0["run_id"] == "1001"
    assert len(f0["fingerprint"]) == 16

    loki_payload = build_loki_streams(findings, now_ns_fn=lambda: 1700000000000000000)
    assert loki_payload["streams"][0]["stream"] == {"job": "cicd-security", "branch": "main", "tool_name": "gitleaks"}

    otlp_payload = build_otlp_metric_payload(findings, commit_sha="deadbeef", run_id="1001", branch="main")
    dps = otlp_payload["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["sum"]["dataPoints"]
    assert len(dps) == 1 and dps[0]["asInt"] == "1"
