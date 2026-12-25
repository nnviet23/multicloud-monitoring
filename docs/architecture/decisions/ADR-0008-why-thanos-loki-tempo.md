# ADR-0008: Why Thanos, Loki, and Tempo for Observability Storage

## Status
Accepted

## Context
Aggregating metrics, logs, and traces from `aws-k3d`, `azure-k3d`, and `hub-k3d` on local SSDs is expensive and limits retention. Standalone Prometheus cannot provide a unified multi-cluster view or downsample historical series for fast long-term queries, and we need a tracing backend that integrates cleanly with metrics and logs within a single-workstation RAM budget.

## Decision
We adopt the **Grafana LGTM + Thanos** tiered storage stack on `hub-k3d`:
- **Metrics (Prometheus `v3.16.0` + Thanos `v0.39.2`):** Prometheus (`kube-prometheus-stack` `94.4.1`) scrapes `otel-collector-hub-metrics:8889`, `cert-manager`, and core observability targets with `24h` local TSDB retention (`disableCompaction: true`). `thanos-sidecar` uploads blocks to MinIO (`thanos` bucket), `thanos-store` serves historical blocks, single-replica `thanos-compact` retains `7d` raw, `30d` 5m downsampling (after `40h`), and `90d` 1h downsampling (after `10d`), and `thanos-query` (`:9090`) provides deduplicated global PromQL.
- **Logs (Grafana Loki `3.6.20`, chart `7.7.0`):** Deployed in `SingleBinary` mode with Schema v13 TSDB, receiving OTLP logs at `:3100/otlp` with `168h` (`7d`) retention and chunks offloaded to MinIO (`loki`, `loki-chunks`, `loki-ruler`, `loki-admin`).
- **Traces (Grafana Tempo `2.9.0`, chart `1.24.4`):** Deployed in `SingleBinary` mode receiving OTLP/gRPC `:4317`, storing `vParquet4` blocks in MinIO (`tempo` bucket) with `72h` retention and `local-blocks` metrics generator remote-writing to Prometheus (`:9090/api/v1/write`).
- **Dashboards (Grafana `12.3.1`, chart `10.5.15`):** Runs on `hub-k3d` with `kiwigrid/k8s-sidecar:2.14.3` and a `1Gi` PVC, auto-loading datasources and **3 provisioned dashboards** (`01-command-center.json`, `02-observability-infra.json`, `03-devsecops-governance.json`; targeting 6 dashboards in Phase 2/3) labeled `grafana_dashboard: "1"`.

## Alternatives Considered
- **Local Prometheus TSDB only:** No global multi-cluster query view, no automatic downsampling, and high SSD usage.
- **Cortex / Grafana Mimir:** Requires more microservices and higher memory (~1.5 GB vs ~500 MB for Thanos), exceeding workstation RAM constraints.
- **Jaeger instead of Tempo:** Mature trace-search UI, but relies on heavier tag indexing rather than Tempo's object-storage-first model and native LGTM correlation.
- **Commercial SaaS (Datadog / New Relic):** Licensing and egress costs are outside the self-hosted research scope.

## Consequences
- **Positive:** Unified global observability in Grafana; sub-second long-term metric queries via Thanos downsampling; ~70% storage cost reduction compared to SSD-only retention.
- **Trade-offs:** Operating multiple distributed components (Thanos Query/Store/Compactor, Loki, Tempo) increases configuration complexity; `thanos-compact` must run as a single replica to avoid S3 block conflicts.
