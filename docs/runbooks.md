# Operational Runbooks (`v4.0`)

Hướng dẫn xử lý sự cố hợp nhất cho nền tảng `multicloud-monitoring` (`hub-k3d`, `aws-k3d`, `azure-k3d` trên trần `4 vCPU / 20 GB RAM` WSL2).
Hệ thống trực quan hóa sử dụng **6 Grafana Dashboards** theo vai trò (`deploy/platform/observability/grafana/dashboards/`):
- **D01 (`01-command-center.json`):** Executive & SLO Command Center.
- **D02 (`02-observability-infra.json`):** Infrastructure & Kubernetes Deep-Dive.
- **D03 (`03-devsecops-governance.json`):** DevSecOps & SOAR Governance (SARIF, Alert History, SOAR Audit).
- **D04 (`04-app-performance.json`):** Application Performance & Distributed Tracing (RED, Tempo ServiceMap, TraceQL).
- **D05 (`05-pipeline-storage.json`):** Observability Pipeline & Storage (OTel 3-signal, Thanos, Loki/Tempo/MinIO PVC).
- **D06 (`06-incident-investigation.json`):** Incident Investigation (điểm vào deep-link từ Robusta/Telegram).

Toàn bộ lịch sử cảnh báo (`firing` và `resolved`) được lưu trữ trong Loki dưới nhãn `job="alertmanager-history"` (`90d` retention) qua `alertmanager-loki-bridge`.

## Alert-to-Runbook Routing Matrix

| ID | Active Alert (Legacy Alias) | Severity | Runbook Section | Primary Dashboard |
| :--- | :--- | :--- | :--- | :--- |
| RB-01 | `CrossClusterReachabilityDown` (`SpokeClusterHeartbeatAbsent`) | `critical` | [Spoke Cluster Heartbeat Absent](#rb-01-spoke-cluster-heartbeat-absent) | D01 (`Cluster Health`) & D06 |
| RB-02 | `MySQLDown` | `critical` | [MySQL Down & Database Latency](#rb-02-mysql-down--database-latency) | D02 (`MySQL Ops & Waited Locks`) & D06 |
| RB-03 | `ErrorBudgetBurn` (`TeaStoreHighErrorRate`) | `critical` | [TeaStore High Error Rate / Latency](#rb-03-teastore-high-error-rate--latency) | D01 (`Pyrra Burn Rate`) & D04 (`RED / Traces`) |
| RB-04 | `ErrorBudgetBurn` (`TeaStoreHighLatency`) | `critical` | [TeaStore High Error Rate / Latency](#rb-03-teastore-high-error-rate--latency) | D04 (`Latency P50/P95/P99 & Slow Traces`) |
| RB-05 | `OTelCollectorDown`, `HubGatewayDroppedSpansHigh` | `critical` | [OTel Collector Memory & Dropped Spans](#rb-04-otel-collector-memory--dropped-spans) | D05 (`OTel Collector Failed & Refused / Queue`) |
| RB-06 | `PrometheusTargetDown` | `critical` | [Prometheus Target Down](#rb-05-prometheus-target-down) | D05 (`Backend Targets Up`) |
| RB-07 | `ThanosSidecarUploadFailed` (`ThanosCompactHalted`) | `critical` | [Thanos Sidecar Upload Failed & Compact Halted](#rb-06-thanos-sidecar-upload-failed--compact-halted) | D05 (`Thanos Upload Failures & Storage PVC`) |
| RB-08 | `CertificateExpiringSoon` (`CertManagerCertExpirySoon`) | `critical` | [mTLS Certificate Expiry Soon](#rb-07-mtls-certificate-expiry-soon) | D03 (`mTLS Cert Expiry (Spoke vs Hub)`) |
| RB-09 | `HubPodOOMKilled`, `SpokePodOOMKilled` (`PodOOMKilled`) | `critical` | [Pod OOMKilled & ChatOps Remediation](#rb-08-pod-oomkilled--chatops-remediation) | D02 (`JVM / Spoke OOM Events`) & D06 |
| RB-10 | `TeaStoreOffHoursSensitiveAccess`, `TeaStoreAuthErrorSpike`, `TeaStoreSuspiciousClientIPBurst`, `TeaStoreDistributedAuthBurst` | `critical` | [Pod OOMKilled & ChatOps Remediation](#rb-08-pod-oomkilled--chatops-remediation) | D03 (`SOAR Audit / Client IPs`) & D06 |

## Quick Lifecycle Commands

- **Bootstrap (khởi tạo lần đầu / dựng lại toàn bộ):** `make up` (chạy `setup-mirrors` cho `mc-registry-{dockerhub,quay,ghcr}`, tạo 3 cụm `k3d` với `max_workers=2` và `--secrets-encryption`, áp dụng manifest qua giải mã SOPS trong RAM + `kubectl apply --server-side`).
- **Cập nhật gia tăng (không dựng lại cụm):** `python -m infra.cli deploy --delta`
- **Kiểm tra sức khỏe & hạn chứng chỉ x509 của Spoke:** `make status` (hoặc `python -m infra.cli status`)
- **Kiểm tra tĩnh offline:** `make validate`
- **Kiểm chứng hồi quy sau deploy / auto-rollback:** thực thi bởi `.github/workflows/cd.yml` qua `infra/scripts/verify_deploy_metrics.py --auto-rollback`.

---

## RB-01: Spoke Cluster Heartbeat Absent

**Alert:** `SpokeClusterHeartbeatAbsent`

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
Nếu Spoke vẫn không kết nối được tới `hub-k3d`, kiểm tra Docker bridge `mc-monitoring-net` (`docker network inspect mc-monitoring-net`) và xem lịch sử trong D03 (`Alert History (90d)`).

### Related queries
```promql
absent(up{k8s_cluster_name=~"aws-k3d|azure-k3d"})
```

---

## RB-02: MySQL Down & Database Latency

**Alert:** `MySQLDown`

### Summary
`MySQLDown` kích hoạt khi `absent(mysql_operations_total{k8s_cluster_name="azure-k3d"})` đúng, cho thấy tầng dữ liệu MySQL trong namespace cô lập **`teastore-data`** (Wave 1 F4) hoặc bộ thu `mysql` receiver trên `azure-k3d` đang gián đoạn. Alertmanager sẽ tự động ức chế (inhibit) các cảnh báo con kéo theo từ `MySQLDown`.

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

**Alerts:** `TeaStoreHighErrorRate`, `TeaStoreHighLatency`

### Summary
Cảnh báo SLO dựa trên triệu chứng, đồng bộ với Pyrra (`99.5%` availability, `95% < 500ms` latency trong `28d`). Do kiến trúc Split-Pipeline tính `spanmetrics` trên **100% span hợp lệ** tại Spoke Edge *trước* bước `tail_sampling` ở Hub (`ERROR`, `>=500ms`, `20%` baseline), tỷ lệ lỗi và độ trễ P95/P99 không bị méo do lấy mẫu.

### How to confirm
1. Mở **D01 (`01-command-center.json`)** xem `Traffic & Errors` và `Latency P50/P95/P99`.
2. Mở **D02 (`02-observability-infra.json`) Row 100** (`Service Topology`, `Log Stream`, `Slow & Error Traces`) và lọc theo `trace_id` cho các trace chậm (`>=500ms`) hoặc lỗi.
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
/ sum(rate(traces_spanmetrics_calls_total[5m]))
histogram_quantile(0.95, sum(rate(traces_spanmetrics_duration_milliseconds_bucket[5m])) by (le))
```

---

## RB-04: OTel Collector Memory & Dropped Spans

**Alert:** `HubGatewayDroppedSpansHigh`

### Summary
Hub OTel Gateway (1 replica chạy `servicegraph` + `tail_sampling`) hoặc một Spoke Edge Collector đang làm rớt hoặc từ chối span do áp lực bộ nhớ hoặc backpressure.

### How to confirm
1. Mở **D02 Row 200** (`OTel Dropped & Refused`) để kiểm tra `otelcol_exporter_send_failed_spans_total` và `otelcol_processor_refused_spans_total` theo `$cluster`.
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
rate(otelcol_processor_refused_spans_total[5m])
rate(otelcol_exporter_send_failed_spans_total[5m])
```

---

## RB-05: Prometheus Target Down

**Alert:** `PrometheusTargetDown`

### Summary
Prometheus trên `hub-k3d` scrape thất bại một target hoặc mất kết nối nạp OTLP từ Hub Gateway (`/api/v1/otlp`).

### How to confirm
1. Port-forward Prometheus (`kubectl --context k3d-hub-k3d -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090`) và kiểm tra `/targets`.
2. Đọc log Prometheus tìm lỗi `out_of_order_time_window` hoặc scrape timeout.

### First mitigations
- Xác nhận pod target ở trạng thái `Running` và `Ready`.
- Áp dụng lại cấu hình monitoring qua `python -m infra.cli deploy --delta` nếu `ServiceMonitor` hoặc `NetworkPolicy` bị lệch.

### What NOT to do (known footguns)
- **Không** tắt `--web.enable-otlp-receiver` hoặc đổi `min-block-duration` / `max-block-duration` khác `2h` (xung đột với Thanos Sidecar).

### Escalation / Rollback
Kiểm tra **D02 Row 200** để phát hiện lỗi pipeline OTel và rà soát các `NetworkPolicy` trong namespace `monitoring`.

### Related queries
```promql
up == 0
```

---

## RB-06: Thanos Sidecar Upload Failed & Compact Halted

**Alerts:** `ThanosSidecarUploadFailed`, `ThanosCompactHalted`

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
Kiểm tra dung lượng PVC `minio-data` (`10Gi`) và xác minh thông tin S3 giải mã bằng SOPS trong RAM khớp giữa `storage` và `monitoring`.

### Related queries
```promql
rate(thanos_shipper_upload_failures_total[5m])
```

---

## RB-07: mTLS Certificate Expiry Soon

**Alert:** `CertManagerCertExpirySoon`

### Summary
Chứng chỉ lá ECDSA P-256 của `cert-manager` (hạn `90d`, `renewBefore: 15d`) còn dưới `7` ngày sử dụng, hoặc chứng chỉ đồng bộ xuống Spoke qua `sync-certs` sắp hết hạn.

### How to confirm
1. Chạy `make status` để kiểm tra hạn x509 trực tiếp trên `aws-k3d` và `azure-k3d`.
2. Kiểm tra trạng thái trên `hub-k3d`: `kubectl --context k3d-hub-k3d -n monitoring get certificate,certificaterequest`.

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
```

---

## RB-08: Pod OOMKilled & ChatOps Remediation

**Alert:** `PodOOMKilled`

### Summary
Một container vượt quá giới hạn RAM (thường gặp trên các pod JVM TeaStore khi heap + Metaspace + OTel Java Agent vượt `512Mi`–`768Mi`, hoặc khi tải Locust vượt ngưỡng trên `20 GB RAM`). Trên Spoke, sự kiện OOM được phát hiện bằng `k8sobjects` receiver + `logs/k8s_events` (`0 MiB` RAM thêm, không cần `kube-state-metrics`) và đánh giá bởi Loki Local Ruler (`k8s-oom-rules.yaml`).

### How to confirm
1. Kiểm tra lý do dừng container: `kubectl --context k3d-<cluster> -n <ns> get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.containerStatuses[*].lastState.terminated.reason}{"\n"}{end}'`.
2. Mở **D02** (`JVM Heap Usage vs Limit` và `Spoke OOM Events (F1)`) hoặc bấm deep-link sang **D06 (`06-incident-investigation.json`)** từ thông báo Robusta/Telegram.
3. Xem thông báo từ playbook Robusta **`OomEventAlertEnrichment`** (chỉ đọc) với 2 truy vấn tách bạch: sự kiện OOM trên `otel-collector-spoke` và log ứng dụng trước khi chết theo `k8s_namespace_name`.

### First mitigations
- Xác nhận TeaStore dùng `-XX:MaxRAMPercentage=65.0` (không cố định `-Xmx192m`) và `image`/`recommender` có limit `640Mi–768Mi`.
- Thực hiện duyệt khắc phục thủ công qua **GitHub Actions `workflow_dispatch`** (`.github/workflows/remediate.yml` hoặc `remediate-quarantine.yml` với allowlist `TELEGRAM_ALLOWED_USER_IDS`) vì môi trường `k3d` cục bộ không có public HTTPS endpoint để nhận callback webhook `[Approve Action]` trực tiếp từ Telegram.

### What NOT to do (known footguns)
- **Không** cấp quyền ghi RBAC trực tiếp cho Robusta; Robusta bắt buộc giữ chế độ **Read-Only** (`kubewatch: false`).
- **Không** tăng trần RAM toàn bộ pod một cách mù quáng mà bỏ qua giới hạn `20 GB RAM` của host.

### Escalation / Rollback
Kiểm tra lịch sử `alertmanager-loki-bridge` trên **D03 (`Alert History (90d)`)**, gói forensics `raw/forensics/` (kèm `metadata.json` UTC) và log ứng dụng trên Loki (`7d`) để tìm stacktrace trước thời điểm crash.

### Related queries
```promql
kube_pod_container_status_terminated_reason{reason="OOMKilled"} > 0
```
```logql
{service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"
```

---

## Linux Preflight & Live Verification (k3d)

Thực hiện tuần tự 5 giai đoạn dưới đây trên nhánh hiện tại (`refactor/platform-core-k3d`).
Tuân thủ tuyệt đối các ràng buộc an toàn bên dưới.

### Ràng buộc cứng
1. **Không chạy code review toàn bộ dự án** và **không tự ý sửa kiến trúc** đã chốt.
2. **Bảo mật tuyệt đối:** Không in giá trị bí mật thật trong `.env` hay `.env.enc`, không chạy `sops -d` ra màn hình console.
3. **An toàn dữ liệu:** Không xóa `.out/bench/`, không xóa 9 file `.tgz` đang ghim trong `infra/versions.yaml` bên trong `.cache/charts/`, không chạy `make down` khi chưa được yêu cầu.
4. **Dừng ngay nếu có lỗi ở Giai đoạn 1–3:** Chỉ được chuyển sang Giai đoạn 5 (`make up` / live test) khi toàn bộ kiểm tra offline đã PASS.

### Giai đoạn 1: Nắm cấu trúc dự án (Chỉ đọc, tối đa 2 phút)
Đọc nhanh 4 tệp sau để nắm trạng thái hiện tại (`v4.0`):
- `docs/architecture/architecture.md`
- `Makefile`
- `infra/versions.yaml`
- `.env.example`

### Giai đoạn 2: Kiểm tra & Đồng bộ `.env` / `.env.enc`
- Kiểm tra sự tồn tại của `.env` và `.env.enc` trong working tree (chỉ kiểm tra tên key, không in value).
- Đối chiếu danh sách key với `.env.example` (3 nhóm: Bootstrap/Runner, Runtime Secrets, Local/Test Flags).
- Chạy `pytest tests/unit/test_env_contract.py -v` và `python3 infra/scripts/ci_helpers.py check-secrets`.
- Báo cáo ngay nếu thiếu biến nào cần người dùng bổ sung thủ công trước khi chạy `make up`.

### Giai đoạn 3: Chạy Offline CI & Bảo mật trên Linux
Chạy tuần tự các lệnh kiểm tra cục bộ (sử dụng `.venv` nếu có):
1. `ruff check infra/ tests/`
2. `bandit -r infra/ -lll`
3. `yamllint deploy/ .github/workflows/`
4. `python3 infra/scripts/generate_command_center_dashboard.py --check`
5. `pytest tests/unit/ tests/scripts/ -q`
6. `make validate` (render 9 Helm charts + 25 Kustomize targets + `kubeconform` + `kyverno-cli`).

### Giai đoạn 4: Kiểm kê `.cache/` và `.out/`
- Liệt kê các tệp trong `.cache/charts/` và đối chiếu với 9 chart trong `infra/versions.yaml`; chỉ xóa các tệp `.tgz` dư thừa/lỗi thời (orphan).
- Xác nhận `.out/kustomize/` và `.out/helm/` được sinh mới sạch sẽ từ `make validate` (giữ nguyên `.out/bench/` nếu có).
- Báo cáo ngắn gọn bảng tổng hợp các thư mục đã phát sinh (`.venv`, `.pytest_cache`, `.cache/charts`, `.out/*`) và dung lượng chiếm dụng (`du -sh .cache .out`).

### Giai đoạn 5: Chờ xác nhận trước khi chạy `Makefile` Live (`k3d`)
- **DỪNG LẠI** sau Giai đoạn 4 và báo cáo kết quả PASS/FAIL của từng bước.
- Chỉ khi người dùng xác nhận "Tiếp tục Giai đoạn 5", mới chạy tuần tự:
  1. `make up`
  2. `make status` (kiểm tra toàn bộ pod Ready và hạn chứng chỉ x509)
  3. **Kiểm chứng Live Metrics (`F-03`–`F-08`) qua Thanos Query & Loki:**
     Mở `port-forward` chạy nền (`thanos-query:9090`, `loki:3100`), chạy 6 truy vấn sau và báo cáo kết quả thực tế trước khi tắt `port-forward`:
     ```bash
     kubectl --context k3d-hub-k3d -n monitoring port-forward svc/thanos-query 9090:9090 >/tmp/pf-thanos.log 2>&1 &
     PF_THANOS=$!
     kubectl --context k3d-hub-k3d -n monitoring port-forward svc/loki 3100:3100 >/tmp/pf-loki.log 2>&1 &
     PF_LOKI=$!
     sleep 3

     # F-05 & F-07: MySQL metric names & locks label
     curl -sG 'http://localhost:9090/api/v1/label/__name__/values' | grep -E 'mysql_(operations|commands|locks)'
     curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=mysql_locks_total'

     # F-03 & F-04: Node CPU utilization & memory availability across 3 clusters
     curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (k8s_cluster_name) (k8s_node_cpu_usage)'
     curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (k8s_cluster_name) (k8s_node_memory_available_bytes)'

     # F-08: Pyrra recording rules
     curl -sG 'http://localhost:9090/api/v1/label/__name__/values' | grep -E 'pyrra_|burnrate'

     # F-06: Hub Gateway dual-export duplication check
     curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=count by (job, k8s_cluster_name) (traces_spanmetrics_calls_total)'

     # Backend ServiceMonitors (Loki, Tempo, MinIO) scraped as up == 1
     curl -sG 'http://localhost:9090/api/v1/query' --data-urlencode 'query=up{job=~".*(loki|tempo|minio).*"}'

     # OTel Collector 0.166.0 exact metric suffixes (metric_points / log_records)
     curl -sG 'http://localhost:9090/api/v1/label/__name__/values' | grep -E 'otelcol_exporter_send_failed'

     # All 6 dashboards provisioned in Grafana
     kubectl --context k3d-hub-k3d -n monitoring get cm -l grafana_dashboard=1

     kill "$PF_THANOS" "$PF_LOKI" 2>/dev/null || true
     ```
  4. **Kiểm chứng Robusta Runner Read-Only RBAC:**
     ```bash
     kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account get pods -n teastore        # expect: yes
     kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account get secrets -n monitoring   # expect: no
     kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account patch pods -n teastore      # expect: no
     kubectl --context k3d-hub-k3d auth can-i --as=system:serviceaccount:monitoring:robusta-runner-service-account create pods/exec -n teastore # expect: no
     ```
  5. Chạy vòng xác minh live còn lại (RBAC `teastore-data` 403, `mc ilm rule ls local/raw`, `teastore-registry` FQDN, và benchmark `wan_netem.py` + `run_ablation_benchmark.py`).