# 04 — Observability Storage & Role-Based Dashboards

> **Document Class:** Domain Deep-Dive (Architecture Companion)  
> **Hardware Ceiling:** WSL2 **4 vCPU / 20 GB RAM** (`hub-k3d`, `aws-k3d`, `azure-k3d`)  
> **Primary Evidence:** [`deploy/platform/storage/minio/07-job-init-buckets.yaml`](../../deploy/platform/storage/minio/07-job-init-buckets.yaml), [`deploy/platform/observability/loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml), [`infra/scripts/generate_command_center_dashboard.py`](../../infra/scripts/generate_command_center_dashboard.py)

---

## 1. Problem Statement & Design Invariants

Nền tảng giám sát đa đám mây phải lưu trữ đồng thời ba tín hiệu chính (metrics, logs, traces), lịch sử cảnh báo và bằng chứng điều tra sự cố (forensics) trong giới hạn **4 vCPU / 20 GB RAM** và một ổ đĩa ảo MinIO cố định **`10Gi`**. Nếu triển khai kiến trúc microservices phân tán cho Loki/Tempo/Thanos hoặc giữ chung một bảng điều khiển quá tải, hệ thống sẽ vượt trần bộ nhớ và đối mặt với nguy cơ tràn PVC dùng chung khi chạy kiểm thử chịu tải dài hạn (soak test 15 phút / 500 users).

Bốn bất biến thiết kế chi phối miền lưu trữ và trực quan hóa:

1. **Compute–Storage Separation trên 4 bucket MinIO:** Toàn bộ backend lưu trữ giữ dữ liệu cục bộ ngắn hạn và đẩy dữ liệu dài hạn xuống đối tượng S3 (MinIO namespace `storage`) để tiết kiệm RAM thường trú.
2. **Bảo vệ PVC `10Gi` kết hợp bất biến hóa bằng chứng Forensics:** Bật object versioning và chính sách ILM hết hạn 7 ngày có phạm vi prefix (`otlp-normalized/`) trên bucket `raw`, tuyệt đối không đặt `--expire-days` lên toàn bucket để bảo vệ `raw/forensics/`.
3. **Zero-Sidecar Log Alerting:** Sử dụng Loki `singleBinary` kèm Local Ruler (`storage.type: local`, `0 MiB` sidecar RAM) thay vì triển khai Thanos Ruler hoặc Loki sidecar container.
4. **Contract-Driven 3-Dashboard Structure:** Giữ cố định 3 Grafana dashboards theo vai trò (`01-command-center.json`, `02-observability-infra.json`, `03-devsecops-governance.json`), chuẩn hóa trên Golden Signals/RED, đặt các hàng truy vấn nặng ở trạng thái `collapsed: true`, và kiểm tra tự động mọi metric qua `tests/scripts/test_schema_dashboard_mapping.py`.

---

## 2. Architecture & Data/Control Flow

![D3 Storage Tiers and Role-Based Dashboards](../diagrams/editorial/D3_Storage_Dashboards.png)
*Hình 3: Phân tầng lưu trữ MinIO/Thanos/Loki/Tempo và 3 Grafana Dashboards (`D3_Storage_Dashboards.png`).*

Luồng dữ liệu phân tầng theo vòng đời:
- **Metrics:** OTel Edge tính `spanmetrics` trên 100% spans trước khi sampling, gửi về Hub Gateway và đẩy vào Prometheus (`enableOTLPReceiver: true`, `disableCompaction: true`). Thanos Sidecar tải block 2 giờ lên bucket `thanos`.
- **Logs:** Log ứng dụng từ Edge `filelog` (bao gồm cả namespace `teastore-data` sau Wave 1 F4) đi qua Hub Gateway vào Loki (`retention_period: 168h` / `7d`), trong khi các stream kiểm toán (`job=~"cicd-security|alertmanager-history|soar-audit|cloud-audit"`) được ghi đè retention **`2160h` (`90d`)**.
- **Traces:** Sau `tail_sampling` tại Hub Gateway (`ERROR`, `>=500ms`, `20%` baseline), traces được ghi vào Tempo (`vParquet4`, ILM `3d`).
- **Raw & Forensics:** Bucket `raw` bật versioning. Telemetry chuẩn hóa ghi vào tiền tố `otlp-normalized/` và hết hạn sau 7 ngày qua rule `raw-otlp-ilm`; gói bằng chứng Playbook 1 ghi vào `raw/forensics/<incident_id>/forensics.tar.gz` bằng chữ ký AWS SigV4 và không bị rule hết hạn object hiện hành tác động.

---

## 3. Implementation & Configuration Evidence

### 3.1 MinIO PVC `10Gi`, Versioning & Prefix-Scoped ILM

Manifest [`deploy/platform/storage/minio/03-pvc.yaml`](../../deploy/platform/storage/minio/03-pvc.yaml) cấp phát PVC dùng chung `minio-data` dung lượng **`10Gi`** (`ReadWriteOnce`), được mount tại `/data` trong single-node StatefulSet (`deploy/platform/storage/minio/04-statefulset.yaml`). Job khởi tạo idempotent [`deploy/platform/storage/minio/07-job-init-buckets.yaml`](../../deploy/platform/storage/minio/07-job-init-buckets.yaml) dùng image distroless `cgr.dev/chainguard/minio-client` ghim digest `@sha256` để áp dụng chính sách theo từng bucket:

| Bucket | Versioning | ILM / Retention Policy | Config Evidence |
| :--- | :--- | :--- | :--- |
| `thanos` | Tắt (`unversioned`) | Quản lý bởi Thanos Compactor (`7d` raw, `30d` 5m, `90d` 1h) | Init `create-buckets` |
| `loki` | Tắt (`unversioned`) | Quản lý bởi Loki Compactor (`168h` default, `2160h` audit) | Init `create-buckets` + `loki/values.yaml:73-77` |
| `tempo` | Tắt (`unversioned`) | `--expire-days 3` (`72h`) | Main container `tempo-ilm` |
| `raw` | **Bật** (`version enable local/raw`) | Toàn bucket: `--noncurrent-expire-days 30 --expire-delete-marker`; riêng prefix `otlp-normalized/`: **`--expire-days 7`** | Init `raw-versioning`, `raw-ilm`, `raw-otlp-ilm` |

Quy tắc prefix-scoped trong `raw-otlp-ilm`:

```yaml
        - name: raw-otlp-ilm
          image: cgr.dev/chainguard/minio-client@sha256:7ef91570af4952075a0443f8f936a6e4360066a78f022ab12b4d27a2004bb44b
          imagePullPolicy: IfNotPresent
          args:
            - ilm
            - rule
            - add
            - local/raw
            - --prefix
            - otlp-normalized/
            - --expire-days
            - "7"
```

Cấu hình này giải quyết nguy cơ `otlp-normalized/` tích tụ vô thời hạn làm đầy PVC `10Gi` (kéo sập đồng thời Thanos, Loki và Tempo), đồng thời bảo toàn nguyên vẹn toàn bộ phiên bản của gói bằng chứng dưới `raw/forensics/`.

### 3.2 Loki `TSDB v13`, Prometheus/Thanos & Tempo

Tại [`deploy/platform/observability/loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml):
- `deploymentMode: SingleBinary`, `replicas: 1` (`requests: 100m/256Mi`, `limits: 500m/768Mi`), `schema: v13` với `store: tsdb`, `object_store: s3`.
- Chống nổ cardinality bằng `default_resource_attributes_as_index_labels` (giới hạn 15 label/series); các trường cardinality cao như `k8s.pod.name`, `service.instance.id`, `trace_id`, và `client_ip` giữ ở Structured Metadata hoặc JSON body thay vì index label.
- `limits_config.retention_stream` áp dụng `period: 2160h` (`90d`) cho `{job=~"cicd-security|alertmanager-history|soar-audit|cloud-audit"}`.
- `rulerConfig.storage.type: local` mount ConfigMap `loki-alert-rules` trực tiếp tại `/etc/loki/rules/fake` (`readOnly: true`), loại bỏ sidecar container (`sidecar.rules.enabled: false`).

Prometheus + Thanos (`0.39.2`) tắt compaction cục bộ (`disableCompaction: true`), giữ dữ liệu cục bộ `24h` / `2GB`, và cấu hình `promoteResourceAttributes` (`k8s.cluster.name`, `cloud.provider`, `deployment.environment.name`, `service.name`, `service.namespace`). Tempo `2.9.0` lưu trace theo định dạng `vParquet4` trên bucket `tempo` với ILM `3d`.

### 3.3 Ba Grafana Dashboards & Khắc phục Lệch Schema

Bộ sinh tự động [`infra/scripts/generate_command_center_dashboard.py`](../../infra/scripts/generate_command_center_dashboard.py) xuất 3 tệp JSON (`schemaVersion: 39`, `lineInterpolation: "linear"`, `0 MiB` RAM phát sinh thêm) chuẩn hóa theo **Golden Signals / RED**:

1. **`01-command-center.json` (*Executive & SLO Command Center*):** Trạng thái cụm, Pyrra SLO Error Budget (`28d`), Latency P95, Active Requests, Critical Firing Alerts.
   - **Fix CPU% (`Panel 11`):** Đổi `sum by (k8s_cluster_name)` thành `avg by (k8s_cluster_name)` trên `k8s_node_cpu_utilization{k8s_cluster_name=~"$cluster"}` để tránh vượt quá `100%` khi cụm có từ 2 node trở lên, đồng nhất với Dashboard 02 Panel 201.
2. **`02-observability-infra.json` (*Observability & Infra Deep-Dive*):**
   - **Fix lọc `$cluster`:** Bổ sung `{k8s_cluster_name=~"$cluster"}` cho Panel 203 (`otelcol_exporter_send_failed_spans_total`, `otelcol_processor_refused_spans_total`) và Panel 205 (`mysql_commands_total`, `mysql_locks_total`).
   - **JVM Heap Limit (`Panel 204`):** Thêm target `B` vẽ `jvm_memory_limit_bytes{jvm_memory_type="heap",k8s_cluster_name=~"$cluster",service_name=~"$service"}` cạnh `jvm_memory_used_bytes`.
   - **Row 250 (`Pod Health, Spoke OOM & Storage`, `collapsed: true`):** Bổ sung 3 panel lazy-load: `Pod Restarts (Hub)` (`kube_pod_container_status_restarts_total`), `Spoke OOM Events (F1)` (Loki `object_reason=~"(?i)OOMKill(ing|ed)"`), và `Thanos Sidecar Upload Failures` (`thanos_shipper_upload_failures_total`).
3. **`03-devsecops-governance.json` (*DevSecOps & SOAR Governance*):** SARIF Open Findings (`7d`, deduped theo `tool_name, fingerprint`), hạn chứng chỉ mTLS Spoke, lịch sử cảnh báo `90d`.
   - **Row 350 (`SOAR Operations & Client IP Visibility`, `collapsed: true`):** Bổ sung Panel 351 (`Suspicious & Recent Client IPs` trên `teastore-webui`, lọc JSON `client_ip != ""` không đưa vào index label) và Panel 352 (`SOAR Remediation & Blocked IP Audit`, truy vấn `{job="soar-audit"} | json`).

> **Ghi chú đối chiếu schema (`telemetry-contracts/`):** Biến `$service` tiếp tục lấy từ `traces_spanmetrics_calls_total` nên không liệt kê `teastore-db` (MySQL không sinh trace spanmetrics); dữ liệu MySQL được theo dõi độc lập tại Panel 205. Đồng thời, `telemetry-contracts/model/metrics-mysql.yaml` hiện mô tả `mysql.operations` trong khi exporter OTel `0.166.0` thực tế xuất `mysql_commands_total` với nhãn `command` — được ghi nhận là điểm lệch cần đồng bộ ở đợt cập nhật Weaver tiếp theo.

---

## 4. Design Trade-offs & Alternatives

| Decision Dimension | Selected Design | Alternative Considered | Rationale & Residual Risk |
| :--- | :--- | :--- | :--- |
| **Loki Deployment Mode** | `SingleBinary` + Local Ruler (`256Mi–768Mi`, 0 MB sidecar) | Distributed Loki (read/write/backend + ring KV + sidecar) | Tiết kiệm > 2 GB RAM trên WSL2 `4 vCPU / 20 GB`. Đánh đổi: single-replica SPOF khi pod Loki restart. |
| **MinIO `raw` ILM Scope** | Prefix-scoped `--prefix otlp-normalized/ --expire-days 7` + bucket-level `--noncurrent-expire-days 30` | Bucket-wide `--expire-days 7` hoặc không đặt expire cho current object | Bảo vệ `raw/forensics/` khỏi bị xóa tự động sau 7 ngày đồng thời chặn đầy đĩa PVC `10Gi` trong soak test. Đánh đổi: thêm 1 initContainer ngắn hạn trong `minio-init-buckets`. |
| **Dashboard Organization** | 3 role-based dashboards + lazy-loaded `collapsed: true` rows (Row 250, Row 350) | 1 mega-dashboard hoặc tách 6+ dashboard nhỏ | Giảm tải truy vấn đồng thời lên Prometheus/Loki khi mở trang, giữ rõ phân tách vai trò Executive/Infra/DevSecOps. |
| **Client IP Tracking** | Truy vấn JSON động (`| json | client_ip != ""`) tại Panel 351 | Đưa `client_ip` vào Loki index labels | Tránh bùng nổ series cardinality trên Loki khi gặp tấn công brute-force phân tán. Đánh đổi: tốc độ quét LogQL chậm hơn index lookup. |

---

## 5. Verification & CI Guardrails

Toàn bộ bất biến lưu trữ và bảng điều khiển được khóa bằng các kiểm tra tự động (offline và CI):

1. **MinIO Versioning & ILM Guardrails:**
   - `pytest tests/unit/test_observability_configs.py tests/scripts/test_workloads_and_policies.py -v` — xác nhận thứ tự `initContainers` gồm `["create-buckets", "raw-versioning", "raw-ilm", "raw-otlp-ilm"]` và main container `tempo-ilm`, đảm bảo chỉ bucket `raw` bật versioning và prefix `otlp-normalized/` có ILM 7 ngày.
   - `yamllint deploy/platform/storage/minio/07-job-init-buckets.yaml` và `kubectl kustomize deploy/platform/storage/minio`.
   - Kiểm chứng live trên `k3d`: `mc ilm rule ls local/raw` xác nhận tồn tại đồng thời rule `noncurrent-expire-days: 30` (toàn bucket) và `expire-days: 7` (prefix `otlp-normalized/`).
2. **Dashboard Schema & Contract Guardrails:**
   - `python infra/scripts/generate_command_center_dashboard.py --check` — phát hiện drift giữa generator và 3 tệp JSON đã commit, đồng thời kiểm tra số lượng collapsed rows (`3`).
   - `pytest tests/scripts/test_schema_dashboard_mapping.py -v` — bắt buộc mọi PromQL metric xuất hiện trong 3 dashboard và alert rules phải được đăng ký trong hợp đồng `docs/architecture/architecture.md`.
   - `ruff check infra/scripts/generate_command_center_dashboard.py`.
