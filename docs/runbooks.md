# Operational Runbooks

Unified incident response guide for the `multicloud-monitoring` platform (`hub-k3d`, `aws-k3d`, `azure-k3d` on 4 vCPU / 20 GB RAM WSL2).
All dashboards live in **1 Master Dashboard**: `01 - Multi-Cloud Command Center` (`deploy/platform/observability/grafana/dashboards/01-command-center.json`).
All alert history (`firing` and `resolved`) is persisted in Loki under `job="alertmanager-history"` (90d retention) via `alertmanager-loki-bridge`.

## Alert-to-Runbook Routing Matrix

| ID | Active Paging Alert | Severity | Runbook Section | Primary Dashboard Row |
| :--- | :--- | :--- | :--- | :--- |
| RB-01 | `SpokeClusterHeartbeatAbsent` | `critical` | [Spoke Cluster Heartbeat Absent](#rb-01-spoke-cluster-heartbeat-absent) | Row 0 (Health/Up) & Row 2 |
| RB-02 | `MySQLDown` | `critical` | [MySQL Down & Database Latency](#rb-02-mysql-down--database-latency) | Row 0 & Row 2 (MySQL) |
| RB-03 | `TeaStoreHighErrorRate` | `critical` | [TeaStore High Error Rate / Latency](#rb-03-teastore-high-error-rate--latency) | Row 0 (RED) & Row 1 (Traces) |
| RB-04 | `TeaStoreHighLatency` | `critical` | [TeaStore High Error Rate / Latency](#rb-03-teastore-high-error-rate--latency) | Row 0 (P95) & Row 1 (Traces) |
| RB-05 | `HubGatewayDroppedSpansHigh` | `critical` | [OTel Collector Memory & Dropped Spans](#rb-04-otel-collector-memory--dropped-spans) | Row 2 (OTel Pipeline) |
| RB-06 | `PrometheusTargetDown` | `critical` | [Prometheus Target Down](#rb-05-prometheus-target-down) | Row 2 (OTel Pipeline) |
| RB-07 | `ThanosSidecarUploadFailed` | `critical` | [Thanos Sidecar Upload Failed & Compact Halted](#rb-06-thanos-sidecar-upload-failed--compact-halted) | Row 2 & Row 3 |
| RB-08 | `ThanosCompactHalted` | `critical` | [Thanos Sidecar Upload Failed & Compact Halted](#rb-06-thanos-sidecar-upload-failed--compact-halted) | Row 2 & Row 3 |
| RB-09 | `CertManagerCertExpirySoon` | `critical` | [mTLS Certificate Expiry Soon](#rb-07-mtls-certificate-expiry-soon) | Row 0 (Certs) & Row 3 |
| RB-10 | `PodOOMKilled` | `critical` | [Pod OOMKilled & ChatOps Remediation](#rb-08-pod-oomkilled--chatops-remediation) | Row 0 (RAM) & Row 2 (JVM) |

## Quick Lifecycle Commands

- **Bootstrap (first run / full reset):** `make up` (runs `setup-mirrors` for `mc-registry-{dockerhub,quay,ghcr}`, creates 3 k3d clusters with `max_workers=2` and `--secrets-encryption`, applies manifests with SOPS RAM decryption + `kubectl apply --server-side`).
- **Incremental config update (no cluster rebuild):** `python -m infra.cli deploy --delta`
- **Health & Spoke x509 cert expiry check:** `make status` (or `python -m infra.cli status`)
- **Static validation:** `make validate`
- **Post-deploy regression / rollback:** handled by `cd.yml` via `infra/scripts/verify_deploy_metrics.py` (`--auto-rollback`).

---

## RB-01: Spoke Cluster Heartbeat Absent

**Alert:** `SpokeClusterHeartbeatAbsent`

### Summary
One of the spoke clusters (`aws-k3d` or `azure-k3d`) stopped sending telemetry or metrics to `hub-k3d`.

### How to confirm
1. Run `make status` to verify node readiness and CoreDNS `NodeHosts` mapping across all 3 clusters.
2. Check Edge Collector pods on the affected spoke: `kubectl --context k3d-aws-k3d -n monitoring get pods` (or `k3d-azure-k3d`).
3. Verify mTLS connectivity on port `:4317` (OTLP/gRPC) from spoke edge collector logs.

### First mitigations
- Re-apply configuration drift without recreating clusters: `python -m infra.cli deploy --delta`.
- If the spoke edge collector is stuck, restart it: `kubectl --context k3d-<spoke> -n monitoring rollout restart deployment/otel-collector`.
- Verify `hub-gateway.hub.multicloud.local` resolves in spoke CoreDNS.

### What NOT to do (known footguns)
- Do **not** run `make down` just to fix a single unreachable spoke.
- Do **not** disable mTLS on `:4317` to work around certificate errors.

### Escalation / Rollback
If the spoke still cannot reach `hub-k3d`, check Docker bridge `mc-monitoring-net` (`docker network inspect mc-monitoring-net`) and review `alertmanager-loki-bridge` history in Row 3.

### Related queries
```promql
absent(up{k8s_cluster_name=~"aws-k3d|azure-k3d"})
```

---

## RB-02: MySQL Down & Database Latency

**Alert:** `MySQLDown`

### Summary
`MySQLDown` fires when `absent(mysql_commands_total{k8s_cluster_name="azure-k3d"})` evaluates true, indicating the MySQL persistence tier or its receiver on `azure-k3d` is down. Alertmanager inhibits downstream pod noise when `MySQLDown` is firing.

### How to confirm
1. Check pod state: `kubectl --context k3d-azure-k3d -n teastore get pods -l app=teastore-db`.
2. Inspect logs: `kubectl --context k3d-azure-k3d -n teastore logs -l app=teastore-db --tail=100`.
3. Confirm the `mysql` receiver on `azure-k3d` Edge Collector is healthy and scraping.

### First mitigations
- If the pod is restarting or unresponsive, roll it cleanly: `kubectl --context k3d-azure-k3d -n teastore rollout restart statefulset/teastore-db` (or deployment as applicable).
- Confirm `--innodb-buffer-pool-size=256M` is active and the container is not OOMKilled.

### What NOT to do (known footguns)
- Do **not** query the removed `mysql_up` metric; this platform uses `mysql_commands_total`.
- Do **not** run heavy analytical queries against the benchmark MySQL instance during active Locust load tests.

### Escalation / Rollback
If a recent manifest change caused the outage, roll back via `kubectl --context k3d-azure-k3d -n teastore rollout undo` or revert the commit and re-run `python -m infra.cli deploy --delta`.

### Related queries
```promql
absent(mysql_commands_total{k8s_cluster_name="azure-k3d"})
rate(mysql_commands_total{k8s_cluster_name="azure-k3d"}[5m])
```

---

## RB-03: TeaStore High Error Rate / Latency

**Alerts:** `TeaStoreHighErrorRate`, `TeaStoreHighLatency`

### Summary
Symptom-based SLO alerts aligned with Pyrra (`99.5%` availability, `95% < 500ms` latency over 28d). Because the Split-Pipeline runs `spanmetrics` on **100% of valid spans** at Spoke Edge before Hub Gateway `tail_sampling` (`ERROR`, `>=500ms`, `20%` baseline), error ratio and P95/P99 latency are mathematically undistorted.

### How to confirm
1. Open **Row 0** of `01 - Multi-Cloud Command Center` (Traffic & Errors RED, Latency P50/P95/P99).
2. Expand **Row 1** (Service Map `nodeGraph`, Loki Log Stream, Tempo Trace Search) and filter by `trace_id` for slow (`>=500ms`) or errored traces.
3. Check whether `MySQLDown` is already firing (root cause in `azure-k3d`).

### First mitigations
- If triggered immediately after a deployment, check `cd.yml` post-deploy output from `infra/scripts/verify_deploy_metrics.py`.
- Restart only the degraded TeaStore deployment if logs show transient connection pool exhaustion.
- Confirm Locust load level is within the 4 vCPU / 20 GB RAM host budget.

### What NOT to do (known footguns)
- Do **not** assume sampling is skewing `spanmetrics` — `spanmetrics` runs at Spoke Edge *before* `tail_sampling`.
- Do **not** bypass `tail_sampling` by setting 100% sampling on all traffic (will overwhelm Tempo/MinIO on 20 GB RAM).

### Escalation / Rollback
Trigger rollback via `kubectl --context k3d-<cluster> -n teastore rollout undo deployment/<service>` or approve remediation in Telegram (`remediate.yml`).

### Related queries
```promql
sum(rate(traces_spanmetrics_calls_total{status_code="STATUS_CODE_ERROR"}[5m]))
/ sum(rate(traces_spanmetrics_calls_total[5m]))
histogram_quantile(0.95, sum(rate(traces_spanmetrics_latency_bucket[5m])) by (le))
```

---

## RB-04: OTel Collector Memory & Dropped Spans

**Alert:** `HubGatewayDroppedSpansHigh`

### Summary
The Hub OTel Gateway (1 replica running `servicegraph` + `tail_sampling`) or a Spoke Edge Collector is dropping or refusing spans due to memory pressure or backpressure.

### How to confirm
1. Expand **Row 2** of `01 - Multi-Cloud Command Center` and inspect `otelcol_exporter_send_failed_spans_total` and `otelcol_processor_refused_spans_total`.
2. Check collector memory: `kubectl --context k3d-hub-k3d -n monitoring top pods -l app=otel-hub-gateway` (and spoke edge collectors).
3. Inspect `tail_sampling` settings (`decision_wait: 5s`, `num_traces: 2000`) against current trace ingestion rate.

### First mitigations
- Confirm Tempo and MinIO (`raw` bucket with `gzip` compression) are healthy and reachable from Hub Gateway.
- Restart the collector only if memory is pinned near the limit after traffic subsides.
- Verify no high-cardinality noise endpoints (e.g., `/isready`, `/finished`, `/status`) bypassed `filter/drop_noise`.

### What NOT to do (known footguns)
- Do **not** scale Hub Gateway to `> 1` replica without adding a trace-ID load-balancing exporter in front of it (breaks `servicegraph` and `tail_sampling` trace integrity).
- Do **not** remove `redaction` processor from Spoke Edge.

### Escalation / Rollback
Check host RAM usage (`docker stats`). Reduce Locust concurrency if the 4 vCPU / 20 GB RAM host is saturated.

### Related queries
```promql
rate(otelcol_processor_refused_spans_total[5m])
rate(otelcol_exporter_send_failed_spans_total[5m])
```

---

## RB-05: Prometheus Target Down

**Alert:** `PrometheusTargetDown`

### Summary
Prometheus on `hub-k3d` failed to scrape a configured target or lost OTLP ingestion from the Hub Gateway (`/api/v1/otlp`).

### How to confirm
1. Port-forward Prometheus (`kubectl --context k3d-hub-k3d -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090`) and inspect `/targets`.
2. Check Prometheus logs for `out_of_order_time_window` or scrape timeout errors.

### First mitigations
- Verify the target pod is `Running` and `Ready`.
- Re-apply monitoring config via `python -m infra.cli deploy --delta` if a `ServiceMonitor` or `NetworkPolicy` is out of sync.

### What NOT to do (known footguns)
- Do **not** disable `--web.enable-otlp-receiver` or widen `min-block-duration` / `max-block-duration` away from `2h` (conflicts with Thanos Sidecar).

### Escalation / Rollback
Check Row 2 of `01 - Multi-Cloud Command Center` for OTel pipeline errors and inspect `NetworkPolicy` rules in `monitoring`.

### Related queries
```promql
up == 0
```

---

## RB-06: Thanos Sidecar Upload Failed & Compact Halted

**Alerts:** `ThanosSidecarUploadFailed`, `ThanosCompactHalted`

### Summary
Thanos Sidecar failed to ship a 2h TSDB block to MinIO (`thanos` bucket), or Thanos Compactor halted due to overlapping blocks or MinIO errors.

### How to confirm
1. Check pods in `hub-k3d`: `kubectl --context k3d-hub-k3d -n monitoring get pods -l 'app.kubernetes.io/name in (thanos-compact,thanos-storegateway)'`.
2. Check MinIO health in `storage` namespace: `kubectl --context k3d-hub-k3d -n storage get pods`.
3. Inspect logs of `thanos-sidecar` and `thanos-compact` for S3 permission, bucket missing, or overlapping block messages.

### First mitigations
- Confirm all 4 MinIO buckets (`thanos`, `loki`, `tempo`, `raw`) exist and versioning is **suspended** on `thanos`, `loki`, and `tempo` (enabled only on `raw` with 30d noncurrent ILM).
- If `minio-init-buckets` job has not completed, re-apply it via `python -m infra.cli deploy --delta`.

### What NOT to do (known footguns)
- Do **not** enable bucket versioning on `thanos`, `loki`, or `tempo` (creates delete markers that bloat MinIO and break compaction).
- Do **not** run two replicas of Thanos Compactor simultaneously.

### Escalation / Rollback
Inspect MinIO PVC usage and verify S3 credentials decrypted via SOPS RAM match between `storage` and `monitoring`.

### Related queries
```promql
rate(thanos_shipper_upload_failures_total[5m])
```

---

## RB-07: mTLS Certificate Expiry Soon

**Alert:** `CertManagerCertExpirySoon`

### Summary
A `cert-manager` ECDSA P-256 certificate (90d lifetime, 15d `renewBefore`) has less than 7 days remaining, or spoke certificates synced via `sync-certs` are nearing expiry.

### How to confirm
1. Run `make status` to inspect live x509 expiry on `aws-k3d` and `azure-k3d` spokes.
2. Check certificates on `hub-k3d`: `kubectl --context k3d-hub-k3d -n monitoring get certificate,certificaterequest`.

### First mitigations
- Verify `cert-manager` controller pods are healthy on `hub-k3d`.
- Re-run `python -m infra.cli deploy --delta` to trigger `sync-certs` from `hub-k3d` to spokes after renewal.
- Confirm OTel Hub Gateway reloads certs automatically (`reload_interval: 1h`).

### What NOT to do (known footguns)
- Do **not** commit private keys or decrypted `.env` files to Git when troubleshooting certificates.

### Escalation / Rollback
Check `cert-manager` webhook and issuer status (`kubectl --context k3d-hub-k3d describe clusterissuer`).

### Related queries
```promql
(certmanager_certificate_expiration_timestamp_seconds - time()) / 86400 < 7
```

---

## RB-08: Pod OOMKilled & ChatOps Remediation

**Alert:** `PodOOMKilled`

### Summary
A container exceeded its memory limit (common on TeaStore JVM pods if heap + Metaspace + OTel Agent exceed `512Mi`–`768Mi`, or under excessive Locust load on 20 GB RAM).

### How to confirm
1. Check termination reason: `kubectl --context k3d-<cluster> -n <ns> get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[*].lastState.terminated.reason}{"\n"}{end}'`.
2. Expand **Row 2** of `01 - Multi-Cloud Command Center` (JVM Heap & Container RAM % vs Limit).

### First mitigations
- Confirm TeaStore uses `-XX:MaxRAMPercentage=65.0` (not fixed `-Xmx192m`) and `image`/`recommender` have `640Mi–768Mi` limits.
- Use the Telegram `[Approve Action]` button (allowlisted User ID → `remediate.yml` `workflow_dispatch` on Self-Hosted Runner) for safe restart/rollback.

### What NOT to do (known footguns)
- Do **not** grant write RBAC permissions directly to Robusta; Robusta must remain **Read-Only** (`kubewatch: false`).
- Do **not** raise all pod memory limits blindly without checking the 20 GB RAM ceiling.

### Escalation / Rollback
Check `alertmanager-loki-bridge` history in **Row 3** and Loki app logs (7d retention) for stacktraces prior to termination.

### Related queries
```promql
kube_pod_container_status_terminated_reason{reason="OOMKilled"} > 0
```
