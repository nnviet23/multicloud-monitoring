# Multi-Cloud Observability AI Engine V4.6 (MC-CausalGraph-AIOps) & V3 Reference

> 📘 **Tài liệu Hướng dẫn Chi tiết Từ Con Số 0 (Dành cho Người Mới Làm AI & Bảo vệ Đồ án):**
> Đọc **[`docs/ai-engine-v46-complete-guide.md`](../docs/ai-engine-v46-complete-guide.md)** — giải thích cặn kẽ từng khái niệm AI cơ bản, toán học, kiến trúc 6 trụ cột + 2 mở rộng V4.6, luồng mã nguồn, ví dụ tính tay, kết quả thực nghiệm và 15 câu hỏi bảo vệ đồ án!

Module AI giám sát độ tin cậy đa đám mây (**Multi-Cloud Reliability & AIOps**) trên hệ thống microservices TeaStore trải rộng trên 3 cụm Kubernetes (`hub-k3d`, `aws-k3d`, `azure-k3d`), gồm hai thế hệ có thể đối chứng trực tiếp:
- **Model V4.6 (`configs/model_config_v4.yaml` → `models/saved_v4/`, phiên bản hoàn thiện khuyến nghị nghiên cứu & đồ án):** **MC-CausalGraph-AIOps** — kết hợp **6 trụ cột cốt lõi + 2 cơ chế chống lỗi tàng hình V4.6** vượt trội rõ rệt so với luật tĩnh, thuật toán toán học cố định, đọc log thô và autoencoder độc lập:
  1. **MC-STGAT (`models/stgat_predictor.py`)**: Mạng đồ thị chú ý không–thời gian bất biến hoán vị xuyên cụm (`209,581` tham số, chạy `~6 ms/chu kỳ` trên CPU) với các đầu tự giám sát (*Structural Causal Equilibrium* không rò rỉ thuộc tính sức khỏe, *Causal Onset Forecaster*, *LOFO Conditional Predictor*, *Peer QPS Conservation*, *Multi-Horizon*) và nén `asinh` chống bùng nổ OOD.
  2. **Trụ cột 1b — Bảo toàn Lưu lượng Đồ thị Bất biến Tỷ lệ & Chịu Lỗi Byzantine (`GraphTrafficConservationModel`, `models/stgat_predictor.py`)**: Học tỉ lệ lưu lượng cặp `q_i(t) ≈ r_{i,j} · q_j(t)` hoàn toàn từ các dịch vụ hàng xóm (`j ≠ i`, tự động loại nút heartbeat `teastore-registry` không cần hardcode), bất biến tỷ lệ từ `0.01×` tới `1000×` flash crowd, phát hiện **Traffic Amplification Storm** và **Silent Traffic Blackhole (HTTP 200 OK, 0 log)** ngay cả khi 2 dịch vụ lỗi kép đồng thời hoặc thiếu 1 peer.
  3. **Hierarchical Split Conformal + EVT-GPD & Conformal Test Martingale (`models/conformal_evt.py`)**: Cung cấp $p$-value conformal không phụ thuộc phân phối với bảo toàn chính xác `upper_tail_quantiles` (`0.0000` trượt ngưỡng qua JSON, $\alpha = 0.003$, $\tau_{\text{global}} = 5.5315$), bộ giám sát concept drift Page-Hinkley/ACI có cổng chống nhiễm sự cố, và **Trụ cột 2b — Vovk-Fedorova Conformal Test Martingale** tích lũy bằng chứng tuần tự bắt gọn lỗi tàng hình dưới ngưỡng SLO (`CPU 34%`, `DB 107ms`, `RAM 69.5%`) cùng xả phục hồi 2 bước đơn điệu tích lũy.
  4. **Online Loki Log Intelligence (`models/log_intelligence.py`)**: Truy vấn trực tiếp OTLP logs từ Grafana Loki (`{exporter="OTLP"}`), khai phá mẫu log bằng cây tiền tố Drain trực tuyến có cổng chống tự nhiễm baseline và phân cấp `WARN` tường minh, phát hiện *silent log-only fault* và chắt lọc Top-3 mẫu log nguyên nhân gốc thay vì đổ hàng nghìn dòng log thô cho kỹ sư đọc tay.
  5. **Multimodal Graph-Causal RCA (`models/causal_rca.py`)**: Dung hợp thuộc tính phản thực (*zero-leakage counterfactual attribution*), bóc tách distributed trace Tempo ($T_{\text{WAN}}, T_{\text{self}}, T_{\text{DB}}$ + cạnh gọi trực tiếp + suy luận WAN vật lý), lift mẫu log Loki, bằng chứng Martingale/Traffic Conservation và thứ tự khởi phát qua *Causal Personalized PageRank* (có `active_callee_floor` chống `registry` chiếm đoạt, `sink_nodes`, và báo đồng thời `co_active_entities` khi lỗi kép xuyên cloud), kèm phân loại 10 cơ chế lỗi + phát hiện lỗi lạ (`UNKNOWN_NOVEL_FAULT`).
  6. **Proactive Pre-Failure Forecasting (`models/predictive_health.py`)**: Ước lượng Theil-Sen + kiểm định đơn điệu Mann-Kendall + phát hiện *GC-thrashing heap pinning* có cổng nhận thức tải flash crowd (`is_flash_qps_surge`), dự báo thời gian tới ngưỡng OOM/SLO (*Time-to-Breach*) kèm khoảng tin cậy 90% với **`0/896` (0.000%) cảnh báo sớm giả** trên toàn bộ tập erratic, workday và flash crowd 100 user.
  7. **Incident Memory & Runbook RAG (`models/incident_memory.py`, `models/remediation.py`)**: Truy xuất sự cố lịch sử tương đồng bằng cosine similarity và RAG cục bộ TF-IDF trên `docs/runbooks/runbook-*.md` tạo bản tóm tắt chẩn đoán (*Incident Intelligence Brief*) có hành động khắc phục cụ thể.
- **Model V3 (`configs/model_config_v3.yaml` → `models/saved_v3/`, mặc định tương thích ngược):** Per-Entity Z-Score Standardized Universal GRU + TCN Autoencoders + Tempo Trace Span Decomposition RCA.

> **Báo cáo thực nghiệm & đánh giá toàn diện V4.6 vs V3 vs Luật tĩnh / Toán học cố định, Benchmark công khai RCAEval (69 sự cố) & Tiêm lỗi tàng hình Live 3 cụm (`run01`–`run05`):**
> xem [`experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md`](../experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md).

---

## 0. Tóm tắt Kết quả Định lượng V4.6 vs Baseline (Held-Out, RCAEval & Live Stealth Injection)

### 0.1. Đối chứng trên Tập Held-Out Đa Đám Mây (`benchmark_v46_final.json`)

| Phương pháp | Held-Out FPR (896 mẫu erratic+workday+100u flash) | Recovery Tail FPR (không refresh) | Held-Out Fault Det / Loc | ROC-AUC (Held-Out) | PR-AUC (Held-Out) | Attribution OOD Leakage (`http_5xx` RAM) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Static Threshold Rules** | `0.11%` | `0.00%` | `19/19` (`89.5%` loc) | `0.8959` | `0.8455` | Mù tương quan dưới ngưỡng SLO |
| **Robust 3.5-Sigma Z-Score** | `1.00%` | `2.67%` | `19/19` (`100%`) | `0.9376` | `0.9007` | Mù lỗi đa biến dưới 3.5σ |
| **Mahalanobis Distance** | `1.23%` | `0.00%` | `19/19` (`100%`) | `0.9387` | `0.9042` | Không có đồ thị/log/nguyên nhân |
| **Isolation Forest** | `2.46%` | `7.67%` | `9/19` (`31.6%`) | `0.6029` | `0.2334` | Bỏ sót 3/3 lỗi CPU held-out |
| **AI Engine V3 (GRU+TCN AE)** | `0.00%` | `14.33%` | `19/19` (`100%`) | `0.9209` | `0.6329` | Bùng nổ MSE=`7569`, đổ lỗi RAM `×47,240` |
| **AI Engine V4.6 (MC-STGAT + Conformal-EVT + Martingale + Conservation)** | **`0.00%`** (`0` EW giả!) | **`0.67%`** *(All-36: **`0.55%`**, cắt **21.4×** vs V3)* | **`19/19` (`100%`)** *(All-36: **`36/36`**, `100%` loc)* | **`0.9671`** *(All-36: **`0.9683`**)* | **`0.9228`** *(All-36: **`0.9323`**)* | **Score ổn định `7.04`, `error_rate_5xx=84.9%`, RAM `7.3%` (`6/6` đúng)** |

### 0.2. Kiểm chứng Trực tiếp Tiêm Lỗi Tàng Hình & Đối Kháng Live trên 3 Cụm Kubernetes (`run03`, `run04`, `run05`)

| Phương pháp (Chấm công bằng Alert-Only trên cùng telemetry live 3 cụm) | `run03` (5 lỗi tàng hình live) Det / Loc / FP | `run04` (3 lỗi xác nhận) Det / Loc / FP (`settle=20s`) | `run05` (Flash 4.4× + Lỗi kép xuyên cloud, **0 Loki ERROR**) Det / Loc / FP |
| :--- | :---: | :---: | :---: |
| Raw Loki Log `ERROR` Rule | `1/5` / `1/5` / `0.00%` | `1/3` / `1/3` / `0.00%` | `0/3` / `0/3` / `0.00%` |
| Static PromQL SLO Rules | `1/5` / `0/5` / `0.00%` | `1/3` / `1/3` / `0.00%` | `1/3` / `0/3` / `0.00%` |
| Robust 3.5-Sigma / Mahalanobis | `2/5` / `1/5` / `0.00%` | `1/3` / `0/3` / `0.00%` | `1/3` / `0/3` / `0.00%` |
| Isolation Forest / AI V3 (GRU+TCN) | `0/5` / `0/5` (`5.13%` / `0%`) | `0/3` / `0/3` (`3.85%` / `0%`) | `0/3` / `0/3` (`0.00%`) |
| AI V4-Core *(bỏ Martingale & Conservation)* | `1/5` / `1/5` / `0.00%` | `0/3` / `0/3` / `0.00%` | `0/3` / `0/3` / `0.00%` |
| **AI Engine V4.6 Full (`MC-CausalGraph-AIOps`)** | **`5/5 (100%)` / `5/5 (100%)` / `0.00%`** | **`3/3 (100%)` / `3/3 (100%)` / `0.00%`** | **`3/3 (100%)` / `3/3 (100%)` / `0.00%`** *(định vị đồng thời 2 lỗi kép!)* |

### 0.3. Benchmark Độc lập Công khai **RCAEval** (69 Sự cố Đa Phương Thức, `benchmark_rcaeval_v46_final.json`)
* Static 3-Sigma Rule: `63.8%` AC@1 (`MRR 0.7500`), **sụp đổ còn `22.2%`** trên Train Ticket 41 dịch vụ.
* **MC-CausalRCA V4.6 (Metrics + Drain Logs + Trace Causal Graph)**: **`87.0%` AC@1** (`97.1%` AC@3, `94.8%` Avg@5, **`MRR 0.9191`**) — tăng **`+23.2%`** tổng thể và **`+61.1%`** trên Train Ticket 41 dịch vụ (**`83.3%` AC@1 / `100.0%` AC@3**)!

```bash
# Huấn luyện, kiểm thử, đánh giá & chạy AI Engine V4.6 (MC-CausalGraph-AIOps)
make ai-train-v4           # Train MC-STGAT + hiệu chỉnh Conformal-EVT, Martingale & Pairwise Conservation
make test-ai               # Chạy toàn bộ 102 unit & regression tests (tests/chaos/)
make ai-benchmark-v4       # So sánh 6 phương pháp + Ablation + 5 bài kiểm tra vượt luật tĩnh
make ai-benchmark-rcaeval  # Đánh giá độc lập trên tập công khai RCAEval (69 sự cố đa phương thức)
make ai-run-v4             # Chạy detector V4.6 thời gian thực (Prometheus + Tempo + Loki -> :9108)
```

---

## 1. Kiến trúc Tổng thể (AI Engine V4.6 `MC-CausalGraph-AIOps` & V3 Reference)

> Sơ đồ dưới đây mô tả kiến trúc hoàn thiện **AI Engine V4.6 (`MC-CausalGraph-AIOps`)** (khuyến nghị cho đồ án & vận hành). Mô hình kế thừa **V3 (`GRU + TCN Autoencoder`, ngưỡng `1.6`, `models/saved_v3/`)** vẫn được giữ song song để đối chứng thực nghiệm và tương thích ngược.

```mermaid
flowchart TD
    subgraph MultiCloudClusters["3 Kubernetes Clusters (k3d)"]
        AWS["AWS-k3d<br/>(WebUI, Auth, Image, Registry, Recommender)"]
        AZURE["Azure-k3d<br/>(Persistence, MariaDB teastore-db)"]
        HUB["Hub-k3d<br/>(OTel Gateway, Prometheus/Thanos, Tempo, Loki)"]
        AWS -->|mTLS 1.3 OTLP Metrics/Traces/Logs| HUB
        AZURE -->|mTLS 1.3 OTLP Metrics/Traces/Logs| HUB
    end

    subgraph MultimodalIngestion["Multimodal Telemetry Ingestion (10s Cycle)"]
        PROM["Prometheus / Thanos (:9090)<br/>8 Universal Entity Features"]
        TEMPO["Grafana Tempo Trace API (:3200)<br/>Call Edges + T_WAN / T_self / T_DB"]
        LOKI["Grafana Loki OTLP Logs (:3100)<br/>{exporter='OTLP', job=~'teastore-.*|mariadb|mysql'}"]
        HUB --> PROM
        HUB --> TEMPO
        HUB --> LOKI
        CAL["EntityCalibrator<br/>log1p(qps) + Robust Z-Score + Online Auto-Calibration"]
        PROM --> CAL
    end

    subgraph CoreAI["AI Engine V4.6 (MC-CausalGraph-AIOps — ~6–10ms CPU)"]
        STGAT["Pillar 1: MC-STGAT (209,581 params)<br/>asinh + MultiScale Conv1d/GRU + Cross-Cloud GAT<br/>eq_head (Zero Leakage) + Onset + LOFO + Top-2/RMS"]
        CONS["Pillar 1b: Pairwise Traffic Conservation<br/>Scale-Invariant Ratios + Byzantine Median<br/>(Auto-excludes registry; Catches Amp & Blackhole)"]
        CEVT["Pillar 2 & 2b: Conformal-EVT + Martingale + Drift<br/>Exact upper_tail_quantiles (α=0.003, τ=4.70/5.53)<br/>Vovk-Fedorova Martingale (ε=0.65, λ=5.20)<br/>Incident-Gated ACI / Page-Hinkley Drift"]
        DRAIN["Pillar 3: Online Drain Log Intelligence<br/>3-Level Prefix Tree + Anti-Self-Poisoning<br/>Explicit WARN Priority + Top-3 Distilled Templates"]
        PRED["Pillar 5: Proactive Health Forecaster<br/>Theil-Sen + Mann-Kendall + GC Heap-Pinning<br/>Flash-Crowd Guard (0/896 False Early Warnings)"]
        CAL --> STGAT
        TEMPO --> STGAT
        PROM --> CONS
        PROM --> PRED
        STGAT --> CEVT
        LOKI --> DRAIN
    end

    subgraph CausalRCAAndAction["Pillar 4 & 6: Causal RCA, Memory, Runbook RAG & Outputs"]
        RCA["Multimodal Causal Personalized PageRank<br/>active_callee_floor + sink_nodes + co_active_entities<br/>10 Fault Prototypes + UNKNOWN_NOVEL_FAULT"]
        RAG["IncidentMemoryBank (Cosine) + Local TF-IDF Runbook RAG<br/>7-Section Incident Intelligence Brief"]
        OUT["Closed-Loop Outputs<br/>20 Prometheus Metrics (:9108) · Grafana Panels 7–10 · Telegram"]
        CEVT --> RCA
        CONS --> RCA
        DRAIN --> RCA
        TEMPO --> RCA
        RCA --> RAG
        PRED --> RAG
        RAG --> OUT
    end
```

---

## 2. Vector 8 Đặc trưng Thực thể Phổ quát (8 Universal Entity Features)

Thay vì đóng cứng số cột theo từng tên dịch vụ, cả **AI Engine V4.6** và **V3** đều tự động phát hiện mọi cặp thực thể $e = (\text{cloud\_provider}, \text{service\_name})$ đang hoạt động trên Prometheus và trích xuất vector chuẩn $\mathbf{x}_e^{(t)} \in \mathbb{R}^8$ (`ai-engine/data/collector.py`):

| STT | Tên đặc trưng (`feature`) | Biểu thức PromQL Vectorized (`by (cloud_provider, service_name)`) | Tính bất biến khi Scale Pods / Thêm Cloud |
| :-: | :--- | :--- | :--- |
| **1** | `qps` | `sum by (cloud_provider, service_name) (rate(http_server_request_duration_seconds_count[1m]))` | Biến ngoại sinh (`log1p(qps)` trước Z-Score); đầu vào Định luật Bảo toàn Lưu lượng |
| **2** | `server_latency_p95` | `histogram_quantile(0.95, sum by (le, cloud_provider, service_name) (rate(http_server_request_duration_seconds_bucket[1m])))` | Bất biến với số lượng pod (`1 -> N` replicas) |
| **3** | `client_latency_p95` | `histogram_quantile(0.95, sum by (le, cloud_provider, service_name) (rate(http_client_request_duration_seconds_bucket[1m])))` + `Tempo T_WAN` | Đo trực tiếp độ trễ gọi liên dịch vụ / xuyên cloud |
| **4** | `error_rate_5xx` | `sum by (cloud_provider, service_name) (rate(http_server_request_duration_seconds_count{http_response_status_code=~"5.."}[1m]))` | Phát hiện lỗi HTTP 5xx cục bộ tại từng dịch vụ |
| **5** | `max_pod_cpu_pct` | `clamp_max(max by (cloud_provider, service_name) (sum by (..., host_name) (rate(jvm_cpu_time_seconds_total[1m])) and on (...) (ACTIVE_JVM_PODS)) * 100, 100)` | `%` của 1 core trên pod bận nhất; dùng `max by` nên không bị pha loãng khi scale-out |
| **6** | `max_pod_ram_pct` | `max by (cloud_provider, service_name) (sum by (..., host_name) (jvm_memory_used_bytes{heap}) / sum by (..., host_name) (jvm_memory_limit_bytes{heap})) * 100` | Bắt đỉnh JVM Heap của pod cao nhất trong dịch vụ |
| **7** | `ram_floor_2m_pct` | $\min_{\tau \in [t-120\text{s},\, t]} \text{max\_pod\_ram\_pct}_e^{(\tau)}$ | Phân biệt Memory Leak thật (sàn RAM dâng cao) với răng cưa JVM GC bình thường |
| **8** | `gc_pause_rate` | `sum by (cloud_provider, service_name) (rate(jvm_gc_duration_seconds_sum[1m]))` | Tốc độ dừng JVM (*stop-the-world*) để dọn rác bộ nhớ (`s/s`) |

---

## 3. Khả năng Mở rộng Động & Bóc tách Distributed Trace Xuyên Đám Mây

### 3.1. Chuẩn hóa Z-Score Theo Từng Thực thể, `log1p(qps)` & Online Auto-Calibration
* Với **Model v3** (`configs/model_config_v3.yaml`, mặc định), lưu lượng `qps` được biến đổi qua $\log(1 + \text{qps})$ (`models/feature_transforms.py`, lưu dưới khóa `__feature_transforms__` trong `entity_baselines.json`) trước khi chuẩn hóa Z-score, giúp flash-crowd tăng mạnh lưu lượng không làm bão hòa tuyến tính.
* Mỗi thực thể $e = (\text{cloud}, \text{service})$ có đường cơ sở riêng $(\boldsymbol{\mu}_e, \boldsymbol{\sigma}_e)$ lưu trong [`models/saved_v3/entity_baselines.json`](models/saved_v3/entity_baselines.json):
  $$z_{e, k}^{(t)} = \text{clip}\left(\frac{x_{e, k}^{(t)} - \mu_{e, k}}{\max(\sigma_{e, k}, s_{\min, k})}, -10.0, +10.0\right)$$
* **Khi thêm Pod mới (Horizontal Pod Autoscaling)**: Cùng thực thể $(\text{cloud}, \text{service})$, các chỉ số `max_pod_cpu_pct`, `max_pod_ram_pct`, `server_latency_p95` giữ nguyên ý nghĩa vật lý — không cần huấn luyện lại mô hình.
* **Khi thêm Cloud Provider mới hoặc Microservice mới**: `EntityCalibrator` tự động thu thập 30 mẫu đầu tiên (Online Auto-Calibration) để tính $(\boldsymbol{\mu}_{e_{\text{new}}}, \boldsymbol{\sigma}_{e_{\text{new}}})$ và đưa ngay vào `GRUAutoencoder` + `TCNAutoencoder` mà không cần sửa code hay train lại trọng số mạng.

### 3.2. Toán học Bóc tách Span Xuyên Đám Mây (`TempoTraceAnalyzer`)
Khi một request `/product` đi qua chuỗi gọi đồng bộ xuyên đám mây (`AWS:teastore-webui` $\to$ `Azure:teastore-persistence` / `AWS:teastore-auth` $\to$ `AWS:teastore-recommender`), `TempoTraceAnalyzer` truy vấn trực tiếp Tempo API (`/api/search` & `/api/traces/<traceID>`) và phân rã từng span con $S_i$:
1. **Độ trễ truyền dẫn mạng WAN một chiều cô lập cho từng thực thể đích ($T_{\text{WAN}}$)**:
   $$T_{\text{WAN}}(\text{Cloud}_{\text{root}} \to S_i) = \min\left(\Delta_{\text{pre}}(S_i),\; \Delta_{\text{post}}(S_i)\right)$$
   trong đó $\Delta_{\text{pre}}(S_i) = t_{\text{start}}(S_i) - t_{\text{end}}(S_{i-1})$ và $\Delta_{\text{post}}(S_i) = t_{\text{start}}(S_{i+1}) - t_{\text{end}}(S_i)$. Công thức $\min(\Delta_{\text{pre}}, \Delta_{\text{post}})$ cô lập chính xác độ trễ mạng WAN của nhánh gọi $S_i$ mà không làm nhiễm sang span kế cận.
2. **Thời gian tự xử lý nội tại của từng dịch vụ ($T_{\text{self}}$)**:
   $$T_{\text{self}}(S) = \max\left(0,\; T_{\text{server\_span}}(S) - \sum_{c \in \text{children}(S)} T(c) - T_{\text{remote\_WAN\_wait}}(S)\right)$$
3. **Thời gian truy vấn SQL tại tầng dữ liệu ($T_{\text{DB}}$)**:
   Trích xuất trực tiếp từ các span `db.system = "mysql"` (`SELECT teadb.*`) trên `Azure:teastore-persistence`.

---

## 4. Kết quả Huấn luyện & Kiểm thử Thực nghiệm 4 Kịch bản Đa Đám Mây

> **Kết quả hiện hành (2026-11-27, lab 3 cụm `hub-k3d`/`aws-k3d`/`azure-k3d`, Model v3 — mặc định):** xem
> [báo cáo đánh giá Model v3 vs v2](../experiments/reports/report_ai-engine-v3-random-users_20261127.md).
> Model v3 (`configs/model_config_v3.yaml`, artifact tại `models/saved_v3/`, ngưỡng quyết định **1.6** chọn bằng replay sweep) bổ sung dữ liệu người dùng ngẫu nhiên sạch trên lab 3 cụm + biến đổi `log1p` cho `qps`:
> - **Held-out flash crowd (`run04`, 100 user, persistence 1160 QPS)**: v3 đạt **0/333** báo động giả (v2: 26), bắt 1/1 sự cố OOM thật sau 21.5 s.
> - **Held-out workday (`run03`)**: **0/306** báo động giả, bắt 3/3 sự cố thật (22.1–32.0 s).
> - **Chiến dịch tiêm lỗi live trên lab 3 cụm**: 2/2 lỗi WAN + 5/5 lỗi dịch vụ PASS, **0 cảnh báo ở mọi pha hồi phục**.
> - Model v2 vẫn được giữ nguyên tại `configs/model_config.yaml` / `models/saved/` (hash tại `model_v2_sha256.txt`) để đối chiếu ngược; báo cáo lịch sử v2 xem tại [report_ai-engine-v2-evaluation_20261113.md](../experiments/reports/report_ai-engine-v2-evaluation_20261113.md).
> Các mục 4.1–4.2 bên dưới là kết quả lịch sử của bản đầu tiên, không so sánh trực tiếp được.

### 4.1. Hiệu năng Hội tụ & Kiểm định Không Rò rỉ Dữ liệu (Zero-Leakage Validation & Calibration)
* **Chia dữ liệu theo thời gian chống rò rỉ (`split_entities_chronologically`)**: `666` dòng thực thể sạch (`111 chu kỳ × 6 thực thể`) được tách theo trục thời gian cho từng thực thể **trước khi** tính baseline và **trước khi** tạo cửa sổ trượt:
  * Tập huấn luyện (`train_df`): `534` dòng (`89` chu kỳ đầu $\times$ `6` thực thể), dùng **độc quyền** để ước lượng `entity_baselines.json` (`fit_scope = "train_only"`) và sinh `468` cửa sổ gốc $\to$ `2,808` cửa sổ huấn luyện tăng cường (`12 × 8`).
  * Tập kiểm định (`val_df`): `132` dòng tương lai độc lập (`22` chu kỳ cuối $\times$ `6` thực thể), sinh `66` cửa sổ kiểm định (`12 × 8`) với **0 mẫu thời gian chồng lấn** (`train_timestamps ∩ val_timestamps = ∅`).
* **Thống nhất chấm điểm Training & Inference (`models/scoring.py`)**: Cả bước hiệu chỉnh ngưỡng (`train.py`) và bước giám sát thời gian thực (`detector.py`, `evaluate_test.py`) dùng chung hàm `compute_directional_errors` và `DualSlidingWindowScorer`.
* **Universal GRU Autoencoder**: Best Disjoint Validation SmoothL1 Loss = **`0.035668`** (Epoch 13).
* **Universal TCN Autoencoder**: Best Disjoint Validation SmoothL1 Loss = **`0.000048`** (Epoch 40).
* **Universal Isolation Forest**: Disjoint Validation Normal Accuracy = **`100.00%`**.
* **Ngưỡng quyết định bất thường (`recommended_threshold_p99`)**: **`0.3500`** (Disjoint Validation P99 = `0.020693`, Max = `0.021904`).
* **Kiểm định risk score (`likelihood_pct`)**: Hàm logistic neo tại ngưỡng MSE ở 50% và mức cơ sở ở 1%. Bản hiệu chỉnh 31/10 dùng `min(current_mse, short_mean_mse)`, đạt Brier `0.000090`, ECE `0.009078`, Log-Loss `0.009123` trên normal validation và reference fault tổng hợp. `calibration_verified` chỉ áp dụng trong phạm vi này; chưa chứng minh đây là xác suất lỗi production.

### 4.2. Kết quả Kiểm thử Thực tế trên 3 Cụm `k3d` (`AWS`, `Azure`, `Hub`)

| Kịch bản Kiểm thử | Mô tả Thao tác Thực tế | Kết quả Phát hiện (`Verdict`) | Điểm MSE Thực tế | Kết quả Khoanh vùng Nguyên nhân Gốc rễ (`RCA`) |
| :--- | :--- | :---: | :---: | :--- |
| **Test 1: Normal Erratic Traffic** | Traffic hỗn loạn 10–50 users (`Flash-Crowd`, `Burst-Spike`), WAN `10ms` bình thường | **100% HEALTHY** (`0.0%` False Alarm, `8/8 TN`) | `0.20 -> 0.045` (`< 0.3500`) | Không báo động giả |
| **Test 2: AWS WAN Latency (`250ms`)** | Tiêm `tc netem delay 250ms 20ms` vào `k3d-aws-k3d-server-0` | **ALERT** (Phát hiện 100%) | `4.58 -> 6.49` (`> 0.3500`) | `[CROSS_CLOUD_WAN_DELAY] aws->azure (azure:teastore-persistence)` |
| **Test 3: Azure WAN Latency (`180ms`)** | Tiêm `tc netem delay 180ms 15ms` vào `k3d-azure-k3d-server-0` | **ALERT** (Phát hiện 100%) | `5.07 -> 5.25` (`> 0.3500`) | `[CROSS_CLOUD_WAN_DELAY] aws->azure (azure:teastore-persistence) (T_WAN=202ms)` |
| **Test 4: Pod Scale-Out (`1 -> 2` Pods)** | `kubectl scale deploy/teastore-recommender --replicas=2` trên `aws-k3d` | **100% HEALTHY** (`0.0%` False Alarm) | `< 0.3500` | Bất biến hoàn toàn khi tăng gấp đôi số Pod mà không cần train lại |

---

## 5. Hướng dẫn Thực thi & Vận hành (Runbook)

Quy trình hiện hành (mặc định dùng **Model v3**: `ai-engine/configs/model_config_v3.yaml` -> `ai-engine/models/saved_v3/`; dữ liệu thô bất biến trong `experiments/raw/<run_id>/`, mỗi run có manifest):

```bash
# 0. Kiểm thử nhanh offline & benchmark 11 kịch bản (Model v3 mặc định)
make test-ai
make ai-benchmark

# 1. Thu dữ liệu bình thường (warm-up 180 s, collector + probe logger, chu kỳ 10 s)
tests/scripts/run_data_collection.sh <YYYYMMDD>_teastore_normal-baseline_runNN 14400 4 50
# 2. Preprocess (data.raw_csv_paths, blocked split, log1p qps) -> processed_v3/, slo_guards.json; train
python3.12 ai-engine/data/preprocess.py && OMP_NUM_THREADS=8 python3.12 ai-engine/training/train.py
# 3. Đánh giá chỉ-mô-hình trên dữ liệu thật đã ghi; quét ngưỡng; đổi điểm vận hành có bằng chứng
python3.12 ai-engine/inference/replay_eval.py --normal <csv>... --chaos <campaign>/wan <campaign>/service
python3.12 scripts/threshold_sweep.py experiments/processed/<date>_threshold-sweep_<model>.json --thresholds ... --normal ... --chaos ...
python3.12 ai-engine/training/recalibrate.py --threshold <t> --evidence <sweep.json> --reason "<lý do>"
# 4. Chạy detector thời gian thực (mặc định v3, cổng metrics :9108; đặt AI_METRICS_HOST=0.0.0.0 nếu Prometheus trong hub-k3d scrape qua host.k3d.internal:9108)
make ai-run
# hoặc: python3.12 ai-engine/inference/detector.py --interval 10 --metrics-host 0.0.0.0
# (Muốn đối chiếu model v2 cũ: thêm --config ai-engine/configs/model_config.yaml)
# 5. Tiêm lỗi thật trên lab (detector --interval 10 --disable-telegram do runner khởi chạy)
scripts/run_fault_campaign.sh <YYYYMMDD>_teastore_fault-campaign_runNN 12
```

Lệnh lịch sử (topology/feature cũ):

```bash
# 1. Thu thập dữ liệu thực thể đa đám mây từ Prometheus
python3.12 ai-engine/data/collector.py --duration 1200 --interval 6 --output ai-engine/data/raw/multicloud_entity_baseline.csv

# 2. Phân tích khám phá dữ liệu (EDA) & Tiền xử lý Z-Score theo từng thực thể
python3.12 ai-engine/data/analyze_data.py
python3.12 ai-engine/data/preprocess.py

# 3. Huấn luyện Universal GRU + TCN Autoencoders + Isolation Forest
python3.12 ai-engine/training/train.py

# 4. Chạy bộ kiểm thử 11 kịch bản chuẩn hóa và RCA (--benchmark)
python3.12 ai-engine/inference/evaluate_test.py --benchmark

# 5. Khởi chạy Giám sát & Khoanh vùng Nguyên nhân Gốc rễ Xuyên Cloud Thời gian thực
#    (hiện tại: --interval 10 để khớp chu kỳ train; thêm --disable-telegram khi thí nghiệm)
python3.12 ai-engine/inference/detector.py --interval 10
```

---

Xem [tests/chaos/README.md](../tests/chaos/README.md) để chạy test hành vi AI,
replay có kiểm tra kết quả kỳ vọng và tiêm lỗi WAN thật với khôi phục tự động.

### Cập nhật xử lý online và kiểm thử 31/10/2026

Preprocessing điền dữ liệu thiếu theo quá khứ sau khi chia train/validation.
Detector dùng histogram counter delta của request mới, xác nhận phục hồi trước
khi giảm lịch sử latency/5xx/CPU và giữ nguyên lịch sử memory/GC. Mẫu export lặp
không tự xác nhận một cảnh báo mới. Gauge của JVM không còn hoạt động bị loại
khỏi discovery/CPU/RAM; telemetry lỗi hoặc thiếu entity bắt buộc cho trạng thái
mô hình UNKNOWN thay vì HEALTHY giả.
Điểm ensemble hiện dùng GRU và TCN; artifact Isolation Forest chỉ là baseline
offline, không được detector load và không tham gia quyết định online.

Mỗi entity `(cloud_provider:service_name)` có `DualSlidingWindowScorer` riêng
(`MultiEntityScorer` trong `models/scoring.py`): cảnh báo bền vững (sustained)
chỉ bật khi **cùng một entity** vượt ngưỡng liên tiếp, và likelihood export ra
`ai_anomaly_likelihood_percent` là của chính entity đó. Bản ghi detector tách
`model_alert` (autoencoder) khỏi `guard_reasons` (luật SLO); `evaluate_test.py`
chấm riêng `model_only`, `guard_only` và `combined`.

Auto-calibration cho entity mới chỉ dùng mẫu khi probe end-to-end và 5xx khỏe,
và ghi vào overlay `models/saved/entity_baselines.runtime.json` (gitignored);
`entity_baselines.json` do huấn luyện tạo ra không bị sửa lúc runtime.
`ram_floor_2m_pct` dùng cửa sổ thời gian 120 giây ở cả collector lẫn detector.
`max_pod_cpu_pct` = CPU của pod bận nhất tính theo **% của một core** từ
`rate(jvm_cpu_time_seconds_total[1m])`. Công thức cũ
(`jvm_cpu_recent_utilization_ratio * jvm_cpu_count`) bão hòa ở 100% trên host 16
core nên dữ liệu/model huấn luyện trước 2026-11-12 không so sánh được với dữ liệu mới.

RCA giữ bằng chứng trace có ID/tuổi tối đa 90 giây trong cùng sự cố, vô hiệu
khi phục hồi và lọc trường hợp CPU làm nhiễu suy luận WAN. `likelihood_pct` là
risk score dựa trên `min(current_mse, short_mean_mse)`;
`window_likelihood_pct` cho biết điểm của lịch sử. Đây chưa phải xác suất sự cố
đã được kiểm định trên tập sự cố production độc lập.

Đọc [báo cáo cải thiện và giới hạn còn lại](../tests/chaos/IMPROVEMENTS-2026-10-31.md)
trước khi diễn giải các kết quả lab lịch sử ở mục 4.2. Runner hiện có CPU JVM,
SQL lock có xác minh độc lập, memory leak JVM thật (tăng dần, giới hạn theo cgroup),
HTTP 5xx và WebUI outage thật.

```bash
# Chỉ hiệu chỉnh lại metadata risk score, giữ nguyên trọng số và ngưỡng MSE
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python3.12 ai-engine/training/recalibrate.py
```

## 6. Cấu trúc Thư mục Module AI V3 & V4

```
ai-engine/
├── configs/
│   ├── model_config_v4.yaml               # Cấu hình AI Engine V4 (MC-STGAT + Conformal-EVT + Loki + Causal RCA)
│   ├── model_config_v3.yaml               # Cấu hình mặc định tương thích ngược (Model v3: GRU+TCN, saved_v3)
│   ├── model_config.yaml                  # Cấu hình lịch sử Model v2 (models/saved/)
│   └── model_config_v3_ablation_nolog.yaml # Cấu hình đối chứng không log1p
├── data/
│   ├── raw/
│   │   └── multicloud_entity_baseline.csv # Dữ liệu thực thể thu thập thực tế trên 2 spoke cloud (AWS, Azure)
│   ├── processed_v4/                      # Cửa sổ đồ thị đa thực thể đồng bộ (train/val tách rời, embargo) cho V4
│   ├── processed_v3/                      # Tập cửa sổ train/val tách rời và audit cho Model v3
│   ├── processed/                         # Tập cửa sổ lịch sử cho Model v2
│   ├── collector.py                       # Bộ thu thập dữ liệu PromQL Vectorized tự động phát hiện thực thể
│   ├── analyze_data.py                    # Phân tích thống kê theo từng thực thể
│   └── preprocess.py                      # Chia thời gian trước, chuẩn hóa train-only & tạo cửa sổ tách biệt
├── models/
│   ├── stgat_predictor.py                 # V4.6: MC-STGAT + Scale-Invariant Byzantine Pairwise Traffic Conservation
│   ├── conformal_evt.py                   # V4.6: Hierarchical Split Conformal + EVT-GPD + Vovk-Fedorova Martingale & Drift
│   ├── predictive_health.py               # V4.6: Proactive Pre-OOM / Latency-Creep Forecaster (Flash-Crowd Aware)
│   ├── log_intelligence.py                # V4.6: Online Drain Log Miner + Anti-Poisoning Scorer + Grafana Loki Client
│   ├── causal_rca.py                      # V4.6: Multimodal Graph-Causal PageRank RCA + Co-Active Multi-Fault + Prototypes
│   ├── incident_memory.py                 # V4.6: Cosine-Similarity Multimodal Incident Fingerprint Memory Bank
│   ├── remediation.py                     # V4.6: Local TF-IDF Runbook RAG Advisor & Incident Brief Synthesizer
│   ├── feature_transforms.py              # Biến đổi đặc trưng trước Z-score (log1p cho qps, Model v3+)
│   ├── guards.py                          # Giới hạn SLO guard học từ tập huấn luyện sạch
│   ├── scoring.py                         # Module chấm điểm định hướng & hiệu chỉnh xác suất lỗi dùng chung
│   ├── gru_autoencoder.py                 # V3: Universal GRU Autoencoder (input_dim=8)
│   ├── tcn_autoencoder.py                 # V3: Universal TCN Autoencoder (input_dim=8)
│   ├── saved_v4/                          # Artifact Model V4.6 (stgat_predictor.pt, threshold_config.json, incident_memory.json, sha256)
│   ├── saved_v3/                          # Artifact Model V3 (ngưỡng 1.6, entity_baselines.json, model_v3_sha256.txt)
│   └── saved/                             # Artifact lịch sử Model V2 (v1/v2 sha256, giữ nguyên để đối chiếu)
├── inference/
│   ├── detector.py                        # Engine thời gian thực hỗ trợ cả V4.6 (MC-STGAT+Loki+Tempo) và V2/V3
│   ├── v4_engine.py                       # Bộ điều phối thống nhất toàn bộ 6 trụ cột + mở rộng stealth V4.6
│   ├── evaluate_test.py                   # Công cụ thẩm định Ground-Truth & Benchmark
│   ├── replay_eval.py                     # Replay dữ liệu thật đã ghi qua một phiên bản model (FP, phát hiện, khoanh vùng)
│   ├── streaming.py                       # Histogram delta, TraceEvidence (+ khoanh vùng cloud WAN), LatencyRecovery
│   └── test_runs/                         # Log và JSON kết quả kiểm thử thực tế
├── evaluation/
│   ├── benchmark_suite.py                 # So sánh 6 phương pháp + Ablation + 5 bài stress-test vượt luật tĩnh
│   ├── rcaeval_benchmark.py               # Đánh giá trên bộ dữ liệu công khai peer-reviewed RCAEval (RE2/RE3)
│   ├── stealth_eval.py                    # Đối chứng công bằng 8 phương pháp trên chiến dịch tiêm lỗi tàng hình live
│   └── generate_thesis_plots.py           # Sinh 6 biểu đồ định lượng chất lượng đồ án tốt nghiệp
└── training/
    ├── train_v4.py                        # Pipeline tiền xử lý đồ thị, huấn luyện MC-STGAT & hiệu chỉnh Conformal/Martingale/Conservation V4.6
    ├── train.py                           # Pipeline huấn luyện mô hình V3
    └── training_report.md                 # Báo cáo kết quả huấn luyện
```

> **Xem thêm:**
> - Hướng dẫn học tập & giải thích chi tiết từ con số 0 cho người mới: [`docs/ai-engine-v46-complete-guide.md`](../docs/ai-engine-v46-complete-guide.md)
> - Báo cáo thực nghiệm & đánh giá đồ án: [`experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md`](../experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md)
> - Bộ tiêm lỗi tàng hình & đối kháng live 3 cụm: [`tests/chaos/run_stealth_faults.py`](../tests/chaos/run_stealth_faults.py) & 102 test trong [`tests/chaos/`](../tests/chaos/)
