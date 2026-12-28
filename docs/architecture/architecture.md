# Multi-Cloud Observability & DevSecOps Platform Architecture (`v4.0`)

> **Status:** Canonical Architecture Index & Observability Metric Contract (Single Source of Truth)
> **Branch:** `refactor/platform-core-k3d`
> **Hardware Ceiling:** WSL2 **4 vCPU / 20 GB RAM** (`hub-k3d`, `aws-k3d`, `azure-k3d`)
> **Versions SSoT:** [`infra/versions.yaml`](../../infra/versions.yaml) (9 runtime Helm charts, 25 Kustomize targets)
> **Audit Ledger:** `superpowers/audit/01..13-*.md` | **Decision Records:** [`docs/architecture/decisions/`](decisions/README.md)

---

## Navigation Index (Domain Deep-Dives)

Tài liệu kiến trúc được tổ chức theo mô hình **Index + 6 Domain Deep-Dives + 1 Appendix**. Mỗi tệp miền tuân thủ mẫu 5 phần cố định (`Problem Statement & Design Invariants`, `Architecture & Data/Control Flow`, `Implementation & Configuration Evidence`, `Design Trade-offs & Alternatives`, `Verification & CI Guardrails`).

| Domain | Document | Scope & Synced Audits |
| :--- | :--- | :--- |
| **01 — Delivery, CI/CD & Governance** | [`01-delivery-cicd-governance.md`](01-delivery-cicd-governance.md) | Local Delivery Control Plane, Pull-Through Mirrors, CI/CD 7+3, Supply Chain Security, 3-tier secrets governance & `test_env_contract.py` (`audit/13`) |
| **02 — Security & Trust Boundaries** | [`02-security-trust-boundaries.md`](02-security-trust-boundaries.md) | PKI & mTLS 1.3, 2-layer Admission Defense (Kyverno CLI + native CEL `ValidatingAdmissionPolicy`), hard RBAC isolation of `teastore-db` in `teastore-data` + NetworkPolicy (`audit/02`, `audit/04`) |
| **03 — Telemetry Pipeline & DNS** | [`03-telemetry-pipeline-dns.md`](03-telemetry-pipeline-dns.md) | OTel Split-Pipeline, Spoke OOM via `k8sobjects` (`0 MiB` RAM), S3 single-write (`awss3/normalized`), Weaver v2, TeaStore Service DNS `USE_POD_IP: "false"` & `sync-hosts` (`audit/01`, `audit/03`, `audit/11`) |
| **04 — Observability, Storage & Dashboards** | [`04-observability-storage-dashboards.md`](04-observability-storage-dashboards.md) | MinIO `10Gi` PVC + `raw` Versioning + 7d ILM `otlp-normalized/`, Prometheus/Thanos, Loki, Tempo, 6 Grafana dashboards (D01–D06) (`avg` CPU%, JVM limit, Row 250 & Row 350) (`audit/10`, `audit/12`) |
| **05 — SLO, Alerting & SOAR-Lite** | [`05-slo-alerting-soar.md`](05-slo-alerting-soar.md) | Pyrra SLOs, Alertmanager + Loki Bridge `90d`, Read-Only Robusta (`OomEventAlertEnrichment`), hardened LogQL (`TeaStoreDistributedAuthBurst`, `timezone: UTC`), L4/L7 Playbook 2 providers & UTC ISO-8601 (`audit/06`, `audit/08`, `audit/09`) |
| **06 — Evaluation & Benchmarks** | [`06-evaluation-benchmarks.md`](06-evaluation-benchmarks.md) | WAN latency emulation (`wan_netem.py`, `tc netem` 50–150ms RTT), 300–500 users / 5–15m benchmark (`run_ablation_benchmark.py`), Ablation study design (`audit/05`, `audit/07`) |
| **Appendix B & C — Traceability & Glossary** | [`appendix-glossary.md`](appendix-glossary.md) | Source code traceability across Waves 1–6 and technical glossary / acronyms |

---

## 1. System Topology, Resource Ceiling & Scope

Three isolated `k3d` clusters run on the Docker bridge network `mc-monitoring-net` (`172.28.0.0/16`):

| Cluster | Role | Simulated Region | Workloads |
| :--- | :--- | :--- | :--- |
| `hub-k3d` | Central Control Plane | `hub` | OTel Hub Gateway (1 replica), Prometheus + Thanos (`Sidecar`, `Query`, `Store Gateway`, `Compactor`), Loki (`TSDB v13` + Local Ruler), Tempo (`2.9.0`), MinIO S3 (4 buckets, `10Gi` PVC), Grafana (6 dashboards D01–D06), Pyrra, Alertmanager, `alertmanager-loki-bridge`, Robusta `0.53.0` (Read-Only), `cert-manager`, native CEL `ValidatingAdmissionPolicy` |
| `aws-k3d` | Spoke 1 (App Tier) | `us-east-1` | TeaStore Frontend/App (`webui`, `auth`, `image`, `recommender`, `registry`, `USE_POD_IP: "false"`) + OTel Edge Collector (`k8sobjects` OOM watch) + native CEL `ValidatingAdmissionPolicy` |
| `azure-k3d` | Spoke 2 (Data Tier) | `southeastasia` | TeaStore Persistence (`teastore`) + MySQL (`teastore-data`, `--innodb-buffer-pool-size=256M`) + OTel Edge Collector (`mysql` receiver, `k8sobjects` OOM watch) + native CEL `ValidatingAdmissionPolicy` |

**Local Pull-Through Registry Mirrors:** `infra/k3d/registries.yaml` routes `docker.io`, `quay.io`, and `ghcr.io` through local proxy containers (`mc-registry-{dockerhub,quay,ghcr}` on `mc-monitoring-net`). `make down` preserves proxy cache volumes to speed up subsequent `make up` runs.

![D1 Master End-to-End Multi-Cluster Hub-Spoke Architecture](../diagrams/editorial/D1_Hub_Spoke_Topology.png)
*Hình 1: Kiến trúc tổng thể Hub-Spoke End-to-End (`D1_Hub_Spoke_Topology.png`).*

Luồng đọc tổng thể trên Hình 1:
- **Load & Spoke App Tier:** `Locust` gửi lưu lượng `HTTP :30088` vào `WebUI` trên `aws-k3d`; cả 4 service (`WebUI`, `Auth`, `Image`, `Recommender`) và `Persistence` (xuyên cụm từ `azure-k3d`) đều đăng ký qua `Registry` bằng Service FQDN (`USE_POD_IP: "false"`).
- **Instrumentation & Edge Collector:** Các service TeaStore gắn `OTel Java Agent` và `MySQL` (tách riêng trong `teastore-data`) qua `MySQL Receiver`; dữ liệu đi qua 3 khối `Receiver (OTLP | filelog/MySQL | k8sobjects)` -> `Processor (resourcedetection | redaction | spanmetrics)` -> `Exporter (OTLP mTLS)` trên cả hai Spoke.
- **Inter-Cluster Transport & Hub Gateway:** Hai Spoke đẩy `OTLP:4317 mTLS 1.3` (chứng chỉ cấp từ `cert-manager PKI`) về `OTel Hub Gateway` để chuẩn hóa, dựng `servicegraph` và `tail_sampling` trước khi xuất sang `Prometheus + Thanos`, `Loki + Local Ruler`, `Tempo`, và lưu trữ `MinIO (4 buckets)` ở cột phải.
- **Visualization, Alerting & SOAR-Lite:** `Grafana (3 Dashboards)` truy vấn 3 backend; `Pyrra + Static Rules` nạp vào `Prometheus + Thanos` (`PromQL eval`), sau đó cả `Prometheus` lẫn `Loki + Local Ruler` bắn `FIRE ALERT` tới `Alertmanager (:9093)` -> `Robusta (Read-Only)` -> `Telegram` -> `GHA SOAR (HITL)`.

### Implementation Scope Status (Post Waves 1–6)

- **Resolved in Waves 1–6 (`0 MiB` extra resident RAM):**
  - Spoke `PodOOMKilled` blindspot (`k8sobjects` + `logs/k8s_events` + Loki Local Ruler `k8s-oom-rules.yaml`).
  - Hub S3 dual-write (`awss3/raw` removed; single-write to `awss3/normalized` preserved with `raw/forensics/`).
  - Runtime Admission Control (native CEL `ValidatingAdmissionPolicy` + split `Deny` / `Audit, Warn` bindings).
  - Hard RBAC isolation of `teastore-db` in dedicated namespace `teastore-data`.
  - Playbook 2 L4/L7 provider abstraction (`k8s-netpol`, `cloud-waf`, `ingress-denylist`), shared Anti-Lockout, UTC ISO-8601 audit timestamps & `metadata.json`.
  - Distributed brute-force LogQL (`TeaStoreDistributedAuthBurst`), explicit `timezone: UTC`, Robusta `OomEventAlertEnrichment`.
  - MinIO `raw-otlp-ilm` (7-day prefix `otlp-normalized/`, preserving `raw/forensics/`).
  - TeaStore intra-cluster Service DNS (`USE_POD_IP: "false"` + FQDN).
  - Grafana Dashboards standardized (6 dashboards D01–D06, `avg` CPU%, `$cluster` filters, JVM limit, Row 250 & Row 350 `collapsed: true`).
  - Grafana 12 Drilldown plugin egress policy (`deploy/policies/network/hub/16-allow-grafana-plugin-egress-networkpolicy.yaml`, port `443` excluding RFC1918 & metadata IP).
  - 2-tier timestamp normalization: Spoke Edge UTC `filelog` parser + `transform/normalize_timestamp` (`observed_time` fallback when `time_unix_nano == 0`); Hub Gateway `multicloud.hub.received_time` (`UnixMilli(Now())`) for `logs`/`traces` without overwriting original `time` (host NTP/Chrony recommended on VM/cloud).
  - `.env.example` 3-tier governance & `tests/unit/test_env_contract.py`.
  - Offline-validated harnesses: `infra/scripts/wan_netem.py` & `infra/scripts/run_ablation_benchmark.py`.

### Known Limitations & Roadmap

- **Live `k3d` & Cloud Verification Pending:** Run `make -C telemetry-contracts generate-all` (Weaver drift check), `make validate` (`kubeconform`, `kyverno-cli`, `bandit`), and live `k3d` verification of `k8sobjects` `body["object"]["reason"]` formatting once Docker Desktop is enabled.
- **Quantitative Ablation Study ($n \ge 5$):** Execute `run_ablation_benchmark.py` (`steady-300` / `soak-500`) crossed with `wan_netem.py` (`0/50/150ms`) and populate results into `06-evaluation-benchmarks.md`.
- **MySQL Contract Alignment:** Align `telemetry-contracts/model/metrics-mysql.yaml` (`mysql.operations` vs `mysql_commands_total`) in a future Weaver update.
- **Cloud Metadata Tier-2 Prefix Conflict (`CONFLICT`):** `telemetry-contracts/docs/telemetry-contract.md` specifies `multicloud.network.*` / `multicloud.cloud.identity.arn` / `multicloud.entra.tenant_id`, while `deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml` emits `network.*` / `cloud.identity.arn` / `microsoft.entra.tenant_id` (`lab_configured`). Deferred to a separate OTel config wave; D01/D02 display Tier-1 metadata + `provenance` only.
- **Single-Replica Hub Observability:** Grafana, Hub OTel Gateway, Loki, Tempo, and MinIO run with `replicas: 1` within the `4 vCPU / 20 GB RAM` host ceiling.
- **Monitoring Namespace CEL Enforcement:** Switch `monitoring` `ValidatingAdmissionPolicyBinding` from `[Audit, Warn]` to `[Deny]` after verifying all 8 Hub Helm charts offline.

---

## Appendix A: Observability Metric Contract (Section 6)

`tests/scripts/test_schema_dashboard_mapping.py` enforces that every metric used in `deploy/platform/observability/grafana/dashboards/*.json` and `deploy/platform/observability/prometheus/rules/*.yaml` appears in backticks below.

### 6.1 Custom Schema Signals (`schemas/model/`)

| Signal | Kind | Schema File | Status |
| :--- | :--- | :--- | :--- |
| `teastore.db.lock_contention` | event | `schemas/model/teastore/events.yaml` | Planned |
| `multicloud.pki.cert_synced` | event | `schemas/model/multicloud/events.yaml` | Planned |
| `chaos.fault.injected` | event | `schemas/model/chaos/events.yaml` | Planned |

### 6.2 Metrics Used by Dashboards and Rules

| Prometheus Metric | Emitter / Source | Used For |
| :--- | :--- | :--- |
| `ALERTS` | Prometheus built-in | Active firing alerts table |
| `certmanager_acme_client_request_count` | cert-manager `/metrics` | ACME request monitoring |
| `certmanager_certificate_expiration_timestamp_seconds` | cert-manager `/metrics` | `CertManagerCertExpirySoon` (< 7d) |
| `certmanager_certificate_ready_status` | cert-manager `/metrics` | Certificate readiness |
| `container_cpu_usage_seconds_total` | kubelet cAdvisor | Container CPU usage (Hub Top-K) |
| `container_memory_working_set_bytes` | kubelet cAdvisor | Container RAM usage |
| `kube_pod_info` | kube-state-metrics | Pod metadata & namespace/pod variables |
| `loki_distributor_bytes_received_total` | Loki `/metrics` | Loki log ingest throughput (bytes/s) |
| `loki_request_duration_seconds_count` | Loki `/metrics` | Loki query/HTTP request & 5xx error count |
| `tempo_distributor_spans_received_total` | Tempo `/metrics` | Tempo span ingest throughput |
| `tempo_request_duration_seconds_count` | Tempo `/metrics` | Tempo query/HTTP request & 5xx error count |
| `otelcol_receiver_accepted_spans` / `otelcol_receiver_accepted_spans_total` | OTel internal (`:8888`) | Accepted spans throughput (Hub / Spoke OTLP) |
| `otelcol_receiver_accepted_metric_points` / `otelcol_receiver_accepted_metric_points_total` | OTel internal (`:8888`) | Accepted metric points throughput (Hub / Spoke OTLP) |
| `otelcol_receiver_accepted_log_records` / `otelcol_receiver_accepted_log_records_total` | OTel internal (`:8888`) | Accepted log records throughput (Hub / Spoke OTLP) |
| `otelcol_process_cpu_seconds_total` | OTel internal (`:8888`) | Collector process CPU time |
| `up` | Prometheus built-in | Scrape target health & safe zero-fill gates |
| `http_requests_total` | Thanos `/metrics` | Thanos HTTP traffic |
| `http_server_active_requests` | OTel Java Agent (TeaStore) | Concurrent active HTTP requests |
| `http_server_request_duration_seconds_bucket` | OTel Java Agent (TeaStore) | HTTP latency histogram |
| `jvm_cpu_recent_utilization_ratio` | OTel Java Agent | JVM CPU utilization |
| `jvm_gc_duration_seconds_count` | OTel Java Agent | JVM GC pause count |
| `jvm_gc_duration_seconds_sum` | OTel Java Agent | JVM GC pause duration |
| `jvm_memory_limit_bytes` | OTel Java Agent | JVM memory limit |
| `jvm_memory_used_bytes` | OTel Java Agent | JVM memory used |
| `jvm_thread_count` | OTel Java Agent | JVM active threads |
| `k8s_container_restarts` | Edge `kubeletstats` / `k8s_cluster` | Container restarts |
| `k8s_container_ready` | Edge `k8s_cluster` | Container readiness (`TeaStorePersistenceDown`) |
| `k8s_deployment_available` | Edge `k8s_cluster` | Available replicas |
| `k8s_deployment_desired` | Edge `k8s_cluster` | Desired replicas |
| `k8s_node_condition_disk_pressure` | Edge `k8s_cluster` | Node DiskPressure condition |
| `k8s_node_condition_memory_pressure` | Edge `k8s_cluster` | Node MemoryPressure condition |
| `k8s_node_condition_ready` | Edge `k8s_cluster` | Node Ready condition |
| `k8s_node_cpu_usage` | Edge `kubeletstats` | Node CPU usage & `$cluster` var |
| `k8s_node_filesystem_usage_bytes` | Edge `kubeletstats` | Spoke node root filesystem used bytes |
| `k8s_node_filesystem_capacity_bytes` | Edge `kubeletstats` | Spoke node root filesystem capacity bytes |
| `k8s_node_cpu_utilization` | Edge `kubeletstats` | Node CPU utilization ratio |
| `k8s_node_memory_available_bytes` | Edge `kubeletstats` | Node available memory bytes |
| `k8s_node_memory_working_set_bytes` | Edge `kubeletstats` | Node memory working set |
| `k8s_pod_cpu_usage` | Edge `kubeletstats` | Pod CPU usage |
| `k8s_pod_memory_working_set_bytes` | Edge `kubeletstats` | Pod memory working set |
| `k8s_pod_phase` | Edge `k8s_cluster` | Pod lifecycle phase (Spokes) |
| `k8s_statefulset_desired_pods` | Edge `k8s_cluster` | StatefulSet desired pods |
| `k8s_statefulset_ready_pods` | Edge `k8s_cluster` | StatefulSet ready pods |
| `k8s_volume_available_bytes` | Edge `kubeletstats` | Volume available bytes |
| `k8s_volume_capacity_bytes` | Edge `kubeletstats` | Volume capacity bytes |
| `kube_deployment_spec_replicas` | kube-state-metrics | Deployment spec replicas |
| `kube_deployment_status_replicas_available` | kube-state-metrics | Deployment available replicas |
| `kube_node_status_condition` | kube-state-metrics | Node condition status |
| `kube_persistentvolumeclaim_status_phase` | kube-state-metrics | PVC phase |
| `kube_pod_container_status_last_terminated_reason` | kube-state-metrics | Termination reason (e.g. OOMKilled) |
| `kube_pod_container_status_restarts_total` | kube-state-metrics | Container restart count |
| `kube_pod_container_status_waiting` | kube-state-metrics | Waiting container flag |
| `kube_pod_container_status_waiting_reason` | kube-state-metrics | Waiting container reason |
| `kube_pod_status_phase` | kube-state-metrics | Pod phase |
| `kube_statefulset_replicas` | kube-state-metrics | StatefulSet replicas |
| `kube_statefulset_status_replicas_ready` | kube-state-metrics | StatefulSet ready replicas |
| `kube_statefulset_status_replicas_updated` | kube-state-metrics | StatefulSet updated replicas |
| `kubelet_volume_stats_available_bytes` | kubelet ServiceMonitor | Volume free bytes |
| `kubelet_volume_stats_capacity_bytes` | kubelet ServiceMonitor | Volume total bytes |
| `mysql_buffer_pool_data_pages` | Azure Edge `mysql` receiver | InnoDB buffer pool data pages |
| `mysql_buffer_pool_pages` | Azure Edge `mysql` receiver | InnoDB buffer pool pages |
| `mysql_uptime_seconds_total` / `mysql_operations_total` | Azure Edge `mysql` receiver | `MySQLDown` (`absent(...)`) & query rate |
| `mysql_handlers_total` | Azure Edge `mysql` receiver | MySQL handler ops |
| `mysql_locks_total` | Azure Edge `mysql` receiver | MySQL lock waits |
| `mysql_operations_total` | Azure Edge `mysql` receiver | MySQL total ops |
| `mysql_sorts_total` | Azure Edge `mysql` receiver | MySQL sorts |
| `mysql_threads` | Azure Edge `mysql` receiver | MySQL active threads |
| `node_boot_time_seconds` | prometheus-node-exporter | Node uptime |
| `node_filesystem_avail_bytes` | prometheus-node-exporter | Host filesystem free bytes |
| `node_filesystem_size_bytes` | prometheus-node-exporter | Host filesystem total bytes |
| `node_network_receive_drop_total` | prometheus-node-exporter | Host RX drops |
| `node_network_receive_errs_total` | prometheus-node-exporter | Host RX errors |
| `node_network_receive_packets_total` | prometheus-node-exporter | Host RX packets |
| `node_network_transmit_drop_total` | prometheus-node-exporter | Host TX drops |
| `node_network_transmit_errs_total` | prometheus-node-exporter | Host TX errors |
| `node_network_transmit_packets_total` | prometheus-node-exporter | Host TX packets |
| `node_vmstat_oom_kill` | prometheus-node-exporter | Host OOM kill counter |
| `otelcol_exporter_enqueue_failed_spans` | OTel internal (`:8888`) | Exporter enqueue failures |
| `otelcol_exporter_queue_capacity` | OTel internal (`:8888`) | Exporter queue capacity |
| `otelcol_exporter_queue_size` | OTel internal (`:8888`) | Exporter queue depth |
| `otelcol_exporter_send_failed_log_records` | OTel internal (`:8888`) | Failed log exports |
| `otelcol_exporter_send_failed_log_records_total` | OTel internal (`:8888`) | Failed log exports (Prometheus `_total`) |
| `otelcol_exporter_send_failed_metric_points` | OTel internal (`:8888`) | Failed metric exports |
| `otelcol_exporter_send_failed_metric_points_total` | OTel internal (`:8888`) | Failed metric exports (Prometheus `_total`) |
| `otelcol_exporter_send_failed_spans` | OTel internal (`:8888`) | Failed span exports (legacy name) |
| `otelcol_exporter_send_failed_spans_total` | OTel internal (`:8888`) | `HubGatewayDroppedSpansHigh` |
| `otelcol_process_runtime_heap_alloc_bytes` | OTel internal (`:8888`) | Collector heap allocation |
| `otelcol_process_runtime_total_sys_memory_bytes` | OTel internal (`:8888`) | Collector sys memory |
| `otelcol_processor_refused_spans_total` | OTel internal (`:8888`) | Collector refused spans |
| `otelcol_receiver_refused_log_records` | OTel internal (`:8888`) | Receiver refused logs |
| `otelcol_receiver_refused_metric_points` | OTel internal (`:8888`) | Receiver refused metrics |
| `otelcol_receiver_refused_spans` / `otelcol_receiver_refused_spans_total` | OTel internal (`:8888`) | Receiver refused spans (Hub / Spoke OTLP) |
| `otelcol_receiver_refused_metric_points_total` / `otelcol_receiver_refused_log_records_total` | OTel internal (`:8888` OTLP) | Receiver refused metrics & logs (Spoke OTLP) |
| `otelcol_processor_memory_limiter_refused_spans` / `otelcol_processor_memory_limiter_refused_spans_total` | OTel internal (`:8888`) | Memory limiter refused spans (Hub / Spoke OTLP) |
| `otelcol_exporter_enqueue_failed_spans` / `otelcol_exporter_enqueue_failed_spans_total` | OTel internal (`:8888`) | Exporter enqueue failed spans (Hub / Spoke OTLP) |
| `otelcol_exporter_enqueue_failed_metric_points` / `otelcol_exporter_enqueue_failed_metric_points_total` | OTel internal (`:8888`) | Exporter enqueue failed metrics (Hub / Spoke OTLP) |
| `otelcol_exporter_enqueue_failed_log_records` / `otelcol_exporter_enqueue_failed_log_records_total` | OTel internal (`:8888`) | Exporter enqueue failed logs (Hub / Spoke OTLP) |
| `http_server_request_duration_seconds_sum` | OTel Java Agent | Sum of HTTP server request durations (Little's Law concurrency) |
| `pyrra_availability` | Pyrra recording rules | SLO availability |
| `pyrra_errors:rate5m` | Pyrra recording rules | SLO 5m error rate |
| `pyrra_objective` | Pyrra recording rules | SLO target objective |
| `pyrra_requests:rate5m` | Pyrra recording rules | SLO 5m request rate |
| `pyrra_window` | Pyrra recording rules | SLO rolling window |
| `system_cpu_time_seconds_total` | `hostmetrics` receiver | Host CPU time |
| `system_disk_operations_total` | `hostmetrics` receiver | Host disk IOPS |
| `system_filesystem_usage_bytes` | `hostmetrics` receiver | Host filesystem usage |
| `system_memory_usage_bytes` | `hostmetrics` receiver | Host memory usage |
| `system_network_dropped_total` | `hostmetrics` receiver | Host network drops |
| `system_network_errors_total` | `hostmetrics` receiver | Host network errors |
| `system_network_io_bytes_total` | `hostmetrics` receiver | Host network throughput |
| `system_paging_faults_total` | `hostmetrics` receiver | Host page faults |
| `thanos_compact_group_compactions_failures_total` | Thanos Compactor | `ThanosCompactHalted` |
| `thanos_compact_group_compactions_total` | Thanos Compactor | Compaction count |
| `thanos_objstore_bucket_operation_failures_total` | Thanos components | Object store failures |
| `thanos_objstore_bucket_operations_total` | Thanos components | Object store ops |
| `thanos_query_concurrent_gate_queries_in_flight` | Thanos Query | In-flight queries |
| `thanos_shipper_upload_failures_total` | Thanos Sidecar | `ThanosSidecarUploadFailed` |
| `traces_service_graph_dropped_spans_total` | Hub `servicegraph` connector | Dropped servicegraph spans |
| `traces_service_graph_request_failed_total` | Hub `servicegraph` connector | Service edge failures |
| `traces_service_graph_request_server_seconds_bucket` | Hub `servicegraph` connector | Service edge latency |
| `traces_service_graph_request_total` | Hub `servicegraph` connector | Service edge call count |
| `traces_service_graph_unpaired_spans_total` | Hub `servicegraph` connector | Unpaired spans |
| `traces_spanmetrics_calls_total` | Edge `spanmetrics` connector | RED request & error rate (100% spans) |
| `traces_spanmetrics_calls:burnrate5m` / `traces_spanmetrics_calls:burnrate1h` | Pyrra SLO recording rules | 5m & 1h availability burn rates |
| `traces_spanmetrics_duration_milliseconds_bucket` | Edge `spanmetrics` connector | RED latency histogram (100% spans) |

### 6.3 Logs & Traces

| Signal | Emitter | Backend & Naming | Consumer |
| :--- | :--- | :--- | :--- |
| Container & Governance logs | Edge `filelog` → Hub `otlphttp/loki`; `alertmanager-loki-bridge`; `publish_security_reports.py` | Loki `TSDB v13` (`service_name`, `k8s_cluster_name`, `cloud_provider`, `trace_id`; `job="alertmanager-history"`, `job="cicd-security"`, `job="soar-audit"`, `job="cloud-audit"` 90d) | `02-observability-infra.json` (Row 100, Row 250) & `03-devsecops-governance.json` (SARIF, Alert History, Row 350) |
| Distributed traces | OTel Java Agent → Spoke Edge → Hub `tail_sampling` → Tempo `2.9.0` | Tempo `vParquet4` (`service.name`, `k8s.cluster.name`, `http.*`, `db.*`) | `02-observability-infra.json` (Row 100 — `Service Topology` & `Slow & Error Traces`) |
