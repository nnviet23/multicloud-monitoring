---
title: "Observability Contract: TeaStore Multi-Cloud Platform"
doc_id: OBC-TEASTORE-AI-V1
status: approved
created: 2026-11-28
last_modified: 2026-11-28
owner: "Platform & AIOps Engineering Team"
approver: "SRE / Platform Lead"
---

# Observability Contract — TeaStore Multi-Cloud Platform

## 1. Service Context

| Field | Value |
|---|---|
| **Service Name** | TeaStore Microservices (`aws-k3d` compute, `azure-k3d` persistence) |
| **Owner** | Platform & AIOps Engineering Team |
| **Environments** | Local k3d multi-cluster lab (`aws-k3d`, `azure-k3d`, `hub-k3d`) |
| **Dependencies** | TeaStore WebUI/Auth/Recommender/Image/Registry (`aws-k3d`), TeaStore Persistence & MySQL (`azure-k3d`), OpenTelemetry Collector Edge & Hub Gateways, Thanos Query/Sidecar, Grafana Loki, Grafana Tempo, Pyrra, Robusta + Telegram |
| **SLO reference** | Pyrra SLO-as-Code manifests in `deploy/platform/slo/pyrra/slos/` (`slo-teastore-availability` 99.5%, `slo-teastore-latency` p99 < 1500ms) |

## 2. Signals Required

Every service must emit all three signals before workload traffic is accepted.

### 2.1 Metrics

| Metric | Type | Name | Definition |
|---|---|---|---|
| Request rate | Counter | `traces_spanmetrics_calls_total` / `http_server_requests_seconds_count` | Label set: `service_name`, `k8s_cluster_name`, `cloud_provider`, `deployment_environment_name`, `status_code` |
| Error rate | Counter | `traces_spanmetrics_calls_total{status_code="STATUS_CODE_ERROR"}` | HTTP 5xx and unhandled exception spans |
| Latency | Histogram | `traces_spanmetrics_duration_milliseconds_bucket` | Buckets covering 10ms to 10000ms; p50, p95, p99 consumed by Pyrra & Grafana |
| Saturation | Gauge | `container_cpu_usage_seconds_total`, `container_memory_working_set_bytes` | Pod CPU/memory saturation |
| Service Graph | Counter | `traces_service_graph_request_total` | Pre-aggregated at Hub OTel Gateway via `servicegraphconnector` |

- **Scrape endpoint:** `/metrics` on `:8888`/`:8889` (OTel Collectors), scraped by Prometheus/Thanos on `hub-k3d`.

### 2.2 Logs

- **Format:** Structured JSON with `timestamp`, `level`, `service.name`, `trace_id`, `span_id`, and canonical OTel resource attributes (`k8s.cluster.name`, `cloud.provider`, `deployment.environment.name`).
- **Shipping:** Spoke OTel Collector DaemonSet (`filelog` receiver) -> mTLS 1.3 OTLP -> Hub OTel Gateway -> Grafana Loki.
- **Retention requirement:** Hot tier 7 days in local Loki PVC; cold/archive tier deferred to object-store S3/MinIO in production overlay.
- **Sensitive data:** Never log credentials, private keys, kubeconfigs, Telegram bot tokens, or unredacted PII/session cookies.

### 2.3 Traces

- **Instrumentation:** OpenTelemetry Java Agent auto-instrumentation on TeaStore services.
- **Context propagation:** W3C TraceContext (`traceparent`, `tracestate`) across all outbound HTTP/JDBC calls, including cross-cluster `aws-k3d` -> `azure-k3d` WAN calls.
- **Sampling:** **Phương án A** — Edge `filter/drop_noise` drops health probes at Spoke; Edge collectors execute `tail_sampling` (100% errors, 100% traces >=1500ms, plus 20% probabilistic baseline); the Hub gateway does not sample, so servicegraph/spanmetrics see the full Edge-sampled stream.
- **Key spans:** HTTP entry (`teastore-webui`), inter-service RPC (`teastore-auth`, `teastore-recommender`), cross-cluster persistence (`teastore-persistence`), MySQL JDBC queries, and Tempo Trace RCA decomposition ($T_{\text{WAN}}, T_{\text{self}}, T_{\text{DB}}$).

## 3. Dashboards and Recording Rules

| Artifact | Name / Path in Git | Content |
|---|---|---|
| Service dashboard | `deploy/platform/observability/grafana/dashboards/` | RED panels (traffic, errors, latency, saturation), Service Graph topology |
| Recording rules | `deploy/platform/observability/prometheus/rules/` & Pyrra CRDs | Rate/error-duration derivations, SLO burn-rate expressions, anti-collision compound keys (`k8s_cluster_name`, `cloud_provider`) |
| Dashboard links | Grafana provisioned folder `Multi-Cloud Observability` | Cross-cluster dependency view linking `aws-k3d`, `azure-k3d`, and `hub-k3d` |

- **Dashboard-as-code requirement:** All dashboards and recording rules live in Git under `deploy/platform/slo/pyrra/slos/` and change via review, not ad-hoc UI edits.

## 4. Alerting and Error Budgets

| Alert | Condition (query) | Severity | Routing | Action |
|---|---|---|---|---|
| High error rate | `sum(rate(traces_spanmetrics_calls_total{status_code="STATUS_CODE_ERROR"}[5m])) by (k8s_cluster_name, service_name) / sum(rate(traces_spanmetrics_calls_total[5m])) by (k8s_cluster_name, service_name) > 0.05` | critical | Robusta -> Telegram Alert Sink (60s cooldown) | Triage via Tempo Trace RCA; check recent deployments |
| Latency p99 breach | `histogram_quantile(0.99, sum(rate(traces_spanmetrics_duration_milliseconds_bucket[5m])) by (le, k8s_cluster_name, service_name)) > 1500` | warning | Robusta -> Telegram Alert Sink | Inspect $T_{\text{WAN}}$ vs $T_{\text{DB}}$ breakdown |

- **Error budget policy applied:** Pyrra SLO error budget tracking (99.5% availability over 28d rolling window); budget burn > 2% triggers investigation.
- **Noise control:** `for: 2m` on Prometheus rules and `filter/drop_noise` at edge collectors.

## 5. Release and Verification Gate

| Gate | Requirement |
|---|---|
| Pre-release | `make validate-otel` passes; K8s manifests pass SRP & pinned-tag checks; dashboards and scrape targets healthy |
| Canary verification | Compare error rate (<1%) and p99 latency (<1500ms) against baseline during Locust ramp-up |
| Post-release | Verify all 3 signals (metrics in Thanos, logs in Loki, traces in Tempo) within 5 minutes of deployment |

- **Verification evidence:** Recorded in `docs/planning/progress.md` and `docs/planning/activity.md` with experiment IDs (`YYYYMMDD_<workload>_<scenario>_<runNN>`).

## 6. Ownership and Review

| Item | Value |
|---|---|
| **Observability owner** | Platform & AIOps Engineering Team |
| **Review cadence** | Quarterly or on ADR / architecture change |
| **Next review date** | 2027-02-28 |

### Sign-off

| Role | Name | Date |
|---|---|---|
| Service Owner | Platform & AIOps Engineering Team | 2026-11-28 |
| SRE / Platform Lead | SRE / Platform Lead | 2026-11-28 |

*This contract is part of the service's production readiness review and lives in Git next to the dashboards and rules it describes.*

## 6. Signal ↔ Schema ↔ Dashboard/Rule Mapping

Custom project telemetry is declared in [`schemas/model/`](../../schemas/model/) (Weaver registry, depends on upstream OTel SemConv `v1.45.0`). All other signals come from upstream SemConv, collector connectors/receivers, or third-party components and are mapped below. `tests/scripts/test_schema_dashboard_mapping.py` fails if a metric used by a dashboard or Prometheus rule is missing from this table.

### 6.1 Custom schema signals

| Signal | Kind | Schema file | Status |
|---|---|---|---|
| `teastore.db.lock_contention` | event | `schemas/model/teastore/events.yaml` | Planned; not yet emitted |
| `multicloud.pki.cert_synced` | event | `schemas/model/multicloud/events.yaml` | Planned; not yet emitted |
| `chaos.fault.injected` | event | `schemas/model/chaos/events.yaml` | Planned; not yet emitted |

### 6.2 Metrics used by dashboards and rules

| Prometheus metric | Emitter | Definition | Used in |
|---|---|---|---|
| `ALERTS` | Prometheus built-in | Prometheus | `01-overview.json`, `06-events.json` |
| `certmanager_acme_client_request_count` | cert-manager /metrics | cert-manager | `07-cert-manager-rules.yaml` |
| `certmanager_certificate_expiration_timestamp_seconds` | cert-manager /metrics | cert-manager | `07-cert-manager-rules.yaml` |
| `certmanager_certificate_ready_status` | cert-manager /metrics | cert-manager | `07-cert-manager-rules.yaml` |
| `container_memory_working_set_bytes` | kubelet cAdvisor (hub-k3d only) | kube-prometheus-stack | `08-opentelemetry-collector-rules.yaml` |
| `http_requests_total` | Thanos component /metrics | Thanos | `06-thanos-rules.yaml` |
| `http_server_request_duration_seconds_bucket` | OTel Java Agent (TeaStore pods) | upstream semconv v1.45.0 `http.server.request.duration` | `05-metrics.json` |
| `jvm_cpu_recent_utilization_ratio` | OTel Java Agent runtime metrics | upstream semconv v1.45.0 `jvm.*` | `04-jvm-rules.yaml`, `05-metrics.json` |
| `jvm_gc_duration_seconds_count` | OTel Java Agent runtime metrics | upstream semconv v1.45.0 `jvm.*` | `04-jvm-rules.yaml` |
| `jvm_gc_duration_seconds_sum` | OTel Java Agent runtime metrics | upstream semconv v1.45.0 `jvm.*` | `04-jvm-rules.yaml`, `05-metrics.json` |
| `jvm_memory_limit_bytes` | OTel Java Agent runtime metrics | upstream semconv v1.45.0 `jvm.*` | `04-jvm-rules.yaml`, `05-metrics.json` |
| `jvm_memory_used_bytes` | OTel Java Agent runtime metrics | upstream semconv v1.45.0 `jvm.*` | `04-jvm-rules.yaml`, `05-metrics.json` |
| `jvm_thread_count` | OTel Java Agent runtime metrics | upstream semconv v1.45.0 `jvm.*` | `04-jvm-rules.yaml` |
| `k8s_container_restarts` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml`, `05-metrics.json` |
| `k8s_deployment_available` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml` |
| `k8s_deployment_desired` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml` |
| `k8s_node_cpu_usage` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `05-metrics.json` |
| `k8s_node_memory_working_set_bytes` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `05-metrics.json` |
| `k8s_pod_cpu_usage` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `01-overview.json`, `05-metrics.json` |
| `k8s_pod_memory_working_set_bytes` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `01-overview.json`, `05-metrics.json`, `08-opentelemetry-collector-rules.yaml` |
| `k8s_statefulset_desired_pods` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml` |
| `k8s_statefulset_ready_pods` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml` |
| `k8s_volume_available_bytes` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml` |
| `k8s_volume_capacity_bytes` | Edge `kubeletstats` + `k8s_cluster` receivers | upstream semconv v1.45.0 `k8s.*` | `02-kubernetes-rules.yaml` |
| `kube_deployment_spec_replicas` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_deployment_status_replicas_available` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_node_status_condition` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_persistentvolumeclaim_status_phase` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_pod_container_status_last_terminated_reason` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_pod_container_status_restarts_total` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_pod_container_status_waiting` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_pod_container_status_waiting_reason` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_pod_status_phase` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_statefulset_replicas` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_statefulset_status_replicas_ready` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kube_statefulset_status_replicas_updated` | kube-state-metrics (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kubelet_volume_stats_available_bytes` | kubelet ServiceMonitor (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `kubelet_volume_stats_capacity_bytes` | kubelet ServiceMonitor (hub-k3d only) | kube-prometheus-stack | `02-kubernetes-rules.yaml` |
| `mysql_buffer_pool_data_pages` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `03-mysql-rules.yaml` |
| `mysql_buffer_pool_pages` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `08-database.json` |
| `mysql_handlers_total` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `08-database.json` |
| `mysql_locks_total` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `03-mysql-rules.yaml`, `08-database.json` |
| `mysql_operations_total` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `08-database.json` |
| `mysql_sorts_total` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `03-mysql-rules.yaml` |
| `mysql_threads` | Azure Edge `mysql` receiver (`01-configmap-mysql-receiver.yaml`) | collector `mysqlreceiver` metadata | `03-mysql-rules.yaml`, `08-database.json` |
| `node_boot_time_seconds` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `01-host-rules.yaml` |
| `node_filesystem_avail_bytes` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `01-host-rules.yaml` |
| `node_filesystem_size_bytes` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `01-host-rules.yaml` |
| `node_network_receive_drop_total` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `05-wan-network-rules.yaml` |
| `node_network_receive_errs_total` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `05-wan-network-rules.yaml` |
| `node_network_receive_packets_total` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `05-wan-network-rules.yaml` |
| `node_network_transmit_drop_total` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `05-wan-network-rules.yaml` |
| `node_network_transmit_errs_total` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `05-wan-network-rules.yaml` |
| `node_network_transmit_packets_total` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `05-wan-network-rules.yaml` |
| `node_vmstat_oom_kill` | prometheus-node-exporter (hub-k3d only) | kube-prometheus-stack | `01-host-rules.yaml` |
| `otelcol_exporter_enqueue_failed_spans` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `05-metrics.json`, `08-opentelemetry-collector-rules.yaml` |
| `otelcol_exporter_queue_capacity` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `08-opentelemetry-collector-rules.yaml` |
| `otelcol_exporter_queue_size` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `08-opentelemetry-collector-rules.yaml` |
| `otelcol_exporter_send_failed_log_records` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `08-opentelemetry-collector-rules.yaml` |
| `otelcol_exporter_send_failed_metric_points` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `08-opentelemetry-collector-rules.yaml` |
| `otelcol_exporter_send_failed_spans` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `05-metrics.json`, `08-opentelemetry-collector-rules.yaml` |
| `otelcol_process_runtime_heap_alloc_bytes` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `08-opentelemetry-collector-rules.yaml` |
| `otelcol_process_runtime_total_sys_memory_bytes` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `08-opentelemetry-collector-rules.yaml` |
| `otelcol_receiver_refused_log_records` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `05-metrics.json`, `08-opentelemetry-collector-rules.yaml` |
| `otelcol_receiver_refused_metric_points` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `05-metrics.json`, `08-opentelemetry-collector-rules.yaml` |
| `otelcol_receiver_refused_spans` | Collector internal telemetry (`prometheus/internal` :8888) | collector internal telemetry | `05-metrics.json`, `08-opentelemetry-collector-rules.yaml` |
| `pyrra_availability` | Pyrra-generated recording rules | Pyrra SLO operator | `03-slos.json`, `04-slo-detail.json` |
| `pyrra_errors:rate5m` | Pyrra-generated recording rules | Pyrra SLO operator | `04-slo-detail.json` |
| `pyrra_objective` | Pyrra-generated recording rules | Pyrra SLO operator | `03-slos.json`, `04-slo-detail.json` |
| `pyrra_requests:rate5m` | Pyrra-generated recording rules | Pyrra SLO operator | `04-slo-detail.json` |
| `pyrra_window` | Pyrra-generated recording rules | Pyrra SLO operator | `03-slos.json`, `04-slo-detail.json` |
| `system_cpu_time_seconds_total` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `01-host-rules.yaml`, `05-metrics.json`, `05-wan-network-rules.yaml` |
| `system_disk_operations_total` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `05-metrics.json` |
| `system_filesystem_usage_bytes` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `01-host-rules.yaml` |
| `system_memory_usage_bytes` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `01-host-rules.yaml`, `05-metrics.json` |
| `system_network_dropped_total` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `05-wan-network-rules.yaml` |
| `system_network_errors_total` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `05-wan-network-rules.yaml`, `07-network.json` |
| `system_network_io_bytes_total` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `05-metrics.json`, `07-network.json` |
| `system_paging_faults_total` | Edge/Gateway `hostmetrics` receiver | upstream semconv v1.45.0 `system.*` | `01-host-rules.yaml`, `05-metrics.json` |
| `thanos_compact_group_compactions_failures_total` | Thanos components /metrics | Thanos | `06-thanos-rules.yaml` |
| `thanos_compact_group_compactions_total` | Thanos components /metrics | Thanos | `06-thanos-rules.yaml` |
| `thanos_objstore_bucket_operation_failures_total` | Thanos components /metrics | Thanos | `06-thanos-rules.yaml` |
| `thanos_objstore_bucket_operations_total` | Thanos components /metrics | Thanos | `06-thanos-rules.yaml` |
| `thanos_query_gate_queries_in_flight` | Thanos components /metrics | Thanos | `06-thanos-rules.yaml` |
| `traces_service_graph_dropped_spans_total` | servicegraph connector (Hub gateway) | Tempo traces → Prometheus | `02-topology.json` |
| `traces_service_graph_request_failed_total` | servicegraph connector (Hub gateway) | Tempo traces → Prometheus | `02-topology.json`, `05-wan-network-rules.yaml` |
| `traces_service_graph_request_server_seconds_bucket` | servicegraph connector (Hub gateway) | Tempo traces → Prometheus | `02-topology.json`, `05-wan-network-rules.yaml`, `07-network.json` |
| `traces_service_graph_request_total` | servicegraph connector (Hub gateway) | Tempo traces → Prometheus | `02-topology.json`, `05-wan-network-rules.yaml` |
| `traces_service_graph_unpaired_spans_total` | servicegraph connector (Hub gateway) | Tempo traces → Prometheus | `02-topology.json` |
| `traces_spanmetrics_calls_total` | spanmetrics connector (Hub gateway `03-configmap.yaml`) | Tempo traces → Prometheus | `01-overview.json` |
| `traces_spanmetrics_duration_milliseconds_bucket` | spanmetrics connector (Hub gateway `03-configmap.yaml`) | Tempo traces → Prometheus | `01-overview.json`, `06-events.json` |

### 6.3 Logs and traces

| Signal | Emitter | Backend naming | Consumer |
|---|---|---|---|
| Container logs | Edge `filelog` receiver → Hub gateway `otlphttp/loki` | Loki index labels from `otlp_config` (`service_name`, `k8s_cluster_name`, `cloud_provider`, ...) plus `trace_id` | `06-events.json`, `08-database.json`, Grafana Loki `derivedFields` |
| Traces | OTel Java Agent → Edge (tail sampling) → Hub gateway → Tempo | Tempo attributes `service.name`, `k8s.cluster.name`, `http.*`, `db.*` | `02-topology.json`, `06-events.json`, Tempo `tracesToLogsV2` / `tracesToMetrics` / `serviceMap` |
