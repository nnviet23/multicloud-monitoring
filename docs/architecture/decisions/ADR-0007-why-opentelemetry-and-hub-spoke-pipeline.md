# ADR-0007: Why OpenTelemetry and a Hub-Spoke Collector Pipeline

## Status
Accepted

## Context
The multi-cloud platform emits metrics, logs, and traces across distributed TeaStore microservices running on `aws-k3d` and `azure-k3d`, which must be aggregated at `hub-k3d`. Using backend-native agents couples workloads to individual vendors, while shipping raw telemetry unfiltered over the simulated WAN wastes bandwidth (health-check probes account for a large share of raw spans/logs) and causes semantic label collisions across clusters.

## Decision
We standardize on **OpenTelemetry (`otel/opentelemetry-collector-contrib:0.166.0`)** with zero-code instrumentation and a **two-tier Edge + Central Gateway Hub-Spoke pipeline** (Architecture Baseline A — Edge-Filtered Ingestion with Centralized Processing & Batch Ingestion):
- **Zero-code Java Instrumentation:** All six TeaStore Java services (`teastore-registry`, `teastore-auth`, `teastore-image`, `teastore-recommender`, `teastore-webui`, `teastore-persistence`) inject `ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0` via `initContainer` (`CATALINA_OPTS="-javaagent:/otel-auto-instrumentation/javaagent.jar ... -Xms64m -Xmx192m"`), exporting OTLP/gRPC to `otel-collector-spoke.monitoring.svc.cluster.local:4317`. On `azure-k3d`, `otel-collector-spoke` additionally runs the `mysql` receiver against `teastore-db.teastore.svc.cluster.local:3306`.
- **Spoke Edge Collector (`deploy/platform/telemetry/otel-collector/edge/`):** Collects OTLP, `hostmetrics`, `kubeletstats` (TLS verified via serviceaccount CA), `k8s_cluster`, and `filelog` (`/var/log/pods/teastore_*/*/*.log` with `supplementalGroups: [0]`). It runs `filter/drop_noise` (`/isready`, `/finished`, `/status`), `tail_sampling` (100% `ERROR` + `>=1500ms` latency + `20%` probabilistic baseline), `transform/cluster_id` (`${env:CLUSTER_NAME}`, `${env:CLOUD_PROVIDER}`, `${env:CLOUD_REGION}`), and `otlp/hub` (`gzip`, mTLS 1.3 to `hub-gateway.hub.multicloud.local:4317`).
- **Hub Central Gateway (`deploy/platform/telemetry/otel-collector/gateway/`):** Terminates mTLS 1.3 (`hub-otel-gateway-tls`), normalizes attributes to OTel Semantic Conventions `v1.45.0` via `transform/normalize_cloud`, feeds **100%** of arriving traces to `servicegraph` and `spanmetrics` connectors before `tail_sampling` (`sampling_percentage: 100` to avoid double-sampling), exposes metrics on `otel-collector-hub-metrics:8889` for Prometheus scraping, and exports traces to Tempo (`:4317`) and logs to Loki (`:3100/otlp`).
- **Strict Processor Order:** Every pipeline begins with `memory_limiter`, validated offline via `tests/scripts/validate_otel_rules.py` and `otel/weaver:v0.28.0`.

## Alternatives Considered
- **Backend-native Agents (Prometheus + Jaeger + Promtail):** Fragments operational tooling and telemetry correlation.
- **Single-tier Collector:** Edge-only cannot build cross-cluster `servicegraph` metrics; Gateway-only cannot scrape node-local `hostmetrics` and `/var/log/pods`.
- **100% Unfiltered Ingestion:** Wastes WAN bandwidth and local storage on health probes and routine spans.

## Consequences
- **Positive:** Vendor-neutral instrumentation; significant WAN egress reduction via edge filtering/sampling; pre-aggregated `traces_service_graph_request_total` and `traces_spanmetrics_*` without TraceQL full-scan overhead.
- **Trade-offs:** OTel Java Agent adds container startup time and ~50–100 MB RAM per TeaStore pod; two-tier collection adds an extra hop and requires `memory_limiter` + `tail_sampling` sizing.
