# Robusta Alerting, Telegram Format & Grafana PromQL Deep-Link Specification

> **Status:** READY FOR BRAINSTORMING & CODE-REVIEW AUDIT
>
> **Purpose:** Chuẩn hóa định dạng thông báo Telegram từ Robusta (`0.53.0`), tự động sinh đường dẫn Grafana Explore nạp sẵn PromQL và Dashboard D06 qua `GRAFANA_EXTERNAL_URL`, tối ưu đính kèm (giữ ảnh PNG, tắt `Alert labels.txt`), và tinh gọn cấu hình 4 file hiện tại mà vẫn giữ nguyên RBAC read-only + kiến trúc HITL.

---

## 0. Instructions for Antigravity (New Session Bootstrap)

Vì đây là phiên làm việc mới (hoặc chuyển phạm vi sang Alerting/Robusta), Antigravity **bắt buộc thực hiện bước nạp ngữ cảnh và code-review** trước khi viết plan hay chỉnh sửa bất kỳ file nào:

### 0.1 Context & Sources to Read

1. **Architecture & Specs:**
   - `design/robusta-alerting-ux-spec.md` (tài liệu này).
   - `superpowers/plan/robusta-redeployment-architecture-plan.md` và `phase-2-robusta-implementation-spec.md` (nếu có trong repo).
   - `telemetry-contracts/docs/telemetry-contract.md` (để đối chiếu chuẩn tên nhãn `k8s_cluster_name`, `k8s_namespace_name`, `service_name`, `k8s_pod_name`).
2. **Project Rules & Docs:** Quét và đọc `rules/` (hoặc `.agents/rules/`) và `docs/` để tuân thủ trần tài nguyên WSL2 (`4 vCPU / 20 GB RAM`, `+0 MiB RAM`), nguyên tắc RBAC read-only và quy ước HITL.
3. **Dynamic Skills Discovery:** Sử dụng `superpowers` (`brainstorming` → `writing-plans` → `executing-plans` → `verification-before-completion`) làm workflow chính. Quét `.agents/skills/` để đề xuất kích hoạt thêm các skill phù hợp (`observability-platform`, `incident-response`, `kustomize`, `helm-charts`, `audit-logging`, `requesting-code-review`).
4. **Code-Review Pass (Read-Only):**
   - `deploy/platform/alerting/robusta/values.yaml`
   - `deploy/platform/alerting/robusta/02-configmap-custom-playbooks.yaml`
   - `deploy/platform/alerting/robusta/01-configmap-scheduled-jobs.yaml`
   - `deploy/platform/alerting/robusta/kustomization.yaml`
   - `deploy/platform/alerting/alertmanager/values.yaml`
   - `deploy/platform/observability/prometheus/rules/01-paging-alerts.yaml` và `deploy/platform/observability/loki/values.yaml` (để đối chiếu tên alert và nhãn thực tế).
   - Các unit test liên quan (`tests/unit/`, `tests/scripts/`).

### 0.2 Mandatory Audit Workflow

- **Không sửa file, không chạy Docker/deploy** trong bước `brainstorming`.
- Xác minh cách `robusta-runner:0.53.0` và `telegram_sink` xử lý:
  1. `MarkdownBlock` vs `button_enricher` (tại sao nút `Open D06` biến mất trên Telegram).
  2. Cách tắt/ẩn file đính kèm `Alert labels.txt` (kiểm tra `send_files`, `alert_labels` / `enricher` mặc định hoặc cấu hình `sinksConfig` của Robusta `0.53.0`).
  3. ConfigMap `01-configmap-scheduled-jobs.yaml` có còn bắt buộc khi Runner chạy RBAC read-only ở bản `0.53.0` hay không.
  4. Cấu trúc `alert.alert.generatorURL` thực tế từ Prometheus/Thanos và Loki Ruler để trích xuất `g0.expr` (PromQL) an toàn.
- Dừng lại báo cáo kết quả audit + câu hỏi mở (nếu có) và chờ người dùng duyệt trước khi sang `writing-plans` (lưu plan vào `superpowers/plan/`).

---

## 1. Verified Current Problems (Baseline)

Từ mã nguồn hiện tại (`values.yaml`, `02-configmap-custom-playbooks.yaml`) và ảnh chụp thực tế trên Telegram:

| # | Vấn đề hiện tại | Nguyên nhân gốc | Ảnh hưởng |
|---|---|---|---|
| 1 | Nút `Open D06 - Incident Investigation` biến mất, để lại khoảng trắng lớn | `telegram_sink` không hỗ trợ tốt `button_enricher` với URL `http://localhost:3000` (Telegram Bot API chặn `localhost` ở inline button) | Kỹ sư không có link bấm trực tiếp từ tin nhắn chính |
| 2 | `📈 View Graph` là chữ đen không bấm được & hiện `Source: hub-k3d` | `generatorURL` trỏ DNS nội bộ cluster; `clusterName: hub-k3d` của Runner in đè lên trên alert của `aws-k3d` | Gây nhầm lẫn cluster gặp sự cố và link chết |
| 3 | Format Markdown không chuẩn & lặp code ở 5 playbook | `template_enricher` dùng cú pháp Slack (`*Target:*`) và copy-paste lặp ở cả 5 playbook trong `values.yaml`, không xử lý nhãn rỗng | Tin nhắn khó đọc, khó bảo trì |
| 4 | Thiếu link Grafana Explore nạp sẵn PromQL | Chưa tách `g0.expr` từ `generatorURL`; link D06 bị giấu bên trong file `.txt` đính kèm | Phải tự mở Grafana và gõ lại query khi có sự cố |
| 5 | Lệch nhãn Loki & spam file `Alert labels.txt` | Một số alert hạ tầng (`OTelCollectorDown`) ghép nhầm tên job Prometheus vào Loki `service_name`; `send_files: true` gửi kèm cả `Alert labels.txt` | Dễ trả `EMPTY` oan và spam 4 tin nhắn/alert |

---

## 2. Target Design & Requirements

### 2.1 File Architecture (Keep Clean 3–4 Files)

- **Giữ `values.yaml`:** Cấu hình Helm release, RBAC read-only, `sinksConfig`, `customPlaybooks` (rút gọn tối đa, bỏ `button_enricher` và `template_enricher` lặp lại).
- **Giữ `02-configmap-custom-playbooks.yaml` (hoặc dùng `configMapGenerator` từ file `.py` thật):** Tập trung toàn bộ logic trích xuất PromQL, dựng link Grafana, format Telegram `MarkdownBlock`, truy vấn Loki và redaction vào custom Python action để dễ unit test (`pytest`) và lint (`ruff`).
- **Kiểm tra `01-configmap-scheduled-jobs.yaml`:** Chỉ giữ nếu Runner `0.53.0` vẫn cần ConfigMap này để không lỗi `403 Forbidden` dưới RBAC read-only; nếu không cần, đề xuất xóa gọn trong plan.
- **Giữ `kustomization.yaml`:** Quản lý đồng bộ các ConfigMap bổ trợ ngoài Helm chart.

### 2.2 `GRAFANA_EXTERNAL_URL` Strategy (Cloud-Ready & Multi-Device)

- Không hardcode `http://localhost:3000` trong `values.yaml` hay Python code.
- Sử dụng biến môi trường `GRAFANA_EXTERNAL_URL` làm nguồn duy nhất cho mọi liên kết gửi ra Telegram:
  - **Cloud / Production / Multi-device:** Cấu hình thành URL HTTPS công khai/nội bộ có xác thực (ví dụ `https://grafana.<domain>` qua Ingress/Cloudflare Tunnel) để không phải mở port thừa và mở được trên mọi thiết bị.
  - **Local k3d fallback:** Mặc định `http://127.0.0.1:3000` (hoặc đọc từ `GRAFANA_EXTERNAL_URL` trong Secret/ConfigMap môi trường) để link bấm được ngay trên Telegram Desktop khi port-forward.

### 2.3 Grafana Deep-Links (Exactly 2 Links — Concise)

Mỗi thông báo cảnh báo trên Telegram hiển thị **đúng 2 đường dẫn** gọn gàng trong tin nhắn chính (dùng `MarkdownBlock`, URL-encode đầy đủ bằng `urllib.parse`):

1. **Grafana Explore — Pre-filled PromQL:**
   - Tự động trích xuất biểu thức PromQL gốc từ `alert.alert.generatorURL` (tham số `g0.expr`).
   - Dựng URL chuẩn Grafana Explore (`/explore?schemaVersion=1&panes=...`) trỏ `datasource: "prometheus"`, điền sẵn `expr` là câu PromQL vừa tách và cửa sổ thời gian `from` (`startsAt - 15m`) → `to` (`now`).
   - *Lưu ý cho alert không có PromQL* (ví dụ `SpokePodOOMKilled` hoặc SOAR từ `loki-ruler`): tự động chuyển link Explore sang `datasource: "loki"` với câu LogQL an toàn đã escape, hoặc ghi rõ `PromQL: N/A (LogQL-backed alert)` để không tạo link hỏng.
2. **Incident Investigation Dashboard (D06):**
   - Trỏ tới `/d/multicloud-incident-investigation/06-incident-investigation`.
   - Truyền `var-cluster`, `var-namespace`, `var-service`, `var-pod` (bỏ qua hoàn toàn các biến rỗng để không làm hỏng filter trên D06), kèm `from` và `to` khớp cửa sổ sự cố.

### 2.4 Attachments Policy (Reduce Noise, Keep Evidence)

- **Giữ:**
  - Ảnh PNG từ `graph_enricher` (cho các alert PromQL-backed).
  - File log đính kèm (`recent-error-logs.txt` hoặc `oom-diagnostics.txt`) đã qua redaction (`Authorization`, `Bearer`, `Cookie`, `password`, `token`, `api_key`, `secret`) và có dòng `Status: SUCCESS | EMPTY | TIMEOUT | ERROR`.
- **Tắt / Loại bỏ:**
  - Tắt file đính kèm `Alert labels.txt` (Antigravity xác minh cơ chế chính xác trong Robusta `0.53.0` — ví dụ cấu hình sink hoặc xóa/không đính kèm `FileBlock` labels mặc định nếu được hỗ trợ — mà **không** làm mất ảnh PNG và file log).

### 2.5 Standardized Telegram Message Format

Thay thế `template_enricher` + `button_enricher` rời rạc bằng 1 `MarkdownBlock` thống nhất do Python action dựng (đúng chuẩn Telegram Markdown, không dùng `*Label:*` kiểu Slack nếu bị lỗi render, tự ẩn dòng/nhãn rỗng):

```text
🚨 [CRITICAL] OTelCollectorDown — FIRING

• Cluster: aws-k3d | Namespace: monitoring | Service: otel-collector-edge-internal
• Started: 2026-12-26 08:05:00 UTC

📋 Summary:
OpenTelemetry Collector target 127.0.0.1:8888 in aws-k3d has been unreachable for >1m.

🔍 Evidence:
• PromQL: `up{job=~".*otel-collector.*"} == 0`
• Loki Logs: SUCCESS (12 lines, last 20m) — attached `recent-error-logs.txt`

🔗 Investigate in Grafana:
• [Open PromQL in Grafana Explore](<encoded_explore_url>)
• [Open D06 Incident Dashboard](<encoded_d06_url>)

🛠️ Response (HITL):
• Runbook: `RB-02` | Action: `.github/workflows/remediate.yml` (`workflow_dispatch`)
```

*(Các trường không có dữ liệu hiển thị `Not available` hoặc bỏ qua gọn, tuyệt đối không in chuỗi `${k8s_pod_name}` thô hoặc giả mạo dữ liệu.)*

---

## 3. Security, RBAC & Data Integrity Guardrails

- **Read-Only RBAC:** Giữ nguyên `overrideClusterRoles` (`get`, `list`, `watch` only; zero `secrets`, zero write verbs, zero `pods/exec`), `disableCreateFromServiceAccount: true`, `kubewatch.enabled: false`, `readOnlyRootFilesystem: true`.
- **No Secrets in Runner:** Không đưa `GITHUB_PAT` hay `GITHUB_REPO` vào Runner; remediation tiếp tục chạy tách biệt qua GitHub Actions HITL.
- **Safe LogQL & Graceful Degradation:**
  - Escape toàn bộ label trước khi dựng LogQL; không fallback về selector quá rộng (`service_name=~".+"`).
  - Rà soát mapping nhãn cho alert hạ tầng (`OTelCollectorDown`, `PrometheusTargetDown`, `ThanosSidecarUploadFailed`) để tránh ghép nhầm Prometheus `job` thành Loki `service_name`.
  - Nếu Loki timeout/lỗi hoặc `generatorURL` thiếu `g0.expr`, alert gốc và link D06 **vẫn phải được gửi đầy đủ**, chỉ đánh dấu phần tương ứng là `UNAVAILABLE` / `N/A`.

---

## 4. Required Antigravity Audit Deliverables (Brainstorming Phase)

1. **Code-Review Findings:** Liệt kê toàn bộ lỗi trong `values.yaml`, `02-configmap-custom-playbooks.yaml`, `01-configmap-scheduled-jobs.yaml` và độ khớp với alert rules thực tế.
2. **Robusta `0.53.0` Technical Verification:**
   - Cách tắt `Alert labels.txt` mà vẫn giữ PNG + log `.txt`.
   - Cú pháp `MarkdownBlock` render đẹp nhất trên `telegram_sink` (Markdown vs HTML).
   - Xác nhận `01-configmap-scheduled-jobs.yaml` có còn cần thiết hay không.
   - Xác nhận cấu trúc `generatorURL` thực tế cho cả Prometheus/Thanos alerts và Loki Ruler alerts.
3. **Proposed Design & Plan Outline:** Đề xuất cấu trúc custom action mới, mapping runbook/workflow cho từng nhóm alert, và danh sách unit test cần thêm.
4. **Open Questions:** Các điểm cần người dùng chốt trước khi chuyển sang `superpowers:writing-plans` (lưu plan vào `superpowers/plan/`).

---

## 5. Definition of Done

- [ ] Tin nhắn Telegram hiển thị đúng chuẩn, gọn gàng, không còn khoảng trắng thừa hay biến `${...}` chưa resolve.
- [ ] Có đúng 2 link bấm được ngay trong tin nhắn chính: **Grafana Explore (nạp sẵn PromQL)** và **Dashboard D06** (URL-encoded, bỏ biến rỗng), dùng chung `GRAFANA_EXTERNAL_URL`.
- [ ] Giữ nguyên ảnh PNG từ `graph_enricher` và file log đã redact; tắt được `Alert labels.txt` (hoặc ghi rõ giới hạn của Robusta `0.53.0` nếu chart không hỗ trợ tắt riêng lẻ).
- [ ] `helm template` xác nhận RBAC read-only, `readOnlyRootFilesystem: true`, zero `GITHUB_PAT`.
- [ ] Unit tests (`pytest`) cho parser `generatorURL`, dựng URL Grafana Explore/D06, redaction, fallback thiếu nhãn và `ruff check` đều pass 100%.