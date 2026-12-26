"""Post-Staging Runtime OTel SemConv v1.45.0 Smoke Check (ADR §4.3).

Verifies live telemetry in Prometheus, Loki, and Tempo uses canonical SemConv v1.45.0
attributes and does NOT emit legacy pre-v1.45.0 labels/attributes:
  - Prometheus: checks absence of legacy `http_method` and `db_system` label names,
    and presence of `k8s_cluster_name`, `cloud_provider`, `deployment_environment_name`.
  - Loki & Tempo: checks absence of legacy `http.method` and `db.system` attributes.

Skipped automatically unless RUN_LIVE_E2E=1 is set (safe for offline CI/workstation runs).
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


def _get_json(url: str, timeout: float = 10.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_prometheus_runtime_semconv_labels() -> None:
    labels = set(_get_json(f"{THANOS_URL}/api/v1/labels").get("data") or [])
    for required in ("k8s_cluster_name", "cloud_provider", "deployment_environment_name"):
        assert required in labels, f"Missing canonical promoted SemConv label '{required}' in Thanos/Prometheus"

    for legacy in ("http_method", "db_system"):
        assert legacy not in labels, f"Legacy pre-v1.45.0 label '{legacy}' detected in Prometheus!"


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_loki_runtime_semconv_no_legacy_attributes() -> None:
    labels = set(_get_json(f"{LOKI_URL}/loki/api/v1/labels").get("data") or [])
    for legacy in ("http_method", "http.method", "db_system", "db.system"):
        assert legacy not in labels, f"Legacy attribute '{legacy}' leaked into Loki index labels!"

    for legacy_expr in ('{k8s_cluster_name=~".+"} |= "http.method"', '{k8s_cluster_name=~".+"} |= "db.system"'):
        q = urllib.parse.urlencode({"query": legacy_expr, "limit": 5})
        data = _get_json(f"{LOKI_URL}/loki/api/v1/query_range?{q}").get("data") or {}
        assert not (data.get("result") or []), f"Legacy SemConv attribute found in Loki logs: {legacy_expr}"


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_tempo_runtime_semconv_no_legacy_attributes() -> None:
    import time

    end_s = int(time.time())
    start_s = end_s - 15
    for legacy in ("http.method", "db.system"):
        q = urllib.parse.urlencode(
            {"q": f'{{ span.{legacy} =~ ".+" }}', "start": str(start_s), "end": str(end_s), "limit": 5}
        )
        data = _get_json(f"{TEMPO_URL}/api/search?{q}")
        traces = data.get("traces") or []
        assert not traces, f"Legacy pre-v1.45.0 span tag '{legacy}' detected in recent Tempo traces!"
