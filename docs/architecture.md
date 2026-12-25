# Kiến trúc Hệ thống Giám sát Đa đám mây và Phản ứng Sự cố Bán tự động (Technical Deep-Dive)

| Thuộc tính | Giá trị |
| :--- | :--- |
| **Phiên bản tài liệu** | `v3.0` (Báo cáo Kiến trúc Học thuật – Kỹ thuật) |
| **Cơ sở mã nguồn (Baseline)** | `05ba145` (nhánh `refactor/platform-core-k3d`) |
| **Giới hạn phần cứng mục tiêu** | WSL2 — `4 vCPU / 20 GB RAM` |
| **Phạm vi triển khai** | Ba cụm Kubernetes cục bộ: `hub-k3d`, `aws-k3d`, `azure-k3d` (`9` runtime Helm charts, `19` Kustomize targets) |
| **Quy ước trạng thái** | `IMPLEMENTED` (đã hoàn thiện trong mã nguồn và kiểm chứng cục bộ) / `PARTIAL` (đã có cấu hình, chờ môi trường đám mây thực hoặc kiểm thử tích hợp trực tiếp) / `DEFERRED` (nằm ngoài phạm vi nhánh hiện tại) |

> **Ghi chú về văn phong học thuật:** Tài liệu này trình bày thiết kế hệ thống theo hướng tiếp cận của các công trình nghiên cứu về khả năng quan sát đa đám mây (multi-cloud observability) và an ninh đám mây gốc (cloud-native security): đặt vấn đề lý thuyết trước giải pháp kỹ thuật, giải thích bản chất của từng công cụ và cấu hình thông qua trích dẫn trực tiếp mã nguồn, và đánh giá trung thực mọi đánh đổi cũng như giới hạn còn tồn tại. Toàn bộ thuật ngữ viết tắt tiếng Anh đều được diễn giải đầy đủ tại lần xuất hiện đầu tiên và tổng hợp tại **Appendix C**.

---

## 1. Architecture Overview & Resource Budget

![D1. Multi-Cluster Hub-Spoke Topology](diagrams/editorial/D1_Hub_Spoke_Topology.png)

Trong bối cảnh các hệ thống phần mềm hiện đại chuyển dịch sang kiến trúc vi dịch vụ (microservices) phân tán trên nhiều nhà cung cấp đám mây công cộng nhằm tối ưu chi phí, tránh phụ thuộc vào một nhà cung cấp (vendor lock-in) và nâng cao tính sẵn sàng, khả năng quan sát toàn diện (Observability — năng lực suy luận trạng thái bên trong của hệ thống thông qua các dữ liệu đầu ra gồm metrics, logs và traces) trở thành yêu cầu sống còn. Tuy nhiên, môi trường đa đám mây (multi-cloud) tạo ra ba thách thức cốt lõi:

1. **Tính không đồng nhất (Heterogeneity):** Mỗi nhà cung cấp đám mây sử dụng định dạng siêu dữ liệu (metadata), cơ chế mạng và định danh khác nhau, gây khó khăn khi tương quan dữ liệu để phân tích nguyên nhân gốc (Root Cause Analysis — RCA).
2. **Ràng buộc tài nguyên và chi phí truyền tải:** Việc sao chép toàn bộ công cụ lưu trữ nặng lên mọi cụm biên làm phình bộ nhớ và chi phí băng thông xuyên vùng (cross-region egress).
3. **Rủi ro vận hành và an ninh:** Khi cảnh báo không được sàng lọc hoặc khi tác vụ khắc phục sự cố tự động nắm quyền quản trị quá rộng, một lỗi cấu hình hoặc cảnh báo giả có thể dẫn tới sập hệ thống dây chuyền.

Hệ thống giải quyết các thách thức trên bằng mô hình **Hub-and-Spoke** đặt trên ba cụm Kubernetes (hệ thống điều phối container mã nguồn mở) mô phỏng qua `k3d` (`hub-k3d`, `aws-k3d`, `azure-k3d`). Kiến trúc bám sát ba bất biến thiết kế dưới trần phần cứng `4 vCPU / 20 GB RAM`: ưu tiên tiến trình nhẹ không phát sinh container phụ trợ (sidecar) thừa, quản trị phiên bản tập trung tại `infra/versions.yaml`, và phân định trung thực giữa thành phần đã vận hành cục bộ với thành phần chờ hạ tầng đám mây thực.

### 1.1. Hub–Spoke Multi-Cluster Topology

Mô hình **Hub-and-Spoke** (Trung tâm – Nan hoa) là kiểu cấu trúc mạng phân tán trong đó một cụm trung tâm (`hub-k3d`) đảm nhận các tác vụ nặng về lưu trữ, tổng hợp, trực quan hóa và điều phối cảnh báo, còn các cụm nghiệp vụ biên (`aws-k3d`, `azure-k3d`) chỉ vận hành ứng dụng kinh doanh và tác tử thu thập dữ liệu nhẹ. Lựa chọn này đồng điệu với nghiên cứu về bộ tổng hợp tập trung (centralized aggregator) trên môi trường đa đám mây: tránh nhân bản các thành phần lưu trữ nặng lên mọi cụm biên và loại bỏ độ trễ khi đọc log/metric hợp nhất từ các cụm vệ tinh.

Cả ba cụm chạy `k3s` phiên bản `v1.37.2+k3s1` (`rancher/k3s:v1.37.2-k3s1`), một bản phân phối Kubernetes gọn nhẹ được đóng gói cho môi trường biên và máy trạm, khởi tạo qua công cụ `k3d v5.6.0` (công cụ chạy cụm `k3s` bên trong Docker container) trong `infra/cli.py`. Để tối ưu RAM nền, mỗi cụm chỉ chạy một node server (`--agents 0`), tắt sẵn bộ điều khiển ingress mặc định và máy chủ đo tài nguyên (`--disable=traefik@server:0`, `--disable=metrics-server@server:0`), đồng thời bật mã hóa `Secret` ở tầng lưu trữ `etcd` (`--secrets-encryption@server:*`).

| Cụm Kubernetes | Vai trò trong kiến trúc | Mạng / Dải IP | Ánh xạ cổng ra máy chủ (`infra/cli.py`) |
| :--- | :--- | :--- | :--- |
| `hub-k3d` | Trung tâm điều khiển, lưu trữ đối tượng, quan sát, cảnh báo và PKI | `mc-monitoring-net` (`172.28.0.0/16`) | `3000`, `9000`, `9001`, `9090`, `9099`, `4317`, `4318@loadbalancer` |
| `aws-k3d` | Cụm vệ tinh 1 (5 dịch vụ stateless của TeaStore) | `mc-monitoring-net` (`172.28.0.0/16`) | `8080:30088@server:0`, `30080:30080@server:0`, `8089@loadbalancer` |
| `azure-k3d` | Cụm vệ tinh 2 (tầng lưu trữ dữ liệu MySQL và `persistence` của TeaStore) | `mc-monitoring-net` (`172.28.0.0/16`) | `31111:31111@loadbalancer` |

Trên hai cụm vệ tinh, cấu hình `NodeHosts` của CoreDNS (dịch vụ phân giải tên miền nội bộ trong Kubernetes) ánh xạ container cân bằng tải `k3d-hub-k3d-serverlb` về hai tên miền ổn định:
- `hub-gateway.hub.multicloud.local`: điểm tiếp nhận dữ liệu đo xa xuyên cụm của Hub Gateway.
- `thanos-query.hub.multicloud.local`: điểm truy vấn chỉ số hợp nhất dài hạn của Thanos Query.

Cách đặt bí danh tên miền này giúp tách biệt hoàn toàn cấu hình ứng dụng khỏi địa chỉ IP động do Docker cấp phát lại mỗi khi khởi tạo cụm.

### 1.2. Pull-Through Registry Mirrors & Workload Split

#### 1.2.1. Pull-Through Registry Mirrors (`infra/k3d/registries.yaml`)

Trong môi trường `k3d` cục bộ, thao tác nạp ảnh container bằng `k3d image import` yêu cầu đóng gói tarball rồi giải nén vào từng node, tạo ra độ trễ lớn và tiêu tốn CPU trên máy `4 vCPU`. Hệ thống thay thế bằng ba **Pull-Through Registry Mirror** (kho ảnh trung gian có bộ đệm tự động tải về khi thiếu và tái sử dụng cho các lần sau) sử dụng ảnh ghim digest `registry:2.8.3@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373`:

- `mc-registry-dockerhub:5000` chuyển tiếp tới `https://registry-1.docker.io` (lưu tại volume `mc-registry-dockerhub-data`).
- `mc-registry-quay:5000` chuyển tiếp tới `https://quay.io` (lưu tại volume `mc-registry-quay-data`).
- `mc-registry-ghcr:5000` chuyển tiếp tới `https://ghcr.io` (lưu tại volume `mc-registry-ghcr-data`).

Ba Docker volume cache này **được bảo toàn khi chạy `make down`**. Nhờ đó, chu trình xóa và dựng lại 3 cụm phục vụ kiểm thử tái sử dụng trực tiếp các lớp ảnh (image layers) đã lưu mà không phụ thuộc băng thông Internet hay nạp tarball thủ công.

#### 1.2.2. Phân tách Workload mẫu TeaStore (`deploy/workloads/teastore/`)

Hệ thống lựa chọn **TeaStore** (ứng dụng web thương mại điện tử mẫu theo kiến trúc vi dịch vụ Java/Tomcat, phiên bản `1.4.1`, gắn initContainer `autoinstrumentation-java:2.34.0`) làm tải nghiệp vụ mô phỏng lưu lượng xuyên đám mây trong namespace `teastore`:

- **Cụm `aws-k3d` (`deploy/workloads/teastore/aws-spoke/`):** Vận hành 5 dịch vụ không lưu trạng thái (stateless) gồm `01-registry-deployment.yaml`, `02-auth-deployment.yaml`, `03-image-deployment.yaml`, `04-recommender-deployment.yaml`, và `05-webui-deployment.yaml`. Điểm đặc biệt nằm ở hai cấu hình phục vụ quan sát và phòng thủ mạng:
  1. **Tối ưu máy ảo Java (Java Virtual Machine — JVM) và chuẩn ngữ nghĩa:** Thay vì cố định `-Xmx`, các dịch vụ dùng `-XX:MaxRAMPercentage=65.0 -XX:+UseSerialGC` giúp bộ nhớ heap tự co giãn theo giới hạn container, tránh tình trạng hệ điều hành tiêu diệt tiến trình do vượt bộ nhớ (Out-Of-Memory Killed — OOMKilled). Đồng thời, biến `OTEL_SEMCONV_STABILITY_OPT_IN=http` khóa chuẩn đặt tên thuộc tính HTTP theo đặc tả ổn định.
  2. **Bảo toàn địa chỉ IP nguồn thực:** Dịch vụ `deploy/workloads/teastore/aws-spoke/05-webui-service.yaml` khai báo `type: NodePort` (`port: 8080`, `nodePort: 30088`) kèm `externalTrafficPolicy: Local` nhằm tránh phép dịch địa chỉ nguồn (Source Network Address Translation — SNAT) qua `k3d-serverlb`. Khi kết hợp với `deploy/workloads/teastore/aws-spoke/05-webui-accesslog-configmap.yaml`, máy chủ Tomcat ghi log truy cập dạng JSON ra `/dev/stdout` theo mẫu:

```text
{"client_ip":"%a","method":"%m","path":"%U","status":%s,"duration_ms":%D}
```

Các tham số `rotatable="false"`, `fileDateFormat=""` và `buffered="false"` cho phép container chạy ở chế độ phi đặc quyền (non-root) mà không gặp lỗi xoay vòng tệp log.

- **Cụm `azure-k3d` (`deploy/workloads/teastore/azure-spoke/`):** Vận hành tầng dữ liệu gồm `01-mysql-statefulset.yaml` (cơ sở dữ liệu MySQL, cấu hình `--innodb-buffer-pool-size=256M`, cổng `3306`, `runAsUser: 999`) và `02-persistence-deployment.yaml` (dịch vụ truy cập dữ liệu, cổng `31111`, đăng ký ngược về `REGISTRY_HOST=k3d-aws-k3d-server-0` cổng `30080`). Cách bố trí này buộc mọi yêu cầu người dùng phải tạo lưu lượng gọi chéo cụm (cross-cluster traffic) từ `aws-k3d` sang `azure-k3d`, mô phỏng sát thực tế triển khai đa đám mây.

### 1.3. Hardware Constraints & Resource Allocation

Mọi thông số tài nguyên dưới đây được trích xuất từ `infra/versions.yaml` và các tệp cấu hình thực tế trong `deploy/`. Tổng **requests** (tài nguyên tối thiểu hệ thống đặt chỗ cho 17 nhóm workload) đạt **6,872 MiB (6.71 GiB — 33.6% của 20 GB RAM)** và **1.88 vCPU (47.0% của 4 vCPU)**, chừa khoảng đệm **~13.3 GiB** cho `k3s`, CoreDNS, 3 registry mirror, hệ điều hành máy chủ và các đợt tăng tải đột biến. Tổng **limits** cộng dồn ở mức **18,432 MiB (18.00 GiB — 90.0%)** và **12.90 vCPU** (overcommit CPU). Vì lý do đó, kiến trúc bắt buộc áp trần đồng thời ở tầng triển khai (`MAX_PARALLEL_WORKERS = 2`) và ở quy trình cách ly sự cố (tối đa `1` Pod bị cách ly cùng lúc).

| Cụm | Thành phần | CPU Requests / Limits | RAM Requests / Limits |
| :--- | :--- | :--- | :--- |
| `hub-k3d` | Prometheus (`kube-prometheus-stack`) | `200m` / `1000m` | `512Mi` / `2048Mi` |
| `hub-k3d` | Thanos Sidecar | `50m` / `300m` | `192Mi` / `512Mi` |
| `hub-k3d` | Thanos Store / Query / Compactor (3 pods) | `150m` / `800m` | `448Mi` / `1280Mi` |
| `hub-k3d` | Loki (`SingleBinary` + Local Ruler) | `100m` / `500m` | `256Mi` / `768Mi` |
| `hub-k3d` | Tempo | `100m` / `500m` | `384Mi` / `1536Mi` |
| `hub-k3d` | Grafana + `k8s-sidecar` | `150m` / `1200m` | `512Mi` / `1280Mi` |
| `hub-k3d` | OTel Hub Gateway | `100m` / `1000m` | `384Mi` / `1536Mi` |
| `hub-k3d` | MinIO Object Storage | `100m` / `500m` | `256Mi` / `1024Mi` |
| `hub-k3d` | Alertmanager + Config Reloader | `60m` / `300m` | `160Mi` / `320Mi` |
| `hub-k3d` | `alertmanager-loki-bridge` | `10m` / `100m` | `24Mi` / `64Mi` |
| `hub-k3d` | Robusta (Read-Only) | `100m` / `500m` | `384Mi` / `768Mi` |
| `hub-k3d` | Pyrra (API + Controller) | `100m` / `500m` | `256Mi` / `512Mi` |
| `hub-k3d` | `cert-manager` (3 pods) | `150m` / `600m` | `384Mi` / `768Mi` |
| `aws-k3d` | OTel Edge Collector | `50m` / `500m` | `256Mi` / `768Mi` |
| `aws-k3d` | TeaStore 5 services (+ initContainers) | `300m` / `3000m` | `1680Mi` / `3264Mi` |
| `azure-k3d` | OTel Edge Collector | `50m` / `500m` | `256Mi` / `768Mi` |
| `azure-k3d` | TeaStore MySQL + `persistence` (+ init) | `110m` / `1100m` | `528Mi` / `1216Mi` |
| **Tổng** | **17 nhóm workload trên 3 cụm** | **`1.88` / `12.90` vCPU** | **`6,872 MiB (6.71 GiB)` / `18,432 MiB (18.00 GiB)`** |

Danh mục **9 Helm charts runtime** (trình quản lý gói cho Kubernetes) được ghim cứng tại `infra/versions.yaml` để loại bỏ hoàn toàn thẻ thả nổi (`:latest`, `:stable`):

| Helm Chart | Phiên bản Chart | Phiên bản Ứng dụng | Namespace | Đường dẫn `values.yaml` |
| :--- | :--- | :--- | :--- | :--- |
| `cert-manager` | `v1.21.3` | `v1.21.3` | `cert-manager` | `deploy/platform/security/cert-manager/values.yaml` |
| `kube-prometheus-stack` | `94.4.1` | `v0.95.2` (Prometheus `v3.16.0`) | `monitoring` | `deploy/platform/observability/prometheus/values.yaml` |
| `thanos` | `17.3.1` | `0.39.2` | `monitoring` | `deploy/platform/observability/thanos/values.yaml` |
| `loki` | `7.7.0` | `3.6.20` | `monitoring` | `deploy/platform/observability/loki/values.yaml` |
| `tempo` | `1.24.4` | `2.9.0` | `monitoring` | `deploy/platform/observability/tempo/values.yaml` |
| `grafana` | `10.5.15` | `12.3.1` | `monitoring` | `deploy/platform/observability/grafana/values.yaml` |
| `pyrra` | `1.16.1` | `v0.10.2` | `monitoring` | `deploy/platform/slo/pyrra/values.yaml` |
| `alertmanager` | `2.5.3` | `v0.35.1` | `monitoring` | `deploy/platform/alerting/alertmanager/values.yaml` |
| `robusta` | `0.53.0` | `0.53.0` | `monitoring` | `deploy/platform/alerting/robusta/values.yaml` |

### 1.4. Implementation Scope

| Miền kiến trúc | Trạng thái | Tham chiếu mã nguồn |
| :--- | :--- | :--- |
| Topology Hub–Spoke 3 cụm `k3d` và 3 Pull-Through Mirrors | `IMPLEMENTED` | `infra/cli.py`, `infra/k3d/registries.yaml` |
| Tầng điều khiển triển khai cục bộ (`Makefile`, `infra/deploy.py`, SOPS) | `IMPLEMENTED` | `Makefile`, `infra/deploy.py`, `.sops.yaml` |
| OpenTelemetry Split-Pipeline và Weaver v2 (chế độ cục bộ) | `IMPLEMENTED` | `deploy/platform/telemetry/otel-collector/`, `telemetry-contracts/` |
| Lớp phủ tự phát hiện tài nguyên đám mây (AWS / Azure) | `PARTIAL` | `deploy/platform/telemetry/otel-collector/overlays/` |
| MinIO, Prometheus/Thanos, Loki, Tempo và 3 Grafana Dashboards | `IMPLEMENTED` | `deploy/platform/storage/minio/`, `deploy/platform/observability/` |
| Bảo mật đa lớp (Edge mTLS 1.3 + Shift-Left Kyverno CLI) | `PARTIAL` | `deploy/platform/security/`, `deploy/policies/` |
| SOAR-Lite Playbooks 0/1/2 (có người phê duyệt HITL) | `PARTIAL` | `.github/workflows/remediate*.yml`, `infra/scripts/remediate_*.py` |
| Pipeline CI/CD 7+3 (S1–S8 trực tiếp, S9–S10 dry-run) | `PARTIAL` | `.github/workflows/ci.yml`, `.github/workflows/cd.yml` |
| Terraform Dual-Tier, Playbook 3 (IAM), FinOps và thực nghiệm Ablation ($n \ge 5$) | `DEFERRED` | Ngoài phạm vi nhánh hiện tại |

---

## 2. Delivery Control Plane & CI/CD Supply Chain

![D6. CI/CD 7+3 Pipeline & Supply-Chain Hardening](diagrams/editorial/D6_CICD_7_Plus_3_Delivery.png)

Tầng phân phối phần mềm được xây dựng theo mô hình đẩy (push-based) thay vì chạy một bộ điều khiển GitOps (cách tiếp cận vận hành hạ tầng lấy Git làm nguồn chân lý duy nhất) thường trú trong cụm. Thiết kế này đảm bảo chi phí RAM nền của tầng điều khiển bằng không trong lúc hệ thống chạy ổn định, đồng thời mọi thay đổi cấu hình vẫn bắt buộc đi qua chuỗi cổng kiểm tra tĩnh và bảo mật chuỗi cung ứng trước khi được áp lên cụm.

### 2.1. Local Delivery Control Plane

#### 2.1.1. Giao diện vận hành `Makefile` (4 lệnh công khai)

`Makefile` được tối giản hóa để chỉ công khai đúng **4 lệnh** cho người vận hành; mọi hàm phụ trợ nội bộ đều mang tiền tố `_` để tránh gây nhầm lẫn:

- `make up`: Tạo mạng `mc-monitoring-net`, khởi chạy 3 Pull-Through Mirrors, tạo 3 cụm `k3d` với mã hóa `etcd` và kích hoạt quá trình bootstrap nền tảng qua `infra/deploy.py`.
- `make validate`: Chạy kiểm tra tĩnh (Kustomize, quy tắc OpenTelemetry, định dạng YAML, Ruff, unit tests) ngay trên máy phát triển.
- `make status`: Truy vấn song song (`max_workers=2`) trạng thái của 3 registry mirror, toàn bộ Pod/Job (tách riêng Job đã `Completed` khỏi Pod cần `Ready`), chẩn đoán lý do lỗi probe hoặc `OOMKilled`, và kiểm tra hạn chứng chỉ mTLS trên Spoke (hỗ trợ lọc `ONLY_ISSUES=1`).
- `make down`: Gỡ bỏ 3 cụm `k3d` nhưng giữ nguyên Docker volume của 3 proxy mirror.

#### 2.1.2. Động cơ triển khai `infra/deploy.py` (`bootstrap` vs `--delta`)

Toàn bộ quy trình cài đặt được viết bằng Python thay vì shell script nhằm hỗ trợ đa nền tảng (Windows/Linux) và có thể kiểm thử đơn vị bằng `pytest`. Hệ thống giới hạn `MAX_PARALLEL_WORKERS = 2` để tránh quá tải CPU trên máy `4 vCPU` và sử dụng **Server-Side Apply** (SSA — cơ chế áp cấu hình do máy chủ API của Kubernetes trực tiếp hợp nhất trường dữ liệu thông qua `kubectl apply --server-side --force-conflicts`).

```mermaid
flowchart LR
  CLI["python -m infra.cli deploy"] --> Mode{"Che do trien khai"}
  Mode -->|"bootstrap"| B1["Buoc 1: cert-manager, PKI, sync-certs"]
  B1 --> B2["Buoc 2: MinIO StatefulSet + init 4 buckets"]
  B2 --> B3["Wave 1: Prometheus + Thanos (max_workers=2)"]
  B3 --> B4["Wave 2: Loki, Tempo, Grafana, Pyrra, AM, Robusta"]
  B4 --> B5["Buoc 3-4: OTel, rules, NetPols, TeaStore + restart"]
  Mode -->|"--delta"| D1["Dong bo SOPS Secrets trong RAM (SSA)"]
  D1 --> D2["Ap thay doi Helm/Kustomize (giu nguyen PKI/MinIO)"]
  D2 --> D3["Bo qua rolling restart cac Collector"]
```

- **Chế độ `bootstrap` (khởi tạo toàn phần):** Triển khai tuần tự theo từng đợt phụ thuộc để tránh lỗi thiếu tài nguyên nền: chờ `cert-manager` sẵn sàng trước khi đồng bộ chứng chỉ (`sync-certs`), chờ StatefulSet MinIO và Job khởi tạo 4 bucket hoàn tất trước khi cài các backend lưu trữ S3, và chia 9 Helm chart thành 2 đợt nhỏ song song tối đa 2 tiến trình.
- **Chế độ `--delta` (cập nhật gia tăng dùng trong CI/CD Stage 8):** Bỏ qua bước cài lại `cert-manager`, PKI và Job khởi tạo MinIO; không tự động khởi động lại `otel-collector-hub` hay `otel-collector-spoke` khi không cần thiết để giữ nguyên tuổi đời (uptime) của cơ sở dữ liệu và tầng lưu trữ; tuy nhiên vẫn đồng bộ idempotent các `Secret` từ `.env.enc` qua SSA.

#### 2.1.3. Quy chuẩn cấu hình `.sops.yaml` và `.yamllint.yaml`

- **`.sops.yaml`:** Định nghĩa quy tắc mã hóa duy nhất khớp biểu thức `^\.env\.enc$`, sử dụng khóa công khai `age` (công cụ mã hóa tệp hiện đại thay thế PGP phức tạp). Khóa riêng tuyệt đối không được lưu trong kho mã nguồn.
- **`.yamllint.yaml`:** Kế thừa cấu hình `default` của `yamllint`, bỏ qua các thư mục đệm/tham khảo (`.cache/`, `.out/`, `.venv/`, `.pytest_cache/`, `reference/`, `docs/diagrams/`), và tắt một số luật gây nhiễu đối với manifest Kubernetes như `document-start`, `line-length`, `comments-indentation`, `new-lines` (giữ `truthy.check-keys: false` và `comments.min-spaces-from-content: 1`).

#### 2.1.4. So sánh các phương án Delivery Control Plane

| Tiêu chí | Push-Based Python CD + Mirrors + SOPS RAM *(Đã chọn)* | Bộ điều khiển GitOps trong cụm + Import tarball |
| :--- | :--- | :--- |
| Bộ nhớ RAM thường trú | `0 MiB` (chỉ chạy theo phiên CLI hoặc Runner) | Cao (nhiều controller đối chiếu liên tục trong cụm) |
| Độ trễ dựng lại cụm | Thấp nhờ tái sử dụng volume mirror và `max_workers=2` | Cao do đóng gói và nạp tarball image vào từng node |
| Độ phức tạp vận hành | Thấp, dễ kiểm thử bằng `pytest`, chạy được trên Windows/Linux | Cao (thêm CRD, vòng lặp đồng bộ và khóa giải mã riêng) |
| Chế độ lỗi chính (Failure Mode) | Gián đoạn mạng hoặc context giữa chừng khi đang apply | Áp lực bộ nhớ cao và drift âm thầm trên WSL2 `4 vCPU` |

### 2.2. CI/CD Pipeline 7+3

Hệ thống tách quy trình tích hợp liên tục (Continuous Integration — CI) và phân phối liên tục (Continuous Delivery — CD) thành **7 giai đoạn CI** (`Stage 1` cục bộ, `Stages 2–7` tại `.github/workflows/ci.yml`) và **3 giai đoạn CD** (`Stages 8–10` tại `.github/workflows/cd.yml`). Toàn bộ workflow áp dụng nguyên tắc đặc quyền tối thiểu (Least Privilege) bằng cách khai báo `permissions: {}` ở cấp tệp và chỉ cấp quyền cụ thể cho từng job.

| Giai đoạn | Workflow / Job | Công cụ và phiên bản sử dụng | Chế độ xử lý lỗi |
| :--- | :--- | :--- | :--- |
| **1** | Local (`make validate`) | Pre-commit Gitleaks, Ruff, YAML, Kustomize | Hard-Fail (cục bộ) |
| **2** | `ci.yml` (`lint-and-schema`) | `ruff check`, `yamllint`, `otel/weaver:v0.28.0 registry check --v2`, `make -C telemetry-contracts generate-all` kèm `git diff --exit-code`, `promtool` (`prom/prometheus:v3.16.0`), `amtool` (`prom/alertmanager:v0.35.1` bật `--enable-feature="utf8-strict-mode"`) | Hard-Fail |
| **3** | `ci.yml` (`build-render`) | Render `19` Kustomize targets và `9` Helm charts, kiểm tra cấu trúc chuẩn Kubernetes bằng `ghcr.io/yannh/kubeconform:v0.8.0 -strict -kubernetes-version 1.37.2` | Hard-Fail |
| **4** | `ci.yml` (`unit-tests`) | `infra/scripts/generate_command_center_dashboard.py --check`, `pytest tests/unit/ tests/scripts/ -v` | Hard-Fail |
| **5** | `ci.yml` (`quick-integration`) | `tests/scripts/validate_otel_rules.py --check`, `otel/opentelemetry-collector-contrib:0.166.0 validate` trên 5 cấu hình (`edge`, `edge+mysql`, `edge+cloud-aws`, `edge+cloud-azure`, `hub`) | Hard-Fail |
| **6** | `ci.yml` (`security-scan`) | `gitleaks:v8.24.2` (quét toàn bộ lịch sử Git), `bandit -r infra/ -lll`, `kyverno-cli:v1.20.0` (12 targets), `trivy:0.76.2 fs --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1`, `zizmor:1.22.0`, và `trivy image descartesresearch/teastore-webui:1.4.1 --exit-code 0` | Hard-Fail *(riêng ảnh TeaStore gốc chỉ báo cáo)* |
| **7** | `ci.yml` (`package-bundle`) | Chỉ chạy trên `push` vào `main`, cấp `id-token: write`, đóng gói `platform-bundle-<sha>.tar.gz` + `.sha256` và ký bằng Cosign (`sigstore/cosign-installer` `v4.1.4`) không khóa qua OIDC (lưu `14` ngày) | Hard-Fail |
| **8** | `cd.yml` (`deploy-staging`) | Chạy trên `[self-hosted, linux]`, xác minh `sha256sum -c` + `cosign verify-blob`, chạy `infra/scripts/publish_security_reports.py` (gửi SARIF vào Loki `90d` và Hub `:4318` mTLS), `python3 -m infra.cli deploy --delta`, `infra/scripts/verify_deploy_metrics.py --auto-rollback`, và `pytest tests/e2e/ -v` | Hard-Fail *(có tự động hoàn tác)* |
| **9** | `cd.yml` (`approve-production`) | `ubuntu-24.04`, chỉ kích hoạt khi `workflow_dispatch` đặt `run_production_dry_run == true` | Audit Trail (không chặn kỹ thuật) |
| **10** | `cd.yml` (`deploy-production`) | `[self-hosted, linux]`, `environment: production`, tải và xác minh lại **chính gói `<commit-sha>`** ở Stage 8, chạy `kubectl diff --server-side -f extracted/kustomize/` khi có `PROD_KUBECONFIG_PATH` | Dry-Run (`PARTIAL`) |

### 2.3. Supply Chain Security

Bảo mật chuỗi cung ứng phần mềm (Software Supply Chain Security) ngăn chặn kẻ tấn công chèn mã độc vào gói triển khai hoặc sửa đổi tệp cấu hình giữa khâu kiểm thử và khâu vận hành. Hệ thống áp dụng bốn lớp bảo vệ:

1. **Ký không khóa (Keyless Signing) bằng Cosign và OIDC:** Chỉ duy nhất job `package-bundle` (Stage 7) được cấp quyền `id-token: write` để xin chứng chỉ ngắn hạn từ GitHub OpenID Connect (`https://token.actions.githubusercontent.com`) và ký tệp nén `.tar.gz`. Khi triển khai tại Stage 8 và Stage 10, `cd.yml` bắt buộc đối chiếu cả mã băm SHA-256 lẫn chữ ký Cosign khớp biểu thức danh tính `.../ci.yml@refs/heads/main$`.
2. **Ngăn chặn rò rỉ bí mật với Gitleaks (`.gitleaksignore`):** Quét sâu toàn bộ lịch sử commit tại Stage 6. Tệp `.gitleaksignore` ghim tường minh **74 dấu vết dương tính giả lịch sử** đã xác minh (57 mục từ tệp đã xóa `deploy/clusters/hub/sealed-secrets.yaml`, 15 mục từ tệp đã xóa `deploy/clusters/azure/sealed-secrets.yaml`, và 2 mục từ `infra/README.md`). Mọi khóa hoặc mật khẩu mới phát sinh sẽ làm CI thất bại ngay lập tức.
3. **Phân tích mã tĩnh Python và GitHub Actions:** `Bandit` (`-lll`, mức độ nghiêm trọng cao) kiểm tra toàn bộ thư mục `infra/` để phát hiện lỗi tiêm lệnh hoặc cấu hình mật mã yếu. `Zizmor` (`1.22.0`) rà soát `.github/workflows/` nhằm loại trừ nguy cơ tiêm biểu thức (template injection) và trigger nguy hiểm.
4. **Ngoại lệ Trivy có phạm vi hẹp (`.trivyignore.yaml`):** Chỉ miễn trừ có kiểm soát các cảnh báo cấu hình đã được biện minh kỹ thuật: `KSV-0014` và `KSV-0118` cho mảnh patch/TeaStore, `KSV-0109` cho biến giữ chỗ `${env:MYSQL_ROOT_PASSWORD}`, `KSV-0047` cho quyền đọc `kubeletstats`, và `KSV-0048/0049/0056/0114` cho các quyền tối thiểu bắt buộc của `Role/soar-remediator`.

---

## 3. Defense-in-Depth Security & Trust Boundaries

![D4. Defense-in-Depth Security Flow & Trust Boundaries](diagrams/editorial/D4_Security_Trust_Boundaries.png)

Phòng thủ theo chiều sâu (Defense-in-Depth) là triết lý thiết kế an ninh đặt nhiều hàng rào độc lập nối tiếp nhau sao cho nếu một lớp bị vượt qua, các lớp kế tiếp vẫn chặn đứng hoặc giới hạn thiệt hại. Trong kiến trúc này, bốn lớp phòng thủ trải dài từ kiểm tra chính sách ngoại tuyến (shift-left), mã hóa đường truyền liên cụm, cô lập mạng Zero-Trust trong namespace `teastore`, đến kiểm soát quyền tối thiểu kèm rào chắn ở tầng ứng dụng.

### 3.1. PKI & Inter-Cluster mTLS 1.3

#### 3.1.1. Tổng quan

Hạ tầng khóa công khai (Public Key Infrastructure — PKI) giải quyết bài toán xác thực danh tính hai chiều và mã hóa toàn bộ lưu lượng đo xa đi xuyên qua ranh giới mạng giữa các cụm `aws-k3d`, `azure-k3d` và `hub-k3d`. Thay vì chỉ dùng mã hóa một chiều (server TLS), hệ thống áp dụng **Mutual Transport Layer Security (mTLS) phiên bản 1.3**, yêu cầu cả bên gửi (Edge Collector) lẫn bên nhận (Hub Gateway) đều xuất trình chứng chỉ hợp lệ do cùng một tổ chức cấp phát gốc (Root Certificate Authority — Root CA) ký.

#### 3.1.2. Các thành phần triển khai

- **`cert-manager` (`v1.21.3`):** Bộ điều khiển tự động hóa vòng đời chứng chỉ trong Kubernetes, gồm 3 pod (controller, webhook, cainjector — mỗi pod `128Mi/50m` req, `256Mi/200m` limit) cấu hình tại `deploy/platform/security/cert-manager/values.yaml` với `crds.enabled: true` và `prometheus.enabled: true`.
- **Chuỗi Root CA (`deploy/platform/security/pki/01-root-ca.yaml`):** `ClusterIssuer/selfsigned-bootstrap` tự ký `Certificate/otel-root-ca` (`isCA: true`, thuật toán đường cong Elliptic `ECDSA` `256`, thời hạn `87600h` tức 10 năm, gia hạn trước `720h`, `rotationPolicy: Always`), sau đó khởi tạo `ClusterIssuer/otel-ca-issuer` để cấp phát các chứng chỉ lá.
- **4 Chứng chỉ lá (`deploy/platform/security/pki/02-otel-certificates.yaml`):** Tất cả đều dùng `ECDSA` `256`, thời hạn `2160h` (90 ngày), gia hạn trước `360h` (15 ngày), `rotationPolicy: Always` trong namespace `monitoring`:
  - `hub-otel-gateway-tls` (`server auth`): định danh cho Hub Gateway lắng nghe cổng `:4317` và `:4318`.
  - `aws-spoke-collector-tls` (`client auth`): định danh cho Edge Collector trên `aws-k3d`.
  - `azure-spoke-collector-tls` (`client auth`): định danh cho Edge Collector trên `azure-k3d`.
  - `otel-cicd-client-tls` (`client auth`): định danh cho công cụ đẩy báo cáo SARIF (`publish_security_reports.py`).

#### 3.1.3. Đánh đổi và Lựa chọn thiết kế

Thuật toán `ECDSA P-256` mang lại độ an toàn tương đương `RSA-3072` nhưng kích thước khóa nhỏ hơn nhiều và tốc độ bắt tay nhanh hơn. Tuy nhiên, lưu lượng nội bộ giữa các pod trong cùng namespace `monitoring` của `hub-k3d` (Prometheus, Loki, Tempo, Alertmanager) hiện được chấp nhận chạy plaintext qua `ClusterIP` (Accepted Risk) nhằm giảm tải CPU và độ phức tạp xoay vòng chứng chỉ trên trần `4 vCPU`.

### 3.2. Secrets Management

Bí mật runtime (mật khẩu MinIO, mật khẩu MySQL, mã thông báo Telegram) được quản lý theo nguyên tắc **không bao giờ xuất hiện dưới dạng văn bản thuần (plaintext) trên kho mã nguồn hoặc trên ổ đĩa máy chạy CI/CD**. Quy trình vận hành dựa trên tệp mã hóa `.env.enc` được quản trị bởi `.sops.yaml` (dùng khóa công khai `age`). Khi triển khai, hàm `apply-secrets` trong `infra/cli.py` gọi `sops -d` giải mã trực tiếp trong bộ nhớ RAM và chuyển luồng YAML thẳng qua ống dẫn `stdin` vào lệnh `kubectl apply --server-side --force-conflicts`. Song song đó, dữ liệu `Secret` lưu trong `etcd` của cả 3 cụm được mã hóa ở trạng thái nghỉ (encryption at rest) nhờ cờ `--secrets-encryption@server:*`.

### 3.3. Policy-as-Code & Zero-Trust Networking

Thay vì triển khai bộ điều khiển chặn trực tiếp (admission controller) của Kyverno chạy thường trú gây tốn bộ nhớ, hệ thống áp dụng chiến lược **Shift-Left Policy-as-Code**: kiểm tra toàn bộ manifest bằng **Kyverno CLI `v1.20.0`** ngay tại CI Stage 6 trên 12 Kustomize targets.

#### 3.3.1. ValidatingPolicy (`deploy/policies/kyverno/01..05`)

Năm chính sách xác thực chuẩn `policies.kyverno.io/v1` sử dụng biểu thức Common Expression Language (CEL) để ràng buộc an toàn container trong các namespace `teastore`, `monitoring` và `storage`:

| Tệp chính sách | Mục tiêu kiểm tra | Lý do an ninh |
| :--- | :--- | :--- |
| `01-disallow-latest-tag.yaml` | Cấm thẻ `:latest` hoặc thiếu tag/digest trên cả `containers` và `initContainers` | Ngăn rủi ro tải phải ảnh bị thay đổi ngầm, bảo đảm tính tái lập (reproducibility) |
| `02-require-resource-limits.yaml` | Bắt buộc khai báo CPU/RAM `requests` và `limits` | Ngăn chặn tấn công cạn kiệt tài nguyên (noisy neighbor / DoS cục bộ) |
| `03-disallow-root-user.yaml` | Cấm chạy tiến trình dưới quyền `root` (UID 0) | Giảm thiểu rủi ro leo thang đặc quyền nếu ứng dụng bị chiếm quyền điều khiển |
| `04-disallow-privilege-escalation.yaml` | Bắt buộc `allowPrivilegeEscalation: false` | Ngăn container con tự nâng quyền qua cơ chế `setuid`/`execve` |
| `05-require-health-probes.yaml` | Bắt buộc cấu hình probe kiểm tra sức khỏe trong `teastore` | Cho phép Kubernetes tự phục hồi và định tuyến lưu lượng chính xác |

Trích đoạn biểu thức CEL kiểm soát phiên bản ảnh từ `deploy/policies/kyverno/01-disallow-latest-tag.yaml`:

```yaml
  validations:
    - expression: >-
        variables.podSpec.containers.all(c,
          ((c.image.lastIndexOf(':') > c.image.lastIndexOf('/') && !c.image.endsWith(':latest')) || c.image.contains('@sha256:'))
        ) &&
        (!has(variables.podSpec.initContainers) || variables.podSpec.initContainers.all(c,
          ((c.image.lastIndexOf(':') > c.image.lastIndexOf('/') && !c.image.endsWith(':latest')) || c.image.contains('@sha256:'))
        ))
      message: "Sử dụng tag 'latest' hoặc không có tag/digest bị cấm theo ADR-0002. Hãy ghim phiên bản cụ thể hoặc @sha256 digest."
```

#### 3.3.2. PolicyException (`deploy/policies/kyverno/06..07`)

Một số ảnh ứng dụng kế thừa (legacy base images) không tuân thủ hoàn toàn chuẩn chạy non-root mặc định khi khởi động. Thay vì nới lỏng chính sách chung cho toàn cụm, hệ thống tạo hai ngoại lệ có phạm vi cực hẹp:
- **`06-policy-exception-mysql.yaml`:** Miễn trừ riêng `disallow-root-user` cho `teastore-db:1.4.1` (khởi động bằng root base USER trước khi tự hạ xuống UID `999`), nhưng vẫn **cưỡng chế nghiêm ngặt** `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]` và `seccompProfile: RuntimeDefault`.
- **`07-policy-exception-teastore-tomcat.yaml`:** Miễn trừ tương tự cho các container Tomcat của TeaStore.

Trích đoạn ràng buộc chặt theo namespace, nhãn và mã băm SHA-256 từ `deploy/policies/kyverno/06-policy-exception-mysql.yaml`:

```yaml
  policyRefs:
    - name: disallow-root-user
      kind: ValidatingPolicy
  matchConditions:
    - name: "teastore-db-pinned-scope"
      expression: >-
        object.metadata.namespace == 'teastore' &&
        has(object.metadata.labels) &&
        object.metadata.labels['app'] == 'teastore-db' &&
        object.metadata.labels['tier'] == 'data' &&
        (object.kind == 'Pod' ? object.spec.containers : object.spec.template.spec.containers).all(
          c,
          c.image == 'descartesresearch/teastore-db@sha256:5272db9431be077e7bef27d224bc29c07cf839dc0051b0aab4975b7233b13878' ||
          c.image == 'descartesresearch/teastore-db:1.4.1@sha256:5272db9431be077e7bef27d224bc29c07cf839dc0051b0aab4975b7233b13878'
        )
```

Nhờ ràng buộc cả `@sha256` lẫn `labels`, kẻ tấn công không thể lợi dụng `PolicyException` này để triển khai một container lạ chạy quyền root vào namespace khác hoặc mạo danh ảnh khác.

#### 3.3.3. Zero-Trust NetworkPolicies

Mạng nội bộ trong namespace `teastore` được cô lập theo mô hình Zero-Trust thông qua ba tệp `NetworkPolicy`:

1. **`deploy/policies/network/common/11-allow-core-traffic-networkpolicy.yaml`:** Chọn các Pod không mang nhãn `quarantine=true` ở cả `spec.podSelector` lẫn mọi `peer podSelector`. Chỉ cho phép giao tiếp nội bộ cổng TCP `8080`, MySQL cổng TCP `3306` (giới hạn từ `teastore-persistence` và `otel-collector-spoke`), đi ra ngoài tới CoreDNS (`53` UDP/TCP), OTLP (`4317`), và dải mạng liên cụm `172.28.0.0/16` cổng `30080`/`31111`. Mọi Pod bị gắn nhãn `quarantine: "true"` lập tức mất toàn bộ lưu lượng vào và ra.
2. **`deploy/policies/spokes/17-allow-teastore-wan-ingress-networkpolicy.yaml`:** Chỉ cho phép các dịch vụ cầu nối liên cụm (`teastore-registry`, `teastore-persistence` khi `quarantine NotIn [true]`) nhận lưu lượng TCP `8080` từ dải `172.28.0.0/16` và `10.42.0.0/16`.
3. **`deploy/policies/spokes/16-dynamic-ip-blocklist-networkpolicy.yaml`:** Đây là **chính sách ingress bên ngoài duy nhất** áp cho `teastore-webui` cổng `8080`. Do bản chất cộng dồn (additive) của Kubernetes `NetworkPolicy` — chỉ cần một policy khác mở cổng `8080` từ `0.0.0.0/0` là sẽ vô hiệu hóa toàn bộ danh sách chặn `ipBlock.except` — việc tách biệt tuyệt đối policy này là điều kiện bắt buộc để Playbook 2 hoạt động chính xác:

```yaml
spec:
  podSelector:
    matchLabels:
      app: teastore-webui
    matchExpressions:
      - key: quarantine
        operator: NotIn
        values:
          - "true"
  policyTypes:
    - Ingress
  ingress:
    - from:
        - ipBlock:
            cidr: 0.0.0.0/0
      ports:
        - protocol: TCP
          port: 8080
```

### 3.4. Scoped RBAC & Application-Level Guardrails

`deploy/policies/spokes/21-soar-remediator-role.yaml` giới hạn quyền thực thi cho Self-Hosted Runner khi chạy Playbook 1 và Playbook 2 (không sử dụng `cluster-admin`):

```yaml
rules:
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list", "patch", "delete"]
  - apiGroups: [""]
    resources: ["pods/log"]
    verbs: ["get"]
  - apiGroups: [""]
    resources: ["events"]
    verbs: ["get", "list"]
  - apiGroups: ["apps"]
    resources: ["deployments"]
    verbs: ["get", "patch"]
  - apiGroups: ["networking.k8s.io"]
    resources: ["networkpolicies"]
    resourceNames: ["dynamic-ip-blocklist"]
    verbs: ["get", "patch", "update"]
```

Cấu hình trên khóa chặt quyền tác động vào `NetworkPolicy` chỉ trên duy nhất đối tượng `dynamic-ip-blocklist` và loại bỏ verb `list`. Tuy nhiên, **giới hạn vốn có của Kubernetes RBAC** là không hỗ trợ ký tự đại diện (wildcard) trong `resourceNames` đối với tên Pod sinh động từ `ReplicaSet` (ví dụ `teastore-webui-7d8f9c...`). Vì vậy, quyền `pods` buộc phải áp trên toàn namespace `teastore`. Để triệt tiêu nguy cơ xóa nhầm cơ sở dữ liệu `teastore-db-0` (StatefulSet), tầng ứng dụng bổ sung hàm `validate_quarantine_target()` trong `infra/scripts/remediate_quarantine.py`, từ chối thực thi ngay nếu tên Pod bắt đầu bằng `teastore-db`, có nhãn `app=teastore-db`, hoặc thiếu `ownerReferences` thuộc loại `ReplicaSet`.

### 3.5. MITRE ATT&CK Threat Defense Mapping

Bảng dưới đây đối chiếu các cơ chế phòng thủ đã triển khai với khung phân loại mối đe dọa **MITRE ATT&CK** (Enterprise / Containers / Cloud), nêu rõ phạm vi được giảm thiểu và khoảng trống hiện tại:

| Mã MITRE | Tên kỹ thuật (Tactic) | Cơ chế phòng thủ trong hệ thống | Mức độ đáp ứng |
| :--- | :--- | :--- | :--- |
| `T1190` | Exploit Public-Facing Application (*Initial Access*) | Tomcat JSON AccessLog + Loki Ruler `TeaStoreSuspiciousClientIPBurst` + Playbook 2 chặn IP trên `dynamic-ip-blocklist` | Giảm thiểu một phần (`PARTIAL` — phản ứng sau khi phát hiện, chờ người duyệt) |
| `T1110` | Brute Force (*Credential Access*) | Cảnh báo `TeaStoreAuthErrorSpike` (`401/403 > 20/2m`) và `TeaStoreSuspiciousClientIPBurst` (`> 30/1m`) | Phát hiện và chặn thủ công (`PARTIAL`) |
| `T1552` | Unsecured Credentials (*Credential Access*) | `SOPS + age` giải mã RAM, `--secrets-encryption@server:*`, Gitleaks quét sâu lịch sử + pre-commit, OTel `redaction` xóa header `Authorization`/`Cookie`/token | Phòng ngừa chặt (`IMPLEMENTED`) |
| `T1195` | Supply Chain Compromise (*Initial Access*) | Ghim phiên bản + `@sha256`, Kyverno `01-disallow-latest-tag`, Cosign keyless OIDC (Stage 7 -> 8/10) | Phòng ngừa chặt (`IMPLEMENTED`) |
| `T1611` | Escape to Host (*Privilege Escalation*) | Kyverno `03-disallow-root-user`, `04-disallow-privilege-escalation`, `capabilities.drop: [ALL]`, `seccompProfile: RuntimeDefault` | Phòng ngừa chặt (ngoại lệ có ghim SHA cho MySQL/Tomcat) |
| `T1046` | Network Service Discovery (*Discovery*) | Zero-Trust `NetworkPolicy` giới hạn cổng `8080`/`3306`/`4317`, cô lập Pod `quarantine=true` (`0 In / 0 Out`) | Phòng ngừa chặt (`IMPLEMENTED`) |
| `T1499` | Endpoint Denial of Service (*Impact*) | Kyverno `02-require-resource-limits`, `memory_limiter` ở OTel Collector, Anti-Lockout `172.28.0.0/16` trong Playbook 2 | Giảm thiểu một phần (`IMPLEMENTED` nội bộ) |
| `T1070` | Indicator Removal (*Defense Evasion*) | `retention_stream` 90 ngày trên Loki (`cicd-security`, `alertmanager-history`, `soar-audit`), bật Object Versioning trên MinIO bucket `raw` | Bảo toàn bằng chứng (`IMPLEMENTED`) |
| `T1078` | Valid Accounts / IAM Misuse (*Persistence*) | Playbook 3 (CloudTrail / Azure Activity Log -> thu hồi khóa/phiên) | Chưa triển khai (`DEFERRED`) |

---

## 4. Telemetry Pipeline & Schema Governance

![D2. Telemetry Split-Pipeline & Dual-Mode Detection](diagrams/editorial/D2_Telemetry_Split_Pipeline.png)

OpenTelemetry (OTel) là khung chuẩn mở của Cloud Native Computing Foundation (CNCF) hợp nhất việc thu thập và truyền tải ba tín hiệu quan sát (metrics, logs, traces). Hệ thống triển khai kiến trúc **Split-Pipeline** (đường ống tách đôi) sử dụng chung image `otel/opentelemetry-collector-contrib:0.166.0` (`readOnlyRootFilesystem: true`, `runAsUser: 10001`), phân tách rõ xử lý nhẹ phi trạng thái tại biên (Spoke Edge) với xử lý tổng hợp giữ trạng thái tại trung tâm (Hub Gateway).

### 4.1. OpenTelemetry Split-Pipeline Architecture

#### 4.1.1. Spoke Edge Collector (`deploy/platform/telemetry/otel-collector/edge/`)

- **Tài nguyên (`03-deployment.yaml`):** `256Mi/50m` req, `768Mi/500m` limit, giới hạn heap Go `GOMEMLIMIT=614MiB`.
- **Bộ tiếp nhận (Receivers trong `02-configmap.yaml`):** `otlp` (`:4317`, `:4318`), `hostmetrics` (`15s`), `filelog` (`/var/log/pods/teastore_*/*/*.log`), `prometheus/internal` (`127.0.0.1:8888`, `10s`), `kubeletstats` (`10s`, `:10250` SA TLS), và `k8s_cluster` (`15s`).
- **Bộ xử lý & Connector:** `memory_limiter` (`75%/20%` bảo vệ bộ nhớ), `filter/metrics`, `filter/drop_noise`, `filter/logs`, `groupbyattrs`, `transform/logs`, `resourcedetection`, `k8sattributes`, `transform/cluster_id`, `redaction`, `batch` (`512`, `1s`). Connector `spanmetrics` (`traces_spanmetrics`, chu kỳ flush `15s`, buckets `5ms..5000ms`) tính toán các chỉ số tốc độ – lỗi – độ trễ (Rate, Errors, Duration — RED) **trước** khi trace được gửi về Hub để lấy mẫu. Nhờ vậy, các chỉ số SLO luôn phản ánh 100% lưu lượng thực tế.
- **Bộ xuất (Exporter):** `otlp/hub` trỏ tới `hub-gateway.hub.multicloud.local:4317`, bật nén `gzip` và mã hóa mTLS tối thiểu `1.3` (`reload_interval: 1h`).

#### 4.1.2. Hub Gateway (`deploy/platform/telemetry/otel-collector/gateway/`)

- **Tài nguyên (`04-deployment.yaml`):** `384Mi/100m` req, `1536Mi/1000m` limit, `GOMEMLIMIT=1228MiB`.
- **Bộ tiếp nhận (`03-configmap.yaml`):** Lắng nghe `otlp` trên `0.0.0.0:4317` (gRPC) và `0.0.0.0:4318` (HTTP), cả hai đều bắt buộc mTLS `min_version: "1.3"` với `client_ca_file`; kèm `hostmetrics` (`15s`).
- **Chuẩn hóa tài nguyên có điều kiện (`transform/normalize_cloud`):** Mọi lệnh backfill cho môi trường mô phỏng cục bộ (`cloud.provider`, `cloud.region`, `cloud.account.id`, `microsoft.entra.tenant_id`, `cloud.platform`, `network.vpc.id`, `network.vnet.id`, `cloud.identity.arn`, `cloud.resource_id`, `deployment.environment.name`) đều kèm điều kiện kiểm tra rỗng `== nil or == ""` để không bao giờ ghi đè siêu dữ liệu thật từ IMDS trên đám mây.
- **Đồ thị dịch vụ và Lấy mẫu theo đuôi (`servicegraph` & `tail_sampling`):** `servicegraph` duy trì bảng ánh xạ liên cụm (`ttl: 10s`, `max_items: 5000`, `dimensions: [cloud.provider, cloud.region, k8s.cluster.name]`). `tail_sampling` chỉ áp cho nhánh **Traces** (`decision_wait: 5s`, `num_traces: 2000`, `expected_new_traces_per_sec: 400`) với đúng 3 chính sách:

```yaml
      tail_sampling:
        decision_wait: 5s
        num_traces: 2000
        expected_new_traces_per_sec: 400
        policies:
          - name: errors-policy
            type: status_code
            status_code: { status_codes: [ERROR] }
          - name: high-latency-policy
            type: latency
            latency: { threshold_ms: 500 }
          - name: normal-probabilistic-policy
            type: probabilistic
            probabilistic: { sampling_percentage: 20 }
```

- **Đường xuất (Exporters):** Metrics xuất song song qua `otlphttp/prometheus` (`http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090/api/v1/otlp`) và endpoint scrape `prometheus` (`0.0.0.0:8889`). Traces đi tới `otlp/tempo` (`:4317`). Logs đi thẳng tới `otlphttp/loki` (`:3100/otlp`, **không đi qua `tail_sampling`**). Đồng thời, Hub Gateway ghi kép sang MinIO bucket `raw` qua `awss3/raw` (`prefix: otlp-raw`, `gzip`, `otlp_json`) và `awss3/normalized` (`prefix: otlp-normalized`, `gzip`, `otlp_json`).

```mermaid
flowchart LR
  Edge["Spoke Edge OTel (0.166.0)"] -->|"mTLS 1.3 :4317"| Rcv["Hub Receivers"]
  Rcv --> Norm["transform/normalize_cloud (nil-guarded)"]
  Norm -->|"Metrics (direct)"| Prom["Prometheus (:9090 / :8889)"]
  Norm --> SG["servicegraph"]
  SG --> Prom
  Norm -->|"Traces"| TS["tail_sampling (ERROR, >=500ms, 20%)"]
  TS --> Tempo["Tempo (:4317)"]
  Norm -->|"Logs (bypass tail_sampling)"| Loki["Loki (:3100/otlp)"]
  Rcv -.->|"raw & normalized (gzip)"| S3["MinIO bucket: raw"]
```

### 4.2. Schema Governance & Cloud Overlays

Nhằm ngăn tình trạng đổi tên nhãn tùy tiện làm gãy dashboard hoặc rule cảnh báo giữa các đám mây, hệ thống áp dụng hợp đồng đo xa dựa trên **OpenTelemetry Semantic Conventions `v1.45.0`** và kiểm tra bằng **OTel Weaver `v0.28.0`** kết hợp ngôn ngữ chính sách **Open Policy Agent (OPA) Rego**:

- `schemas/policies/semconv.rego` xác thực mô hình `schemas/model/`.
- `telemetry-contracts/policies/multicloud_rules.rego` cùng `telemetry-contracts/model/` và các mẫu Jinja2 tự động sinh ConfigMap cho Hub/Edge, tài liệu Markdown và mã Rust. Bước CI Stage 2 chạy `git diff --exit-code` để chặn cứng mọi sai lệch thủ công (drift).

Hai lớp phủ đám mây (`PARTIAL`, đã vượt qua `kubectl kustomize` và `otelcol validate` ngoại tuyến) gồm:
- `deploy/platform/telemetry/otel-collector/overlays/cloud-aws/`: `01-configmap-cloud-resourcedetection.yaml`, `03-allow-imds-egress-networkpolicy.yaml`, `04-aws-auth-role.yaml`, `05-aws-auth-rolebinding.yaml`, `kustomization.yaml`, `patches/01-patch-deployment.yaml`.
- `deploy/platform/telemetry/otel-collector/overlays/cloud-azure/`: `01-configmap-cloud-resourcedetection.yaml`, `03-allow-imds-egress-networkpolicy.yaml`, `kustomization.yaml`, `patches/01-patch-deployment.yaml`.

#### So sánh các phương án thiết kế OTel Pipeline

| Tiêu chí | Split-Pipeline (Edge Metrics + Hub Sampling) *(Đã chọn)* | Lấy mẫu theo đuôi tại Edge | Đẩy toàn bộ dữ liệu thô về Hub |
| :--- | :--- | :--- | :--- |
| Bộ nhớ heap tại Spoke | Thấp (phi trạng thái + `spanmetrics`) | Cao (lưu đệm trace mở trên từng Spoke) | Thấp nhất |
| Độ chính xác trace xuyên cụm | Cao (quyết định mẫu tập trung tại Hub) | Thấp (cắt đứt trace giữa các cụm) | Cao |
| Băng thông xuyên vùng | Trung bình (đã lọc nhiễu và redaction tại Edge) | Thấp | Rất cao (tốn phí egress) |
| Chế độ lỗi chính | Quá tải Hub Gateway khi lưu lượng tăng đột biến | Đồ thị dịch vụ bị gãy mảnh | Nghẽn mạng và chi phí truyền tải |

---

## 5. Monitoring, Observability & Storage

![D3. Storage-Compute Separation & Role-Based Dashboards](diagrams/editorial/D3_Storage_Dashboards.png)

### 5.1. Object Storage (`MinIO`)

#### 5.1.1. Tổng quan

**MinIO** là hệ thống lưu trữ đối tượng (Object Storage) mã nguồn mở tương thích chuẩn giao diện lập trình **Amazon S3 (Simple Storage Service)**. Trong kiến trúc quan sát tách biệt tính toán và lưu trữ (storage-compute separation), MinIO đóng vai trò kho chứa trung tâm dài hạn cho cả ba loại dữ liệu (metrics, logs, traces) cũng như bằng chứng số (forensics) và dữ liệu đo xa thô, giúp các máy chủ Prometheus, Loki và Tempo giữ kích thước ổ đĩa cục bộ tối thiểu.

#### 5.1.2. Các thành phần triển khai

- **`StatefulSet/minio` (`deploy/platform/storage/minio/04-statefulset.yaml`):** Sử dụng ảnh `cgr.dev/chainguard/minio@sha256:37919418...` (`runAsUser: 65532`, `readOnlyRootFilesystem: true`), gắn volume bền vững `10Gi` (`deploy/platform/storage/minio/03-pvc.yaml`). Mở cổng `:9000` (S3 API) và `:9001` (giao diện quản trị Console). Tài nguyên: `256Mi/100m` req, `1Gi/500m` limit.
- **`Job/minio-init-buckets` (`deploy/platform/storage/minio/07-job-init-buckets.yaml`):** Dùng ảnh `cgr.dev/chainguard/minio-client@sha256:7ef91570...` (`64Mi/25m` req, `128Mi/100m` limit) với 3 `initContainers` chạy idempotent (`create-buckets`, `raw-versioning`, `raw-ilm`).

#### 5.1.3. Cấu hình triển khai & Cơ chế Object Versioning

Khởi tạo đúng **4 bucket** và thiết lập vòng đời (Information Lifecycle Management — ILM) riêng biệt:

| Bucket | Bật Versioning? | Chính sách ILM | Mục đích lưu trữ |
| :--- | :--- | :--- | :--- |
| `thanos` | Không | Quản lý bởi Thanos Compactor (`7d/30d/90d`) | Các TSDB block lịch sử 2 giờ từ Prometheus |
| `loki` | Không | Quản lý bởi Loki Compactor (`7d` mặc định / `90d` audit) | TSDB v13 index và log chunks |
| `tempo` | Không | Hết hạn sau `3d` (`72h`) | Trace blocks định dạng `vParquet4` |
| `raw` | **Có (`version enable`)** | `--noncurrent-expire-days 30 --expire-delete-marker` | `otlp-raw/`, `otlp-normalized/`, và bằng chứng số `raw/forensics/` |

**Tại sao chỉ bật Versioning trên `raw` mà không bật trên `thanos`/`loki`/`tempo`?**
- Với dữ liệu thô (`raw`) và gói điều tra sự cố (`raw/forensics/<incident_id>/`), bật **Object Versioning** bảo vệ bằng chứng số trước nguy cơ bị ghi đè vô tình hoặc bị kẻ tấn công xóa (anti-tampering). Khi kết hợp `--noncurrent-expire-days 30` và `--expire-delete-marker`, hệ thống vừa cho phép khôi phục các phiên bản cũ trong vòng 30 ngày, vừa ngăn các bản cũ tích tụ làm đầy đĩa `10Gi`.
- Ngược lại, `thanos`, `loki` và `tempo` tự quản lý các khối dữ liệu bất biến (immutable blocks) và sử dụng Compactor riêng để gộp và dọn block; bật S3 Versioning trên các bucket này sẽ cản trở Compactor giải phóng dung lượng và gây phình đĩa nghiêm trọng.

Trích đoạn `initContainers` bật versioning và đặt ILM từ `deploy/platform/storage/minio/07-job-init-buckets.yaml`:

```yaml
        - name: raw-versioning
          args:
            - version
            - enable
            - local/raw
        - name: raw-ilm
          args:
            - ilm
            - rule
            - add
            - local/raw
            - --noncurrent-expire-days
            - "30"
            - --expire-delete-marker
```

#### 5.1.4. Đánh đổi và Lựa chọn thiết kế

Chạy MinIO ở chế độ một node (`replicas: 1`) với PVC `10Gi` tiết kiệm tối đa bộ nhớ và ổ đĩa trên WSL2 `20 GB RAM`, đổi lại chấp nhận điểm lỗi đơn (single-replica SPOF) và không có khả năng sao chép dữ liệu (erasure coding) như cụm MinIO phân tán.

### 5.2. Prometheus & Thanos

#### 5.2.1. Tổng quan

**Prometheus** là hệ thống giám sát chuỗi thời gian (Time-Series Database — TSDB) mã nguồn mở chuẩn mực trong hệ sinh thái đám mây gốc, đóng vai trò lưu trữ ngắn hạn và đánh giá quy tắc cảnh báo trực tiếp. Tuy nhiên, Prometheus đơn lẻ khó mở rộng lưu trữ dài hạn và thiếu cái nhìn hợp nhất nhiều cụm. **Thanos** là tầng mở rộng cho Prometheus giúp đẩy các khối TSDB lịch sử lên Object Storage (MinIO), hợp nhất truy vấn và tự động giảm độ phân giải dữ liệu (downsampling) theo thời gian.

#### 5.2.2. Các thành phần triển khai

- **Prometheus** (`prom/prometheus:v3.16.0`, chart `kube-prometheus-stack` `94.4.1`, app `v0.95.2`): Tiếp nhận trực tiếp dữ liệu qua giao thức OTLP (`/api/v1/otlp`) và remote write, đánh giá 8 cảnh báo tĩnh cùng các quy tắc từ Pyrra. Các thành phần đi kèm chart như `grafana`, `alertmanager`, `kubeControllerManager`, `kubeScheduler`, `kubeEtcd`, `kubeProxy` đều **bị tắt**.
- **Thanos Sidecar** (`quay.io/thanos/thanos:v0.39.2`): Chạy cùng Pod với Prometheus, định kỳ 2 giờ tải các khối TSDB lên MinIO bucket `thanos` (`192Mi/50m` req, `512Mi/300m` limit).
- **Thanos Query** (`thanos-query:9090` LoadBalancer): Hợp nhất dữ liệu nóng từ Sidecar và dữ liệu lịch sử từ Store Gateway, bật `--query.auto-downsampling` (`192Mi/50m` req, `512Mi/300m` limit).
- **Thanos Store Gateway**: Cung cấp giao diện đọc các block từ MinIO với bộ đệm `--index-cache-size=128MB` và `--chunk-pool-size=256MB` (`128Mi/50m` req, `384Mi/250m` limit).
- **Thanos Compactor**: Gộp block, giảm độ phân giải và áp dụng retention dài hạn (`128Mi/50m` req, `384Mi/250m` limit).
- **Thành phần đã tắt để tiết kiệm RAM:** `queryFrontend`, `receive`, `ruler`, `bucketweb` (và không triển khai `Pushgateway`).

#### 5.2.3. Cấu hình triển khai

Trích đoạn cấu hình cốt lõi của Prometheus (`deploy/platform/observability/prometheus/values.yaml`):

```yaml
    # Tắt compaction cục bộ để Thanos Sidecar tải block 2 giờ lên MinIO an toàn
    disableCompaction: true
    retention: 24h
    retentionSize: 2GB
    walCompression: true
    enableRemoteWriteReceiver: true
    enableOTLPReceiver: true
    otlp:
      promoteResourceAttributes:
        - k8s.cluster.name
        - cloud.provider
        - deployment.environment.name
        - service.name
        - service.namespace
```

Các thuộc tính tài nguyên trong `promoteResourceAttributes` được đẩy thành nhãn chuỗi thời gian (time-series labels), đảm bảo mọi biểu thức PromQL và Pyrra đều lọc chính xác theo `k8s_cluster_name`, `cloud_provider` và `service_name`.

Trích đoạn cấu hình retention dài hạn và độ trễ xóa của Thanos Compactor (`deploy/platform/observability/thanos/values.yaml`):

```yaml
compactor:
  enabled: true
  retentionResolutionRaw: 7d
  retentionResolution5m: 30d
  retentionResolution1h: 90d
  extraFlags:
    - --delete-delay=48h
```

Việc đặt `--delete-delay=48h` tạo khoảng thời gian đệm trước khi xóa vĩnh viễn block cũ trên S3, tránh lỗi đọc thiếu dữ liệu khi Store Gateway chưa kịp cập nhật danh sách block mới.

#### 5.2.4. Đánh đổi và Lựa chọn thiết kế

Tắt `Thanos Ruler` và giữ toàn bộ việc đánh giá cảnh báo ngay trên Prometheus giúp tránh nhân đôi bộ nhớ và độ trễ mạng. Đồng thời, giới hạn Prometheus ở `24h / 2GB` kết hợp `walCompression: true` giữ RAM trong mức `512Mi–2Gi` trong khi vẫn lưu được lịch sử phân tích tới `90d` trên MinIO.

### 5.3. Grafana Loki

#### 5.3.1. Tổng quan

**Grafana Loki** là hệ thống tổng hợp log lấy cảm hứng từ Prometheus: thay vì đánh chỉ mục toàn bộ nội dung văn bản của từng dòng log (như Elasticsearch), Loki **chỉ đánh chỉ mục bộ nhãn siêu dữ liệu (labels)** có độ phân mảnh thấp (low-cardinality) và nén phần thân log thành các khối (`chunks`) lưu trực tiếp trên Object Storage. Cách tiếp cận này giúp giảm mạnh chi phí RAM và ổ đĩa.

#### 5.3.2. Các thành phần triển khai

Hệ thống chạy `grafana/loki:3.6.20` (chart `7.7.0`) ở chế độ **`SingleBinary`** tích hợp sẵn **Local Ruler** (`256Mi/100m` req, `768Mi/500m` limit, `2Gi` PVC). Toàn bộ các pod phân tán (`backend`, `read`, `write` đặt `replicas: 0`) và các tiện ích nặng (`chunksCache`, `resultsCache`, `gateway`, `minio`, `sidecar`, `lokiCanary`, `test`) đều **bị tắt**.

#### 5.3.3. Cấu hình triển khai

Trích đoạn cấu hình lưu trữ `TSDB v13`, phân tầng retention `7d/90d` và Local Ruler (`deploy/platform/observability/loki/values.yaml`):

```yaml
  schemaConfig:
    configs:
      - from: "2024-04-01"
        store: tsdb
        object_store: s3
        schema: v13
        index:
          prefix: loki_index_
          period: 24h
  limits_config:
    retention_period: 168h
    retention_stream:
      - selector: '{job=~"cicd-security|alertmanager-history|soar-audit|cloud-audit"}'
        priority: 1
        period: 2160h
    allow_structured_metadata: true
  rulerConfig:
    alertmanager_url: http://alertmanager.monitoring.svc.cluster.local:9093
    enable_alertmanager_v2: true
    rule_path: /var/loki/rules-temp
    wal:
      dir: /var/loki/ruler-wal
    ring:
      kvstore:
        store: inmemory
    storage:
      type: local
      local:
        directory: /etc/loki/rules
```

Thiết lập `allow_structured_metadata: true` cho phép lưu các thuộc tính có độ phân mảnh cao (như `k8s.pod.name`, `trace_id`, `service.instance.id`) dưới dạng siêu dữ liệu có cấu trúc thay vì đưa vào chỉ mục luồng (stream index), ngăn chặn bùng nổ số lượng stream nhỏ làm suy giảm hiệu năng truy vấn như đã được chứng minh trong tài liệu `reference/05_report/01_Enabling_Multi_Cloud_Observability.pdf`.

#### 5.3.4. Đánh đổi và So sánh phương án thiết kế

| Tiêu chí | SingleBinary + Local Ruler + S3 *(Đã chọn)* | Loki Microservices phân tán + Sidecar + Thanos Ruler |
| :--- | :--- | :--- |
| Bộ nhớ RAM thường trú | `256–768 MiB` (`0 MiB` sidecar) | `> 2–3 GiB` trên nhiều pod và bộ đệm cache |
| Độ phức tạp vận hành | Thấp; dùng `inmemory` ring, không cần KV phân tán | Cao; phải tinh chỉnh ring, memberlist và gateway |
| Khả năng mở rộng ngang | Hạn chế (single-replica SPOF) | Cao (phù hợp tải ingestion lớn ở production) |
| Chế độ lỗi chính | Gián đoạn ngắn khi pod Loki khởi động lại | Split-brain hoặc OOM trên máy `4 vCPU / 20 GB RAM` |

### 5.4. Grafana Tempo

#### 5.4.1. Tổng quan

**Grafana Tempo** là hệ thống lưu trữ vết phân tán (distributed tracing backend) chi phí thấp, chỉ cần Object Storage để lưu và truy vấn trace theo Trace ID hoặc ngôn ngữ **TraceQL** (không yêu cầu cơ sở dữ liệu tìm kiếm toàn văn đi kèm).

#### 5.4.2. Các thành phần triển khai

Chạy `grafana/tempo:2.9.0` (chart `1.24.4`) ở chế độ `SingleBinary` kèm `metricsGenerator` chỉ bật bộ xử lý `local-blocks` (để hỗ trợ các truy vấn metric từ TraceQL). Tài nguyên: `384Mi/100m` req, `1536Mi/500m` limit, `2Gi` PVC.

#### 5.4.3. Cấu hình triển khai

Trích đoạn cấu hình (`deploy/platform/observability/tempo/values.yaml`):

```yaml
  storage:
    trace:
      backend: s3
      s3:
        bucket: tempo
        endpoint: minio.storage.svc.cluster.local:9000
        insecure: true
      block:
        version: vParquet4
      blocklist_poll: 5m
  retention: 72h
  metricsGenerator:
    enabled: true
    remoteWriteUrl: http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090/api/v1/write
  overrides:
    defaults:
      metrics_generator:
        processors:
          - local-blocks
```

Định dạng khối cột **`vParquet4`** tối ưu khả năng nén và tăng tốc đáng kể tốc độ quét thuộc tính khi lọc bằng TraceQL (ví dụ `{ duration > 500ms || status = error }`). Thời gian lưu `72h` đủ bao phủ một cuối tuần để điều tra sự cố.

#### 5.4.4. Đánh đổi và Lựa chọn thiết kế

Không bật bộ sinh `span-metrics` hay `service-graphs` bên trong Tempo vì hai chức năng này đã được tính toán chính xác trước đó trên Spoke Edge Collector và Hub Gateway, giúp tránh tính toán lặp lại và giữ RAM gọn nhẹ.

### 5.5. Grafana & Role-Based Dashboards

#### 5.5.1. Tổng quan

**Grafana** là nền tảng trực quan hóa thống nhất cho phép kết nối trực tiếp Prometheus/Thanos (`PromQL`), Loki (`LogQL`) và Tempo (`TraceQL`) trên cùng một giao diện để tương quan sự cố đa tín hiệu.

#### 5.5.2. Các thành phần triển khai

Chạy `grafana/grafana:12.3.1` (chart `10.5.15`, `runAsUser: 472`, cổng LB `:3000`, `1Gi` PVC, `384Mi/100m` req, `1Gi/1000m` limit) kèm sidecar `kiwigrid/k8s-sidecar:2.14.3` (`128Mi/50m` req, `256Mi/200m` limit) tự động nạp mọi `ConfigMap` mang nhãn `grafana_dashboard=1` và `grafana_datasource=1` trên tất cả namespace.

#### 5.5.3. Cấu hình triển khai

Thay vì chỉnh tay tệp JSON hàng nghìn dòng, cả **3 dashboard phân theo vai trò** được sinh tất định bởi `infra/scripts/generate_command_center_dashboard.py` và lưu tại `deploy/platform/observability/grafana/dashboards/`:

| Tệp Dashboard | Đối tượng sử dụng | Nội dung trọng tâm |
| :--- | :--- | :--- |
| `01-command-center.json` | Lãnh đạo & Trực SRE | Sức khỏe cụm, Error Budget (`28d`), Error Ratio, P95 Latency, Concurrent Active Requests, Pyrra Burn Rate (tách đúng mẫu số `1-0.995` và `1-0.95`), Critical Firing Alerts |
| `02-observability-infra.json` | Kỹ sư Nền tảng & Hạ tầng | CPU/RAM/Network I/O tách trục Y, hiệu năng OTel Collector/Gateway, Prometheus/Thanos/Loki/Tempo, TraceQL (`{ duration > 500ms || status = error }`) |
| `03-devsecops-governance.json` | An ninh & Kiểm toán | SARIF Open Findings (khử trùng theo `tool_name, fingerprint`), lịch sử cảnh báo Loki (`alertmanager-history`, `90d`), hạn chứng chỉ mTLS Spoke |

#### 5.5.4. Đánh đổi và Lựa chọn thiết kế

Tách thành 3 dashboard gọn nhẹ theo vai trò (với các hàng biểu đồ nặng mặc định thu gọn `collapsed: true` ở dashboard 02) giúp trình duyệt phản hồi nhanh hơn, hạn chế gửi hàng chục truy vấn đồng thời vào Thanos/Loki trên máy trạm `4 vCPU`.

---

## 6. SLO, Alerting & SOAR-Lite ChatOps

![D5. SLO Alerting & SOAR-Lite HITL Remediation](diagrams/editorial/D5_SLO_Alerting_SOAR_HITL.png)

### 6.1. Pyrra SLO Management

#### 6.1.1. Tổng quan

**Pyrra** là công cụ quản trị mục tiêu chất lượng dịch vụ theo mã nguồn (**Service Level Objective-as-Code — SLO-as-Code**) giúp đội ngũ kỹ thuật chuyển dịch từ cảnh báo theo ngưỡng hạ tầng thô (dễ gây mệt mỏi cảnh báo) sang cảnh báo theo tốc độ tiêu thụ ngân sách lỗi (**multi-window burn-rate alerting**) theo phương pháp luận kỹ thuật độ tin cậy trang web (Site Reliability Engineering — SRE).

#### 6.1.2. Các thành phần triển khai

Chạy `ghcr.io/pyrra-dev/pyrra:v0.10.2` (chart `1.16.1`, cổng LB `:9099`, tắt webhook) gồm:
- **Pyrra API (`128Mi/50m` req, `256Mi/250m` limit):** Phục vụ giao diện web hiển thị ngân sách lỗi còn lại và truy vấn `thanos-query:9090`.
- **Pyrra Kubernetes Operator controller (`128Mi/50m` req, `256Mi/250m` limit, `leaderElection: false`):** Theo dõi CRD `ServiceLevelObjective` và tự động biên dịch thành các tài nguyên `PrometheusRule` (chứa recording rules và cảnh báo `ErrorBudgetBurn`).

#### 6.1.3. Cấu hình triển khai

Tệp `deploy/platform/slo/pyrra/slos/teastore-slos.yaml` khai báo **4 SLO** (cửa sổ `28d`), trong đó chỉ bật cảnh báo (`alerting.disabled: false`) trên đúng **1 cặp dịch vụ mặt người dùng** (`teastore-webui`) để tránh bắn cảnh báo kép từ tầng phụ thuộc phía sau:

| Tên SLO | Cụm | Mục tiêu (`28d`) | Loại chỉ số | Cảnh báo (`alerting`) |
| :--- | :--- | :--- | :--- | :--- |
| `teastore-webui-availability` | `aws-k3d` | `99.5%` | Tỷ lệ lỗi `traces_spanmetrics_calls_total` | **Bật** (`disabled: false`) |
| `teastore-webui-latency` | `aws-k3d` | `95%` (`< 500ms`) | Histogram `traces_spanmetrics_duration_milliseconds_bucket` | **Bật** (`disabled: false`) |
| `teastore-persistence-azure-availability` | `azure-k3d` | `99.5%` | Tỷ lệ lỗi `traces_spanmetrics_calls_total` | Chỉ dashboard (`disabled: true`) |
| `teastore-persistence-azure-latency` | `azure-k3d` | `95%` (`< 500ms`) | Histogram `traces_spanmetrics_duration_milliseconds_bucket` | Chỉ dashboard (`disabled: true`) |

#### 6.1.4. Đánh đổi và Lựa chọn thiết kế

Tắt `leaderElection` khi chạy 1 replica giảm truy vấn không cần thiết tới Kubernetes API server. Việc chỉ giữ 2 SLO phát cảnh báo kết hợp 8 cảnh báo tĩnh giúp tổng ngân sách paging alert cố định ở **10 cảnh báo cốt lõi**.

### 6.2. Alertmanager & Alertmanager-Loki Bridge

#### 6.2.1. Tổng quan

**Alertmanager** nhận cảnh báo từ Prometheus và Loki Local Ruler, chịu trách nhiệm gom nhóm (grouping), khử trùng lặp (deduplication), ức chế cảnh báo phụ thuộc (inhibition) và phân tuyến tới đúng người nhận. **Alertmanager-Loki Bridge** là dịch vụ cầu nối siêu nhẹ chuyển toàn bộ lịch sử cảnh báo vào Loki (`90d`) mà không phụ thuộc vào Robusta.

#### 6.2.2. Các thành phần triển khai

- **Alertmanager** (`prom/alertmanager:v0.35.1`, chart `2.5.3`, chế độ `utf8-strict-mode`, `128Mi/50m` req, `256Mi/200m` limit) cấu hình tại `deploy/platform/alerting/alertmanager/values.yaml`.
- **`alertmanager-loki-bridge`** (`python:3.12-alpine@sha256:cacea641...`, cổng `:8080`, `automountServiceAccountToken: false`, `readOnlyRootFilesystem: true`, `24Mi/10m` req, `64Mi/100m` limit) tại `deploy/platform/alerting/loki-bridge/02-deployment.yaml`.

#### 6.2.3. Danh mục TOÀN BỘ Alert Rules hiện có trong hệ thống

**A. 8 Static Paging Alerts (`deploy/platform/observability/prometheus/rules/01-paging-alerts.yaml`):**

| Alert Name | Biểu thức PromQL | `for` | Severity | Phạm vi / Ghi chú |
| :--- | :--- | :--- | :--- | :--- |
| `OTelCollectorDown` | `up{job=~".*otel-collector.*"} == 0` | `1m` | `critical` | Phát hiện mất kết nối tới Collector ở Hub hoặc Spoke |
| `HubGatewayDroppedSpansHigh` | `sum by (k8s_cluster_name) (rate(otelcol_exporter_send_failed_spans_total{k8s_cluster_name="hub-k3d"}[5m]) + rate(otelcol_processor_refused_spans_total{k8s_cluster_name="hub-k3d"}[5m])) > 1` | `2m` | `critical` | Hub Gateway bị quá tải hoặc lỗi xuất trace |
| `PrometheusTargetDown` | `up{job=~"kube-prometheus-stack.*|thanos.*|loki.*|tempo.*|alertmanager.*"} == 0` | `2m` | `critical` | Thành phần lõi tầng quan sát mất scrape |
| `ThanosSidecarUploadFailed` | `increase(thanos_shipper_upload_failures_total[15m]) > 0` | `2m` | `critical` | Lỗi đẩy TSDB block lên MinIO bucket `thanos` |
| `CertificateExpiringSoon` | `(certmanager_certificate_expiration_timestamp_seconds - time()) < 7 * 86400` | `5m` | `critical` | Chứng chỉ mTLS còn dưới 7 ngày |
| `CrossClusterReachabilityDown` | `absent(up{k8s_cluster_name="aws-k3d"}) or absent(up{k8s_cluster_name="azure-k3d"})` | `2m` | `critical` | Mất heartbeat từ một trong hai Spoke |
| `MySQLDown` | `absent(mysql_commands_total{k8s_cluster_name="azure-k3d"})` | `45s` | `critical` | Kích hoạt inhibition chặn các alert phụ từ Pod lỗi dây chuyền |
| `PodOOMKilled` | `sum by (k8s_cluster_name, namespace, pod) (increase(kube_pod_container_status_last_terminated_reason{reason="OOMKilled",k8s_cluster_name="hub-k3d",namespace="monitoring"}[5m])) > 0` | `30s` | `critical` | Chỉ bao phủ `hub-k3d`/`monitoring` (khoảng trống Spoke ghi tại §7) |

**B. 3 Loki Local Ruler SOAR Alerts (`deploy/platform/observability/loki/values.yaml` — `soar-rules.yaml`):**

| Alert Name | Playbook | Biểu thức LogQL | `for` | Severity |
| :--- | :--- | :--- | :--- | :--- |
| `TeaStoreOffHoursSensitiveAccess` | `quarantine` | `sum by (k8s_cluster_name, service_name, k8s_pod_name) (count_over_time({k8s_namespace_name="teastore"} | json | path=~".*(/admin|/internal|/actuator).*" [5m])) > 0 and on() (hour() >= 0 and hour() < 5)` | `1m` | `critical` |
| `TeaStoreAuthErrorSpike` | `quarantine` | `sum by (k8s_cluster_name, service_name, k8s_pod_name) (count_over_time({k8s_namespace_name="teastore"} | json | status=~"401|403" [2m])) > 20` | `1m` | `critical` |
| `TeaStoreSuspiciousClientIPBurst` | `block-ip` | `sum by (k8s_cluster_name, service_name, client_ip) (count_over_time({k8s_namespace_name="teastore", service_name="teastore-webui"} | json | client_ip != "" | status=~"401|403" [1m])) > 30` | `30s` | `critical` |

**C. Phân tuyến và Ức chế (Routing & Inhibition):** Alertmanager chuyển mọi cảnh báo (trừ `Watchdog|InfoInhibitor`) vào `loki-history` (`continue: true`), và **chỉ chuyển tiếp `severity="critical"`** sang `robusta-webhook`. Khi `MySQLDown` kích hoạt, nó ức chế toàn bộ các cảnh báo thứ cấp `Mysql.*|KubernetesPodCrashLooping|KubernetesPodNotHealthy|KubernetesDeploymentReplicasMismatch` có cùng `k8s_cluster_name`.

#### 6.2.4. Đánh đổi và Lựa chọn thiết kế

Tách `alertmanager-loki-bridge` thành micro-service Python thuần thư viện chuẩn (`64Mi`) giúp đảm bảo việc lưu vết `alertmanager-history` luôn diễn ra ngay cả khi Robusta gặp sự cố hoặc đang bảo trì.

### 6.3. Robusta ChatOps

#### 6.3.1. Tổng quan

**Robusta** là nền tảng tự động hóa quan sát và làm giàu cảnh báo (alert enrichment) trên Kubernetes. Thay vì gửi một tin nhắn văn bản khô khan lên Telegram, Robusta tự động đính kèm biểu đồ tài nguyên từ Thanos và các dòng log liên quan từ Loki để người trực đánh giá nhanh nguyên nhân gốc.

#### 6.3.2. Các thành phần triển khai

Chạy `robustadev/robusta-runner:0.53.0` (chart `0.53.0`, `384Mi/100m` req, `768Mi/500m` limit) tại `deploy/platform/alerting/robusta/values.yaml`. Hệ thống **tắt hoàn toàn `kubewatch`** (`kubewatch.enabled: false`), tắt tạo `Role` ghi mặc định (`disableCreateFromServiceAccount: true`), và ghi đè `overrideClusterRoles` chỉ giữ đúng các quyền đọc (`get`, `list`, `watch`), **không đọc `Secret` và không có verb ghi**.

#### 6.3.3. Cấu hình triển khai và Sơ đồ các Playbook làm giàu của Robusta

Mọi Playbook của Robusta đều dùng duy nhất trigger `on_prometheus_alert` (Alertmanager là cổng vào duy nhất) và đẩy kết quả tới Telegram Sink có kiểm soát danh sách `TELEGRAM_ALLOWED_USER_IDS`:

```mermaid
flowchart LR
  AM["Alertmanager (:9093)"] -->|"severity=critical"| RB["Robusta Runner (Read-Only, Hub)"]
  RB --> P1["PyrraErrorBudgetBurnEnrichment (30m PNG + 50 log lines)"]
  RB --> P2["CorePagingAlertEnrichment (30m PNG + 50 log lines)"]
  RB --> P3["SoarQuarantineEnrichment (30m PNG + 200 log lines)"]
  RB --> P4["SoarBlockIpEnrichment (15m PNG + 200 log lines)"]
  P1 --> TG["Telegram Sink (Allowlist IDs)"]
  P2 --> TG
  P3 --> TG
  P4 --> TG
```

| Tên Robusta Playbook | Cảnh báo kích hoạt | Dữ liệu làm giàu (Thanos / Loki) | Hành động gợi ý |
| :--- | :--- | :--- | :--- |
| `PyrraErrorBudgetBurnEnrichment` | `ErrorBudgetBurn` | Biểu đồ `30m` + `50` dòng log Loki | Mở Dashboard 01 / kích hoạt `remediate.yml` |
| `CorePagingAlertEnrichment` | 8 static paging alerts | Biểu đồ `30m` + `50` dòng log Loki | Mở Dashboard 01 / kích hoạt `remediate.yml` |
| `SoarQuarantineEnrichment` | `TeaStoreOffHoursSensitiveAccess`, `TeaStoreAuthErrorSpike` | Biểu đồ `30m` + metadata Pod Thanos + `200` dòng log Loki | Mở Dashboard 03 / kích hoạt `remediate-quarantine.yml` |
| `SoarBlockIpEnrichment` | `TeaStoreSuspiciousClientIPBurst` | Biểu đồ `15m` + `200` dòng log theo `client_ip` | Mở Dashboard 03 / kích hoạt `remediate-block-ip.yml` |

#### 6.3.4. Đánh đổi và Lựa chọn thiết kế

Robusta trên `hub-k3d` tuyệt đối **không giữ quyền truy cập Kubernetes API của các cụm Spoke**; mọi ngữ cảnh làm giàu đều đọc gián tiếp qua Thanos và Loki. Đồng thời, do môi trường `k3d` cục bộ không có địa chỉ HTTPS công khai để nhận callback nút bấm từ máy chủ Telegram, việc phê duyệt được thực hiện an toàn qua GitHub Actions `workflow_dispatch`.

### 6.4. SOAR-Lite HITL Playbooks

#### 6.4.1. Tổng quan

**SOAR-Lite HITL** (Security Orchestration, Automation, and Response — mức nhẹ, có sự phê duyệt bắt buộc của con người **Human-in-the-Loop**) tách hoàn toàn khâu *Phát hiện & Làm giàu* (Robusta Read-Only trên Hub) khỏi khâu *Thực thi* (GitHub Actions Self-Hosted Runner dùng scoped kubeconfig).

#### 6.4.2. Các thành phần triển khai

Ba workflow chạy trên `[self-hosted, linux]` với giới hạn đồng thời theo cụm và timeout `10` phút:
- **Playbook 0 (Rollout Restart):** `.github/workflows/remediate.yml`.
- **Playbook 1 (Pod Quarantine & Forensics):** `.github/workflows/remediate-quarantine.yml` + `infra/scripts/remediate_quarantine.py`.
- **Playbook 2 (Dynamic IP Block):** `.github/workflows/remediate-block-ip.yml` + `infra/scripts/remediate_block_ip.py`.

#### 6.4.3. Cấu hình triển khai & Sơ đồ luồng thực thi Playbook 1 và Playbook 2

```mermaid
flowchart TB
  Start["Operator kich hoat workflow_dispatch"] --> Choice{"Chon Playbook"}
  Choice -->|"Playbook 1"| Q1["Kiem tra gioi han toi da 1 Pod quarantine"]
  Q1 --> Q2["validate_quarantine_target(): chan teastore-db* & non-ReplicaSet"]
  Q2 --> Q3["Thu thap describe/events/logs/manifest -> .tar.gz + SHA-256"]
  Q3 --> Q4["Upload MinIO raw/forensics/ bang AWS SigV4"]
  Q4 --> Q5["Patch nhan quarantine=true & doi app -> ReplicaSet tao Pod moi"]
  Q5 --> Audit["Ghi audit JSON vao Loki job=soar-audit (90d)"]
  Choice -->|"Playbook 2"| B1["Kiem tra IPv4/CIDR bang stdlib ipaddress"]
  B1 --> B2["Anti-Lockout: chan 172.28.0.0/16, 127/8, 10.42/16, 10.43/16"]
  B2 --> B3["Patch ipBlock.except tren NetworkPolicy/dynamic-ip-blocklist"]
  B3 --> Audit
```

- **Playbook 1:** Giới hạn cứng tối đa `1` Pod bị cô lập đồng thời nhằm tránh bùng nổ RAM tạm thời (`+192–384 MiB` requests / `+512–768 MiB` limits khi ReplicaSet dựng Pod sạch thay thế). Gói bằng chứng số được ký bằng thuật toán **AWS Signature Version 4 (`AWS4-HMAC-SHA256`)** thuần thư viện chuẩn Python khi đẩy lên MinIO `raw/forensics/<incident_id>/`.
- **Playbook 2:** Khóa danh sách `PROTECTED_CIDRS` gồm `172.28.0.0/16`, `127.0.0.0/8`, `10.42.0.0/16`, `10.43.0.0/16` (chặn cả supernet như `0.0.0.0/0` hay `172.28.0.0/15`). Riêng dải kiểm thử cục bộ `LOCAL_E2E_TEST_CIDR = 172.28.200.0/24` chỉ được phép chặn khi người vận hành chủ động đặt biến `ALLOW_LOCAL_E2E_CIDR=1`.

#### 6.4.4. So sánh các phương án phản ứng sự cố

| Tiêu chí | Read-Only Hub Robusta + GHA HITL *(Đã chọn)* | Tự động hóa trực tiếp trong cụm (`cluster-admin`) |
| :--- | :--- | :--- |
| Bán kính ảnh hưởng (Blast Radius) | Nhỏ (`Role/soar-remediator` + rào chắn Python) | Lớn (ảnh hưởng toàn cụm nếu trigger sai) |
| Kiểm soát của con người (HITL) | Bắt buộc qua `workflow_dispatch` thủ công | Không có (nguy cơ dao động liên tục do false positive) |
| Thời gian phản ứng (MTTR) | Chậm hơn (vài chục giây đến vài phút) | Tức thì |
| Chế độ lỗi chính | Phản ứng chậm nếu thiếu người trực; không có nút bấm HTTPS trên `k3d` | Xóa hoặc cô lập nhầm Pod lành / cơ sở dữ liệu |

#### 6.4.5. End-to-End Walkthrough: Từ Request `172.28.200.55` tới Playbook 2 Chặn IP

```mermaid
sequenceDiagram
  participant C as Client (172.28.200.55)
  participant W as teastore-webui (:30088)
  participant E as Edge OTel (aws-k3d)
  participant H as Hub Gateway + Loki Ruler
  participant R as Alertmanager + Robusta (RO)
  participant O as Operator + GHA Runner
  C->>W: HTTP 401/403 burst (Local, no SNAT)
  W->>E: JSON stdout + error span
  E->>H: mTLS 1.3 :4317 (spanmetrics + redaction)
  H->>R: TeaStoreSuspiciousClientIPBurst
  R->>O: Telegram alert + 200 Loki lines
  O->>W: workflow_dispatch -> patch dynamic-ip-blocklist
```

1. **Tiếp nhận không SNAT:** Lưu lượng quét dò từ `172.28.200.55` vào `teastore-webui` qua `NodePort 30088` (`externalTrafficPolicy: Local`), giữ nguyên địa chỉ IP nguồn thực.
2. **Phát sinh tín hiệu:** Tomcat `AccessLogValve` ghi dòng JSON đơn ra `/dev/stdout`; OTel Java Agent đồng thời phát sinh span lỗi.
3. **Xử lý tại Edge (`aws-k3d`):** Collector đọc log qua `filelog` và span qua OTLP, chạy `memory_limiter` -> `resourcedetection` -> `filter` -> `redaction` -> `spanmetrics`, rồi chuyển về Hub qua mTLS 1.3 (`:4317`).
4. **Tổng hợp tại Hub:** Hub Gateway bảo toàn siêu dữ liệu thực nhờ điều kiện `nil`/`""`, chạy `servicegraph` và `tail_sampling` (`errors-policy` giữ `100%` trace `ERROR`), đẩy sang Prometheus, Tempo, Loki và MinIO `raw`.
5. **Phát hiện và Làm giàu:** Loki Local Ruler kích hoạt `TeaStoreSuspiciousClientIPBurst` gửi Alertmanager (`:9093`) -> `loki-bridge` (`job="alertmanager-history"`, `90d`) và Robusta Read-Only (trích 200 dòng log Loki + đồ thị Thanos `15m`) -> thông báo Telegram tới `TELEGRAM_ALLOWED_USER_IDS`.
6. **Phê duyệt HITL và Thực thi:** Người vận hành kích hoạt thủ công `.github/workflows/remediate-block-ip.yml` trên Self-Hosted Runner với scoped kubeconfig. Script kiểm tra Anti-Lockout (`172.28.0.0/16`, ngoại lệ `172.28.200.0/24` khi bật `ALLOW_LOCAL_E2E_CIDR=1`), cập nhật `ipBlock.except` trên `NetworkPolicy/dynamic-ip-blocklist`, và ghi dấu vết vào Loki (`job="soar-audit"`, `90d`).

---

## 7. Known Limitations, Technical Debt & Roadmap

| Hạng mục | Phân loại | Mô tả trung thực và hướng xử lý |
| :--- | :--- | :--- |
| Bộ nhớ tăng tạm khi Playbook 1 quarantine | Rủi ro vận hành | Khi tạo Pod sạch thay thế song song với Pod bị cô lập, các dịch vụ TeaStore stateless tăng tạm `192–384 MiB` requests / `512–768 MiB` limits; đã khóa cứng tối đa `1` Pod quarantine đồng thời. |
| Thiếu nút bấm Telegram `callback_query` | Giới hạn cục bộ | Cụm `k3d` cục bộ không có webhook HTTPS công khai; người vận hành hiện kích hoạt `workflow_dispatch` thủ công trên GitHub Actions. |
| Điểm lỗi đơn tại cụm Hub | Nợ kỹ thuật | MinIO, Prometheus, Loki và Tempo chạy `1` replica để vừa trần `20 GB RAM`; chưa đạt độ sẵn sàng cao (HA) cho production. |
| Ghi kép S3 (`awss3/raw` + `awss3/normalized`) | Nợ kỹ thuật | Hub Gateway đồng thời xuất cả `otlp-raw` lẫn `otlp-normalized` vào bucket `raw`, làm tăng gấp đôi I/O và dung lượng tạm. |
| Khoảng trống `PodOOMKilled` ở Spoke | Khoảng trống đã biết | Cảnh báo `PodOOMKilled` hiện chỉ bao phủ `hub-k3d`/`monitoring` do các Spoke không chạy `kube-state-metrics`. Cần bổ sung nguồn sự kiện Kubernetes `OOMKilled` từ Edge Collector đẩy về Loki. |
| Lưu lượng plaintext nội bộ Hub | Rủi ro được chấp nhận | Giao tiếp `ClusterIP` trong namespace `monitoring` của `hub-k3d` không bật mTLS để tiết kiệm CPU và công sức vận hành chứng chỉ. |
| Terraform Dual-Tier & Playbook 3 (IAM) | `DEFERRED` | Triển khai trên AWS (EC2 `k3s`/EKS + IMDSv2) và Azure (VM `k3s`/AKS) dùng OIDC không khóa tĩnh ở giai đoạn đám mây thực. |
| FinOps & Thực nghiệm Ablation ($n \ge 5$) | `DEFERRED` | Đánh giá định lượng chi phí và hệ số tiết kiệm bộ nhớ của Split-Pipeline sẽ thực hiện trên hạ tầng đám mây thực. |

---

## Appendix A — Metric & Signal Contract

Danh mục **19 chỉ số PromQL** được trích xuất trực tiếp từ 3 Grafana dashboards và `01-paging-alerts.yaml`, kiểm chứng tự động qua `tests/scripts/test_schema_dashboard_mapping.py` (quy ước SemConv `v1.45.0`: Prometheus dùng snake_case như `http_method`/`db_system`; Loki và Tempo giữ dấu chấm như `http.method`/`db.system`):

| Nhóm | Tên Metric |
| :--- | :--- |
| Application / RED | `http_server_active_requests`, `traces_spanmetrics_calls_total`, `traces_spanmetrics_duration_milliseconds_bucket` |
| JVM (TeaStore) | `jvm_memory_limit_bytes`, `jvm_memory_used_bytes` |
| Node / Host | `k8s_node_cpu_utilization`, `k8s_node_memory_available_bytes`, `k8s_node_memory_working_set_bytes`, `system_network_io_bytes_total` |
| Kubernetes / Pod | `kube_pod_container_status_last_terminated_reason`, `kube_pod_container_status_restarts_total`, `kube_pod_status_phase` |
| MySQL | `mysql_commands_total`, `mysql_locks_total` |
| OTel / Thanos / PKI / Alerting | `otelcol_exporter_send_failed_spans_total`, `otelcol_processor_refused_spans_total`, `thanos_shipper_upload_failures_total`, `certmanager_certificate_expiration_timestamp_seconds`, `ALERTS` |

- **Luồng Loki lưu trữ `90d`:** `job="cicd-security"`, `job="alertmanager-history"`, `job="soar-audit"`, `job="cloud-audit"`.
- **Truy vấn TraceQL (Dashboard 02):** `{ duration > 500ms || status = error }`.

---

## Appendix B — Source Code Traceability

| Miền kiến trúc | Đường dẫn thực tế trong repository |
| :--- | :--- |
| Phiên bản & Điều khiển | `infra/versions.yaml`, `Makefile`, `infra/cli.py`, `infra/deploy.py`, `infra/k3d/registries.yaml`, `.sops.yaml`, `.yamllint.yaml` |
| Workload mẫu | `deploy/workloads/teastore/aws-spoke/`, `deploy/workloads/teastore/azure-spoke/` |
| Bảo mật & Chính sách | `deploy/platform/security/cert-manager/values.yaml`, `deploy/platform/security/pki/`, `deploy/policies/kyverno/`, `deploy/policies/network/common/11-allow-core-traffic-networkpolicy.yaml`, `deploy/policies/spokes/`, `.trivyignore.yaml`, `.gitleaksignore` |
| Telemetry & Schema | `deploy/platform/telemetry/otel-collector/edge/`, `deploy/platform/telemetry/otel-collector/gateway/`, `deploy/platform/telemetry/otel-collector/overlays/`, `schemas/`, `telemetry-contracts/` |
| Lưu trữ & Quan sát | `deploy/platform/storage/minio/`, `deploy/platform/observability/prometheus/`, `deploy/platform/observability/thanos/`, `deploy/platform/observability/loki/`, `deploy/platform/observability/tempo/`, `deploy/platform/observability/grafana/` |
| SLO, Alerting & SOAR | `deploy/platform/slo/pyrra/`, `deploy/platform/alerting/alertmanager/`, `deploy/platform/alerting/loki-bridge/`, `deploy/platform/alerting/robusta/`, `infra/scripts/remediate_quarantine.py`, `infra/scripts/remediate_block_ip.py` |
| CI/CD & Tự động hóa | `.github/workflows/ci.yml`, `.github/workflows/cd.yml`, `.github/workflows/remediate.yml`, `.github/workflows/remediate-quarantine.yml`, `.github/workflows/remediate-block-ip.yml`, `infra/scripts/publish_security_reports.py`, `infra/scripts/verify_deploy_metrics.py`, `infra/scripts/generate_command_center_dashboard.py` |
| Kiểm thử | `tests/unit/`, `tests/scripts/`, `tests/e2e/`, `tests/locust/` |

---

## Appendix C — Glossary & Acronyms (Bảng thuật ngữ và từ viết tắt)

| Viết tắt | Từ tiếng Anh đầy đủ | Nghĩa tiếng Việt | Khái niệm và vai trò trong hệ thống |
| :--- | :--- | :--- | :--- |
| **API** | Application Programming Interface | Giao diện lập trình ứng dụng | Cơ chế cho phép các thành phần (như Prometheus, MinIO, Kubernetes) giao tiếp chuẩn hóa với nhau. |
| **CA** | Certificate Authority | Tổ chức cấp phát chứng chỉ | Thực thể tin cậy (`otel-root-ca`) ký các chứng chỉ số dùng trong xác thực mTLS. |
| **CD** | Continuous Delivery | Phân phối liên tục | Quy trình tự động đưa gói đã kiểm chứng lên môi trường Staging và dry-run Production (`cd.yml`). |
| **CEL** | Common Expression Language | Ngôn ngữ biểu thức chung | Ngôn ngữ viết điều kiện trong `ValidatingPolicy` và `PolicyException` của Kyverno. |
| **CI** | Continuous Integration | Tích hợp liên tục | Chuỗi kiểm tra tự động (lint, schema, render, test, bảo mật) mỗi khi có thay đổi mã nguồn (`ci.yml`). |
| **CIDR** | Classless Inter-Domain Routing | Định tuyến liên miền không phân lớp | Cách biểu diễn dải địa chỉ IP (như `172.28.0.0/16`) dùng trong `NetworkPolicy` và Anti-Lockout. |
| **CLI** | Command-Line Interface | Giao diện dòng lệnh | Công cụ điều khiển qua terminal (`infra/cli.py`, Kyverno CLI). |
| **CNCF** | Cloud Native Computing Foundation | Quỹ Điện toán Đám mây Gốc | Tổ chức bảo trợ các dự án chuẩn mở như Kubernetes, Prometheus, OpenTelemetry. |
| **CRD** | Custom Resource Definition | Định nghĩa tài nguyên tùy biến | Cơ chế mở rộng Kubernetes API cho các đối tượng như `ServiceLevelObjective` (Pyrra) hay `PrometheusRule`. |
| **DNS** | Domain Name System | Hệ thống phân giải tên miền | Ánh xạ tên miền nội bộ (`hub-gateway.hub.multicloud.local`) thành địa chỉ IP. |
| **DoS** | Denial of Service | Tấn công từ chối dịch vụ | Hành vi làm cạn kiệt tài nguyên (CPU/RAM/băng thông) khiến dịch vụ ngưng phản hồi. |
| **E2E** | End-to-End | Kiểm thử đầu-cuối | Kiểm thử toàn bộ luồng từ yêu cầu người dùng tới lưu trữ và cảnh báo (`tests/e2e/`). |
| **ECDSA** | Elliptic Curve Digital Signature Algorithm | Thuật toán chữ ký số đường cong Elliptic | Thuật toán mật mã khóa công khai (`P-256`) dùng cho chuỗi chứng chỉ PKI/mTLS. |
| **gRPC** | gRPC Remote Procedure Calls | Giao thức gọi thủ tục từ xa hiệu năng cao | Giao thức nhị phân trên HTTP/2 dùng truyền tải OTLP cổng `:4317`. |
| **HA** | High Availability | Tính sẵn sàng cao | Kiến trúc dự phòng nhiều bản sao giúp dịch vụ không gián đoạn khi một node lỗi. |
| **HITL** | Human-in-the-Loop | Có con người trong vòng lặp phê duyệt | Nguyên tắc bắt buộc người vận hành duyệt trước khi thực thi các playbook thay đổi cụm. |
| **IAM** | Identity and Access Management | Quản lý định danh và quyền truy cập | Hệ thống kiểm soát quyền của người dùng và dịch vụ trên đám mây. |
| **ILM** | Information Lifecycle Management | Quản lý vòng đời dữ liệu | Cơ chế tự động hết hạn hoặc dọn dẹp phiên bản cũ trên MinIO (`--noncurrent-expire-days`). |
| **IMDS** | Instance Metadata Service | Dịch vụ siêu dữ liệu máy ảo | Điểm cuối nội bộ (`169.254.169.254`) trên AWS/Azure cung cấp thông tin định danh đám mây thực. |
| **JSON** | JavaScript Object Notation | Định dạng trao đổi dữ liệu văn bản | Định dạng log truy cập Tomcat, dữ liệu audit Loki và gói báo cáo. |
| **JVM** | Java Virtual Machine | Máy ảo Java | Môi trường thực thi của các vi dịch vụ TeaStore (`-XX:MaxRAMPercentage=65.0`). |
| **k3d / k3s** | k3s in Docker / Lightweight Kubernetes | Cụm Kubernetes gọn nhẹ chạy trong Docker | Hạ tầng mô phỏng 3 cụm đa đám mây cục bộ trên máy trạm WSL2. |
| **MITRE ATT&CK** | Adversarial Tactics, Techniques, and Common Knowledge | Khung tri thức chiến thuật và kỹ thuật tấn công | Chuẩn tham chiếu quốc tế để đánh giá độ bao phủ phòng thủ an ninh mạng. |
| **mTLS** | Mutual Transport Layer Security | Bảo mật tầng vận chuyển xác thực hai chiều | Xác thực cả client lẫn server bằng chứng chỉ X.509 trên kênh OTLP `:4317`/`:4318`. |
| **MTTR** | Mean Time To Recovery | Thời gian trung bình để khôi phục | Chỉ số đo tốc độ phát hiện, khoanh vùng và khôi phục dịch vụ sau sự cố. |
| **OIDC** | OpenID Connect | Giao thức xác thực danh tính mở | Cơ chế cấp mã định danh ngắn hạn cho GitHub Actions ký Cosign không cần khóa tĩnh. |
| **OOMKilled** | Out-Of-Memory Killed | Bị kết thúc do tràn bộ nhớ | Trạng thái nhân Linux dừng container khi vượt ngưỡng RAM `limits`. |
| **OPA** | Open Policy Agent | Bộ máy thực thi chính sách mã nguồn mở | Dùng ngôn ngữ Rego để kiểm tra quy tắc schema đo xa trong CI. |
| **OTel** | OpenTelemetry | Khung quan sát chuẩn mở | Bộ đặc tả và collector hợp nhất việc thu thập metrics, logs và traces. |
| **OTLP** | OpenTelemetry Protocol | Giao thức truyền tải OpenTelemetry | Giao thức chuẩn trao đổi dữ liệu đo xa qua gRPC (`:4317`) hoặc HTTP (`:4318`). |
| **OTTL** | OpenTelemetry Transformation Language | Ngôn ngữ biến đổi OpenTelemetry | Ngôn ngữ viết điều kiện chuẩn hóa thuộc tính trong `transform/normalize_cloud`. |
| **PKI** | Public Key Infrastructure | Hạ tầng khóa công khai | Hệ thống phát hành, xoay vòng và thu hồi chứng chỉ số (`cert-manager`). |
| **PVC** | Persistent Volume Claim | Yêu cầu cấp phát ổ đĩa bền vững | Tài nguyên Kubernetes giúp dữ liệu MinIO, Loki, Tempo, Grafana không mất khi restart pod. |
| **RBAC** | Role-Based Access Control | Kiểm soát truy cập dựa trên vai trò | Cơ chế giới hạn quyền hạn API Kubernetes (ví dụ `Role/soar-remediator`). |
| **RCA** | Root Cause Analysis | Phân tích nguyên nhân gốc | Quá trình tương quan metrics/logs/traces để tìm đúng nguồn phát sinh sự cố. |
| **RED** | Rate, Errors, Duration | Tốc độ, Lỗi, Độ trễ | Ba chỉ số cốt lõi đánh giá sức khỏe dịch vụ vi dịch vụ từ `spanmetrics`. |
| **S3** | Simple Storage Service | Dịch vụ lưu trữ đối tượng chuẩn Amazon | Giao diện API chuẩn mà MinIO, Thanos, Loki và Tempo sử dụng. |
| **SARIF** | Static Analysis Results Interchange Format | Định dạng chuẩn trao đổi kết quả phân tích tĩnh | Định dạng JSON (`v2.1.0`) xuất từ Gitleaks, Bandit, Trivy để lưu vào Loki và vẽ bảng 03. |
| **SAST** | Static Application Security Testing | Kiểm thử bảo mật ứng dụng tĩnh | Phân tích mã nguồn không cần chạy ứng dụng (`bandit`). |
| **SemConv** | Semantic Conventions | Quy ước ngữ nghĩa đo xa | Chuẩn đặt tên thuộc tính thống nhất (`v1.45.0`) giúp tương quan dữ liệu đa đám mây. |
| **SHA-256** | Secure Hash Algorithm 256-bit | Thuật toán băm an toàn 256-bit | Ghim bất biến container image (`@sha256:...`) và kiểm chứng toàn vẹn gói forensics/bundle. |
| **SigV4** | AWS Signature Version 4 | Chữ ký xác thực chuẩn AWS v4 | Thuật toán ký HTTP (`AWS4-HMAC-SHA256`) dùng tải gói forensics lên MinIO. |
| **SLO** | Service Level Objective | Mục tiêu mức độ dịch vụ | Chỉ tiêu định lượng độ tin cậy (ví dụ `99.5%` availability trong `28d`) quản trị qua Pyrra. |
| **SNAT** | Source Network Address Translation | Dịch địa chỉ mạng nguồn | Cơ chế ghi đè IP nguồn gây mất dấu `client_ip` nếu không đặt `externalTrafficPolicy: Local`. |
| **SOAR** | Security Orchestration, Automation, and Response | Điều phối, tự động hóa và phản ứng an ninh | Khung phản ứng sự cố tự động có kiểm soát (Playbooks 0/1/2). |
| **SOPS** | Secrets OPerationS | Công cụ quản lý tệp bí mật mã hóa | Mã hóa `.env.enc` trong Git và giải mã trực tiếp trong RAM khi triển khai. |
| **SPOF** | Single Point of Failure | Điểm lỗi đơn | Thành phần chạy một bản sao mà khi hỏng sẽ làm gián đoạn chức năng liên quan. |
| **SRE** | Site Reliability Engineering | Kỹ thuật độ tin cậy hệ thống | Trường phái vận hành dựa trên đo lường SLO, ngân sách lỗi và tự động hóa. |
| **SSA** | Server-Side Apply | Áp cấu hình phía máy chủ | Chế độ `kubectl apply --server-side` giúp quản lý quyền sở hữu trường YAML an toàn hơn. |
| **TLS** | Transport Layer Security | Bảo mật tầng vận chuyển | Giao thức mã hóa kết nối mạng (phiên bản `1.3`). |
| **TSDB** | Time-Series Database | Cơ sở dữ liệu chuỗi thời gian | Cấu trúc lưu trữ tối ưu cho metrics (Prometheus) và chỉ mục log (Loki `TSDB v13`). |
| **UID** | User Identifier | Định danh người dùng | Mã số người dùng Linux trong container (`runAsUser: 10001`, MySQL `999`). |
| **WAL** | Write-Ahead Log | Nhật ký ghi trước | Cơ chế ghi tạm dữ liệu để bảo đảm độ bền khi tiến trình bị dừng đột ngột. |
| **WAN** | Wide Area Network | Mạng diện rộng | Kết nối xuyên vùng/xuyên đám mây giữa các cụm Spoke và Hub. |
| **WSL2** | Windows Subsystem for Linux 2 | Phân hệ Linux 2 trên Windows | Môi trường máy ảo hóa chạy Docker và các cụm `k3d` cục bộ. |
| **YAML** | YAML Ain't Markup Language | Ngôn ngữ đánh dấu dữ liệu dạng văn bản | Định dạng khai báo chính cho Helm, Kustomize, Kubernetes và GitHub Actions. |
