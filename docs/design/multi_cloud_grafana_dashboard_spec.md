# Multi-Cloud Monitoring — Grafana Dashboard Specification & Audit Blueprint

> **Status:** READY FOR BRAINSTORMING & TELEMETRY-CONTRACT AUDIT  
> **Purpose:** Mô tả hiện trạng chính xác từ bộ JSON D01–D06, định nghĩa target state tinh gọn (24-column grid), khắc phục khoảng trống giám sát `hub-k3d`, phân tầng Cloud Metadata phù hợp môi trường k3d, và thiết lập quy trình audit cho Antigravity (phiên mới).

---

## 0. Instructions for Antigravity (New Session Bootstrap)

Vì đây là phiên làm việc mới, Antigravity **bắt buộc thực hiện bước làm quen ngữ cảnh dự án** trước khi audit hoặc đề xuất chỉnh sửa:

### 0.1 Context & Sources to Read
1. **Authoritative Telemetry Contract:** `telemetry-contracts/docs/telemetry-contract.md`. Nếu file bị thiếu hoặc có mục chưa định nghĩa cho một panel cụ thể, báo `BLOCKED: contract missing/incomplete`; không tự bịa contract thay thế.
2. **Project Documentation & Rules:** Quét và đọc các tài liệu trong `docs/` và thư mục rules (ví dụ `rules/`, `.agents/rules/`) để nắm kiến trúc, quy ước đặt tên, ràng buộc bảo mật và giới hạn tài nguyên của đồ án.
3. **Dynamic Skills Discovery:** Sử dụng `superpowers` (`brainstorming` → `writing-plans` → `executing-plans`) làm workflow chính. Quét `.agents/skills/` (và các thư mục skill hiện có trong repo), liệt kê các skill thực sự tồn tại và đề xuất kích hoạt thêm nếu phù hợp (không báo lỗi chặn chỉ vì một tên skill không tồn tại).
4. **Code-Review Pass (Deep Understanding):** Thực hiện một lượt **code-review** nhanh trên toàn bộ:
   - Dashboard JSONs (`01` đến `06`) và `kustomization.yaml`.
   - OTel Collector configs ở Spokes (`aws-k3d`, `azure-k3d`) và Hub (`hub-k3d`).
   - Prometheus/Thanos scrape configs, recording rules, Pyrra SLOs, alert rules.
   - Loki, Tempo, MinIO configs và Grafana datasource provisioning.

### 0.2 Mandatory Audit Workflow
- **Inventory & Code-Review:** Liệt kê UID, title, tags, variables, datasources, panel IDs, queries, transformations, `gridPos`, data links và các lỗi kỹ thuật trong JSON hiện tại.
- **Hub vs Spoke Metric Parity Check:** Với mọi panel tài nguyên/K8s (CPU, RAM, Disk, Node Conditions, Pod Phases, Restarts, OOM), phải chỉ rõ metric nào đến từ **Hub** (`kube-state-metrics` / `cAdvisor` / `node-exporter`) và metric nào từ **Spoke** (`OTel k8s_cluster` / `kubeletstats`), đảm bảo `hub-k3d` không bị bỏ rơi.
- **Anti-Hardcode & Query Hygiene Check:** Rà soát và xử lý triệt để các hệ số giả định cứng (ví dụ `25 * avg(...)`), biến template (`$cluster`, `$namespace`, `$pod`) bị bỏ quên trong query, và lỗi parser LogQL/TraceQL.
- **Contract Mapping:** Map từng panel tới `telemetry-contracts/docs/telemetry-contract.md` (metric/field, type, unit, labels/attributes, scope, cardinality, retention) và gắn nhãn: `SUPPORTED`, `PARTIALLY_SUPPORTED`, `NOT_SUPPORTED`, `CONFLICT`, `UNKNOWN`.
- **Provenance Audit:** Phân biệt rõ metadata thu từ K8s/provider thật với giá trị cấu hình mô phỏng (`lab_configured`) trên k3d.
- **No Unapproved Edits:** Không sửa JSON/config/manifests trong bước `brainstorming` khi chưa được người dùng approve.

**Source precedence:** `telemetry-contracts/docs/telemetry-contract.md` → live config/runtime evidence → current dashboard JSON → project `docs/` & `rules/` → this proposal.

---

## 1. Project Context & Verified Baseline (D01–D06)

### 1.1 Topology

| Role | Cluster | Simulation | Workloads |
|---|---|---|---|
| Spoke 1 | `aws-k3d` | AWS-like | TeaStore WebUI, Auth, Image, Recommender, Registry; Spoke OTel Collector |
| Spoke 2 | `azure-k3d` | Azure-like | TeaStore Persistence, MySQL; Spoke OTel Collector |
| Hub | `hub-k3d` | Central observability | Hub OTel Collector/Gateway, Prometheus + Thanos, Loki, Tempo, MinIO, Grafana, Pyrra, Alertmanager/Robusta |

**Non-negotiable:** Cả 3 cluster (`aws-k3d`, `azure-k3d`, `hub-k3d`) phải có coverage rõ ràng. Hub là một failure domain độc lập — không được bỏ Hub khỏi overview hoặc chỉ để Hub xuất hiện rải rác.

### 1.2 Verified Current Baseline (from JSON & `kustomization.yaml`)

Tất cả 6 dashboard đã được provision qua `kustomization.yaml` trong namespace `monitoring`, folder `Multi-Cloud Observability`:

| Dashboard | File & UID | Verified Issues / Gaps to Fix |
|---|---|---|
| **D01** Executive & SLO | `01-command-center.json` (`multicloud-command-center`) | Panel 2 chỉ đo Remaining Error Budget của `teastore-webui-availability` (thiếu Azure, `timeFrom: 28d` lệch với local TSDB 24h); Panel 5 dùng `http_server_request_duration_seconds_sum` khác hệ `traces_spanmetrics_*`; Panel 6 & 11 thiếu `hub-k3d`; Panel 11 hardcode `25 * avg(k8s_node_cpu_usage)`; Panel 8 ghi cứng `(AWS vs Azure)`. |
| **D02** Infra Deep-Dive | `02-observability-infra.json` (`multicloud-observability-infra`) | Panel 101 hardcode `25 * avg(...)`; **thiếu Node Memory, Node Disk/FS, Top Pod CPU/RAM**; Panel 103, 202, 251 chỉ query Spoke (`k8s_*`, `otel-collector-spoke`), bỏ rơi Hub; Panel 204 & 206 `sum by (service_name)` thiếu `k8s_cluster_name`. |
| **D03** DevSecOps & SOAR | `03-devsecops-governance.json` (`multicloud-devsecops-governance`) | Panel 301–303 bỏ qua biến `$cluster`; Panel 301 trả `No data` thay vì `0` có health gate; Panel 304 query `90d` quá nặng; Panel 351 hardcode `teastore-webui`; thiếu **Security Pipeline Health / Last Scan** và trạng thái handshake mTLS. |
| **D04** App Perf & Traces | `04-app-performance.json` (`multicloud-app-performance`) | Đã provision; Panel 403 & 405 gom tất cả service/edge thành 1 đường P95 duy nhất; Panel 405 bỏ qua `$cluster`/`$service`; Panel 407 dùng `\| severity_text="ERROR"` dễ rỗng nếu thiếu `\| json` hoặc structured metadata; thiếu Service RED Summary Table & `$trace_id`. |
| **D05** Pipeline & Storage | `05-pipeline-storage.json` (`multicloud-pipeline-storage`) | Panel 501 nhồi 10 targets chỉ đo lỗi/refused, **thiếu Throughput/Accepted rate** (pipeline đứt hẳn vẫn trông như 0 lỗi); Panel 502 & 508 cộng dồn queue mọi exporter theo cluster; Panel 507 dùng `timeseries` (`w:12, h:7`) chỉ vẽ `up=1` và thiếu Prometheus/Thanos/OTel/Alertmanager/Robusta/Pyrra. |
| **D06** Incident Investigation | `06-incident-investigation.json` (`multicloud-incident-investigation`) | Panel 603 vẽ toàn bộ pod trên 2 trục khi `$pod=All` gây rối; Panel 604 chỉ lọc `otel-collector-spoke` (mất Hub OOM) và bỏ qua `$namespace`/`$pod`; Panel 605 bỏ qua `$pod`; Panel 606 thiếu `$trace_id` và lọc lỗi/chậm. |

### 1.3 Global Conventions
- **Grid:** 24 columns (`gridPos.w` là grid unit, không phải pixel).
- **Theme & Folder:** Giữ dark theme và folder `Multi-Cloud Observability`, giữ nguyên UID hiện có.
- **Refresh:** D01/D02/D05: `30s`–`1m`; D03: `1m`–`5m`; D04/D06: `15s`–`30s` khi debug/incident (mặc định `30s`–`1m` để tránh quá tải k3d local).
- **Default Time Range:** D01 `1h` (SLO ghi rõ giới hạn retention); D02 `1h`; D03 `7d` (cert là current state); D04 `15m`/`1h`; D05 `3h`; D06 `30m`/`1h`.
- **Panel Hygiene:** Mọi panel phải có title, description, unit, scope, empty-state semantics và Data Links drilldown khi phù hợp. Đặt các bảng inventory dài hoặc logs phụ trong **Collapsed Rows** để tránh Panel Bloat và giảm tải query.

---

## 2. Telemetry, Metadata & Data Integrity Standards

### 2.1 Canonical Dimensions (Verify against `telemetry-contract.md`)
- **Cluster & Cloud:** `k8s_cluster_name` / `k8s.cluster.name` (theo mapping chuẩn trong contract), `cloud.provider`, `cloud.region`, `cloud.platform`.
- **Kubernetes & Service:** `k8s.namespace.name`, `k8s.node.name`, `k8s.pod.name`, `service.name`, `service.instance.id`.
- **Provenance:** `telemetry.source`, `provenance` (`provider_observed`, `kubernetes_observed`, `lab_configured`, `derived`, `unsupported`, `missing`, `unknown`).

### 2.2 Cloud Metadata — Tiered Scope for Local k3d
Không nhồi hàng chục cột cloud-native trống vào bảng Grafana khi đang chạy 3 cụm k3d local. Phân tách rõ 2 tầng:
- **Tier 1 (Mandatory on k3d — hiển thị trực tiếp trên D01/D02/D03):**
  `k8s.cluster.name`, `cloud.provider`, `cloud.region`, `k8s.namespace.name`, `k8s.node.name`, `k8s.pod.name`, `service.name`, storage `PV/PVC`, certificate/mTLS identity, `provenance` (`kubernetes_observed` hoặc `lab_configured`).
- **Tier 2 (Cloud-Native Extension — chỉ lưu trong contract/audit matrix hoặc 1 panel Collapsed Row gọn):**
  `cloud.account.id`, `cloud.availability_zone`, `VPC/VNet`, `subnet/CIDR`, `SG/NSG`, `IAM role ARN / Managed Identity`, `KMS/Key Vault URI`, `CloudTrail/Activity Log`, `cost center`. Không bao giờ gán nhãn Docker bridge là VPC/VNet thật hoặc trình bày giá trị demo tĩnh như dữ liệu cloud-discovered.

### 2.3 Timestamp Integrity
- **Logs / Events / Spans:** Giữ tách biệt `event_timestamp` (thời điểm nguồn), `observed_timestamp` (collector), `received_timestamp` (Hub ingress), và `normalized_timestamp` (UTC) nếu schema hỗ trợ. Không ghi đè event time bằng Hub time; không tự bịa timestamp nguồn bị thiếu.
- **Metrics (Prometheus/Thanos):** Time-series chỉ lưu 1 timestamp trên mỗi sample; tính toàn vẹn thời gian được theo dõi thông qua scrape latency, remote-write/OTLP ingest lag và clock skew nếu có.

### 2.4 Zero vs No Data vs Unknown (Mandatory)

| Condition | UI Copy | Meaning |
|---|---|---|
| Query OK + source healthy + no matching events | `0 findings` / `0 alerts` / `0 events` | Verified zero |
| Numeric gauge observed as zero | `0` | Actual measured zero |
| No series/sample | `No telemetry` / `No samples` | Cannot conclude zero |
| Datasource/query error | `Data source error` | Unknown |
| Target down / scrape failed | `Target unavailable` | Collection path unhealthy |
| Field not supported on k3d | `Unsupported` | Not supplied by source |
| Filter excludes all data | `No matching data` | Selected scope empty |

**Zero-fill guardrails:**
- Chỉ dùng `... or vector(0)` khi đã có **health gate** đáng tin cậy (ví dụ target `up == 1` hoặc heartbeat khỏe) và không làm mất nhãn cluster/service.
- Tuyệt đối không dùng bare `vector(0)` để che lỗi scrape hoặc tô màu xanh cho `No data`.
- Loki/Tempo trả rỗng không tự động đồng nghĩa với `0 sự kiện`; cần kiểm tra sức khỏe datasource/ingestion kèm theo.

---

## 3. Global Variables & Drilldown Navigation

- **Biến chuẩn:** `$cluster` (All, `aws-k3d`, `azure-k3d`, `hub-k3d` — có trên mọi dashboard), `$service` (D01, D02, D04, D06), `$namespace` & `$pod` (D02, D06), `$node` (D02), `$collector` (D05), `$severity` (D03, D06), `$trace_id` (textbox/query ở D04, D06).
- **Data Links (bắt buộc bổ sung):**
  - D01: Cluster → D02 (`$cluster`); Service → D04 (`$cluster`, `$service`); Firing Alert → D06 (`$cluster`, `$service`, `keepTime: true`).
  - D02: Node/Pod → D06 (`$cluster`, `$namespace`, `$pod`).
  - D03: Alert/SOAR/Suspicious IP → D06 hoặc Loki Explore.
  - D04 & D06: Trace ID trong bảng Slow/Error Traces → mở trực tiếp **Grafana Explore (Tempo Trace View)**; Log row → Loki Explore.

---

## 4. Target Layouts (Lean 24-Column Grid)

### 4.1 D01 — Executive & SLO Command Center
**Câu hỏi:** Toàn bộ nền tảng multi-cloud (gồm cả Hub) có khỏe không và rủi ro đang tăng ở đâu?

| Row / Panel | x | y | w | h | Type & Content |
|---|---:|---:|---:|---:|---|
| Clusters Reporting (All 3) | 0 | 0 | 4 | 4 | Stat; healthy/3, link → D02 |
| SLO Error Budget (AWS & Azure) | 4 | 0 | 4 | 4 | Stat/Bar; tách rõ WebUI AWS & Persistence Azure, ghi rõ window/retention |
| Error Ratio (%) | 8 | 0 | 4 | 4 | Stat; `traces_spanmetrics_*` |
| P95 Latency (ms) | 12 | 0 | 4 | 4 | Stat; histogram quantile chuẩn |
| Request Rate (req/s) | 16 | 0 | 4 | 4 | Stat; thay thế/bổ sung rõ nghĩa cho Concurrent Requests |
| Critical Firing Alerts | 20 | 0 | 4 | 4 | Stat; zero chỉ khi alert pipeline khỏe, link → D06 |
| Traffic & Errors (All Clusters) | 0 | 4 | 12 | 8 | Time series; bỏ tiêu đề cứng AWS vs Azure, link → D04 |
| Latency P50/P95/P99 | 12 | 4 | 12 | 8 | Time series; fleet histogram aggregation |
| CPU & RAM Capacity (AWS / Azure / Hub) | 0 | 12 | 8 | 8 | Bar gauge; **có đủ cả 3 cluster**, sửa lỗi hardcode `25 * avg` |
| Pyrra SLO Burn Rate (All Clusters) | 8 | 12 | 8 | 8 | Time series; multi-window |
| Active Firing Alerts | 16 | 12 | 8 | 8 | Table; severity/cluster/service, Data Link → D06 |
| *Row: Platform & Metadata Coverage (Collapsed)* | 0 | 20 | 24 | 1 | Row (collapsed mặc định để giữ D01 gọn) |
| Monitoring & Hub Pipeline Coverage | 0 | 21 | 12 | 7 | Table; metrics/logs/traces/collector status cho cả 3 cluster |
| Cloud & Metadata Coverage (Tier 1) | 12 | 21 | 12 | 7 | Table; expected vs observed identity fields + provenance |

### 4.2 D02 — Observability & Infrastructure Deep-Dive
**Câu hỏi:** Cluster, node, pod, JVM hay MySQL nào đang quá tải hoặc lỗi? (Bắt buộc đủ `aws-k3d`, `azure-k3d`, `hub-k3d`).

| Row / Panel | x | y | w | h | Type & Content |
|---|---:|---:|---:|---:|---|
| *Row: Node & Infrastructure Health* | 0 | 0 | 24 | 1 | Row |
| Node CPU Utilization (%) | 0 | 1 | 8 | 7 | Time series; tất cả 3 cluster (không hardcode số core) |
| Node Memory Used vs Capacity | 8 | 1 | 8 | 7 | Time series; tất cả 3 cluster (bytes & %) |
| Node Network RX/TX | 16 | 1 | 8 | 7 | Time series; tất cả 3 cluster |
| Node Conditions (Hub + Spokes) | 0 | 8 | 8 | 7 | Time series/State; Ready, Memory/Disk/PIDPressure (ghép KSM + OTel) |
| Node Disk & Filesystem Usage | 8 | 8 | 8 | 7 | Time series/Bar; used % & free bytes cho cả 3 cluster |
| Kubernetes Pod Phases (Hub + Spokes) | 16 | 8 | 8 | 7 | Time series; Running/Pending/Failed/Unknown (ghép KSM + OTel) |
| *Row: Kubernetes Workloads, JVM & MySQL* | 0 | 15 | 24 | 1 | Row |
| Top Pod CPU & Memory Consumers | 0 | 16 | 12 | 8 | Table (top-k): cluster, ns, pod, CPU, RAM, limit %, restarts (link → D06) |
| Pod Restarts (Hub + Spokes) | 12 | 16 | 12 | 8 | Time series; hiển thị đủ `k8s_cluster_name` + pod/container |
| JVM Heap Usage vs Limit | 0 | 24 | 8 | 7 | Time series; chỉ áp dụng TeaStore JVM services |
| JVM GC Duration & Thread Count | 8 | 24 | 8 | 7 | Time series; `sum by (k8s_cluster_name, service_name)` |
| MySQL Ops, Connections & Waited Locks | 16 | 24 | 8 | 7 | Time series; scoped đúng DB instance |
| *Row: OOM Events & Tier-1 Metadata (Collapsed)* | 0 | 31 | 24 | 1 | Row (collapsed) |
| K8s OOM Events (Hub + Spokes) | 0 | 32 | 12 | 8 | Logs; gom cả Hub K8s events + Spoke `otel-collector-spoke` |
| Cluster & Workload Metadata Inventory (Tier 1) | 12 | 32 | 12 | 8 | Table; provider, region, node, ns, pod, provenance |

### 4.3 D03 — DevSecOps & SOAR Governance
**Câu hỏi:** Có lỗ hổng SARIF, IP đáng ngờ, rủi ro chứng chỉ mTLS hay hành động SOAR nào không — và nguồn dữ liệu bảo mật có đang sống không?

| Row / Panel | x | y | w | h | Type & Content |
|---|---:|---:|---:|---:|---|
| SARIF Findings by Severity (7d) | 0 | 0 | 8 | 5 | Stat/Bar; Critical/High/Med/Low, zero có health gate |
| Security Pipeline Health | 8 | 0 | 8 | 5 | Stat/Table; last scan time, scanner/Loki ingestion heartbeat |
| mTLS Cert Expiry & Ready Status | 16 | 0 | 8 | 5 | Stat/Table; AWS Spoke, Azure Spoke, Hub gateway + `ready_status` |
| SARIF Security Findings | 0 | 5 | 12 | 9 | Table (7d); lọc theo `$severity`, `$cluster` (nếu có) |
| Alert History (7d–30d) | 12 | 5 | 12 | 9 | Logs/Table; bỏ `90d` quá nặng, giữ phạm vi hợp lý với Loki retention |
| *Row: SOAR Operations & Client IP Visibility (Collapsed)* | 0 | 14 | 24 | 1 | Row (collapsed) |
| Suspicious Client IPs (401/403) | 0 | 15 | 12 | 8 | Table/Logs (top-k); bỏ hardcode chỉ `teastore-webui` nếu có service khác |
| SOAR Remediation & Blocked IP Audit | 12 | 15 | 12 | 8 | Logs/Table; action, target, reason, result (`succeeded/failed/skipped`) |

### 4.4 D04 — Application Performance & Tracing
**Câu hỏi:** Service nào đang chậm/lỗi và downstream span nào là nút thắt cổ chai?

| Row / Panel | x | y | w | h | Type & Content |
|---|---:|---:|---:|---:|---|
| RED Request Rate | 0 | 0 | 8 | 7 | Time series; theo `k8s_cluster_name`, `service_name` |
| RED Error Ratio (%) | 8 | 0 | 8 | 7 | Time series; theo `k8s_cluster_name`, `service_name` |
| RED Latency P50/P95/P99 (ms) | 16 | 0 | 8 | 7 | Time series; hỗ trợ breakdown theo service khi lọc |
| Service RED Summary | 0 | 7 | 12 | 8 | Table; service, cluster, req/s, error %, P95 — so sánh nhanh |
| Service Topology (Tempo ServiceMap) | 12 | 7 | 12 | 8 | Node graph; chỉ hiển thị observed edges |
| Service Graph Edge Traffic & Errors | 0 | 15 | 12 | 7 | Time series; sửa lỗi bỏ qua `$cluster`/`$service` |
| Recent Slow & Error Traces | 12 | 15 | 12 | 7 | Table (Tempo TraceQL); lọc `$cluster`, `$service`, `$trace_id`, **Data Link mở Tempo Waterfall** |
| Structured Application Error Logs | 0 | 22 | 24 | 8 | Logs (Loki); sửa parser (`\| json` hoặc structured metadata chuẩn theo contract) |

*(Không dùng panel Waterfall tĩnh `w:24, h:14` để tránh khoảng trống đen khi chưa chọn `$trace_id`; dùng Data Link sang Tempo Explore.)*

### 4.5 D05 — Observability Pipeline & Storage (Hub-First)
**Câu hỏi:** Telemetry có đang được thu thập, truyền tải (mTLS), tiếp nhận, lưu trữ và truy vấn ổn định trên cả Spokes lẫn Hub không?

| Row / Panel | x | y | w | h | Type & Content |
|---|---:|---:|---:|---:|---|
| *Row: OTel Collector Pipeline (Hub + Spokes)* | 0 | 0 | 24 | 1 | Row |
| Backend & Collector Targets Up | 0 | 1 | 24 | 4 | Stat/Table gọn; thay thế `timeseries` cũ, phủ đủ OTel (Hub/Spokes), Prometheus, Thanos, Loki, Tempo, MinIO, Grafana, Pyrra, Alertmanager/Robusta |
| OTel Accepted Throughput (3 Signals) | 0 | 5 | 8 | 7 | Time series; **bổ sung mới** — spans/metrics/logs accepted per cluster để chứng minh pipeline đang chảy |
| OTel Failed & Refused (3 Signals) | 8 | 5 | 8 | 7 | Time series; tách gọn theo signal/cluster (tránh nhồi 10 targets rối) |
| OTel Exporter Queue Utilization (%) | 16 | 5 | 8 | 7 | Time series; giữ nhãn `exporter` + `k8s_cluster_name`, guard `capacity == 0` |
| OTel Collector Runtime Memory & CPU | 0 | 12 | 12 | 7 | Time series; Hub + Spokes (heap/sys/limit) |
| OTLP Transport / mTLS Health | 12 | 12 | 12 | 7 | Time series/Stat; handshake/export errors & latency |
| *Row: Hub Storage & Query Backends* | 0 | 19 | 24 | 1 | Row |
| Thanos Sidecar Uploads & Query Health | 0 | 20 | 8 | 7 | Time series; upload failures + queries in-flight (kèm health gate tránh `No data` vô nghĩa) |
| Loki & Tempo Ingest/Query Health | 8 | 20 | 8 | 7 | Time series; **bổ sung mới** — ingest rate & 5xx/error rate của Hub backends |
| Storage PVC Capacity (Monitoring & Storage) | 16 | 20 | 8 | 7 | Bar/Time series; used %, free bytes, capacity của Prometheus/Loki/Tempo/MinIO |

### 4.6 D06 — Incident Investigation
**Câu hỏi:** Chuyện gì vừa xảy ra, entity nào bị ảnh hưởng, và bằng chứng liên kết giữa Alert – Metrics – Logs – Traces là gì?

| Row / Panel | x | y | w | h | Type & Content |
|---|---:|---:|---:|---:|---|
| Incident Alert Timeline | 0 | 0 | 24 | 6 | Logs/Table; alert firing/resolved, severity, cluster, service |
| Targeted Service RED Latency & Errors | 0 | 6 | 12 | 7 | Time series; P95 & error/s theo `$cluster`, `$service` |
| Targeted Pod Restarts & Memory | 12 | 6 | 12 | 7 | Time series; **top-k** khi `$pod=All` để tránh rối biểu đồ |
| K8s OOM & Warning Events (Hub + Spokes) | 0 | 13 | 12 | 8 | Logs; gom cả Hub + Spokes, tôn trọng `$cluster`, `$namespace`, `$pod` |
| Scoped Pre-Kill / Incident Logs | 12 | 13 | 12 | 8 | Logs; tôn trọng `$cluster`, `$namespace`, `$service`, `$pod` |
| Linked Incident Traces | 0 | 21 | 24 | 8 | Table (Tempo); lọc `$cluster`, `$service`, `$trace_id`, **Data Link mở Tempo Waterfall** |

---

## 5. Hub Monitoring Workstream (Priority #1)

Antigravity phải tạo **Hub Coverage Scorecard** (`component, expected, observed, health, last_observed, source`) từ live manifests/inventory (không hardcode số lượng), phủ đủ:
1. **Hub K8s Nodes & Pods:** Node Ready, CPU, RAM, Disk, Network, Pod Phases, Restarts, OOM.
2. **Hub OTel Collector:** Accepted/refused/failed (3 signals), exporter queue, runtime memory/CPU.
3. **Metrics Backend:** Prometheus targets/TSDB, Thanos sidecar upload & query.
4. **Logs & Traces Backends:** Loki ingest/query/errors, Tempo receiver/query/errors.
5. **Object Storage & UI:** MinIO availability & PVC usage, Grafana pod/datasource health.
6. **SLO & Alerting:** Pyrra rule evaluation, Alertmanager/Robusta delivery.

---

## 6. Query, Cardinality & UX Guardrails

- **Prometheus/Thanos:** Xác minh metric tồn tại trên live API trước khi dùng; không cộng trung bình precomputed quantiles; luôn dùng `top-k` cho bảng/biểu đồ pod; kiểm tra Thanos deduplication.
- **Loki:** Giữ indexed labels ổn định; không biến `trace_id`, `request_id`, `url` thành label; chỉ liên kết trace khi có `trace_id` thật trong log record.
- **Tempo:** Kiểm tra riêng ingest health và query health; trace không tìm thấy có thể do sampling chứ không chắc là không có traffic.
- **UX:** Kiểm thử hiển thị trên màn hình `1680×900` và laptop nhỏ; không để refresh 15s làm quá tải Thanos/Loki/Tempo trên k3d local.

---

## 7. Required Antigravity Audit Deliverables

1. **Dashboard Inventory & Code-Review Findings:** Danh sách toàn bộ lỗi kỹ thuật, biến bị bỏ quên, metric lệch giữa Hub và Spoke trong D01–D06.
2. **Panel-to-Contract Matrix:** Map từng panel tới `telemetry-contracts/docs/telemetry-contract.md` với trạng thái `SUPPORTED` / `PARTIALLY_SUPPORTED` / `NOT_SUPPORTED` / `CONFLICT` / `UNKNOWN`.
3. **Three-Cluster Coverage Matrix:** Bảng đối chiếu `aws-k3d`, `azure-k3d`, `hub-k3d` trên cả 3 signals (Metrics, Logs, Traces).
4. **No-Data & Zero-Fill Audit:** Xác định rõ từng panel đang `No data` là do chưa có sự kiện (cần health gate), sai query, hay thiếu nguồn thu thập.
5. **Change Proposal & Approval Decision:** Đề xuất thay đổi tối thiểu, rủi ro cardinality, kế hoạch test và kết luận `APPROVE` / `APPROVE WITH CONDITIONS` / `BLOCKED`.

---

## 8. Test Scenarios (Demo Acceptance)

| Scenario | Expected Evidence |
|---|---|
| Normal workload across all 3 clusters | D01 healthy (đủ 3 cluster); D02 infra đủ Hub+Spokes; D04 RED/traces; D05 throughput > 0 |
| Stop Spoke OTel Collector | D05 throughput tụt & collector down; D01 coverage warning |
| Stop Hub OTLP receiver | Spokes vẫn sống nhưng D05 báo Hub ingestion/transport lỗi; D01 cảnh báo Hub |
| Fill exporter queue | D05 queue utilization tăng đúng theo exporter; failed/refused hiện nếu tràn |
| Stop Prometheus/Thanos/Loki/Tempo target | D05 báo `Target unavailable`, không báo giả `0` |
| Controlled service error / latency | D01 error ratio tăng; D04 RED & Slow/Error Traces; D06 liên kết đủ Metrics–Logs–Traces |
| Controlled Pod restart / OOM (Spoke & Hub) | D02 restart/OOM hiện đủ; D06 timeline, events và scoped logs |
| Invalid test certificate / Test SARIF / Test SOAR | D03 hiện cảnh báo cert/mTLS, số lượng finding kèm scan health, và audit SOAR |

---

## 9. Definition of Done

- [ ] Antigravity đã đọc `telemetry-contracts/docs/telemetry-contract.md`, `rules/`, `docs/` và hoàn tất code-review D01–D06.
- [ ] Cả 3 cluster (`aws-k3d`, `azure-k3d`, `hub-k3d`) có coverage đầy đủ và nhất quán (Hub là công dân hạng nhất).
- [ ] Mọi lỗi hardcode (`25 * avg`), biến template bị bỏ quên và lỗi parser LogQL/TraceQL đã được sửa.
- [ ] Phân biệt rạch ròi `0` thật với `No telemetry` / `Target unavailable` trên toàn bộ dashboard.
- [ ] Data Links drilldown (D01 → D02/D04/D06, D04/D06 → Tempo/Loki Explore) hoạt động mượt, bảo toàn thời gian và biến lọc.
- [ ] Tier-1 metadata hiển thị rõ `provenance`; không làm phình dashboard bằng các cột cloud-native trống.
- [ ] Các kịch bản healthy & failure trong Mục 8 đã được kiểm chứng thực tế.