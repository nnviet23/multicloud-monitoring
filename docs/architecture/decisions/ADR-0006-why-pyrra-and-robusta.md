# ADR-0006: Why Pyrra and Robusta for SLOs and Smart Alerting

## Status
Accepted

## Context
Static threshold alerts cause severe alert fatigue during brief traffic spikes while missing slow error-budget burns. Raw Alertmanager notifications also lack pod logs, Kubernetes events, and Grafana deep links, lengthening MTTR during multi-cluster incidents.

## Decision
We adopt **Pyrra (`v0.10.2`, chart `1.16.1`)** for declarative Google SRE SLO-as-Code, **Alertmanager (`v0.35.1`, chart `2.5.3`)** with `utf8-strict-mode`, and **Robusta (`0.53.0`, chart `0.53.0`)** for automated alert enrichment:
- **Pyrra Dual-Pattern SLOs (`deploy/platform/slo/pyrra/slos/teastore-slos.yaml`):** Generates multi-window, multi-burn-rate `PrometheusRule` CRDs (`configMapMode.enabled: false`, querying `http://thanos-query.monitoring.svc.cluster.local:9090`), with Pattern A (`alerting.disabled: true`) for Grafana SLO dashboards and Pattern B (`grouping: [k8s_cluster_name, service_name]`) for burn-rate alerts.
- **Alertmanager Routing & Inhibition (`deploy/platform/alerting/alertmanager/values.yaml`):** Routes `Watchdog|InfoInhibitor` to `null`, applies `inhibit_rules` (critical->warning, `KubernetesNodeNotReady`, `MysqlDown`, `OpentelemetryCollectorDown`), and dispatches webhooks to `http://robusta-runner.monitoring.svc.cluster.local/api/alerts` (port `80` -> `5000`).
- **Robusta Runner + Forwarder (`deploy/platform/alerting/robusta/values.yaml`):** Enriches Hub and Spoke alerts using Thanos graphs, logs/events, and Grafana `http://localhost:3000` deep links (`04-slo-detail`, `06-events`, `08-database`) before routing to Telegram (`TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` from `robusta-secrets`). Guardrailed `OOMKilled` incidents can dispatch `.github/workflows/auto-remediate.yml` to open validated PRs (capped at `2048Mi`).
- **Modular Alert Rules (`deploy/platform/observability/prometheus/rules/`):** Eight `PrometheusRule` CRDs (`01-host-rules.yaml` through `08-opentelemetry-collector-rules.yaml`), validated via `promtool check rules`.

## Alternatives Considered
- **Hand-written Multi-Burn-Rate PromQL:** Error-prone and inconsistent across services.
- **Sloth:** Capable SLO generator, but Pyrra provides a built-in SLO UI and native `ServiceLevelObjective` CRD integration.
- **Plain Alertmanager without Robusta:** Lacks automated graph/log enrichment and Telegram playbook routing.

## Consequences
- **Positive:** Alerts focus on error-budget burn; enriched Telegram notifications and deep links cut triage time; `utf8-strict-mode` + inhibition prevent alert storms.
- **Negative:** Robusta Runner + Forwarder consume 448Mi RAM requests (`384Mi` runner + `64Mi` kubewatch) on `hub-k3d` and require `robusta-secrets` to be sealed before Alertmanager notifications deliver to Telegram.
