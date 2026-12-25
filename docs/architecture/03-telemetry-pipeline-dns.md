# 03 — Telemetry Pipeline, Storage & Intra-Cluster DNS

> **Scope:** OTel Metrics-before-Sampling Split-Pipeline, Spoke OOM Monitoring (`k8sobjects` + `logs/k8s_events` at 0 MiB RAM), S3 Single-Write (`awss3/normalized`), Weaver v2 Schema-First Generation, and TeaStore Intra-Cluster Service DNS (`USE_POD_IP: "false"` + event-driven `sync-hosts`).
> **Resource Target:** **0 MiB** additional resident RAM; ~50% S3 write I/O reduction for metrics/logs and ~70%–80% reduction for traces.
> **Audit Evidence:** `superpowers/audit/01-spoke-oom-blindspot.md`, `superpowers/audit/03-s3-dual-write-cleanup.md`, `superpowers/audit/11-teastore-service-dns.md`.

---

## 1. Problem Statement & Design Invariants

Ba điểm nghẽn chính trong luồng thu thập dữ liệu, lưu trữ đối tượng và định tuyến dịch vụ TeaStore đã được xác định qua quá trình kiểm toán:

1. **Điểm mù `PodOOMKilled` trên cụm Spoke (F1):** Do `kube-state-metrics` chỉ được triển khai trên `hub-k3d` để tiết kiệm RAM, cảnh báo `PodOOMKilled` dựa trên `kube_pod_container_status_last_terminated_reason` hoàn toàn **mù** đối với các sự kiện kernel OOM xảy ra trên `aws-k3d` và `azure-k3d`.
2. **Ghi kép S3 tại Hub Gateway (F3):** Trước khi tối ưu, `otel-collector-hub` ghi đồng thời cả `awss3/raw` (`raw/otlp-raw/`, nhận 100% spans trước `tail_sampling`) và `awss3/normalized` (`raw/otlp-normalized/`, sau chuẩn hóa SemConv `v1.45.0` và `tail_sampling`) vào cùng PVC dùng chung `10Gi` (`minio-data`). Không có consumer, dashboard hay E2E test nào đọc lại `otlp-raw/`, gây lãng phí gấp 2x S3 I/O cho metrics/logs và ~3.3x–5x cho traces.
3. **Rủi ro Stale Pod IP nội cụm TeaStore (F11):** Cả 5 deployment TeaStore trên `aws-k3d` trước đây đặt `USE_POD_IP: "true"` và bỏ trống `HOST_NAME`. Khi một Pod bị restart, OOMKill hoặc bị SOAR Playbook 1 cách ly (`quarantine=true`), `teastore-registry` tiếp tục giữ Pod IP cũ cho tới khi heartbeat hết hạn, gây lỗi `Connection refused` / HTTP 500 dù Kubernetes `Service` ClusterIP đã trỏ tới Pod mới.

Các bất biến thiết kế (**Design Invariants**) bắt buộc:

- **Metrics-before-Sampling:** RED metrics (`spanmetrics` trên Edge) và topology edges (`servicegraph` trên Hub) **luôn** được tính trên 100% spans hợp lệ **trước** khi `tail_sampling` loại bỏ spans.
- **Zero-Overhead Spoke OOM Visibility:** Giám sát OOM trên Spoke phải tận dụng `k8sobjects` receiver và ClusterRole RBAC sẵn có trong `otel-collector-spoke` cùng Loki Local Ruler trên Hub, **không** cài thêm `kube-state-metrics` hay sidecar pod.
- **Single-Write Normalized S3 Archive:** Toàn bộ luồng lưu trữ S3 của OTel chỉ ghi duy nhất `awss3/normalized` (nén `gzip`, sau `redaction`), giữ nguyên bucket `local/raw` cho cả `otlp-normalized/` và dữ liệu điều tra SOAR `raw/forensics/`.
- **Weaver v2 Single Source of Truth:** Mọi thay đổi cấu hình Collector Edge/Hub phải chỉnh sửa từ template Jinja2 trong `telemetry-contracts/templates/` và regenerate; cấm sửa tay file YAML đích vì CI Stage 2 thực thi drift check nghiêm ngặt.
- **Stable Service DNS:** Các workload nội cụm `aws-k3d` phải đăng ký vào `teastore-registry` bằng Kubernetes Service FQDN (`USE_POD_IP: "false"`).

---

## 2. Architecture & Data/Control Flow

![D2 Telemetry Split-Pipeline and Dual-Mode Detection](../diagrams/editorial/D2_Telemetry_Split_Pipeline.png)
*Hình 2: Kiến trúc OTel Split-Pipeline, Spoke OOM `k8sobjects` và S3 single-write (`D2_Telemetry_Split_Pipeline.png`).*

Ba làn xử lý trên Hình 2:
- **Lane 1 (Build-Time Contract — CI Stage 2):** `Schema Registry` (`semconv` + OPA Rego) -> `OTel Weaver` (`.j2` templates) -> sinh ConfigMap cho Edge & Hub và kiểm tra `git diff --exit-code` để chống drift.
- **Lane 2 (Spoke Edge Collector):** `Receivers` (`OTLP`, `filelog`, `kubelet`, `k8sobjects (OOM)`) -> `resourcedetection` -> `filter + redaction` -> `spanmetrics` (tính trên 100% span hợp lệ **trước** khi sampling) -> `batch exporter` (`mTLS 1.3 :4317`).
- **Lane 3 (Hub Gateway):** `Hub Receivers` -> `transform/normalize` (kèm `preserve UTC ts`) -> tách luồng sang `servicegraph` (`100%` span pairs), `tail_sampling` (`ERROR | >=500ms | 20%`), và `LOGS DIRECT` vào `Prometheus`, `Tempo`, `Loki`, đồng thời ghi duy nhất một luồng nét đứt `AWSS3 GZIP` vào `MinIO raw (otlp-normalized gzip)`.

### 2.1 Storage-Compute Separation (MinIO 4 Buckets, 10Gi Shared PVC)

| Bucket | Engine | Versioning | Retention / ILM Policy | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `thanos` | Prometheus + Thanos (`min/max-block-duration=2h`, `out_of_order_time_window: 10m`) | Suspended | `7d` raw, `30d` 5m downsample, `90d` 1h downsample | Metrics dài hạn. |
| `loki` | Grafana Loki (`TSDB v13`) | Suspended | App logs `7d` (`168h`); `job="cicd-security"`, `job="alertmanager-history"`, `job="soar-audit"`, `job="cloud-audit"` `90d` (`2160h`) | Chạy kèm Local Ruler. |
| `tempo` | Grafana Tempo `2.9.0` (`vParquet4`) | Suspended | `3d` (`72h`) ILM expiration | Trace sau `tail_sampling`. |
| `raw` | OTel Hub `awss3/normalized` (`gzip`) + SOAR `remediate_quarantine.py` | **Enabled** | `--prefix otlp-normalized/ --expire-days 7`; `30d` noncurrent version & delete marker expiration | Chứa `otlp-normalized/` và `raw/forensics/` (đã loại bỏ `otlp-raw/`; không đặt hết hạn sớm cho `raw/forensics/`). |

### 2.2 Spoke OOM Monitoring (`k8sobjects` + `logs/k8s_events`)

- `deploy/platform/telemetry/otel-collector/edge/01-rbac.yaml` vốn đã cấp sẵn quyền `get`, `list`, `watch` trên resource `events`, nên giải pháp **không cần mở rộng RBAC**.
- Receiver `k8sobjects` watch resource `events` với `field_selector: "involvedObject.kind=Pod"` và đi vào pipeline tách biệt `logs/k8s_events` để không làm nhiễu `filelog` operator (`groupbyattrs`, `transform/logs`).
- Processor `filter/k8s_oom_events` lọc các event khớp cả hai biến thể `OOMKilling` và `OOMKilled`.
- `transform/cluster_id` tự động gắn `k8s.cluster.name`, `cloud.provider`, `cloud.region`, và `service.name: "otel-collector-spoke"` để giữ cardinality phẳng trong Loki.
- Trên `hub-k3d`, `Loki Local Ruler` (`ConfigMap/loki-alert-rules`, file `k8s-oom-rules.yaml`) phát hiện `{service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"` và bắn alert `PodOOMKilled` sang Alertmanager → Robusta (`OomEventAlertEnrichment` đã khớp sẵn tên alert này).

### 2.3 TeaStore Service DNS & Cross-Cluster `sync-hosts`

- **Nội cụm `aws-k3d`:** Cả 5 deployment (`01-registry` đến `05-webui`) chuyển sang `USE_POD_IP: "false"` và khai báo tường minh `HOST_NAME: teastore-<service>.teastore.svc.cluster.local`. Nhờ đó, Kubernetes `Service` ClusterIP xử lý cập nhật endpoint tức thì khi Pod restart hoặc mang nhãn `quarantine=true`.
- **Xuyên cụm `aws-k3d <-> azure-k3d`:** `teastore-persistence` (`azure-k3d`) giữ `USE_POD_IP: "false"`, `HOST_NAME: k3d-azure-k3d-server-0`, `REGISTRY_HOST: k3d-aws-k3d-server-0` (vì hai cụm không chia sẻ ClusterIP DNS), và `DB_HOST: teastore-db.teastore-data.svc.cluster.local` (sau khi tách F4).
- **Đồng bộ CoreDNS `NodeHosts` event-driven:** Lệnh `sync-hosts` trong `infra/cli.py` inspect IP Docker network của 6 container `k3d-{hub,aws,azure}-k3d-{server-0,serverlb}`, cập nhật `ConfigMap/coredns` và rollout restart CoreDNS khi bootstrap/khôi phục cụm — không dùng CronJob hay daemon thường trú.

---

## 3. Implementation & Configuration Evidence

| Component | Repository Path | Key Evidence |
| :--- | :--- | :--- |
| Edge Collector (generated) | `deploy/platform/telemetry/otel-collector/edge/02-configmap.yaml` | Line 31: `teastore-data_*`; Line 75: `k8sobjects`; Line 168: `filter/k8s_oom_events`; Lines 222–223: `service.namespace="teastore-data"` cho MySQL; Lines 270–272: pipeline `logs/k8s_events`. |
| Edge Weaver Template | `telemetry-contracts/templates/registry/collector/02-configmap.yaml.j2` | Nguồn sinh Jinja2 cho Edge Collector (`make -C telemetry-contracts generate-spoke`). |
| Hub Gateway (generated) | `deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml` | Chỉ còn duy nhất `awss3/normalized` (`s3_bucket: "raw"`, `s3_prefix: "otlp-normalized"`, `compression: gzip`); không còn `awss3/raw`, `traces/raw`, `metrics/raw`, `logs/raw`. |
| Hub Weaver Template | `telemetry-contracts/templates/registry/hub-collector/hub-configmap.yaml.j2` | Nguồn sinh Jinja2 cho Hub Gateway (`make -C telemetry-contracts generate-hub`). |
| Loki Local Ruler | `deploy/platform/observability/loki/values.yaml` | `k8s-oom-rules.yaml` định nghĩa alert `PodOOMKilled` (`severity: critical`, `tier: paging`, `source: loki-ruler`). |
| TeaStore AWS DNS | `deploy/workloads/teastore/aws-spoke/01..05-*-deployment.yaml` | Tất cả 5 deployment đặt `USE_POD_IP: "false"` và `HOST_NAME: "teastore-<name>.teastore.svc.cluster.local"`. |
| CoreDNS Sync CLI | `infra/cli.py` | `sync-hosts` cập nhật `data.NodeHosts` cho 6 container `k3d-*-server*`. |
| OTel Rule Validator | `tests/scripts/validate_otel_rules.py` | Kiểm tra thứ tự processor (`memory_limiter`, `resourcedetection`, `redaction`) và bắt buộc `awss3/normalized` bật `compression: gzip`. |

Trích đoạn pipeline Hub Gateway sau khi loại bỏ ghi kép S3 (`deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml`):

```yaml
        traces:
          receivers: [otlp]
          processors: [memory_limiter, transform/normalize_cloud, redaction]
          exporters: [servicegraph, forward]
        traces/storage:
          receivers: [forward]
          processors: [memory_limiter, tail_sampling, batch]
          exporters: [otlp/tempo, awss3/normalized]
        metrics:
          receivers: [otlp, hostmetrics]
          processors: [memory_limiter, transform/normalize_cloud, batch]
          exporters: [otlphttp/prometheus, prometheus, awss3/normalized]
        logs:
          receivers: [otlp]
          processors: [memory_limiter, transform/normalize_cloud, redaction, batch]
          exporters: [otlphttp/loki, awss3/normalized]
```

---

## 4. Design Trade-offs & Alternatives

| Decision | Chosen Option | Rejected Alternative | Rationale |
| :--- | :--- | :--- | :--- |
| Spoke OOM Detection | `k8sobjects` receiver + `logs/k8s_events` + Loki Local Ruler | Triển khai `kube-state-metrics` trên `aws-k3d` và `azure-k3d` | Tiết kiệm hoàn toàn RAM thường trú (`+0 MiB`) trên cả hai cụm Spoke và tận dụng Alertmanager/Robusta/Loki Ruler đã có sẵn. |
| OOM Event Pipeline | Tách riêng `logs/k8s_events` | Gộp chung vào pipeline `logs` (`filelog`) | Ngăn Kubernetes Event đi qua `filter/logs`, `groupbyattrs` và `transform/logs` vốn thiết kế riêng cho log định dạng container `/var/log/pods/teastore_*`. |
| S3 Archive Strategy | Single-write `awss3/normalized` (gzip, post-`tail_sampling`) | Dual-write `awss3/raw` + `awss3/normalized` | Giảm ~50% S3 write I/O cho metrics/logs và ~70%–80% cho traces, giảm CPU nén gzip trên Hub và kéo dài tuổi thọ PVC `10Gi` dùng chung mà không mất lớp bảo vệ PII hay `raw/forensics/`. |
| TeaStore Discovery | `USE_POD_IP: "false"` + Service FQDN nội cụm; `sync-hosts` xuyên cụm | Giữ `USE_POD_IP: "true"` hoặc chạy CronJob đồng bộ DNS | Triệt tiêu Stale Pod IP khi restart/quarantine với chi phí **0 MiB RAM**, không phát sinh background CronJob. |

---

## 5. Verification & CI Guardrails

1. **Weaver v2 Schema & Drift Check (CI Stage 2):**
   - `make -C telemetry-contracts generate-all && git diff --exit-code -w` đảm bảo `edge/02-configmap.yaml` và `gateway/03-configmap.yaml` khớp tuyệt đối với template `.j2`.
2. **OTel Architecture & Dry-Run Validation (CI Stage 4 & 5):**
   - `python tests/scripts/validate_otel_rules.py --check`
   - `otelcol-contrib validate` với dummy `ca.crt`/`token` được mount tại `/var/run/secrets/kubernetes.io/serviceaccount/` để kiểm tra hợp lệ `k8sobjects` (`auth_type: serviceAccount`).
3. **Helm, Kustomize & Unit Test Guardrails (CI Stage 3 & 4):**
   - `helm lint` / `helm template` trên `loki` kiểm tra `ConfigMap/loki-alert-rules` (`k8s-oom-rules.yaml`).
   - `pytest tests/scripts/test_workloads_and_policies.py tests/unit/test_observability_configs.py tests/unit/test_soar_remediation.py -v` kiểm tra 4 bucket MinIO (`local/raw` versioning), `raw/forensics/` path, và `USE_POD_IP == "false"` trên cả 5 deployment `aws-spoke`.
4. **Runtime Verification Checkpoints (on `k3d`):**
   - Kích hoạt pod thử nghiệm `limits.memory: 16Mi` trên Spoke để xác nhận log `{service_name="otel-collector-spoke"} |= "OOMKill"` xuất hiện trong Loki và alert `PodOOMKilled` chuyển tiếp tới Alertmanager/Robusta.
   - Kiểm tra MinIO chỉ ghi object mới vào `raw/otlp-normalized/` (không còn `raw/otlp-raw/`), đồng thời `exporter="awss3/raw"` biến mất khỏi `:8888/metrics`.
   - Kiểm tra log `teastore-registry` xác nhận 5 service đăng ký bằng FQDN `*.teastore.svc.cluster.local`.
