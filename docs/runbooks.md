# Operational Runbooks (`v4.1`)

Hướng dẫn vận hành, xử lý sự cố và kiểm chứng live hợp nhất cho nền tảng `multicloud-monitoring` (`hub-k3d`, `aws-k3d`, `azure-k3d` trên trần phần cứng WSL2 `4 vCPU / 20 GB RAM`).

Hệ thống trực quan hóa sử dụng **6 Grafana Dashboards** theo vai trò (`deploy/platform/observability/grafana/dashboards/`, sinh tự động từ `infra/scripts/generate_command_center_dashboard.py`):
- **D01 (`01-command-center.json`):** Executive & SLO Command Center (3-cluster parity, Pyrra SLO, Platform & Metadata Coverage).
- **D02 (`02-observability-infra.json`):** Observability & Infra Deep-Dive (Node CPU/RAM/Disk/Network 3 clusters, Top Pod Consumers, JVM, MySQL, Hub/Spoke OOM).
- **D03 (`03-devsecops-governance.json`):** DevSecOps & SOAR Governance (SARIF + Security Pipeline Health, mTLS Certs, Alert History, SOAR Audit).
- **D04 (`04-app-performance.json`):** Application Performance & Tracing (Service RED Summary, Tempo ServiceMap, TraceQL + Explore Waterfall link).
- **D05 (`05-pipeline-storage.json`):** Observability Pipeline & Storage (Targets Up, OTel Accepted/Failed/Queue 3-signal, Thanos, Loki/Tempo Ingest & 5xx, PVC).
- **D06 (`06-incident-investigation.json`):** Incident Investigation (điểm vào deep-link từ Robusta/Telegram).

Toàn bộ lịch sử cảnh báo (`firing` và `resolved`) được lưu trữ trong Loki dưới nhãn `job="alertmanager-history"` (`90d` retention) qua `alertmanager-loki-bridge`.

---

## Alert-to-Runbook Routing Matrix

| ID | Active Alert (Legacy Alias) | Severity | Runbook Section | Primary Dashboard |
| :--- | :--- | :--- | :--- | :--- |
| RB-01 | `CrossClusterReachabilityDown` (`SpokeClusterHeartbeatAbsent`) | `critical` | [RB-01: Spoke Cluster Heartbeat Absent](#rb-01-spoke-cluster-heartbeat-absent) | D01 & D06 |
| RB-02 | `MySQLDown`, `TeaStorePersistenceDown` | `critical` | [RB-02: MySQL Down & Database Latency](#rb-02-mysql-down--database-latency) | D02 & D06 |
| RB-03 | `ErrorBudgetBurn` (`TeaStoreHighErrorRate`, `TeaStoreHighLatency`) | `critical` | [RB-03: TeaStore High Error Rate / Latency](#rb-03-teastore-high-error-rate--latency) | D01 & D04 |
| RB-04 | `OTelCollectorDown`, `HubGatewayDroppedSpansHigh` | `critical` | [RB-04: OTel Collector Memory & Dropped Spans](#rb-04-otel-collector-memory--dropped-spans) | D05 & D06 |
| RB-05 | `PrometheusTargetDown` | `critical` | [RB-05: Prometheus Target Down](#rb-05-prometheus-target-down) | D05 |
| RB-06 | `ThanosSidecarUploadFailed` (`ThanosCompactHalted`) | `critical` | [RB-06: Thanos Sidecar Upload Failed & Compact Halted](#rb-06-thanos-sidecar-upload-failed--compact-halted) | D05 |
| RB-07 | `CertificateExpiringSoon` (`CertManagerCertExpirySoon`) | `critical` | [RB-07: mTLS Certificate Expiry Soon](#rb-07-mtls-certificate-expiry-soon) | D03 |
| RB-08 | `HubPodOOMKilled`, `SpokePodOOMKilled` (`PodOOMKilled`), SOAR Alerts (`TeaStoreOffHoursSensitiveAccess`, `TeaStoreAuthErrorSpike`, `TeaStoreSuspiciousClientIPBurst`, `TeaStoreDistributedAuthBurst`) | `critical` | [RB-08: Pod OOMKilled & ChatOps / SOAR Remediation](#rb-08-pod-oomkilled--chatops--soar-remediation) | D02, D03 & D06 |

---

## Quick Lifecycle Commands

- **Bootstrap (khởi tạo lần đầu / dựng lại toàn bộ):** `make up` (chạy `setup-mirrors` cho `mc-registry-{dockerhub,quay,ghcr}`, tạo 3 cụm `k3d` với `max_workers=2` và `--secrets-encryption`, áp dụng manifest qua giải mã SOPS trong RAM + `kubectl apply --server-side`).
- **Cập nhật gia tăng (không dựng lại cụm):** `python -m infra.cli deploy --delta`
- **Kiểm tra sức khỏe & hạn chứng chỉ x509 của Spoke:** `make status` (hoặc `python -m infra.cli status`)
- **Tái sinh & kiểm tra đồng bộ `telemetry-contracts` (OTel Weaver):**
  ```bash
  make -C telemetry-contracts generate-all && git diff --exit-code -w telemetry-contracts/
  ```
- **Tái sinh & kiểm tra drift 6 Grafana Dashboards:**
  ```bash
  python3 infra/scripts/generate_command_center_dashboard.py
  python3 infra/scripts/generate_command_center_dashboard.py --check
  ```
- **Kiểm tra tĩnh offline:** `make validate`
- **Kiểm chứng hồi quy sau deploy / auto-rollback:** thực thi bởi `.github/workflows/cd.yml` qua `infra/scripts/verify_deploy_metrics.py --auto-rollback`.

---

## RB-01: Spoke Cluster Heartbeat Absent

**Alert:** `CrossClusterReachabilityDown` *(Legacy: `SpokeClusterHeartbeatAbsent`)*

### Summary
Một trong hai cụm Spoke (`aws-k3d` hoặc `azure-k3d`) ngừng gửi telemetry hoặc metrics về `hub-k3d`.

### How to confirm
1. Chạy `make status` để kiểm tra trạng thái sẵn sàng của node và bảng ánh xạ CoreDNS `NodeHosts` trên cả 3 cụm.
2. Kiểm tra pod Edge Collector trên Spoke bị ảnh hưởng: `kubectl --context k3d-aws-k3d -n monitoring get pods` (hoặc `k3d-azure-k3d`).
3. Xác minh kết nối mTLS 1.3 trên cổng `:4317` (OTLP/gRPC) qua log của Edge Collector.

### First mitigations
- Áp dụng lại cấu hình bị drift mà không tạo lại cụm: `python -m infra.cli deploy --delta`.
- Nếu Edge Collector bị treo, khởi động lại có kiểm soát: `kubectl --context k3d-<spoke> -n monitoring rollout restart deployment/otel-collector`.
- Xác nhận tên miền `hub-gateway.hub.multicloud.local` phân giải đúng trong CoreDNS của Spoke.

### What NOT to do (known footguns)
- **Không** chạy `make down` chỉ để xử lý một cụm Spoke mất kết nối.
- **Không** tắt mTLS trên cổng `:4317` để né lỗi chứng chỉ.

### Escalation / Rollback
Nếu Spoke vẫn không kết nối được tới `hub-k3d`, kiểm tra Docker bridge `mc-monitoring-net` (`docker network inspect mc-monitoring-net`) và xem lịch sử trong **D03 (`Alert History`)**.

### Related queries
```promql
absent(up{k8s_cluster_name=~"aws-k3d|azure-k3d"})
```

---

## RB-02: MySQL Down & Database Latency

**Alerts:** `MySQLDown`, `TeaStorePersistenceDown`

### Summary
`MySQLDown` kích hoạt khi `absent(mysql_operations_total{k8s_cluster_name="azure-k3d"})` đúng, cho thấy tầng dữ liệu MySQL trong namespace cô lập **`teastore-data`** hoặc bộ thu `mysql` receiver trên `azure-k3d` đang gián đoạn. Alertmanager sẽ tự động ức chế (inhibit) các cảnh báo con kéo theo từ `MySQLDown`.

### How to confirm
1. Kiểm tra trạng thái pod: `kubectl --context k3d-azure-k3d -n teastore-data get pods -l app=teastore-db`.
2. Kiểm tra log: `kubectl --context k3d-azure-k3d -n teastore-data logs -l app=teastore-db --tail=100`.
3. Xác nhận `mysql` receiver trên Edge Collector của `azure-k3d` đang hoạt động và scrape cổng `3306` sang `teastore-db.teastore-data.svc.cluster.local:3306`.

### First mitigations
- Nếu pod restart liên tục hoặc treo, thực hiện rollout sạch: `kubectl --context k3d-azure-k3d -n teastore-data rollout restart statefulset/teastore-db`.
- Xác nhận tham số `--innodb-buffer-pool-size=256M` đang hoạt động và container không bị `OOMKilled`.

### What NOT to do (known footguns)
- **Không** truy vấn metric cũ `mysql_up` (đã loại bỏ); nền tảng dùng `mysql_operations_total`.
- **Không** chạy truy vấn phân tích nặng trực tiếp trên MySQL trong lúc đang chạy Locust benchmark.

### Escalation / Rollback
Nếu sự cố phát sinh ngay sau thay đổi manifest, hoàn tác bằng `kubectl --context k3d-azure-k3d -n teastore-data rollout undo statefulset/teastore-db` hoặc revert commit rồi chạy `python -m infra.cli deploy --delta`.

### Related queries
```promql
absent(mysql_operations_total{k8s_cluster_name="azure-k3d"})
rate(mysql_operations_total{k8s_cluster_name="azure-k3d"}[5m])
```

---

## RB-03: TeaStore High Error Rate / Latency

**Alert:** `ErrorBudgetBurn` *(Legacy: `TeaStoreHighErrorRate`, `TeaStoreHighLatency`)*

### Summary
Cảnh báo SLO dựa trên triệu chứng, đồng bộ với Pyrra (`99.5%` availability, `95% < 500ms` latency trong `28d`). Do kiến trúc Split-Pipeline tính `spanmetrics` trên **100% span hợp lệ** tại Spoke Edge *trước* bước `tail_sampling` ở Hub (`ERROR`, `>=500ms`, `20%` baseline), tỷ lệ lỗi và độ trễ P95/P99 không bị méo do lấy mẫu.

### How to confirm
1. Mở **D01 (`01-command-center.json`)** xem `Traffic & Errors (All Clusters)`, `Latency P50/P95/P99` và `Pyrra SLO Burn Rate`.
2. Mở **D04 (`04-app-performance.json`)** xem `Service RED Summary`, `Service Topology (Tempo ServiceMap)`, `Recent Slow & Error Traces` (bấm Data Link sang Tempo Explore Waterfall) và `Structured Application Error Logs`.
3. Kiểm tra xem `MySQLDown` có đang firing đồng thời (nguyên nhân gốc từ `azure-k3d` / `teastore-data`).

### First mitigations
- Nếu cảnh báo xuất hiện ngay sau khi deploy, kiểm tra kết quả của `infra/scripts/verify_deploy_metrics.py` ở CD Stage 8.
- Chỉ restart deployment TeaStore đang suy giảm nếu log cho thấy cạn kiệt connection pool tạm thời.
- Xác nhận mức tải Locust vẫn nằm trong giới hạn `4 vCPU / 20 GB RAM`.

### What NOT to do (known footguns)
- **Không** mặc định `tail_sampling` làm sai lệch `spanmetrics` — `spanmetrics` luôn chạy tại Spoke Edge trước sampling.
- **Không** tắt `tail_sampling` bằng cách đặt `100%` sampling thường trực (sẽ gây quá tải Tempo/MinIO trên máy `20 GB RAM`).

### Escalation / Rollback
Thực hiện rollback qua `kubectl --context k3d-<cluster> -n teastore rollout undo deployment/<service>` hoặc duyệt Playbook 0 qua GitHub Actions (`remediate.yml`, `workflow_dispatch`).

### Related queries
```promql
sum(rate(traces_spanmetrics_calls_total{status_code="STATUS_CODE_ERROR"}[5m]))
/ clamp_min(sum(rate(traces_spanmetrics_calls_total[5m])), 1e-6)
histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_duration_milliseconds_bucket[5m])))
```

---

## RB-04: OTel Collector Memory & Dropped Spans

**Alerts:** `OTelCollectorDown`, `HubGatewayDroppedSpansHigh`

### Summary
Hub OTel Gateway (1 replica chạy `servicegraph` + `tail_sampling`) hoặc một Spoke Edge Collector đang làm rớt/từ chối telemetry do áp lực bộ nhớ, nghẽn queue hoặc backpressure.

### How to confirm
1. Mở **D05 (`05-pipeline-storage.json`)** kiểm tra `OTel Accepted Throughput (3 Signals)`, `OTel Failed & Refused (3 Signals)` và `OTel Exporter Queue Utilization (%)` theo `$cluster` và `exporter`.
2. Kiểm tra bộ nhớ collector: `kubectl --context k3d-hub-k3d -n monitoring top pods -l app=otel-hub-gateway` (và các Edge Collector trên Spoke).
3. Đối chiếu cấu hình `tail_sampling` (`decision_wait: 5s`, `num_traces: 2000`) với lưu lượng trace đầu vào thực tế.

### First mitigations
- Xác nhận Tempo và MinIO (bucket `raw`, nhánh single-write `otlp-normalized/` nén `gzip`) đang khỏe và truy cập được từ Hub Gateway.
- Chỉ restart collector nếu RAM bị giữ sát trần sau khi lưu lượng đã giảm.
- Kiểm tra xem có endpoint nhiễu (`/isready`, `/finished`, `/status`) nào vượt qua `filter/drop_noise` hay không.

### What NOT to do (known footguns)
- **Không** scale Hub Gateway lên `> 1` replica nếu chưa đặt exporter cân bằng tải theo `trace_id` phía trước (sẽ làm hỏng tính toàn vẹn trace của `servicegraph` và `tail_sampling`).
- **Không** gỡ `redaction` processor khỏi Spoke Edge.

### Escalation / Rollback
Kiểm tra RAM toàn host bằng `docker stats`. Giảm số concurrent users của Locust nếu `4 vCPU / 20 GB RAM` đã bão hòa.

### Related queries
```promql
rate(otelcol_processor_memory_limiter_refused_spans_total[5m])
rate(otelcol_exporter_send_failed_spans_total[5m])
```

---

## RB-05: Prometheus Target Down

**Alert:** `PrometheusTargetDown`

### Summary
Prometheus trên `hub-k3d` scrape thất bại một target hoặc mất kết nối nạp OTLP từ Hub Gateway (`/api/v1/otlp`).

### How to confirm
1. Mở **D05 (`05-pipeline-storage.json`)** xem panel `Backend & Collector Targets Up`.
2. Port-forward Prometheus (`kubectl --context k3d-hub-k3d -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090`) và kiểm tra `/targets`.
3. Đọc log Prometheus tìm lỗi `out_of_order_time_window` hoặc scrape timeout.

### First mitigations
- Xác nhận pod target ở trạng thái `Running` và `Ready`.
- Áp dụng lại cấu hình monitoring qua `python -m infra.cli deploy --delta` nếu `ServiceMonitor` hoặc `NetworkPolicy` bị lệch.

### What NOT to do (known footguns)
- **Không** tắt `--web.enable-otlp-receiver` hoặc đổi `min-block-duration` / `max-block-duration` khác `2h` (xung đột với Thanos Sidecar).

### Escalation / Rollback
Kiểm tra **D05** để phát hiện lỗi pipeline OTel và rà soát các `NetworkPolicy` trong namespace `monitoring`.

### Related queries
```promql
up == 0
```

---

## RB-06: Thanos Sidecar Upload Failed & Compact Halted

**Alerts:** `ThanosSidecarUploadFailed` *(Legacy: `ThanosCompactHalted`)*

### Summary
Thanos Sidecar đẩy thất bại TSDB block `2h` lên MinIO (bucket `thanos`), hoặc Thanos Compactor dừng do block chồng lấn / lỗi S3.

### How to confirm
1. Kiểm tra pod trên `hub-k3d`: `kubectl --context k3d-hub-k3d -n monitoring get pods -l 'app.kubernetes.io/name in (thanos-compact,thanos-storegateway)'`.
2. Kiểm tra MinIO trong namespace `storage`: `kubectl --context k3d-hub-k3d -n storage get pods`.
3. Kiểm tra log của `thanos-sidecar` và `thanos-compact` để tìm lỗi quyền S3, thiếu bucket hoặc overlapping blocks.

### First mitigations
- Xác nhận đủ 4 bucket MinIO (`thanos`, `loki`, `tempo`, `raw`) tồn tại; **tắt versioning** trên `thanos`, `loki`, `tempo`. Riêng bucket `raw` **bật versioning** kèm `raw-otlp-ilm` (`--prefix otlp-normalized/ --expire-days 7`) để tránh đầy PVC `10Gi` và **`raw-ilm` (`--noncurrent-expire-days 30 --expire-delete-marker`)**, tuyệt đối **không** đặt `--expire-days` sớm cho `raw/forensics/`.
- Nếu job `minio-init-buckets` chưa hoàn tất, chạy lại qua `python -m infra.cli deploy --delta`.

### What NOT to do (known footguns)
- **Không** bật versioning trên `thanos`, `loki`, hoặc `tempo` (tạo delete marker làm phình PVC `10Gi` và hỏng compaction).
- **Không** chạy đồng thời 2 replica Thanos Compactor.

### Escalation / Rollback
Kiểm tra dung lượng PVC `minio-data` (`10Gi`) trên **D05 (`Storage PVC Capacity`)** và xác minh thông tin S3 giải mã bằng SOPS trong RAM khớp giữa `storage` và `monitoring`.

### Related queries
```promql
rate(thanos_shipper_upload_failures_total[5m])
```

---

## RB-07: mTLS Certificate Expiry Soon

**Alert:** `CertificateExpiringSoon` *(Legacy: `CertManagerCertExpirySoon`)*

### Summary
Chứng chỉ lá ECDSA P-256 của `cert-manager` (hạn `90d`, `renewBefore: 15d`) còn dưới `7` ngày sử dụng, hoặc chứng chỉ đồng bộ xuống Spoke qua `sync-certs` sắp hết hạn.

### How to confirm
1. Chạy `make status` để kiểm tra hạn x509 trực tiếp trên `aws-k3d` và `azure-k3d`.
2. Mở **D03 (`mTLS Cert Expiry & Ready Status`)** kiểm tra cả hạn chứng chỉ và `certmanager_certificate_ready_status`.
3. Kiểm tra trạng thái trên `hub-k3d`: `kubectl --context k3d-hub-k3d -n monitoring get certificate,certificaterequest`.

### First mitigations
- Xác nhận các pod `cert-manager` trên `hub-k3d` đang khỏe.
- Chạy `python -m infra.cli deploy --delta` để kích hoạt `sync-certs` đồng bộ chứng chỉ mới từ `hub-k3d` xuống các Spoke.
- Xác nhận OTel Collector tự nạp lại chứng chỉ theo `reload_interval: 1h`.

### What NOT to do (known footguns)
- **Không** commit khóa riêng tư hoặc tệp `.env` đã giải mã lên Git trong quá trình gỡ lỗi chứng chỉ.

### Escalation / Rollback
Kiểm tra trạng thái webhook và issuer của `cert-manager` (`kubectl --context k3d-hub-k3d describe clusterissuer`).

### Related queries
```promql
(certmanager_certificate_expiration_timestamp_seconds - time()) / 86400 < 7
certmanager_certificate_ready_status{condition="True"}
```

---

## RB-08: Pod OOMKilled & ChatOps / SOAR Remediation

**Alerts:** `HubPodOOMKilled`, `SpokePodOOMKilled`, `TeaStoreOffHoursSensitiveAccess`, `TeaStoreAuthErrorSpike`, `TeaStoreSuspiciousClientIPBurst`, `TeaStoreDistributedAuthBurst`

### Summary
- **OOMKilled:** Một container vượt quá giới hạn RAM (thường gặp trên các pod JVM TeaStore khi heap + Metaspace + OTel Java Agent vượt `512Mi`–`768Mi`, hoặc khi tải Locust vượt ngưỡng trên `20 GB RAM`). Trên Hub phát hiện qua `kube-state-metrics` (`HubPodOOMKilled`), trên Spoke phát hiện qua `k8sobjects` receiver + Loki Local Ruler (`SpokePodOOMKilled`, `+0 MiB` RAM).
- **SOAR Alerts:** Phát hiện hành vi truy cập bất thường / brute-force 401/403 bởi Loki Local Ruler và chuyển qua Robusta enrichment kèm `Client IP` (nếu có).

### How to confirm
1. Kiểm tra lý do dừng container: `kubectl --context k3d-<cluster> -n <ns> get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[*].lastState.terminated.reason}{"\n"}{end}'`.
2. Bấm thẳng 2 link trên thông báo Telegram từ Robusta (`Open PromQL/LogQL in Grafana Explore` và `Open D06 Incident Dashboard`).
3. Xem **D02** (`Hub OOM Events (KSM)` & `Spoke OOM Events (Loki)`) hoặc **D03** (`SOAR Operations & Client IP Visibility`).

### First mitigations
- Xác nhận TeaStore dùng `-XX:MaxRAMPercentage=65.0` (không cố định `-Xmx192m`) và `image`/`recommender` có limit `640Mi–768Mi`.
- Thực hiện duyệt khắc phục thủ công (HITL) qua **GitHub Actions `workflow_dispatch`** (`.github/workflows/remediate.yml`, `remediate-quarantine.yml`, hoặc `remediate-block-ip.yml` với allowlist `TELEGRAM_ALLOWED_USER_IDS`) vì môi trường `k3d` cục bộ không có public HTTPS endpoint để nhận callback webhook trực tiếp từ Telegram.

### What NOT to do (known footguns)
- **Không** cấp quyền ghi RBAC trực tiếp cho Robusta; Robusta bắt buộc giữ chế độ **Read-Only** (`kubewatch: false`, `readOnlyRootFilesystem: true`).
- **Không** tăng trần RAM toàn bộ pod một cách mù quáng mà bỏ qua giới hạn `20 GB RAM` của host.

### Escalation / Rollback
Kiểm tra lịch sử `alertmanager-loki-bridge` trên **D03 (`Alert History (7d–30d)`)**, gói forensics `raw/forensics/` (kèm `metadata.json` UTC) và log ứng dụng trên Loki (`7d`) để tìm stacktrace trước thời điểm crash.

### Related queries
```promql
kube_pod_container_status_last_terminated_reason{reason="OOMKilled",k8s_cluster_name="hub-k3d"} == 1
```
```logql
{service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"
```

---

## Linux Preflight & Live Verification (`k3d`)

Thực hiện tuần tự 5 giai đoạn dưới đây trên nhánh hiện tại (`refactor/platform-core-k3d`). Tuân thủ tuyệt đối các ràng buộc an toàn bên dưới.

### Ràng buộc cứng
1. **Không chạy code review toàn bộ dự án** và **không tự ý sửa kiến trúc** đã chốt.
2. **Bảo mật tuyệt đối:** Không in giá trị bí mật thật trong `.env` hay `.env.enc`, không chạy `sops -d` ra màn hình console.
3. **An toàn dữ liệu:** Không xóa `.out/bench/`, không xóa 9 file `.tgz` đang ghim trong `infra/versions.yaml` bên trong `.cache/charts/`, không chạy `make down` khi chưa được yêu cầu.
4. **Dừng ngay nếu có lỗi ở Giai đoạn 1–3:** Chỉ được chuyển sang Giai đoạn 5 (`make up` / live test) khi toàn bộ kiểm tra offline đã PASS.

### Giai đoạn 1: Nắm cấu trúc dự án (Chỉ đọc, tối đa 2 phút)
Đọc nhanh 4 tệp sau để nắm trạng thái hiện tại:
- `docs/architecture/architecture.md`
- `Makefile`
- `infra/versions.yaml`
- `.env.example`

### Giai đoạn 2: Kiểm tra & Đồng bộ `.env` / `.env.enc`
- Kiểm tra sự tồn tại của `.env` và `.env.enc` trong working tree (chỉ kiểm tra tên key, không in value).
- Đối chiếu danh sách key với `.env.example` (3 nhóm: Bootstrap/Runner, Runtime Secrets, Local/Test Flags — lưu ý kiểm tra key tùy chọn `GRAFANA_EXTERNAL_URL` nếu muốn trỏ HTTPS Ingress/Tunnel).
- Chạy `pytest tests/unit/test_env_contract.py -v` và `python3 infra/scripts/ci_helpers.py check-secrets`.
- Báo cáo ngay nếu thiếu biến nào cần người dùng bổ sung thủ công trước khi chạy `make up`.

### Giai đoạn 3: Chạy Offline CI, Telemetry Contract & Bảo mật trên Linux
Chạy tuần tự các lệnh kiểm tra cục bộ (sử dụng `.venv` nếu có):
1. `ruff check infra/ tests/ deploy/platform/alerting/robusta/playbooks/`
2. `bandit -r infra/ -lll`
3. `yamllint deploy/ .github/workflows/`
4. `make -C telemetry-contracts generate-all && git diff --exit-code -w telemetry-contracts/` *(đồng bộ OTel Weaver contract sau khi thêm metric `otelcol_receiver_accepted_*`)*
5. `python3 infra/scripts/generate_command_center_dashboard.py --check`
6. `pytest tests/unit/ tests/scripts/ -q`
7. `make validate` *(render 9 Helm charts + 25 Kustomize targets + `kubeconform` + `kyverno-cli`)*
8. Kiểm tra nhanh Helm template Robusta `0.53.0` (xác nhận RBAC read-only, `readOnlyRootFilesystem: true`, `kubewatch` disabled, zero `GITHUB_PAT`/`GITHUB_REPO`):
   ```bash
   helm template robusta .cache/charts/robusta-0.53.0.tgz -n monitoring -f deploy/platform/alerting/robusta/values.yaml \
     | grep -E "kind: (ClusterRole|Role|Deployment)|readOnlyRootFilesystem|kubewatch|GITHUB_"
   ```

### Giai đoạn 4: Kiểm kê `.cache/` và `.out/`
- Liệt kê các tệp trong `.cache/charts/` và đối chiếu với 9 chart trong `infra/versions.yaml`; chỉ xóa các tệp `.tgz` dư thừa/lỗi thời (orphan).
- Xác nhận `.out/kustomize/` và `.out/helm/` được sinh mới sạch sẽ từ `make validate` (giữ nguyên `.out/bench/` nếu có).
- Báo cáo ngắn gọn bảng tổng hợp các thư mục đã phát sinh (`.venv`, `.pytest_cache`, `.cache/charts`, `.out/*`) và dung lượng chiếm dụng (`du -sh .cache .out`).

### Giai đoạn 5: Chờ xác nhận trước khi chạy `Makefile` Live (`k3d`)
- **DỪNG LẠI** sau Giai đoạn 4 và báo cáo kết quả PASS/FAIL của từng bước.
- Chỉ khi người dùng xác nhận **"Tiếp tục Giai đoạn 5"**, mới chạy tuần tự:

#### 5.1 Bootstrap & Trạng thái cụm
1. `make up`
2. `make status` (kiểm tra toàn bộ pod Ready và hạn chứng chỉ x509 trên cả 3 cụm).
3. *(Lưu ý)* Nếu sau khi chạy `make status` mà `recommender` vẫn báo `Offline` trong bảng `TeaStore Service Status`, chạy rollout lại để service đăng ký lại vào `teastore-registry`:
   ```bash
   kubectl --context k3d-aws-k3d -n teastore rollout restart deployment/teastore-recommender && \
   kubectl --context k3d-aws-k3d -n teastore rollout status deployment/teastore-recommender --timeout=180s
   ```
   *(Hoặc chạy `.venv/bin/python -m infra.cli status --fix-teastore`).*

#### 5.2 Kiểm chứng Live Metrics (3-Cluster Parity & Backends) qua Thanos Query & Loki
Mở `port-forward` chạy nền (`thanos-query:9090`, `loki:3100`), chạy các truy vấn kiểm chứng và tắt `port-forward` sau khi xong:
```bash
kubectl --context k3d-hub-k3d -n monitoring port-forward svc/thanos-query 9090:9090 >/tmp/pf-thanos.log 2>&1 &
PF_THANOS=$!
kubectl --context k3d-hub-k3d -n monitoring port-forward svc/loki 3100:3100 >/tmp/pf-loki.log 2>&1 &
PF_LOKI=$!
sleep 3

# 1. 3-Cluster Parity (CPU / RAM / Disk qua hostmetrics trên cả aws-k3d, azure-k3d, hub-k3d)
curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (k8s_cluster_name) (system_cpu_time_seconds_total)'
curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (k8s_cluster_name) (system_memory_usage_bytes)'
curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (k8s_cluster_name) (system_filesystem_usage_bytes{mountpoint="/"})'

# 2. OTel Accepted Throughput & Failed suffixes (0.166.0)
curl -sG 'http://localhost:9090/api/v1/label/__name__/values' | grep -E 'otelcol_(receiver_accepted|exporter_send_failed)'

# 3. Loki & Tempo Ingest/Query Health + Backend ServiceMonitors up == 1
curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=up{job=~".*(otel-collector|prometheus|thanos|loki|tempo|minio|grafana|pyrra|alertmanager|robusta|cert-manager).*"}'
curl -sG 'http://localhost:9090/api/v1/label/__name__/values' | grep -E '(loki_distributor_bytes_received_total|tempo_distributor_spans_received_total)'

# 4. MySQL, Pyrra, Spanmetrics deduplication
curl -sG 'http://localhost:9090/api/v1/label/__name__/values' | grep -E 'mysql_(operations|locks)|pyrra_|burnrate'
curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (job, k8s_cluster_name) (traces_spanmetrics_calls_total)'

# 5. All 6 dashboards provisioned in Grafana
kubectl --context k3d-hub-k3d -n monitoring get cm -l grafana_dashboard=1

kill "$PF_THANOS" "$PF_LOKI" 2>/dev/null || true
```

#### 5.3 Live Checklist — Grafana Dashboards (D01–D06)
Mở Grafana (`kubectl --context k3d-hub-k3d -n monitoring port-forward svc/grafana 3000:3000`, truy cập `http://127.0.0.1:3000`) và kiểm tra nhanh:
- [ ] **D01:** `Clusters Reporting = 3` (xanh); `CPU & RAM Capacity` hiển thị đủ `aws-k3d`, `azure-k3d`, `hub-k3d`; bấm Data Link từ `Critical Firing Alerts` → nhảy sang **D06** giữ đúng `$cluster` và time range.
- [ ] **D02:** `Node CPU %`, `Node Memory`, `Node Disk %`, `Node Conditions`, `Pod Phases` đều có đủ 3 cluster; chọn `$node` lọc được 4 biểu đồ Node; bảng `Top Pod CPU & Memory Consumers` hiển thị gọn đơn vị bytes/cores.
- [ ] **D03:** `Security Pipeline Health` hiển thị trạng thái ingestion rõ ràng; `mTLS Cert Expiry & Ready Status` hiện đủ Spoke + Hub và `Ready = 1`.
- [ ] **D04:** `Service RED Summary` đủ 3 cột đơn vị (`req/s`, `%`, `ms`); bấm `traceID` trên `Recent Slow & Error Traces` mở thẳng **Tempo Explore Waterfall**.
- [ ] **D05:** `Backend & Collector Targets Up` hiện xanh đầy đủ; `OTel Accepted Throughput (3 Signals) > 0`; `Loki & Tempo Ingest/Query Health` có dữ liệu.
- [ ] **D06:** Chọn `$pod = All` không làm rối biểu đồ (`Top 10`); `Hub OOM Events (KSM)` và `Spoke OOM Events (Loki)` đặt cạnh nhau rõ ràng.

#### 5.4 Live Checklist — Robusta Alerting UX & Read-Only RBAC
1. **Kiểm chứng RBAC Read-Only của Robusta Runner:**
   ```bash
   kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account get pods -n teastore        # expect: yes
   kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account get secrets -n monitoring   # expect: no
   kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account patch pods -n teastore      # expect: no
   kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account create pods/exec -n teastore # expect: no
   ```
2. **Kiểm chứng Pod Robusta nạp custom playbooks sạch (không lỗi `ImportError` / `403`):**
   ```bash
   kubectl --context k3d-hub-k3d -n monitoring logs -l app.kubernetes.io/name=robusta-runner --tail=100 | grep -iE "multicloud_playbooks|incident_enrichment_action|error|traceback"
   ```
3. **Kiểm chứng End-to-End Telegram (Firing & Resolved):**
   - Bắn 1 synthetic test alert (hoặc dừng tạm 1 target không ảnh hưởng dữ liệu) để kích hoạt `CorePagingAlertEnrichment` / `OomEventAlertEnrichment`.
   - Xác nhận trên Telegram:
     - [ ] Tin nhắn hiển thị chuẩn 1 khối Markdown (có `🚨 [CRITICAL] ... — FIRING` và đổi sang `✅ ... — RESOLVED` khi phục hồi), không có khoảng trắng lỗi hay chuỗi `${...}` thô.
     - [ ] Có đúng **2 link bấm được** dùng `GRAFANA_EXTERNAL_URL`: **Open PromQL in Grafana Explore** (mở ra nạp sẵn đúng PromQL + khung thời gian) và **Open D06 Incident Dashboard** (lọc sẵn biến không rỗng).
     - [ ] Giữ nguyên ảnh PNG từ `graph_enricher` và file log đã redact (`recent-error-logs.txt` / `oom-diagnostics.txt`); không còn file `Alert labels.txt` thừa.

#### 5.5 Vòng xác minh live còn lại
- Kiểm chứng RBAC `teastore-data` (403), `mc ilm rule ls local/raw`, `teastore-registry` FQDN, và chạy benchmark `wan_netem.py` + `run_ablation_benchmark.py`.