# 02 — Security, Trust Boundaries & Admission Defense

> **Scope:** PKI & mTLS 1.3 Transport Security, Two-Layer Admission Defense (Shift-Left Kyverno CLI + Runtime Native CEL `ValidatingAdmissionPolicy`), Hard RBAC & Network Isolation of `teastore-db` (`teastore-data`), and MITRE ATT&CK Mapping.
> **Resource Overhead:** **0 MiB** additional resident RAM (zero live Kyverno webhook controller, zero extra sidecars).
> **Audit Evidence:** `superpowers/audit/02-runtime-admission-cel.md`, `superpowers/audit/04-rbac-db-isolation.md`.

---

## 1. Problem Statement & Design Invariants

Trước khi gia cố kiến trúc theo các phát hiện kiểm toán F2 và F4, tầng bảo mật runtime của 3 cụm `k3d` tồn tại hai lỗ hổng cấu trúc nghiêm trọng:

1. **Khoảng trống Runtime Admission Control (F2):** Cả 5 chính sách bảo mật Kubernetes và 2 ngoại lệ (`PolicyException`) trong `deploy/policies/kyverno/` đều sử dụng CRD `policies.kyverno.io/v1` và **chỉ chạy offline** trong CI Stage 6 (`kyverno-cli v1.20.0`). Khi live Kyverno Helm chart được gỡ bỏ để bảo toàn ngân sách RAM `4 vCPU / 20 GB`, `kube-apiserver` trên `hub-k3d`, `aws-k3d` và `azure-k3d` không có cơ chế từ chối các thao tác break-glass hoặc drift runtime (như tạo Pod `:latest`, chạy quyền `root`, bật `allowPrivilegeEscalation: true`, thiếu `resources.limits` hoặc thiếu health probe).
2. **Bảo vệ Database chỉ bằng phần mềm (F4):** Cơ sở dữ liệu `teastore-db` (`StatefulSet`) từng nằm chung namespace `teastore` với `teastore-persistence`. Vì Kubernetes RBAC không hỗ trợ wildcard/phủ định trong `resourceNames` cho tên Pod động, `Role/soar-remediator` bắt buộc phải giữ quyền `get`, `list`, `patch`, `delete` trên **mọi Pod** trong `teastore`. Việc chặn tác động lên `teastore-db` hoàn toàn phụ thuộc vào chốt chặn tầng ứng dụng trong `infra/scripts/remediate_quarantine.py`; nếu token `kubeconfig` của `soar-remediator` bị lộ, kẻ tấn công có thể xóa trực tiếp `teastore-db-0` qua API server.

Các bất biến thiết kế (**Design Invariants**) bắt buộc:

- **Zero-Trust Transport:** Mọi luồng telemetry liên cụm Spoke → Hub (`:4317`) đều mã hóa và xác thực hai chiều bằng **mTLS 1.3** dưới sự quản lý của `cert-manager`.
- **Two-Layer Admission Defense at 0 MiB Overhead:** Kết hợp Shift-Left (`kyverno-cli v1.20.0` ở CI Stage 6) và Runtime Native CEL (`admissionregistration.k8s.io/v1` `ValidatingAdmissionPolicy` chạy trực tiếp trong `kube-apiserver` của `k3s v1.37.2+k3s1`).
- **Hard Kernel/API-Server Isolation for Data Tier:** `teastore-db` và `Secret/teastore-mysql-secret` phải nằm trong namespace riêng `teastore-data` trên `azure-k3d` mà `soar-remediator` có **0 quyền RBAC**, đi kèm `NetworkPolicy` hai chiều (default-deny).
- **Scoped Supply-Chain Exceptions:** Các workload kế thừa của TeaStore/MySQL bắt buộc ghim `@sha256` digest và chỉ được miễn trừ riêng `disallow-root-user` (vẫn cưỡng chế `allowPrivilegeEscalation: false` và `seccompProfile: RuntimeDefault`).

---

## 2. Architecture & Data/Control Flow

![D4 Security Trust Boundaries and Isolation](../diagrams/editorial/D4_Security_Trust_Boundaries.png)
*Hình 4: Bốn ranh giới tin cậy, Runtime Native CEL và cô lập RBAC `teastore-data` (`D4_Security_Trust_Boundaries.png`).*

Tóm tắt 4 ranh giới tin cậy trên Hình 4:
- **Boundary 1 (CI/CD Shift-Left Gate):** `kyverno-cli` kiểm tra toàn bộ `25 Kustomize targets` theo `deploy/policies/kyverno/01..05` và 2 ngoại lệ `@sha256` (`06..07`), chặn build ngay khi vi phạm.
- **Boundary 2 (Runtime `kube-apiserver`, `0 MiB` RAM thêm):** `ValidatingAdmissionPolicy` (CEL) cưỡng chế `Deny` trên `teastore`, `teastore-data`, `storage` và chạy `Audit, Warn` an toàn trên `monitoring` (8 upstream Helm charts).
- **Boundary 3 (Inter-Cluster Transport):** Luồng OTLP/gRPC từ `aws-k3d`/`azure-k3d` về `hub-k3d` (`:4317`) được mã hóa và xác thực hai chiều bằng mTLS 1.3 (`cert-manager` x509).
- **Boundary 4 (Intra-Cluster Data Tier Isolation trên `azure-k3d`):** `Role/soar-remediator` chỉ có phạm vi trong `teastore` nên mọi thao tác vào `teastore-data` (`teastore-db-0`, `teastore-mysql-secret`) bị chặn cứng **`403 Forbidden`**; `NetworkPolicy` chỉ mở TCP `3306` cho `teastore-persistence` (không mang `quarantine=true`) và `otel-collector-spoke`.

### 2.1 PKI & mTLS 1.3

- `cert-manager` (`v1.21.3`) trên `hub-k3d` quản lý vòng đời 4 chứng chỉ lá (`hub-otel-gateway-tls`, `aws-spoke-collector-tls`, `azure-spoke-collector-tls`, `otel-cicd-client-tls`) tại `deploy/platform/security/pki/02-otel-certificates.yaml` với `duration: 2160h` (`90d`), `renewBefore: 360h` (`15d`), khóa `ECDSA` `256` và `rotationPolicy: Always`.
- Các Spoke kết nối về Hub Gateway (`:4317`) qua OTLP/gRPC mTLS 1.3 có nén `gzip`.
- **Flow 1 — Vòng đời gia hạn & đồng bộ chứng chỉ mTLS xuyên cụm (`sync-certs`):** trên môi trường `k3d` cục bộ, đây là luồng đồng bộ **bán tự động** (cần gọi `infra/cli.py sync-certs` hoặc `deploy --delta`), được giám sát chủ động bởi cảnh báo paging `CertificateExpiringSoon` (< 7 ngày) và kiểm tra x509 trực tiếp trong `make status`.

![D8 Resilience Flows Rollback and CertSync](../diagrams/editorial/D8_Resilience_Flows_Rollback_CertSync.png)
*Hình 8 (Lane 2): Vòng đời gia hạn và đồng bộ chứng chỉ mTLS xuyên cụm qua `sync-certs` (`D8_Resilience_Flows_Rollback_CertSync.png`).*

Vòng đời đồng bộ trên Lane 2: `cert-manager` trên `hub-k3d` cấp và gia hạn chứng chỉ lá (`90d`, `renewBefore: 15d`) -> lưu vào Hub TLS Secrets -> `infra/cli.py sync-certs` (gọi khi `deploy --delta`) đồng bộ sang `aws-k3d` và `azure-k3d` bằng Server-Side Apply -> các OTel Collector tự nạp lại chứng chỉ theo `reload_interval: 1h` (được giám sát liên tục bởi cảnh báo `CertificateExpiringSoon < 7d` và kiểm tra x509 trong `make status`).

- Trạng thái chứng chỉ được giám sát kép:
  - Chủ động tại runtime qua metric `certmanager_certificate_expiration_timestamp_seconds` và cảnh báo paging `CertificateExpiringSoon` / `CertManagerCertExpirySoon` (< 7 ngày).
  - Chủ động khi vận hành qua bước kiểm tra thời hạn x509 của Spoke tích hợp sẵn trong `make status`.

### 2.2 Two-Layer Admission Defense (Kyverno CLI + Native CEL)

| Policy File | Policy Name | Target Resources | `Deny` Binding Namespaces | `Audit/Warn` Binding Namespaces | Exceptions Embedded |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `01-disallow-latest-tag.yaml` | `disallow-latest-tag` | `pods`, `deployments`, `statefulsets`, `daemonsets`, `jobs`, `cronjobs` | `teastore`, `teastore-data`, `storage` | `monitoring` | None |
| `02-require-resource-limits.yaml` | `require-resource-limits` | Same as above | `teastore`, `teastore-data`, `storage` | `monitoring` | None |
| `03-disallow-root-user.yaml` | `disallow-root-user` | Same as above | `teastore`, `teastore-data`, `storage` | `monitoring` | MySQL (`teastore-data`, `@sha256:5272db...`) & 6 Tomcat services (`teastore`, 6 pinned `@sha256`) |
| `04-disallow-privilege-escalation.yaml` | `disallow-privilege-escalation` | Same as above | `teastore`, `teastore-data`, `storage` | `monitoring` | None |
| `05-require-health-probes.yaml` | `require-health-probes` | `pods`, `deployments`, `statefulsets`, `daemonsets` | `teastore`, `teastore-data` | None | None |

**Thiết kế tách Binding `Deny` vs `Audit/Warn`:**
- Các namespace chứa workload tự quản và cơ sở dữ liệu (`teastore`, `teastore-data`, `storage`) được cưỡng chế `validationActions: [Deny]` ngay lập tức để chặn triệt để drift runtime.
- Namespace `monitoring` trên `hub-k3d` chạy 8 upstream Helm chart phức tạp (nhiều sidecar/initContainer); do đó Binding riêng áp dụng `validationActions: [Audit, Warn]` nhằm phát hiện vi phạm qua API audit mà không gây deadlock khi bootstrap/upgrade chart.
- Biểu thức CEL sử dụng `request.namespace` thay vì `object.metadata.namespace` để tránh bị lách luật khi payload JSON gửi qua `kubectl -n <ns>` bỏ trống `metadata.namespace`.

### 2.3 Hard RBAC & Network Isolation (`teastore-data`)

Trên cụm `azure-k3d`, `teastore-db` được tách hoàn toàn sang namespace `teastore-data`:

- **RBAC Isolation:** `Role/soar-remediator` và `RoleBinding/soar-remediator` chỉ tồn tại trong namespace `teastore`. Không có bất kỳ `RoleBinding` hay `ClusterRole` nào cấp quyền cho `soar-remediator` trên `teastore-data`. Mọi lệnh `get`, `list`, `patch`, `delete` vào `teastore-data` từ token `soar-remediator` đều bị `kube-apiserver` từ chối cứng với `403 Forbidden`. Chốt chặn phần mềm trong `infra/scripts/remediate_quarantine.py` được giữ lại làm lớp phòng thủ chiều sâu thứ hai (Defense-in-Depth).
- **Secret Isolation:** `Secret/teastore-mysql-secret` được bơm vào `teastore-data` (phục vụ MySQL) và `monitoring` (phục vụ OTel Collector `mysql` receiver), không còn tồn tại trong namespace ứng dụng `teastore`.
- **Bidirectional `NetworkPolicy`:**
  - `deploy/policies/network/azure-data/10-default-deny-teastore-data-networkpolicy.yaml`: áp dụng `default-deny-all` cho cả `Ingress` và `Egress` trong `teastore-data`.
  - `deploy/policies/network/azure-data/11-allow-teastore-db-traffic-networkpolicy.yaml`: chỉ cho phép `Ingress TCP 3306` từ Pod `app: teastore-persistence` (trong `teastore`, với điều kiện `quarantine NotIn ["true"]`) và Pod `app: otel-collector-spoke` (trong `monitoring`).
  - Các policy dùng chung tại `deploy/policies/network/common/11-*.yaml` và `13-*.yaml` được cập nhật peer selector trỏ sang `kubernetes.io/metadata.name: teastore-data` cho luồng egress cổng `3306`.

### 2.4 MITRE ATT&CK Threat-to-Control Mapping

| MITRE ATT&CK Technique | Threat Scenario in Multi-Cloud Lab | Primary Preventive / Detective Control |
| :--- | :--- | :--- |
| **T1040 — Network Sniffing** | Nghe lén telemetry hoặc PII trên luồng Spoke → Hub | mTLS 1.3 trên OTLP/gRPC (`:4317`) + `redaction` processor trước khi export. |
| **T1610 — Deploy Container** | Break-glass deploy Pod `:latest`, chạy `root`, hoặc thiếu limit | Two-layer Admission: `kyverno-cli v1.20.0` (CI) + native CEL `ValidatingAdmissionPolicy` (`Deny` trên `teastore`/`teastore-data`/`storage`). |
| **T1611 — Escape to Host** | Leo thang đặc quyền container qua `allowPrivilegeEscalation: true` | `04-disallow-privilege-escalation` (`Deny`) + `seccompProfile: RuntimeDefault` + `disallow-root-user`. |
| **T1485 / T1565 — Data Destruction / Impact** | Compromised `soar-remediator` token xóa hoặc sửa `teastore-db-0` | Hard RBAC isolation (`teastore-data` namespace, `403 Forbidden`) + chốt chặn mềm `validate_quarantine_target()` trong `remediate_quarantine.py`. |
| **T1046 — Network Service Scanning** | Pod bị xâm nhập (hoặc đang bị quarantine) dò quét DB | `default-deny-all` + `NetworkPolicy` chặn mọi Pod không khớp `app: teastore-persistence` hoặc mang nhãn `quarantine=true` truy cập TCP `3306`. |
| **T1110 / T1190 — Brute Force / Exploit** | Bùng nổ request `401`/`403` từ một hoặc nhiều `client_ip` | Loki Local Ruler (`TeaStoreSuspiciousClientIPBurst`, `TeaStoreDistributedAuthBurst`) kích hoạt SOAR Playbook 2 (`block-ip`) qua Telegram approval. |

---

## 3. Implementation & Configuration Evidence

| Component | Repository Path | Key Configuration |
| :--- | :--- | :--- |
| Native CEL Policies (5 files) | `deploy/policies/admission-cel/01..05-*.yaml` | `admissionregistration.k8s.io/v1`, `failurePolicy: Fail`, dual bindings (`*-enforce-binding` = `Deny`, `*-audit-binding` = `Audit, Warn`). |
| Shift-Left Kyverno Policies | `deploy/policies/kyverno/01..07-*.yaml` | `policies.kyverno.io/v1`, giữ nguyên cho `kyverno-cli v1.20.0` tại CI Stage 6. |
| Data Namespace & MySQL | `deploy/workloads/teastore/data-namespace/`, `deploy/workloads/teastore/azure-spoke-data/` | `namespace: teastore-data`, `DB_HOST=teastore-db.teastore-data.svc.cluster.local`. |
| Azure Data `NetworkPolicy` | `deploy/policies/network/azure-data/` | `10-default-deny-teastore-data-networkpolicy.yaml`, `11-allow-teastore-db-traffic-networkpolicy.yaml`. |
| SOAR RBAC | `deploy/policies/spokes/21-soar-remediator-role.yaml`, `22-soar-remediator-rolebinding.yaml` | Scoped strictly to `namespace: teastore`. |
| PKI & mTLS | `deploy/platform/security/pki/`, `deploy/platform/security/cert-manager/values.yaml` | `cert-manager v1.21.3`, cert expiry alerts + `make status` x509 check. |
| Grafana Plugin Egress | `deploy/policies/network/hub/16-allow-grafana-plugin-egress-networkpolicy.yaml` | Allows Grafana 12.3.1 TCP `443` egress (excluding RFC1918 & metadata IP) to download Drilldown plugins. |

Trích đoạn Binding kép từ `deploy/policies/admission-cel/03-disallow-root-user.yaml`:

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicyBinding
metadata:
  name: disallow-root-user-enforce-binding
spec:
  policyName: disallow-root-user
  validationActions:
    - Deny
  matchResources:
    namespaceSelector:
      matchExpressions:
        - key: kubernetes.io/metadata.name
          operator: In
          values: ["teastore", "teastore-data", "storage"]
---
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicyBinding
metadata:
  name: disallow-root-user-audit-binding
spec:
  policyName: disallow-root-user
  validationActions:
    - Audit
    - Warn
  matchResources:
    namespaceSelector:
      matchExpressions:
        - key: kubernetes.io/metadata.name
          operator: In
          values: ["monitoring"]
```

Thứ tự áp dụng trong `infra/deploy.py` (cả bootstrap và `--delta`):
- Trên `hub-k3d`: áp dụng `deploy/policies/admission-cel` ở `[Step 3/4]` sau khi `cert-manager`, 8 Helm chart, `minio-init-buckets`, `loki-bridge` và `otel-collector-hub` đã sẵn sàng.
- Trên `aws-k3d` và `azure-k3d`: áp dụng `deploy/policies/admission-cel` và `deploy/policies/network/azure-data` ở `[Step 4/4]` sau khi `otel-collector-spoke` ready và **trước** khi tạo workload TeaStore để thẩm định ngay từ lần khởi tạo đầu tiên.

---

## 4. Design Trade-offs & Alternatives

| Decision | Chosen Option | Rejected Alternative | Rationale |
| :--- | :--- | :--- | :--- |
| Runtime Admission Engine | Native CEL `ValidatingAdmissionPolicy` (`admissionregistration.k8s.io/v1`) | Live Kyverno controller Helm chart | **0 MiB** RAM tăng thêm, không cần webhook HTTPS trên đường truyền API server, không có nguy cơ webhook deadlock trên cụm `k3d` 20 GB. |
| Policy Dual-Maintenance | Giữ `kyverno/` cho CI + `admission-cel/` cho runtime | Xóa hoàn toàn `kyverno/` | Bảo toàn khả năng Shift-Left offline check bằng `kyverno-cli v1.20.0` (chạy trước khi có cụm Kubernetes) trong CI Stage 6 và `Makefile`. |
| Exception Mechanism | Nhúng trực tiếp `@sha256` vào `matchConditions` của CEL policy | Miễn trừ theo `metadata.name` hoặc toàn bộ namespace | Ngăn chặn rủi ro attacker đặt tên giả `teastore-db` để lách `disallow-root-user`; native K8s CEL không có CRD `PolicyException` riêng. |
| `teastore-db` Protection | Tách hẳn namespace `teastore-data` + `NetworkPolicy` | Chỉ dựa vào kiểm tra tên Pod trong `remediate_quarantine.py` | Chuyển ranh giới bảo mật từ tầng ứng dụng Python lên tầng cứng của `kube-apiserver` RBAC và kernel CNI, chi phí RAM bằng **0 MiB**. |

---

## 5. Verification & CI Guardrails

1. **Offline CI Gates:**
   - **Stage 2 (Weaver v2 drift):** `make -C telemetry-contracts generate-all && git diff --exit-code` bảo đảm cấu hình `filelog` (`teastore-data_*`) và `transform/cluster_id` của Edge Collector đồng bộ từ template `.j2`.
   - **Stage 3 (`kubeconform -strict -kubernetes-version 1.37.2`):** Xác thực schema built-in của 5 tệp `ValidatingAdmissionPolicy` và `NetworkPolicy`.
   - **Stage 4 (`pytest`):** `tests/unit/test_cli_and_deploy.py`, `tests/scripts/test_workloads_and_policies.py`, `tests/unit/test_soar_remediation.py`.
   - **Stage 6 (`kyverno-cli v1.20.0`):** Kiểm tra tĩnh toàn bộ manifest ứng dụng với `01..05*.yaml` và ngoại lệ `06..07*.yaml`.
2. **Runtime Verification Commands (on `k3d`):**
   - Kiểm tra policy nạp thành công: `kubectl get validatingadmissionpolicy,validatingadmissionpolicybinding` trên cả 3 cụm.
   - Negative admission test (`--dry-run=server`): xác nhận API server từ chối Pod `:latest` hoặc `runAsUser: 0` trong `teastore`.
   - Hard RBAC isolation test trên `k3d-azure-k3d`:
     - `kubectl auth can-i patch pods -n teastore-data --as=system:serviceaccount:teastore:soar-remediator` → phải trả về `no`.
     - `kubectl auth can-i delete pods -n teastore-data --as=system:serviceaccount:teastore:soar-remediator` → phải trả về `no`.
     - `kubectl auth can-i get secrets -n teastore-data --as=system:serviceaccount:teastore:soar-remediator` → phải trả về `no`.
     - `kubectl auth can-i patch pods -n teastore --as=system:serviceaccount:teastore:soar-remediator` → phải trả về `yes`.
