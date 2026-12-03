# <Component Name>

> **Category:** `dashboards` | `schemas` | `platform`  
> **Status:** `Draft` | `Reviewed` | `Applied`  
> **Last Updated:** `YYYY-MM-DD`

---

## 1. Pinned Version & Upstream Sources

| Artifact | Name / Repo | Pinned Version | Source Reference |
| :--- | :--- | :--- | :--- |
| **Upstream Repo** | `org/repo` | `vX.Y.Z` | `.refs/<category>/<tool>/` |
| **Helm Chart** | `repo/chart-name` | `X.Y.Z` | `charts/...` hoặc ArtifactHub |
| **App Image** | `registry/image` | `vX.Y.Z` | Khớp với `infra/README.md` |

**Upstream paths reviewed:**
* `.refs/<category>/<tool>/docs/...`
* `.refs/<category>/<tool>/examples/...`
* `.refs/<category>/<tool>/operations/...` (nếu có mixin/dashboards)

---

## 2. Role & Integration Points

* **Vai trò cốt lõi:** (1–2 câu nêu rõ công cụ giải quyết đúng việc gì trong hệ thống.)
* **Inbound (Nhận dữ liệu/tín hiệu từ):** (Ví dụ: OTel Collector qua OTLP gRPC `:4317`, Prometheus remote-write...)
* **Outbound (Đẩy tới / Phục vụ cho):** (Ví dụ: Grafana datasource UID `tempo`, Prometheus scrape `:9090`...)
* **Shared Contract (Nhãn & Biến lọc bắt buộc):**
  * Resource/Label keys: `cluster`, `environment`, `service.name` (hoặc `service_name`)...
  * Grafana Datasource UID (nếu có): `<uid>`

---

## 3. Helm Chart & Optimal Values

Chỉ ghi các khối **override tối ưu** (không chép lại `values.yaml` mặc định).

```yaml
# deploy/platform/<layer>/<tool>/values.yaml
# Target environment: k3d multi-cluster (aws-k3d / azure-k3d)

# 1. Core mode & feature flags
# ...

# 2. Storage, retention & sizing
resources:
  requests:
    cpu: 100m
    memory: 256Mi
  limits:
    memory: 512Mi

# 3. Security & Policy compliance (khớp Kyverno policies)
podSecurityContext:
  runAsNonRoot: true
  seccompProfile:
    type: RuntimeDefault

# 4. Observability (self-monitoring)
serviceMonitor:
  enabled: true
```

**Lý do chọn cấu hình:**
* `<key>`: (Giải thích ngắn gọn tại sao bật/tắt hoặc chọn ngưỡng này.)

---

## 4. Core Configuration, Queries & Dashboards

Phần cấu hình đặc thù ngoài Helm values (ví dụ: `metrics_generator` của Tempo, SLO CRD của Pyrra, pipeline OTTL của OTel Collector, hoặc cấu trúc panel/query cho Grafana).

### 4.1. Cấu hình lõi / CRD / Rules
```yaml
# Dán cấu hình chuẩn trích lọc từ upstream examples
```

### 4.2. Queries / Dashboard Mapping (nếu thuộc nhóm `dashboards`)
* **Target Dashboard:** `0X-<name>.json` (UI Title: `<Title>`)
* **Template Variables:** `$cluster`, `$environment`, `$service`
* **Key Queries (PromQL / LogQL / TraceQL):**
  ```promql
  # Query chuẩn đã kiểm chứng với version đang ghim
  ```

---

## 5. CI & Validation Workflow

### 5.1. Lệnh kiểm tra local (Makefile / pre-commit)
```bash
# Ví dụ:
helm template <release> <chart> -f values.yaml | kubeconform -strict -
# promtool check rules ... / weaver registry check ... / kyverno test ...
```

### 5.2. GitHub Actions Job mẫu
```yaml
validate-<tool>:
  runs-on: ubuntu-latest
  steps:
    - uses: actions/checkout@v4
    - name: Validate <tool> manifests & config
      run: |
        # Lệnh chạy thực tế trong CI
```

---

## 6. Operational Gotchas & Verification Checklist

**Lỗi thường gặp & cách tránh:**
* **Gotcha 1:** (Ví dụ: kẹt CRD/webhook khi Argo CD sync cùng wave, thiếu label gây nổ cardinality, lệch đơn vị histogram...)
* **Gotcha 2:** ...

**Post-Deploy Smoke Check:**
- [ ] Pod Ready, không vi phạm Kyverno policy (`runAsNonRoot`, tag cố định, resource limits).
- [ ] Endpoint `/ready` hoặc `/metrics` phản hồi `200 OK`.
- [ ] Dữ liệu xuất hiện đúng trên Grafana với đầy đủ bộ lọc `$cluster`, `$environment`, `$service`.