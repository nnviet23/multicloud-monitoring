#!/usr/bin/env python3
"""Deterministic generator and validator for the single Master Grafana Dashboard.

Generates ``deploy/platform/observability/grafana/dashboards/01-command-center.json``
conforming strictly to ``docs/architecture/architecture.md`` §4:
  - 1 Master Dashboard (uid: multicloud-command-center)
  - Row 0 always expanded ("above the fold"); Rows 1, 2, 3 lazy-loaded (collapsed: true)
  - lineInterpolation: "linear" (no "smooth"), zero pie charts
  - $cluster variable decoupled from traces_spanmetrics_calls_total
  - Local timeFrom ("28d" / "7d") on Governance / SLO panels
  - DevSecOps SARIF deduped by run_id on branch="main", Spoke cert expiry, Loki Alert History
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_PATH = REPO_ROOT / "deploy" / "platform" / "observability" / "grafana" / "dashboards" / "01-command-center.json"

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


def build_dashboard() -> dict:
    """Build the complete Master Command Center dashboard dictionary."""
    # Row 0 — Always visible ("Above the Fold")
    row0_panels: list[dict] = [
        _stat(
            1,
            "Cluster Health",
            {"h": 4, "w": 4, "x": 0, "y": 0},
            [_prom_target("A", 'count(count by (k8s_cluster_name) (up{k8s_cluster_name=~"$cluster"} == 1))', instant=True)],
            unit="short",
            thresholds=[{"color": "red", "value": None}, {"color": "yellow", "value": 2}, {"color": "green", "value": 3}],
        ),
        _stat(
            2,
            "SLO Error Budget",
            {"h": 4, "w": 4, "x": 4, "y": 0},
            [
                _prom_target(
                    "A",
                    '100 * (1 - (sum(slo:requests_error:ratio_rate28d{slo="teastore-webui-availability"}) / (1 - 0.995)))',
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
            {"h": 4, "w": 4, "x": 8, "y": 0},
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
            {"h": 4, "w": 4, "x": 12, "y": 0},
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
        {
            "id": 5,
            "type": "bargauge",
            "title": "RAM / 20GB",
            "datasource": DS_PROM,
            "gridPos": {"h": 4, "w": 4, "x": 16, "y": 0},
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
            6,
            "Certs & Firing",
            {"h": 4, "w": 4, "x": 20, "y": 0},
            [
                _prom_target("A", 'count(ALERTS{alertstate="firing",severity="critical"}) or vector(0)', legend="Critical", instant=True),
                _prom_target(
                    "B",
                    'min((certmanager_certificate_expiration_timestamp_seconds - time()) / 86400)',
                    legend="Min Cert Days",
                    instant=True,
                ),
            ],
            unit="short",
            thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 3}],
        ),
        _ts(
            7,
            "Traffic & Errors",
            {"h": 7, "w": 12, "x": 0, "y": 4},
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
            8,
            "Latency P50/P95/P99",
            {"h": 7, "w": 12, "x": 12, "y": 4},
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
        {
            "id": 9,
            "type": "bargauge",
            "title": "CPU & RAM %",
            "datasource": DS_PROM,
            "gridPos": {"h": 6, "w": 12, "x": 0, "y": 11},
            "targets": [
                _prom_target(
                    "A",
                    '100 * sum by (k8s_cluster_name) (k8s_node_cpu_utilization{k8s_cluster_name=~"$cluster"})',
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
            "id": 10,
            "type": "table",
            "title": "Active Firing Alerts",
            "datasource": DS_PROM,
            "gridPos": {"h": 6, "w": 12, "x": 12, "y": 11},
            "targets": [
                _prom_target(
                    "A",
                    'ALERTS{alertstate="firing",k8s_cluster_name=~"$cluster"}',
                    instant=True,
                )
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

    # Row 1 (Collapsed) — Observability: Topology, Logs & Traces
    row1 = _row(
        100,
        "Observability — Topology, Logs & Traces",
        17,
        [
            {
                "id": 101,
                "type": "nodeGraph",
                "title": "Service Topology",
                "datasource": DS_TEMPO,
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 18},
                "targets": [{"datasource": DS_TEMPO, "refId": "A", "queryType": "serviceMap"}],
                "fieldConfig": {"defaults": {}, "overrides": []},
            },
            _ts(
                102,
                "Log Error Rate",
                {"h": 8, "w": 12, "x": 12, "y": 18},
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
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 26},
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
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": 26},
                "targets": [
                    {
                        "datasource": DS_TEMPO,
                        "refId": "A",
                        "queryType": "traceqlSearch",
                        "limit": 20,
                        "filters": [{"id": "duration", "operator": ">", "scope": "span", "tag": "duration", "value": ["500ms"]}],
                    }
                ],
                "fieldConfig": {"defaults": {"unit": "ms"}, "overrides": []},
            },
        ],
    )

    # Row 2 (Collapsed) — Infrastructure, OTel Pipeline & Database
    row2 = _row(
        200,
        "Infrastructure, OTel Pipeline & Database",
        18,
        [
            _ts(
                201,
                "Host CPU & Disk",
                {"h": 7, "w": 12, "x": 0, "y": 19},
                [
                    _prom_target("A", 'avg by (k8s_cluster_name) (k8s_node_cpu_utilization{k8s_cluster_name=~"$cluster"}) * 100', legend="{{k8s_cluster_name}} CPU%"),
                    _prom_target("B", 'sum by (k8s_cluster_name) (rate(system_network_io_bytes_total{k8s_cluster_name=~"$cluster"}[5m]))', legend="{{k8s_cluster_name}} Net B/s"),
                ],
                unit="short",
            ),
            _ts(
                202,
                "OTel Dropped & Refused",
                {"h": 7, "w": 12, "x": 12, "y": 19},
                [
                    _prom_target("A", 'sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans_total[5m]))', legend="{{k8s_cluster_name}} failed spans"),
                    _prom_target("B", 'sum by (k8s_cluster_name) (rate(otelcol_processor_refused_spans_total[5m]))', legend="{{k8s_cluster_name}} refused spans"),
                ],
                unit="ops",
            ),
            _ts(
                203,
                "JVM Heap Usage",
                {"h": 7, "w": 12, "x": 0, "y": 26},
                [
                    _prom_target(
                        "A",
                        'sum by (service_name) (jvm_memory_used_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"})',
                        legend="{{service_name}} heap",
                    )
                ],
                unit="bytes",
            ),
            _ts(
                204,
                "MySQL Ops & Locks",
                {"h": 7, "w": 12, "x": 12, "y": 26},
                [
                    _prom_target("A", 'sum by (command) (rate(mysql_commands_total[5m]))', legend="{{command}}"),
                    _prom_target("B", 'sum(rate(mysql_locks_total[5m]))', legend="locks/s"),
                ],
                unit="ops",
            ),
        ],
    )

    # Row 3 (Collapsed) — Governance: SLO Burn Rate, DevSecOps SARIF & Alert History
    row3 = _row(
        300,
        "Governance — SLO Burn Rate & DevSecOps SARIF",
        19,
        [
            _ts(
                301,
                "Pyrra Burn Rate",
                {"h": 7, "w": 12, "x": 0, "y": 20},
                [
                    _prom_target("A", 'slo:requests_error:ratio_rate5m{slo=~"teastore-webui-.*"} / (1 - 0.995)', legend="{{slo}} 5m burn"),
                    _prom_target("B", 'slo:requests_error:ratio_rate1h{slo=~"teastore-webui-.*"} / (1 - 0.995)', legend="{{slo}} 1h burn"),
                ],
                unit="short",
                thresholds=[{"color": "green", "value": None}, {"color": "red", "value": 14.4}],
                time_from="28d",
            ),
            _stat(
                302,
                "SARIF Open Findings",
                {"h": 7, "w": 6, "x": 12, "y": 20},
                [
                    _loki_target(
                        "A",
                        'count(sum by (tool_name, run_id, fingerprint) (count_over_time({job="cicd-security",branch="main"} | json [7d])))',
                    )
                ],
                unit="short",
                thresholds=[{"color": "green", "value": None}, {"color": "yellow", "value": 1}, {"color": "red", "value": 5}],
                time_from="7d",
                ds=DS_LOKI,
            ),
            _stat(
                303,
                "Spoke Cert Expiry",
                {"h": 7, "w": 6, "x": 18, "y": 20},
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
                "id": 304,
                "type": "table",
                "title": "SARIF Security Findings",
                "datasource": DS_LOKI,
                "timeFrom": "7d",
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 27},
                "targets": [
                    _loki_target(
                        "A",
                        '{job="cicd-security",branch="main"} | json | line_format "{{.run_id}} | {{.tool_name}} | {{.severity}} | {{.rule_id}} | {{.file_path}}:{{.line}}"',
                    )
                ],
                "fieldConfig": {"defaults": {}, "overrides": []},
            },
            {
                "id": 305,
                "type": "logs",
                "title": "Alert History (90d)",
                "datasource": DS_LOKI,
                "timeFrom": "28d",
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": 27},
                "targets": [
                    _loki_target("A", '{job="alertmanager-history"} | json')
                ],
                "options": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True},
            },
        ],
    )

    return {
        "uid": "multicloud-command-center",
        "title": "01 - Multi-Cloud Command Center",
        "tags": ["multicloud", "command-center", "slo", "devsecops"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "1m",
        "time": {"from": "now-1h", "to": "now"},
        "templating": {
            "list": [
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
                    "name": "env",
                    "type": "query",
                    "datasource": DS_PROM,
                    "query": {"query": 'label_values(up{deployment_environment_name!=""}, deployment_environment_name)', "refId": "StandardVariableQuery"},
                    "includeAll": True,
                    "multi": False,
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
        },
        "panels": [*row0_panels, row1, row2, row3],
    }


def validate_dashboard(dash: dict) -> list[str]:
    """Validate all ADR §5.2 dashboard invariants."""
    errors: list[str] = []
    if dash.get("uid") != "multicloud-command-center":
        errors.append("Dashboard uid must be 'multicloud-command-center'")
    if dash.get("title") != "01 - Multi-Cloud Command Center":
        errors.append("Dashboard title must be '01 - Multi-Cloud Command Center'")

    vars_map = {v["name"]: v for v in dash.get("templating", {}).get("list", [])}
    cluster_q = json.dumps(vars_map.get("cluster", {}).get("query", ""))
    if "traces_spanmetrics_calls_total" in cluster_q:
        errors.append("$cluster variable must not depend on traces_spanmetrics_calls_total")

    collapsed_rows = [p for p in dash.get("panels", []) if p.get("type") == "row" and p.get("collapsed") is True]
    if len(collapsed_rows) != 3:
        errors.append(f"Expected 3 lazy-loaded collapsed rows (Row 1/2/3), found {len(collapsed_rows)}")

    all_panels: list[dict] = []
    for p in dash.get("panels", []):
        if p.get("type") == "row":
            all_panels.extend(p.get("panels", []))
        else:
            all_panels.append(p)

    for p in all_panels:
        if p.get("type") == "piechart":
            errors.append(f"Pie chart forbidden (panel '{p.get('title')}')")
        interp = p.get("fieldConfig", {}).get("defaults", {}).get("custom", {}).get("lineInterpolation")
        if p.get("type") == "timeseries" and interp != "linear":
            errors.append(f"Time series '{p.get('title')}' must use lineInterpolation='linear' (found: {interp})")

    blob = json.dumps(dash)
    for required_token in ("cicd-security", "run_id", "alertmanager-history", "certmanager_certificate_expiration_timestamp_seconds"):
        if required_token not in blob:
            errors.append(f"Missing required governance query token: {required_token}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or verify 01-command-center.json")
    parser.add_argument("--check", action="store_true", help="Verify committed JSON matches generator and ADR rules")
    args = parser.parse_args()

    dash = build_dashboard()
    errs = validate_dashboard(dash)
    if errs:
        for e in errs:
            print(f"[ERROR] {e}", file=sys.stderr)
        return 1

    rendered = json.dumps(dash, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if not DASHBOARD_PATH.is_file():
            print(f"[ERROR] Missing {DASHBOARD_PATH}", file=sys.stderr)
            return 1
        actual = DASHBOARD_PATH.read_text(encoding="utf-8")
        if actual != rendered:
            print(f"[ERROR] {DASHBOARD_PATH} is out of date. Re-run generate_command_center_dashboard.py.", file=sys.stderr)
            return 1
        print(f"[OK] {DASHBOARD_PATH.name} verified (0 smooth, 0 piechart, 3 collapsed rows, $cluster decoupled).")
        return 0

    DASHBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    DASHBOARD_PATH.write_text(rendered, encoding="utf-8")
    print(f"[OK] Generated {DASHBOARD_PATH} ({len(rendered.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
