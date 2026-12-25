#!/usr/bin/env python3
"""Deterministic generator and validator for the 3 role-based Grafana Dashboards.

Generates inside ``deploy/platform/observability/grafana/dashboards/``:
  1. ``01-command-center.json`` (uid: ``multicloud-command-center``) — Executive & SLO
  2. ``02-observability-infra.json`` (uid: ``multicloud-observability-infra``) — Deep-Dive
  3. ``03-devsecops-governance.json`` (uid: ``multicloud-devsecops-governance``) — DevSecOps & SOAR
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_DIR = REPO_ROOT / "deploy" / "platform" / "observability" / "grafana" / "dashboards"

DS_PROM = {"type": "prometheus", "uid": "prometheus"}
DS_LOKI = {"type": "loki", "uid": "loki"}
DS_TEMPO = {"type": "tempo", "uid": "tempo"}


def _prom_target(ref_id: str, expr: str, legend: str = "", instant: bool = False) -> dict:
    t: dict = {"datasource": DS_PROM, "refId": ref_id, "expr": expr}
    if legend:
        t["legendFormat"] = legend
    if instant:
        t["instant"] = True
    return t


def _loki_target(ref_id: str, expr: str, query_type: str = "range") -> dict:
    return {"datasource": DS_LOKI, "refId": ref_id, "expr": expr, "queryType": query_type}


def _stat(
    pid: int,
    title: str,
    grid: dict,
    targets: list[dict],
    *,
    unit: str = "short",
    thresholds: list[dict] | None = None,
    time_from: str | None = None,
    ds: dict = DS_PROM,
) -> dict:
    panel: dict = {
        "id": pid,
        "type": "stat",
        "title": title,
        "datasource": ds,
        "gridPos": grid,
        "targets": targets,
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "thresholds": {
                    "mode": "absolute",
                    "steps": thresholds or [{"color": "green", "value": None}],
                },
            },
            "overrides": [],
        },
        "options": {"colorMode": "value", "graphMode": "none", "reduceOptions": {"calcs": ["lastNotNull"]}},
    }
    if time_from:
        panel["timeFrom"] = time_from
    return panel


def _ts(
    pid: int,
    title: str,
    grid: dict,
    targets: list[dict],
    *,
    unit: str = "short",
    thresholds: list[dict] | None = None,
    time_from: str | None = None,
    ds: dict = DS_PROM,
) -> dict:
    panel: dict = {
        "id": pid,
        "type": "timeseries",
        "title": title,
        "datasource": ds,
        "gridPos": grid,
        "targets": targets,
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "custom": {
                    "drawStyle": "line",
                    "lineInterpolation": "linear",
                    "lineWidth": 2,
                    "fillOpacity": 10,
                    "showPoints": "never",
                    "thresholdsStyle": {"mode": "line" if thresholds else "off"},
                },
                "thresholds": {
                    "mode": "absolute",
                    "steps": thresholds or [{"color": "green", "value": None}],
                },
            },
            "overrides": [],
        },
        "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
    }
    if time_from:
        panel["timeFrom"] = time_from
    return panel


def _row(pid: int, title: str, y: int, panels: list[dict]) -> dict:
    return {
        "id": pid,
        "type": "row",
        "title": title,
        "collapsed": True,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "panels": panels,
    }


def _cluster_service_vars() -> list[dict]:
    return [
        {
            "name": "cluster",
            "type": "query",
            "datasource": DS_PROM,
            "query": {"query": 'label_values(up{k8s_cluster_name!=""}, k8s_cluster_name)', "refId": "StandardVariableQuery"},
            "includeAll": True,
            "multi": True,
            "current": {"text": "All", "value": "$__all"},
            "refresh": 2,
        },
        {
            "name": "service",
            "type": "query",
            "datasource": DS_PROM,
            "query": {"query": 'label_values(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster"}, service_name)', "refId": "StandardVariableQuery"},
            "includeAll": True,
            "multi": True,
            "current": {"text": "All", "value": "$__all"},
            "refresh": 2,
        },
    ]


def build_command_center() -> dict:
    """01 - Executive & SLO Command Center (uid: multicloud-command-center)."""
    panels: list[dict] = [
        _stat(
            1,
            "Cluster Health",
            {"h": 4, "w": 6, "x": 0, "y": 0},
            [_prom_target("A", 'count(count by (k8s_cluster_name) (up{k8s_cluster_name=~"$cluster"} == 1))', instant=True)],
            unit="short",
            thresholds=[{"color": "red", "value": None}, {"color": "yellow", "value": 2}, {"color": "green", "value": 3}],
        ),
        _stat(
            2,
            "SLO Error Budget",
            {"h": 4, "w": 6, "x": 6, "y": 0},
            [
                _prom_target(
                    "A",
                    '100 * (1 - ((1 - pyrra_availability{slo="teastore-webui-availability"}) / (1 - pyrra_objective{slo="teastore-webui-availability"})))',
                    instant=True,
                )
            ],
            unit="percent",
            thresholds=[{"color": "red", "value": None}, {"color": "yellow", "value": 25}, {"color": "green", "value": 50}],
            time_from="28d",
        ),
        _stat(
            3,
            "Error Ratio",
            {"h": 4, "w": 6, "x": 12, "y": 0},
            [
                _prom_target(
                    "A",
                    '100 * sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",status_code="STATUS_CODE_ERROR"}[5m])) / clamp_min(sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m])), 1e-6)',
                    instant=True,
                )
            ],
            unit="percent",
            thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 0.5}, {"color": "red", "value": 2.0}],
        ),
        _stat(
            4,
            "P95 Latency",
            {"h": 4, "w": 6, "x": 18, "y": 0},
            [
                _prom_target(
                    "A",
                    'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m])))',
                    instant=True,
                )
            ],
            unit="ms",
            thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 350}, {"color": "red", "value": 500}],
        ),
        _stat(
            5,
            "Concurrent Active Requests",
            {"h": 4, "w": 8, "x": 0, "y": 4},
            [
                _prom_target(
                    "A",
                    'sum(http_server_active_requests{k8s_cluster_name=~"$cluster",service_name=~"$service"}) or vector(0)',
                    instant=True,
                )
            ],
            unit="short",
            thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 50}, {"color": "red", "value": 150}],
        ),
        {
            "id": 6,
            "type": "bargauge",
            "title": "RAM / 20GB",
            "datasource": DS_PROM,
            "gridPos": {"h": 4, "w": 8, "x": 8, "y": 4},
            "targets": [
                _prom_target(
                    "A",
                    'sum(k8s_node_memory_working_set_bytes{k8s_cluster_name=~"$cluster"}) / 1073741824',
                    legend="Used GB",
                    instant=True,
                )
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "decgbytes",
                    "min": 0,
                    "max": 20,
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [
                            {"color": "green", "value": None},
                            {"color": "yellow", "value": 15},
                            {"color": "red", "value": 18},
                        ],
                    },
                },
                "overrides": [],
            },
            "options": {"displayMode": "gradient", "orientation": "horizontal", "reduceOptions": {"calcs": ["lastNotNull"]}},
        },
        _stat(
            7,
            "Critical Firing Alerts",
            {"h": 4, "w": 8, "x": 16, "y": 4},
            [_prom_target("A", 'count(ALERTS{alertstate="firing",severity="critical"}) or vector(0)', instant=True)],
            unit="short",
            thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 3}],
        ),
        _ts(
            8,
            "Traffic & Errors",
            {"h": 7, "w": 12, "x": 0, "y": 8},
            [
                _prom_target(
                    "A",
                    'sum by (service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m]))',
                    legend="{{service_name}} total",
                ),
                _prom_target(
                    "B",
                    'sum by (service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",status_code="STATUS_CODE_ERROR"}[5m]))',
                    legend="{{service_name}} error",
                ),
            ],
            unit="reqps",
        ),
        _ts(
            9,
            "Latency P50/P95/P99",
            {"h": 7, "w": 12, "x": 12, "y": 8},
            [
                _prom_target(
                    "A",
                    'histogram_quantile(0.50, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m])))',
                    legend="P50",
                ),
                _prom_target(
                    "B",
                    'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m])))',
                    legend="P95",
                ),
                _prom_target(
                    "C",
                    'histogram_quantile(0.99, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m])))',
                    legend="P99",
                ),
            ],
            unit="ms",
            thresholds=[{"color": "green", "value": None}, {"color": "red", "value": 500}],
        ),
        _ts(
            10,
            "Pyrra Burn Rate",
            {"h": 7, "w": 12, "x": 0, "y": 15},
            [
                _prom_target(
                    "A",
                    'traces_spanmetrics_calls:burnrate5m{slo="teastore-webui-availability"} / (1 - 0.995)',
                    legend="webui avail 5m burn",
                ),
                _prom_target(
                    "B",
                    'traces_spanmetrics_calls:burnrate1h{slo="teastore-webui-availability"} / (1 - 0.995)',
                    legend="webui avail 1h burn",
                ),
                _prom_target(
                    "C",
                    '(pyrra_errors:rate5m{slo="teastore-webui-latency"} / clamp_min(pyrra_requests:rate5m{slo="teastore-webui-latency"}, 1e-6)) / (1 - 0.95)',
                    legend="webui latency 5m burn",
                ),
                _prom_target(
                    "D",
                    'traces_spanmetrics_calls:burnrate5m{slo="teastore-persistence-azure-availability"} / (1 - 0.995)',
                    legend="persistence avail 5m burn",
                ),
            ],
            unit="short",
            thresholds=[{"color": "green", "value": None}, {"color": "red", "value": 14.4}],
            time_from="28d",
        ),
        {
            "id": 11,
            "type": "bargauge",
            "title": "CPU & RAM %",
            "datasource": DS_PROM,
            "gridPos": {"h": 7, "w": 12, "x": 12, "y": 15},
            "targets": [
                _prom_target(
                    "A",
                    'avg by (k8s_cluster_name) (k8s_node_cpu_usage{k8s_cluster_name=~"$cluster"}) * 25',
                    legend="{{k8s_cluster_name}} CPU%",
                    instant=True,
                ),
                _prom_target(
                    "B",
                    '100 * sum by (k8s_cluster_name) (k8s_node_memory_working_set_bytes{k8s_cluster_name=~"$cluster"}) / clamp_min(sum by (k8s_cluster_name) (k8s_node_memory_available_bytes{k8s_cluster_name=~"$cluster"} + k8s_node_memory_working_set_bytes{k8s_cluster_name=~"$cluster"}), 1)',
                    legend="{{k8s_cluster_name}} RAM%",
                    instant=True,
                ),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "min": 0,
                    "max": 100,
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 70}, {"color": "red", "value": 85}],
                    },
                },
                "overrides": [],
            },
            "options": {"displayMode": "lcd", "orientation": "horizontal", "reduceOptions": {"calcs": ["lastNotNull"]}},
        },
        {
            "id": 12,
            "type": "table",
            "title": "Active Firing Alerts",
            "datasource": DS_PROM,
            "gridPos": {"h": 7, "w": 24, "x": 0, "y": 22},
            "targets": [
                {
                    **_prom_target(
                        "A",
                        'ALERTS{alertstate="firing",k8s_cluster_name=~"$cluster|^$"}',
                        instant=True,
                    ),
                    "format": "table",
                }
            ],
            "transformations": [
                {
                    "id": "organize",
                    "options": {
                        "excludeByName": {"Time": True, "__name__": True, "Value": True, "alertstate": True},
                        "includeByName": {"alertname": True, "severity": True, "k8s_cluster_name": True, "service_name": True},
                    },
                }
            ],
            "fieldConfig": {"defaults": {}, "overrides": []},
            "options": {"showHeader": True},
        },
    ]

    return {
        "uid": "multicloud-command-center",
        "title": "01 - Executive & SLO Command Center",
        "tags": ["multicloud", "executive", "slo", "command-center"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 2,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "templating": {"list": _cluster_service_vars()},
        "panels": panels,
    }


def build_observability_infra() -> dict:
    """02 - Observability & Infra Deep-Dive (uid: multicloud-observability-infra)."""
    row1 = _row(
        100,
        "Observability — Topology, Logs & Traces",
        0,
        [
            {
                "id": 101,
                "type": "nodeGraph",
                "title": "Service Topology",
                "datasource": DS_TEMPO,
                "gridPos": {"h": 13, "w": 24, "x": 0, "y": 1},
                "targets": [{"datasource": DS_TEMPO, "refId": "A", "queryType": "serviceMap"}],
                "fieldConfig": {"defaults": {}, "overrides": []},
            },
            _ts(
                102,
                "Log Error Rate",
                {"h": 6, "w": 24, "x": 0, "y": 14},
                [
                    _loki_target(
                        "A",
                        'sum by (service_name) (rate({k8s_cluster_name=~"$cluster",service_name=~"$service"} |= "ERROR" [5m]))',
                    )
                ],
                unit="ops",
                ds=DS_LOKI,
            ),
            {
                "id": 103,
                "type": "logs",
                "title": "Log Stream",
                "datasource": DS_LOKI,
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 20},
                "targets": [
                    _loki_target("A", '{k8s_cluster_name=~"$cluster",service_name=~"$service"}')
                ],
                "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
            },
            {
                "id": 104,
                "type": "table",
                "title": "Slow & Error Traces",
                "datasource": DS_TEMPO,
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": 20},
                "targets": [
                    {
                        "datasource": DS_TEMPO,
                        "refId": "A",
                        "queryType": "traceql",
                        "query": "{ duration > 500ms || status = error }",
                        "limit": 20,
                    }
                ],
                "fieldConfig": {"defaults": {"unit": "ms"}, "overrides": []},
            },
        ],
    )

    row2 = _row(
        200,
        "Infrastructure, OTel Pipeline & Database",
        1,
        [
            _ts(
                201,
                "Node CPU Utilization %",
                {"h": 7, "w": 12, "x": 0, "y": 2},
                [
                    _prom_target(
                        "A",
                        'avg by (k8s_cluster_name) (k8s_node_cpu_usage{k8s_cluster_name=~"$cluster"}) * 25',
                        legend="{{k8s_cluster_name}} CPU%",
                    )
                ],
                unit="percent",
            ),
            _ts(
                202,
                "Node Network I/O B/s",
                {"h": 7, "w": 12, "x": 12, "y": 2},
                [
                    _prom_target(
                        "A",
                        'sum by (k8s_cluster_name) (rate(system_network_io_bytes_total{k8s_cluster_name=~"$cluster"}[5m]))',
                        legend="{{k8s_cluster_name}} Net B/s",
                    )
                ],
                unit="Bps",
            ),
            _ts(
                203,
                "OTel Dropped & Refused",
                {"h": 7, "w": 12, "x": 0, "y": 9},
                [
                    _prom_target("A", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or vector(0)', legend="{{k8s_cluster_name}} failed spans"),
                    _prom_target("B", 'sum by (k8s_cluster_name) (rate(otelcol_processor_refused_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or vector(0)', legend="{{k8s_cluster_name}} refused spans"),
                ],
                unit="ops",
            ),
            _ts(
                204,
                "JVM Heap Usage",
                {"h": 7, "w": 12, "x": 12, "y": 9},
                [
                    _prom_target(
                        "A",
                        'sum by (service_name) (jvm_memory_used_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})',
                        legend="{{service_name}} used",
                    ),
                    _prom_target(
                        "B",
                        'sum by (service_name) (jvm_memory_limit_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})',
                        legend="{{service_name}} limit",
                    ),
                ],
                unit="bytes",
            ),
            _ts(
                205,
                "MySQL Ops & Locks",
                {"h": 7, "w": 24, "x": 0, "y": 16},
                [
                    _prom_target("A", 'sum by (operation) (rate(mysql_operations_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{operation}}"),
                    _prom_target("B", 'sum(rate(mysql_locks_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="locks/s"),
                ],
                unit="ops",
            ),
        ],
    )

    row3 = _row(
        250,
        "Pod Health, Spoke OOM & Storage",
        2,
        [
            _ts(
                251,
                "Pod Restarts (Hub)",
                {"h": 7, "w": 8, "x": 0, "y": 3},
                [
                    _prom_target(
                        "A",
                        'sum by (k8s_cluster_name, container) (increase(kube_pod_container_status_restarts_total{k8s_cluster_name=~"$cluster"}[15m]))',
                        legend="{{k8s_cluster_name}}/{{container}}",
                    )
                ],
                unit="short",
            ),
            {
                "id": 252,
                "type": "logs",
                "title": "Spoke OOM Events (F1)",
                "datasource": DS_LOKI,
                "gridPos": {"h": 7, "w": 8, "x": 8, "y": 3},
                "targets": [
                    _loki_target(
                        "A",
                        '{k8s_cluster_name=~"$cluster", service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"',
                    )
                ],
                "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
            },
            _ts(
                253,
                "Thanos Sidecar Upload Failures",
                {"h": 7, "w": 8, "x": 16, "y": 3},
                [
                    _prom_target(
                        "A",
                        'sum by (k8s_cluster_name) (rate(thanos_shipper_upload_failures_total{k8s_cluster_name=~"$cluster"}[5m]))',
                        legend="{{k8s_cluster_name}} upload failures",
                    )
                ],
                unit="ops",
            ),
        ],
    )

    return {
        "uid": "multicloud-observability-infra",
        "title": "02 - Observability & Infra Deep-Dive",
        "tags": ["multicloud", "observability", "infra", "otel", "mysql"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "templating": {"list": _cluster_service_vars()},
        "panels": [row1, row2, row3],
    }


def build_devsecops_governance() -> dict:
    """03 - DevSecOps & SOAR Governance (uid: multicloud-devsecops-governance)."""
    panels: list[dict] = [
        _stat(
            301,
            "SARIF Open Findings",
            {"h": 6, "w": 12, "x": 0, "y": 0},
            [
                _loki_target(
                    "A",
                    'count(sum by (tool_name, fingerprint) (count_over_time({job="cicd-security",branch="main"} | json [7d])))',
                )
            ],
            unit="short",
            thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 5}],
            time_from="7d",
            ds=DS_LOKI,
        ),
        _stat(
            302,
            "Spoke mTLS Cert Expiry",
            {"h": 6, "w": 12, "x": 12, "y": 0},
            [
                _prom_target(
                    "A",
                    '(certmanager_certificate_expiration_timestamp_seconds{name=~".*otel.*|.*spoke.*"} - time()) / 86400',
                    legend="{{name}}",
                    instant=True,
                )
            ],
            unit="d",
            thresholds=[{"color": "red", "value": None}, {"color": "yellow", "value": 7}, {"color": "green", "value": 15}],
        ),
        {
            "id": 303,
            "type": "table",
            "title": "SARIF Security Findings",
            "datasource": DS_LOKI,
            "timeFrom": "7d",
            "gridPos": {"h": 9, "w": 12, "x": 0, "y": 6},
            "targets": [
                _loki_target(
                    "A",
                    '{job="cicd-security",branch="main"} | json | line_format "{{.run_id}} | {{.tool_name}} | {{.severity}} | {{.rule_id}} | {{.file_path}}:{{.line}}"',
                )
            ],
            "fieldConfig": {"defaults": {}, "overrides": []},
        },
        {
            "id": 304,
            "type": "logs",
            "title": "Alert History (90d)",
            "datasource": DS_LOKI,
            "timeFrom": "28d",
            "gridPos": {"h": 9, "w": 12, "x": 12, "y": 6},
            "targets": [_loki_target("A", '{job="alertmanager-history"} | json')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        _row(
            350,
            "SOAR Operations & Client IP Visibility",
            15,
            [
                {
                    "id": 351,
                    "type": "logs",
                    "title": "Suspicious & Recent Client IPs (teastore-webui)",
                    "datasource": DS_LOKI,
                    "gridPos": {"h": 8, "w": 12, "x": 0, "y": 16},
                    "targets": [
                        _loki_target(
                            "A",
                            '{k8s_namespace_name="teastore", service_name="teastore-webui"} | json | client_ip != "" | status=~"401|403"',
                        ),
                        _loki_target(
                            "B",
                            '{k8s_namespace_name="teastore", service_name="teastore-webui"} | json | client_ip != ""',
                        ),
                    ],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                },
                {
                    "id": 352,
                    "type": "logs",
                    "title": "SOAR Remediation & Blocked IP Audit",
                    "datasource": DS_LOKI,
                    "gridPos": {"h": 8, "w": 12, "x": 12, "y": 16},
                    "targets": [_loki_target("A", '{job="soar-audit"} | json')],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                },
            ],
        ),
    ]

    return {
        "uid": "multicloud-devsecops-governance",
        "title": "03 - DevSecOps & SOAR Governance",
        "tags": ["multicloud", "devsecops", "sarif", "soar", "governance"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "5m",
        "time": {"from": "now-7d", "to": "now"},
        "templating": {"list": []},
        "panels": panels,
    }


def build_dashboards() -> dict[str, dict]:
    """Return mapping of filename -> dashboard JSON dictionary."""
    return {
        "01-command-center.json": build_command_center(),
        "02-observability-infra.json": build_observability_infra(),
        "03-devsecops-governance.json": build_devsecops_governance(),
    }


def _check_no_overlaps(panels: list[dict], context: str, errors: list[str]) -> None:
    boxes: list[tuple[str, int, int, int, int]] = []
    for p in panels:
        gp = p.get("gridPos") or {}
        x, y, w, h = gp.get("x", 0), gp.get("y", 0), gp.get("w", 0), gp.get("h", 0)
        title = p.get("title", f"id={p.get('id')}")
        for otitle, ox, oy, ow, oh in boxes:
            if x < ox + ow and x + w > ox and y < oy + oh and y + h > oy:
                errors.append(f"[{context}] Overlapping gridPos between '{title}' and '{otitle}'")
        boxes.append((title, x, y, w, h))


def validate_dashboards(dashboards: dict[str, dict]) -> list[str]:
    """Validate structural, UX, and bug-fix invariants across all 3 dashboards."""
    errors: list[str] = []
    expected = {
        "01-command-center.json": ("multicloud-command-center", "01 - Executive & SLO Command Center"),
        "02-observability-infra.json": ("multicloud-observability-infra", "02 - Observability & Infra Deep-Dive"),
        "03-devsecops-governance.json": ("multicloud-devsecops-governance", "03 - DevSecOps & SOAR Governance"),
    }
    if set(dashboards.keys()) != set(expected.keys()):
        errors.append(f"Expected dashboards {sorted(expected.keys())}, got {sorted(dashboards.keys())}")
        return errors

    for fname, (uid, title) in expected.items():
        dash = dashboards[fname]
        if dash.get("uid") != uid:
            errors.append(f"[{fname}] uid must be '{uid}'")
        if dash.get("title") != title:
            errors.append(f"[{fname}] title must be '{title}'")
        if dash.get("schemaVersion") != 39:
            errors.append(f"[{fname}] schemaVersion must be 39")

        top_panels = dash.get("panels", [])
        _check_no_overlaps(top_panels, fname, errors)

        seen_ids: set[int] = set()
        all_panels: list[dict] = []
        for p in top_panels:
            pid = p.get("id")
            if pid in seen_ids:
                errors.append(f"[{fname}] Duplicate panel.id {pid}")
            seen_ids.add(pid)
            if p.get("type") == "row":
                row_panels = p.get("panels", [])
                _check_no_overlaps(row_panels, f"{fname}:{p.get('title')}", errors)
                for rp in row_panels:
                    rpid = rp.get("id")
                    if rpid in seen_ids:
                        errors.append(f"[{fname}] Duplicate panel.id {rpid}")
                    seen_ids.add(rpid)
                all_panels.extend(row_panels)
            else:
                all_panels.append(p)

        all_exprs = " ".join(
            str(t.get("expr") or t.get("query") or "")
            for p in all_panels
            for t in (p.get("targets") or [])
        )
        for v in dash.get("templating", {}).get("list", []):
            vname = v.get("name", "")
            if vname == "cluster" and "traces_spanmetrics_calls_total" in json.dumps(v.get("query", "")):
                errors.append(f"[{fname}] $cluster must not depend on traces_spanmetrics_calls_total")
            if f"${vname}" not in all_exprs:
                errors.append(f"[{fname}] Dead templating variable '${vname}' is not used in any panel query")

        for p in all_panels:
            if p.get("type") == "piechart":
                errors.append(f"[{fname}] Pie chart forbidden (panel '{p.get('title')}')")
            if p.get("title") in {"Certs & Firing", "Host CPU & Disk"}:
                errors.append(f"[{fname}] Deprecated misleading panel title '{p.get('title')}'")
            if p.get("type") == "timeseries":
                interp = p.get("fieldConfig", {}).get("defaults", {}).get("custom", {}).get("lineInterpolation")
                if interp != "linear":
                    errors.append(f"[{fname}] Time series '{p.get('title')}' must use lineInterpolation='linear'")

    d1_blob = json.dumps(dashboards["01-command-center.json"])
    for tok in (
        "http_server_active_requests",
        "Critical Firing Alerts",
        'k8s_cluster_name=~\\"$cluster|^$\\"',
        "(1 - 0.995)",
        "(1 - 0.95)",
    ):
        if tok not in d1_blob:
            errors.append(f"[01-command-center.json] Missing required token: {tok}")

    d2 = dashboards["02-observability-infra.json"]
    collapsed_rows = [p for p in d2.get("panels", []) if p.get("type") == "row" and p.get("collapsed") is True]
    if len(collapsed_rows) != 3:
        errors.append(f"[02-observability-infra.json] Expected 3 collapsed rows, found {len(collapsed_rows)}")
    d2_blob = json.dumps(d2)
    for tok in (
        "{ duration > 500ms || status = error }",
        "Node CPU Utilization %",
        "Node Network I/O B/s",
        "jvm_memory_limit_bytes",
        "kube_pod_container_status_restarts_total",
        "thanos_shipper_upload_failures_total",
    ):
        if tok not in d2_blob:
            errors.append(f"[02-observability-infra.json] Missing required token: {tok}")

    d3 = dashboards["03-devsecops-governance.json"]
    d3_collapsed = [p for p in d3.get("panels", []) if p.get("type") == "row" and p.get("collapsed") is True]
    if len(d3_collapsed) != 1 or d3_collapsed[0].get("id") != 350:
        errors.append("[03-devsecops-governance.json] Expected collapsed row 350 for SOAR Operations & Client IP Visibility")
    d3_blob = json.dumps(d3)
    for tok in ("sum by (tool_name, fingerprint)", "alertmanager-history", "certmanager_certificate_expiration_timestamp_seconds", "soar-audit"):
        if tok not in d3_blob:
            errors.append(f"[03-devsecops-governance.json] Missing required token: {tok}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or verify the 3 role-based Grafana dashboards")
    parser.add_argument("--check", action="store_true", help="Verify committed JSON files match generator and invariants")
    args = parser.parse_args()

    dashboards = build_dashboards()
    errs = validate_dashboards(dashboards)
    if errs:
        for e in errs:
            print(f"[ERROR] {e}", file=sys.stderr)
        return 1

    if args.check:
        for fname, dash in dashboards.items():
            path = DASHBOARD_DIR / fname
            if not path.is_file():
                print(f"[ERROR] Missing {path}", file=sys.stderr)
                return 1
            rendered = json.dumps(dash, indent=2, ensure_ascii=False) + "\n"
            if path.read_text(encoding="utf-8") != rendered:
                print(f"[ERROR] {path} is out of date. Re-run generate_command_center_dashboard.py.", file=sys.stderr)
                return 1
        print(f"[OK] Verified {len(dashboards)} dashboards (0 smooth, 0 piechart, 0 dead vars, 0 overlaps).")
        return 0

    DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)
    for fname, dash in dashboards.items():
        rendered = json.dumps(dash, indent=2, ensure_ascii=False) + "\n"
        path = DASHBOARD_DIR / fname
        path.write_text(rendered, encoding="utf-8")
        print(f"[OK] Generated {path} ({len(rendered.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
