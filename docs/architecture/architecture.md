# Tài liệu Kiến trúc Hệ thống Multi-Cloud Kubernetes Observability & GitOps-Style Platform

Tài liệu này mô tả toàn diện kiến trúc kỹ thuật của nền tảng **Multi-Cloud Kubernetes Observability & GitOps-Style Platform** — một nguyên mẫu nghiên cứu (research prototype) mô phỏng hạ tầng đa đám mây gồm 2 cụm Spoke (`aws-k3d` và `azure-k3d`) kết nối về cụm trung tâm (`hub-k3d`) trên một máy trạm duy nhất với ngân sách tài nguyên giới hạn **20 GB RAM**.

Mọi giải thích trong tài liệu được trình bày theo hướng tiếp cận từ gốc rễ: giải thích khái niệm nền tảng của từng công cụ (Kubernetes, Helm, Kustomize, OpenTelemetry, SLOs), lý do lựa chọn trong bối cảnh bài toán, cơ chế vận hành chi tiết và đường dẫn trỏ trực tiếp tới từng tệp cấu hình thực tế trong mã nguồn.

---

## Mục lục

1. [Tổng quan Hệ thống & Mục tiêu Kiến trúc](#1-tổng-quan-hệ-thống--mục-tiêu-kiến-trúc-system-architecture-overview)
2. [Nền tảng Cấu trúc Repository & Công cụ Triển khai (Dành cho người mới)](#2-nền-tảng-cấu-trúc-repository--công-cụ-triển-khai-dành-cho-người-mới)
3. [Domain 1: Hạ tầng Multi-Cluster, CLI & Mô phỏng mạng WAN (`infra/`)](#3-domain-1-hạ-tầng-multi-cluster-cli--mô-phỏng-mạng-wan-infra)
4. [Domain 2: Bảo mật Zero-Trust, PKI, Quản lý Secrets & Policy-as-Code](#4-domain-2-bảo-mật-zero-trust-pki-quản-lý-secrets--policy-as-code)
5. [Domain 3: Đường ống Telemetry (OpenTelemetry) & Lưu trữ Đối tượng (MinIO)](#5-domain-3-đường-ống-telemetry-opentelemetry--lưu-trữ-đối-tượng-minio)
6. [Domain 4: Quản trị Telemetry Schema (`schemas/`) & OTel Weaver](#6-domain-4-quản-trị-telemetry-schema-schemas--otel-weaver)
7. [Domain 5: Hệ sinh thái Observability (Metrics, Logs, Traces & Visualization)](#7-domain-5-hệ-sinh-thái-observability-metrics-logs-traces--visualization)
8. [Domain 6: Hệ thống Rules, Pyrra SLOs, Alertmanager & Robusta ChatOps](#8-domain-6-hệ-thống-rules-pyrra-slos-alertmanager--robusta-chatops)
9. [Domain 7: Workload Benchmark (TeaStore), Load Generation (Locust) & Chaos Engineering](#9-domain-7-workload-benchmark-teastore-load-generation-locust--chaos-engineering)
10. [Domain 8: CI/CD & Offline Validation Gates (`Makefile`, `.github/workflows/`)](#10-domain-8-cicd--offline-validation-gates-makefile-githubworkflows)
11. [Bảng Tổng hợp Công nghệ, Phiên bản & Chiến lược Ngân sách 20 GB RAM](#11-bảng-tổng-hợp-công-nghệ-phiên-bản--chiến-lược-ngân-sách-20-gb-ram)
12. [Hành trình End-to-End của một Sự cố & Danh mục Sơ đồ Chuyên sâu](#12-hành-trình-end-to-end-của-một-sự-cố--danh-mục-sơ-đồ-chuyên-sâu)

---

## 1. Tổng quan Hệ thống & Mục tiêu Kiến trúc (System Architecture Overview)

### 1.1. Bối cảnh & 4 Thách thức cốt lõi của Giám sát Đa Đám mây

Khi một hệ thống ứng dụng phân tán được triển khai trải dài trên nhiều nhà cung cấp đám mây (ví dụ: tầng giao diện và nghiệp vụ đặt tại AWS, tầng lưu trữ dữ liệu đặt tại Azure), việc giám sát (Observability) trở nên phức tạp hơn rất nhiều so với một cụm đơn lẻ:

1. **Phân mảnh dữ liệu quan sát (Telemetry Silos):** Các chỉ số hiệu năng (**Metrics**), nhật ký hoạt động (**Logs**) và dấu vết thực thi (**Distributed Traces**) bị tách rời ở từng đám mây. Khi một yêu cầu của người dùng đi từ WebUI trên AWS sang cơ sở dữ liệu MySQL trên Azure bị chậm, kỹ sư không thể ghép nối nguyên nhân nếu không có định danh truy vết xuyên cụm (cross-cluster trace context).
2. **Chi phí băng thông WAN & Nhiễu dữ liệu:** Nếu đẩy toàn bộ 100% dữ liệu thô (kể cả hàng triệu request kiểm tra sức khỏe `/isready` hay các giao dịch thành công bình thường) qua mạng WAN về trung tâm, hệ thống sẽ lãng phí băng thông, tăng độ trễ và làm phình to chi phí lưu trữ.
3. **Bảo mật truyền tải & Quản trị chính sách (Zero-Trust & Policy-as-Code):** Lưu lượng telemetry đi qua mạng liên cụm phải được mã hóa và xác thực hai chiều (**mTLS**). Mật khẩu, khóa API không được phép xuất hiện dưới dạng văn bản thuần (plaintext) trong kho mã nguồn Git, và mọi container chạy trong cụm phải tuân thủ các tiêu chuẩn bảo mật (không chạy quyền `root`, phải giới hạn RAM/CPU).
4. **Ràng buộc phần cứng nghiêm ngặt (20 GB RAM):** Toàn bộ 3 cụm Kubernetes cùng hệ sinh thái lưu trữ (MinIO, Thanos, Loki, Tempo), bảng điều khiển (Grafana), cảnh báo thông minh (Pyrra, Alertmanager, Robusta) và ứng dụng mẫu (TeaStore + MySQL) phải vận hành đồng thời và ổn định trên một máy trạm có tổng dung lượng RAM 20 GB.

### 1.2. Mô hình Hub-and-Spoke & Kiến trúc Edge-Filtered Ingestion

Để giải quyết đồng thời cả 4 thách thức trên, hệ thống được thiết kế theo mô hình **Hub-and-Spoke** kết hợp cơ chế **Edge-Filtered Ingestion & Centralized Processing** (lọc dữ liệu ngay tại biên, xử lý và lưu trữ tập trung tại trung tâm):

![System Architecture Overview](../diagrams/00_SystemArchitecture.png)
*Hình 1: Kiến trúc tổng thể Hệ thống Multi-Cloud Observability (Hub-and-Spoke).*

Luồng vận hành tổng thể của toàn bộ kiến trúc được chia thành 2 tầng rõ rệt:

* **Tầng Spoke / Edge (Tại `aws-k3d` và `azure-k3d`):**
  * Các microservice Java của ứng dụng benchmark **TeaStore** được tự động gắn **OpenTelemetry Java Agent** thông qua `initContainer` để sinh ra Metrics, Logs và Traces mà không cần sửa đổi mã nguồn ứng dụng.
  * Mỗi Spoke vận hành một **OpenTelemetry Edge Collector** đóng vai trò bộ lọc thông minh tại biên: loại bỏ các request nhiễu (`/isready`, `/finished`, `/status`), thực hiện lấy mẫu dựa trên phần đuôi (*tail-based sampling*) để giữ lại **100% các trace bị lỗi hoặc có độ trễ cao ($\ge 1500\text{ ms}$)**, và chỉ lấy mẫu **20%** các trace thành công bình thường.
  * Dữ liệu sau khi tinh gọn được nén `gzip` và truyền qua giao thức **OTLP/gRPC** bọc trong **mTLS 1.3** xuyên qua mạng WAN mô phỏng (`tc netem`) về cụm trung tâm tại địa chỉ `hub-gateway.hub.multicloud.local:4317`.
* **Tầng Hub / Control & Observability Center (Tại `hub-k3d`):**
  * **OTel Hub Gateway** xác thực chứng chỉ client của từng Spoke, chuẩn hóa toàn bộ thuộc tính về chuẩn **OTel Semantic Conventions v1.45.0**, tính toán trước các chỉ số đồ thị dịch vụ (`servicegraph`) và chỉ số RED (`spanmetrics`), sau đó phân luồng xuất về **Grafana Tempo** (Traces), **Grafana Loki** (Logs) và mở cổng `:8889` cho **Prometheus** thu thập (Metrics).
  * **MinIO S3 Storage** đóng vai trò kho lưu trữ đối tượng (Object Storage) dùng chung cho cả Prometheus/Thanos, Loki và Tempo.
  * **Pyrra** tự động biên dịch các cam kết chất lượng dịch vụ (SLO) thành luật tính toán và cảnh báo; **Alertmanager** gom nhóm và triệt tiêu cảnh báo dây chuyền; **Robusta** làm giàu sự cố bằng biểu đồ PNG truy vấn từ Thanos và gửi thông báo trực quan về **Telegram ChatOps**, đồng thời hỗ trợ kích hoạt quy trình tự động mở Pull Request sửa lỗi (`auto-remediate.yml`).

### 1.3. Phân vai 3 Cụm Kubernetes & Cổng truy cập cục bộ

| Cụm (Cluster) | Vai trò mô phỏng | Region / Cloud | Namespaces chính | Thành phần cốt lõi |
| :--- | :--- | :--- | :--- | :--- |
| **`hub-k3d`** | Control Plane & Central Observability Hub | `local-datacenter` | `cert-manager`, `kube-system`, `storage`, `monitoring` | `cert-manager`, `Sealed Secrets`, `MinIO`, `OTel Hub Gateway`, `Prometheus`, `Thanos`, `Loki`, `Tempo`, `Grafana`, `Pyrra`, `Alertmanager`, `Robusta` |
| **`aws-k3d`** | Spoke Workload (Frontend & Core Services) | `us-east-1` (`aws`) | `monitoring`, `teastore` | `OTel Edge Collector`, `teastore-webui`, `teastore-auth`, `teastore-image`, `teastore-recommender`, `teastore-registry` (`:30080`), WAN `tc/netem` |
| **`azure-k3d`** | Spoke Workload (Data Tier & Database) | `southeastasia` (`azure`) | `kube-system`, `monitoring`, `teastore` | `Sealed Secrets`, `OTel Edge Collector` (+ MySQL receiver), `teastore-persistence` (`:31111`), `teastore-db` (MySQL), WAN `tc/netem` |

Khi triển khai hoàn tất, các giao diện người dùng (LoadBalancer UIs) được ánh xạ trực tiếp ra máy host để kỹ sư vận hành và kiểm thử truy cập ngay:

* **Grafana:** `http://localhost:3000`
* **TeaStore WebUI:** `http://localhost:8080/tools.descartes.teastore.webui/`
* **MinIO Console:** `http://localhost:9001`
* **Thanos Query:** `http://localhost:9090`
* **Pyrra SLOs UI:** `http://localhost:9099`

---

## 2. Nền tảng Cấu trúc Repository & Công cụ Triển khai 

Phần này giải thích cách mã nguồn được tổ chức và lý do dự án sử dụng kết hợp **Helm**, **Kustomize** cùng quy trình triển khai **Push-based** thay vì các công cụ nặng nề khác.

### 2.1. Cấu trúc thư mục Repository & Nguyên tắc thiết kế

Kho mã nguồn được tổ chức theo cấu trúc sẵn sàng cho GitOps và tuân thủ nguyên tắc **Single Responsibility Principle (SRP)** — mỗi tệp YAML chỉ định nghĩa một tài nguyên Kubernetes duy nhất (ví dụ tách riêng Deployment, Service, ConfigMap, RBAC, ServiceMonitor thành các tệp đánh số thứ tự `00-`, `01-`, `02-`...):

* [`infra/`](../../infra/README.md): Chứa Python Platform CLI ([`cli.py`](../../infra/cli.py)) và các script tự động hóa ([`deploy.sh`](../../infra/scripts/deploy.sh), [`ci_helpers.py`](../../infra/scripts/ci_helpers.py), [`clean_images.sh`](../../infra/scripts/clean_images.sh)) để dựng cụm `k3d`, đồng bộ DNS, giả lập mạng WAN, đồng bộ chứng chỉ mTLS và mã hóa secrets.
* [`deploy/platform/`](../../deploy/platform/): Chứa toàn bộ cấu hình của các dịch vụ hạ tầng dùng chung, phân chia rạch ròi theo 6 nhóm chức năng:
  * `security/`: PKI (`cert-manager`), `sealed-secrets`, cấu hình `kyverno`.
  * `storage/`: Kho lưu trữ đối tượng `minio` và Job khởi tạo buckets.
  * `telemetry/`: Bộ thu thập `otel-collector` tách riêng cho `edge/` (Spokes) và `gateway/` (Hub).
  * `observability/`: `prometheus/` (kèm 8 tệp alert rules), `thanos/`, `loki/`, `tempo/`, `grafana/` (kèm datasources và 8 dashboards).
  * `slo/`: `pyrra/` và định nghĩa `teastore-slos.yaml`.
  * `alerting/`: `alertmanager/` và `robusta/`.
* [`deploy/workloads/`](../../deploy/workloads/): Chứa manifest triển khai ứng dụng benchmark **TeaStore** chia theo từng Spoke (`aws-spoke/`, `azure-spoke/`) và kịch bản sinh tải `loadgen/locustfile.py`.
* [`deploy/policies/`](../../deploy/policies/): Chứa chính sách bảo mật dạng mã (`kyverno/`) và quy tắc tường lửa nội bộ (`network/common/`, `network/hub/`).
* [`deploy/clusters/`](../../deploy/clusters/): Chứa điểm vào cấu hình riêng của từng cụm (`hub/`, `aws/`, `azure/`), nơi chứa các `SealedSecret` đã mã hóa và các bản vá (patches) đặc thù theo từng đám mây.
* [`tests/`](../../tests/README.md): Chứa bộ kiểm thử tự động `pytest` (kiểm tra manifest, CLI, schema), bộ kiểm thử Chaos Engineering (`tests/chaos/`) và bộ sinh tải Locust (`tests/locust/`).
* [`.github/workflows/`](../../.github/workflows/): Chứa các pipeline CI/CD ([`ci.yml`](../../.github/workflows/ci.yml), [`deploy-local.yml`](../../.github/workflows/deploy-local.yml), [`auto-remediate.yml`](../../.github/workflows/auto-remediate.yml), [`scorecard.yml`](../../.github/workflows/scorecard.yml)).

### 2.2. Helm là gì & Tại sao sử dụng?

* **Tổng quan:** Trong Kubernetes, để chạy một hệ thống như Prometheus hay Grafana, bạn không chỉ tạo 1 container mà cần hàng loạt tài nguyên đi kèm: Deployment, StatefulSet, Service, ConfigMap, Secret, ServiceAccount, ClusterRole, ClusterRoleBinding, CustomResourceDefinition (CRD)... Việc tự viết và bảo trì thủ công hàng trăm dòng YAML cho mỗi công cụ là bất khả thi. **Helm** đóng vai trò như trình quản lý gói (`apt` trên Linux hay `npm` trong JavaScript) dành cho Kubernetes. Một gói phần mềm được gọi là **Helm Chart**, bên trong chứa sẵn các khuôn mẫu (templates) YAML. Người dùng chỉ cần cung cấp một tệp cấu hình ngắn gọn là **`values.yaml`** để bật/tắt tính năng, chỉnh phiên bản image hoặc giới hạn RAM.
* **Cách áp dụng trong dự án:**
  * Dự án sử dụng **11 Helm charts** từ cộng đồng (được liệt kê chi tiết ở Mục 10), tất cả đều được ghim phiên bản chính xác và tải sẵn về thư mục `.cache/charts/` dạng tệp nén `.tgz` thông qua lệnh `make cache-charts` trong [`Makefile`](../../Makefile).
  * Việc cache sẵn `.tgz` giúp quá trình cài đặt (`make deploy`) và kiểm định CI (`helm-validation`) chạy hoàn toàn nhất quán, không bị lỗi do repo bên ngoài thay đổi hoặc mất kết nối mạng đột ngột.
  * Mỗi công cụ có một tệp `values.yaml` riêng đặt tại `deploy/platform/<nhóm>/<công_cụ>/values.yaml`:
    1. **`cert-manager`** (`v1.21.3`): [`deploy/platform/security/cert-manager/values.yaml`](../../deploy/platform/security/cert-manager/values.yaml) — cấp phát chứng chỉ mTLS tự động.
    2. **`sealed-secrets`** (`2.22.0`): [`deploy/platform/security/sealed-secrets/values.yaml`](../../deploy/platform/security/sealed-secrets/values.yaml) — giải mã `SealedSecret` trong cụm.
    3. **`kyverno`** (`3.10.0`): [`deploy/platform/security/kyverno/values.yaml`](../../deploy/platform/security/kyverno/values.yaml) — giữ cấu hình đồng bộ cho kiểm định shift-left.
    4. **`kube-prometheus-stack`** (`94.4.1`): [`deploy/platform/observability/prometheus/values.yaml`](../../deploy/platform/observability/prometheus/values.yaml) — cài Prometheus, Prometheus Operator, `kube-state-metrics` và `node-exporter`.
    5. **`thanos`** (`17.3.1`): [`deploy/platform/observability/thanos/values.yaml`](../../deploy/platform/observability/thanos/values.yaml) — cài Thanos Query, Store Gateway và Compactor.
    6. **`loki`** (`7.7.0`): [`deploy/platform/observability/loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml) — hệ thống lưu trữ và truy vấn logs.
    7. **`tempo`** (`1.24.4`): [`deploy/platform/observability/tempo/values.yaml`](../../deploy/platform/observability/tempo/values.yaml) — hệ thống lưu trữ và truy vấn distributed traces.
    8. **`grafana`** (`10.5.15`): [`deploy/platform/observability/grafana/values.yaml`](../../deploy/platform/observability/grafana/values.yaml) — giao diện trực quan hóa dữ liệu hợp nhất.
    9. **`pyrra`** (`1.16.1`): [`deploy/platform/slo/pyrra/values.yaml`](../../deploy/platform/slo/pyrra/values.yaml) — bộ biên dịch SLO-as-Code.
    10. **`alertmanager`** (`2.5.3`): [`deploy/platform/alerting/alertmanager/values.yaml`](../../deploy/platform/alerting/alertmanager/values.yaml) — bộ định tuyến, gom nhóm và triệt tiêu cảnh báo.
    11. **`robusta`** (`0.53.0`): [`deploy/platform/alerting/robusta/values.yaml`](../../deploy/platform/alerting/robusta/values.yaml) — bộ máy làm giàu sự cố và gửi thông báo Telegram ChatOps.

### 2.3. Kustomize là gì & Tại sao kết hợp với Helm?

* **Tổng quan:** Giả sử bạn có một bộ tệp YAML chuẩn cho OTel Edge Collector, nhưng khi triển khai lên AWS bạn cần gắn nhãn `cloud.provider=aws`, còn khi triển khai lên Azure bạn cần gắn nhãn `cloud.provider=azure` **và** bật thêm bộ thu thập dữ liệu MySQL. Nếu bạn sao chép bộ YAML đó thành 2 thư mục riêng, mỗi lần sửa một thông số chung bạn phải sửa ở cả 2 nơi. **Kustomize** giải quyết vấn đề này bằng mô hình **Base & Overlay (Lớp nền & Lớp phủ)**: bạn chỉ giữ 1 bộ YAML gốc (**Base**) và viết các tệp vá nhỏ (**Patches / Overlays**) trong tệp `kustomization.yaml` để ghi đè phần khác biệt cho từng môi trường.
* **Cách áp dụng trong dự án:**
  * Kustomize được tích hợp sẵn trong `kubectl` (`kubectl apply -k <thư_mục>`).
  * Dự án có tổng cộng **17 Kustomize targets** bao phủ OTel Collector, MinIO, PKI, Grafana Dashboards/Datasources, Prometheus Rules, Pyrra SLOs, NetworkPolicies, Kyverno Policies, TeaStore Workloads và Cluster Overlays.
  * *Ví dụ điển hình:* Bộ manifest gốc của Edge Collector nằm tại [`deploy/platform/telemetry/otel-collector/edge/kustomization.yaml`](../../deploy/platform/telemetry/otel-collector/edge/kustomization.yaml).
    * Khi triển khai cho AWS, [`deploy/clusters/aws/kustomization.yaml`](../../deploy/clusters/aws/kustomization.yaml) kế thừa base đó và áp dụng bản vá [`patch-cluster-identity.yaml`](../../deploy/clusters/aws/patches/patch-cluster-identity.yaml) để định danh cụm là `aws-k3d`.
    * Khi triển khai cho Azure, [`deploy/clusters/azure/kustomization.yaml`](../../deploy/clusters/azure/kustomization.yaml) vừa định danh `azure-k3d` qua [`patch-cluster-identity.yaml`](../../deploy/clusters/azure/patches/patch-cluster-identity.yaml), vừa chèn thêm [`01-configmap-mysql-receiver.yaml`](../../deploy/clusters/azure/patches/01-configmap-mysql-receiver.yaml) để kích hoạt thu thập metrics từ MySQL, đồng thời nạp thêm [`azure/sealed-secrets.yaml`](../../deploy/clusters/azure/sealed-secrets.yaml) chứa mật khẩu kết nối database.

### 2.4. Triển khai Push-based trực tiếp (`deploy.sh`) thay vì Argo CD

Trong thực tế sản xuất, các hệ thống lớn thường cài **Argo CD** lên cụm trung tâm để tự động kéo manifest từ Git về đồng bộ (Pull-based GitOps). Tuy nhiên, trong phạm vi đồ án này:

* Mã nguồn vẫn giữ nguyên cấu trúc chuẩn GitOps, nhưng việc triển khai thực tế được thực hiện theo cơ chế **Push-based trực tiếp** thông qua script [`deploy.sh`](../../infra/scripts/deploy.sh) (gọi qua lệnh `make deploy`) hoặc tự động hóa qua GitHub Actions Self-Hosted Runner tại [`deploy-local.yml`](../../.github/workflows/deploy-local.yml).
* **Hai lý do kỹ thuật cốt lõi:**
  1. **Bảo toàn ngân sách 20 GB RAM:** Bộ controller của Argo CD (Application Controller, Repo Server, Redis, Server) tiêu tốn khoảng 1–1.5 GB RAM liên tục. Loại bỏ Argo CD tại runtime giúp nhường toàn bộ phần RAM quý giá này cho hệ thống Observability và ứng dụng TeaStore.
  2. **Kiểm soát chặt chẽ thứ tự phụ thuộc (4 bước tuần tự):** Hệ thống có nhiều mắt xích phụ thuộc lẫn nhau (ví dụ: không có `cert-manager` thì không có chứng chỉ mTLS cho OTel; không có MinIO buckets thì Thanos/Loki/Tempo sẽ lỗi khi khởi động). Script [`deploy.sh`](../../infra/scripts/deploy.sh) ép buộc thực thi theo đúng **4 bước tuần tự** và chờ từng bước `Ready` trước khi sang bước tiếp theo:
     * **Step 1/4 — Hub Core, PKI & SealedSecrets (`hub-k3d`):**
       * Kiểm tra kết nối tới cả 3 cụm và xác nhận đủ 10 Helm charts cần thiết trong `.cache/charts/`.
       * Cài đặt `cert-manager` (`v1.21.3`) và `sealed-secrets` (`2.22.0`) lên Hub.
       * Tạo namespace `storage` và `monitoring`; đợi `cert-manager-webhook` sẵn sàng rồi áp dụng Root CA và 3 Certificates PKI.
       * Chạy `infra.cli sync-certs` để trích xuất chứng chỉ client và đồng bộ sang 2 Spoke.
       * Áp dụng `deploy/clusters/hub` và chờ toàn bộ 6 Hub Secrets (`grafana-admin-creds`, `loki-s3-creds`, `tempo-s3-creds`, `thanos-s3-creds`, `robusta-secrets`, `minio-creds`) được giải mã thành công (có hỗ trợ `AUTO_RESEAL=true`).
     * **Step 2/4 — Hub Storage & Observability (`hub-k3d`):**
       * Triển khai MinIO StatefulSet và chạy Job `minio-init-buckets` để tạo sẵn 4 buckets (`thanos`, `loki`, `tempo`, `raw`).
       * Lần lượt cài đặt 8 Helm charts quan sát và cảnh báo: `kube-prometheus-stack`, `thanos`, `loki`, `tempo`, `grafana`, `pyrra`, `alertmanager`, `robusta`.
     * **Step 3/4 — Hub Telemetry Gateway, Configs & NetworkPolicies (`hub-k3d`):**
       * Áp dụng Kustomize cho OTel Hub Gateway, Grafana Datasources, 8 Grafana Dashboards, 8 tệp Prometheus Rules và Pyrra SLOs.
       * Áp dụng các `NetworkPolicy` cho namespace `monitoring` và `storage` trên Hub.
       * Khởi động lại `deployment/otel-collector-hub` để nạp cấu hình mới nhất và chờ trạng thái `Ready`.
     * **Step 4/4 — Spoke Clusters (`aws-k3d` & `azure-k3d`):**
       * Tạo namespace `teastore` trên cả 2 Spoke; cài `sealed-secrets` lên `azure-k3d`.
       * Áp dụng `deploy/clusters/aws` và `deploy/clusters/azure` (chờ giải mã `teastore-mysql-secret` trong `teastore` và `monitoring`).
       * Khởi động lại `deployment/otel-collector-spoke` trên cả 2 Spoke để gắn chứng chỉ mTLS mới nhất.
       * Áp dụng bộ `NetworkPolicy` Zero-Trust (`deploy/policies/network/common`) cho cả 2 Spoke.
       * Triển khai TeaStore Data Tier (MySQL StatefulSet + Persistence) trên `azure-k3d` trước, rồi mới triển khai Frontend & Core Tier (`registry`, `auth`, `image`, `recommender`, `webui`) trên `aws-k3d`.

![Helm, Kustomize Overlays & 4-Step Push-Based Delivery](../diagrams/02_Helm_Kustomize_Delivery.png)
*Hình 2: Mô hình kết hợp Helm, Kustomize Overlays và quy trình Push-based 4 bước qua `deploy.sh`.*

---

## 3. Domain 1: Hạ tầng Multi-Cluster, CLI & Mô phỏng mạng WAN (`infra/`)

### 3.1. Công nghệ ảo hóa cụm: `k3s` & `k3d` trên Docker Bridge

* **`k3s` (`v1.37.2-k3s1`):** Là một bản phân phối Kubernetes chuẩn mực nhưng được biên dịch gọn nhẹ thành một tệp nhị phân duy nhất bởi Rancher, giúp giảm mạnh lượng RAM tiêu thụ của Control Plane so với Kubernetes truyền thống (`kubeadm`).
* **`k3d` (`v5.6.0`):** Là công cụ tạo và quản lý các cụm `k3s` chạy **bên trong Docker container**. Nhờ `k3d`, một máy tính Linux/WSL2 duy nhất có thể vận hành 3 cụm Kubernetes hoàn toàn tách biệt (`hub-k3d`, `aws-k3d`, `azure-k3d`) với API server, etcd/sqlite và mạng nội bộ riêng.
* **Mạng Docker Bridge (`mc-monitoring-net`):** Cả 3 cụm `k3d` được gắn vào chung một mạng Docker bridge cô lập có dải địa chỉ `172.28.0.0/16`. Nhờ nằm chung bridge này, lưu lượng giữa các cụm có thể đi qua IP của các node hoặc LoadBalancer (`k3d-*-serverlb`) mà không cần phơi bày ra mạng vật lý bên ngoài.

### 3.2. Điều phối tập trung qua Python Platform CLI (`infra/cli.py`) & `Makefile`

Toàn bộ thao tác hạ tầng được chuẩn hóa thành mã nguồn Python trong [`infra/cli.py`](../../infra/cli.py) và gọi thông qua các lệnh ngắn gọn trong [`Makefile`](../../Makefile):

* **`make setup`:** Chuẩn bị môi trường trước khi tạo cụm — tạo `.env` từ `.env.example`, chạy `pull-images` để kéo sẵn toàn bộ Docker images đã ghim phiên bản về máy host, chạy `cache-charts` để tải 11 Helm charts vào `.cache/charts/`, và tải gói **OpenTelemetry Semantic Conventions v1.45.0** vào `.cache/semconv/`.
* **`make infra`:** Thực thi chuỗi lệnh `infra.cli up` (dựng 3 cụm `k3d` trên `172.28.0.0/16`), `infra.cli sync-hosts` (đồng bộ DNS liên cụm), `infra.cli wan` (tiêm suy hao mạng WAN), và `make preload-images` (nạp trực tiếp toàn bộ image từ Docker host vào bên trong cả 3 cụm `k3d` để Pod khởi động tức thì mà không cần kéo lại từ Internet).
* **`make deploy`:** Gọi `bash infra/scripts/deploy.sh` thực hiện quy trình triển khai 4 bước.
* **`make sync-certs`:** Gọi `infra.cli sync-certs` để trích xuất Secret chứng chỉ mTLS từ Hub và đẩy sang 2 Spoke.
* **`make seal-secrets`:** Gọi `infra.cli seal-secrets` để giải mã `.env.enc` trong bộ nhớ RAM và tạo ra các tệp `SealedSecret` cho Hub và Azure.
* **`make validate`:** Chạy toàn bộ các bước kiểm định offline (YAML lint, kiểm tra secrets, Trivy, Zizmor, Pytest, OTel Weaver, Kustomize + Kubeconform, Kyverno CLI, `promtool`, `amtool` và 11 Helm charts) tương ứng với CI.
* **`make status`:** Kiểm tra nhanh trạng thái Nodes, Pods, Services và xác nhận thông số suy hao `tc netem` đang hoạt động trên cả 3 cụm.

### 3.3. Đồng bộ CoreDNS (`sync-hosts`) & Mô phỏng suy hao WAN (`tc netem`)

* **Đồng bộ tên miền nội bộ (`sync-hosts`):** Mỗi cụm Kubernetes dùng **CoreDNS** để phân giải tên miền nội bộ, nhưng mặc định cụm `aws-k3d` không biết địa chỉ của cụm `hub-k3d` hay `azure-k3d`. Lệnh `infra.cli sync-hosts` đọc IP thực tế của các container `k3d-*-serverlb` trên mạng `172.28.0.0/16` và ghi trực tiếp vào ConfigMap `coredns` (`NodeHosts`) của cả 3 cụm:
  * `hub-gateway.hub.multicloud.local` $\rightarrow$ IP của `k3d-hub-k3d-serverlb` (cho phép OTel Edge Collector kết nối tới Hub Gateway bằng tên miền chuẩn để khớp với chứng chỉ TLS).
  * `thanos-query.hub.multicloud.local` $\rightarrow$ IP của Hub LoadBalancer.
  * `k3d-aws-k3d-serverlb`, `k3d-aws-k3d-server-0`, `k3d-azure-k3d-serverlb` $\rightarrow$ cho phép các dịch vụ TeaStore giao tiếp xuyên cụm.
* **Mô phỏng đường truyền WAN (`wan`):** Trong thực tế, việc gửi telemetry từ vùng `us-east-1` (AWS) hay `southeastasia` (Azure) về trung tâm luôn chịu ảnh hưởng của độ trễ mạng, rung pha và rớt gói. Để mô phỏng trung thực điều kiện này ngay trên máy cục bộ, lệnh `infra.cli wan` khởi chạy container **`nicolaka/netshoot:v0.13`** chia sẻ network namespace với các node Spoke và cấu hình công cụ nhân Linux **`tc netem`** (Traffic Control Network Emulator) trên giao diện mạng `eth0` với thông số:
  * Độ trễ cố định (Delay): **`10ms`**.
  * Biến thiên độ trễ (Jitter): **`2ms`**.
  * Tỷ lệ rớt gói (Packet Loss): **`0.1%`**.

![Multi-Cluster k3d Topology & tc/netem WAN Emulation](../diagrams/01_ClusterTopology_WAN.png)
*Hình 3: Topology 3 cụm `k3d` trên Docker bridge `mc-monitoring-net` và mô phỏng mạng WAN bằng `tc netem`.*

---

## 4. Domain 2: Bảo mật Zero-Trust, PKI, Quản lý Secrets & Policy-as-Code

Hệ thống áp dụng mô hình **Zero-Trust** (không tin cậy mặc định bất kỳ kết nối mạng, tệp cấu hình hay container nào) thông qua 4 lớp phòng thủ độc lập.

### 4.1. PKI tự động & Mã hóa đường truyền mTLS 1.3 (`cert-manager`)

* **Tổng quan:** Khi Spoke OTel Collector gửi dữ liệu về Hub Gateway, nếu dùng kết nối thường (plaintext), bất kỳ ai nghe lén trên mạng đều đọc được dữ liệu log/trace. Nếu dùng TLS một chiều (giống HTTPS thông thường), Spoke biết chắc mình đang gửi đúng tới Hub, nhưng Hub lại không biết ai đang gửi dữ liệu tới mình — kẻ tấn công có thể giả mạo Spoke để bơm dữ liệu giả. **mTLS (Mutual TLS — TLS hai chiều)** giải quyết triệt để bằng cách yêu cầu **cả Server (Hub) và Client (Spoke)** đều phải xuất trình chứng chỉ số hợp lệ được ký bởi cùng một tổ chức cấp phát gốc (**Root CA**) nội bộ.
* **Cách hoạt động với `cert-manager` (`v1.21.3`):**
  * `cert-manager` được cài đặt trên cụm `hub-k3d` (namespace `cert-manager`) theo cấu hình [`deploy/platform/security/cert-manager/values.yaml`](../../deploy/platform/security/cert-manager/values.yaml).
  * **Bước 1 — Khởi tạo Root CA nội bộ:** Tệp [`01-root-ca.yaml`](../../deploy/platform/security/pki/01-root-ca.yaml) thiết lập một `ClusterIssuer` tự ký ban đầu (`selfsigned-bootstrap`) để tạo ra chứng chỉ gốc **`otel-root-ca`** sử dụng thuật toán khóa bất đối xứng **ECDSA P-256** (kích thước khóa nhỏ hơn và tốc độ bắt tay TLS nhanh hơn RSA 2048/4096 truyền thống), sau đó tạo ra `ClusterIssuer` chính thức tên **`otel-ca-issuer`**.
  * **Bước 2 — Cấp phát 3 Leaf Certificates:** Tệp [`02-otel-certificates.yaml`](../../deploy/platform/security/pki/02-otel-certificates.yaml) yêu cầu `otel-ca-issuer` phát hành tự động **3 Leaf Certificates** có thời hạn 90 ngày (`duration: 2160h`), tự động gia hạn trước 15 ngày (`renewBefore: 360h`), và xoay vòng khóa mới mỗi lần gia hạn (`rotationPolicy: Always`):
    1. **`hub-otel-gateway-tls`** (mục đích `server auth`): Cấp cho Hub OTel Gateway, khai báo danh sách tên miền hợp lệ (`dnsNames`) gồm `hub-gateway.hub.multicloud.local`, `otel-collector-hub`, `otel-collector-hub.monitoring.svc`, `otel-collector-hub.monitoring.svc.cluster.local`, và `k3d-hub-k3d-serverlb`.
    2. **`aws-spoke-collector-tls`** (mục đích `client auth`): Cấp cho OTel Edge Collector trên `aws-k3d` (`commonName: aws-spoke-collector`).
    3. **`azure-spoke-collector-tls`** (mục đích `client auth`): Cấp cho OTel Edge Collector trên `azure-k3d` (`commonName: azure-spoke-collector`).
  * **Bước 3 — Tự động nạp lại chứng chỉ (Zero-Downtime Rotation):** Hub OTel Gateway được cấu hình `reload_interval: 1h` để định kỳ đọc lại chứng chỉ mới từ Secret mà không cần khởi động lại Pod khi `cert-manager` thực hiện gia hạn.
* **Đồng bộ chứng chỉ sang Spoke (`sync-certs`):** Vì `cert-manager` chỉ chạy trên `hub-k3d` để tiết kiệm RAM, hàm `sync-certs` trong [`infra/cli.py`](../../infra/cli.py) đợi các Certificate đạt trạng thái `Ready=True`, đọc `ca.crt`, `tls.crt`, `tls.key` từ Secret trên Hub, xóa các trường metadata gắn với cụm cũ (`uid`, `resourceVersion`) và ghi trực tiếp thành Secret trong namespace `monitoring` của `aws-k3d` và `azure-k3d`. Ngoài ra, nhóm rule [`07-cert-manager-rules.yaml`](../../deploy/platform/observability/prometheus/rules/07-cert-manager-rules.yaml) liên tục giám sát để cảnh báo nếu chứng chỉ sắp hết hạn hoặc chưa sẵn sàng.

![cert-manager ECDSA P-256 PKI & mTLS 1.3 Handshake](../diagrams/03_CertManager_mTLS_PKI.png)
*Hình 4: Chuỗi tin cậy PKI `cert-manager` (ECDSA P-256) và quá trình bắt tay mTLS 1.3 liên cụm.*

### 4.2. Quản lý Secrets an toàn (`SOPS + age` & `Bitnami Sealed Secrets`)

Trong GitOps, mọi cấu hình đều nằm trên Git, nhưng **tuyệt đối không được phép commit mật khẩu hay token dạng văn bản thuần (plaintext) lên Git**. Dự án giải quyết bài toán này bằng quy trình mã hóa 2 tầng:

1. **Tầng lưu trữ cục bộ (`SOPS + age`):**
   * Trên máy trạm của người phát triển, toàn bộ biến môi trường nhạy cảm (mật khẩu MinIO S3, mật khẩu admin Grafana, mật khẩu MySQL, Telegram Bot Token, Telegram Chat ID) được mã hóa trong tệp `.env.enc` bằng công cụ **SOPS** kết hợp khóa **age**.
   * Khi chạy `make seal-secrets`, Python CLI giải mã `.env.enc` **hoàn toàn trong bộ nhớ RAM** (in-memory decrypt), không để lộ mật khẩu ra ổ đĩa.
2. **Tầng lưu trữ trên Git (`Bitnami Sealed Secrets` `v0.41.2`):**
   * **Sealed Secrets là gì?** Là công cụ cho phép mã hóa bất đối xứng một Kubernetes `Secret` thành một đối tượng an toàn gọi là **`SealedSecret`**. Chỉ có `sealed-secrets-controller` đang chạy bên trong đúng cụm Kubernetes đó (nơi giữ Private Key) mới giải mã ngược lại được thành `Secret` thông thường. Do đó, tệp `SealedSecret` có thể commit công khai lên Git mà không sợ lộ mật khẩu.
   * **Triển khai thực tế:** Controller được cài đặt trên `hub-k3d` và `azure-k3d` (namespace `kube-system`) theo [`deploy/platform/security/sealed-secrets/values.yaml`](../../deploy/platform/security/sealed-secrets/values.yaml). CLI dùng `kubeseal` mã hóa dữ liệu từ RAM thành 2 tệp lưu trên Git:
     * [`deploy/clusters/hub/sealed-secrets.yaml`](../../deploy/clusters/hub/sealed-secrets.yaml): Chứa 6 secrets (`grafana-admin-creds`, `loki-s3-creds`, `tempo-s3-creds`, `thanos-s3-creds`, `robusta-secrets`, `minio-creds`).
     * [`deploy/clusters/azure/sealed-secrets.yaml`](../../deploy/clusters/azure/sealed-secrets.yaml): Chứa `teastore-mysql-secret` cho cả namespace `teastore` và `monitoring`.
   * Trong [`deploy.sh`](../../infra/scripts/deploy.sh), nếu cụm vừa được tạo mới (Private Key mới khiến ciphertext cũ chưa giải mã được sau 30 giây), cơ chế `AUTO_RESEAL=true` sẽ tự động gọi `infra.cli seal-secrets` để mã hóa lại bằng Public Key mới của cụm.

![Zero-Plaintext Secrets: SOPS + age & Bitnami Sealed Secrets](../diagrams/04_Secrets_SOPS_SealedSecrets.png)
*Hình 5: Vòng đời bảo vệ mật khẩu 2 tầng bằng `SOPS + age` và Bitnami Sealed Secrets.*

### 4.3. Policy-as-Code với Kyverno (`ValidatingPolicy` & `PolicyException`)

* **Kyverno (`v1.20.0`) là gì?** Là công cụ kiểm soát chính sách bảo mật và vận hành cho Kubernetes (**Policy-as-Code**). Thay vì phải kiểm tra thủ công xem đồng nghiệp có quên khai báo giới hạn RAM hay lỡ dùng tag `:latest` hay không, Kyverno tự động kiểm tra mọi manifest YAML dựa trên biểu thức **CEL (Common Expression Language)** chuẩn của Kubernetes.
* **Chiến lược Shift-Left tiết kiệm RAM:** Dù dự án có sẵn cấu hình chart tại [`deploy/platform/security/kyverno/values.yaml`](../../deploy/platform/security/kyverno/values.yaml), các controller của Kyverno **không được cài chạy thường trực trong cụm** để giữ lại RAM cho ngân sách 20 GB. Thay vào đó, toàn bộ chính sách được chạy kiểm tra ngoại tuyến (**shift-left**) bằng **`kyverno-cli:v1.20.0`** trong bước `make validate` và trên GitHub Actions CI.
* **Chi tiết toàn bộ 5 `ValidatingPolicy` (`policies.kyverno.io/v1`) và 2 `PolicyException` trong [`deploy/policies/kyverno/`](../../deploy/policies/kyverno/kustomization.yaml):**
  1. **`disallow-latest-tag`** ([`01-disallow-latest-tag.yaml`](../../deploy/policies/kyverno/01-disallow-latest-tag.yaml)):
     * *Mục đích:* Cấm tuyệt đối việc dùng tag `:latest` hoặc bỏ trống tag/digest trên mọi `container` và `initContainer`.
     * *Lý do:* Tag `:latest` có thể thay đổi nội dung âm thầm giữa các lần kéo image, khiến môi trường dev/CI/prod chạy khác nhau. Chính sách ép buộc ghim phiên bản cụ thể hoặc `@sha256` digest.
  2. **`require-resource-limits`** ([`02-require-resource-limits.yaml`](../../deploy/policies/kyverno/02-require-resource-limits.yaml)):
     * *Mục đích:* Bắt buộc mọi `container` và `initContainer` phải khai báo đầy đủ `resources.requests` (`cpu`, `memory`) và `resources.limits` (`memory`).
     * *Lý do:* Ngăn chặn tình trạng một Pod bị rò rỉ bộ nhớ chiếm hết RAM của cả node (`OOMKilled Node`), bảo vệ ngân sách 20 GB RAM chung.
  3. **`disallow-root-user`** ([`03-disallow-root-user.yaml`](../../deploy/policies/kyverno/03-disallow-root-user.yaml)):
     * *Mục đích:* Cấm `container` và `initContainer` trong 3 namespace `teastore`, `monitoring`, `storage` chạy dưới quyền `root` (yêu cầu đặt `runAsNonRoot: true` hoặc `runAsUser > 0`).
     * *Lý do:* Giảm thiểu thiệt hại nếu kẻ tấn công thoát ra khỏi ứng dụng bên trong container.
  4. **`disallow-privilege-escalation`** ([`04-disallow-privilege-escalation.yaml`](../../deploy/policies/kyverno/04-disallow-privilege-escalation.yaml)):
     * *Mục đích:* Bắt buộc đặt `allowPrivilegeEscalation: false` cho cả `container` và `initContainer`.
     * *Lý do:* Ngăn chặn tiến trình con bên trong container xin thêm đặc quyền hệ thống thông qua các cờ `setuid`/`setgid`.
  5. **`require-health-probes`** ([`05-require-health-probes.yaml`](../../deploy/policies/kyverno/05-require-health-probes.yaml)):
     * *Mục đích:* Bắt buộc mọi Pod trong namespace `teastore` phải có cả `readinessProbe` và `livenessProbe`.
     * *Lý do:* Giúp Kubernetes biết chính xác khi nào dịch vụ Java khởi động xong để chuyển traffic vào (`readiness`) và tự động khởi động lại nếu bị treo (`liveness`).
  6. **Ngoại lệ 1 — `teastore-mysql-privilege-escalation-exception`** ([`06-policy-exception-mysql.yaml`](../../deploy/policies/kyverno/06-policy-exception-mysql.yaml)):
     * *Mục đích:* Cấp ngoại lệ có phạm vi hẹp cho workload cơ sở dữ liệu `teastore-db` (MySQL) đối với yêu cầu cấu hình đặc thù của image MySQL chính thức.
  7. **Ngoại lệ 2 — `teastore-tomcat-nonroot-exception`** ([`07-policy-exception-teastore-tomcat.yaml`](../../deploy/policies/kyverno/07-policy-exception-teastore-tomcat.yaml)):
     * *Mục đích:* Cấp ngoại lệ có kiểm soát cho các container ứng dụng TeaStore `1.4.1` chạy trên Apache Tomcat (vốn được đóng gói sẵn bởi SPEC RG với user mặc định của image) để không phải build lại image gốc.

### 4.4. Zero-Trust Networking (`NetworkPolicy`)

Mặc định trong Kubernetes, mọi Pod đều có thể gửi gói tin tới bất kỳ Pod nào khác (mô hình mạng phẳng). Để cô lập rủi ro nếu một ứng dụng bị xâm nhập, dự án triển khai tường lửa ở tầng L3/L4 bằng **7 tệp `NetworkPolicy`** theo nguyên tắc **Default-Deny (chặn tất cả mặc định) + Least-Privilege Allowlist (chỉ mở đúng cổng cần thiết)**:

* **Nhóm áp dụng cho các cụm (`deploy/policies/network/common/`):**
  1. [`10-default-deny-teastore-networkpolicy.yaml`](../../deploy/policies/network/common/10-default-deny-teastore-networkpolicy.yaml) (`default-deny-all` trên namespace `teastore`):
     * Chặn toàn bộ lưu lượng Ingress và Egress mặc định trong namespace `teastore`.
  2. [`11-allow-core-traffic-networkpolicy.yaml`](../../deploy/policies/network/common/11-allow-core-traffic-networkpolicy.yaml) (`allow-core-traffic` trên `teastore`):
     * Chỉ mở luồng phân giải DNS (`:53` tới `kube-system`), giao tiếp nội bộ giữa các microservice TeaStore, kết nối cross-cluster tới NodePort Registry (`:30080`), Persistence (`:31111`), MySQL (`:3306`), và đẩy OTLP sang `monitoring` (`:4317/:4318`).
  3. [`12-default-deny-monitoring-networkpolicy.yaml`](../../deploy/policies/network/common/12-default-deny-monitoring-networkpolicy.yaml) (`default-deny-all` trên namespace `monitoring`):
     * Chặn toàn bộ lưu lượng Ingress và Egress mặc định trong namespace `monitoring`.
  4. [`13-allow-monitoring-traffic-networkpolicy.yaml`](../../deploy/policies/network/common/13-allow-monitoring-traffic-networkpolicy.yaml) (`allow-monitoring-traffic` trên `monitoring`):
     * Mở đúng luồng Prometheus scrape metrics, OTel Collector nhận dữ liệu, nội bộ Thanos/Loki/Tempo/Grafana/Pyrra/Alertmanager trao đổi và kết nối sang MinIO ở `storage` (`:9000`).
  5. [`14-allow-robusta-egress-networkpolicy.yaml`](../../deploy/policies/network/common/14-allow-robusta-egress-networkpolicy.yaml) (`allow-robusta-egress` trên `monitoring`):
     * Cho phép duy nhất `robusta-runner` gọi ra ngoài qua HTTPS (`:443`) để gửi tin nhắn tới Telegram Bot API và kích hoạt GitHub Actions API.
* **Nhóm áp dụng riêng trên Hub (`deploy/policies/network/hub/`):**
  6. [`14-default-deny-storage-networkpolicy.yaml`](../../deploy/policies/network/hub/14-default-deny-storage-networkpolicy.yaml) (`default-deny-all` trên namespace `storage`):
     * Chặn toàn bộ lưu lượng Ingress và Egress mặc định trong namespace `storage`.
  7. [`15-allow-storage-traffic-networkpolicy.yaml`](../../deploy/policies/network/hub/15-allow-storage-traffic-networkpolicy.yaml) (`allow-storage-traffic` trên `storage`):
     * Chỉ cho phép các Pod trong `monitoring` (Thanos, Loki, Tempo) và Job khởi tạo bucket kết nối tới cổng API S3 `:9000` của MinIO.

![Defense-in-Depth: Shift-Left Kyverno CEL & Runtime NetworkPolicies](../diagrams/05_Policy_Kyverno_NetworkPolicy.png)
*Hình 6: Phòng thủ 2 lớp với Shift-left Kyverno CEL và Runtime Zero-Trust `NetworkPolicy`.*

---

## 5. Domain 3: Đường ống Telemetry (OpenTelemetry) & Lưu trữ Đối tượng (MinIO)

**OpenTelemetry (OTel)** là chuẩn mở công nghiệp (thuộc CNCF) giúp thu thập thống nhất cả 3 loại dữ liệu Metrics, Logs và Traces mà không bị khóa chặt vào một nhà cung cấp (vendor lock-in).

### 5.1. Thu thập không cần sửa code: OpenTelemetry Java Agent (`2.34.0`)

Các dịch vụ TeaStore được viết bằng Java. Thay vì phải chèn thư viện vào mã nguồn Java rồi biên dịch lại, dự án sử dụng kỹ thuật **Auto-Instrumentation**:

* Mỗi Deployment của TeaStore khai báo một `initContainer` chạy image `autoinstrumentation-java:2.34.0` để chép tệp `opentelemetry-javaagent.jar` vào một `emptyDir` volume dùng chung.
* Khi container chính khởi động, biến môi trường `JAVA_TOOL_OPTIONS` tự động nạp agent này vào JVM với giới hạn bộ nhớ tiết kiệm **`-Xms64m -Xmx192m`**.
* Agent tự động gắn định danh `traceparent` vào header của mọi HTTP request xuyên cụm, đo đạc thời gian xử lý từng phương thức/câu lệnh SQL và đẩy toàn bộ qua OTLP gRPC tới Spoke Edge Collector (`:4317`).

### 5.2. Bộ thu thập & Lọc tại biên: Spoke OTel Edge Collector (`0.166.0`)

Cấu hình chi tiết nằm tại [`deploy/platform/telemetry/otel-collector/edge/02-configmap.yaml`](../../deploy/platform/telemetry/otel-collector/edge/02-configmap.yaml). Mỗi Spoke chạy một Collector làm nhiệm vụ gom và lọc dữ liệu trước khi đưa lên đường truyền WAN:

1. **Receivers (Đầu vào đa dạng):**
   * `otlp` (gRPC `:4317`, HTTP `:4318`): Nhận traces, metrics, logs từ các Pod TeaStore.
   * `filelog`: Đọc trực tiếp các tệp log chuẩn CRI tại `/var/log/pods/teastore_*/*/*.log` và dùng biểu thức chính quy bóc tách sẵn `namespace`, `pod_name`, `k8s_pod_uid`, `container_name`.
   * `hostmetrics` (chu kỳ `15s`): Thu thập CPU, load, memory, paging, disk, filesystem, network của Node.
   * `kubeletstats` (chu kỳ `10s`): Kết nối tới Kubelet (`:10250`) lấy chỉ số tài nguyên của từng Node, Pod và Container.
   * `k8s_cluster` (chu kỳ `15s`): Giám sát trạng thái điều kiện Node (`Ready`, `MemoryPressure`, `DiskPressure`).
   * `prometheus/internal` (chu kỳ `10s`): Tự scrape metrics sức khỏe của chính Collector tại `127.0.0.1:8888`.
   * `mysql` receiver (chỉ kích hoạt trên `azure-k3d` qua bản vá [`01-configmap-mysql-receiver.yaml`](../../deploy/clusters/azure/patches/01-configmap-mysql-receiver.yaml)): Thu thập chuyên sâu các chỉ số của MySQL Server.
2. **Processors (Bộ xử lý lọc nhiễu & Tail-Sampling):**
   * `memory_limiter`: Kiểm tra mỗi `1s`, đặt ngưỡng giới hạn `75%` và đột biến `20%` để bảo vệ Collector không bị `OOMKilled`.
   * `filter/metrics`: Loại bỏ các metric hệ thống dư thừa (`go.gc.*`, `system.filesystem.inodes.*`, `http.client.open_connections`).
   * `filter/drop_noise`: Loại bỏ hoàn toàn các span và dòng log vô ích sinh ra từ health check probes (`/ready/isready`, `/image/finished`, `/status`).
   * `tail_sampling` (`decision_wait: 5s`, `num_traces: 2000`): Đợi tối đa 5 giây để toàn bộ span của một giao dịch hoàn tất rồi mới quyết định giữ hay bỏ — giữ lại **100%** các trace có lỗi, **100%** các trace chậm $\ge 1500\text{ ms}$, và lấy mẫu ngẫu nhiên **20%** đối với các trace bình thường còn lại.
3. **Exporters (Xuất dữ liệu bảo mật):** Nén payload bằng `gzip` và gửi qua `otlp` gRPC tới `hub-gateway.hub.multicloud.local:4317` sử dụng chứng chỉ client mTLS (`ca.crt`, `tls.crt`, `tls.key`).

### 5.3. Bộ xử lý trung tâm: Hub OTel Gateway

Cấu hình chi tiết nằm tại [`deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml`](../../deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml):

* **Tiếp nhận mTLS 1.3:** Mở cổng `:4317` (gRPC) và `:4318` (HTTP) với cấu hình TLS bắt buộc `min_version: "1.3"` và `client_ca_file`, tự động nạp lại chứng chỉ mỗi `1h`.
* **Chuẩn hóa dữ liệu (`transform/normalize_cloud`):** Sử dụng ngôn ngữ **OTTL** để chuẩn hóa thuộc tính tài nguyên về chuẩn **OTel SemConv v1.45.0**: ánh xạ `k8s.cluster.name` thành `cloud.provider` (`aws`/`azure`), `cloud.region` (`us-east-1`/`southeastasia`/`local-datacenter`), `cloud.account.id`, `cloud.platform` (`aws_eks`/`azure_aks`), `network.vpc.id`/`network.vnet.id`, và tự động gán `severity_text` (`ERROR`/`WARN`/`INFO`) cho những dòng log chưa được chuẩn hóa mức độ.
* **Connectors (Tính toán metrics dẫn xuất từ Traces):**
  * `servicegraph`: Phân tích quan hệ gọi nhau giữa các microservice (kể cả gọi xuyên cụm AWS $\leftrightarrow$ Azure) để sinh metric `traces_service_graph_request_total` phục vụ vẽ bản đồ Topology.
  * `spanmetrics`: Tính toán bộ chỉ số RED (Rate, Errors, Duration) dưới tiền tố `traces_spanmetrics_*` (với các bucket latency từ `5ms` đến `5000ms`, chu kỳ flush `15s`) trên **100% luồng trace nhận được từ Edge** (Hub Gateway tuyệt đối **không** chạy tail-sampling lần 2 để tránh bóp méo số liệu).
  * Các metric dẫn xuất này được mở tại cổng `:8889` để Prometheus vào scrape thông qua [`06-servicemonitor.yaml`](../../deploy/platform/telemetry/otel-collector/gateway/06-servicemonitor.yaml).
* **Phân luồng xuất:** Đẩy Traces sang **Tempo** (`:4317`) và Logs sang **Loki** (`:3100/otlp`).

![Edge-Filtered Ingestion & Centralized OTel Gateway Processing](../diagrams/06_Telemetry_OTel_Pipeline.png)
*Hình 7: Đường ống thu thập, lọc nhiễu và xử lý tập trung OpenTelemetry từ Spoke về Hub.*

### 5.4. Lưu trữ đối tượng: MinIO S3 Storage (`Chainguard Distroless`)

* **Tại sao cần MinIO?** Thanos, Loki và Tempo đều sử dụng kiến trúc tách rời tính toán và lưu trữ (stateless compute + S3 object storage). MinIO cung cấp giao thức S3 ngay bên trong `hub-k3d` để thay thế AWS S3 / Azure Blob Storage.
* **Triển khai an toàn:** Chạy dưới dạng StatefulSet tại [`04-statefulset.yaml`](../../deploy/platform/storage/minio/04-statefulset.yaml) gắn PVC [`03-pvc.yaml`](../../deploy/platform/storage/minio/03-pvc.yaml) (truy cập S3 API qua [`05-service-api.yaml`](../../deploy/platform/storage/minio/05-service-api.yaml) `:9000` và giao diện quản trị qua [`06-service-ui.yaml`](../../deploy/platform/storage/minio/06-service-ui.yaml) `:9001`), sử dụng image **Chainguard Distroless** ghim cứng bằng `@sha256` digest để giảm thiểu tối đa lỗ hổng hệ điều hành.
* **Khởi tạo tự động 4 Buckets:** Job [`07-job-init-buckets.yaml`](../../deploy/platform/storage/minio/07-job-init-buckets.yaml) sử dụng `minio-client` (`mc`) để tạo sẵn **4 buckets** bắt buộc: `thanos`, `loki`, `tempo`, và `raw`.

#### Chi tiết cơ chế ghi dữ liệu, thời gian đồng bộ & cấu trúc 4 Buckets

| Bucket | Thành phần ghi dữ liệu | Tần suất ghi / Đồng bộ (Write & Poll Interval) | Định dạng lưu trữ & Retention | Tệp cấu hình trích dẫn |
| :--- | :--- | :--- | :--- | :--- |
| **`raw`** | **OTel Hub Gateway** (`awss3/raw` & `awss3/normalized`) | Gom nhóm theo processor `batch` (`send_batch_size: 512`, **`timeout: 1s`**) rồi đẩy thẳng lên S3 mỗi giây khi có dữ liệu. | `marshaler: otlp_json` (JSON thuần đọc được trực tiếp). Lưu giữ kiểm toán dài hạn. | [`gateway/03-configmap.yaml`](../../deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml) |
| **`thanos`** | **Thanos Sidecar** (ghi) & **Compactor / Store** (đọc/nén) | Sidecar tải block TSDB đã đóng mỗi **`2h`**; Store Gateway đồng bộ danh sách block mỗi **`5m`** (`--sync-block-duration=5m`). | Prometheus TSDB blocks (`7d` raw, `30d` 5m, `90d` 1h). | [`thanos/values.yaml`](../../deploy/platform/observability/thanos/values.yaml) |
| **`loki`** | **Grafana Loki** (`SingleBinary`) | Ghi chunks theo luồng ingestion (`4 MB/s`, burst `6 MB`); TSDB index xoay vòng mỗi **`24h`**; Compactor dọn dẹp mỗi **`10m`** (`retention_delete_delay: 2h`). | Chunks nén + TSDB Index **Schema v13**, retention **`168h`** (7 ngày). | [`loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml) |
| **`tempo`** | **Grafana Tempo** (`SingleBinary`) | Đẩy block trace từ bộ đệm cục bộ lên S3 (query backend sau **`15m`**, quét `blocklist_poll: 5m`). | Cột nén **vParquet4**, retention **`24h`**. | [`tempo/values.yaml`](../../deploy/platform/observability/tempo/values.yaml) |

#### Cấu trúc 2 thư mục bên trong Bucket `raw` & Cách xem log đối chiếu

Điểm đặc biệt của kiến trúc Hub Gateway trong [`deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml`](../../deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml) là việc lưu trữ song song **hai trạng thái dữ liệu** vào cùng bucket `raw` dưới dạng JSON (`marshaler: otlp_json`) để phục vụ kiểm toán (audit) và đối chiếu chuẩn hóa:

1. **Thư mục `otlp-raw/` (Dữ liệu thô chưa chuẩn hóa):**
   * *Cách cấu hình:* Khai báo qua exporter `awss3/raw` (`s3_bucket: "raw"`, `s3_prefix: "otlp-raw"`, `endpoint: "http://minio.storage.svc.cluster.local:9000"`, `s3_force_path_style: true`).
   * *Luồng dữ liệu:* 3 pipeline nhánh riêng là `traces/raw`, `metrics/raw`, và `logs/raw` nhận trực tiếp từ `otlp` receiver, chỉ đi qua `memory_limiter` và `batch` (**không** đi qua `transform/normalize_cloud`) rồi ghi thẳng vào `otlp-raw/`. Đây là bản sao nguyên trạng những gì Spoke gửi về.
2. **Thư mục `otlp-normalized/` (Dữ liệu đã chuẩn hóa SemConv `v1.45.0`):**
   * *Cách cấu hình:* Khai báo qua exporter `awss3/normalized` (`s3_bucket: "raw"`, `s3_prefix: "otlp-normalized"`).
   * *Luồng dữ liệu:* 3 pipeline chính là `traces/storage`, `metrics`, và `logs` sau khi đi qua bộ biến đổi `transform/normalize_cloud` (đã bổ sung đầy đủ `cloud.provider`, `cloud.region`, `cloud.account.id`, `severity_text`, `severity_number`) sẽ đồng thời đẩy vào Tempo/Prometheus/Loki **và** ghi bản lưu trữ chuẩn hóa vào `otlp-normalized/`.
* **Cách xem trực tiếp dữ liệu trong `raw`:** Vì cả `awss3/raw` và `awss3/normalized` đều dùng `marshaler: otlp_json` (không mã hóa nhị phân như Parquet hay TSDB), kỹ sư có thể mở trình duyệt vào **MinIO Console** (`http://localhost:9001`), đăng nhập bằng thông tin từ `minio-creds`, vào bucket `raw` và mở/tải trực tiếp các tệp JSON trong `otlp-raw/` và `otlp-normalized/` để kiểm tra từng dòng log, metric, span trước và sau khi chuẩn hóa.

![MinIO 4 Buckets, Write Cadence & Dual raw/ Subfolders](../diagrams/12_MinIO_Buckets_Raw_DataFlow.png)
*Hình 8: Cơ chế phân nhánh dữ liệu vào 4 buckets MinIO và 2 thư mục `otlp-raw/` vs. `otlp-normalized/`.*

---

## 6. Domain 4: Quản trị Telemetry Schema (`schemas/`) & OTel Weaver

### 6.1. Tại sao cần Schema Governance trong hệ thống Multi-Cloud?

Khi nhiều microservice và nhiều cụm Kubernetes cùng gửi dữ liệu về một nơi, nếu không có một "bản hợp đồng dữ liệu" (Telemetry Schema) thống nhất, hệ thống sẽ nhanh chóng rơi vào tình trạng hỗn loạn nhãn: một dịch vụ đặt tên cụm là `cluster`, dịch vụ khác đặt là `k8s_cluster_name`; một nơi dùng `http.method` cũ, nơi khác dùng `http.request.method` mới. Hậu quả là bảng điều khiển Grafana bị trống số liệu và các quy tắc cảnh báo Pyrra/Prometheus bị sai lệch.

Thư mục [`schemas/`](../../schemas/model/manifest.yaml) đóng vai trò "nguồn chân lý duy nhất" định nghĩa toàn bộ cấu trúc nhãn, sự kiện và span tùy chỉnh của dự án theo chuẩn **OpenTelemetry Semantic Conventions v1.45.0**.

### 6.2. Phân biệt Standard Telemetry vs. Custom Telemetry trong dự án

Hệ thống chia rõ hai nhóm dữ liệu quan sát:

1. **Standard Metrics, Events & Attributes (Chuẩn OpenTelemetry `v1.45.0`):**
   * *Nguồn phát sinh:* Tự động sinh ra bởi **OTel Java Agent `2.34.0`** (HTTP server/client metrics, JDBC database spans, JVM heap/GC/thread metrics), **Spoke OTel Edge Collector** (`hostmetrics`, `kubeletstats`, `k8s_cluster`, `mysql` receiver), và **Hub OTel Gateway** (`servicegraph` sinh `traces_service_graph_request_total`, `spanmetrics` sinh `traces_spanmetrics_calls_total` và `traces_spanmetrics_duration_milliseconds_bucket`).
   * *Thuộc tính chuẩn bắt buộc:* `k8s.cluster.name`, `k8s.namespace.name`, `k8s.pod.name`, `service.name`, `cloud.provider`, `cloud.region`, `deployment.environment.name`, `http.request.method` (thay cho `http.method` đã lỗi thời).
2. **Custom Schemas — 3 Domain tự định nghĩa trong [`schemas/model/`](../../schemas/model/manifest.yaml) (`manifest: multicloud-monitoring`):**
   Để mô tả những nghiệp vụ đặc thù mà chuẩn chung chưa có sẵn (như tiêm lỗi Chaos, đồng bộ chứng chỉ mTLS liên cụm hay nghẽn khóa bảng TeaStore), dự án định nghĩa bổ sung **3 nhóm Schema tùy chỉnh**:
   * **Domain `chaos/`** ([`common.yaml`](../../schemas/model/chaos/common.yaml), [`registry.yaml`](../../schemas/model/chaos/registry.yaml), [`events.yaml`](../../schemas/model/chaos/events.yaml)):
     * *Custom Attributes (`chaos.experiment.attributes`):* Định danh mã thử nghiệm chaos, loại lỗi được tiêm, độ trễ WAN nhân tạo (`ms`) và tỷ lệ rớt gói tin (`%`).
     * *Custom Event (`chaos.fault.injected`):* Sự kiện đánh dấu thời điểm bộ kiểm thử Chaos bắt đầu tiêm lỗi vào một microservice để đối chiếu trên dòng thời gian Grafana.
   * **Domain `multicloud/`** ([`common.yaml`](../../schemas/model/multicloud/common.yaml), [`registry.yaml`](../../schemas/model/multicloud/registry.yaml), [`entities.yaml`](../../schemas/model/multicloud/entities.yaml), [`events.yaml`](../../schemas/model/multicloud/events.yaml)):
     * *Custom Attributes (`multicloud.identity.attributes`):* Định danh cụm control-plane nguồn đã phát hành và đồng bộ chứng chỉ mTLS.
     * *Custom Entity (`multicloud.workload`):* Thực thể mô tả một workload chạy trên cụm mô phỏng đa đám mây kèm đầy đủ tọa độ `k8s.cluster.name` và `cloud.provider`.
     * *Custom Event (`multicloud.pki.cert_synced`):* Sự kiện ghi nhận quá trình `infra.cli sync-certs` đồng bộ thành công chứng chỉ mTLS từ `hub-k3d` sang `aws-k3d` / `azure-k3d`.
   * **Domain `teastore/`** ([`common.yaml`](../../schemas/model/teastore/common.yaml), [`events.yaml`](../../schemas/model/teastore/events.yaml), [`spans.yaml`](../../schemas/model/teastore/spans.yaml)):
     * *Custom Attributes (`teastore.network.attributes`):* Thuộc tính mô tả kết nối mạng liên cụm giữa tầng Frontend (AWS) và tầng Persistence/MySQL (Azure).
     * *Custom Event (`teastore.db.lock_contention`):* Sự kiện phát sinh khi cơ sở dữ liệu MySQL của TeaStore gặp tranh chấp khóa (lock contention).
     * *Custom Span (`teastore.cross_cluster.call`):* Định nghĩa chuẩn cho span gọi từ dịch vụ trên `aws-k3d` xuyên qua WAN sang `azure-k3d`.

### 6.3. Kiểm định tự động bằng OTel Weaver (`v0.28.0`) & OPA Rego

Mọi thay đổi trong `schemas/model/` đều phải vượt qua công cụ **`otel/weaver:v0.28.0`** (`weaver registry check --v2`) kết hợp bộ luật viết bằng ngôn ngữ **OPA Rego** tại [`schemas/policies/semconv.rego`](../../schemas/policies/semconv.rego). Cụ thể, `semconv.rego` cưỡng chế **3 quy tắc nghiêm ngặt**:

1. **Bắt buộc 3 khóa chống xung đột đa đám mây (Multi-Cloud Anti-Collision Keys):** Mọi `entity`, `span`, `metric` và `event` đều **bắt buộc** phải có đủ 3 thuộc tính `k8s.cluster.name`, `cloud.provider`, và `deployment.environment.name` để không bao giờ bị trộn lẫn dữ liệu giữa `aws-k3d`, `azure-k3d` và `hub-k3d`.
2. **Cấm thuộc tính lỗi thời trước `v1.45.0`:** Từ chối ngay lập tức nếu phát hiện sử dụng `http.method` hoặc `db.system` (phải nâng cấp lên chuẩn mới của `v1.45.0`).
3. **Bắt buộc đơn vị đo cho Metric:** Mọi định nghĩa `metric` phải khai báo trường `unit` khác rỗng (ví dụ `ms`, `By`, `{request}`) để Grafana và Pyrra tính toán đúng đơn vị.

![Standard vs. Custom Schemas & OTel Weaver OPA Validation](../diagrams/11_Telemetry_Schema_Weaver.png)
*Hình 9: Quản trị Telemetry Schema (Standard vs. Custom) và kiểm định OPA Rego bằng OTel Weaver.*

### 6.4. Best Practices từ Reference Schemas (Client-Side & GenAI) & Phân tích Trade-offs Custom Metrics/Events

Khi đối chiếu cấu trúc `schemas/model/` của dự án với hai bộ chuẩn tham khảo trong ngành là **Client-Side Semantic Conventions** (`reference/02_schema/03_semantic-conventions-client-side/`) và **GenAI Semantic Conventions** (`reference/02_schema/04_semantic-conventions-genai/`), thiết kế của dự án áp dụng đúng các thực hành tốt nhất (Best Practices) của OpenTelemetry Weaver v2 (`definition_manifest/2.0` & `definition/2`), đồng thời có những đánh đổi (trade-offs) có chủ đích để phù hợp với ngân sách **20 GB RAM**:

1. **Kế thừa bằng `dependencies` + `ref:` / `ref_group:` (thay vì sao chép lại thuộc tính chuẩn):**
   * Giống như mô hình Client-Side và GenAI, tệp [`schemas/model/manifest.yaml`](../../schemas/model/manifest.yaml) khai báo phụ thuộc gốc `dependencies:` trỏ tới kho OTel Semantic Conventions `v1.45.0`.
   * Tuy nhiên, hệ thống **không** tự động nhồi toàn bộ hàng trăm thuộc tính chuẩn vào mọi span/event. Thay vào đó, từng domain chỉ gọi **`ref:`** (tham chiếu đúng thuộc tính chuẩn cần thiết) và gom nhóm tái sử dụng qua **`attribute_groups`** (`ref_group:`): ví dụ [`multicloud/common.yaml`](../../schemas/model/multicloud/common.yaml) gom bộ `multicloud.identity.attributes` (`k8s.cluster.name`, `cloud.provider`, `cloud.region`, `deployment.environment.name`, `service.name`...) để [`teastore/spans.yaml`](../../schemas/model/teastore/spans.yaml) tái sử dụng chỉ với một dòng `ref_group`. Cách làm này giúp schema gọn nhẹ, tránh trùng lặp và luôn đồng bộ kiểu dữ liệu với OTel `v1.45.0`.
2. **Tách riêng tầng Lọc nhiễu (Filtering) và Sinh Metric Dẫn xuất (Derived Metrics):**
   * Ở trạng thái hiện tại, hệ thống ưu tiên thu thập các **Standard Metrics** từ hạ tầng (`hostmetrics`, `kubeletstats`, `mysql`) và chỉ sinh thêm metric mới từ luồng **Traces** thông qua 2 connector trên Hub Gateway là `spanmetrics` (cho chỉ số RED) và `servicegraph` (cho Topology).
   * Tầng lọc `filter/drop_noise` và `filter/metrics` tại Spoke Edge ([`edge/02-configmap.yaml`](../../deploy/platform/telemetry/otel-collector/edge/02-configmap.yaml)) chỉ làm nhiệm vụ **cắt giảm nhiễu** (`/isready`, `/finished`, `/status`, `go.gc.*`), chứ **chưa** thực hiện lọc log/event để đếm thành **Custom Business Metrics** mới.
3. **Tại sao chưa triển khai trích xuất Custom Metrics / Events từ Logs & Spans? (Phân tích Trade-offs):**
   Hiện tại trong `schemas/model/` đã định nghĩa các Custom Events (`chaos.fault.injected`, `multicloud.pki.cert_synced`, `teastore.db.lock_contention`), nhưng mới dừng ở mức lưu trữ log/event trong Loki và bucket `raw/`, chưa cấu hình `count` connector hay `signaltometrics` trên Hub Gateway để đếm thành metric Prometheus (cũng như chưa có tệp `metrics.yaml` trong `schemas/model/*/`) vì **4 đánh đổi kỹ thuật sau**:
   * **Rủi ro bùng nổ Cardinality trên Prometheus/Thanos:** Nếu rút trích nhãn chi tiết từ log/span (như `k8s_pod_name`, `trace_id`, câu SQL) thành nhãn của một Custom Metric mới, số lượng time-series sẽ tăng theo cấp số nhân, nhanh chóng làm tràn RAM của Prometheus và Thanos Store Gateway trong giới hạn 20 GB RAM.
   * **Tăng tải CPU/RAM cho OTel Collector:** Các connector có trạng thái (`stateful`) như `count` hoặc `signaltometrics` đòi hỏi Collector phải chạy thêm bộ đánh giá điều kiện OTTL và giữ bộ đếm trong bộ nhớ cho từng luồng log/span.
   * **Sai lệch số liệu do Tail-Sampling 20% tại Edge:** Nếu đếm Custom Metric từ các span/trace sau khi Spoke Edge đã bỏ 80% trace bình thường, con số đếm được sẽ chỉ phản ánh phần mẫu (hoặc 100% lỗi) chứ không phải tổng lưu lượng thực tế — trừ khi đặt `count` connector ở trước bước `tail_sampling` trên từng Spoke (làm tăng RAM ở cả 2 Spoke).
   * **Đủ cho mục tiêu RED & SLO hiện tại:** Bộ đôi `spanmetrics` + `Pyrra` kết hợp với Loki Structured Metadata đã đáp ứng trọn vẹn bài toán giám sát độ sẵn sàng, độ trễ và truy vết sự cố mà không cần thêm chi phí duy trì Custom Metrics nghiệp vụ.
   * *Hướng mở rộng khi có đủ tài nguyên:* Chỉ cần bổ sung `count` (hoặc `signaltometrics`) connector vào [`gateway/03-configmap.yaml`](../../deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml) (hoặc Edge Collector trước bước sampling) để lọc các sự kiện như `teastore.db.lock_contention` thành counter `teastore_db_locks_total`, đồng thời khai báo `metrics.yaml` kèm `unit` bắt buộc trong `schemas/model/` để `OTel Weaver` và `semconv.rego` kiểm định.

![Schema Best Practices & Custom Metrics Trade-offs](../diagrams/13_Schema_BestPractices_CustomMetrics.png)
*Hình 10: Đối chiếu mô hình kế thừa Schema (Client-Side / GenAI Best Practices) với kiến trúc mở rộng lọc Log/Span thành Custom Metrics và các Trade-offs tài nguyên.*

---

## 7. Domain 5: Hệ sinh thái Observability (Metrics, Logs, Traces & Visualization)

Tất cả các thành phần lưu trữ và hiển thị dữ liệu quan sát được đặt tập trung tại cụm `hub-k3d` trong namespace `monitoring`. Đối với người lần đầu tiếp cận Observability, hệ thống tách làm **3 trụ cột dữ liệu** bổ trợ lẫn nhau (vì mỗi loại đòi hỏi một kiểu cơ sở dữ liệu tối ưu riêng):

* **Metrics (Chỉ số định lượng theo thời gian — Prometheus & Thanos):** Trả lời câu hỏi *"Hệ thống đang có vấn đề ở đâu và mức độ nào?"* (ví dụ: CPU tăng 95%, tỷ lệ lỗi HTTP 5xx vượt 1%, độ trễ P95 đạt 800ms). Dữ liệu là các con số gọn nhẹ, cực nhanh để vẽ biểu đồ và kích hoạt cảnh báo.
* **Logs (Nhật ký sự kiện chi tiết — Grafana Loki):** Trả lời câu hỏi *"Chính xác điều gì đã xảy ra bên trong ứng dụng?"* (ví dụ: stacktrace lỗi Java `NullPointerException` hay lỗi kết nối MySQL).
* **Distributed Traces (Dấu vết thực thi xuyên dịch vụ — Grafana Tempo):** Trả lời câu hỏi *"Một yêu cầu của người dùng đi qua các microservice nào trên AWS và Azure, và bị nghẽn ở bước nào?"*.

Khi kết hợp cả ba trong **Grafana**, kỹ sư có thể đi từ một đỉnh bất thường trên biểu đồ Metrics $\rightarrow$ nhảy sang đúng Trace bị chậm $\rightarrow$ mở ngay dòng Log lỗi tương ứng chỉ bằng một cú nhấp chuột.

### 7.1. Metrics dài hạn & Truy vấn liên cụm: Prometheus (`v3.16.0`) & Thanos (`v0.42.0`)

* **Prometheus (`kube-prometheus-stack` chart `94.4.1`, [`prometheus/values.yaml`](../../deploy/platform/observability/prometheus/values.yaml)):**
  * Chịu trách nhiệm thu thập metrics từ Hub OTel Gateway (`:8889`), chính các thành phần nội bộ (kube-state-metrics, node-exporter, cert-manager, Thanos, Loki, Tempo, Alertmanager) và đánh giá các `PrometheusRule`.
  * Lưu ý tối ưu cho `k3d`: Tắt các monitor đặc thù không tách rời endpoint trong `k3s` (`kubeControllerManager`, `kubeScheduler`, `kubeEtcd`, `kubeProxy`) để tránh cảnh báo giả. Prometheus chỉ giữ dữ liệu TSDB cục bộ trong **24 giờ**.
* **Thanos ([`thanos/values.yaml`](../../deploy/platform/observability/thanos/values.yaml)):** Biến Prometheus đơn lẻ thành hệ thống lưu trữ lịch sử dài hạn gồm 4 thành phần:
  1. **Thanos Sidecar:** Chạy cùng Pod Prometheus, định kỳ tải các block TSDB đã đóng (mỗi `2h`) lên bucket `thanos` của MinIO.
  2. **Thanos Store Gateway:** Đọc các block dữ liệu lịch sử từ MinIO phục vụ truy vấn quá khứ. Để tiết kiệm RAM, bộ nhớ đệm được giới hạn ở mức `--index-cache-size=128MB` và `--chunk-pool-size=256MB`, đồng bộ danh sách block từ MinIO mỗi `5m` (`--sync-block-duration=5m`).
  3. **Thanos Compactor — Giải thích chi tiết Downsampling (`raw`, `5m`, `1h`) & Retention (`7d`, `30d`, `90d`):**
     * *Độ phân giải (Resolution) là gì?* Khi Prometheus thu thập dữ liệu mỗi 10–15 giây, dữ liệu gốc (**raw**) có mật độ điểm cực dày. Nếu người dùng mở biểu đồ xem xu hướng 30 ngày hoặc 90 ngày mà vẫn đọc toàn bộ dữ liệu `raw`, hệ thống phải xử lý hàng triệu điểm dữ liệu khiến truy vấn rất chậm và tốn RAM.
     * *Cơ chế 3 tầng của Thanos Compactor:* Compactor chạy nền để gộp các block nhỏ và tự động tạo ra các phiên bản có **độ phân giải thưa hơn (downsampling)** nhưng vẫn giữ nguyên các giá trị thống kê (`min`, `max`, `sum`, `count`, `counter`):
       * **Tầng `raw` (Giữ `7d` — 7 ngày):** Lưu nguyên vẹn mọi điểm dữ liệu gốc từng 10–15 giây để kỹ sư soi chi tiết từng giây khi điều tra sự cố gần đây. Sau 7 ngày, bản `raw` cũ được xóa để giải phóng dung lượng.
       * **Tầng `5m` (Nén sau `40h`, giữ `30d` — 30 ngày):** Đối với các block đã qua 40 giờ, Compactor gộp mỗi cửa sổ **5 phút** thành 1 điểm tổng hợp và lưu giữ trong **30 ngày**. Tầng này giúp vẽ biểu đồ theo tuần/tháng cực nhanh mà vẫn giữ độ chính xác cao.
       * **Tầng `1h` (Nén sau `10d`, giữ `90d` — 90 ngày):** Đối với các block đã qua 10 ngày, Compactor gộp mỗi cửa sổ **1 giờ** thành 1 điểm tổng hợp và lưu giữ tới **90 ngày** (1 quý) để phân tích xu hướng dài hạn với chi phí lưu trữ tối thiểu.
  4. **Thanos Querier (`:9090`):** Khóa tên miền nội bộ `thanos-query.monitoring.svc.cluster.local:9090` (tắt `queryFrontend` để tiết kiệm RAM). Nhờ bật cờ `--query.auto-downsampling`, khi Grafana, Pyrra hay Robusta gửi câu truy vấn PromQL, Querier tự động gộp dữ liệu nóng (24h từ Prometheus) với dữ liệu lạnh trên MinIO và tự chọn đúng tầng độ phân giải (`raw`, `5m` hay `1h`) tương ứng với khoảng thời gian người dùng đang xem.

### 7.2. Quản lý Logs tập trung: Grafana Loki (`3.7.11`)

* Cấu hình tại [`deploy/platform/observability/loki/values.yaml`](../../deploy/platform/observability/loki/values.yaml).
* Khác với các hệ thống đánh chỉ mục toàn văn nặng nề, **Loki** chỉ đánh chỉ mục các nhãn định danh luồng log và lưu nội dung log nén lên bucket `loki` của MinIO theo **Schema v13**.
* Nhờ hỗ trợ **Structured Metadata**, kỹ sư có thể lọc log cực nhanh theo `k8s_pod_name`, `service_name` hoặc `trace_id` ngay trong câu lệnh LogQL mà không làm bùng nổ số lượng nhãn index. Thời gian lưu trữ log được thiết lập là **`168h`** (7 ngày).

### 7.3. Truy vết phân tán: Grafana Tempo (`2.9.0`)

* Cấu hình tại [`deploy/platform/observability/tempo/values.yaml`](../../deploy/platform/observability/tempo/values.yaml).
* **Tempo** tiếp nhận các trace đã được lọc từ Hub OTel Gateway qua cổng `:4317` và ghi xuống bucket `tempo` của MinIO dưới định dạng cột **vParquet4** có tỷ lệ nén cao, thời gian lưu trữ **`24h`**.
* Tempo đồng thời kích hoạt bộ sinh metrics nội bộ `local-blocks` để thực hiện `remote-write` trực tiếp về Prometheus.

### 7.4. Trực quan hóa hợp nhất: Grafana (`13.3.2`)

* Cấu hình tại [`deploy/platform/observability/grafana/values.yaml`](../../deploy/platform/observability/grafana/values.yaml), mở cổng cục bộ tại `http://localhost:3000`.
* Tệp [`grafana-datasources.yaml`](../../deploy/platform/observability/grafana/datasources/grafana-datasources.yaml) tự động kết nối 3 nguồn dữ liệu: Thanos Querier (`:9090`), Loki (`:3100`) và Tempo (`:3200`), thiết lập liên kết chéo hai chiều (**Trace-to-Logs**, **Logs-to-Traces**).
* Sidecar `kiwigrid/k8s-sidecar:2.14.3` tự động nạp **8 OTel-native Dashboards** khai báo tại [`dashboards/kustomization.yaml`](../../deploy/platform/observability/grafana/dashboards/kustomization.yaml):
  1. `01-overview.json`: Bảng tổng quan sức khỏe toàn hệ thống đa cụm.
  2. `02-topology.json`: Sơ đồ phụ thuộc dịch vụ liên cụm dựa trên `traces_service_graph_request_total`.
  3. `03-slos.json`: Bảng tổng hợp trạng thái SLO và ngân sách lỗi (Error Budget) của toàn bộ dịch vụ.
  4. `04-slo-detail.json`: Chi tiết tốc độ tiêu thụ ngân sách lỗi (Burn Rate) theo từng cụm và dịch vụ.
  5. `05-metrics.json`: Biểu đồ RED (Request Rate, Error Rate, Latency) và tài nguyên JVM/Pod/Node.
  6. `06-events.json`: Bảng đối chiếu sự kiện, Logs (Structured Metadata) và Traces khi điều tra sự cố.
  7. `07-network.json`: Theo dõi độ trễ, jitter và rớt gói mạng WAN giữa các Spoke.
  8. `08-database.json`: Giám sát chuyên sâu hiệu năng MySQL trên `azure-k3d`.

![Unified Hub Observability: Thanos, Loki, Tempo & Grafana](../diagrams/07_Observability_Storage_Stack.png)
*Hình 11: Hệ sinh thái lưu trữ & truy vấn hợp nhất Prometheus, Thanos, Loki, Tempo và Grafana.*

---

## 8. Domain 6: Hệ thống Rules, Pyrra SLOs, Alertmanager & Robusta ChatOps

Đây là tầng tự động hóa phát hiện sự cố, lọc nhiễu và phản hồi vận hành (ChatOps) của nền tảng.

### 8.1. Toàn bộ 59 Prometheus Alerting Rules (8 nhóm chuyên biệt)

Toàn bộ các quy tắc cảnh báo ngưỡng tĩnh được quản lý tập trung bằng Kubernetes CRD **`PrometheusRule`** tại [`deploy/platform/observability/prometheus/rules/kustomization.yaml`](../../deploy/platform/observability/prometheus/rules/kustomization.yaml). Hệ thống định nghĩa **8 tệp rule với tổng cộng 59 alerting rules**, chia rạch ròi theo từng lớp kiến trúc từ phần cứng đến ứng dụng:

#### Nhóm 1: `host-rules` — Giám sát máy chủ & Hệ điều hành (8 alerts)
Tệp cấu hình: [`01-host-rules.yaml`](../../deploy/platform/observability/prometheus/rules/01-host-rules.yaml)

* `HostHighCpuLoad` (`warning`): Tải CPU trung bình vượt ngưỡng an toàn trong thời gian dài.
* `HostCpuHighIowait` (`warning`): CPU phải chờ đọc/ghi ổ đĩa quá lâu (nghẽn I/O).
* `HostOutOfMemory` (`warning`): Bộ nhớ RAM khả dụng của node giảm xuống mức nguy hiểm.
* `HostMemoryUnderMemoryPressure` (`warning`): Hệ điều hành bắt đầu gặp áp lực bộ nhớ (page faults/swap).
* `HostOutOfDiskSpace` (`critical`): Dung lượng ổ đĩa trên node gần cạn kiệt, có nguy cơ làm treo container.
* `HostDiskMayFillIn24Hours` (`warning`): Dự báo tuyến tính ổ đĩa sẽ đầy trong vòng 24 giờ tới.
* `HostOomKillDetected` (`warning`): Kernel Linux vừa kích hoạt cơ chế Out-Of-Memory Killer để diệt một tiến trình.
* `HostRebooted` (`warning`): Node vừa trải qua một lần khởi động lại ngoài ý muốn.

#### Nhóm 2: `kubernetes-rules` — Giám sát tài nguyên cụm Kubernetes (11 alerts)
Tệp cấu hình: [`02-kubernetes-rules.yaml`](../../deploy/platform/observability/prometheus/rules/02-kubernetes-rules.yaml)

* `KubernetesNodeNotReady` (`critical`): Node mất kết nối hoặc không ở trạng thái `Ready` (đây là cảnh báo gốc dùng để ức chế các cảnh báo Pod hệ quả).
* `KubernetesNodeMemoryPressure` (`critical`): Node báo hiệu thiếu RAM ở tầng Kubelet.
* `KubernetesNodeDiskPressure` (`critical`): Node báo hiệu thiếu dung lượng đĩa ở tầng Kubelet.
* `KubernetesPodCrashLooping` (`warning`): Pod liên tục khởi động lại (`CrashLoopBackOff`).
* `KubernetesPodNotHealthy` (`warning`): Pod kẹt ở trạng thái `Pending`, `Failed` hoặc `Unknown`.
* `KubernetesContainerOomKiller` (`critical`): Container bị diệt do vượt quá `limits.memory` (có thể kích hoạt luồng gợi ý `auto-remediate.yml`).
* `KubernetesContainerWaiting` (`warning`): Container bị kẹt ở trạng thái `Waiting` (ví dụ `ImagePullBackOff` hoặc `CreateContainerConfigError`).
* `KubernetesDeploymentReplicasMismatch` (`warning`): Số lượng Pod đang chạy không khớp với số bản sao mong muốn trong Deployment.
* `KubernetesStatefulSetDown` (`critical`): Toàn bộ hoặc một phần StatefulSet (như MinIO hoặc MySQL) không sẵn sàng.
* `KubernetesVolumeOutOfDiskSpace` (`critical`): PersistentVolume gần hết dung lượng lưu trữ.
* `KubernetesPersistentVolumeClaimPending` (`warning`): Yêu cầu cấp phát ổ đĩa (PVC) bị treo chưa gắn được vào Pod.

#### Nhóm 3: `mysql-rules` — Giám sát cơ sở dữ liệu MySQL trên `azure-k3d` (6 alerts)
Tệp cấu hình: [`03-mysql-rules.yaml`](../../deploy/platform/observability/prometheus/rules/03-mysql-rules.yaml)

* `MysqlDown` (`critical`): MySQL Server ngừng hoạt động hoặc không phản hồi (dùng để ức chế 5 cảnh báo ngưỡng bên dưới).
* `MysqlTooManyConnections` (`warning`): Số lượng kết nối đồng thời tiệm cận giới hạn `max_connections`.
* `MysqlHighThreadsRunning` (`warning`): Quá nhiều luồng truy vấn đang chạy song song gây tranh chấp CPU.
* `MysqlSlowQueries` (`warning`): Tốc độ phát sinh các câu truy vấn chậm vượt ngưỡng cho phép.
* `MysqlHighLockWaits` (`warning`): Nhiều giao dịch phải chờ khóa hàng/bảng (row/table lock contention).
* `MysqlInnodbBufferPoolFull` (`warning`): Bộ nhớ đệm InnoDB Buffer Pool bị bão hòa, làm giảm hiệu năng đọc/ghi đĩa.

#### Nhóm 4: `jvm-rules` — Giám sát máy ảo Java của 6 dịch vụ TeaStore (6 alerts)
Tệp cấu hình: [`04-jvm-rules.yaml`](../../deploy/platform/observability/prometheus/rules/04-jvm-rules.yaml)

* `JvmMemoryFillingUp` (`warning`): Vùng nhớ Heap của JVM liên tục đầy sau các lần dọn rác.
* `JvmGarbageCollectionDurationHigh` (`warning`): Thời gian dừng ứng dụng để thu gom rác (GC pause) quá lâu.
* `JvmOldGenGcFrequency` (`warning`): Tần suất dọn rác vùng nhớ Old Generation tăng bất thường.
* `JvmCpuUtilizationHigh` (`warning`): Tiến trình JVM chiếm dụng CPU quá cao.
* `JvmThreadCountHigh` (`warning`): Số lượng thread trong JVM tăng đột biến (nguy cơ rò rỉ thread).
* `JvmThreadsBlocked` (`warning`): Nhiều thread rơi vào trạng thái `BLOCKED` do tranh chấp đồng bộ hóa.

#### Nhóm 5: `wan-network-rules` — Giám sát mạng WAN & Liên cụm (8 alerts)
Tệp cấu hình: [`05-wan-network-rules.yaml`](../../deploy/platform/observability/prometheus/rules/05-wan-network-rules.yaml)

* `WanInterClusterLatencyHigh` (`critical`): Độ trễ giao tiếp xuyên cụm qua mạng WAN vượt ngưỡng nghiêm trọng.
* `CrossCloudWANLatencyDegraded` (`warning`): Độ trễ giữa `aws-k3d` và `azure-k3d` bắt đầu suy giảm so với baseline.
* `WanPacketLossDetected` (`warning`): Phát hiện tỷ lệ rớt gói tin trên đường truyền mô phỏng `tc netem`.
* `NetworkInterfaceErrorsHigh` (`warning`): Giao diện mạng xuất hiện lỗi truyền/nhận gói tin.
* `SpokeClusterHeartbeatAbsent` (`critical`): Cụm Hub không còn nhận được tín hiệu telemetry định kỳ từ một Spoke.
* `MicroserviceHighErrorRate` (`info`): Tỷ lệ lỗi HTTP 5xx trên một microservice tăng nhẹ (mức thông tin theo dõi).
* `HostNetworkReceiveErrors` (`warning`): Card mạng node gặp lỗi khi nhận gói tin (`rx_errs`).
* `HostNetworkTransmitErrors` (`warning`): Card mạng node gặp lỗi khi gửi gói tin (`tx_errs`).

#### Nhóm 6: `thanos-rules` — Tự giám sát nền tảng Thanos (10 alerts)
Tệp cấu hình: [`06-thanos-rules.yaml`](../../deploy/platform/observability/prometheus/rules/06-thanos-rules.yaml)

* `ThanosCompactHalted` (`warning`): Thanos Compactor bị dừng hoạt động do lỗi dữ liệu hoặc xung đột block.
* `ThanosCompactMultipleRunning` (`warning`): Phát hiện nhiều hơn 1 instance Compactor chạy cùng lúc (có nguy cơ làm hỏng dữ liệu trên MinIO).
* `ThanosQueryHighErrorRate` (`critical`): Tỷ lệ truy vấn PromQL qua Thanos Querier bị lỗi tăng cao.
* `ThanosQueryOverload` (`warning`): Số lượng truy vấn đồng thời tại Thanos Querier chạm ngưỡng quá tải.
* `ThanosCompactIsDown` (`critical`): Dịch vụ Thanos Compactor ngừng chạy.
* `ThanosQueryIsDown` (`critical`): Dịch vụ Thanos Querier ngừng chạy (làm gián đoạn Grafana, Pyrra và Robusta).
* `ThanosStoreIsDown` (`critical`): Dịch vụ Thanos Store Gateway ngừng chạy (không đọc được dữ liệu lịch sử trên MinIO).
* `ThanosStoreGrpcErrorRate` (`warning`): Giao tiếp gRPC giữa Querier và Store Gateway phát sinh lỗi.
* `ThanosCompactBucketHighOperationFailures` (`warning`): Compactor gặp lỗi khi đọc/ghi lên bucket `thanos` của MinIO.
* `ThanosCompactorHighCompactionFailures` (`warning`): Quá trình nén block dữ liệu lịch sử của Compactor bị thất bại nhiều lần.

#### Nhóm 7: `cert-manager-rules` — Giám sát vòng đời chứng chỉ mTLS (3 alerts)
Tệp cấu hình: [`07-cert-manager-rules.yaml`](../../deploy/platform/observability/prometheus/rules/07-cert-manager-rules.yaml)

* `CertManagerCertExpirySoon` (`warning`): Chứng chỉ mTLS sắp hết hạn mà chưa được tự động gia hạn.
* `CertManagerCertNotReady` (`critical`): Chứng chỉ không ở trạng thái `Ready=True` (có thể làm đứt kết nối mTLS giữa Spoke và Hub).
* `CertManagerHittingRateLimits` (`critical`): `cert-manager` bị chạm giới hạn tần suất cấp phát chứng chỉ.

#### Nhóm 8: `opentelemetry-collector-rules` — Tự giám sát đường ống OTel (7 alerts)
Tệp cấu hình: [`08-opentelemetry-collector-rules.yaml`](../../deploy/platform/observability/prometheus/rules/08-opentelemetry-collector-rules.yaml)

* `OpentelemetryCollectorDown` (`critical`): OTel Edge hoặc Hub Gateway ngừng hoạt động (dùng để ức chế 3 cảnh báo nghẽn/rớt dữ liệu bên dưới).
* `OpentelemetryCollectorFlapping` (`critical`): OTel Collector liên tục khởi động lại hoặc mất kết nối chập chờn.
* `OtelCollectorQueueIsFillingUp` (`warning`): Hàng đợi xuất dữ liệu (exporter queue) của Collector đầy dần do Hub hoặc mạng WAN chậm.
* `OtelCollectorDataDropped` (`warning`): Collector bắt đầu phải hủy bớt dữ liệu telemetry do quá tải.
* `OtelCollectorReceiverRefusedData` (`critical`): Bộ nhận dữ liệu (receiver) từ chối tiếp nhận telemetry mới do hết bộ nhớ (`memory_limiter` kích hoạt).
* `OpentelemetryCollectorHighMemoryUsage` (`warning`): Mức tiêu thụ RAM của OTel Collector vượt ngưỡng cảnh báo.
* `OtelCollectorMemoryHigh` (`warning`): Cảnh báo bổ sung về áp lực bộ nhớ trên pipeline xử lý của Collector.

### 8.2. Pyrra SLO-as-Code & Cơ chế Tự động Sinh Rules

* **Giải thích khái niệm (SLI, SLO, Error Budget, Burn Rate):**
  * **SLI (Service Level Indicator):** Thước đo thực tế (ví dụ: tỷ lệ request không bị lỗi HTTP 5xx, hoặc tỷ lệ request phản hồi dưới `500ms`).
  * **SLO (Service Level Objective):** Cam kết mục tiêu trong một cửa sổ thời gian (ví dụ: đạt `99.5%` trong `28d`).
  * **Error Budget (Ngân sách lỗi):** Phần sai số được phép ($100\% - 99.5\% = 0.5\%$). Thay vì báo động mỗi khi có 1 lỗi lẻ tẻ, kỹ thuật SRE đo **Burn Rate** (tốc độ đốt cháy ngân sách lỗi): nếu hệ thống đang đốt ngân sách nhanh gấp 14.4 lần bình thường, ngân sách của cả tháng sẽ cạn sạch chỉ trong vài giờ — lúc đó cảnh báo khẩn cấp mới được phát ra.
* **Triển khai Pyrra (`v0.10.2`):** Cấu hình tại [`deploy/platform/slo/pyrra/values.yaml`](../../deploy/platform/slo/pyrra/values.yaml), trỏ `prometheusUrl` tới Thanos Querier (`:9090`), bật `genericRules.enabled: true` và giữ chế độ `PrometheusRule` CRD (`configMapMode.enabled: false`).
* **6 đối tượng `ServiceLevelObjective` chia thành 2 Pattern tại [`teastore-slos.yaml`](../../deploy/platform/slo/pyrra/slos/teastore-slos.yaml):**
  * **Pattern A — 4 SLO đơn lẻ theo cặp `(cluster, service)` (đặt `alerting.disabled: true`):**
    1. `teastore-webui-aws-availability` (Target `99.5%` / `28d` dựa trên `traces_spanmetrics_calls_total`).
    2. `teastore-webui-aws-latency` (Target `95%` $\le 500\text{ ms}$ / `28d` dựa trên `traces_spanmetrics_duration_milliseconds_bucket{le="500"}`).
    3. `teastore-persistence-azure-availability` (Target `99.5%` / `28d`).
    4. `teastore-persistence-azure-latency` (Target `95%` $\le 500\text{ ms}$ / `28d`).
    * *Lý do tắt alerting ở Pattern A:* Khi bật `--generic-rules` mà không có `grouping`, nếu bật alerting sẽ gây trùng lặp cảnh báo và làm mất nhãn `k8s_cluster_name`/`service_name`. Do đó Pattern A chuyên trách cung cấp số liệu cho dashboard Grafana `03-slos` và `04-slo-detail`.
  * **Pattern B — 2 Grouped SLOs đa cụm (bật alerting đầy đủ):**
    5. `teastore-mesh-availability-grouped` (Target `99.5%` / `28d`, `grouping: [k8s_cluster_name, service_name]`).
    6. `teastore-mesh-latency-grouped` (Target `95%` $\le 500\text{ ms}$ / `28d`, `grouping: [k8s_cluster_name, service_name]`).
    * *Lý do:* Nhờ khai báo `grouping`, cả 2 nhãn `k8s_cluster_name` và `service_name` được bảo toàn nguyên vẹn khi cảnh báo chảy qua Alertmanager tới Robusta.
* **Cơ chế tự động sinh rules của Pyrra Operator:** Khi người dùng tạo một CRD `ServiceLevelObjective`, **Pyrra Operator sẽ tự động biên dịch và sinh ra một `PrometheusRule` CRD tương ứng** trong Kubernetes, bao gồm **2 loại rules**:
  1. **Recording Rules (Quy tắc tính toán trước):** Tự động tạo các biểu thức PromQL tính tỷ lệ lỗi và độ trễ trên các cửa sổ trượt (`5m`, `30m`, `1h`, `2h`, `6h`, `1d`, `4d`, `28d`), cộng thêm bộ chỉ số tổng quát (`pyrra_availability`, `pyrra_requests_total`, `pyrra_errors_total` nhờ cờ `genericRules.enabled: true`) để Grafana truy vấn tức thì.
  2. **Multi-Window Multi-Burn-Rate Alerting Rules (`ErrorBudgetBurn`):** Đối với các SLO bật alerting (Pattern B), Pyrra tự động sinh ra **4 quy tắc cảnh báo `ErrorBudgetBurn`** theo chuẩn Google SRE Workbook (kết hợp đồng thời cả cửa sổ ngắn và cửa sổ dài để tránh báo giả khi lỗi đã tự phục hồi):
     * **Fast Burn (`14.4x`):** Kiểm tra đồng thời cửa sổ `5m` và `1h` $\rightarrow$ mức `critical`.
     * **Medium-Fast Burn (`6x`):** Kiểm tra đồng thời cửa sổ `30m` và `6h` $\rightarrow$ mức `critical`.
     * **Slow Burn (`3x`):** Kiểm tra đồng thời cửa sổ `2h` và `1d` $\rightarrow$ mức `warning`.
     * **Very Slow Burn (`1x`):** Kiểm tra đồng thời cửa sổ `6h` và `4d` $\rightarrow$ mức `warning`.

### 8.3. Alertmanager (`v0.35.1`): Grouping, Routing & 4 Inhibit Rules

Cấu hình tại [`deploy/platform/alerting/alertmanager/values.yaml`](../../deploy/platform/alerting/alertmanager/values.yaml), bật cờ `utf8-strict-mode` để tương thích với các nhãn định danh OTel:

* **Gom nhóm (`group_by`):** Gom tất cả các cảnh báo có chung `["alertname", "k8s_cluster_name", "service_name"]` thành một nhóm duy nhất trước khi gửi webhook.
* **Phân tuyến (`routes`):**
  * `Watchdog` và `InfoInhibitor` $\rightarrow$ chuyển vào receiver `null` (bỏ qua).
  * `severity = "critical"` $\rightarrow$ chuyển gấp tới `robusta-webhook` (`group_wait: 15s`, `group_interval: 1m`, `repeat_interval: 1h`).
  * `severity = "warning"` $\rightarrow$ chuyển tới `robusta-webhook` (`group_wait: 30s`, `group_interval: 5m`, `repeat_interval: 4h`).
* **4 Luật triệt tiêu chống bão cảnh báo (`inhibit_rules`):** Khi một lỗi gốc (root cause) xảy ra, Alertmanager tự động **im lặng** các cảnh báo hệ quả đi kèm:
  1. `severity = "critical"` ức chế `severity = "warning"` có cùng `alertname`, `k8s_cluster_name`, `service_name`.
  2. `KubernetesNodeNotReady` (`critical`) ức chế `KubernetesPodCrashLooping`, `KubernetesPodNotHealthy`, `KubernetesDeploymentReplicasMismatch` trên cùng `k8s_cluster_name`.
  3. `MysqlDown` ức chế 5 cảnh báo ngưỡng phụ thuộc của MySQL (`MysqlTooManyConnections`, `MysqlHighThreadsRunning`, `MysqlSlowQueries`, `MysqlHighLockWaits`, `MysqlInnodbBufferPoolFull`) trên cùng `k8s_cluster_name`.
  4. `OpentelemetryCollectorDown` ức chế `OtelCollectorQueueIsFillingUp`, `OtelCollectorDataDropped`, `OtelCollectorReceiverRefusedData` trên cùng `k8s_cluster_name` và `instance`.

![Pyrra Auto-Generated Rules, 59 Static Rules & Alertmanager](../diagrams/08_Pyrra_SLO_Alertmanager.png)
*Hình 12: Cơ chế Pyrra tự động biên dịch SLO, 59 Prometheus Rules và bộ lọc chống bão cảnh báo Alertmanager.*

### 8.4. Robusta Smart Alerting (`0.53.0`), Telegram ChatOps & Auto-Remediation

Alertmanager chỉ gửi thông báo văn bản thô. **Robusta** đóng vai trò bộ máy làm giàu sự cố (Incident Enrichment Engine) cấu hình tại [`deploy/platform/alerting/robusta/values.yaml`](../../deploy/platform/alerting/robusta/values.yaml):

* **Kiến trúc 2 thành phần:**
  * `robusta-runner`: Nhận webhook từ Alertmanager tại `http://robusta-runner.monitoring.svc.cluster.local/api/alerts` (Service port `80` $\rightarrow$ `5000`), truy vấn ngược về Thanos Querier (`:9090`) và thực thi các Playbooks.
  * `kubewatch` (`v2.16.1`): Lắng nghe trực tiếp luồng sự kiện từ Kubernetes API của cụm Hub.
* **Chuẩn hóa nhãn (`alertRelabel`):** Tự động ánh xạ các nhãn theo chuẩn OTel (`k8s_pod_name`, `k8s_namespace_name`, `k8s_deployment_name`, `k8s_node_name`) sang nhãn Kubernetes chuẩn (`pod`, `namespace`, `deployment`, `node`) để các enricher nhận diện chính xác tài nguyên.
* **Chi tiết toàn bộ 9 `customPlaybooks` (Tách biệt Hub vs. Spoke):**
  Vì `robusta-runner` đặt tại `hub-k3d` nên chỉ có quyền truy cập trực tiếp Kubernetes API của cụm Hub; đối với các sự cố xảy ra trên `aws-k3d` hoặc `azure-k3d`, Robusta truy vấn ngược dữ liệu lịch sử qua **Thanos Querier**. Mỗi playbook được thiết kế cho một tình huống cụ thể:

  1. **`K3dNodeRestartCrashLoopSilencer`** *(Hub-only)*:
     * *Trigger:* `KubernetesPodCrashLooping` hoặc `KubePodCrashLooping` với phạm vi `k8s_cluster_name=hub-k3d`.
     * *Hành động:* Chạy `node_restart_silencer` (`post_restart_silence: 600`), tự động tạm im lặng cảnh báo trong 10 phút nếu node Hub vừa khởi động lại, tránh báo giả trong lúc các Pod đang phục hồi.
  2. **`PyrraErrorBudgetBurnEnrichment`** *(Mọi cụm — Hub & Spokes)*:
     * *Trigger:* Cảnh báo `ErrorBudgetBurn` phát sinh từ Pyrra Pattern B.
     * *Hành động:* Dùng `graph_enricher` vẽ đồ thị Thanos 30 phút qua; gắn nút bấm `button_enricher` mở thẳng dashboard `04-slo-detail` với tham số `var-cluster` và `var-service`; dùng `template_enricher` chèn link tới `06-events` và câu truy vấn LogQL Structured Metadata.
  3. **`HubWorkloadEnrichment`** *(Hub-only)*:
     * *Trigger:* `KubernetesPodCrashLooping`, `KubernetesContainerOomKiller`, hoặc `OtelCollectorDataDropped` trên `k8s_cluster_name=hub-k3d`.
     * *Hành động:* Gọi thẳng Hub K8s API để đính kèm **container logs** (`logs_enricher`), **Pod events** (`pod_events_enricher`), kèm đường dẫn `06-events` và mẫu câu LogQL lọc theo `k8s_pod_name`.
  4. **`SpokePodAlertEnrichment`** *(Spoke `aws-k3d|azure-k3d`)*:
     * *Trigger:* `KubernetesPodCrashLooping` hoặc `KubernetesContainerOomKiller` trên `k8s_cluster_name=aws-k3d|azure-k3d`.
     * *Hành động:* Thay vì gọi K8s API (không khả dụng từ Hub), dùng `alert_graph_enricher` truy vấn Thanos vẽ ảnh đồ thị `k8s_pod_memory_working_set_bytes` trong 30 phút gần nhất, kèm link `06-events` và câu LogQL.
  5. **`SpokeInfraAlertEnrichment`** *(Spoke `aws-k3d|azure-k3d`)*:
     * *Trigger:* `OtelCollectorDataDropped` hoặc `MysqlDown` trên `aws-k3d` hoặc `azure-k3d`.
     * *Hành động:* Chạy `graph_enricher` vẽ biểu thức PromQL của alert từ Thanos trong 30 phút, đồng thời chèn link tới cả `06-events` và `08-database` (đặc biệt hữu ích khi điều tra lỗi MySQL trên Azure).
  6. **`HubK8sWarningEvents`** *(Hub `kubewatch`)*:
     * *Trigger:* `on_kubernetes_warning_event` trong namespace `monitoring` (loại trừ sự kiện `FailedScheduling`).
     * *Hành động:* Chạy `event_report` gửi ngay thông báo khi có bất thường cấp Kubernetes Event tại Hub.
  7. **`HubPodOomKilledEvent`** *(Hub `kubewatch`)*:
     * *Trigger:* `on_pod_oom_killed` trong namespace `monitoring`.
     * *Hành động:* Chạy `pod_oom_killer_enricher` tổng hợp thông tin container bị tràn RAM ngay tại thời điểm xảy ra sự cố.
  8. **`OomKilledAutoRemediateEnrichment`** *(Mọi cụm)*:
     * *Trigger:* `KubernetesContainerOomKiller`.
     * *Hành động:* Chèn hướng dẫn kích hoạt quy trình tự động khắc phục [`auto-remediate.yml`](../../.github/workflows/auto-remediate.yml) thông qua sự kiện `repository_dispatch: k8s-incident` để tự động tạo Pull Request nâng giới hạn `limits.memory` của container gặp sự cố lên tối đa **`2048Mi`**.
  9. **`DefaultPrometheusGraphEnrichment`** *(Catch-all — Mọi cụm)*:
     * *Trigger:* Mọi `on_prometheus_alert` khác chưa có playbook riêng.
     * *Hành động:* Luôn chạy `graph_enricher` truy vấn Thanos vẽ ảnh đồ thị trong 30 phút để không một cảnh báo nào bị thiếu ngữ cảnh trực quan.

* **Telegram Sink (`main_telegram_sink`) & Đính kèm ảnh đồ thị:**
  * Cấu hình `send_files: true` (kèm `TELEGRAM_BOT_TOKEN` và `TELEGRAM_CHAT_ID` nạp từ Secret `robusta-secrets`) cho phép Robusta **đính kèm trực tiếp tệp ảnh PNG biểu đồ PromQL/Memory được render từ Thanos** vào ngay trong tin nhắn cảnh báo gửi tới Telegram.
  * Mỗi tin nhắn còn chứa nút bấm/đường dẫn sâu (deep-link) tới Grafana `http://localhost:3000` và câu truy vấn LogQL Structured Metadata dựng sẵn, giúp kỹ sư vận hành nắm bắt ngay diễn biến sự cố trên điện thoại. Các cảnh báo nhiễu `Watchdog` và `InfoInhibitor` được loại trừ hoàn toàn khỏi Telegram Sink.

![Robusta 9 Playbooks, Thanos PNG Enrichment & Auto-Remediation](../diagrams/09_Robusta_Telegram_AutoRemediate.png)
*Hình 13: Kiến trúc Robusta 9 Playbooks (Hub vs. Spoke), gửi ảnh đồ thị PNG qua Telegram và Auto-Remediation.*

---

## 9. Domain 7: Workload Benchmark (TeaStore), Load Generation (Locust) & Chaos Engineering

### 9.1. Ứng dụng Benchmark TeaStore (`1.4.1`) phân tán xuyên cụm

TeaStore là bộ ứng dụng thương mại điện tử mẫu do nhóm nghiên cứu SPEC RG phát triển, gồm 6 microservice Java và 1 cơ sở dữ liệu MySQL. Để mô phỏng kiến trúc phân tán liên đám mây thực tế, 7 thành phần này được tách đôi giữa `aws-k3d` và `azure-k3d`:

* **Trên `aws-k3d` ([`deploy/workloads/teastore/aws-spoke/kustomization.yaml`](../../deploy/workloads/teastore/aws-spoke/kustomization.yaml)):** Chạy tầng giao diện và nghiệp vụ:
  * `teastore-webui`: Giao diện web chính phục vụ người dùng tại cổng `:8080` (ánh xạ ra host `http://localhost:8080/tools.descartes.teastore.webui/`).
  * `teastore-auth`: Dịch vụ xác thực đăng nhập và quản lý phiên/giỏ hàng.
  * `teastore-image`: Dịch vụ xử lý và cung cấp hình ảnh sản phẩm.
  * `teastore-recommender`: Dịch vụ gợi ý sản phẩm trà liên quan.
  * `teastore-registry`: Dịch vụ đăng ký và khám phá dịch vụ nội bộ, mở NodePort `:30080` để dịch vụ từ Azure có thể đăng ký sang.
* **Trên `azure-k3d` ([`deploy/workloads/teastore/azure-spoke/kustomization.yaml`](../../deploy/workloads/teastore/azure-spoke/kustomization.yaml)):** Chạy tầng dữ liệu:
  * `teastore-persistence`: Dịch vụ truy xuất dữ liệu (Data Access Layer), mở NodePort `:31111` để các dịch vụ trên AWS gọi sang.
  * `teastore-db`: Cơ sở dữ liệu MySQL (`:3306`) chạy dạng StatefulSet lưu trữ danh mục sản phẩm, tài khoản và đơn hàng.
* **Luồng giao tiếp liên cụm:** Các dịch vụ trên AWS giao tiếp nội bộ với `teastore-registry:8080`, nhưng mỗi khi cần đọc/ghi dữ liệu nghiệp vụ, `webui`, `auth` và `recommender` phải gọi xuyên qua mạng WAN mô phỏng (`tc netem`) tới `k3d-azure-k3d-serverlb:31111`. Ngược lại, `teastore-persistence` trên Azure tự động đăng ký dịch vụ về AWS qua `k3d-aws-k3d-server-0:30080`. Nhờ đó, mọi giao dịch người dùng đều tạo ra các **distributed trace xuyên cụm** hoàn chỉnh.

### 9.2. Sinh tải Locust (`2.24.0`) & Kiểm thử hỗn loạn (Chaos Engineering)

* **Locust ([`deploy/workloads/teastore/loadgen/locustfile.py`](../../deploy/workloads/teastore/loadgen/locustfile.py) & [`tests/locust/`](../../tests/locust/locustfile.py)):** Công cụ kiểm thử tải viết bằng Python mô phỏng đồng thời nhiều người dùng ảo thực hiện chuỗi hành vi thực tế: truy cập trang chủ, duyệt danh mục sản phẩm trà, đăng nhập, xem trang chi tiết kèm gợi ý sản phẩm, thêm hàng vào giỏ và thanh toán.
* **Chaos Engineering ([`tests/chaos/README.md`](../../tests/chaos/README.md)):** Để chứng minh hệ thống giám sát hoạt động hiệu quả khi có sự cố thật, dự án tích hợp bộ công cụ tiêm lỗi tại [`scenarios.json`](../../tests/chaos/scenarios.json) và [`FaultAgent.java`](../../tests/chaos/java/FaultAgent.java) (tiêm độ trễ $\ge 1500\text{ ms}$, lỗi HTTP 500, lỗi kết nối) đi kèm các script đánh giá tự động (`run_live.py`, `run_service_faults.py`, `test_live_evaluation.py`, `test_missing_data.py`, `test_streaming.py`). Bộ kiểm thử này xác nhận OTel Edge Collector giữ lại đủ 100% trace lỗi/chậm, Pyrra tính đúng tốc độ đốt Error Budget và Robusta gửi cảnh báo chính xác về Telegram.

---

## 10. Domain 8: CI/CD & Offline Validation Gates (`Makefile`, `.github/workflows/`)

Mọi thay đổi mã nguồn trước khi hợp nhất (merge) hoặc triển khai đều phải vượt qua **4 cổng kiểm định (Validation Gates)** trong [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), đồng bộ 1:1 với lệnh `make validate` chạy ngoại tuyến trên máy cá nhân:

1. **Job 1 — `lint-and-security` (Kiểm tra cú pháp & Bảo mật tĩnh):**
   * `yamllint`: Kiểm tra chuẩn thụt lề, cú pháp YAML cho toàn bộ `.github/` và `deploy/` theo cấu hình `.yamllint.yaml`.
   * `infra/scripts/ci_helpers.py check-secrets`: Quét chống rò rỉ `Secret` dạng văn bản thuần trong kho mã nguồn Git và kiểm tra cấu trúc hợp lệ của các `SealedSecret`.
   * `Trivy` (`v0.76.2`): Quét toàn bộ mã nguồn tìm lỗ hổng bảo mật (`vuln`), lộ khóa bí mật (`secret`) và sai sót cấu hình hạ tầng (`misconfig`), chặn ngay nếu có lỗi mức `HIGH` hoặc `CRITICAL`.
   * `Zizmor` (`1.22.0`): Phân tích bảo mật tĩnh cho chính các tệp GitHub Actions workflows (bổ sung bởi [`scorecard.yml`](../../.github/workflows/scorecard.yml) đánh giá bảo mật chuỗi cung ứng theo chuẩn OpenSSF Scorecard).
2. **Job 2 — `python-tests-and-otel` (Kiểm thử Python, Chaos & OTel Schema):**
   * `pytest tests/scripts/`: Chạy bộ kiểm thử đơn vị xác minh logic của `cli.py`, tính nhất quán của ma trận phiên bản (`test_version_matrix.py`), cấu hình observability (`test_observability_configs.py`), đối chiếu schema–dashboard (`test_schema_dashboard_mapping.py`), kiểm tra `seal-secrets` và workloads/policies.
   * `unittest tests/chaos/test_live_evaluation.py`: Kiểm thử logic đánh giá kịch bản chaos.
   * `tests/scripts/validate_otel_rules.py --check`: Xác minh tính nhất quán giữa pipeline OTel Collector và các quy tắc Prometheus/Alert.
   * `otel/weaver:v0.28.0`: Kiểm tra các mô hình dữ liệu telemetry trong `schemas/` tuân thủ chặt chẽ chuẩn OTel Semantic Conventions.
3. **Job 3 — `kustomize-and-rules` (Kiểm định Kustomize, Schema K8s, Kyverno & Alert Rules):**
   * Render toàn bộ **17 Kustomize targets** và kiểm định cấu trúc tài nguyên theo chuẩn Kubernetes `1.37.2` bằng **`Kubeconform` (`v0.8.0`)** ở chế độ `-strict`.
   * Chạy **`Kyverno CLI` (`v1.20.0`)** offline áp dụng 5 `ValidatingPolicy` + 2 `PolicyException` lên toàn bộ manifest đã render.
   * Trích xuất trường `.spec` của toàn bộ `PrometheusRule` (từ 8 file static rules và Pyrra) bằng `ci_helpers.py extract-prom-rules` để kiểm tra cú pháp PromQL bằng **`promtool`** (`v3.16.0`).
   * Trích xuất cấu hình Alertmanager bằng `ci_helpers.py extract-alertmanager` và kiểm tra tính hợp lệ (với cờ `--enable-feature="utf8-strict-mode"`) bằng **`amtool`** (`v0.35.1`).
4. **Job 4 — `helm-validation` (Kiểm định toàn bộ 11 Helm Charts):**
   * Chạy `helm lint` và `helm template` kết hợp với các tệp `values.yaml` cho cả 11 Helm charts được cache trong `.cache/charts/`.
   * Đưa toàn bộ YAML sinh ra từ 11 chart qua `Kubeconform` (`1.37.2`) và `Kyverno CLI` (`v1.20.0`) để đảm bảo ngay cả các thành phần bên thứ ba cũng tuân thủ đầy đủ chính sách bảo mật của hệ thống.

![4-Gate Validation Pipeline (ci.yml & make validate)](../diagrams/10_CICD_Validation_Gates.png)
*Hình 14: Quy trình 4 Validation Gates tự động trong `ci.yml` và `make validate`.*

### 10.2. Các Workflow Tự động hóa Vận hành & Bảo mật Bổ sung

Bên cạnh pipeline kiểm định chính [`ci.yml`](../../.github/workflows/ci.yml), thư mục `.github/workflows/` còn duy trì 3 quy trình tự động hóa chuyên biệt:

* **[`deploy-local.yml`](../../.github/workflows/deploy-local.yml) (Triển khai tự động trên Self-Hosted Runner):**
  * Cho phép đẩy code lên nhánh chính hoặc kích hoạt thủ công để tự động chạy lại kịch bản triển khai cục bộ (`make deploy`) ngay trên máy trạm đang chạy 3 cụm `k3d`, đóng vai trò cầu nối Push-based CD thay cho Argo CD controller.
* **[`auto-remediate.yml`](../../.github/workflows/auto-remediate.yml) (Tự động tạo Pull Request khắc phục OOMKilled):**
  * Lắng nghe sự kiện `repository_dispatch` (`k8s-incident`) khi Robusta phát hiện `KubernetesContainerOomKiller`.
  * Tự động cập nhật cấu hình tăng giới hạn `limits.memory` cho container bị tràn RAM (tối đa lên tới `2048Mi`) và mở một Pull Request mới thay vì sửa trực tiếp vào nhánh chính, giúp kỹ sư kiểm soát thay đổi qua đầy đủ 4 cổng kiểm định của `ci.yml` trước khi hợp nhất.
* **[`scorecard.yml`](../../.github/workflows/scorecard.yml) (Đánh giá bảo mật chuỗi cung ứng OpenSSF Scorecard):**
  * Định kỳ rà soát các thực hành bảo mật của kho mã nguồn (như ghim SHA cho GitHub Actions, quyền hạn tối thiểu `permissions: {}`, chính sách nhánh và rà soát lỗ hổng).

---

## 11. Bảng Tổng hợp Công nghệ, Phiên bản & Chiến lược Ngân sách 20 GB RAM

### 11.1. Ma trận Phiên bản Ghim cứng (Pinned Version Matrix)

Mọi phiên bản công cụ và chart dưới đây được đồng bộ với [`infra/README.md`](../../infra/README.md); tuyệt đối không sử dụng tag `:latest`:

| Nhóm | Thành phần / Công cụ | Phiên bản / Chart / Digest đã ghim | Vị trí triển khai |
| :--- | :--- | :--- | :--- |
| **Cluster & Mạng** | `k3s` / `k3d` / `netshoot` | `rancher/k3s:v1.37.2-k3s1` / `v5.6.0` / `nicolaka/netshoot:v0.13` | `hub-k3d`, `aws-k3d`, `azure-k3d` |
| **Security & PKI** | `cert-manager` | `v1.21.3` (chart `v1.21.3`) | `hub-k3d` / `cert-manager` |
| **Security & PKI** | `Bitnami Sealed Secrets` | `0.41.2` (chart `2.22.0`) | `hub-k3d`, `azure-k3d` / `kube-system` |
| **Security & Policy** | `Kyverno` & `Kyverno CLI` | `v1.20.0` (chart `3.10.0`), `kyverno-cli:v1.20.0` | Offline CI / `make validate` |
| **Object Storage** | `MinIO` & `mc` (`Chainguard`) | `cgr.dev/chainguard/minio@sha256:379194...` & `minio-client@sha256:7ef915...` | `hub-k3d` / `storage` |
| **Telemetry** | `OTel Collector Contrib` | `otel/opentelemetry-collector-contrib:0.166.0` | All 3 clusters / `monitoring` |
| **Telemetry** | `OTel Java Agent` & `Weaver` | `2.34.0` & `otel/weaver:v0.28.0` (SemConv `v1.45.0`) | Spokes (`teastore`) & CI (`schemas/`) |
| **Observability** | `Prometheus` (`kube-prometheus-stack`) | `prom/prometheus:v3.16.0` (chart `94.4.1`) | `hub-k3d` / `monitoring` |
| **Observability** | `Thanos` | `quay.io/thanos/thanos:v0.42.0` (chart `17.3.1`) | `hub-k3d` / `monitoring` |
| **Observability** | `Grafana Loki` & `Tempo` | `loki:3.7.11` (chart `7.7.0`) & `tempo:2.9.0` (chart `1.24.4`) | `hub-k3d` / `monitoring` |
| **Observability** | `Grafana` & `k8s-sidecar` | `grafana:13.3.2` + `k8s-sidecar:2.14.3` (chart `10.5.15`) | `hub-k3d` / `monitoring` |
| **SLO & Alerting** | `Pyrra` / `Alertmanager` | `v0.10.2` (chart `1.16.1`) / `v0.35.1` (chart `2.5.3`) | `hub-k3d` / `monitoring` |
| **SLO & Alerting** | `Robusta` & `kubewatch` | `0.53.0` (chart `0.53.0`) & `v2.16.1` | `hub-k3d` / `monitoring` |
| **Benchmark & CI** | `TeaStore` / `Locust` / `Helm` / `Kubeconform` / `Trivy` / `Zizmor` | `1.4.1` / `2.24.0` / `3.17.3` / `v0.8.0` / `0.76.2` / `1.22.0` | Spokes / Host / CI |

### 11.2. Tóm tắt Chiến lược Tối ưu Ngân sách 20 GB RAM

Để vận hành ổn định đồng thời 3 cụm `k3d`, toàn bộ stack quan sát, MinIO, hệ thống cảnh báo thông minh và TeaStore trong giới hạn 20 GB RAM, kiến trúc áp dụng 5 nguyên tắc tối ưu hóa thực dụng:

1. **Loại bỏ Controller tiêu tốn RAM ở runtime:** Triển khai trực tiếp qua `deploy.sh` thay cho Argo CD controller, và kiểm tra Kyverno CEL ngoại tuyến qua `kyverno-cli` thay vì chạy live admission controller trong cụm.
2. **Tập trung hóa PKI tại Hub:** Chỉ chạy `cert-manager` trên `hub-k3d` và dùng `sync-certs` sao chép TLS Secrets sang 2 Spoke.
3. **Lọc & Tail-Sampling tại biên:** Giảm ~80% lượng trace bình thường ngay tại Spoke Edge Collector trước khi đẩy qua WAN, giúp giảm mạnh tải RAM/CPU của Hub Gateway, Tempo và MinIO.
4. **Giới hạn JVM & Bộ nhớ đệm chặt chẽ:** Ép OTel Java Agent dùng `-Xms64m -Xmx192m`, giới hạn `index-cache-size=128MB` và `chunk-pool-size=256MB` cho Thanos Store Gateway, tắt `queryFrontend` của Thanos, và giới hạn lưu trữ cục bộ TSDB của Prometheus/Tempo ở mức `24h`.
5. **Bắt buộc `resources.requests` và `limits`:** Kiểm soát chặt chẽ qua chính sách `require-resource-limits` để ngăn chặn một container gặp sự cố làm tràn bộ nhớ toàn cụm.

---

## 12. Hành trình End-to-End của một Sự cố & Danh mục Sơ đồ Chuyên sâu

### 12.1. Ví dụ trực quan: Chuyện gì xảy ra khi một truy vấn bị chậm hoặc lỗi?

Để kết nối toàn bộ 7 domain vừa phân tích, hãy hình dung hành trình từ lúc người dùng gặp lỗi cho đến khi thông báo hiện lên màn hình Telegram của kỹ sư trực ban:

1. **Sinh tải & Phát sinh giao dịch:** Locust (`:8080`) gửi yêu cầu đặt hàng tới `teastore-webui` trên `aws-k3d`.
2. **Xử lý xuyên cụm qua WAN:** `teastore-webui` gọi qua mạng Docker `172.28.0.0/16` (chịu suy hao `10ms` / `2ms` / `0.1%` từ `tc netem`) sang `teastore-persistence` (`k3d-azure-k3d-serverlb:31111`) trên `azure-k3d`, và `teastore-persistence` truy vấn `teastore-db` (MySQL `:3306`).
3. **Ghi nhận tự động (Zero-Code):** OTel Java Agent `2.34.0` gắn trong cả 2 dịch vụ tự động truyền `traceparent` qua HTTP header, đo thời gian xử lý (giả sử bị chậm $\ge 1500\text{ ms}$ hoặc gặp lỗi HTTP 500) và đẩy span/log về `otel-collector-spoke` tại từng cụm.
4. **Lọc & Giữ lại tại biên (Edge Filtering):** Spoke OTel Edge Collector bỏ qua các request `/isready` vô nghĩa, nhưng vì trace này có lỗi/chậm $\ge 1500\text{ ms}$, bộ `tail_sampling` giữ lại **100%** (thay vì bỏ 80% như trace bình thường), nén `gzip` và gửi qua đường hầm **mTLS 1.3** (dùng chứng chỉ cấp bởi `cert-manager` và đồng bộ qua `sync-certs`) về `hub-gateway.hub.multicloud.local:4317`.
5. **Chuẩn hóa & Dẫn xuất tại Hub:** OTel Hub Gateway chuẩn hóa nhãn (`cloud.provider=aws/azure`), cập nhật metric `traces_service_graph_request_total` và `traces_spanmetrics_*` tại `:8889`, rồi đẩy trace vào **Tempo** và log vào **Loki** (cả hai lưu trên **MinIO**).
6. **Tính toán Burn Rate & Phát hiện vi phạm:** **Prometheus** scrape `:8889`. **Pyrra** liên tục chạy các Recording Rules do nó tự sinh từ `teastore-mesh-latency-grouped` và `teastore-mesh-availability-grouped`; khi tốc độ đốt ngân sách lỗi vượt ngưỡng (`14.4x` hoặc `6x`), quy tắc `ErrorBudgetBurn` chuyển sang trạng thái `Firing`.
7. **Gom nhóm & Triệt tiêu nhiễu:** **Alertmanager** nhận cảnh báo, gom nhóm theo `[alertname, k8s_cluster_name, service_name]`, kiểm tra 4 `inhibit_rules` (đảm bảo không phải lỗi dây chuyền từ `KubernetesNodeNotReady` hay `MysqlDown`), rồi đẩy webhook tới `robusta-runner` tại `/api/alerts`.
8. **Làm giàu & Gửi ChatOps:** `robusta-runner` ánh xạ nhãn qua `alertRelabel`, khớp với playbook `PyrraErrorBudgetBurnEnrichment`, gọi **Thanos Querier** (`:9090`) vẽ ảnh đồ thị PNG 30 phút gần nhất, gắn nút bấm mở thẳng Grafana `04-slo-detail`, kèm link `06-events` và câu truy vấn LogQL Structured Metadata, rồi gửi trọn vẹn qua `main_telegram_sink` (`send_files: true`) tới kênh **Telegram**.
9. **Khắc phục (Nếu là OOMKilled):** Nếu sự cố là `KubernetesContainerOomKiller`, playbook `OomKilledAutoRemediateEnrichment` cung cấp sẵn chỉ dẫn kích hoạt `.github/workflows/auto-remediate.yml` để tự động tạo Pull Request nâng `limits.memory` lên tối đa `2048Mi`, và mọi thay đổi khi đẩy lên Git đều được **4 Jobs trong `ci.yml`** (`Kubeconform`, `Kyverno CLI`, `promtool`, `amtool`, `Trivy`, `Zizmor`, `Weaver`) kiểm định tự động trước khi triển khai lại qua `deploy.sh`.

### 12.2. Danh mục Toàn bộ 14 Sơ đồ Kiến trúc trong Tài liệu

Dưới đây là toàn bộ **14 sơ đồ kiến trúc** đã được thiết kế, kiểm định hình học và nhúng theo đúng thứ tự xuất hiện trong tài liệu:

| Hình | Tệp sơ đồ | Phạm vi & Công cụ minh họa | Vị trí |
| :---: | :--- | :--- | :--- |
| **Hình 1** | [`00_SystemArchitecture.png`](../diagrams/00_SystemArchitecture.png) | Kiến trúc tổng thể Multi-Cloud Hub-and-Spoke (`hub-k3d`, `aws-k3d`, `azure-k3d`) | Mục 1.2 |
| **Hình 2** | [`02_Helm_Kustomize_Delivery.png`](../diagrams/02_Helm_Kustomize_Delivery.png) | 11 Helm Charts (`values.yaml`) + 17 Kustomize Targets (`aws`/`azure`/`hub`) & 4 bước `deploy.sh` | Mục 2.4 |
| **Hình 3** | [`01_ClusterTopology_WAN.png`](../diagrams/01_ClusterTopology_WAN.png) | 3 cụm `k3d` trên `172.28.0.0/16`, CoreDNS `NodeHosts`, `netshoot` + `tc netem`, `infra/cli.py` | Mục 3.3 |
| **Hình 4** | [`03_CertManager_mTLS_PKI.png`](../diagrams/03_CertManager_mTLS_PKI.png) | `cert-manager` (`otel-root-ca` ECDSA P-256 $\rightarrow$ 3 Leaf Certs), `sync-certs`, mTLS 1.3 handshake | Mục 4.1 |
| **Hình 5** | [`04_Secrets_SOPS_SealedSecrets.png`](../diagrams/04_Secrets_SOPS_SealedSecrets.png) | `.env.enc` (`SOPS + age`) $\rightarrow$ giải mã RAM $\rightarrow$ `kubeseal` $\rightarrow$ `SealedSecret` $\rightarrow$ `Secret` | Mục 4.2 |
| **Hình 6** | [`05_Policy_Kyverno_NetworkPolicy.png`](../diagrams/05_Policy_Kyverno_NetworkPolicy.png) | 5 Kyverno `ValidatingPolicy` + 2 `PolicyException` (shift-left) & 7 `NetworkPolicy` Default-Deny | Mục 4.4 |
| **Hình 7** | [`06_Telemetry_OTel_Pipeline.png`](../diagrams/06_Telemetry_OTel_Pipeline.png) | OTel Java Agent $\rightarrow$ Spoke Edge (`filter/drop_noise`, `tail_sampling`) $\rightarrow$ Hub Gateway $\rightarrow$ Backends | Mục 5.3 |
| **Hình 8** | [`12_MinIO_Buckets_Raw_DataFlow.png`](../diagrams/12_MinIO_Buckets_Raw_DataFlow.png) | 9 pipelines trong Hub Gateway ghi vào `raw/otlp-raw/` vs `raw/otlp-normalized/` + chu kỳ `thanos`, `loki`, `tempo` | Mục 5.4 |
| **Hình 9** | [`11_Telemetry_Schema_Weaver.png`](../diagrams/11_Telemetry_Schema_Weaver.png) | Standard SemConv `v1.45.0` + 3 Custom Domains (`chaos`, `multicloud`, `teastore`) qua `otel/weaver` & `semconv.rego` | Mục 6.3 |
| **Hình 10** | [`13_Schema_BestPractices_CustomMetrics.png`](../diagrams/13_Schema_BestPractices_CustomMetrics.png) | Best Practices từ Client-Side/GenAI Schemas (`ref:`/`ref_group:`) & Trade-offs lọc Log/Span thành Custom Metrics | Mục 6.4 |
| **Hình 11** | [`07_Observability_Storage_Stack.png`](../diagrams/07_Observability_Storage_Stack.png) | Prometheus (24h) + Thanos (Sidecar/Store/Compactor `7d/30d/90d`/Query) + Loki + Tempo + Grafana 8 Dashboards | Mục 7.4 |
| **Hình 12** | [`08_Pyrra_SLO_Alertmanager.png`](../diagrams/08_Pyrra_SLO_Alertmanager.png) | 6 Pyrra SLOs $\rightarrow$ Recording & 4 mức `ErrorBudgetBurn` + 59 rules $\rightarrow$ Alertmanager Grouping & 4 Inhibit Rules | Mục 8.3 |
| **Hình 13** | [`09_Robusta_Telegram_AutoRemediate.png`](../diagrams/09_Robusta_Telegram_AutoRemediate.png) | Robusta (`runner` + `kubewatch`), `alertRelabel`, 9 Playbooks (Hub vs Spoke), PNG $\rightarrow$ Telegram & `auto-remediate.yml` | Mục 8.4 |
| **Hình 14** | [`10_CICD_Validation_Gates.png`](../diagrams/10_CICD_Validation_Gates.png) | 4 Jobs `ci.yml` & `make validate` (`yamllint`, `Trivy`, `Zizmor`, `pytest`, `Weaver`, `Kubeconform`, `Kyverno`, `promtool`, `amtool`) | Mục 10.1 |

### 12.3. Quy trình Khởi chạy & Kiểm tra nhanh từ đầu (Quick Start Commands)

Người mới tiếp cận mã nguồn có thể dựng và kiểm tra toàn bộ hệ thống theo đúng 5 lệnh chuẩn trong [`Makefile`](../../Makefile):

1. `make setup`: Tải sẵn Docker images đã ghim phiên bản, cache 11 Helm charts và OTel SemConv `v1.45.0`.
2. `make infra`: Dựng 3 cụm `k3d`, đồng bộ DNS `NodeHosts`, gắn `tc netem` WAN và nạp sẵn images vào cụm.
3. `make validate`: Chạy kiểm định offline toàn bộ YAML, Secrets, OTel Weaver, Kustomize, Helm, Kyverno, `promtool`, `amtool`.
4. `make deploy`: Thực thi 4 bước triển khai nền tảng, PKI, Storage, Observability, SLO/Alerting và TeaStore.
5. `make status`: Kiểm tra trạng thái Node, Pod, Service và thông số suy hao `tc netem` trên cả 3 cụm.

