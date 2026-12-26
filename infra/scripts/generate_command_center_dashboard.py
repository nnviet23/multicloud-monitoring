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
        "multi": False,
        "current": {"text": "All", "value": "$__all"},
        "refresh": 2,
    }


def build_command_center() -> dict:
    """D01 - Executive & SLO Command Center."""
    panels = [
        _stat_panel(
            1,
            "Clusters Reporting (All 3)",
            'count(count by (k8s_cluster_name) (kube_node_status_condition{k8s_cluster_name=~"aws-k3d|azure-k3d|hub-k3d",condition="Ready",status="true"} == 1) or count by (k8s_cluster_name) (k8s_node_condition_ready{k8s_cluster_name=~"aws-k3d|azure-k3d|hub-k3d"} == 1)) or vector(0)',
            {"h": 4, "w": 3, "x": 0, "y": 0},
            steps=[{"color": "red", "value": None}, {"color": "green", "value": 3}],
            description="Counts Ready clusters across fixed expected list (aws-k3d, azure-k3d, hub-k3d). Ignores $cluster; red below 3.",
        ),
        _stat_panel(
            2,
            "SLO Budget (28d, WebUI AWS)",
            # TODO(runtime-verify): F-08 — confirm live pyrra_availability & pyrra_objective series
            '100 * (1 - ((1 - pyrra_availability{slo="teastore-webui-availability"}) / (1 - pyrra_objective{slo="teastore-webui-availability"})))',
            {"h": 4, "w": 3, "x": 3, "y": 0},
            unit="percent",
            time_from="28d",
            steps=[{"color": "red", "value": None}, {"color": "yellow", "value": 25}, {"color": "green", "value": 50}],
            description="Note: Pyrra PrometheusRules are evaluated by local Prometheus (24h local TSDB retention). Until Thanos Ruler or longer retention is enabled, 28d budget reflects <=24h of local TSDB history.",
        ),
        _stat_panel(
            3,
            "Error Ratio",
            '100 * (sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m])) or 0 * sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))) / sum(rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))',
            {"h": 4, "w": 3, "x": 6, "y": 0},
            unit="percent",
            steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 0.5}, {"color": "red", "value": 1}],
        ),
        _stat_panel(
            4,
            "P95 Latency",
            'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))',
            {"h": 4, "w": 3, "x": 9, "y": 0},
            unit="ms",
            steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 350}, {"color": "red", "value": 500}],
        ),
        _stat_panel(
            5,
            "Avg Concurrent Requests",
            'sum(rate(http_server_request_duration_seconds_sum{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m]))',
            {"h": 4, "w": 3, "x": 12, "y": 0},
            unit="short",
            steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 200}, {"color": "red", "value": 400}],
            description="Average in-flight HTTP requests via Little's Law: sum(rate(http_server_request_duration_seconds_sum[5m])).",
        ),
        {
            "id": 6,
            "title": "Node RAM Working Set",
            "type": "bargauge",
            "datasource": PROM_DS,
            "gridPos": {"h": 4, "w": 6, "x": 15, "y": 0},
            "targets": [
                _prom_target(
                    "A",
                    'sum by (k8s_cluster_name) (k8s_node_memory_working_set_bytes{k8s_cluster_name=~"$cluster"}) / 1073741824',
                    legend="{{k8s_cluster_name}} RAM (GiB)",
                    instant=True,
                )
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "gibibytes",
                    "min": 0,
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 12}, {"color": "red", "value": 16}],
                    },
                },
                "overrides": [],
            },
            "options": {"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": {"calcs": ["lastNotNull"]}},
        },
        _stat_panel(
            7,
            "Critical Firing Alerts",
            'count(ALERTS{alertstate="firing",severity="critical",k8s_cluster_name=~"$cluster|^$"}) or vector(0)',
            {"h": 4, "w": 3, "x": 21, "y": 0},
            unit="short",
            steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
        ),
        _ts_panel(
            8,
            "Traffic & Errors (AWS vs Azure)",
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
            {"h": 8, "w": 12, "x": 0, "y": 4},
            unit="reqps",
        ),
        _ts_panel(
            9,
            "Latency P50/P95/P99",
            [
                _prom_target("A", 'histogram_quantile(0.50, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P50"),
                _prom_target("B", 'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P95"),
                _prom_target("C", 'histogram_quantile(0.99, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P99"),
            ],
            {"h": 8, "w": 12, "x": 12, "y": 4},
            unit="ms",
        ),
        _ts_panel(
            10,
            "Pyrra Burn Rate (All Clusters)",
            [
                _prom_target("A", 'traces_spanmetrics_calls:burnrate5m{slo="teastore-webui-availability"} / on(slo) group_left clamp_min(1 - pyrra_objective{slo="teastore-webui-availability"}, 1e-6)', legend="webui avail 5m"),
                _prom_target("B", 'traces_spanmetrics_calls:burnrate1h{slo="teastore-webui-availability"} / on(slo) group_left clamp_min(1 - pyrra_objective{slo="teastore-webui-availability"}, 1e-6)', legend="webui avail 1h"),
                _prom_target("C", '(pyrra_errors:rate5m{slo="teastore-webui-latency"} / clamp_min(pyrra_requests:rate5m{slo="teastore-webui-latency"}, 1e-6)) / clamp_min(1 - pyrra_objective{slo="teastore-webui-latency"}, 1e-6)', legend="webui latency 5m"),
                _prom_target("D", 'traces_spanmetrics_calls:burnrate5m{slo="teastore-persistence-azure-availability"} / on(slo) group_left clamp_min(1 - pyrra_objective{slo="teastore-persistence-azure-availability"}, 1e-6)', legend="azure avail 5m"),
                _prom_target("E", '(pyrra_errors:rate5m{slo="teastore-persistence-azure-latency"} / clamp_min(pyrra_requests:rate5m{slo="teastore-persistence-azure-latency"}, 1e-6)) / clamp_min(1 - pyrra_objective{slo="teastore-persistence-azure-latency"}, 1e-6)', legend="azure latency 5m"),
            ],
            {"h": 8, "w": 8, "x": 0, "y": 12},
            unit="short",
            description="Note: Pyrra PrometheusRules are evaluated by local Prometheus (24h local TSDB retention). Until Thanos Ruler or longer retention is enabled, 28d burn rate reflects <=24h of local TSDB history.",
        ),
        {
            "id": 11,
            "title": "CPU & RAM %",
            "type": "bargauge",
            "datasource": PROM_DS,
            "gridPos": {"h": 8, "w": 8, "x": 8, "y": 12},
            "targets": [
                _prom_target("A", '25 * avg by (k8s_cluster_name) (k8s_node_cpu_usage{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} CPU %", instant=True),
                # TODO(runtime-verify): F-04 — verify live k8s_node_memory_available_bytes across all 3 clusters
                _prom_target("B", '100 * sum by (k8s_cluster_name) (k8s_node_memory_working_set_bytes{k8s_cluster_name=~"$cluster"}) / clamp_min(sum by (k8s_cluster_name) (k8s_node_memory_available_bytes{k8s_cluster_name=~"$cluster"} + k8s_node_memory_working_set_bytes{k8s_cluster_name=~"$cluster"}), 1)', legend="{{k8s_cluster_name}} RAM %", instant=True),
            ],
            "fieldConfig": {"defaults": {"unit": "percent", "min": 0, "max": 100}, "overrides": []},
            "options": {"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": {"calcs": ["lastNotNull"]}},
        },
        {
            "id": 12,
            "title": "Active Firing Alerts",
            "type": "table",
            "datasource": PROM_DS,
            "gridPos": {"h": 8, "w": 8, "x": 16, "y": 12},
            "targets": [_prom_target("A", 'ALERTS{alertstate="firing",k8s_cluster_name=~"$cluster|^$"}', instant=True, fmt="table")],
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
    ]

    return {
        "uid": "multicloud-command-center",
        "title": "01 - Executive & SLO Command Center",
        "tags": ["multicloud", "executive", "slo", "command-center"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 3,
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
            "Node CPU Utilization %",
            [_prom_target("A", '25 * avg by (k8s_cluster_name) (k8s_node_cpu_usage{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}}")],
            {"h": 7, "w": 8, "x": 0, "y": 1},
            unit="percent",
        ),
        _ts_panel(
            102,
            "Node Network I/O (RX/TX)",
            [_prom_target("A", 'sum by (k8s_cluster_name, direction) (rate(system_network_io_bytes_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} {{direction}}")],
            {"h": 7, "w": 8, "x": 8, "y": 1},
            unit="Bps",
        ),
        _ts_panel(
            103,
            "Spoke Node Conditions",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (k8s_node_condition_ready{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} ready"),
                _prom_target("B", 'sum by (k8s_cluster_name) (k8s_node_condition_memory_pressure{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} mem_pressure"),
                _prom_target("C", 'sum by (k8s_cluster_name) (k8s_node_condition_disk_pressure{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} disk_pressure"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 1},
            unit="short",
        ),
        _row(200, "Kubernetes Workload, JVM & MySQL", 8, [], collapsed=False),
        _ts_panel(
            201,
            "Pod Restarts (Hub KSM + Spoke k8s_cluster)",
            [
                _prom_target("A", 'sum by (k8s_cluster_name, container) (increase(kube_pod_container_status_restarts_total{k8s_cluster_name=~"$cluster"}[15m]))', legend="{{k8s_cluster_name}} hub {{container}}"),
                _prom_target("B", 'sum by (k8s_cluster_name) (clamp_min(delta(k8s_container_restarts{k8s_cluster_name=~"$cluster"}[15m]), 0))', legend="{{k8s_cluster_name}} spoke restarts"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 9},
            unit="short",
        ),
        _ts_panel(
            202,
            "Spoke Pod Phases",
            [
                _prom_target("A", 'count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 2)', legend="{{k8s_cluster_name}} running"),
                _prom_target("B", 'count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 1)', legend="{{k8s_cluster_name}} pending"),
                _prom_target("C", 'count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 3)', legend="{{k8s_cluster_name}} succeeded"),
                _prom_target("D", 'count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 4)', legend="{{k8s_cluster_name}} failed"),
                _prom_target("E", 'count by (k8s_cluster_name) (k8s_pod_phase{k8s_cluster_name=~"$cluster"} == 5)', legend="{{k8s_cluster_name}} unknown"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 9},
            unit="short",
        ),
        _ts_panel(
            203,
            "JVM Heap Usage vs Limit",
            [
                _prom_target("A", 'sum by (k8s_cluster_name, service_name) (jvm_memory_used_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})', legend="{{k8s_cluster_name}}/{{service_name}} used"),
                _prom_target("B", 'sum by (k8s_cluster_name, service_name) (jvm_memory_limit_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})', legend="{{k8s_cluster_name}}/{{service_name}} limit"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 9},
            unit="bytes",
        ),
        _ts_panel(
            204,
            "JVM GC Duration",
            [
                _prom_target("A", 'sum by (service_name) (rate(jvm_gc_duration_seconds_sum{k8s_cluster_name=~"$cluster",service_name=~"$service"}[5m]))', legend="{{service_name}} gc s/s"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 16},
            unit="s",
        ),
        _ts_panel(
            206,
            "JVM Thread Count",
            [
                _prom_target("A", 'sum by (service_name) (jvm_thread_count{k8s_cluster_name=~"$cluster",service_name=~"$service"})', legend="{{service_name}} threads"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 16},
            unit="short",
        ),
        _ts_panel(
            205,
            "MySQL Ops & Waited Locks",
            [
                _prom_target("A", 'sum by (operation) (rate(mysql_operations_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{operation}}"),
                # TODO(runtime-verify): F-07 — confirm live kind="waited" label on mysql_locks_total
                _prom_target("B", 'sum(rate(mysql_locks_total{k8s_cluster_name=~"$cluster",kind="waited"}[5m]))', legend="waited locks/s"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 16},
            unit="ops",
        ),
        _row(
            250,
            "Spoke OOM Events (Logs)",
            23,
            [
                {
                    "id": 251,
                    "title": "Spoke OOM Events (F1)",
                    "type": "logs",
                    "datasource": LOKI_DS,
                    "gridPos": {"h": 7, "w": 24, "x": 0, "y": 24},
                    "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"')],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                }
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
        "version": 2,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _service_var()]},
        "panels": panels,
    }


def build_devsecops_governance() -> dict:
    """D03 - DevSecOps & SOAR Governance."""
    panels = [
        _stat_panel(
            301,
            "SARIF Findings Observed (7d, All Clusters)",
            'count(sum by (tool_name, fingerprint) (count_over_time({job="cicd-security",branch="main"} | json [7d])))',
            {"h": 4, "w": 12, "x": 0, "y": 0},
            ds=LOKI_DS,
            is_loki=True,
            time_from="7d",
            steps=[{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 5}],
        ),
        {
            "id": 302,
            "title": "mTLS Cert Expiry (Hub PKI — Spoke & Hub)",
            "type": "stat",
            "datasource": PROM_DS,
            "gridPos": {"h": 4, "w": 12, "x": 12, "y": 0},
            "targets": [
                _prom_target("A", '(certmanager_certificate_expiration_timestamp_seconds{name=~".*spoke.*"} - time()) / 86400', legend="Spoke {{name}}", instant=True),
                _prom_target("B", '(certmanager_certificate_expiration_timestamp_seconds{name=~".*hub-otel.*"} - time()) / 86400', legend="Hub {{name}}", instant=True),
            ],
            "fieldConfig": {
                "defaults": {
                    "unit": "d",
                    "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "yellow", "value": 14}, {"color": "green", "value": 30}]},
                },
                "overrides": [],
            },
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value"},
        },
        {
            "id": 303,
            "title": "SARIF Security Findings (All Clusters)",
            "type": "table",
            "datasource": LOKI_DS,
            "gridPos": {"h": 10, "w": 12, "x": 0, "y": 4},
            "timeFrom": "7d",
            "targets": [_loki_target("A", '{job="cicd-security",branch="main"} | json')],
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
            "title": "Alert History (90d)",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 10, "w": 12, "x": 12, "y": 4},
            "timeFrom": "90d",
            "targets": [_loki_target("A", '{job="alertmanager-history", k8s_cluster_name=~"$cluster"} | json')],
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
                        _loki_target("A", '{k8s_cluster_name=~"$cluster", k8s_namespace_name="teastore", service_name="teastore-webui"} | json | client_ip != "" | status=~"401|403"')
                    ],
                    "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
                },
                {
                    "id": 352,
                    "title": "SOAR Remediation & Blocked IP Audit",
                    "type": "logs",
                    "datasource": LOKI_DS,
                    "gridPos": {"h": 8, "w": 12, "x": 12, "y": 15},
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
        "version": 2,
        "refresh": "5m",
        "time": {"from": "now-7d", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var()]},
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
            "RED Error Ratio %",
            [_prom_target("A", '100 * (sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER",status_code="STATUS_CODE_ERROR"}[5m])) or 0 * sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))) / sum by (k8s_cluster_name, service_name) (rate(traces_spanmetrics_calls_total{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m]))', legend="{{k8s_cluster_name}}/{{service_name}}")],
            {"h": 7, "w": 8, "x": 8, "y": 0},
            unit="percent",
        ),
        _ts_panel(
            403,
            "RED Latency P50/P95/P99 (ms)",
            [
                _prom_target("A", 'histogram_quantile(0.50, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P50"),
                _prom_target("B", 'histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P95"),
                _prom_target("C", 'histogram_quantile(0.99, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket{k8s_cluster_name=~"$cluster",service_name=~"$service",span_kind="SPAN_KIND_SERVER"}[5m])))', legend="P99"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 0},
            unit="ms",
        ),
        {
            "id": 404,
            "title": "Service Topology (Tempo ServiceMap — All Clusters)",
            "type": "nodeGraph",
            "datasource": TEMPO_DS,
            "gridPos": {"h": 8, "w": 12, "x": 0, "y": 7},
            "targets": [{"refId": "A", "datasource": TEMPO_DS, "queryType": "serviceMap"}],
        },
        _ts_panel(
            405,
            "Service Graph Edge Traffic & Errors (All Clusters)",
            [
                _prom_target("A", 'sum by (client, server) (rate(traces_service_graph_request_total[5m]))', legend="{{client}} -> {{server}} req/s"),
                _prom_target("B", 'sum by (client, server) (rate(traces_service_graph_request_failed_total[5m]))', legend="{{client}} -> {{server}} err/s"),
                _prom_target("C", 'histogram_quantile(0.95, sum by (le) (rate(traces_service_graph_request_server_seconds_bucket[5m])))', legend="edge P95 (s)"),
            ],
            {"h": 8, "w": 12, "x": 12, "y": 7},
            unit="reqps",
            overrides=[
                {
                    "matcher": {"id": "byName", "options": "edge P95 (s)"},
                    "properties": [
                        {"id": "custom.axisPlacement", "value": "right"},
                        {"id": "unit", "value": "s"},
                    ],
                }
            ],
        ),
        {
            "id": 406,
            "title": "Slow & Error Traces",
            "type": "table",
            "datasource": TEMPO_DS,
            "gridPos": {"h": 8, "w": 12, "x": 0, "y": 15},
            "targets": [_tempo_traceql_target("A", '{ resource.service.name =~ "$service" && resource.k8s.cluster.name =~ "$cluster" && (duration > 500ms || status = error) }')],
        },
        {
            "id": 407,
            "title": "Structured Application Error Logs",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 8, "w": 12, "x": 12, "y": 15},
            "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", service_name=~"$service"} | severity_text="ERROR"')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
    ]

    return {
        "uid": "multicloud-app-performance",
        "title": "04 - Application Performance & Tracing",
        "tags": ["multicloud", "apm", "tracing", "red"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _service_var()]},
        "panels": panels,
    }


def build_pipeline_storage() -> dict:
    """D05 - Observability Pipeline & Storage."""
    panels = [
        _ts_panel(
            501,
            "OTel Collector Failed & Refused (3 Signals)",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} failed spans"),
                _prom_target("B", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} failed metrics"),
                _prom_target("C", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} failed logs"),
                _prom_target("D", 'sum by (k8s_cluster_name) (rate(otelcol_processor_memory_limiter_refused_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_processor_memory_limiter_refused_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} mem_limiter refused"),
                _prom_target("E", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} rx refused spans"),
                _prom_target("F", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} rx refused metrics"),
                _prom_target("G", 'sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_receiver_refused_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} rx refused logs"),
                _prom_target("H", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_enqueue_failed_spans_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_enqueue_failed_spans{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} enqueue failed spans"),
                _prom_target("I", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_enqueue_failed_metric_points_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_enqueue_failed_metric_points{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} enqueue failed metrics"),
                _prom_target("J", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_enqueue_failed_log_records_total{k8s_cluster_name=~"$cluster"}[5m])) or sum by (k8s_cluster_name) (rate(otelcol_exporter_enqueue_failed_log_records{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} enqueue failed logs"),
            ],
            {"h": 7, "w": 8, "x": 0, "y": 0},
            unit="ops",
        ),
        _ts_panel(
            502,
            "OTel Exporter Queue Depth vs Capacity",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (otelcol_exporter_queue_size{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} queue size"),
                _prom_target("B", 'sum by (k8s_cluster_name) (otelcol_exporter_queue_capacity{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} capacity"),
            ],
            {"h": 7, "w": 8, "x": 8, "y": 0},
            unit="short",
        ),
        _ts_panel(
            503,
            "OTel Collector Runtime Memory",
            [
                _prom_target("A", 'sum by (k8s_cluster_name) (otelcol_process_runtime_heap_alloc_bytes{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} heap"),
                _prom_target("B", 'sum by (k8s_cluster_name) (otelcol_process_runtime_total_sys_memory_bytes{k8s_cluster_name=~"$cluster"})', legend="{{k8s_cluster_name}} sys"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 0},
            unit="bytes",
        ),
        _ts_panel(
            504,
            "Thanos Sidecar Upload Failures (1h, Hub)",
            [_prom_target("A", 'sum(increase(thanos_shipper_upload_failures_total[1h]))', legend="upload failures")],
            {"h": 7, "w": 8, "x": 0, "y": 7},
            unit="short",
        ),
        _ts_panel(
            505,
            "Thanos Query In-Flight (Hub)",
            [_prom_target("A", 'sum(thanos_query_concurrent_gate_queries_in_flight)', legend="queries in flight")],
            {"h": 7, "w": 8, "x": 8, "y": 7},
            unit="short",
        ),
        _ts_panel(
            506,
            "Storage PVC Space (Hub — Loki/Tempo/MinIO)",
            [
                _prom_target("A", 'sum by (persistentvolumeclaim) (kubelet_volume_stats_available_bytes{namespace=~"monitoring|storage"})', legend="{{persistentvolumeclaim}} free"),
                _prom_target("B", 'sum by (persistentvolumeclaim) (kubelet_volume_stats_capacity_bytes{namespace=~"monitoring|storage"})', legend="{{persistentvolumeclaim}} cap"),
            ],
            {"h": 7, "w": 8, "x": 16, "y": 7},
            unit="bytes",
        ),
        _ts_panel(
            507,
            "Backend Targets Up (Hub — Loki/Tempo/MinIO)",
            [_prom_target("A", 'up{job=~".*(loki|tempo|minio).*"}', legend="{{job}}")],
            {"h": 7, "w": 12, "x": 0, "y": 14},
            unit="short",
        ),
        _ts_panel(
            508,
            "OTel Exporter Queue Utilization (%)",
            [
                _prom_target(
                    "A",
                    '100 * sum by (k8s_cluster_name) (otelcol_exporter_queue_size{k8s_cluster_name=~"$cluster"}) / clamp_min(sum by (k8s_cluster_name) (otelcol_exporter_queue_capacity{k8s_cluster_name=~"$cluster"}), 1)',
                    legend="{{k8s_cluster_name}} queue %",
                )
            ],
            {"h": 7, "w": 12, "x": 12, "y": 14},
            unit="percent",
        ),
    ]

    return {
        "uid": "multicloud-pipeline-storage",
        "title": "05 - Observability Pipeline & Storage",
        "tags": ["multicloud", "otel", "thanos", "loki", "tempo", "minio"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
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
            "targets": [_loki_target("A", '{job="alertmanager-history", k8s_cluster_name=~"$cluster"} | json')],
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
            "Targeted Pod Restarts & Memory",
            [
                _prom_target("A", 'sum by (pod) (increase(kube_pod_container_status_restarts_total{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod",container!=""}[15m])) or sum by (pod) (label_replace(clamp_min(delta(k8s_container_restarts{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}[15m]), 0), "pod", "$1", "k8s_pod_name", "(.*)"))', legend="{{pod}} restarts"),
                _prom_target("B", 'sum by (pod) (container_memory_working_set_bytes{k8s_cluster_name=~"$cluster",namespace=~"$namespace",pod=~"$pod",container!=""}) or sum by (pod) (label_replace(k8s_pod_memory_working_set_bytes{k8s_cluster_name=~"$cluster",k8s_namespace_name=~"$namespace",k8s_pod_name=~"$pod"}, "pod", "$1", "k8s_pod_name", "(.*)"))', legend="{{pod}} mem"),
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
        {
            "id": 604,
            "title": "K8s OOM Events (Spoke)",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 8, "w": 12, "x": 0, "y": 13},
            "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        {
            "id": 605,
            "title": "Scoped Pre-Kill / Incident Logs",
            "type": "logs",
            "datasource": LOKI_DS,
            "gridPos": {"h": 8, "w": 12, "x": 12, "y": 13},
            "targets": [_loki_target("A", '{k8s_cluster_name=~"$cluster", k8s_namespace_name=~"$namespace", service_name=~"$service"}')],
            "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
        },
        {
            "id": 606,
            "title": "Linked Incident Traces",
            "type": "table",
            "datasource": TEMPO_DS,
            "gridPos": {"h": 8, "w": 24, "x": 0, "y": 21},
            "targets": [_tempo_traceql_target("A", '{ resource.k8s.cluster.name =~ "$cluster" && resource.service.name =~ "$service" }')],
        },
    ]

    return {
        "uid": "multicloud-incident-investigation",
        "title": "06 - Incident Investigation",
        "tags": ["multicloud", "incident", "robusta", "investigation"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "30s",
        "time": {"from": "now-30m", "to": "now"},
        "links": _dashboard_links(),
        "templating": {"list": [_cluster_var(), _namespace_var(), _service_var(), _pod_var()]},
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
