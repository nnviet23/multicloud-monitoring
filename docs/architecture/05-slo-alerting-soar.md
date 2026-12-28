# 05 — SLO Alerting & SOAR-Lite HITL Remediation

> **Document Class:** Domain Deep-Dive (Architecture Companion)  
> **Hardware Ceiling:** WSL2 **4 vCPU / 20 GB RAM** (`hub-k3d`, `aws-k3d`, `azure-k3d`)  
> **Primary Evidence:** [`deploy/platform/observability/loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml), [`deploy/platform/alerting/robusta/values.yaml`](../../deploy/platform/alerting/robusta/values.yaml), [`infra/scripts/remediate_block_ip.py`](../../infra/scripts/remediate_block_ip.py), [`infra/scripts/remediate_quarantine.py`](../../infra/scripts/remediate_quarantine.py)

---

## 1. Problem Statement & Design Invariants

Hệ thống phản ứng sự cố trong môi trường đa cụm đối mặt với bốn rủi ro chính: (1) mệt mỏi cảnh báo (alert fatigue) nếu thiếu chuẩn SLO và lịch sử lưu vết tập trung; (2) bán kính ảnh hưởng (blast radius) quá lớn nếu trao quyền `cluster-admin` cho controller tự động sửa lỗi trong cụm; (3) điểm mù tấn công brute-force phân tán và lệch múi giờ khi quy tắc LogQL chỉ đếm theo từng `client_ip` đơn lẻ; và (4) khóa cứng vào `NetworkPolicy` L3/L4 của `k3d` khi chuyển dịch sang môi trường Cloud L7 (WAF/Ingress).

Năm bất biến thiết kế bắt buộc:

1. **Alertmanager Single Entrypoint & 90-Day Audit History:** Mọi cảnh báo paging (Prometheus/Pyrra/Loki Ruler) đi qua Alertmanager, đồng thời được `alertmanager-loki-bridge` ghi nhận cả `firing` và `resolved` vào Loki (`job="alertmanager-history"`, `90d`).
2. **Strict Privilege Separation (Read-Only Robusta vs Scoped Runner):** Robusta `0.53.0` tắt `kubewatch`, chỉ giữ quyền Read-Only tại `hub-k3d` và không gọi API ghi sang Spoke; mọi thao tác sửa lỗi chạy qua GitHub Actions `workflow_dispatch` (HITL) trên Self-Hosted Runner với `Role/soar-remediator`.
3. **Cardinality-Safe & Timezone-Explicit LogQL Detection:** Luật phát hiện tấn công phân tán (`TeaStoreDistributedAuthBurst`) không gom nhóm theo `client_ip`; luật giới hạn giờ (`TeaStoreOffHoursSensitiveAccess`) gắn nhãn tường minh `timezone: UTC`.
4. **Provider-Abstracted Playbook 2 with Shared Anti-Lockout:** Lớp kiểm tra `validate_and_normalize_ip()` (`PROTECTED_CIDRS`) luôn chạy **trước** khi phân nhánh provider (`k8s-netpol`, `cloud-waf`, `ingress-denylist`).
5. **Explicit UTC ISO-8601 Traceability:** Toàn bộ bản ghi kiểm toán `job="soar-audit"` và gói `forensics.tar.gz` (`metadata.json`) mang trường thời gian UTC ISO-8601 hậu tố `Z` tường minh.

---

## 2. Architecture & Data/Control Flow

![D5 SLO Alerting and SOAR-Lite HITL Remediation](../diagrams/editorial/D5_SLO_Alerting_SOAR_HITL.png)
*Hình 5: Chuỗi cảnh báo Pyrra/Prometheus/Loki Ruler và SOAR-Lite HITL (`D5_SLO_Alerting_SOAR_HITL.png`).*

Chuỗi lưu vết 4 lớp khi Pod bị kill (`OOMKilled` / `CrashLoop`):
1. **Lịch sử cảnh báo (`90d`):** Alertmanager → `alertmanager-loki-bridge` → Loki (`job="alertmanager-history"`).
2. **Log ứng dụng trước khi chết (`7d`):** `filelog` → Loki (gồm cả `teastore-data`).
3. **Sự kiện K8s OOM trên Spoke (F1):** OTel Edge `k8sobjects` receiver → `filter/k8s_oom_events` → Loki (`k8s-oom-rules.yaml`).
4. **Gói Forensics bất biến:** `raw/forensics/<incident_id>/forensics.tar.gz` (kèm `metadata.json` UTC) trên MinIO có versioning.

---

## 3. Implementation & Configuration Evidence

### 3.1 Pyrra SLOs, Alertmanager & `alertmanager-loki-bridge`

- **Pyrra SLO-as-Code (`deploy/platform/slo/pyrra/slos/teastore-slos.yaml`):** 1 mục tiêu duy nhất (**PA2**) `teastore-app-availability` (`99.5%`, `window: 24h` khớp TSDB cục bộ WSL2; nâng lên `28d` khi bật Thanos Ruler trên cloud/prod), đo trên `service_name="teastore-webui"`, `k8s_cluster_name="aws-k3d"`, `span_kind="SPAN_KIND_SERVER"`.
- **17 Static Prometheus Alert Rules + 5 Recording Rules** (`01-paging-alerts.yaml`: `10` critical + `2` warning; `02-dashboard-info-and-recording-rules.yaml`: `5` info + `5` recording rules có lọc `span_kind="SPAN_KIND_SERVER"`) cùng **5 Loki Ruler rules** (`4` SOAR + `1` `SpokePodOOMKilled`).
- **`alertmanager-loki-bridge`:** Chạy `python:3.12-alpine`, non-root, `readOnlyRootFilesystem: true`, limit `64Mi`, nhận webhook từ Alertmanager (`http://alertmanager-loki-bridge.monitoring.svc.cluster.local:8080/webhook`) và đẩy cả sự kiện `firing`/`resolved` sang Loki (`job="alertmanager-history"`, `2160h` / `90d`).

### 3.2 Read-Only Robusta, `OomEventAlertEnrichment` & URL Separation

Tại [`deploy/platform/alerting/robusta/values.yaml`](../../deploy/platform/alerting/robusta/values.yaml):
- **Read-Only RBAC:** `kubewatch.enabled: false`, `runner.rbac.disableCreateFromServiceAccount: true`, và `overrideClusterRoles` chỉ cấp `get/list/watch` trên danh sách resource không bao gồm `secrets`.
- **Tách bạch URL nội bộ vs bên ngoài (lines 22–26):**
  - Nội bộ (cho Robusta Runner vẽ đồ thị PNG và truy vấn log): `prometheus_url: http://thanos-query.monitoring.svc.cluster.local:9090`, `loki_url: http://loki.monitoring.svc.cluster.local:3100`.
  - Bên ngoài (cho người vận hành mở từ Telegram): `grafana_url: http://localhost:3000` (kèm chú thích rõ yêu cầu `port-forward` trên `k3d` và thay bằng Ingress HTTPS khi triển khai Cloud).
- **Playbook `OomEventAlertEnrichment` (lines 97–112):** Tách `PodOOMKilled` khỏi `CorePagingAlertEnrichment`. Do alert F1 mang nhãn `service_name="otel-collector-spoke"` thay vì tên dịch vụ ứng dụng, playbook mới hiển thị đồng thời hai truy vấn:
  - K8s OOM Events: `{k8s_cluster_name="${k8s_cluster_name}", service_name="otel-collector-spoke"} | json | object_reason=~"(?i)OOMKill(ing|ed)"` (`limit=50`).
  - Workload Pre-Kill Logs: `{k8s_cluster_name="${k8s_cluster_name}", k8s_namespace_name="${k8s_namespace_name}"}` (`limit=50`).

### 3.3 Hardened LogQL Rules & Timezone Standardization

Tại [`deploy/platform/observability/loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml) (`soar-rules.yaml`):
- **Phát hiện tấn công phân tán (`TeaStoreDistributedAuthBurst`, lines 211–221):**

```yaml
              - alert: TeaStoreDistributedAuthBurst
                expr: |
                  sum by (k8s_cluster_name, service_name) (
                    count_over_time({k8s_namespace_name="teastore", service_name="teastore-webui"} | json | status=~"401|403" [1m])
                  ) > 100
                for: 30s
                labels:
                  severity: critical
                  playbook: block-ip
                  detection_mode: distributed
```

  Quy tắc này khắc phục điểm mù của `TeaStoreSuspiciousClientIPBurst` (`> 30/min` theo từng `client_ip` đơn lẻ) và không gom nhóm theo `client_ip` để tránh nổ cardinality Loki. Trigger `TeaStoreDistributedAuthBurst` đã được gắn vào `SoarBlockIpEnrichment` trong `robusta/values.yaml` kèm hướng dẫn tra cứu top `client_ip` trước khi chặn.
- **Chuẩn hóa múi giờ (`TeaStoreOffHoursSensitiveAccess`, lines 173–187):** Loki Ruler giữ biểu thức LogQL sạch (không dùng `hour()` để tránh lỗi parse); Alertmanager cưỡng chế khung giờ paging `00:00–05:00 UTC` thông qua `time_intervals: business-hours-utc` (`05:00–24:00 UTC`) và `mute_time_intervals: [business-hours-utc]`.

### 3.4 SOAR-Lite Playbooks, L4/L7 Provider Abstraction & UTC Traceability

Ba playbook hoạt động theo mô hình HITL (`.github/workflows/remediate*.yml`):
- **Playbook 0 (`remediate.yml`):** Controlled rollout restart với `concurrency` theo cụm và `timeout-minutes: 10`.
- **Playbook 1 (`remediate_quarantine.py`):** Giới hạn `MAX_QUARANTINED_PODS = 1`; hàm `validate_quarantine_target()` chặn mọi Pod `teastore-db*` và owner khác `ReplicaSet`. Hàm `build_forensics_bundle()` (lines 67–97) đóng gói `describe.txt`, `events.txt`, `logs-200.txt`, `pod-manifest-redacted.json` (ẩn biến môi trường khớp `PASSWORD|SECRET|TOKEN|KEY|CREDENTIAL`), và **`metadata.json`** (`incident_id`, `captured_at` UTC ISO-8601 từ `_utc_now_iso()`). Gói `.tar.gz` được ký AWS SigV4 đẩy lên `raw/forensics/<incident_id>/forensics.tar.gz`, đồng thời ghi `timestamp` UTC vào Loki `job="soar-audit"`.

![D9 Playbook 1 Quarantine and Zero-Stale Service DNS Flow](../diagrams/editorial/D9_Quarantine_DNS_Flow.png)
*Hình 9: Luồng phối hợp SOAR Playbook 1 Quarantine và Service DNS nội cụm không gây Stale Pod IP (`D9_Quarantine_DNS_Flow.png`).*

Tóm tắt 4 bước phối hợp trên Hình 9:
- **Trigger & Guardrail:** Operator kích hoạt `workflow_dispatch` -> `remediate_quarantine.py` kiểm tra allowlist `TELEGRAM_ALLOWED_USER_IDS`, giới hạn `cap <= 1`, `owner=ReplicaSet`, và từ chối cứng `teastore-db*` (vốn đã được cô lập ở namespace `teastore-data`).
- **Forensics Snapshot:** Đóng gói `forensics.tar.gz` kèm `metadata.json (UTC)` và đẩy bằng `AWS SigV4` vào `MinIO (local/raw/forensics/)` (được bật versioning, không đặt hết hạn ILM sớm).
- **Isolation & Zero-Stale Recovery:** `kube-apiserver` patch nhãn Pod lỗi (`app=null | quarantined-app=<orig> | quarantine=true`); `NetworkPolicy (quarantine)` cắt `0 Ingress | 0 Egress` tức thì, trong khi `Service ClusterIP & ReplicaSet` loại Pod lỗi khỏi Endpoints và tạo Pod sạch mới nhờ `USE_POD_IP="false"` + Service FQDN (`zero stale Pod IP` trong `teastore-registry`).
- **Audit Trail:** Ghi bản ghi kiểm toán `UTC ISO-8601 Z` (kèm `incident_id`, `sha256`, `approver`) vào `Loki (job="soar-audit", 90d)`.
- **Playbook 2 (`remediate_block_ip.py`):** Hỗ trợ `--provider` / `BLOCK_IP_PROVIDER` với 3 giá trị `SUPPORTED_PROVIDERS = ("k8s-netpol", "cloud-waf", "ingress-denylist")`:
  - **Shared Anti-Lockout (line 133):** `validate_and_normalize_ip()` chạy trước mọi nhánh provider, chặn IP không phải IPv4, CIDR quá rộng (`prefixlen < 8`), và mọi giao cắt với `PROTECTED_CIDRS` (`172.28.0.0/16`, `127.0.0.0/8`, `10.42.0.0/16`, `10.43.0.0/16`; riêng `172.28.200.0/24` chỉ mở khi `ALLOW_LOCAL_E2E_CIDR=1`).
  - **Nhánh `k8s-netpol` (mặc định):** Patch `ipBlock.except` trên `NetworkPolicy/dynamic-ip-blocklist`.
  - **Nhánh L7 (`cloud-waf`, `ingress-denylist`):** `build_provider_plan()` (lines 91–113) sinh payload `dry-run-plan` hướng tới `aws-wafv2-ipset` / `azure-appgw-waf-policy` hoặc annotation `nginx.ingress.kubernetes.io/denylist-source-range` (sẵn sàng gắn SDK Cloud khi lên EKS/AKS). Mọi bản ghi đẩy vào Loki `job="soar-audit"` đều chứa `provider` và `timestamp` UTC ISO-8601 (`endswith("Z")`).

---

## 4. Design Trade-offs & Alternatives

| Decision Dimension | Selected Design | Alternative Considered | Rationale & Residual Risk |
| :--- | :--- | :--- | :--- |
| **Remediation Execution** | Read-Only Hub Robusta + GitHub Actions `workflow_dispatch` (HITL) | In-cluster auto-remediation controller (`cluster-admin`) | Giảm tối đa bán kính ảnh hưởng và ngăn chặn vòng lặp cô lập nhầm DB. Đánh đổi: MTTR phụ thuộc người duyệt và `k3d` cục bộ không có HTTPS webhook cho nút bấm Telegram `callback_query`. |
| **Playbook 2 Provider Abstraction** | Shared Anti-Lockout + 3 providers (`k8s-netpol` live, `cloud-waf` / `ingress-denylist` dry-run plan) | Hardcode `kubectl patch NetworkPolicy` | Sẵn sàng mở rộng sang WAF/Ingress L7 khi traffic đi qua Cloud LB không thấy IP gốc. Đánh đổi: nhánh Cloud là plan stub cho tới khi gắn credentials thật. |
| **Distributed Brute-Force Rule** | Aggregate `sum by (k8s_cluster_name, service_name) > 100` (no `client_ip`) | Group by `client_ip` with lower threshold | Bắt được tấn công phân tán nhiều IP mà không làm nổ cardinality Loki. Đánh đổi: người vận hành phải xem top `client_ip` trước khi kích hoạt Playbook 2. |
| **Forensics & Audit Timestamps** | Explicit `_utc_now_iso()` (`Z`) in JSON body + `metadata.json` | Rely solely on Loki ingestion timestamp | Đảm bảo đối chiếu chính xác thời điểm hành động xuyên vùng kể cả khi có độ trễ hàng đợi ingestion. |

---

## 5. Verification & CI Guardrails

1. **SOAR, Provider Abstraction, UTC & LogQL Tests:**
   - `pytest tests/unit/test_soar_remediation.py -v` — kiểm tra input injection, allowlist `TELEGRAM_ALLOWED_USER_IDS`, giới hạn `1` pod quarantine, từ chối `teastore-db*` / non-`ReplicaSet`, Anti-Lockout chung cho cả 3 provider (`k8s-netpol`, `cloud-waf`, `ingress-denylist`), định dạng `timestamp` UTC (`endswith("Z")`), `metadata.json` trong `forensics.tar.gz`, `TeaStoreDistributedAuthBurst`, và `timezone: UTC`.
2. **Robusta & Alerting Config Guardrails:**
   - `pytest tests/unit/test_observability_configs.py -v` — xác nhận `OomEventAlertEnrichment` chứa `object_reason`, `kubewatch: false`, RBAC Read-Only, và tách bạch URL nội bộ/ngoài.
   - `amtool check-config` và `promtool check rules` chạy hard-fail tại CI Stage 2.
3. **Static Security & Lint Checks:**
   - `ruff check infra/scripts/remediate_block_ip.py infra/scripts/remediate_quarantine.py tests/unit/test_soar_remediation.py`
   - `bandit -r infra/ -lll` (chỉ dùng stdlib `urllib`/`datetime`/`hmac`, không có `shell=True`).
   - `yamllint deploy/platform/observability/loki/values.yaml deploy/platform/alerting/robusta/values.yaml .github/workflows/remediate-block-ip.yml`.
