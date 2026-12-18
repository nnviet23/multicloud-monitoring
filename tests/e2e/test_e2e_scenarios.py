"""Post-Staging E2E Verification Suite for ADR §8.1 Scenarios (E2E-01, E2E-02, E2E-03).

Skipped automatically unless RUN_LIVE_E2E=1 is set so offline unit runs never touch clusters.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

import pytest

LIVE = os.getenv("RUN_LIVE_E2E", "0") == "1"
THANOS_URL = os.getenv("THANOS_URL", "http://localhost:9090").rstrip("/")
LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100").rstrip("/")
TEMPO_URL = os.getenv("TEMPO_URL", "http://localhost:3200").rstrip("/")


def _query_prom(expr: str) -> list[dict]:
    q = urllib.parse.urlencode({"query": expr})
    with urllib.request.urlopen(f"{THANOS_URL}/api/v1/query?{q}", timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8")).get("data", {}).get("result") or []


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_e2e_01_latency_pipeline_and_tempo_slow_trace_capture() -> None:
    """E2E-01: Verify Edge spanmetrics & Hub tail_sampling (>=500ms) pipeline health."""
    p95_res = _query_prom(
        'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{service_name="teastore-webui"}[5m])))'
    )
    assert p95_res, "Expected traces_spanmetrics_duration_milliseconds_bucket series for teastore-webui"

    q = urllib.parse.urlencode({"minDuration": "500ms", "limit": 10})
    with urllib.request.urlopen(f"{TEMPO_URL}/api/search?{q}", timeout=10) as resp:
        assert resp.status == 200


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_e2e_02_alerting_rules_pyrra_and_loki_history_pipeline() -> None:
    """E2E-02: Verify MySQLDown rule, Pyrra SLO rules, and Loki alertmanager-history queryability."""
    with urllib.request.urlopen(f"{THANOS_URL}/api/v1/rules", timeout=10) as resp:
        groups = json.loads(resp.read().decode("utf-8")).get("data", {}).get("groups") or []
    rule_names = {r.get("name") for g in groups for r in (g.get("rules") or [])}
    assert "MySQLDown" in rule_names
    assert "ErrorBudgetBurn" in rule_names

    q = urllib.parse.urlencode({"query": '{job="alertmanager-history"}', "limit": 5})
    with urllib.request.urlopen(f"{LOKI_URL}/loki/api/v1/query_range?{q}", timeout=10) as resp:
        assert resp.status == 200


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_e2e_03_devsecops_sarif_governance_in_loki() -> None:
    """E2E-03: Verify CI/CD SARIF findings stream (job='cicd-security') is queryable for Row 3."""
    q = urllib.parse.urlencode({"query": '{job="cicd-security"}', "limit": 5})
    with urllib.request.urlopen(f"{LOKI_URL}/loki/api/v1/query_range?{q}", timeout=10) as resp:
        assert resp.status == 200
