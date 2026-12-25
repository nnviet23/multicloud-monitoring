# 01 — Delivery Control Plane, CI/CD 7+3 & Secrets Governance

> **Scope:** Local Delivery Control Plane (`Makefile`, `infra/cli.py`, `infra/deploy.py`), Pull-Through Registry Mirrors, CI/CD 7+3 Pipeline, Supply Chain Security, and 3-Tier Secrets/Environment Governance.
> **Hardware Ceiling:** WSL2 **4 vCPU / 20 GB RAM** (`hub-k3d`, `aws-k3d`, `azure-k3d`).
> **Versions SSoT:** `infra/versions.yaml` (9 runtime Helm charts, 23 Kustomize targets).

---

## 1. Problem Statement & Design Invariants

Hệ thống Multi-Cloud Observability & DevSecOps Platform vận hành 3 cụm Kubernetes cô lập (`hub-k3d`, `aws-k3d`, `azure-k3d`) trên cùng một máy trạm WSL2 có giới hạn **4 vCPU / 20 GB RAM**. Trong môi trường tài nguyên hạn chế và không có SaaS GitOps controller bên ngoài, nền tảng cần giải quyết ba bài toán cốt lõi về delivery và quản trị cấu hình:

1. **Bootstrap lặp lại và tốc độ khởi động (Reproducible Local Delivery):** Việc triển khai thủ công các cụm `k3d`, tải lại image từ registry công cộng (`docker.io`, `quay.io`, `ghcr.io`) và cấu hình 9 Helm chart cùng 23 Kustomize target rất dễ bị drift hoặc chạm rate-limit mạng.
2. **Bảo toàn tính toàn vẹn chuỗi cung ứng (Supply Chain Integrity):** Mọi thay đổi manifest/cấu hình đi vào cụm triển khai phải trải qua kiểm tra tĩnh, quét bảo mật, đóng gói bất biến theo `<commit-sha>` và xác thực chữ ký mật mã trước khi áp dụng.
3. **Ngăn chặn drift và rò rỉ bí mật (Secrets & Env Governance):** Theo ghi nhận tại `superpowers/audit/13-secrets-env-governance.md`, biến bí mật và cấu hình môi trường trước đây bị phân mảnh và trùng lặp giữa `.env.example`/`.env.enc` và GitHub Secrets (`MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `TELEGRAM_ALLOWED_USER_IDS`), đồng thời thiếu khai báo các biến điều khiển cục bộ/test mới (`BLOCK_IP_PROVIDER`, `ALLOW_LOCAL_E2E_CIDR`, `RUN_LIVE_E2E`, `ONLY_ISSUES`, `LOKI_URL`, `THANOS_URL`, `TEMPO_URL`, `MINIO_ENDPOINT`) và tồn tại alias không thống nhất (`MINIO_ACCESS_KEY`/`MINIO_SECRET_KEY`).

Các bất biến thiết kế (**Design Invariants**) bắt buộc:

- **Zero Floating Tags:** Mọi image và chart đều được pin phiên bản (và `@sha256` digest cho các image thuộc diện `PolicyException` hoặc supply-chain rule) tại duy nhất một nguồn sự thật `infra/versions.yaml`.
- **Zero Plaintext Secrets on Disk:** `.env.enc` (SOPS + `age`) chỉ được giải mã trong RAM và truyền qua `stdin` tới `kubectl apply --server-side -f -`, tránh ghi tệp tạm xuống đĩa và tránh rò rỉ annotation `last-applied-configuration`.
- **Strict Separation of Secrets Tiers:** Phân ranh rõ ràng 3 tầng biến môi trường (Bootstrap/Runner, Runtime Secrets, Local/Test Flags) với duy nhất một nguồn sự thật cho mỗi tầng.
- **Deterministic Offline Validation:** Mọi chart, Kustomize target, cấu hình OTel, Prometheus rules, Alertmanager và hợp đồng `.env.example` đều có thể kiểm chứng hoàn toàn offline mà không cần Docker hay giải mã `.env.enc`.

---

## 2. Architecture & Data/Control Flow

![D6 CI/CD 7+3 Delivery Pipeline](../diagrams/editorial/D6_CICD_7_Plus_3_Delivery.png)
*Hình 6: Quy trình CI/CD 7+3 và kiểm chứng bất biến (`D6_CICD_7_Plus_3_Delivery.png`).*

Tóm tắt luồng CI/CD 7+3 trên Hình 6:
- **CI Stages 1–6 (Quality & Security Gates):** Từ commit/PR, pipeline chạy Gitleaks pre-commit, lint/format (`ruff`, `yamllint`, Weaver v2 drift check, `promtool`, `amtool`, `kubeconform`), render `9 Helm charts + 23 Kustomize targets`, unit tests (`test_env_contract.py`, `test_version_matrix.py`), `otelcol validate`, và quét bảo mật (`bandit`, `zizmor`, `kyverno-cli`, `trivy`, Scorecard).
- **CI Stage 7 (Immutable Supply Chain):** Đóng gói bundle bất biến theo `<commit-sha>` và ký keyless bằng Sigstore Cosign.
- **CD Stages 8–10 (Self-Hosted Runner):** Xác thực `cosign verify-blob`, đẩy SARIF lên Loki `90d` & OTel `:4318`, triển khai gia tăng `infra/cli.py deploy --delta`, kiểm chứng sau deploy (`verify_deploy_metrics.py --auto-rollback` + `tests/e2e/`), và qua cổng duyệt GitHub Environment `production` trước khi dry-run `kubectl diff`.

### 2.1 Local Delivery Control Plane

- **`Makefile` (4 public lifecycle commands):** `make up`, `make validate`, `make status`, `make down`.
- **Python Platform CLI (`infra/cli.py` + `infra/deploy.py`):**
  - Khởi tạo 3 cụm `k3d` với `--secrets-encryption@server:*` và `--kubeconfig-update-default=false` bằng cơ chế song song có giới hạn (`ThreadPoolExecutor(max_workers=2)`), sau đó hợp nhất kubeconfig tuần tự để tránh xung đột.
  - Hỗ trợ cập nhật gia tăng qua `python -m infra.cli deploy --delta` mà không dựng lại cụm hoặc khởi động lại các workload không thay đổi.
  - Tích hợp kiểm tra thời hạn chứng chỉ x509 của các Spoke trực tiếp trong lệnh `make status`.

**Flow 2 — Post-Deploy Verification & Guardrailed Auto-Rollback (CD Stage 8):**

![D8 Resilience Flows Rollback and CertSync](../diagrams/editorial/D8_Resilience_Flows_Rollback_CertSync.png)
*Hình 8 (Lane 1): Luồng kiểm chứng sau triển khai và Auto-Rollback có chốt chặn tại CD Stage 8 (`D8_Resilience_Flows_Rollback_CertSync.png`).*

Sau bước `infra/cli.py deploy --delta`, `.github/workflows/cd.yml` gọi `python3 infra/scripts/verify_deploy_metrics.py --thanos-url "${THANOS_URL:-http://localhost:9090}" --auto-rollback`. Hàm `evaluate_metrics()` phân loại kết quả thành đúng 4 trạng thái dựa trên 3 truy vấn Thanos instant (`min(up{job=~".*otel-collector.*"})`, `max(teastore:error_ratio:5m)`, `max(teastore:latency_p95_ms:5m)`):
- **`Healthy` (`exit 0`):** Mọi ngưỡng đạt chuẩn (`min(up) >= 1.0`, `error_ratio <= 0.05`, `p95_ms <= 500.0`) -> tiếp tục chạy `pytest tests/e2e/ -v`.
- **`NoTraffic` (`exit 0`):** Cả `error_ratio` và `p95_ms` đều `None`/`NaN` (chưa có tải trong 5 phút) -> cảnh báo log và bỏ qua rollback.
- **`InfraTimeout` (`exit 2`):** Không kết nối được Thanos hoặc lỗi HTTP -> **không rollback** để tránh hoàn tác nhầm khi lỗi mạng hạ tầng.
- **`MetricRegression` (`exit 1`):** Vi phạm ngưỡng lỗi/độ trễ hoặc `min(up) < 1.0` -> chạy `kubectl rollout undo` **chỉ trên allowlist 4 stateless services** (`teastore-webui`, `teastore-auth`, `teastore-image`, `teastore-recommender`).

### 2.2 Local Pull-Through Registry Mirrors

Tệp `infra/k3d/registries.yaml` định tuyến lưu lượng kéo image của `docker.io`, `quay.io` và `ghcr.io` thông qua 3 proxy container nội bộ `mc-registry-{dockerhub,quay,ghcr}` (image `registry:2.8.3@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373`) nằm trên bridge network `mc-monitoring-net` (`172.28.0.0/16`). Khi chạy `make down`, các cache volume của proxy vẫn được giữ nguyên để tăng tốc các chu kỳ `make up` tiếp theo và giảm phụ thuộc băng thông ngoài.

### 2.3 Three-Tier Secrets & Environment Governance

Cấu trúc `.env.example` được phân tầng thành 3 nhóm độc lập nhằm triệt tiêu Dual-Definition Drift:

| Tier | Storage Boundary (SSoT) | Representative Variables | Lifecycle & Consumer |
| :--- | :--- | :--- | :--- |
| **Group A: Bootstrap & Runner** | GitHub Secrets / Variables (commented reference in `.env.example`) | `SOPS_AGE_KEY`, `PROD_KUBECONFIG_PATH`, `REMEDIATION_KUBECONFIG_PATH`, `MINIO_ENDPOINT`, `LOKI_URL` | Cần tồn tại trước khi giải mã `.env.enc` hoặc dùng cho Self-Hosted Runner trong `cd.yml` và `remediate*.yml`. |
| **Group B: Runtime Secrets** | `.env.enc` (SOPS + `age`, decrypted in RAM only) | `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_ALLOWED_USER_IDS`, `GITHUB_REPO`, `GITHUB_PAT`, `ROBUSTA_SIGNING_KEY`, `MYSQL_ROOT_PASSWORD` | Bơm vào Kubernetes `Secret` thông qua `stdin` của `kubectl apply --server-side -f -`. |
| **Group C: Local / Test Flags** | Safe defaults in `.env.example` | `DOCKER_HOST_GATEWAY_IP`, `THANOS_URL`, `LOKI_URL`, `TEMPO_URL`, `MINIO_ENDPOINT`, `BLOCK_IP_PROVIDER`, `ALLOW_LOCAL_E2E_CIDR`, `RUN_LIVE_E2E`, `ONLY_ISSUES` | Cấu hình cục bộ cho `infra/cli.py`, `verify_deploy_metrics.py`, `remediate_*.py`, và bộ test `tests/e2e/`. |

---

## 3. Implementation & Configuration Evidence

| Component | Repository Path | Key Mechanism / Evidence |
| :--- | :--- | :--- |
| Versions SSoT | `infra/versions.yaml` | 9 Helm charts (`cert-manager`, `kube-prometheus-stack`, `thanos`, `loki`, `tempo`, `grafana`, `pyrra`, `alertmanager`, `robusta`), 23 Kustomize targets, `cluster_preload_images` per cluster. |
| Pull-Through Mirrors | `infra/k3d/registries.yaml` | Proxy mirrors for `docker.io`, `quay.io`, `ghcr.io` on `mc-monitoring-net`. |
| Lifecycle Orchestrator | `Makefile`, `infra/cli.py`, `infra/deploy.py` | 4 public commands, `ThreadPoolExecutor(max_workers=2)`, `--delta` deploys, `--secrets-encryption@server:*`, RAM-only SOPS pipe. |
| CI Pipeline (7 stages) | `.github/workflows/ci.yml` | Gitleaks (`.gitleaksignore` 74 historical fingerprints), `ruff`, `yamllint`, Weaver v2 drift check, `promtool`, `amtool`, `kubeconform`, `pytest`, `otelcol validate`, `bandit`, `zizmor`, `kyverno-cli v1.20.0`, `trivy`, Scorecard, Cosign keyless signing. |
| CD Pipeline (3 stages) | `.github/workflows/cd.yml` | Self-Hosted Runner, `cosign verify-blob`, `publish_security_reports.py` (Loki 90d & OTel `:4318`), `infra/cli.py deploy --delta`, `tests/e2e/`, `verify_deploy_metrics.py`, GitHub Environment `production` approval gate. |
| Secrets Contract | `.env.example`, `tests/unit/test_env_contract.py` | Validates 13 `REQUIRED_RUNTIME_KEYS` + 9 `REQUIRED_LOCAL_KEYS`, enforces `CHANGE_ME_` placeholder prefix on sensitive keys (`PASSWORD`, `SECRET`, `TOKEN`, `PAT`, `KEY`), blocks real key prefixes (`ghp_`, `github_pat_`, `AGE-SECRET-KEY-`, `AKIA`). |

Trích đoạn logic xác thực không giải mã tại `tests/unit/test_env_contract.py`:

```python
SENSITIVE_KEY_RE = re.compile(r"(PASSWORD|SECRET|TOKEN|PAT|KEY)$")
REAL_SECRET_PREFIXES = ("ghp_", "github_pat_", "AGE-SECRET-KEY-", "AKIA")

def test_env_example_uses_placeholders_only() -> None:
    entries = _parse_dotenv(ENV_EXAMPLE)
    for key, val in entries.items():
        for prefix in REAL_SECRET_PREFIXES:
            assert not val.startswith(prefix)
        if SENSITIVE_KEY_RE.search(key):
            assert val.startswith("CHANGE_ME_")
```

Khi `.env.enc` có mặt trong working tree, `test_env_enc_keys_match_example_when_present()` chỉ parse tên key (bỏ qua khối metadata `SOPS_META_KEYS` như `sops`, `age`, `recipient`, `mac`) mà **tuyệt đối không gọi `sops -d`**, bảo toàn nguyên tắc zero-secret-exposure trong CI.

---

## 4. Design Trade-offs & Alternatives

| Decision | Chosen Option | Rejected Alternative | Rationale |
| :--- | :--- | :--- | :--- |
| Delivery Control Plane | `Makefile` + Python CLI (`infra/cli.py`, `infra/deploy.py`) + CD Self-Hosted Runner | Argo CD + Argo Workflows in-cluster | Giảm đáng kể RAM thường trú trên WSL2 `4 vCPU / 20 GB RAM` (đã loại bỏ `argo-cd` và `argo-workflows` khỏi danh sách 9 Helm charts trong `infra/versions.yaml`). |
| Secret Management | SOPS + `age` giải mã trong RAM, pipe qua `stdin` | SealedSecrets controller in-cluster | Loại bỏ thêm một controller pod và CRD (`sealed-secrets` đã được gỡ bỏ theo ADR ghi chú tại `infra/versions.yaml`), đồng thời giữ khả năng audit diff trên key name offline. |
| Image Pull Strategy | Local pull-through mirrors (`mc-registry-*`) + `cluster_preload_images` | Pull trực tiếp từ registry công cộng mỗi lần `make up` | Tránh rate-limit Docker Hub, giảm thời gian bootstrap và vẫn giữ image deterministic qua version/digest pinning. |
| Secrets Governance | 3-tier split (Bootstrap/Runtime/Local) + `test_env_contract.py` | Một tệp `.env` duy nhất hoặc nhân đôi toàn bộ vào GitHub Secrets | Triệt tiêu Dual-Definition Drift khi xoay vòng mật khẩu/allowlist (`MINIO_ROOT_*`, `TELEGRAM_ALLOWED_USER_IDS`) và đảm bảo không thể commit giá trị bí mật thật vào `.env.example`. |

**Accepted Prototype Exception:** Do giới hạn phần cứng cục bộ, `.env.enc` không được commit vào một số môi trường kiểm thử read-only; do đó `test_env_enc_keys_match_example_when_present()` sẽ thoát sớm (`return`) nếu tệp vắng mặt, và `SOPS_AGE_KEY` phải được xác minh trực tiếp trên cấu hình GitHub Secrets của repository.

---

## 5. Verification & CI Guardrails

Các kiểm tra tự động bảo vệ Delivery Control Plane, CI/CD và Secrets Contract:

1. **Environment & Secret Contract (CI Stage 4):**
   - `pytest tests/unit/test_env_contract.py tests/scripts/test_workloads_and_policies.py -v`
   - `ruff check tests/unit/test_env_contract.py`
   - `python infra/scripts/ci_helpers.py check-secrets`
2. **Version Matrix & Render Gate (CI Stage 3 & 4):**
   - `pytest tests/unit/test_version_matrix.py tests/unit/test_cli_and_deploy.py -v`
   - `make validate` (render 9 Helm charts từ `.cache/charts/` + 23 Kustomize targets + `kubeconform -strict`).
3. **Supply Chain & Static Security (CI Stage 6 & CD Stage 8):**
   - `gitleaks` (chặn leak mới, giữ baseline 74 historical fingerprints trong `.gitleaksignore`).
   - `bandit`, `zizmor`, `trivy`, OpenSSF Scorecard.
   - `cosign verify-blob` bắt buộc ở cả CD Stage 8 và Stage 10 trước khi chạm vào bất kỳ cụm Kubernetes nào.
