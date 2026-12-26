"""Unit tests for Robusta custom Python playbooks (grafana_links + loki_logs)."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
import urllib.parse
from pathlib import Path

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
PLAYBOOKS_DIR = REPO_ROOT / "deploy/platform/alerting/robusta/playbooks"


def _load_playbooks_module():
    """Load playbooks package with a lightweight robusta.api stub for offline pytest."""
    robusta_mod = types.ModuleType("robusta")
    robusta_api = types.ModuleType("robusta.api")

    class ActionParams:
        def __init__(self, **kwargs):
            for k, v in self.__class__.__dict__.items():
                if not k.startswith("_") and not callable(v):
                    setattr(self, k, v)
            for k, v in kwargs.items():
                setattr(self, k, v)

    class FileBlock:
        def __init__(self, filename: str, contents: bytes):
            self.filename = filename
            self.contents = contents

    class MarkdownBlock:
        def __init__(self, text: str):
            self.text = text

    class Enrichment:
        def __init__(self, blocks: list):
            self.blocks = blocks

    class PrometheusKubernetesAlert:
        pass

    def action(fn):
        return fn

    robusta_api.ActionParams = ActionParams
    robusta_api.FileBlock = FileBlock
    robusta_api.MarkdownBlock = MarkdownBlock
    robusta_api.PrometheusKubernetesAlert = PrometheusKubernetesAlert
    robusta_api.action = action
    robusta_api.Enrichment = Enrichment
    robusta_mod.api = robusta_api

    sys.modules["robusta"] = robusta_mod
    sys.modules["robusta.api"] = robusta_api

    pkg_name = "_robusta_playbooks_under_test"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(PLAYBOOKS_DIR)]
    sys.modules[pkg_name] = pkg

    gl_spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.grafana_links", PLAYBOOKS_DIR / "grafana_links.py"
    )
    gl_mod = importlib.util.module_from_spec(gl_spec)
    sys.modules[f"{pkg_name}.grafana_links"] = gl_mod
    gl_spec.loader.exec_module(gl_mod)

    ll_spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.loki_logs", PLAYBOOKS_DIR / "loki_logs.py"
    )
    ll_mod = importlib.util.module_from_spec(ll_spec)
    sys.modules[f"{pkg_name}.loki_logs"] = ll_mod
    ll_spec.loader.exec_module(ll_mod)

    return gl_mod, ll_mod, robusta_api


grafana_links, loki_logs, robusta_api = _load_playbooks_module()


class _FakeFinding:
    def __init__(self, enrichments=None):
        self.enrichments = list(enrichments or [])


class _FakeRawAlert:
    def __init__(
        self,
        *,
        labels: dict[str, str],
        annotations: dict[str, str] | None = None,
        status: str = "firing",
        starts_at: str | None = "2026-12-26T08:00:00Z",
        ends_at: str | None = "0001-01-01T00:00:00Z",
        generator_url: str | None = None,
    ):
        self.labels = labels
        self.annotations = annotations or {}
        self.status = status
        self.startsAt = starts_at
        self.endsAt = ends_at
        self.generatorURL = generator_url


class _FakeAlertEvent:
    def __init__(self, raw_alert: _FakeRawAlert, enrichments=None):
        self.alert = raw_alert
        self.finding = _FakeFinding(enrichments=enrichments)

    def add_enrichment(self, blocks: list):
        self.finding.enrichments.append(robusta_api.Enrichment(blocks=blocks))


def test_extract_promql_from_generator_url() -> None:
    expr = 'up{job=~".*otel-collector.*"} == 0'
    url = "http://thanos-query:9090/graph?" + urllib.parse.urlencode({"g0.expr": expr, "g0.tab": "1"})
    assert grafana_links.extract_promql_from_generator_url(url) == expr
    assert grafana_links.extract_promql_from_generator_url("http://loki:3100/rules") is None
    assert grafana_links.extract_promql_from_generator_url(None) is None


def test_resolve_time_window_guards_zero_ends_at_and_adds_buffer() -> None:
    f_fire, t_fire = grafana_links.resolve_time_window(
        "2026-12-26T08:00:00Z", "0001-01-01T00:00:00Z", "firing", lookback_minutes=15
    )
    assert f_fire.isdigit()
    assert t_fire == "now"

    f_res, t_res = grafana_links.resolve_time_window(
        "2026-12-26T08:00:00Z", "2026-12-26T08:10:00Z", "resolved", lookback_minutes=15
    )
    assert int(t_res) - int(f_res) == (15 + 10 + 5) * 60 * 1000

    # Zero-time endsAt on resolved alert must fall back to "now"
    _, t_zero = grafana_links.resolve_time_window(
        "2026-12-26T08:00:00Z", "0001-01-01T00:00:00Z", "resolved", lookback_minutes=15
    )
    assert t_zero == "now"

    # Malformed / missing startsAt
    assert grafana_links.resolve_time_window(None, None, "firing", 15) == ("now-15m", "now")


def test_build_explore_url_promql_and_loki_fallback() -> None:
    url, mode = grafana_links.build_explore_url(
        "https://grafana.example.com/",
        promql='rate(http_requests_total[5m]) > 1',
        logql='{k8s_cluster_name="aws-k3d"}',
        time_from="1000",
        time_to="2000",
    )
    assert mode == "PromQL"
    assert url is not None and url.startswith("https://grafana.example.com/explore?")
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    panes = json.loads(qs["panes"][0])
    assert panes["a"]["datasource"] == "prometheus"
    assert panes["a"]["queries"][0]["expr"] == "rate(http_requests_total[5m]) > 1"

    url_loki, mode_loki = grafana_links.build_explore_url(
        "http://127.0.0.1:3000",
        promql=None,
        logql='{k8s_cluster_name="aws-k3d"}',
        time_from="1000",
        time_to="now",
    )
    assert mode_loki == "LogQL"
    qs_loki = urllib.parse.parse_qs(urllib.parse.urlparse(url_loki).query)
    assert json.loads(qs_loki["panes"][0])["a"]["datasource"] == "loki"

    assert grafana_links.build_explore_url(
        "http://127.0.0.1:3000", promql=None, logql=None, time_from="1", time_to="2"
    ) == (None, "N/A")


def test_build_d06_url_encodes_and_omits_empty_vars() -> None:
    url = grafana_links.build_d06_url(
        "https://grafana.example.com",
        {
            "k8s_cluster_name": "aws-k3d",
            "k8s_namespace_name": "teastore",
            "service_name": "",
            "k8s_pod_name": "   ",
        },
        time_from="now-30m",
        time_to="now",
    )
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert qs["var-cluster"] == ["aws-k3d"]
    assert qs["var-namespace"] == ["teastore"]
    assert "var-service" not in qs
    assert "var-pod" not in qs


def test_selector_ignores_prometheus_job_for_infra_alerts() -> None:
    sel = loki_logs._build_selector(
        {
            "alertname": "OTelCollectorDown",
            "k8s_cluster_name": "aws-k3d",
            "k8s_namespace_name": "monitoring",
            "job": "otel-collector-edge-internal",
        }
    )
    assert sel == '{k8s_cluster_name="aws-k3d", k8s_namespace_name="monitoring"}'
    assert "otel-collector-edge-internal" not in sel
    assert loki_logs._build_selector({"job": "thanos-sidecar"}) is None


def test_redact_line_masks_sensitive_values() -> None:
    raw = (
        "Authorization: Bearer abc.def.ghi "
        "Cookie: session=xyz123; "
        "password=supersecret token=tok999 api_key=key888 secret=s777"
    )
    out = loki_logs._redact_line(raw)
    for leaked in ("abc.def.ghi", "xyz123", "supersecret", "tok999", "key888", "s777"):
        assert leaked not in out
    assert "[REDACTED]" in out


def test_strip_alert_labels_preserves_png_and_logs() -> None:
    alert = _FakeAlertEvent(
        _FakeRawAlert(labels={"alertname": "OTelCollectorDown"}),
        enrichments=[
            robusta_api.Enrichment(
                blocks=[robusta_api.FileBlock("Alert labels.txt", b"foo=bar")]
            ),
            robusta_api.Enrichment(
                blocks=[
                    robusta_api.FileBlock("graph.png", b"\x89PNG"),
                    robusta_api.FileBlock("Alert labels.txt", b"dup"),
                ]
            ),
            robusta_api.Enrichment(
                blocks=[robusta_api.FileBlock("recent-error-logs.txt", b"ERROR")]
            ),
        ],
    )
    removed = loki_logs._strip_alert_labels_enrichment(alert)
    assert removed == 2
    assert len(alert.finding.enrichments) == 2
    filenames = [b.filename for e in alert.finding.enrichments for b in e.blocks]
    assert filenames == ["graph.png", "recent-error-logs.txt"]


def test_incident_enrichment_single_loki_call_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRAFANA_EXTERNAL_URL", "https://grafana.example.com")
    calls: list[str] = []

    def _fake_query(loki_url, query, limit, lookback_minutes):
        calls.append(query)
        return "SUCCESS", ["[2026-12-26 08:00:00 UTC] ERROR connection refused"]

    monkeypatch.setattr(loki_logs, "_query_loki", _fake_query)

    promql = 'up{job=~".*otel-collector.*"} == 0 && (x_y < 1) `test`'
    gen_url = "http://thanos-query:9090/graph?" + urllib.parse.urlencode({"g0.expr": promql})
    alert = _FakeAlertEvent(
        _FakeRawAlert(
            labels={
                "alertname": "OTelCollectorDown",
                "severity": "critical",
                "k8s_cluster_name": "aws-k3d",
                "k8s_namespace_name": "monitoring",
                "job": "otel-collector-edge-internal",
            },
            annotations={"summary": "Collector unreachable"},
            status="resolved",
            starts_at="2026-12-26T08:00:00Z",
            ends_at="2026-12-26T08:05:00Z",
            generator_url=gen_url,
        ),
        enrichments=[
            robusta_api.Enrichment(blocks=[robusta_api.FileBlock("Alert labels.txt", b"a=b")]),
            robusta_api.Enrichment(blocks=[robusta_api.FileBlock("metric.png", b"png")]),
        ],
    )
    params = loki_logs.IncidentEnrichmentParams(runbook="RB-02")
    loki_logs.incident_enrichment_action(alert, params)

    assert len(calls) == 1
    assert "otel-collector-edge-internal" not in calls[0]

    all_blocks = [b for e in alert.finding.enrichments for b in e.blocks]
    filenames = [getattr(b, "filename", None) for b in all_blocks if hasattr(b, "filename")]
    assert "Alert labels.txt" not in filenames
    assert "metric.png" in filenames
    assert "recent-error-logs.txt" in filenames

    md_blocks = [b.text for b in all_blocks if isinstance(b, robusta_api.MarkdownBlock)]
    assert len(md_blocks) == 1
    md = md_blocks[0]
    assert "RESOLVED" in md
    assert "https://grafana.example.com/explore?" in md
    assert "https://grafana.example.com/d/multicloud-incident-investigation/06-incident-investigation?" in md
    assert "``" in md  # backtick-safe fencing for PromQL containing backticks


def test_incident_enrichment_empty_fallback_max_two_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def _fake_empty(loki_url, query, limit, lookback_minutes):
        calls.append(query)
        return "EMPTY", []

    monkeypatch.setattr(loki_logs, "_query_loki", _fake_empty)
    alert = _FakeAlertEvent(
        _FakeRawAlert(
            labels={
                "alertname": "TeaStoreAuthErrorSpike",
                "severity": "critical",
                "k8s_cluster_name": "aws-k3d",
                "service_name": "teastore-auth",
            }
        )
    )
    loki_logs.incident_enrichment_action(alert, loki_logs.IncidentEnrichmentParams())
    assert len(calls) == 2


def test_query_loki_timeout_and_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise_timeout(*args, **kwargs):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(loki_logs.requests, "get", _raise_timeout)
    status, lines = loki_logs._query_loki("http://loki:3100", '{k8s_cluster_name="aws-k3d"}', 10, 5)
    assert status == "TIMEOUT" and lines == []

    def _raise_err(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(loki_logs.requests, "get", _raise_err)
    status_e, lines_e = loki_logs._query_loki("http://loki:3100", '{k8s_cluster_name="aws-k3d"}', 10, 5)
    assert status_e == "ERROR" and lines_e == []


def test_oom_query_puts_pod_filter_outside_stream_selector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def _fake_query(loki_url, query, limit, lookback_minutes):
        calls.append(query)
        return "SUCCESS", ["[2026-12-26 08:00:00 UTC] OOMKilled"]

    monkeypatch.setattr(loki_logs, "_query_loki", _fake_query)
    alert = _FakeAlertEvent(
        _FakeRawAlert(
            labels={
                "alertname": "SpokePodOOMKilled",
                "severity": "critical",
                "k8s_cluster_name": "aws-k3d",
                "k8s_namespace_name": "teastore",
                "service_name": "teastore-webui",
                "k8s_pod_name": "teastore-webui-abc123",
            }
        )
    )
    loki_logs.incident_enrichment_action(
        alert, loki_logs.IncidentEnrichmentParams(mode="oom", runbook="RB-08")
    )
    assert len(calls) == 2
    app_query = calls[1]
    assert app_query == (
        '{k8s_cluster_name="aws-k3d", k8s_namespace_name="teastore", '
        'service_name="teastore-webui"} | k8s_pod_name="teastore-webui-abc123"'
    )


def test_soar_alert_displays_client_ip_in_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        loki_logs,
        "_query_loki",
        lambda loki_url, query, limit, lookback_minutes: ("SUCCESS", ["[2026-12-26 08:00:00 UTC] 401"]),
    )
    alert = _FakeAlertEvent(
        _FakeRawAlert(
            labels={
                "alertname": "TeaStoreSuspiciousClientIPBurst",
                "severity": "critical",
                "k8s_cluster_name": "aws-k3d",
                "service_name": "teastore-webui",
                "client_ip": "203.0.113.42",
            }
        )
    )
    loki_logs.incident_enrichment_action(alert, loki_logs.IncidentEnrichmentParams(runbook="RB-08"))
    all_blocks = [b for e in alert.finding.enrichments for b in e.blocks]
    md = next(b.text for b in all_blocks if isinstance(b, robusta_api.MarkdownBlock))
    assert "Client IP: `203.0.113.42`" in md
    assert "Pod:" not in md
