#!/usr/bin/env python3
"""Deterministic generator and validator for the 6 role-based Grafana dashboards (D01-D06).

Dashboards:
  1. 01-command-center.json           (uid: multicloud-command-center)
  2. 02-observability-infra.json      (uid: multicloud-observability-infra)
  3. 03-devsecops-governance.json     (uid: multicloud-devsecops-governance)
  4. 04-app-performance.json          (uid: multicloud-app-performance)
  5. 05-pipeline-storage.json         (uid: multicloud-pipeline-storage)
  6. 06-incident-investigation.json   (uid: multicloud-incident-investigation)

Usage:
  python infra/scripts/generate_command_center_dashboard.py
  python infra/scripts/generate_command_center_dashboard.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_DIR = REPO_ROOT / "deploy/platform/observability/grafana/dashboards"

PROM_DS = {"type": "prometheus", "uid": "prometheus"}
LOKI_DS = {"type": "loki", "uid": "loki"}
TEMPO_DS = {"type": "tempo", "uid": "tempo"}


def _dashboard_links() -> list[dict]:
    items = [
        ("D01 Executive & SLO", "/d/multicloud-command-center/01-executive-and-slo-command-center"),
        ("D02 Infra & K8s", "/d/multicloud-observability-infra/02-observability-and-infra-deep-dive"),
        ("D03 DevSecOps & SOAR", "/d/multicloud-devsecops-governance/03-devsecops-and-soar-governance"),
        ("D04 App Perf & Traces", "/d/multicloud-app-performance/04-app-performance-and-tracing"),
        ("D05 Pipeline & Storage", "/d/multicloud-pipeline-storage/05-pipeline-and-storage"),
        ("D06 Incident Investigation", "/d/multicloud-incident-investigation/06-incident-investigation"),
    ]
    return [
        {
            "title": title,
            "type": "link",
            "url": url,
            "keepTime": True,
            "includeVars": True,
            "targetBlank": False,
        }
        for title, url in items
    ]


def _prom_target(ref_id: str, expr: str, *, legend: str = "", instant: bool = False, fmt: str = "time_series") -> dict:
    return {
        "refId": ref_id,
        "datasource": PROM_DS,
        "expr": expr,
        "legendFormat": legend,
        "instant": instant,
        "format": fmt,
    }


def _loki_target(ref_id: str, expr: str) -> dict:
    return {"refId": ref_id, "datasource": LOKI_DS, "expr": expr, "queryType": "range"}


def _tempo_traceql_target(ref_id: str, query: str, limit: int = 20) -> dict:
    return {"refId": ref_id, "datasource": TEMPO_DS, "queryType": "traceql", "query": query, "limit": limit}


def _cpu_pct_expr(cluster_filter: str = "$cluster", node_filter: str | None = None) -> str:
    """3-cluster Node CPU % from hostmetrics system_cpu_time_seconds_total (zero core hardcoding)."""
    nf = f',host_name=~"{node_filter}"' if node_filter else ""
    return (
        f'100 * (1 - (sum by (k8s_cluster_name) (rate(system_cpu_time_seconds_total{{k8s_cluster_name=~"{cluster_filter}"{nf},state="idle"}}[5m])) '
        f'/ clamp_min(sum by (k8s_cluster_name) (rate(system_cpu_time_seconds_total{{k8s_cluster_name=~"{cluster_filter}"{nf}}}[5m])), 1e-6)))'
    )


def _mem_pct_expr(cluster_filter: str = "$cluster", node_filter: str | None = None) -> str:
    """3-cluster Node Memory % from hostmetrics system_memory_usage_bytes."""
    nf = f',host_name=~"{node_filter}"' if node_filter else ""
    return (
        f'100 * sum by (k8s_cluster_name) (system_memory_usage_bytes{{k8s_cluster_name=~"{cluster_filter}"{nf},state="used"}}) '
        f'/ clamp_min(sum by (k8s_cluster_name) (system_memory_usage_bytes{{k8s_cluster_name=~"{cluster_filter}"{nf}}}), 1)'
    )


def _disk_pct_expr(cluster_filter: str = "$cluster", node_filter: str | None = None) -> str:
    """3-cluster Node Disk % using Hub node_filesystem_* (/var/lib/kubelet) or Spoke k8s_node_filesystem_*."""
    return (
        f'(100 * sum by (k8s_cluster_name) (node_filesystem_size_bytes{{k8s_cluster_name=~"{cluster_filter}",mountpoint="/var/lib/kubelet"}} - node_filesystem_avail_bytes{{k8s_cluster_name=~"{cluster_filter}",mountpoint="/var/lib/kubelet"}}) '
        f'/ clamp_min(sum by (k8s_cluster_name) (node_filesystem_size_bytes{{k8s_cluster_name=~"{cluster_filter}",mountpoint="/var/lib/kubelet"}}), 1)) '
        f'or '
        f'(100 * sum by (k8s_cluster_name) (k8s_node_filesystem_usage_bytes{{k8s_cluster_name=~"{cluster_filter}"}}) '
        f'/ clamp_min(sum by (k8s_cluster_name) (k8s_node_filesystem_capacity_bytes{{k8s_cluster_name=~"{cluster_filter}"}}), 1))'
    )


def _safe_zero_gate(expr: str, up_job_regex: str = ".*prometheus.*") -> str:
    """Wrap zero-fill with a scalar/single-vector health gate to avoid many-to-many matching."""
    return f'{expr} or (vector(0) and on() (count(up{{job=~"{up_job_regex}"}} == 1) > 0))'


def _link(title: str, url: str, *, include_vars: bool = False) -> dict:
    return {"title": title, "url": url, "keepTime": True, "includeVars": include_vars, "targetBlank": False}


def _tempo_explore_override() -> list[dict]:
    return [
        {
            "matcher": {"id": "byName", "options": "traceID"},
            "properties": [
                {
                    "id": "links",
                    "value": [
                        {
                            "title": "Open in Tempo Explore",
                            "url": "/explore?left=%7B%22datasource%22%3A%22tempo%22%2C%22queries%22%3A%5B%7B%22query%22%3A%22${__data.fields.traceID}%22%2C%22queryType%22%3A%22traceql%22%7D%5D%7D",
                            "targetBlank": False,
                        }
                    ],
                }
            ],
        }
    ]


def _trace_id_var() -> dict:
    return {
        "name": "trace_id",
        "label": "Trace ID",
        "type": "textbox",
        "query": "",
        "current": {"text": "", "value": ""},
        "options": [{"selected": True, "text": "", "value": ""}],
    }


def _severity_var() -> dict:
    return {
        "name": "severity",
        "label": "Severity",
        "type": "custom",
        "query": "critical,high,medium,low,warning,error",
        "options": [
            {"selected": True, "text": "All", "value": "$__all"},
            {"selected": False, "text": "critical", "value": "critical"},
            {"selected": False, "text": "high", "value": "high"},
            {"selected": False, "text": "medium", "value": "medium"},
            {"selected": False, "text": "low", "value": "low"},
            {"selected": False, "text": "warning", "value": "warning"},
            {"selected": False, "text": "error", "value": "error"},
        ],
        "includeAll": True,
        "multi": True,
        "current": {"text": "All", "value": "$__all"},
    }


def _node_var() -> dict:
    return {
        "name": "node",
        "label": "Node",
        "type": "query",
        "datasource": PROM_DS,
        "query": {
            "query": 'label_values(system_cpu_time_seconds_total{k8s_cluster_name=~"$cluster"}, host_name)',
            "refId": "StandardVariableQuery",
        },
        "includeAll": True,
        "allValue": ".*",
        "multi": True,
        "current": {"text": "All", "value": "$__all"},
        "refresh": 2,
    }


def _hub_oom_table(pid: int, grid: dict, *, ns_filter: str = ".*", pod_filter: str = ".*") -> dict:
    return {
        "id": pid,
        "title": "Hub OOM Events (KSM)",
        "type": "table",
        "datasource": PROM_DS,
        "gridPos": grid,
        "description": "Hub-only OOMKilled status from kube-state-metrics (+0 MiB RAM).",
        "targets": [
            _prom_target(
                "A",
                f'kube_pod_container_status_last_terminated_reason{{reason="OOMKilled",k8s_cluster_name="hub-k3d",namespace=~"{ns_filter}",pod=~"{pod_filter}"}} == 1',
                instant=True,
                fmt="table",
            )
        ],
        "fieldConfig": {"defaults": {"noValue": "0 OOMKilled (if KSM up)"}, "overrides": []},
        "transformations": [
            {
                "id": "organize",
                "options": {
                    "includeByName": {
                        "k8s_cluster_name": True,
                        "namespace": True,
                        "pod": True,
                        "container": True,
                    }
                },
            }
        ],
    }


def _stat_panel(
    pid: int,
    title: str,
    expr: str,
    grid: dict,
    *,
    ds: dict = PROM_DS,
    unit: str = "short",
    steps: list[dict] | None = None,
    time_from: str | None = None,
    is_loki: bool = False,
    description: str | None = None,
) -> dict:
    target = _loki_target("A", expr) if is_loki else _prom_target("A", expr, instant=True)
    if is_loki:
        target["instant"] = True
        target["queryType"] = "instant"
    panel: dict = {
        "id": pid,
        "title": title,
        "type": "stat",
        "datasource": ds,
        "gridPos": grid,
        "targets": [target],
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "thresholds": {"mode": "absolute", "steps": steps or [{"color": "green", "value": None}]},
            },
            "overrides": [],
        },
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value"},
    }
    if time_from:
        panel["timeFrom"] = time_from
    if description:
        panel["description"] = description
    return panel


def _ts_panel(
    pid: int,
    title: str,
    targets: list[dict],
    grid: dict,
    *,
    ds: dict = PROM_DS,
    unit: str = "short",
    time_from: str | None = None,
    fill_opacity: int = 8,
    min_val: float | None = 0,
    overrides: list[dict] | None = None,
    description: str | None = None,
) -> dict:
    defaults: dict = {
        "unit": unit,
        "custom": {
            "drawStyle": "line",
            "lineInterpolation": "linear",
            "lineWidth": 2,
            "fillOpacity": fill_opacity,
            "showPoints": "never",
            "spanNulls": False,
        },
    }
    if min_val is not None:
        defaults["min"] = min_val
    panel: dict = {
        "id": pid,
        "title": title,
        "type": "timeseries",
        "datasource": ds,
        "gridPos": grid,
        "targets": targets,
        "fieldConfig": {"defaults": defaults, "overrides": overrides or []},
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom"},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    }
    if time_from:
        panel["timeFrom"] = time_from
    if description:
        panel["description"] = description
    return panel


def _row(pid: int, title: str, y: int, panels: list[dict], *, collapsed: bool = False) -> dict:
    return {
        "id": pid,
        "title": title,
        "type": "row",
        "collapsed": collapsed,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "panels": panels,
    }


def _cluster_var() -> dict:
    return {
        "name": "cluster",
        "label": "Cluster",
        "type": "custom",
        "query": "aws-k3d,azure-k3d,hub-k3d",
        "options": [
            {"selected": True, "text": "All", "value": "$__all"},
            {"selected": False, "text": "aws-k3d", "value": "aws-k3d"},
            {"selected": False, "text": "azure-k3d", "value": "azure-k3d"},
            {"selected": False, "text": "hub-k3d", "value": "hub-k3d"},
        ],
        "includeAll": True,
        "multi": True,
        "current": {"text": "All", "value": "$__all"},
    }


def _service_var() -> dict:
    return {
        "name": "service",
        "label": "Service",
        "type": "query",
        "datasource": PROM_DS,
        "query": {
            "query": 'label_values(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster"}, service_name)',
            "refId": "StandardVariableQuery",
        },
        "includeAll": True,
        "multi": True,
        "current": {"text": "All", "value": "$__all"},
        "refresh": 2,
    }


def _namespace_var() -> dict:
    return {
        "name": "namespace",
        "label": "Namespace",
        "type": "query",
        "datasource": PROM_DS,
        "query": {
            "query": 'query_result(count by (ns) (label_replace(kube_pod_info{k8s_cluster_name=~"$cluster"}, "ns", "$1", "namespace", "(.*)") or label_replace(k8s_pod_phase{k8s_cluster_name=~"$cluster"}, "ns", "$1", "k8s_namespace_name", "(.*)")))',
            "refId": "StandardVariableQuery",
        },
        "regex": '/ns="([^"]+)"/',
        "includeAll": True,
        "allValue": ".*",
        "multi": True,
        "current": {"text": "All", "value": "$__all"},
        "refresh": 2,
    }


def _pod_var() -> dict:
    return {
        "name": "pod",
        "label": "Pod",
        "type": "query",
        "datasource": PROM_DS,
        "query": {
            "query": 'query_result(count by (p) (label_replace(kube_pod_info{k8s_cluster_name=~"$cluster",namespace=~"$namespace"}, "p", "$1", "pod", "(.*)") or label_replace(k8s_pod_phase{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace"}, "p", "$1", "k8s_pod_name", "(.*)")))',
            "refId": "StandardVariableQuery",
        },
        "regex": '/p="([^"]+)"/',
        "includeAll": True,
        "allValue": ".*",
        "multi": False,
        "current": {"text": "All", "value": "$__all"},
        "refresh": 2,
    }


def build_command_center() -> dict:
    """D01 - Executive & SLO Command Center."""
    panels = [
        {
            **_stat_panel(
                1,
                "Clusters Reporting (All 3)",
                _safe_zero_gate(
                    'count(count by (k8s_cluster_name) (kube_node_status_condition{k8s_cluster_name=~"aws-k3d|azure-k3d|hub-k3d",condition="Ready",status="true"} == 1) or count by (k8s_cluster_name) (k8s_node_condition_ready{k8s_cluster_name=~"aws-k3d|azure-k3d|hub-k3d"} == 1))'
                ),
                {"h": 4, "w": 5, "x": 0, "y": 0},
                steps=[{"color": "red", "value": None}, {"color": "green", "value": 3}],
                description="Counts Ready clusters across fixed expected list (aws-k3d, azure-k3d, hub-k3d). Ignores $cluster; red below 3.",
            ),
            "links": [_link("Drilldown to D02 Infra", "/d/multicloud-observability-infra/02-observability-and-infra-deep-dive")],
        },
        _stat_panel(
            3,
            "Error Ratio (%)",
            '100 * (sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m])) or 0 * sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))) / clamp_min(sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])), 1e-6)',
            {"h": 4, "w": 5, "x": 5, "y": 0},
            unit="percent",
            steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 0.5}, {"color": "red", "value": 1}],
        ),
        _stat_panel(
            4,
            "P95 Latency (ms)",
            'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))',
            {"h": 4, "w": 4, "x": 10, "y": 0},
            unit="ms",
            steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 350}, {"color": "red", "value": 500}],
        ),
        _stat_panel(
            5,
            "Request Rate (req/s)",
            'sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))',
            {"h": 4, "w": 5, "x": 14, "y": 0},
            unit="reqps",
            steps=[{"color": "green", "value": None}],
            description="Fleet server request rate from Edge spanmetrics (100% valid spans before tail sampling).",
        ),
        {
            **_stat_panel(
                7,
                "Critical Firing Alerts",
                _safe_zero_gate('count(ALERTS{alertstate="firing",severity="critical",k8s_cluster_name=~"$cluster|^$"})'),
                {"h": 4, "w": 5, "x": 19, "y": 0},
                unit="short",
                steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
                description="Safe zero-fill gated by Prometheus target health (up == 1). Displays No telemetry if scrape is down.",
            ),
            "links": [_link("Investigate in D06", "/d/multicloud-incident-investigation/06-incident-investigation", include_vars=True)],
        },
        {
            "id": 2,
            "title": "Error Budget — AWS WebUI (28d*)",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 10, "w": 6, "x": 0, "y": 4},
            "timeFrom": "28d",
            "description": "Remaining Availability error budget for AWS WebUI (obj 99.5%). Note: 28d SLO window evaluated on local Prometheus (24h local TSDB retention).",
            "targets": [
                _prom_target("A", '100 * (1 - ((1 - pyrra_availability{slo="teastore-webui-availability"}) / clamp_min(1 - pyrra_objective{slo="teastore-webui-availability"}, 1e-6)))', legend="", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "noValue": "No telemetry",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "yellow", "value": 25}, {"color": "green", "value": 50}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value", "graphMode": "none", "textMode": "value", "justifyMode": "center"},
        },
        {
            "id": 14,
            "title": "Error Budget — Azure Persistence (28d*)",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 10, "w": 6, "x": 6, "y": 4},
            "timeFrom": "28d",
            "description": "Remaining Availability error budget for Azure Persistence (obj 99.5%). Note: 28d SLO window evaluated on local Prometheus (24h local TSDB retention).",
            "targets": [
                _prom_target("A", '100 * (1 - ((1 - pyrra_availability{slo="teastore-persistence-azure-availability"}) / clamp_min(1 - pyrra_objective{slo="teastore-persistence-azure-availability"}, 1e-6)))', legend="", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "noValue": "No telemetry",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "yellow", "value": 25}, {"color": "green", "value": 50}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value", "graphMode": "none", "textMode": "value", "justifyMode": "center"},
        },
        {
            "id": 13,
            "title": "SLI — AWS WebUI (obj 99.5%)",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 10, "w": 6, "x": 12, "y": 4},
            "description": "Actual Pyrra Availability SLI % for AWS WebUI (SLO objective 99.5%; 24h local TSDB retention).",
            "targets": [
                _prom_target("A", '100 * pyrra_availability{slo="teastore-webui-availability"}', legend="", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "noValue": "No telemetry",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "yellow", "value": 99.0}, {"color": "green", "value": 99.5}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value", "graphMode": "none", "textMode": "value", "justifyMode": "center"},
        },
        {
            "id": 15,
            "title": "SLI — Azure Persistence (obj 99.5%)",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 10, "w": 6, "x": 18, "y": 4},
            "description": "Actual Pyrra Availability SLI % for Azure Persistence (SLO objective 99.5%; 24h local TSDB retention).",
            "targets": [
                _prom_target("A", '100 * pyrra_availability{slo="teastore-persistence-azure-availability"}', legend="", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "noValue": "No telemetry",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "yellow", "value": 99.0}, {"color": "green", "value": 99.5}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value", "graphMode": "none", "textMode": "value", "justifyMode": "center"},
        },
        {
            **_ts_panel(
                8,
                "Traffic & Errors (All Clusters)",
                [
                    _prom_target(
                        "A",
                        'sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))',
                        legend="{{k8s_cluster_name}} / {{service_name}}",
                    ),
                    _prom_target(
                        "B",
                        'sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m]))',
                        legend="{{k8s_cluster_name}} / {{service_name}} error",
                    ),
                ],
                {"h": 8, "w": 12, "x": 0, "y": 14},
                unit="reqps",
            ),
            "links": [_link("Drilldown to D04 App Perf", "/d/multicloud-app-performance/04-app-performance-and-tracing", include_vars=True)],
        },
        _ts_panel(
            9,
            "Latency P50/P95/P99",
            [
                _prom_target("A", 'histogram_quantile(0.50, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P50"),
                _prom_target("B", 'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P95"),
                _prom_target("C", 'histogram_quantile(0.99, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P99"),
            ],
            {"h": 8, "w": 12, "x": 12, "y": 14},
            unit="ms",
        ),
        {
            "id": 11,
            "title": "CPU & RAM Capacity (AWS / Azure / Hub)",
            "type": "bargauge",
            "datasource": PROM_DS,
            "gridPos": {"h": 8, "w": 8, "x": 0, "y": 22},
            "description": "3-cluster parity using hostmetrics (system_cpu_time_seconds_total & system_memory_usage_bytes). Zero hardcoded core count.",
            "targets": [
                _prom_target("A", _cpu_pct_expr("$cluster"), legend="{{k8s_cluster_name}} CPU %", instant=True),
                _prom_target("B", _mem_pct_expr("$cluster"), legend="{{k8s_cluster_name}} RAM %", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "percent",
                    "min": 0,
                    "max": 100,
                    "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 75}, {"color": "red", "value": 90}]},
                },
                "overrides": [],
            },
            "options": {"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": {"calcs": ["lastNotNull"]}},
        },
        _ts_panel(
            10,
            "Pyrra SLO Burn Rate (All Clusters)",
            [
                _prom_target("A", 'traces_spanmetrics_calls:burnrate5m{slo="teastore-webui-availability"} / on(slo) group_left clamp_min(1 - pyrra_objective{slo="teastore-webui-availability"}, 1e-6)', legend="webui avail 5m"),
                _prom_target("B", 'traces_spanmetrics_calls:burnrate1h{slo="teastore-webui-availability"} / on(slo) group_left clamp_min(1 - pyrra_objective{slo="teastore-webui-availability"}, 1e-6)', legend="webui avail 1h"),
                _prom_target("C", '(pyrra_errors:rate5m{slo="teastore-webui-latency"} / clamp_min(pyrra_requests:rate5m{slo="teastore-webui-latency"}, 1e-6)) / clamp_min(1 - pyrra_objective{slo="teastore-webui-latency"}, 1e-6)', legend="webui latency 5m"),
                _prom_target("D", 'traces_spanmetrics_calls:burnrate5m{slo="teastore-persistence-azure-availability"} / on(slo) group_left clamp_min(1 - pyrra_objective{slo="teastore-persistence-azure-availability"}, 1e-6)', legend="azure avail 5m"),
                _prom_target("E", '(pyrra_errors:rate5m{slo="teastore-persistence-azure-latency"} / clamp_min(pyrra_requests:rate5m{slo="teastore-persistence-azure-latency"}, 1e-6)) / clamp_min(1 - pyrra_objective{slo="teastore-persistence-azure-latency"}, 1e-6)', legend="azure latency 5m"),
            ],
            {"h": 8, "w": 8, "x": 8, "y": 22},
            unit="short",
            description="Note: Pyrra PrometheusRules are evaluated by local Prometheus (24h local TSDB retention). Until Thanos Ruler or longer retention is enabled, 28d burn rate reflects <=24h of local TSDB history.",
        ),
        {
            "id": 12,
            "title": "Active Firing Alerts",
            "type": "table",
            "datasource": PROM_DS,
            "gridPos": {"h": 8, "w": 8, "x": 16, "y": 22},
            "targets": [_prom_target("A", 'ALERTS{alertstate="firing",k8s_cluster_name=~"$cluster|^$"}', instant=True, fmt="table")],
            "fieldConfig": {"defaults": {"noValue": "0 firing alerts (check Prometheus up)"}, "overrides": []},
            "links": [_link("Investigate in D06", "/d/multicloud-incident-investigation/06-incident-investigation")],
            "transformations": [
                {
                    "id": "organize",
                    "options": {
                        "includeByName": {
                            "alertname": True,
                            "severity": True,
                            "k8s_cluster_name": True,
                            "service_name": True,
                            "namespace": True,
                        }
                    },
                }
            ],
        },
        _row(
            20,
            "Platform & Metadata Coverage (Tier 1)",
            30,
            [
                {
                    "id": 21,
                    "title": "Monitoring & Hub Pipeline Coverage",
                    "type": "table",
                    "datasource": PROM_DS,
                    "gridPos": {"h": 7, "w": 12, "x": 0, "y": 31},
                    "description": "Live up status for core Hub & Spoke telemetry targets.",
                    "targets": [
                        _prom_target("A", 'up{job=~".*(otel-collector|prometheus|thanos|loki|tempo|minio|grafana|pyrra|alertmanager|robusta|cert-manager).*"}', instant=True, fmt="table")
                    ],
                    "transformations": [
                        {"id": "organize", "options": {"includeByName": {"k8s_cluster_name": True, "job": True, "instance": True, "Value": True}}}
                    ],
                },
                {
                    "id": 22,
                    "title": "Cloud & Metadata Coverage (Tier 1)",
                    "type": "table",
                    "datasource": PROM_DS,
                    "gridPos": {"h": 7, "w": 12, "x": 12, "y": 31},
                    "description": "Tier-1 identity fields observed on k3d. Cloud metadata values on local k3d are lab_configured; Tier-2 VPC/IAM prefix conflict deferred to follow-up.",
                    "targets": [
                        _prom_target(
                            "A",
                            'count by (k8s_cluster_name, cloud_provider, deployment_environment_name) (system_cpu_time_seconds_total{k8s_cluster_name=~"$cluster"})',
                            instant=True,
                            fmt="table",
                        )
                    ],
                    "transformations": [
                        {"id": "organize", "options": {"includeByName": {"k8s_cluster_name": True, "cloud_provider": True, "deployment_environment_name": True, "Value": True}}}
                    ],
                },
            ],
            collapsed=True,
        ),
    ]

    return {
        "uid": "multicloud-command-center",
        "title": "01 - Executive & SLO Command Center",
        "tags": ["multicloud", "executive", "slo", "command-center"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 5,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _service_var()]},
        "panels": panels,
    }


def build_observability_infra() -> dict:
    """D02 - Infrastructure & Kubernetes Deep-Dive."""
    panels = [
        _row(100, "Node & Infrastructure Health", 0, [], collapsed=False),
        _ts_panel(
            101,
            "Node CPU Utilization (%)",
            [_prom_target("A", _cpu_pct_expr("$cluster", node_filter="$node|^$"), legend="{{k8s_cluster_name}}")],
            {"h": 7, "w": 8, "x": 0, "y": 1},
            unit="percent",
            description="3-cluster parity using hostmetrics system_cpu_time_seconds_total (zero core hardcoding).",
        ),
        _ts_panel(
            104,
            "Node Memory Used vs Capacity",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (system_memory_usage_bytes{k8s_cluster_name=~"$cluster",host_name=~"$node|^$",state="used"})', legend="{{k8s_cluster_name}} used"),
                _prom_target("B", 'sum by (k8s_cluster_name) (system_memory_usage_bytes{k8s_cluster_name=~"$cluster",host_name=~"$node|^$"})', legend="{{k8s_cluster_name}} total"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 1},
            unit="bytes",
        ),
        _ts_panel(
            102,
            "Node Network I/O (RX/TX)",
            [_prom_target("A", 'sum by (k8s_cluster_name, direction) (rate(system_network_io_bytes_total{k8s_cluster_name=~"$cluster",host_name=~"$node|^$"}[5m]))', legend="{{k8s_cluster_name}} {{direction}}")],
            {"h": 7, "w": 8, "x": 16, "y": 1},
            unit="Bps",
        ),
        _ts_panel(
            103,
            "Node Conditions (Hub + Spokes)",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (kube_node_status_condition{k8s_cluster_name=~"$cluster",condition="Ready",status="true"}) or sum by (k8s_cluster_name) (k8s_node_condition_ready{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} ready"),
                _prom_target("B", 'sum by (k8s_cluster_name) (kube_node_status_condition{k8s_cluster_name=~"$cluster",condition="MemoryPressure",status="true"}) or sum by (k8s_cluster_name) (k8s_node_condition_memory_pressure{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} mem_pressure"),
                _prom_target("C", 'sum by (k8s_cluster_name) (kube_node_status_condition{k8s_cluster_name=~"$cluster",condition="DiskPressure",status="true"}) or sum by (k8s_cluster_name) (k8s_node_condition_disk_pressure{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} disk_pressure"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 8},
            unit="short",
        ),
        _ts_panel(
            105,
            "Node Disk & Filesystem Usage (%)",
            [_prom_target("A", _disk_pct_expr("$cluster", node_filter="$node|^$"), legend="{{k8s_cluster_name}} root disk %")],
            {"h": 7, "w": 8, "x": 8, "y": 8},
            unit="percent",
            description="Root mountpoint (/) only on both numerator and denominator to avoid k3d bind-mount double counting.",
        ),
        _ts_panel(
            202,
            "Kubernetes Pod Phases (Hub + Spokes)",
            [
                _prom_target("A", 'count by (k8s_cluster_name) (kube_pod_status_phase{k8s_cluster_name=~"$cluster",phase="Running"} == 1) or count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 2)', legend="{{k8s_cluster_name}} running"),
                _prom_target("B", 'count by (k8s_cluster_name) (kube_pod_status_phase{k8s_cluster_name=~"$cluster",phase="Pending"} == 1) or count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 1)', legend="{{k8s_cluster_name}} pending"),
                _prom_target("C", 'count by (k8s_cluster_name) (kube_pod_status_phase{k8s_cluster_name=~"$cluster",phase="Succeeded"} == 1) or count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 3)', legend="{{k8s_cluster_name}} succeeded"),
                _prom_target("D", 'count by (k8s_cluster_name) (kube_pod_status_phase{k8s_cluster_name=~"$cluster",phase="Failed"} == 1) or count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 4)', legend="{{k8s_cluster_name}} failed"),
                _prom_target("E", 'count by (k8s_cluster_name) (kube_pod_status_phase{k8s_cluster_name=~"$cluster",phase="Unknown"} == 1) or count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 5)', legend="{{k8s_cluster_name}} unknown"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 8},
            unit="short",
        ),
        _row(200, "Kubernetes Workloads, JVM & MySQL", 15, [], collapsed=False),
        {
            "id": 207,
            "title": "Top Pod CPU & Memory Consumers",
            "type": "table",
            "datasource": PROM_DS,
            "gridPos": {"h": 8, "w": 12, "x": 0, "y": 16},
            "description": "Top-10 pods across Hub (cAdvisor) and Spokes (kubeletstats) with unified namespace/pod labels.",
            "links": [_link("Investigate Pod in D06", "/d/multicloud-incident-investigation/06-incident-investigation")],
            "targets": [
                _prom_target(
                    "A",
                    'topk(10, sum by (k8s_cluster_name, namespace, pod) (rate(container_cpu_usage_seconds_total{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod",container!=""}[5m])) or sum by (k8s_cluster_name, namespace, pod) (label_replace(label_replace(k8s_pod_cpu_usage{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}, "namespace", "$1", "k8s_namespace_name", "(.*)"), "pod", "$1", "k8s_pod_name", "(.*)")))',
                    instant=True,
                    fmt="table",
                ),
                _prom_target(
                    "B",
                    'topk(10, sum by (k8s_cluster_name, namespace, pod) (container_memory_working_set_bytes{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod",container!=""}) or sum by (k8s_cluster_name, namespace, pod) (label_replace(label_replace(k8s_pod_memory_working_set_bytes{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}, "namespace", "$1", "k8s_namespace_name", "(.*)"), "pod", "$1", "k8s_pod_name", "(.*)")))',
                    instant=True,
                    fmt="table",
                ),
            ],
            "fieldConfig": {
                "defaults": {},
                "overrides": [
                    {"matcher": {"id": "byName", "options": "CPU (cores)"}, "properties": [{"id": "decimals", "value": 3}]},
                    {"matcher": {"id": "byName", "options": "Memory (bytes)"}, "properties": [{"id": "unit", "value": "bytes"}]},
                ],
            },
            "transformations": [
                {"id": "merge", "options": {}},
                {"id": "organize", "options": {"includeByName": {"k8s_cluster_name": True, "namespace": True, "pod": True, "Value #A": True, "Value #B": True}, "renameByName": {"Value #A": "CPU (cores)", "Value #B": "Memory (bytes)"}}},
            ],
        },
        _ts_panel(
            201,
            "Pod Restarts (Hub + Spokes)",
            [
                _prom_target("A", 'sum by (k8s_cluster_name, pod, container) (increase(kube_pod_container_status_restarts_total{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod"}[15m]))', legend="{{k8s_cluster_name}} {{pod}}/{{container}}"),
                _prom_target("B", 'sum by (k8s_cluster_name, k8s_pod_name) (clamp_min(delta(k8s_container_restarts{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}[15m]), 0))', legend="{{k8s_cluster_name}} {{k8s_pod_name}}"),
            ],
            {"h": 8, "w": 12, "x": 12, "y": 16},
            unit="short",
        ),
        _ts_panel(
            203,
            "JVM Heap Usage vs Limit",
            [
                _prom_target("A", 'sum by (k8s_cluster_name, service_name) (jvm_memory_used_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})', legend="{{k8s_cluster_name}}/{{service_name}} used"),
                _prom_target("B", 'sum by (k8s_cluster_name, service_name) (jvm_memory_limit_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})', legend="{{k8s_cluster_name}}/{{service_name}} limit"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 24},
            unit="bytes",
        ),
        _ts_panel(
            204,
            "JVM GC Duration & Thread Count",
            [
                _prom_target("A", 'sum by (k8s_cluster_name, service_name) (rate(jvm_gc_duration_seconds_sum{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m]))', legend="{{k8s_cluster_name}}/{{service_name}} gc s/s"),
                _prom_target("B", 'sum by (k8s_cluster_name, service_name) (jvm_thread_count{k8s_cluster_name=~"$cluster",service_name=~"$service"})', legend="{{k8s_cluster_name}}/{{service_name}} threads"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 24},
            unit="s",
            overrides=[
                {"matcher": {"id": "byRegexp", "options": ".*threads.*"}, "properties": [{"id": "custom.axisPlacement", "value": "right"}, {"id": "unit", "value": "short"}]}
            ],
        ),
        _ts_panel(
            205,
            "MySQL Ops & Waited Locks",
            [
                _prom_target("A", 'sum by (operation) (rate(mysql_operations_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{operation}}"),
                _prom_target("B", 'sum(rate(mysql_locks_total{k8s_cluster_name=~"$cluster",kind="waited"}[5m]))', legend="waited locks/s"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 24},
            unit="ops",
        ),
        _row(
            250,
            "OOM Events & Tier-1 Metadata",
            31,
            [
                _hub_oom_table(252, {"h": 8, "w": 6, "x": 0, "y": 32}, ns_filter="$namespace", pod_filter="$pod"),
                {
                    "id": 251,
                    "title": "Spoke OOM Events (Loki)",
                    "type": "logs",
                    "datasource": LOKI_DS,
                    "gridPos": {"h": 8, "w": 6, "x": 6, "y": 32},
                    "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"')],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                },
                {
                    "id": 253,
                    "title": "Cluster & Workload Metadata Inventory (Tier 1)",
                    "type": "table",
                    "datasource": PROM_DS,
                    "gridPos": {"h": 8, "w": 12, "x": 12, "y": 32},
                    "description": "Tier-1 metadata from Kubernetes/OTel. Note: node variable ($node) scopes host-level lookup.",
                    "targets": [
                        _prom_target(
                            "A",
                            'count by (k8s_cluster_name, cloud_provider, host_name) (system_cpu_time_seconds_total{k8s_cluster_name=~"$cluster",host_name=~"$node|^$"})',
                            instant=True,
                            fmt="table",
                        )
                    ],
                    "transformations": [
                        {"id": "organize", "options": {"includeByName": {"k8s_cluster_name": True, "cloud_provider": True, "host_name": True, "Value": True}}}
                    ],
                },
            ],
            collapsed=True,
        ),
    ]

    return {
        "uid": "multicloud-observability-infra",
        "title": "02 - Observability & Infra Deep-Dive",
        "tags": ["multicloud", "infra", "kubernetes", "jvm", "mysql"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 3,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _namespace_var(), _service_var(), _pod_var(), _node_var()]},
        "panels": panels,
    }


def build_devsecops_governance() -> dict:
    """D03 - DevSecOps & SOAR Governance."""
    panels = [
        _stat_panel(
            301,
            "SARIF Findings by Severity (7d)",
            'count(sum by (tool_name, fingerprint) (count_over_time({job="cicd-security",branch="main"} | json | severity=~"(?i)$severity" [7d])))',
            {"h": 5, "w": 8, "x": 0, "y": 0},
            ds=LOKI_DS,
            is_loki=True,
            time_from="7d",
            steps=[{"color": "text", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 5}],
            description="Repo-wide SARIF findings (ignores $cluster). No data indicates either 0 findings or missing scan ingestion — check Security Pipeline Health.",
        ),
        {
            "id": 305,
            "title": "Security Pipeline Health",
            "type": "stat",
            "datasource": LOKI_DS,
            "gridPos": {"h": 5, "w": 8, "x": 8, "y": 0},
            "timeFrom": "7d",
            "description": "Counts cicd-security log lines ingested into Loki in the last 7d to distinguish 0 findings from a broken scan pipeline.",
            "targets": [{**_loki_target("A", 'sum(count_over_time({job="cicd-security"}[7d]))'), "instant": True, "queryType": "instant"}],
            "fieldConfig": {
                "defaults": {
                    "unit": "short",
                    "noValue": "No scan telemetry",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "green", "value": 1}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value"},
        },
        {
            "id": 302,
            "title": "mTLS Cert Expiry & Ready Status",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 5, "w": 8, "x": 16, "y": 0},
            "targets": [
                _prom_target("A", '(certmanager_certificate_expiration_timestamp_seconds{name=~".*spoke.*"} - time()) / 86400', legend="Spoke {{name}} (d)", instant=True),
                _prom_target("B", '(certmanager_certificate_expiration_timestamp_seconds{name=~".*hub-otel.*"} - time()) / 86400', legend="Hub {{name}} (d)", instant=True),
                _prom_target("C", 'certmanager_certificate_ready_status{name=~".*(spoke|hub-otel).*",condition="True"}', legend="Ready {{name}}", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "short",
                    "noValue": "No telemetry",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "yellow", "value": 14}, {"color": "green", "value": 30}]},
                },
                "overrides": [
                    {"matcher": {"id": "byRegexp", "options": "Ready .*"}, "properties": [{"id": "thresholds", "value": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "green", "value": 1}]}}]}
                ],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value"},
        },
        {
            "id": 303,
            "title": "SARIF Security Findings (7d, Repo-wide)",
            "type": "table",
            "datasource": LOKI_DS,
            "gridPos": {"h": 9, "w": 12, "x": 0, "y": 5},
            "timeFrom": "7d",
            "targets": [_loki_target("A", '{job="cicd-security",branch="main"} | json | severity=~"(?i)$severity"')],
            "transformations": [
                {"id": "extractFields", "options": {"source": "Line", "format": "json", "replace": False}},
                {
                    "id": "organize",
                    "options": {
                        "includeByName": {"run_id": True, "tool_name": True, "severity": True, "rule_id": True, "file_path": True, "line": True}
                    },
                },
            ],
        },
        {
            "id": 304,
            "title": "Alert History (7d–30d)",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 9, "w": 12, "x": 12, "y": 5},
            "timeFrom": "30d",
            "targets": [_loki_target("A", '{job="alertmanager-history"} | json')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        _row(
            350,
            "SOAR Operations & Client IP Visibility",
            14,
            [
                {
                    "id": 351,
                    "title": "Suspicious Client IPs (401/403, 6h)",
                    "type": "logs",
                    "datasource": LOKI_DS,
                    "timeFrom": "6h",
                    "gridPos": {"h": 8, "w": 12, "x": 0, "y": 15},
                    "targets": [
                        _loki_target("A", '{k8s_cluster_name=~"$cluster", k8s_namespace_name="teastore"} | json | client_ip != "" | status=~"401|403"')
                    ],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                },
                {
                    "id": 352,
                    "title": "SOAR Remediation & Blocked IP Audit",
                    "type": "logs",
                    "datasource": LOKI_DS,
                    "gridPos": {"h": 8, "w": 12, "x": 12, "y": 15},
                    "links": [_link("Open D06 Incident Investigation", "/d/multicloud-incident-investigation/06-incident-investigation")],
                    "targets": [_loki_target("A", '{job="soar-audit", k8s_cluster_name=~"$cluster"} | json')],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                },
            ],
            collapsed=True,
        ),
    ]

    return {
        "uid": "multicloud-devsecops-governance",
        "title": "03 - DevSecOps & SOAR Governance",
        "tags": ["multicloud", "devsecops", "sarif", "soar", "governance"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 3,
        "refresh": "5m",
        "time": {"from": "now-7d", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _severity_var()]},
        "panels": panels,
    }


def build_app_performance() -> dict:
    """D04 - Application Performance & Distributed Tracing."""
    panels = [
        _ts_panel(
            401,
            "RED Request Rate",
            [_prom_target("A", 'sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))', legend="{{k8s_cluster_name}}/{{service_name}}")],
            {"h": 7, "w": 8, "x": 0, "y": 0},
            unit="reqps",
        ),
        _ts_panel(
            402,
            "RED Error Ratio (%)",
            [_prom_target("A", '100 * (sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m])) or 0 * sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))) / clamp_min(sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])), 1e-6)', legend="{{k8s_cluster_name}}/{{service_name}}")],
            {"h": 7, "w": 8, "x": 8, "y": 0},
            unit="percent",
        ),
        _ts_panel(
            403,
            "RED Latency P50/P95/P99 (ms)",
            [
                _prom_target("A", 'histogram_quantile(0.50, sum by (le, service_name) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="{{service_name}} P50"),
                _prom_target("B", 'histogram_quantile(0.95, sum by (le, service_name) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="{{service_name}} P95"),
                _prom_target("C", 'histogram_quantile(0.99, sum by (le, service_name) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="{{service_name}} P99"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 0},
            unit="ms",
        ),
        {
            "id": 404,
            "title": "Service Topology (Tempo ServiceMap)",
            "type": "nodeGraph",
            "datasource": TEMPO_DS,
            "gridPos": {"h": 28, "w": 24, "x": 0, "y": 7},
            "targets": [{"refId": "A", "datasource": TEMPO_DS, "queryType": "serviceMap"}],
        },
        {
            "id": 408,
            "title": "Service RED Summary",
            "type": "table",
            "datasource": PROM_DS,
            "gridPos": {"h": 7, "w": 12, "x": 0, "y": 35},
            "targets": [
                _prom_target("A", 'sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))', instant=True, fmt="table"),
                _prom_target("B", '100 * (sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m])) or 0 * sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))) / clamp_min(sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])), 1e-6)', instant=True, fmt="table"),
                _prom_target("C", 'histogram_quantile(0.95, sum by (k8s_cluster_name, service_name, le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', instant=True, fmt="table"),
            ],
            "fieldConfig": {
                "defaults": {},
                "overrides": [
                    {"matcher": {"id": "byName", "options": "Req/s"}, "properties": [{"id": "unit", "value": "reqps"}]},
                    {"matcher": {"id": "byName", "options": "Error %"}, "properties": [{"id": "unit", "value": "percent"}]},
                    {"matcher": {"id": "byName", "options": "P95 (ms)"}, "properties": [{"id": "unit", "value": "ms"}]},
                ],
            },
            "transformations": [
                {"id": "merge", "options": {}},
                {"id": "organize", "options": {"includeByName": {"k8s_cluster_name": True, "service_name": True, "Value #A": True, "Value #B": True, "Value #C": True}, "renameByName": {"Value #A": "Req/s", "Value #B": "Error %", "Value #C": "P95 (ms)"}}},
            ],
        },
        _ts_panel(
            405,
            "Service Graph Edge Traffic & Errors",
            [
                _prom_target("A", 'sum by (k8s_cluster_name, client, server) (rate(traces_service_graph_request_total{k8s_cluster_name=~"$cluster|^$",client=~"$service"}[5m]) or rate(traces_service_graph_request_total{k8s_cluster_name=~"$cluster|^$",server=~"$service"}[5m]))', legend="{{client}} -> {{server}} req/s"),
                _prom_target("B", 'sum by (k8s_cluster_name, client, server) (rate(traces_service_graph_request_failed_total{k8s_cluster_name=~"$cluster|^$",client=~"$service"}[5m]) or rate(traces_service_graph_request_failed_total{k8s_cluster_name=~"$cluster|^$",server=~"$service"}[5m]))', legend="{{client}} -> {{server}} err/s"),
                _prom_target("C", 'histogram_quantile(0.95, sum by (client, server, le) (rate(traces_service_graph_request_server_seconds_bucket{k8s_cluster_name=~"$cluster|^$",client=~"$service"}[5m]) or rate(traces_service_graph_request_server_seconds_bucket{k8s_cluster_name=~"$cluster|^$",server=~"$service"}[5m])))', legend="{{client}} -> {{server}} P95 (s)"),
            ],
            {"h": 7, "w": 12, "x": 12, "y": 35},
            unit="reqps",
            overrides=[
                {
                    "matcher": {"id": "byRegexp", "options": ".*P95.*"},
                    "properties": [
                        {"id": "custom.axisPlacement", "value": "right"},
                        {"id": "unit", "value": "s"},
                    ],
                }
            ],
        ),
        {
            "id": 406,
            "title": "Recent Slow & Error Traces",
            "type": "table",
            "datasource": TEMPO_DS,
            "gridPos": {"h": 8, "w": 12, "x": 0, "y": 42},
            "targets": [_tempo_traceql_target("A", '{ resource.service.name =~ "$service" && resource.k8s.cluster.name =~ "$cluster" && (duration > 500ms || status = error) }')],
            "fieldConfig": {"defaults": {}, "overrides": _tempo_explore_override()},
        },
        {
            "id": 407,
            "title": "Structured Application Error Logs",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 8, "w": 12, "x": 12, "y": 42},
            "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", service_name=~"$service"} | json | detected_level=~"(?i)error" or severity_text=~"(?i)error"')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        _row(
            450,
            "Trace ID Lookup (Optional)",
            50,
            [
                {
                    "id": 451,
                    "title": "Lookup Trace by $trace_id",
                    "type": "table",
                    "datasource": TEMPO_DS,
                    "gridPos": {"h": 7, "w": 24, "x": 0, "y": 51},
                    "description": "Enter a Trace ID in the top $trace_id textbox, then open it in Tempo Explore Waterfall.",
                    "targets": [_tempo_traceql_target("A", '{ trace:id = "$trace_id" }')],
                    "fieldConfig": {"defaults": {}, "overrides": _tempo_explore_override()},
                }
            ],
            collapsed=True,
        ),
    ]

    return {
        "uid": "multicloud-app-performance",
        "title": "04 - Application Performance & Tracing",
        "tags": ["multicloud", "apm", "tracing", "red"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 2,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _service_var(), _trace_id_var()]},
        "panels": panels,
    }


def build_pipeline_storage() -> dict:
    """D05 - Observability Pipeline & Storage."""
    panels = [
        _row(500, "OTel Collector Pipeline (Hub + Spokes)", 0, [], collapsed=False),
        {
            "id": 507,
            "title": "Backend & Collector Targets Up",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 4, "w": 24, "x": 0, "y": 1},
            "description": "Live up status for OTel Collectors (Hub/Spokes), Prometheus, Thanos, Loki, Tempo, MinIO, Grafana, Pyrra, Alertmanager, Robusta, and cert-manager.",
            "targets": [
                _prom_target("A", 'up{job=~".*(otel-collector|prometheus|thanos|loki|tempo|minio|grafana|pyrra|alertmanager|robusta|cert-manager).*"}', legend="{{k8s_cluster_name}} {{job}}", instant=True)
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "short",
                    "noValue": "Target unavailable",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "green", "value": 1}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "background", "textMode": "value_and_name"},
        },
        _ts_panel(
            509,
            "OTel Accepted Throughput (3 Signals)",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_accepted_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_accepted_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} spans/s"),
                _prom_target("B", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_accepted_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_accepted_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} metrics/s"),
                _prom_target("C", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_accepted_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_accepted_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} logs/s"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 5},
            unit="ops",
        ),
        _ts_panel(
            501,
            "OTel Failed & Refused (3 Signals)",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} failed spans"),
                _prom_target("B", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} failed metrics"),
                _prom_target("C", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} failed logs"),
                _prom_target("D", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} refused spans"),
                _prom_target("E", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} refused metrics"),
                _prom_target("F", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} refused logs"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 5},
            unit="ops",
        ),
        _ts_panel(
            508,
            "OTel Exporter Queue Utilization (%)",
            [
                _prom_target(
                    "A",
                    '100 * sum by (k8s_cluster_name, exporter) (otelcol_exporter_queue_size{k8s_cluster_name=~"$cluster"}) / clamp_min(sum by (k8s_cluster_name, exporter) (otelcol_exporter_queue_capacity{k8s_cluster_name=~"$cluster"}), 1)',
                    legend="{{k8s_cluster_name}} / {{exporter}}",
                )
            ],
            {"h": 7, "w": 8, "x": 16, "y": 5},
            unit="percent",
        ),
        _ts_panel(
            503,
            "OTel Collector Runtime Memory & CPU",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (otelcol_process_runtime_heap_alloc_bytes{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} heap"),
                _prom_target("B", 'sum by (k8s_cluster_name) (otelcol_process_runtime_total_sys_memory_bytes{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} sys"),
                _prom_target("C", 'sum by (k8s_cluster_name) (rate(otelcol_process_cpu_seconds_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} cpu cores"),
            ],
            {"h": 7, "w": 12, "x": 0, "y": 12},
            unit="bytes",
            overrides=[
                {"matcher": {"id": "byRegexp", "options": ".*cpu cores.*"}, "properties": [{"id": "custom.axisPlacement", "value": "right"}, {"id": "unit", "value": "short"}]}
            ],
        ),
        {
            **_ts_panel(
                502,
                "OTLP Transport / Enqueue Errors",
                [
                    _prom_target("A", 'sum by (k8s_cluster_name, exporter) (rate(otelcol_exporter_enqueue_failed_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name, exporter) (rate(otelcol_exporter_enqueue_failed_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}}/{{exporter}} enqueue spans"),
                    _prom_target("B", 'sum by (k8s_cluster_name, exporter) (rate(otelcol_exporter_enqueue_failed_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name, exporter) (rate(otelcol_exporter_enqueue_failed_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}}/{{exporter}} enqueue metrics"),
                    _prom_target("C", 'sum by (k8s_cluster_name, exporter) (rate(otelcol_exporter_enqueue_failed_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name, exporter) (rate(otelcol_exporter_enqueue_failed_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}}/{{exporter}} enqueue logs"),
                    _prom_target("D", 'sum by (k8s_cluster_name) (rate(otelcol_processor_memory_limiter_refused_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_processor_memory_limiter_refused_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} mem_limiter"),
                ],
                {"h": 7, "w": 12, "x": 12, "y": 12},
                unit="ops",
            ),
            "fieldConfig": {"defaults": {"unit": "ops", "custom": {"drawStyle": "line", "lineInterpolation": "linear", "lineWidth": 2, "fillOpacity": 10}, "noValue": "0 errors (lazy counter — emitted on first failure)"}, "overrides": []},
        },
        _row(510, "Hub Storage & Query Backends", 19, [], collapsed=False),
        _ts_panel(
            504,
            "Thanos Sidecar Uploads & Query Health",
            [
                _prom_target("A", _safe_zero_gate('sum(increase(thanos_shipper_upload_failures_total[1h]))', ".*thanos.*"), legend="upload failures (1h)"),
                _prom_target("B", 'sum(thanos_query_concurrent_gate_queries_in_flight)', legend="queries in flight"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 20},
            unit="short",
        ),
        _ts_panel(
            505,
            "Loki & Tempo Ingest/Query Health",
            [
                _prom_target("A", 'sum(rate(loki_distributor_bytes_received_total[5m]))', legend="Loki ingest B/s"),
                _prom_target("B", 'sum(rate(loki_request_duration_seconds_count{status_code=~"5.."}[5m]))', legend="Loki 5xx/s"),
                _prom_target("C", 'sum(rate(tempo_distributor_spans_received_total[5m]))', legend="Tempo spans/s"),
                _prom_target("D", 'sum(rate(tempo_request_duration_seconds_count{status_code=~"5.."}[5m]))', legend="Tempo 5xx/s"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 20},
            unit="short",
            overrides=[
                {"matcher": {"id": "byName", "options": "Loki ingest B/s"}, "properties": [{"id": "custom.axisPlacement", "value": "right"}, {"id": "unit", "value": "Bps"}]}
            ],
        ),
        _ts_panel(
            506,
            "Storage PVC Capacity (Monitoring & Storage)",
            [
                _prom_target("A", 'sum by (persistentvolumeclaim) (kubelet_volume_stats_available_bytes{namespace=~"monitoring|storage"})', legend="{{persistentvolumeclaim}} free"),
                _prom_target("B", 'sum by (persistentvolumeclaim) (kubelet_volume_stats_capacity_bytes{namespace=~"monitoring|storage"})', legend="{{persistentvolumeclaim}} cap"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 20},
            unit="bytes",
        ),
    ]

    return {
        "uid": "multicloud-pipeline-storage",
        "title": "05 - Observability Pipeline & Storage",
        "tags": ["multicloud", "otel", "thanos", "loki", "tempo", "minio"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 2,
        "refresh": "1m",
        "time": {"from": "now-3h", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var()]},
        "panels": panels,
    }


def build_incident_investigation() -> dict:
    """D06 - Incident Investigation (Robusta deep-link workspace)."""
    panels = [
        {
            "id": 601,
            "title": "Incident Alert Timeline",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 6, "w": 24, "x": 0, "y": 0},
            "targets": [_loki_target("A", '{job="alertmanager-history"} | json')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        _ts_panel(
            602,
            "Targeted Service RED Latency & Errors",
            [
                _prom_target("A", 'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P95 (ms)"),
                _prom_target("B", 'sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m]))', legend="error/s"),
            ],
            {"h": 7, "w": 12, "x": 0, "y": 6},
            unit="ms",
            overrides=[
                {
                    "matcher": {"id": "byName", "options": "error/s"},
                    "properties": [
                        {"id": "custom.axisPlacement", "value": "right"},
                        {"id": "unit", "value": "reqps"},
                    ],
                }
            ],
        ),
        _ts_panel(
            603,
            "Targeted Pod Restarts & Memory (Top 10)",
            [
                _prom_target("A", 'topk(10, sum by (pod) (increase(kube_pod_container_status_restarts_total{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod",container!=""}[15m])) or sum by (pod) (label_replace(clamp_min(delta(k8s_container_restarts{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}[15m]), 0), "pod", "$1", "k8s_pod_name", "(.*)")))', legend="{{pod}} restarts"),
                _prom_target("B", 'topk(10, sum by (pod) (container_memory_working_set_bytes{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod",container!=""}) or sum by (pod) (label_replace(k8s_pod_memory_working_set_bytes{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}, "pod", "$1", "k8s_pod_name", "(.*)")))', legend="{{pod}} mem"),
            ],
            {"h": 7, "w": 12, "x": 12, "y": 6},
            unit="short",
            overrides=[
                {
                    "matcher": {"id": "byRegexp", "options": ".*mem.*"},
                    "properties": [
                        {"id": "custom.axisPlacement", "value": "right"},
                        {"id": "unit", "value": "bytes"},
                    ],
                }
            ],
        ),
        _hub_oom_table(607, {"h": 8, "w": 6, "x": 0, "y": 13}, ns_filter="$namespace", pod_filter="$pod"),
        {
            "id": 604,
            "title": "Spoke OOM Events (Loki)",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 8, "w": 6, "x": 6, "y": 13},
            "description": "No data = no OOM events in range (if Loki ingestion is healthy).",
            "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)" | object_involvedObject_namespace=~"$namespace" | object_involvedObject_name=~"$pod"')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        {
            "id": 605,
            "title": "Scoped Pre-Kill / Incident Logs",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 8, "w": 12, "x": 12, "y": 13},
            "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", k8s_namespace_name=~"$namespace", service_name=~"$service"} | k8s_pod_name=~"$pod"')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        {
            "id": 606,
            "title": "Linked Incident Traces",
            "type": "table",
            "datasource": TEMPO_DS,
            "gridPos": {"h": 8, "w": 24, "x": 0, "y": 21},
            "targets": [_tempo_traceql_target("A", '{ resource.k8s.cluster.name =~ "$cluster" && resource.service.name =~ "$service" }')],
            "fieldConfig": {"defaults": {}, "overrides": _tempo_explore_override()},
        },
        _row(
            650,
            "Trace ID Lookup (Optional)",
            29,
            [
                {
                    "id": 651,
                    "title": "Lookup Incident Trace by $trace_id",
                    "type": "table",
                    "datasource": TEMPO_DS,
                    "gridPos": {"h": 7, "w": 24, "x": 0, "y": 30},
                    "description": "Enter a Trace ID in the top $trace_id textbox, then open it in Tempo Explore Waterfall.",
                    "targets": [_tempo_traceql_target("A", '{ trace:id = "$trace_id" }')],
                    "fieldConfig": {"defaults": {}, "overrides": _tempo_explore_override()},
                }
            ],
            collapsed=True,
        ),
    ]

    return {
        "uid": "multicloud-incident-investigation",
        "title": "06 - Incident Investigation",
        "tags": ["multicloud", "incident", "robusta", "investigation"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 2,
        "refresh": "30s",
        "time": {"from": "now-30m", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _namespace_var(), _service_var(), _pod_var(), _trace_id_var()]},
        "panels": panels,
    }


def build_dashboards() -> dict[str, dict]:
    """Return mapping of filename -> dashboard JSON dictionary."""
    return {
        "01-command-center.json": build_command_center(),
        "02-observability-infra.json": build_observability_infra(),
        "03-devsecops-governance.json": build_devsecops_governance(),
        "04-app-performance.json": build_app_performance(),
        "05-pipeline-storage.json": build_pipeline_storage(),
        "06-incident-investigation.json": build_incident_investigation(),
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
    """Validate structural, UX, and bug-fix invariants across all 6 dashboards."""
    errors: list[str] = []
    expected = {
        "01-command-center.json": ("multicloud-command-center", "01 - Executive & SLO Command Center"),
        "02-observability-infra.json": ("multicloud-observability-infra", "02 - Observability & Infra Deep-Dive"),
        "03-devsecops-governance.json": ("multicloud-devsecops-governance", "03 - DevSecOps & SOAR Governance"),
        "04-app-performance.json": ("multicloud-app-performance", "04 - Application Performance & Tracing"),
        "05-pipeline-storage.json": ("multicloud-pipeline-storage", "05 - Observability Pipeline & Storage"),
        "06-incident-investigation.json": ("multicloud-incident-investigation", "06 - Incident Investigation"),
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
        if len(dash.get("links") or []) != 6:
            errors.append(f"[{fname}] Expected 6 top-level navigation links")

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
            if p.get("type") == "timeseries":
                interp = p.get("fieldConfig", {}).get("defaults", {}).get("custom", {}).get("lineInterpolation")
                if interp != "linear":
                    errors.append(f"[{fname}] Time series '{p.get('title')}' must use lineInterpolation='linear'")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or verify the 6 role-based Grafana dashboards")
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
        path.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"[WROTE] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
