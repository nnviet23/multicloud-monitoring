from __future__ import annotations

import json
import urllib.parse
from datetime import datetime, timezone

_D06_PATH = "/d/multicloud-incident-investigation/06-incident-investigation"
_RESOLVED_END_BUFFER_MS = 5 * 60 * 1000


def _parse_timestamp(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)  # noqa: UP017
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)  # noqa: UP017


def extract_promql_from_generator_url(generator_url: str | None) -> str | None:
    """Extract Prometheus g0.expr query expression from Alertmanager generatorURL."""
    if not generator_url:
        return None
    try:
        parsed = urllib.parse.urlparse(str(generator_url))
        qs = urllib.parse.parse_qs(parsed.query)
    except ValueError:
        return None
    expr_list = qs.get("g0.expr")
    if not expr_list:
        return None
    expr = expr_list[0].strip()
    return expr or None


def resolve_time_window(
    starts_at: datetime | str | None,
    ends_at: datetime | str | None,
    status: str,
    lookback_minutes: int = 15,
) -> tuple[str, str]:
    """Return Grafana (from, to) values.

    For RESOLVED alerts, only use endsAt when year > 1970 and end_ms > start_ms,
    adding a +5m buffer so recovery is visible on Grafana graphs.
    """
    start_dt = _parse_timestamp(starts_at)
    if start_dt is None or start_dt.year <= 1970:
        return f"now-{lookback_minutes}m", "now"

    start_ms = int(start_dt.timestamp() * 1000)
    from_ms = str(start_ms - int(lookback_minutes * 60 * 1000))

    if str(status).lower() == "resolved":
        end_dt = _parse_timestamp(ends_at)
        if end_dt is not None and end_dt.year > 1970:
            end_ms = int(end_dt.timestamp() * 1000)
            if end_ms > start_ms:
                return from_ms, str(end_ms + _RESOLVED_END_BUFFER_MS)

    return from_ms, "now"


def build_explore_url(
    base_url: str,
    *,
    promql: str | None,
    logql: str | None,
    time_from: str,
    time_to: str,
) -> tuple[str | None, str]:
    """Build a Grafana Explore URL pre-filled with PromQL (preferred) or LogQL."""
    if promql:
        ds_uid = "prometheus"
        ds_type = "prometheus"
        expr = promql
        mode_label = "PromQL"
    elif logql:
        ds_uid = "loki"
        ds_type = "loki"
        expr = logql
        mode_label = "LogQL"
    else:
        return None, "N/A"

    panes = {
        "a": {
            "datasource": ds_uid,
            "queries": [
                {
                    "refId": "A",
                    "expr": expr,
                    "datasource": {"type": ds_type, "uid": ds_uid},
                }
            ],
            "range": {"from": time_from, "to": time_to},
        }
    }
    query = urllib.parse.urlencode(
        {"schemaVersion": "1", "panes": json.dumps(panes, separators=(",", ":"))}
    )
    return f"{base_url.rstrip('/')}/explore?{query}", mode_label


def build_d06_url(
    base_url: str,
    labels: dict[str, str],
    time_from: str,
    time_to: str,
) -> str:
    """Build URL to Dashboard D06 (06-incident-investigation), omitting empty vars."""
    params: dict[str, str] = {"from": time_from, "to": time_to}
    mapping = {
        "var-cluster": labels.get("k8s_cluster_name", ""),
        "var-namespace": labels.get("k8s_namespace_name") or labels.get("namespace", ""),
        "var-service": labels.get("service_name") or labels.get("app", ""),
        "var-pod": labels.get("k8s_pod_name") or labels.get("pod", ""),
    }
    for key, val in mapping.items():
        cleaned = str(val).strip()
        if cleaned:
            params[key] = cleaned
    return f"{base_url.rstrip('/')}{_D06_PATH}?{urllib.parse.urlencode(params)}"
