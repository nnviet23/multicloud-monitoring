# Architecture Decision Record (ADR): Multi-Cloud Kubernetes Observability & DevSecOps Platform

> **Trạng thái:** Đã chốt (Approved — Hợp nhất P0, P1 & CI/CD 7+3 Stages)  
> **Mục đích:** Nguồn chân lý duy nhất (Single Source of Truth) về kiến trúc, bảo mật, telemetry, lưu trữ, cảnh báo và vận hành trước khi triển khai thực tế.  
> **Ngân sách phần cứng nguyên mẫu:** Workstation 20 GB RAM (`hub-k3d`, `aws-k3d`, `azure-k3d`).

---

## 1. Tổng quan & Kiến trúc Hệ thống

### 1.1. Bối cảnh & 4 Thách thức Cốt lõi

Trong chiến lược đa đám mây (Multi-Cloud), doanh nghiệp thường đặt các dịch vụ tương tác người dùng (Frontend, API Gateway, Recommendation Engine) trên **AWS** và tầng dữ liệu lõi (Persistence Layer, Relational Database) trên **Azure**. Mô hình này đặt ra **4 thách thức cốt lõi**:

1. **Phân mảnh dữ liệu quan sát (Telemetry Silos):** Metrics, Logs và Distributed Traces bị cô lập giữa các công cụ riêng lẻ (CloudWatch vs. Azure Monitor), làm mất khả năng truy vết đầu-cuối (end-to-end visibility) khi giao dịch xuyên ranh giới đám mây bị chậm hoặc lỗi.
2. **Chi phí băng thông & Nhiễu dữ liệu:** Truyền tải 100% telemetry thô (bao gồm health-check probes `/isready`, `/finished`, `/status`) gây lãng phí băng thông và phình to chi phí lưu trữ tại trung tâm.
3. **Nghịch lý Lấy mẫu & Độ chính xác SLO (Sampling vs. SLO Accuracy):** Nếu tính toán chỉ số cam kết chất lượng dịch vụ (SLI/SLO) trên tập trace đã qua `tail_sampling`, tỷ lệ lỗi và phân phối độ trễ sẽ bị bóp méo nghiêm trọng về mặt toán học.
4. **Ràng buộc tài nguyên phần cứng (20 GB RAM Budget):** Toàn bộ nguyên mẫu 3 cụm Kubernetes độc lập, đường ống OpenTelemetry, hệ lưu trữ S3 tách biệt, bộ máy SLO/Alerting/ChatOps và ứng dụng benchmark TeaStore phải vận hành ổn định trên một máy trạm giới hạn **20 GB RAM**.

### 1.2. Kiến trúc Tổng thể: Hub-and-Spoke & Split-Pipeline (Metrics-before-Sampling)

Nền tảng áp dụng mô hình **Hub-and-Spoke** kết hợp **Split-Pipeline**:
* Tính toán chỉ số RED (`spanmetrics`) trên **100% lưu lượng hợp lệ ngay tại Spoke Edge** để đảm bảo độ chính xác SLO tuyệt đối.
* Chuyển **`servicegraph`** và **`tail_sampling` (`>= 500ms`)** về **Hub OTel Gateway** (1 replica) để ghép cặp chính xác span xuyên cụm AWS ↔ Azure, giữ nguyên vẹn 100% trace và xóa bỏ điểm mù giữa ngưỡng SLO với lấy mẫu.

```text
+---------------------------------------------------------------------------------------------------+
|                             WORKSTATION HOST (20 GB RAM BUDGET)                                   |
|  Control Plane: Makefile (4 Lifecycle Commands) ---> Python Platform CLI (infra/cli.py + deploy.py) |
|  CI: GitHub Actions (ci.yml)  |  CD & Remediation: Self-Hosted Runner (cd.yml, mc-monitoring-net) |
+---------------------------------------------------------------------------------------------------+
          |                                       |                                       |
          v                                       v                                       v
+-------------------------+             +-------------------+             +-------------------------+
|   SPOKE 1: aws-k3d      |             |   HUB: hub-k3d    |             |   SPOKE 2: azure-k3d    |
|  (Region: us-east-1)    |             | (Control Center)  |             | (Region: southeastasia) |
+-------------------------+             +-------------------+             +-------------------------+
| [TeaStore Frontend/App] |             | [OTel Hub Gateway]|             | [TeaStore Data Tier]    |
|  - WebUI, Auth, Image   |             |  1. OTTL SemConv  |             |  - Persistence, MySQL   |
|  - Recommender, Registry|             |     v1.45.0 Norm  |             |  - OTel Java Agent      |
|  - OTel Java Agent      |             |  2. redaction PII |             |    (MaxRAMPct=65%)      |
+------------+------------+             |  3. servicegraph  |             +------------+------------+
             |                          |     (100% pairs)  |                          |
             v                          |  4. tail_sampling |                          v
+-------------------------+             |     - 100% Error  |             +-------------------------+
|  OTel Edge Collector    |   mTLS 1.3  |     - 100% >=500ms|   mTLS 1.3  |  OTel Edge Collector    |
|  1. Drop Noise (/ready) |   OTLP/gRPC |     - 20% Normal  |   OTLP/gRPC |  1. Drop Noise + MySQL  |
|  2. spanmetrics (100%)  +------------>|  5. Dual S3 Raw   |<------------+  2. spanmetrics (100%)  |
|  3. Forward Valid Spans |    gzip     +----+----+----+----+    gzip     |  3. Forward Valid Spans |
|     & Logs (redacted)   |   (:4317)        |    |    |        (:4317)   |     & Logs (redacted)   |
+------------+------------+                  |    |    |                  +------------+------------+
             |                               |    |    |                               |
             |      Cross-Cluster App Traffic (:30080 / :31111)                        |
             +-------------------------------+----+----+-------------------------------+
                                                  |
                                                  v
                              +-------------------------------------+
                              |    OBSERVABILITY & STORAGE STACK    |
                              |  - Prometheus (eval rules + OTLP)   |
                              |  - Thanos (Sidecar/Query/StoreGW/   |
                              |    Compactor: 7d raw / 30d / 90d)   |
                              |  - Grafana Loki (TSDB v13)          |
                              |    * App Logs: 7d | SARIF/Alert: 90d|
                              |  - Grafana Tempo (vParquet4: 3d)    |
                              |  - MinIO S3 (4 Buckets)             |
                              +------------------+------------------+
                                                 |
                                                 v
                              +-------------------------------------+
                              |   SLO, ALERTING & UNIFIED UI        |
                              |  - Pyrra SLOs -> Alertmanager       |
                              |  - 8-12 Core Paging Alerts          |
                              |  - Alert History -> Loki Webhook    |
                              |  - Robusta ChatOps (Read-Only +     |
                              |    Telegram Allowlist -> Approve)   |
                              |  - 1 Master Grafana Command Center  |
                              |    (Lazy-Loaded Collapsed Rows)     |
                              +-------------------------------------+
```

### 1.3. Phân định Vai trò Ba Trụ cột Observability

| Trụ cột | Công nghệ | Câu hỏi Vận hành Trả lời | Vai trò Chính |
| :--- | :--- | :--- | :--- |
| **Metrics** | Prometheus + Thanos | *Hệ thống đang gặp vấn đề ở đâu, nghiêm trọng mức nào?* | Tổng hợp siêu nhẹ (RED/USE), xu hướng dài hạn (7d/30d/90d), tính Error Budget Burn Rate trên Pyrra và kích hoạt cảnh báo. |
| **Traces** | Grafana Tempo (`vParquet4`) | *Một giao dịch xuyên AWS → Azure đi qua đâu và nghẽn ở bước nào?* | Ghi cây phả hệ lời gọi qua W3C `traceparent`, bóc tách độ trễ App / Network / MySQL SQL. |
| **Logs** | Grafana Loki (`TSDB v13`) | *Chính xác điều gì xảy ra bên trong tiến trình khi phát sinh lỗi?* | Lưu Java Stacktrace, lỗi DB, lịch sử Alertmanager (`job="alertmanager-history"`) và báo cáo bảo mật SARIF (`job="cicd-security"`). Liên kết trực tiếp từ Trace qua `trace_id`. |

### 1.4. Phạm vi Thực nghiệm & Lộ trình Chuyển dịch Production

* **Môi trường Demo cục bộ (`k3d`):** **Loại bỏ hoàn toàn `tc netem`** (và container `nicolaka/netshoot`) để tránh làm nhiễu số liệu và tránh nghẽn chung cổng `eth0` với đường truyền telemetry OTLP `:4317`. Demo tập trung kiểm chứng **tính đúng đắn chức năng, luồng dữ liệu, bảo mật và overhead phần mềm** trên mạng sạch `mc-monitoring-net` (`172.28.0.0/16`).
* **Môi trường Thực nghiệm chính (Production Latency Focus):** Phần đánh giá hiệu năng độ trễ (Chương 8) tập trung đo đạc và phân tích **độ trễ thực tế trên production** (so sánh cùng vùng địa lý vs. xuyên vùng, phân rã P50/P95/P99 theo App / Network / MySQL). Mọi số liệu báo cáo phải gắn rõ nhãn nguồn (`k3d baseline` vs. `production measured`).

| Khía cạnh | Giới hạn Nguyên mẫu Cục bộ (`k3d`) | Kiến trúc Đích trên AWS & Azure Production |
| :--- | :--- | :--- |
| **Độ trễ Mạng** | Mạng Docker bridge sạch (`172.28.0.0/16`), không tiêm trễ nhân tạo. | Đồng vị trí vùng (**Region Co-location**: AWS `ap-southeast-1` ↔ Azure `southeastasia`, RTT ~2–5ms) qua **WireGuard / AWS Transit Gateway**. |
| **Tính sẵn sàng Hub** | Single-Node, Single-Replica trên 1 máy trạm (SPOF). | Hub Multi-AZ EKS; kích hoạt **Persistent Queue (`file_storage`)** tại Spoke; đặt **OTel Load-Balancing Exporter** (routing theo `traceID`) khi scale Hub Gateway > 1 replica. |
| **Lưu trữ Đối tượng** | MinIO StatefulSet tự quản trị (không bật WORM). | **AWS S3 / Azure Blob Storage** kích hoạt **S3 Lifecycle Policies** và **Object Lock (WORM)** cho bucket lưu trữ kiểm toán. |
| **Định danh & Bảo mật** | Đồng bộ chứng chỉ qua CLI (`sync-certs`), giải mã SOPS trên RAM. | **SPIFFE/SPIRE** (hoặc Cilium ClusterMesh) cấp SVID mTLS tự động; **ESO + AWS Secrets Manager + EKS Pod Identity (OIDC)** (Secretless GitOps). |

---

## 2. Thiết kế Hạ tầng Đa cụm & Quy trình Declarative Push-Based CD

### 2.1. Topology Ba Cụm Kubernetes

Hệ thống dùng **k3s** + **k3d** khởi tạo 3 cụm Kubernetes độc lập trên mạng Docker bridge cô lập `mc-monitoring-net` (`172.28.0.0/16`). Khi khởi tạo `k3s`:
* Bật mã hóa Secret at-rest: `--k3s-arg "--secrets-encryption@server:*"`.
* Tắt Traefik mặc định nếu không dùng Ingress để tiết kiệm RAM: `--k3s-arg "--disable=traefik@server:0"`.

Đồng bộ phân giải tên miền liên cụm (`sync-hosts`) tự động cập nhật IP của các Load Balancer container (`k3d-*-serverlb`) vào `ConfigMap/coredns` (`NodeHosts`) của cả 3 cụm để định danh `hub-gateway.hub.multicloud.local` khớp hoàn toàn với SAN trong chứng chỉ mTLS 1.3.

### 2.2. Lập luận Lựa chọn Công cụ Hạ tầng & CD

* **k3s/k3d vs. kubeadm/Kind/Minikube:** `k3s` đóng gói control plane gọn nhẹ (~512 MB/cụm), hỗ trợ multi-cluster trên cùng mạng bridge tùy chỉnh nhanh và nhẹ hơn `kubeadm` (6–8 GB RAM cho 3 VM) hay `Kind`.
* **Declarative Push-Based CD (`infra/cli.py`) vs. Argo CD:** Loại bỏ Argo CD controller giúp giải phóng **1.2–1.5 GB RAM** và kiểm soát chặt chẽ thứ tự phụ thuộc khởi tạo cứng (`cert-manager` → `MinIO` buckets → `OTel` → `Monitoring` → `TeaStore`) không gây lỗi `CrashLoopBackOff` giả.

### 2.3. Chuỗi Công cụ Điều phối Hợp nhất

1. **Lớp Giao tiếp (`Makefile` — 4 lệnh vòng đời):**
   * `make up`: Kiểm tra/tải cache offline (nếu thiếu), dựng 3 cụm `k3d` (có `--secrets-encryption`), đồng bộ CoreDNS, nạp Docker images và triển khai tuần tự hạ tầng + ứng dụng.
   * `make validate`: Chạy toàn bộ cổng kiểm định tĩnh (YAML lint, Gitleaks, Trivy, Bandit, Zizmor, OpenSSF Scorecard, OTel Weaver + OPA Rego, Kubeconform, Kyverno CLI, `promtool`, `amtool`, `pytest`) và xuất SARIF v2.1.0.
   * `make status`: Kiểm tra sức khỏe 3 cụm, Pod lõi và **hạn chứng chỉ mTLS thực tế đang gắn trên Spoke**.
   * `make down`: Thu hồi toàn bộ 3 cụm `k3d` và mạng `mc-monitoring-net`.
2. **Lớp Thực thi Lõi (`infra/cli.py` + `infra/deploy.py` + `infra/versions.yaml`):** Một nguồn chân lý duy nhất ghim phiên bản toàn bộ 9 Helm charts runtime, Docker images (`@sha256` digest) và OTel SemConv `v1.45.0`, lưu cục bộ tại `.cache/` phục vụ air-gapped sau bước pre-warm; toàn bộ luồng triển khai chạy bằng Python thuần qua `python -m infra.cli deploy` (thay thế `deploy.sh`, tương thích Windows/Linux và mockable cho `pytest`).
3. **Cấu hình (Helm + Kustomize Overlays):** Helm quản lý tham số tài nguyên (`values.yaml`); Kustomize Base & Overlay quản lý cấu hình đặc thù từng cụm (`hub`, `aws`, `azure`).

---

## 3. Kiến trúc Bảo mật (Defense-in-Depth)

### 3.1. Quản lý Bí mật (SOPS + `age`)

Loại bỏ sự chồng chéo với Bitnami Sealed Secrets, nền tảng dùng duy nhất **SOPS + `age`**:
* Bí mật mã hóa trong `.env.enc` trên Git.
* `infra/cli.py` giải mã trực tiếp trên **RAM** và pipe qua `stdin` tới **`kubectl apply --server-side -f -`** (tránh client-side apply ghi ngược giá trị Secret vào annotation `kubectl.kubernetes.io/last-applied-configuration`).
* Cụm `k3s` bật **`--secrets-encryption`** để mã hóa Secret at-rest trong SQLite/etcd và siết RBAC không cho ServiceAccount mặc định đọc/liệt kê `secrets`.
* *Lộ trình Production:* Chuyển sang **Secretless GitOps** bằng AWS Secrets Manager + EKS Pod Identity (OIDC) + External Secrets Operator (ESO).

### 3.2. PKI Nội bộ (`cert-manager`) & mTLS 1.3 Liên cụm

* `cert-manager` chạy tập trung tại `hub-k3d`, dùng thuật toán **ECDSA P-256** (an toàn tương đương RSA 3072 nhưng bắt tay TLS nhanh hơn).
* Root CA (`otel-root-ca`) cấp Leaf Cert (`Duration: 90d`, `renewBefore: 360h` / 15 ngày, `rotationPolicy: Always`).
* OTel Hub Gateway cấu hình `min_version: "1.3"`, bắt buộc Client CA auth, `reload_interval: 1h` không downtime.
* **Quản lý `sync-certs` trên Spoke:** Ghi nhận hạn chế Private Key của Spoke đi qua máy trạm và phụ thuộc CLI thủ công; bổ sung kiểm tra **hạn chứng chỉ thực tế đang gắn trên Spoke** trong `make status` và cảnh báo `CertificateExpiringSoon (< 7 ngày)`.

### 3.3. Shift-Left Policy-as-Code (Kyverno CLI) & `PolicyException` Trung thực

Chạy **Kyverno CLI** tại tầng CI/CD (`make validate`) với 5 chính sách CEL (`disallow-latest-tag`, `require-resource-limits`, `disallow-root-user`, `disallow-privilege-escalation`, `require-health-probes`) để bảo vệ API Server và tiết kiệm RAM trên máy trạm.

* **Accepted Risk (`PolicyException`):** Do toàn bộ microservice Java của TeaStore 1.4.1 chạy trên Apache Tomcat gốc và đi kèm MySQL chính thức (chạy quyền `root`), ngoại lệ được ghi nhận trung thực là **Accepted Risk có phạm vi ràng buộc chặt** theo `namespace: teastore`, `matchLabels` và đúng `@sha256` image. Hệ thống vẫn cưỡng chế `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]` (chỉ mở lại nếu image gốc bắt buộc) và `seccompProfile: RuntimeDefault`.
* *Lộ trình Production:* Đóng gói lại Dockerfile chạy non-root với UID cố định và thư mục ghi được.

### 3.4. Cô lập Mạng (`NetworkPolicy` L3/L4)

Áp dụng **Default-Deny All (Ingress + Egress)** trên `teastore`, `monitoring` và `storage`:
* Luôn mở rule DNS (`53/UDP, TCP`) và cho phép `monitoring` → `storage:9000` (MinIO).
* **Ghi nhận giới hạn tầng L3/L4:** Kubernetes `NetworkPolicy` chuẩn không lọc được theo tên miền (FQDN), nên rule egress `:443` cho `robusta-runner` gọi Telegram/GitHub API phải mở `0.0.0.0/0:443` (TCP). Rủi ro exfiltration này được kiểm soát bổ sung bằng test kết nối phủ định sau `make up`; trên Production chuyển sang **`CiliumNetworkPolicy` (`toFQDNs`)** hoặc egress proxy.

---

## 4. Telemetry Pipeline & Quản trị Data Schema

### 4.1. Thu thập Không xâm lấn & Tuning JVM

* Mỗi Deployment TeaStore dùng `initContainer` (`autoinstrumentation-java`) gắn `-javaagent` qua `JAVA_TOOL_OPTIONS` kèm W3C `traceparent` và đo đạc JDBC SQL.
* **Tuning JVM thực tế (thay thế `-Xmx192m` cứng):** Sử dụng **`-XX:MaxRAMPercentage=65.0`** kèm `resources.limits.memory` phân tầng (`512Mi` cho dịch vụ nhẹ, `640Mi–768Mi` cho `teastore-image`/`teastore-recommender`), dành ~35% còn lại cho Metaspace, Code Cache, Thread Stacks và OTel Agent nhằm tránh GC storm hoặc `OutOfMemoryError` dưới tải.
* Spoke Edge Collector thu thập `filelog` (`/var/log/pods/`), `kubeletstats`, `hostmetrics`, `k8s_cluster`, và `mysql` receiver (chỉ kích hoạt trên `azure-k3d`).

### 4.2. Chứng minh Toán học & Thiết kế Split Pipeline Chuẩn

Nếu đặt `spanmetrics` *sau* `tail_sampling` (100% lỗi, 100% chậm, 20% baseline), với $N_{\text{ok}} = 1000$ và $N_{\text{err}} = 5$:
* Tỷ lệ lỗi thực tế:
  $$ER_{\text{true}} = \frac{5}{1000 + 5} = \frac{5}{1005} \approx 0.498\%$$
* Tỷ lệ lỗi bị bóp méo sau lấy mẫu 20%:
  $$ER_{\text{sampled}} = \frac{5}{200 + 5} = \frac{5}{205} \approx 2.439\% \quad (\text{thổi phồng } \approx 4.9\times)$$

**Thiết kế đã chốt:**
1. **Tại Spoke Edge (`aws-k3d`, `azure-k3d`):**
   * `memory_limiter` (75% / spike 20%) → `filter/drop_noise` (bỏ `/isready`, `/finished`, `/status`) → **`redaction` processor** (che `Authorization`, cookie, password, token, email).
   * Tách nhánh **100% traffic → `spanmetrics`** (tính chính xác RED tại biên trước khi rời cụm).
   * Chuyển **100% valid spans** (nén `gzip`) qua mTLS 1.3 `:4317` về Hub Gateway.
2. **Tại Hub OTel Gateway (`hub-k3d`, 1 replica):**
   * `OTTL transform/normalize_cloud` (chuẩn hóa SemConv `v1.45.0` và `severity_text`).
   * **`servicegraph` connector (100% spans):** Ghép cặp chính xác Client Span (`aws-k3d`) và Server Span (`azure-k3d`) tại một nơi duy nhất trước khi lấy mẫu — loại bỏ hoàn toàn `unpaired spans`.
   * **`tail_sampling` processor (100% nguyên vẹn trace):** Giữ 100% trace lỗi, **100% trace chậm `>= 500ms`** (khớp chính xác Latency SLO `95% < 500ms`, xóa bỏ điểm mù `500ms–1499ms`), và 20% normal baseline. Bộ đệm `decision_wait: 5s`, `num_traces: 2000` (trung bình steady-state 400 traces/s; tăng lên `10s` khi chạy production xuyên vùng).

### 4.3. Quản trị Schema (OTel Weaver + OPA Rego + Smoke Check Runtime)

* `schemas/policies/semconv.rego` cưỡng chế 3 khóa chống xung đột (`k8s.cluster.name`, `cloud.provider`, `deployment.environment.name`), cấm thuộc tính lỗi thời trước `v1.45.0` (`http.method`, `db.system`) và bắt buộc `unit` cho mọi metric.
* Bổ sung **smoke check tự động sau `make up`** truy vấn trực tiếp Prometheus/Loki để xác nhận runtime thực tế (Java Agent, `mysql` receiver) xuất đúng các nhãn SemConv mới thay vì chỉ kiểm tra file YAML tĩnh.

---

## 5. Lưu trữ Đối tượng & 1 Master Grafana Command Center

### 5.1. Kiến trúc Storage-Compute Separation (MinIO 4 Buckets)

* **Prometheus** đánh giá trực tiếp toàn bộ Recording/Alert/Pyrra Rules (**loại bỏ `Thanos Ruler`** để tiết kiệm RAM), bật `--web.enable-otlp-receiver`, **`storage.tsdb.out_of_order_time_window: 10m`**, và khóa **`--storage.tsdb.min-block-duration=2h` / `max-block-duration=2h`** (tắt local compaction để tránh xung đột với `Thanos Sidecar`).
* **Thanos Stack đầy đủ:** `Sidecar` + `Query` + **`Store Gateway`** (đọc block 30d/90d từ S3) + `Compactor`.
* **Loại bỏ `Pushgateway`:** Đẩy metric sự kiện CI/CD qua **`OTLP/HTTP :4318`** sẵn có trên Hub Gateway; dùng **Loki** làm nguồn dữ liệu chính cho trạng thái SARIF/Governance (vì gauge đẩy 1 lần mỗi PR sẽ stale trên Prometheus sau 5 phút).

| Bucket MinIO | Engine | Chính sách Vòng đời & Vai trò |
| :--- | :--- | :--- |
| **`thanos`** | Prometheus + Thanos | `7d` raw metrics, `30d` 5m downsample, `90d` 1h downsample. |
| **`loki`** | Grafana Loki (`TSDB v13`) | Bật `compactor.retention_enabled: true` + **`limits_config.retention_stream`**: log ứng dụng **`7d` (`168h`)**; hai luồng quản trị **`job="cicd-security"`** & **`job="alertmanager-history"`** giữ **`90d` (`2160h`)**. |
| **`tempo`** | Grafana Tempo (`vParquet4`) | `3d` (`72h`) trace blocks & TraceQL index. |
| **`raw`** | OTel Hub `awss3` Exporter | Dữ liệu JSON nén `gzip` đã qua `redaction` PII — định danh là **Archive & Offline ML Dataset** (khi lên AWS S3 mới bật Object Lock WORM cho Compliance Audit). |

### 5.2. Kiến trúc 1 Master Dashboard Duy nhất (`01 - Multi-Cloud Command Center`)

Thay thế toàn bộ 8/9 dashboard cũ bị trùng lặp và rối mắt bằng **1 Master Dashboard duy nhất** tận dụng cơ chế **Lazy-Loaded Collapsed Rows** của Grafana (`collapsed: true` cho mọi hàng phụ — chỉ gửi truy vấn khi người dùng bấm mở):

```text
+---------------------------------------------------------------------------------------------------+
|  [Cluster: All v]  [Env: All v]  [Service: All v]  [Refresh: 1m / off]     01 - COMMAND CENTER    |
+---------------------------------------------------------------------------------------------------+
|  ROW 0 (LUÔN MỞ - "ABOVE THE FOLD" - NHÌN 5 GIÂY NẮM TOÀN BỘ SỨC KHỎE)                            |
+---------------+---------------+---------------+---------------+---------------+-------------------+
|  Health/Up    |  SLO Budget   |  Error Ratio  |  P95 Latency  |  RAM / 20GB   |  Critical Risks   |
|  3/3 Clusters |  88.4% (OK)   |  0.32% (OK)   |  142 ms (OK)  |  14.2/20 GB   |  0 Leaks | CVE    |
|  (Stat)       |  (Gauge/Stat) |  (Stat)       |  (Stat)       |  (Bar Gauge)  |  Certs: 74d (Stat)|
+---------------+---------------+---------------+---------------+---------------+-------------------+
|  Traffic & Errors (RED) [Time Series - Linear]    |  Latency P50/P95/P99 [Time Series - Linear]   |
|  (All vs Non-2xx, NO Pie Chart)                   |  (Threshold line 500ms)                       |
+---------------------------------------------------+-----------------------------------------------+
|  CPU & RAM % vs Limit [Bar Gauge / TS]            |  Active Firing Alerts (Cleaned Table, 4 cols) |
+---------------------------------------------------+-----------------------------------------------+
|  > [+] ROW 1: OBSERVABILITY — TOPOLOGY, LOGS & TRACES (Collapsed - mở khi debug sự cố)            |
|        (Service Map nodeGraph | Log Error Rate | Log Stream (Loki) | Trace Search (Tempo ms))     |
+---------------------------------------------------------------------------------------------------+
|  > [+] ROW 2: INFRASTRUCTURE, OTel PIPELINE & DATABASE (Collapsed - mở khi kiểm tra tài nguyên)   |
|        (Host/Disk/Net | OTel Dropped/Refused (+) | JVM Heap | MySQL Ops/Locks/Logs)               |
+---------------------------------------------------------------------------------------------------+
|  > [+] ROW 3: GOVERNANCE — SLO BURN RATE & DEVSECOPS SARIF (Collapsed - gom toàn bộ báo cáo!)     |
|        (Pyrra Burn Rate TS [Rel: 28d] | Scorecard/Gitleaks/Trivy/Bandit/Kyverno KPIs [dedup       |
|         by run_id] & SARIF Table | cert-manager Spoke Expiry | Alert History from Loki [90d])     |
+---------------------------------------------------------------------------------------------------+
```

**Nguyên tắc dựng JSON:**
* Tiêu đề ngắn **2–4 từ**, bỏ mô tả dài; dùng `lineInterpolation: "linear"` (không dùng `smooth`); không dùng **Pie Chart** cho status code.
* Tách nguồn biến lọc: `$cluster` hạ tầng lấy từ `k8s_node_cpu_usage` / `up`, không phụ thuộc `traces_spanmetrics_calls_total`.
* Đặt `Relative time: 28d` / `7d` cục bộ trên các panel Governance/SLO để không bị lệ thuộc thanh thời gian ngắn khi debug sự cố.

---

## 6. Alerting Tinh gọn, SLO-as-Code & ChatOps (Robusta)

### 6.1. Pyrra SLO-as-Code & Cắt giảm Static Rules (45 → 8–12 Paging Alerts)

Áp dụng **Google SRE Symptom-Based Alerting** qua **Pyrra** (Operator nguyên bản):
* `teastore-webui-availability`: **99.5%** (không phải HTTP 5xx), cửa sổ 28 ngày.
* `teastore-webui-latency`: **95%** request dưới **500ms**, cửa sổ 28 ngày.

Phân loại lại toàn bộ luật cảnh báo thành 2 tầng rạch ròi để triệt tiêu Alert Fatigue:
* **Tầng 1 — Paging Alerts (8–12 rules gửi Telegram):** Pyrra Fast Burn (`5m/1h` @ $14.4\times$), Meta-Monitoring (`OTelCollectorDown`, `HubGatewayDroppedSpansHigh`, `PrometheusTargetDown`, `ThanosSidecarUploadFailed`), Hạ tầng/Bảo mật chí mạng (`CertificateExpiringSoon < 7d`, `CrossClusterReachabilityDown`, `MySQLDown`).
* **Tầng 2 — Dashboard/Info (không bắn Telegram):** Hạ cấp toàn bộ ngưỡng CPU/RAM/pod restart đơn lẻ xuống `severity: info` hoặc Recording Rules hiển thị trên Row 2.

### 6.2. Lưu Lịch sử Alert vào Loki & Tinh gọn Robusta ChatOps

* **Lịch sử Alert vào Loki:** Alertmanager cấu hình thêm 1 receiver webhook (`send_resolved: true`) gửi qua micro-bridge Python stdlib **`alertmanager-loki-bridge`** (`python:3.12-alpine`, non-root, `readOnlyRootFilesystem: true`, `64Mi`) chuyển đổi chuẩn payload `{"streams": [...]}` (`firing` & `resolved`, nhãn low-cardinality) vào **Loki** (`job="alertmanager-history"`, retention **90 ngày**), hiển thị trực tiếp tại Row 3.
* **Robusta (`Alertmanager` là Single Entrypoint duy nhất):** Tắt toàn bộ default Kubernetes event triggers trùng lặp (trừ tùy chọn `on_pod_oom_killed`), chỉ kích hoạt trên `on_prometheus_alert` để vẽ PNG 30m từ Thanos + lấy 50 dòng log đã qua bộ lọc ẩn dữ liệu nhạy cảm từ Loki.
* **An toàn Human-in-the-Loop:** Robusta chỉ có quyền **Read-Only**. Mọi hành động thay đổi trạng thái (restart/scale/rollback) hiển thị nút `[Approve Action]` trên Telegram — chỉ chấp nhận thao tác từ danh sách **allowlist Telegram User ID**, kích hoạt `workflow_dispatch` trên **Self-Hosted Runner** sử dụng kubeconfig RBAC tối thiểu (`get/list/patch` `deployments` trong namespace `teastore`).

---

## 7. Quy trình DevSecOps Shift-Left & CI/CD Pipeline (7 CI + 3 CD Stages)

### 7.1. Phòng thủ Secret 3 Tầng (Mô hình GitGuardian + Gitleaks)

1. **Layer 1 — Pre-commit Gate (Workstation):** `.pre-commit-config.yaml` chạy Gitleaks quét staged diff < 1s, chặn commit chứa secret trước khi vào lịch sử Git.
2. **Layer 2 — CI Deep History (`gitleaks detect`):** Quét toàn bộ lịch sử commit trên GitHub Actions, xuất `reports/gitleaks.sarif`.
3. **Layer 3 — Incident Revocation Runbook:** Revoke ngay token bị lộ, xoay mật khẩu, mã hóa lại `.env.enc` qua SOPS + `age` và đẩy sự kiện vào Loki Governance.

### 7.2. Quy trình CI/CD Chuẩn Hóa: Fail-Fast & Promote Same Artifact

Pipeline giữ nguyên mô hình gọn nhẹ **GitHub Actions (`ci.yml`) + Self-Hosted Runner (`cd.yml`)**, sắp xếp theo triết lý **rẻ/nhanh trước — nặng/chậm sau**:

```text
[MỌI PUSH / PR] ── TẦNG CI (GitHub Actions: `ci.yml` — Fail-fast, không chạm cụm)
  1. Commit + PR        (Branch protection + Gitleaks pre-commit tại máy trạm)
  2. Lint + Format      (ruff, yamllint, otel weaver + OPA Rego, promtool, amtool, kubeconform)
  3. Build (Render)     (helm template 9 runtime charts + kustomize build 17 targets)
  4. Unit Tests         (pytest tests/unit/ + test_version_matrix.py)
  5. Quick Integration  (otelcol config validate / dry-run checks)
  6. Security Scan      (gitleaks, bandit, zizmor, Scorecard, kyverno-cli, trivy -> SARIF)
          │
          ▼ (Chỉ chạy khi merge vào `main` & bước 1–6 đều PASS)
  7. Package + Push     (Đóng gói immutable bundle gắn <commit-sha> + SHA-256 -> GH Actions Artifact)
          │
          ▼
[TẦNG CD — Self-Hosted Runner: `cd.yml` (cùng mạng mc-monitoring-net)]
  8. Deploy Staging     (Tải bundle + SARIF -> publish_security_reports.py -> Loki 90d
                         -> infra/cli.py --server-side -> 3 cụm k3d -> Post-Staging E2E & Smoke)
          │
          ▼
  9. Approve Production (GitHub Environment `production` — Required Reviewers + check Grafana Row 3)
          │
          ▼
 10. Deploy Production  (Promote CÙNG bundle <commit-sha>; hiện chạy dry-run `kubectl diff` thủ công)
```

| Giai đoạn | Bước | Công cụ / Việc làm cụ thể | Nơi chạy |
| :--- | :--- | :--- | :--- |
| **CI** | **1. Commit + PR** | Branch protection + `gitleaks` pre-commit tại máy trạm | Workstation / GitHub |
| **CI** | **2. Lint + Format** | `ruff`, `yamllint`, `otel weaver` + OPA Rego, `promtool`, `amtool`, `kubeconform` | GitHub Actions (`ci.yml`) |
| **CI** | **3. Build (Render)** | `helm template` (9 runtime charts) + `kustomize build` (17 targets) | GitHub Actions (`ci.yml`) |
| **CI** | **4. Unit Tests** | `pytest tests/unit/` (bao gồm `test_version_matrix.py`) | GitHub Actions (`ci.yml`) |
| **CI** | **5. Quick Integration** | Dry-run kiểm tra config OTel Collector trước khi chạm cụm | GitHub Actions (`ci.yml`) |
| **CI** | **6. Security Scan** | **Hard Fail (`exit-code: 1`):** `gitleaks`, `bandit` (`HIGH`), `kyverno-cli`. **`trivy`:** `--ignore-unfixed` (riêng base image legacy TeaStore 1.4.1 chạy báo cáo `exit-code: 0`). Kèm `zizmor`, OpenSSF Scorecard → xuất SARIF v2.1.0 | GitHub Actions (`ci.yml`) |
| **CI** | **7. Package + Push** | Nén immutable bundle (`rendered manifests` + Helm `.tgz` + `infra/versions.yaml` + `reports/*.sarif`) gắn tag **`<commit-sha>`** kèm checksum SHA-256 → **GitHub Actions Artifact** (sẵn sàng mở rộng sang `ghcr.io` OCI) | GitHub Actions (`ci.yml`) |
| **CD** | **8. Deploy Staging + E2E** | Tải bundle `<commit-sha>` → chạy `publish_security_reports.py` đẩy SARIF vào **Loki :3100** (`job="cicd-security"`, retention **90 ngày**) + sự kiện đếm qua **OTel Hub :4318** → triển khai lên 3 cụm `k3d` (`kubectl apply --server-side`) → chạy `tests/e2e/` & smoke check | Self-Hosted Runner (`cd.yml`) |
| **CD** | **9. Approve Production** | GitHub Environment `production` bật **Required Reviewers**; người duyệt xem kết quả E2E + bảng SARIF trên Row 3 Grafana trước khi duyệt | GitHub UI |
| **CD** | **10. Deploy Production** | Kéo **đúng artifact `<commit-sha>`** đã qua Staging (không build lại). Hiện để chế độ **template / dry-run (`kubectl diff`)** kích hoạt thủ công chờ cụm AWS EKS / Azure AKS thật | Self-Hosted Runner (`workflow_dispatch`) |

**4 Quy tắc thiết kế quan trọng của Pipeline:**
1. **Phạm vi bước Build & Package:** Nền tảng không tự biên dịch lại mã nguồn TeaStore 1.4.1 (giữ nguyên image gốc và tiêm OTel Java Agent qua `initContainer`), do đó *Build & Package* đóng gói **immutable platform bundle** gắn `<commit-sha>`. Khi bổ sung dịch vụ tự viết hoặc custom Dockerfile non-root sau này, `docker build && docker push` sẽ được gắn thẳng vào đúng bước 3 và 7 mà không đổi cấu trúc pipeline.
2. **Vị trí của Integration Tests:** Chỉ chạy kiểm tra cấu hình tĩnh/dry-run trên PR để tránh dựng thêm Testcontainers làm tràn trần **20 GB RAM**; toàn bộ bài Integration/E2E thật với TeaStore và MySQL chạy ngay sau bước **Deploy Staging**.
3. **Trạng thái Production chưa triển khai:** `approve-production` và `deploy-production` đã định nghĩa sẵn mẫu GitHub Environment + Required Reviewers để bảo toàn nguyên tắc *Promote Same Artifact*, nhưng hiện chạy **dry-run (`kubectl diff` / manual trigger)** do chưa có cụm Cloud thật — tuyệt đối không trỏ giả ngược về cụm `k3d` Staging.
4. **Giới hạn an toàn Self-hosted Runner & chống đếm trùng SARIF:** Chặn chạy workflow self-hosted trên PR từ fork không tin cậy (chỉ kích hoạt CD sau khi merge `main`) và tách riêng kubeconfig RBAC tối thiểu. Mỗi bản ghi SARIF gửi vào Loki phải đính kèm `{tool_name, rule_id, severity, file_path, line, commit_sha, run_id, branch, fingerprint}` để KPI *Current Open Findings* trên Row 3 lọc theo `run_id` mới nhất của nhánh `main` (tránh cộng dồn lặp lại CVE cũ).

---

## 8. Kiểm chứng Thực nghiệm, Ngân sách Tài nguyên & Đánh đổi

### 8.1. Kịch bản Kiểm chứng Đầu-Cuối (Sau Deploy Staging — Đã hiệu chỉnh toán học Pyrra & bỏ `tc netem`)

| Mã Kịch bản | Cơ chế Tiêm lỗi | Tiêu chí Nghiệm thu Chính xác |
| :--- | :--- | :--- |
| **E2E-01: Application Latency Spike** | Tăng tải đồng thời Locust hoặc tiêm truy vấn chậm `SLEEP()` trên MySQL (`azure-k3d`) trong **3–5 phút** (giữ sạch đường OTLP `:4317`). | - `spanmetrics` (Spoke) ghi nhận P95 vượt `500ms`.<br>- `tail_sampling` (Hub) giữ **100%** trace chậm `>= 500ms` vào Tempo (thấy rõ span DB/app chậm).<br>- `burn_rate_5m` tăng đột biến trên Row 3. *(Ghi rõ: ngưỡng Page `14.4×` trên 1h cần 43.2 phút lỗi 100% để chống báo giả trong production).* |
| **E2E-02: MySQL Pod Disruption** | Ngắt kết nối MySQL trên `azure-k3d` (đo theo **2 pha**). | - **Pha nhanh (`< 90s`):** `MySQLDown` nổ → Alertmanager ức chế lỗi Pod phụ → đẩy lịch sử vào **Loki** + Robusta gửi PNG 30m, log đã redact và nút Approve lên Telegram.<br>- **Pha SLO (`>= 5 phút`):** Cửa sổ `1h` đạt `5/60 = 8.33% > 7.2%` → xác nhận **Pyrra `ErrorBudgetBurn` Page Alert** nổ đúng toán học. |
| **E2E-03: Secret Leak & Policy Gate** | Cố tình commit AWS Key giả và manifest thiếu `resources.limits` trên nhánh thử nghiệm. | - Gitleaks pre-commit chặn cục bộ.<br>- Nếu bỏ qua, CI Bước 2/6 đánh `FAIL`, xuất SARIF và hiển thị chính xác dòng vi phạm trên **Row 3 Governance**. |

### 8.2. Phân bổ Ngân sách Tài nguyên (20 GB RAM Workstation — Ước tính Quy hoạch)

*Lưu ý: Các con số dưới đây là ước tính quy hoạch ở trạng thái steady-state (không chạy đồng thời Locust đỉnh với tác vụ quét nặng); sẽ được cập nhật bằng số đo `kubectl top` / `docker stats` thực tế sau khi triển khai.*

| Thành phần Kiến trúc | Cụm | RAM Ước tính (Steady-State) |
| :--- | :--- | :--- |
| **k3s Control Plane + System Pods** (3 cụm, tắt `traefik`, bật `--secrets-encryption`) | `hub`, `aws`, `azure` | `1.5 – 2.1 GB` |
| **OTel Collectors** (2 Spoke Edge + 1 Hub w/ `servicegraph` & `tail_sampling`) | `hub`, `aws`, `azure` | `1.1 – 1.5 GB` |
| **Prometheus + Thanos** (`Sidecar`, `Query`, `Store Gateway`, `Compactor`) | `hub-k3d` | `2.0 – 2.5 GB` |
| **Grafana Loki** (TSDB v13) + **Tempo** (`vParquet4`) | `hub-k3d` | `1.8 – 2.5 GB` |
| **MinIO S3** (4 buckets) | `hub-k3d` | `0.6 – 1.0 GB` |
| **Grafana + Pyrra + Alertmanager + Robusta + `cert-manager`** | `hub-k3d` | `1.3 – 1.8 GB` |
| **TeaStore** (6 Java Pods w/ `-XX:MaxRAMPercentage=65.0` + Agent) + **MySQL** (`256M` pool) | `aws`, `azure` | `2.7 – 3.5 GB` |
| **Self-Hosted Runner** (daemon nhàn rỗi) | Host / Network | `0.2 – 0.3 GB` |
| **Tổng tải hệ thống (Workloads Subtotal)** | **Toàn hệ thống** | **`11.2 – 15.2 GB`** |
| **+ Host OS & Docker (Native Linux: `1.5 – 2.0 GB`)** | Workstation Host | **`12.7 – 17.2 GB` (dư `2.8 – 7.3 GB`)** |
| **+ Host OS & VM (WSL2 / Docker Desktop: `3.0 – 4.5 GB`)** | Workstation Host | **`14.2 – 19.7 GB` (dư `0.3 – 5.8 GB`)** |

### 8.3. Tổng kết Đánh đổi Kiến trúc (Trade-Offs) & Hướng Phát triển

1. **1 Master Dashboard (Collapsed Rows) vs. Multi-Dashboard (4–5 cái):** Chọn 1 dashboard cho demo tập trung và tiết kiệm RAM nhờ lazy loading; trên Enterprise nhiều phòng ban sẽ tách theo Persona, RBAC và Time Window.
2. **Push-Based CD vs. Argo CD:** Đánh đổi continuous drift reconciliation để giải phóng 1.2–1.5 GB RAM và kiểm soát chặt thứ tự phụ thuộc khởi tạo.
3. **Shift-Left Kyverno CLI vs. Live Admission Controller:** Đánh đổi khả năng chặn `kubectl apply` thủ công đi vòng qua CI để bảo vệ API Server và RAM cụm.
4. **SOPS + `age` vs. Secretless GitOps (ESO):** Đơn giản hóa vận hành cục bộ không phụ thuộc cloud ngoài; sẵn sàng nâng cấp lên AWS Secrets Manager + Pod Identity khi lên Production.
5. **Hướng mở rộng tương lai:** Triển khai `resourcedetection` trên EKS/AKS thật; chuyển `Artifact` sang `ghcr.io` OCI và gắn custom Dockerfile non-root vào bước 3/7 của CI; bật `file_storage` Persistent Queue tại Spoke; chuyển `NetworkPolicy` sang `CiliumNetworkPolicy` (`toFQDNs`); thay `sync-certs` bằng **SPIFFE/SPIRE**; bật Object Lock WORM cho S3 Audit.