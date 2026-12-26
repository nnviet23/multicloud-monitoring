from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime, timezone

import requests
from robusta.api import (
    ActionParams,
    FileBlock,
    MarkdownBlock,
    PrometheusKubernetesAlert,
    action,
)

from .grafana_links import (
    build_d06_url,
    build_explore_url,
    extract_promql_from_generator_url,
    resolve_time_window,
)

_LOGGER = logging.getLogger(__name__)
_DEFAULT_GRAFANA_URL = "http://127.0.0.1:3000"
_ALERT_LABELS_FILENAME = "Alert labels.txt"

_REDACT_PATTERNS = [
    re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer\s+)?[^\s,;\"']+"),
    re.compile(r"(?i)(cookie\s*[:=]\s*)[^\n\r;]+"),
    re.compile(r"(?i)((?:password|passwd|token|api_?key|secret)\s*[:=]\s*)[^\s,;\"']+"),
]

_ERROR_REGEX = r'(?i)(ERROR|Exception|OOMKill|FATAL|refused|timeout|500)'


class IncidentEnrichmentParams(ActionParams):
    loki_url: str = "http://loki.monitoring.svc.cluster.local:3100"
    limit: int = 50
    lookback_minutes: int = 20
    mode: str = "default"
    runbook: str = ""
    workflow: str = ".github/workflows/remediate.yml"
    dashboard_label: str = "D06"


def _escape_logql(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _redact_line(line: str) -> str:
    redacted = line
    for pat in _REDACT_PATTERNS:
        redacted = pat.sub(r"\1[REDACTED]", redacted)
    return redacted


def _safe_inline_code(text: str) -> str:
    """Wrap text in a Markdown code span safe for backticks inside Telegram."""
    cleaned = text.replace("\n", " ").strip()
    if "`" not in cleaned:
        return f"`{cleaned}`"
    fence = "``"
    while fence in cleaned:
        fence += "`"
    return f"{fence} {cleaned} {fence}"


def _build_selector(labels: dict[str, str]) -> str | None:
    """Build a scoped LogQL selector using ONLY Loki index labels.

    Never maps Prometheus `job` to Loki `service_name` to avoid mismatched
    streams on infrastructure alerts (OTelCollectorDown, PrometheusTargetDown, etc.).
    """
    parts: list[str] = []
    cluster = str(labels.get("k8s_cluster_name", "")).strip()
    namespace = str(labels.get("k8s_namespace_name") or labels.get("namespace", "")).strip()
    deployment = str(labels.get("k8s_deployment_name", "")).strip()
    daemonset = str(labels.get("k8s_daemonset_name", "")).strip()
    service = str(labels.get("service_name", "")).strip()

    if cluster:
        parts.append(f'k8s_cluster_name="{_escape_logql(cluster)}"')
    if namespace:
        parts.append(f'k8s_namespace_name="{_escape_logql(namespace)}"')
    if service:
        parts.append(f'service_name="{_escape_logql(service)}"')
    elif deployment:
        parts.append(f'k8s_deployment_name="{_escape_logql(deployment)}"')
    elif daemonset:
        parts.append(f'k8s_daemonset_name="{_escape_logql(daemonset)}"')

    if not parts:
        return None
    return "{" + ", ".join(parts) + "}"


def _query_loki(
    loki_url: str,
    query: str,
    limit: int,
    lookback_minutes: int,
) -> tuple[str, list[str]]:
    end_ns = time.time_ns()
    start_ns = end_ns - int(lookback_minutes * 60 * 1_000_000_000)
    try:
        resp = requests.get(
            f"{loki_url.rstrip('/')}/loki/api/v1/query_range",
            params={
                "query": query,
                "start": str(start_ns),
                "end": str(end_ns),
                "limit": str(limit),
                "direction": "backward",
            },
            timeout=10,
        )
        resp.raise_for_status()
        streams = resp.json().get("data", {}).get("result", [])
    except requests.Timeout:
        return "TIMEOUT", []
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning("Loki query failed (%s): %s", type(exc).__name__, exc)
        return "ERROR", []

    entries: list[tuple[int, str]] = []
    for stream in streams:
        for ts_str, line in stream.get("values", []):
            try:
                ts_ns = int(ts_str)
            except (TypeError, ValueError):
                ts_ns = 0
            entries.append((ts_ns, _redact_line(str(line))))
    entries.sort(key=lambda item: item[0], reverse=True)
    formatted: list[str] = []
    for ts_ns, line in entries[:limit]:
        ts_sec = ts_ns / 1_000_000_000 if ts_ns else 0.0
        ts_fmt = datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime(  # noqa: UP017
            "%Y-%m-%d %H:%M:%S UTC"
        )
        formatted.append(f"[{ts_fmt}] {line}")
    if not formatted:
        return "EMPTY", []
    return "SUCCESS", formatted


def _strip_alert_labels_enrichment(alert: PrometheusKubernetesAlert) -> int:
    """Remove `Alert labels.txt` FileBlock from Finding.enrichments.

    Preserves all other blocks (`*.png` graphs, `recent-error-logs.txt`,
    `oom-diagnostics.txt`) and drops any Enrichment whose blocks become empty.
    """
    finding = getattr(alert, "finding", None)
    enrichments = getattr(finding, "enrichments", None)
    if not enrichments:
        return 0

    removed = 0
    kept_enrichments = []
    for enrichment in enrichments:
        blocks = getattr(enrichment, "blocks", None)
        if not blocks:
            kept_enrichments.append(enrichment)
            continue
        new_blocks = []
        for blk in blocks:
            if getattr(blk, "filename", None) == _ALERT_LABELS_FILENAME:
                removed += 1
                continue
            new_blocks.append(blk)
        if new_blocks:
            enrichment.blocks = new_blocks
            kept_enrichments.append(enrichment)

    finding.enrichments = kept_enrichments
    return removed


def _format_started_utc(starts_at: datetime | str | None) -> str:
    if starts_at is None:
        return "Not available"
    if isinstance(starts_at, datetime):
        dt = starts_at if starts_at.tzinfo is not None else starts_at.replace(tzinfo=timezone.utc)  # noqa: UP017
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")  # noqa: UP017
    text = str(starts_at).strip()
    if not text:
        return "Not available"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return str(starts_at)
    dt = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)  # noqa: UP017
    if dt.year <= 1970:
        return "Not available"
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")  # noqa: UP017


def _format_markdown_summary(
    *,
    alert_name: str,
    severity: str,
    status: str,
    labels: dict[str, str],
    annotations: dict[str, str],
    starts_at: datetime | str | None,
    promql: str | None,
    loki_status: str,
    loki_lines: int,
    loki_filename: str | None,
    lookback_minutes: int,
    explore_url: str | None,
    explore_mode: str,
    d06_url: str,
    runbook: str,
    workflow: str,
) -> str:
    status_upper = "RESOLVED" if str(status).lower() == "resolved" else "FIRING"
    sev_upper = str(severity or "UNKNOWN").upper()
    icon = "✅" if status_upper == "RESOLVED" else "🚨"

    meta_parts: list[str] = []
    cluster = str(labels.get("k8s_cluster_name", "")).strip()
    namespace = str(labels.get("k8s_namespace_name") or labels.get("namespace", "")).strip()
    service = str(labels.get("service_name", "")).strip()
    pod = str(labels.get("k8s_pod_name") or labels.get("pod", "")).strip()
    client_ip = str(labels.get("client_ip", "")).strip()
    if cluster:
        meta_parts.append(f"Cluster: `{cluster}`")
    if namespace:
        meta_parts.append(f"Namespace: `{namespace}`")
    if service:
        meta_parts.append(f"Service: `{service}`")
    if pod:
        meta_parts.append(f"Pod: `{pod}`")
    if client_ip:
        meta_parts.append(f"Client IP: `{client_ip}`")

    lines = [f"{icon} [{sev_upper}] {alert_name} — {status_upper}", ""]
    if meta_parts:
        lines.append("• " + " | ".join(meta_parts))
    lines.append(f"• Started: `{_format_started_utc(starts_at)}`")

    summary = str(annotations.get("summary") or annotations.get("description") or "").strip()
    if summary:
        lines.extend(["", "📋 Summary:", summary])

    lines.extend(["", "🔍 Evidence:"])
    if promql:
        lines.append(f"• PromQL: {_safe_inline_code(promql)}")
    else:
        lines.append("• PromQL: N/A (LogQL-backed alert)")

    if loki_filename:
        lines.append(
            f"• Loki Logs: `{loki_status}` ({loki_lines} lines, last {lookback_minutes}m)"
            f" — attached `{loki_filename}`"
        )
    else:
        lines.append(f"• Loki Logs: `{loki_status}`")

    lines.extend(["", "🔗 Investigate in Grafana:"])
    if explore_url:
        label = "Open PromQL in Grafana Explore" if explore_mode == "PromQL" else "Open LogQL in Grafana Explore"
        lines.append(f"• [{label}]({explore_url})")
    else:
        lines.append("• Explore: N/A (insufficient labels)")
    lines.append(f"• [Open D06 Incident Dashboard]({d06_url})")

    hitl_parts: list[str] = []
    if runbook:
        hitl_parts.append(f"Runbook: `{runbook}`")
    if workflow:
        hitl_parts.append(f"Action: `{workflow}` (`workflow_dispatch`)")
    if hitl_parts:
        lines.extend(["", "🛠️ Response (HITL):", "• " + " | ".join(hitl_parts)])

    return "\n".join(lines)


@action
def incident_enrichment_action(
    alert: PrometheusKubernetesAlert,
    params: IncidentEnrichmentParams,
) -> None:
    """Unified enrichment action: single Loki query, redaction, label strip & Telegram summary."""
    raw_alert = getattr(alert, "alert", None)
    labels = getattr(raw_alert, "labels", None) or {}
    annotations = getattr(raw_alert, "annotations", None) or {}
    status = getattr(raw_alert, "status", None) or "firing"
    starts_at = getattr(raw_alert, "startsAt", None)
    ends_at = getattr(raw_alert, "endsAt", None)
    generator_url = getattr(raw_alert, "generatorURL", None)

    alert_name = str(labels.get("alertname", "UnknownAlert"))
    severity = str(labels.get("severity", "unknown"))
    cluster = str(labels.get("k8s_cluster_name", "")).strip()
    namespace = str(labels.get("k8s_namespace_name") or labels.get("namespace", "")).strip()
    service = str(labels.get("service_name", "")).strip()
    pod = str(labels.get("k8s_pod_name") or labels.get("pod", "")).strip()

    grafana_base_url = (os.environ.get("GRAFANA_EXTERNAL_URL") or _DEFAULT_GRAFANA_URL).strip()
    time_from, time_to = resolve_time_window(starts_at, ends_at, status, lookback_minutes=15)
    promql = extract_promql_from_generator_url(generator_url)
    d06_url = build_d06_url(grafana_base_url, labels, time_from, time_to)

    loki_status = "SKIPPED"
    loki_line_count = 0
    loki_filename: str | None = None
    used_logql: str | None = None

    try:
        if params.mode == "oom" or alert_name in ("HubPodOOMKilled", "SpokePodOOMKilled"):
            ev_parts: list[str] = []
            if cluster:
                ev_parts.append(f'k8s_cluster_name="{_escape_logql(cluster)}"')
            ev_parts.append('service_name="otel-collector-spoke"')
            ev_query = (
                "{" + ", ".join(ev_parts) + '} | json | object_reason=~"(?i)OOMKill(ing|ed)"'
            )
            ev_status, ev_lines = _query_loki(
                params.loki_url, ev_query, 10, params.lookback_minutes
            )

            app_parts: list[str] = []
            if cluster:
                app_parts.append(f'k8s_cluster_name="{_escape_logql(cluster)}"')
            if namespace:
                app_parts.append(f'k8s_namespace_name="{_escape_logql(namespace)}"')
            if service:
                app_parts.append(f'service_name="{_escape_logql(service)}"')
            if not app_parts:
                app_status = "SKIPPED"
                app_query = "(insufficient labels for scoped log query)"
                app_lines: list[str] = []
                app_text = "insufficient labels for scoped log query"
            else:
                app_query = "{" + ", ".join(app_parts) + "}"
                if pod:
                    app_query += f' | k8s_pod_name="{_escape_logql(pod)}"'
                app_status, app_lines = _query_loki(
                    params.loki_url, app_query, 40, params.lookback_minutes
                )
                app_text = "\n".join(app_lines) if app_lines else f"(status={app_status})"

            ev_text = "\n".join(ev_lines) if ev_lines else f"(status={ev_status})"
            body = (
                f"Dashboard (D06): {d06_url}\n\n"
                "=== K8s OOM Events (up to 10) ===\n"
                f"Status: {ev_status}\n"
                f"Query: {ev_query}\n"
                f"{ev_text}\n\n"
                "=== Workload Pre-Kill Logs (up to 40) ===\n"
                f"Status: {app_status}\n"
                f"Query: {app_query}\n"
                f"{app_text}\n"
            )
            loki_filename = "oom-diagnostics.txt"
            loki_line_count = len(ev_lines) + len(app_lines)
            loki_status = ev_status if ev_status != "EMPTY" else app_status
            used_logql = ev_query
            alert.add_enrichment([FileBlock(filename=loki_filename, contents=body.encode("utf-8"))])
        else:
            selector = _build_selector(labels)
            if selector is None:
                loki_status = "SKIPPED (insufficient labels)"
            else:
                primary_query = f'{selector} |~ "{_ERROR_REGEX}"'
                status_q, log_lines = _query_loki(
                    params.loki_url, primary_query, params.limit, params.lookback_minutes
                )
                used_query = primary_query
                if status_q == "EMPTY":
                    used_query = selector
                    status_q, log_lines = _query_loki(
                        params.loki_url, selector, params.limit, params.lookback_minutes
                    )
                loki_status = status_q
                loki_line_count = len(log_lines)
                used_logql = used_query
                log_text = "\n".join(log_lines) if log_lines else f"(status={status_q})"
                body = (
                    f"Status: {status_q}\n"
                    f"Dashboard (D06): {d06_url}\n"
                    f"Query: {used_query}\n"
                    f"Lines: {loki_line_count}\n\n"
                    f"{log_text}\n"
                )
                loki_filename = "recent-error-logs.txt"
                alert.add_enrichment(
                    [FileBlock(filename=loki_filename, contents=body.encode("utf-8"))]
                )
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning("incident_enrichment_action Loki step failed: %s", exc)
        loki_status = "ERROR"

    _strip_alert_labels_enrichment(alert)

    explore_url, explore_mode = build_explore_url(
        grafana_base_url,
        promql=promql,
        logql=used_logql,
        time_from=time_from,
        time_to=time_to,
    )
    summary_md = _format_markdown_summary(
        alert_name=alert_name,
        severity=severity,
        status=status,
        labels=labels,
        annotations=annotations,
        starts_at=starts_at,
        promql=promql,
        loki_status=loki_status,
        loki_lines=loki_line_count,
        loki_filename=loki_filename,
        lookback_minutes=params.lookback_minutes,
        explore_url=explore_url,
        explore_mode=explore_mode,
        d06_url=d06_url,
        runbook=params.runbook,
        workflow=params.workflow,
    )
    alert.add_enrichment([MarkdownBlock(summary_md)])
