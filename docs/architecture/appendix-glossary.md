# Appendix B & C — Source Code Traceability and Glossary

> **Document Class:** Architecture Reference Appendix  
> **Branch Baseline:** `refactor/platform-core-k3d` (updated through Waves 1–6)

---

## Appendix B — Source Code Traceability

Bảng ánh xạ toàn bộ miền kiến trúc tới các tệp và thư mục thực tế trong repository, bao gồm đầy đủ các thành phần bổ sung từ Waves 1–6.

| Domain | Repository Paths | Key Responsibility |
| :--- | :--- | :--- |
| **Versions & Control Plane** | `infra/versions.yaml`, `Makefile`, `infra/cli.py`, `infra/deploy.py`, `infra/k3d/registries.yaml`, `.env.example` | SSoT 9 runtime Helm charts & Kustomize targets, 4 public commands, bounded parallel cluster creation (`max_workers=2`), `--delta` deploy, pull-through registry mirrors. |
| **Telemetry & Schema** | `deploy/platform/telemetry/otel-collector/edge/02-configmap.yaml`, `deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml`, `deploy/platform/telemetry/otel-collector/overlays/`, `deploy/clusters/azure/patches/01-configmap-mysql-receiver.yaml`, `telemetry-contracts/`, `schemas/` | Split-Pipeline OTel `0.166.0`, `resourcedetection` overlays (`cloud-aws`, `cloud-azure`), `k8sobjects` OOM events (Spoke F1), conditional OTTL `transform/normalize_cloud`, Weaver `v0.28.0` & OPA Rego. |
| **Workloads & Data Namespace** | `deploy/workloads/teastore/aws-spoke/`, `deploy/workloads/teastore/azure-spoke/`, `deploy/workloads/teastore/azure-spoke-data/`, `deploy/workloads/teastore/data-namespace/`, `deploy/workloads/teastore/loadgen/locustfile.py` | TeaStore JVM microservices (`-XX:MaxRAMPercentage=65.0`), `NodePort 30088` (`externalTrafficPolicy: Local`), isolated `teastore-data` namespace for MySQL (`azure-spoke-data`), Locust load profile. |
| **Storage & Observability** | `deploy/platform/storage/minio/03-pvc.yaml`, `deploy/platform/storage/minio/04-statefulset.yaml`, `deploy/platform/storage/minio/07-job-init-buckets.yaml`, `deploy/platform/observability/{prometheus,thanos,loki,tempo,grafana}/` | MinIO PVC `10Gi` + 4 buckets (`raw` versioned + `otlp-normalized/` 7d ILM + `tempo` 3d ILM), Prometheus/Thanos (`24h`/`2GB` local, `2h` blocks), Loki `3.6.20` TSDB v13 + Local Ruler (`7d`/`90d`), Tempo `2.9.0` `vParquet4`, 6 Grafana dashboards (`D01–D06`). |
| **Security & Policy** | `deploy/platform/security/{cert-manager,pki}/`, `deploy/policies/kyverno/`, `deploy/policies/admission-cel/`, `deploy/policies/network/common/`, `deploy/policies/network/azure-data/`, `deploy/policies/{hub,spokes}/`, `.trivyignore.yaml`, `.gitleaksignore` | mTLS 1.3 ECDSA P-256, Kyverno CLI shift-left + `admission-cel/` ValidatingAdmissionPolicies, Zero-Trust NetworkPolicies (including `azure-data/` & `dynamic-ip-blocklist`), scoped `Role/soar-remediator`. |
| **SLO, Alerting & SOAR-Lite** | `deploy/platform/slo/pyrra/`, `deploy/platform/alerting/{alertmanager,loki-bridge,robusta}/`, `infra/scripts/remediate_quarantine.py`, `infra/scripts/remediate_block_ip.py` | Pyrra SLOs (`99.5%`, `95%`), Alertmanager + `alertmanager-loki-bridge` (`90d`), Read-Only Robusta `0.53.0` (`OomEventAlertEnrichment`, URL separation), `TeaStoreDistributedAuthBurst`, `timezone: UTC`, Playbook 1 SigV4 + `metadata.json`, Playbook 2 L4/L7 provider abstraction (`k8s-netpol`, `cloud-waf`, `ingress-denylist`) + shared Anti-Lockout. |
| **Evaluation & Benchmarks** | `infra/scripts/wan_netem.py`, `infra/scripts/run_ablation_benchmark.py`, `tests/locust/locustfile.py`, `tests/locust/traffic_generator.py` | Ephemeral `tc netem` WAN emulation (`baseline`, `regional-wan`, `intercontinental-wan`), 300–500 user / 5–15m Locust ablation harness (`split-pipeline` vs `baseline-unfiltered`), JSON/CSV/Markdown report exporter. |
| **CI/CD & Automation** | `.github/workflows/{ci,cd,remediate,remediate-quarantine,remediate-block-ip}.yml`, `infra/scripts/{ci_helpers,publish_security_reports,verify_deploy_metrics,generate_command_center_dashboard}.py`, `infra/scripts/clean_images.sh` | 7+3 CI/CD pipeline, Cosign keyless OIDC signing & verification, SARIF publisher (`90d` Loki), post-deploy metric verification with auto-rollback, dashboard generator & `--check` drift gate. |
| **Automated Test Suites** | `tests/unit/{test_ablation_benchmark,test_cli_and_deploy,test_env_contract,test_loki_bridge_and_sarif,test_observability_configs,test_soar_remediation,test_verify_deploy_metrics,test_version_matrix,test_wan_netem}.py`, `tests/scripts/`, `tests/e2e/` | Offline unit & policy guardrails, `.env` contract verification, WAN/benchmark dry-run tests, metric-dashboard contract mapping (`test_schema_dashboard_mapping.py`), live E2E smoke tests. |
| **Architecture & Audit Docs** | `docs/architecture/{architecture,01-delivery-cicd-governance,02-security-trust-boundaries,03-telemetry-pipeline-dns,04-observability-storage-dashboards,05-slo-alerting-soar,06-evaluation-benchmarks,appendix-glossary}.md`, `docs/diagrams/editorial/D1..D9*.png`, `docs/architecture/decisions/`, `superpowers/audit/` | Canonical metric contract (`v4.0`), ADRs, 6 domain deep-dives, 9 editorial diagrams (`D1`–`D9`), glossary/traceability appendix, and Waves 1–6 read-only audit reports (`superpowers/audit/01..13-*.md`). |

---

## Appendix C — Glossary & Acronyms

| Term / Acronym | Expansion / Definition | Role in This Platform |
| :--- | :--- | :--- |
| **Ablation Study** | Thực nghiệm so sánh có kiểm soát bằng cách tắt/bật từng thành phần kiến trúc | Đối chiếu `split-pipeline` với `baseline-unfiltered` qua `run_ablation_benchmark.py`. |
| **Anti-Lockout** | Cơ chế chặn từ chối các dải IP hạ tầng/quản trị trong danh sách chặn động | `validate_and_normalize_ip()` bảo vệ `172.28.0.0/16`, `127.0.0.0/8`, `10.42.0.0/16`, `10.43.0.0/16` trước mọi provider Playbook 2. |
| **AWS SigV4** | AWS Signature Version 4 (`AWS4-HMAC-SHA256`) | Ký xác thực request PUT gói `forensics.tar.gz` từ Playbook 1 lên MinIO `raw/forensics/`. |
| **Burn Rate** | Tốc độ tiêu thụ ngân sách lỗi (Error Budget) theo cửa sổ thời gian | Dùng trong Pyrra SLO alerts (`teastore-webui-availability`, `teastore-webui-latency`). |
| **Cardinality** | Số lượng tổ hợp duy nhất của nhãn (label time series / streams) | Lý do giữ `client_ip`, `trace_id`, `k8s.pod.name` ngoài index labels của Loki và không group `TeaStoreDistributedAuthBurst` theo `client_ip`. |
| **CEL / VAP** | Common Expression Language / Kubernetes ValidatingAdmissionPolicy | Policy admission nhẹ thay thế webhook phức tạp (`deploy/policies/admission-cel/`). |
| **CIDR** | Classless Inter-Domain Routing | Định dạng dải địa chỉ IP chuẩn hóa (ví dụ `172.28.0.0/16`, `/32`) dùng trong `NetworkPolicy` và Anti-Lockout. |
| **Cosign (Keyless OIDC)** | Công cụ ký và xác minh container/artifact thuộc Sigstore | Ký bundle `<commit-sha>` ở CI Stage 7 và xác minh lại (`verify-blob`) tại CD Stages 8 & 10. |
| **Error Budget** | Phần trăm lỗi/độ trễ tối đa cho phép (`1 - SLO`) trong cửa sổ rolling | `0.5%` cho Availability (`99.5%`) và `5%` cho Latency (`95% < 500ms`) trong `28d`. |
| **Golden Signals / RED** | Latency, Traffic, Errors, Saturation / Rate, Errors, Duration | Khung chuẩn hóa cho 6 Grafana dashboards (`D01–D06`), tính từ `spanmetrics` trên 100% spans. |
| **HITL** | Human-in-the-Loop | Mô hình bắt buộc người vận hành allowlisted phê duyệt qua `workflow_dispatch` trước khi SOAR thực thi thay đổi. |
| **ILM** | Information Lifecycle Management | Quy tắc MinIO tự động xóa object hết hạn (`otlp-normalized/`: `7d`, `tempo`: `3d`, noncurrent `raw`: `30d`). |
| **k3d / k3s** | Kubernetes phân phối nhẹ chạy trong Docker container | Mô phỏng 3 cụm `hub-k3d`, `aws-k3d`, `azure-k3d` dưới trần `4 vCPU / 20 GB RAM`. |
| **LogQL / PromQL / TraceQL** | Ngôn ngữ truy vấn cho Loki / Prometheus-Thanos / Tempo | Truy vấn hợp đồng tín hiệu trong dashboards, alert rules và Robusta enrichers. |
| **mTLS 1.3** | Mutual Transport Layer Security phiên bản 1.3 | Xác thực hai chiều ECDSA P-256 trên kênh truyền OTLP `:4317`/`:4318` giữa Spoke và Hub. |
| **NetPol** | Kubernetes `NetworkPolicy` | Cô lập mạng Zero-Trust, cắt ingress/egress Pod `quarantine=true` và chặn IP qua `dynamic-ip-blocklist`. |
| **OTel / OTLP / OTTL** | OpenTelemetry / OTel Protocol / OTel Transformation Language | Chuẩn thu thập, vận chuyển và chuẩn hóa metadata (`transform/normalize_cloud`) thống nhất 3 tín hiệu. |
| **PKI** | Public Key Infrastructure | Quản lý bởi `cert-manager` trên `hub-k3d` để cấp phát và gia hạn chứng chỉ mTLS liên cụm. |
| **PVC** | PersistentVolumeClaim | Tài nguyên lưu trữ bền vững (`minio-data` `10Gi` `ReadWriteOnce` dùng chung cho 4 bucket MinIO). |
| **RBAC** | Role-Based Access Control | Giới hạn Robusta Read-Only (`overrideClusterRoles`) và Runner phạm vi hẹp (`Role/soar-remediator`). |
| **SARIF** | Static Analysis Results Interchange Format | Định dạng chuẩn xuất kết quả quét bảo mật CI (`bandit`, `trivy`, v.v.) đẩy lên Loki `job="cicd-security"` (`90d`). |
| **SemConv** | OpenTelemetry Semantic Conventions (`v1.45.0`) | Quy ước đặt tên thuộc tính: snake_case cho Prometheus, dot-notation cho Loki/Tempo. |
| **SLI / SLO** | Service Level Indicator / Service Level Objective | Chỉ số đo lường chất lượng thực tế và mục tiêu cam kết (`28d` rolling window) trên Pyrra. |
| **SOAR-Lite** | Security Orchestration, Automation and Response (phiên bản nhẹ) | Ba playbook phản ứng sự cố (Restart, Quarantine + Forensics, Dynamic IP Block) chạy không tốn RAM thường trú. |
| **SOPS + `age`** | Secrets OPerationS kết hợp công cụ mã hóa khóa công khai `age` | Giải mã `.env.enc` trực tiếp trong RAM và pipe qua `stdin` tới `kubectl apply --server-side`. |
| **SPOF** | Single Point of Failure | Rủi ro chấp nhận trên lab `k3d` khi Hub chạy `replicas: 1` để giữ dưới trần 20 GB RAM. |
| **SSA** | Server-Side Apply (`kubectl apply --server-side`) | Tránh rò rỉ dữ liệu cũ qua annotation `last-applied-configuration` khi áp Secret từ RAM. |
| **SSoT** | Single Source of Truth | `infra/versions.yaml` cho phiên bản & target; `docs/architecture/architecture.md` cho hợp đồng metric. |
| **`tc netem`** | Linux Traffic Control Network Emulator | Tiêm độ trễ, jitter và mất gói ở tầng gói TCP/TLS qua `infra/scripts/wan_netem.py`. |
| **TSDB v13** | Time Series Database schema v13 của Grafana Loki | Định dạng chỉ mục lưu trên MinIO bucket `loki`, hỗ trợ Structured Metadata và `retention_stream`. |
| **WAF** | Web Application Firewall | Đích trừu tượng hóa L7 (`cloud-waf` → `aws-wafv2-ipset` / `azure-appgw-waf-policy`) của Playbook 2. |
