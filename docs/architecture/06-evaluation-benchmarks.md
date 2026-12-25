# 06 — Evaluation Methodology, WAN Emulation & Ablation Benchmarks

> **Document Class:** Domain Deep-Dive (Architecture Companion)  
> **Hardware Ceiling:** WSL2 **4 vCPU / 20 GB RAM** (`hub-k3d`, `aws-k3d`, `azure-k3d`)  
> **Primary Evidence:** [`infra/scripts/wan_netem.py`](../../infra/scripts/wan_netem.py), [`infra/scripts/run_ablation_benchmark.py`](../../infra/scripts/run_ablation_benchmark.py), [`tests/unit/test_wan_netem.py`](../../tests/unit/test_wan_netem.py), [`tests/unit/test_ablation_benchmark.py`](../../tests/unit/test_ablation_benchmark.py)

---

## 1. Problem Statement & Design Invariants

Hai khoảng trống thực nghiệm lớn tồn tại trong môi trường mô phỏng `k3d` cục bộ:

1. **Độ trễ mạng gần như bằng 0:** Trên cùng Docker bridge `mc-monitoring-net`, RTT giữa Spoke Edge (`aws-k3d`, `azure-k3d`) và Hub Gateway (`hub-gateway.hub.multicloud.local:4317`) dưới `1 ms`. Điều này không cho phép kiểm chứng hành vi thực của `tail_sampling` (`decision_wait: 5s`, `num_traces: 2000`), `servicegraph` (`ttl: 10s`, `max_items: 5000`), gRPC HTTP/2 batch retry, và cảnh báo `HubGatewayDroppedSpansHigh` dưới điều kiện WAN thực tế.
2. **Tải thử nghiệm nhỏ và thiếu tự động hóa định lượng:** Công cụ `tests/locust/traffic_generator.py` mặc định chỉ chạy `10–50` users kèm `Connection: close` (dễ nghẽn socket `TIME_WAIT` phía client khi nâng tải), không xuất JSON/CSV/Markdown, và chưa có khung đo **Ablation Study** (`split-pipeline` vs `baseline-unfiltered`).

Ba bất biến thiết kế của bộ công cụ đánh giá:

1. **Zero Permanent RAM Overhead:** Toàn bộ quá trình tiêm độ trễ mạng (`tc netem`) và sinh tải Locust chạy bằng container tạm (`--rm`) hoặc trên máy host, phát sinh **`0 MiB`** RAM thường trú trong 3 cụm `k3d`.
2. **Fail-Safe Cleanup & Input Hardening:** `wan_netem.py` bắt tín hiệu `SIGINT`/`SIGTERM` và luôn xóa root qdisc trong khối `try ... finally`; mọi tham số được giới hạn biên an toàn và kiểm tra regex chống command injection, không dùng `shell=True`.
3. **Honest Empirical Reporting:** Báo cáo này tách bạch rõ harness kiểm chứng (đã triển khai và kiểm thử offline) với số liệu thực nghiệm live (chờ chạy thực tế trên Docker/`k3d` với $n \ge 5$ lần lặp).

---

## 2. Architecture & Data/Control Flow

![D7 Evaluation WAN Ablation](../diagrams/editorial/D7_Evaluation_WAN_Ablation.png)
*Hình 7: Kiến trúc thực nghiệm giả lập mạng WAN (`tc netem`) và Ablation Benchmark 300–500 users (`D7_Evaluation_WAN_Ablation.png`).*

Kịch bản thực nghiệm hai chiều (2D Matrix):
- **Chiều tải (Load Dimension):** `steady-300` (300 users, `spawn-rate 10/s`, `300s` = 5 phút) và `soak-500` (500 users, `spawn-rate 10/s`, `900s` = 15 phút).
- **Chiều mạng (WAN Dimension):** `baseline` (`0ms` / `0%` loss), `regional-wan` (`50ms ± 5ms` jitter / `0.2%` loss), và `intercontinental-wan` (`150ms ± 10ms` jitter / `1.0%` loss).
- **Chiều kiến trúc (Ablation Dimension):** `split-pipeline` (cấu hình mặc định: Edge tính `spanmetrics` và lọc trước, Hub chạy `servicegraph` + `tail_sampling`) đối chiếu với `baseline-unfiltered` (tắt pre-filtering và đẩy `probabilistic` sampling lên `100%` qua ConfigMap patch tạm).

---

## 3. Implementation & Configuration Evidence

### 3.1 WAN Emulation Wrapper (`infra/scripts/wan_netem.py`)

Wrapper tác động trực tiếp ở tầng gói TCP/TLS thông qua `tc netem` trong container tạm chia sẻ network namespace với `k3d-hub-k3d-serverlb` (giữ nguyên hành vi HTTP/2 framing, TLS 1.3 handshake và retransmission của gRPC):

```python
DEFAULT_TARGET = "k3d-hub-k3d-serverlb"
DEFAULT_IFACE = "eth0"
DEFAULT_IMAGE = "nicolaka/netshoot:v0.13"

PROFILES: dict[str, dict[str, float]] = {
    "baseline": {"delay_ms": 0.0, "jitter_ms": 0.0, "loss_pct": 0.0},
    "regional-wan": {"delay_ms": 50.0, "jitter_ms": 5.0, "loss_pct": 0.2},
    "intercontinental-wan": {"delay_ms": 150.0, "jitter_ms": 10.0, "loss_pct": 1.0},
}
```

Các chốt an toàn chính trong [`infra/scripts/wan_netem.py`](../../infra/scripts/wan_netem.py):
- **Biên tham số (`validate_netem_params`):** `0 <= delay_ms <= 2000`, `0 <= jitter_ms <= 500`, `0 <= loss_pct <= 20.0`.
- **Chống injection & tag trôi:** `TARGET_RE`, `IFACE_RE`, và `validate_image()` từ chối tag `:latest`.
- **Dọn dẹp an toàn (`run_with_netem`):** Cài handler cho `SIGINT`/`SIGTERM`, thực thi lệnh con dưới `try ... finally`, và luôn gọi `tc qdisc del dev <iface> root` kể cả khi lệnh con lỗi hoặc bị ngắt.

### 3.2 Load & Ablation Harness (`infra/scripts/run_ablation_benchmark.py`)

Harness điều phối headless Locust dựa trên [`tests/locust/locustfile.py`](../../tests/locust/locustfile.py) (sử dụng HTTP keep-alive thay cho `Connection: close` của `urllib`), truy vấn tự động Prometheus/Thanos và Loki, và xuất đồng thời `results.json`, `summary.csv`, `report.md`:

| Preset / CLI Flag | Giá trị mặc định | Mục đích |
| :--- | :--- | :--- |
| `--preset steady-300` | `300` users, `spawn_rate=10`, `300s` (5m) | Đánh giá trạng thái ổn định (~100–150 req/s với `wait_time` 1–3s) |
| `--preset soak-500` | `500` users, `spawn_rate=10`, `900s` (15m) | Tìm điểm gãy (GC pause JVM, `memory_limiter`, `PodOOMKilled`, áp lực PVC `10Gi`) |
| `--mode` | `split-pipeline` \| `baseline-unfiltered` | Chọn nhánh Ablation Study |
| `--dry-run` | Boolean flag | Chạy kiểm thử toàn bộ parser và xuất báo cáo offline bằng fixture xác định |

Các PromQL/LogQL chỉ số thu thập (`PROMQL_QUERIES` trong `run_ablation_benchmark.py`):
- **Hub/Spoke Memory & CPU:** `sum by (k8s_cluster_name) (container_memory_working_set_bytes)` và `sum by (k8s_cluster_name) (rate(container_cpu_usage_seconds_total[1m]))`.
- **OTel Backpressure:** `sum(otelcol_exporter_send_failed_spans_total)` và `sum(otelcol_processor_refused_spans_total)`.
- **WebUI Latency:** `P50/P95/P99` từ Locust CSV (fallback sang `traces_spanmetrics_duration_milliseconds_bucket` cho `service_name="teastore-webui"`).
- **OOM & Alert Ingest Latency:** `sum(ALERTS{alertname="PodOOMKilled"})` và trung bình `t_loki_ingested - t_alert_starts_at` từ `{job="alertmanager-history"}`.

### 3.3 Result Table Template (Awaiting Live Experiment Numbers)

Bảng dưới đây là mẫu tổng hợp kết quả thực nghiệm (mỗi ô lặp $n \ge 5$ lần trên WSL2 `4 vCPU / 20 GB RAM`). Toàn bộ giá trị định lượng hiện ở trạng thái **`TBD`** chờ phiên chạy live trên Docker/`k3d`:

| Mode | Load Preset | WAN Profile (`delay / jitter / loss`) | Hub RAM (MiB, mean ± sd) | Spoke RAM (MiB, mean ± sd) | CPU (cores) | P50 / P95 / P99 (ms) | Error Rate (%) | Span Failed / Refused | `PodOOMKilled` | Alert Latency (ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `split-pipeline` | `steady-300` (5m) | `baseline` (`0ms / 0ms / 0%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |
| `split-pipeline` | `steady-300` (5m) | `regional-wan` (`50ms / 5ms / 0.2%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |
| `split-pipeline` | `steady-300` (5m) | `intercontinental-wan` (`150ms / 10ms / 1.0%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |
| `split-pipeline` | `soak-500` (15m) | `intercontinental-wan` (`150ms / 10ms / 1.0%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |
| `baseline-unfiltered` | `steady-300` (5m) | `baseline` (`0ms / 0ms / 0%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |
| `baseline-unfiltered` | `steady-300` (5m) | `intercontinental-wan` (`150ms / 10ms / 1.0%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |
| `baseline-unfiltered` | `soak-500` (15m) | `intercontinental-wan` (`150ms / 10ms / 1.0%`) | TBD | TBD | TBD | TBD / TBD / TBD | TBD | TBD / TBD | TBD | TBD |

---

## 4. Design Trade-offs & Alternatives

| Decision Dimension | Selected Design | Alternative Considered | Rationale & Residual Risk |
| :--- | :--- | :--- | :--- |
| **WAN Emulation Layer** | `tc netem` via ephemeral `nicolaka/netshoot:v0.13` (`--net=container:`) | Application-level Python sleep / proxy | `tc netem` tác động chuẩn ở tầng gói TCP/TLS, tái tạo đúng HTTP/2 multiplexing và retransmission của gRPC mTLS 1.3. Đánh đổi: yêu cầu capability `NET_ADMIN` tạm thời. |
| **Load Generator Engine** | Headless Locust (`HttpUser` keep-alive) | `tests/locust/traffic_generator.py` (`urllib` + `Connection: close`) | Tránh nghẽn cổng tạm và `TIME_WAIT` phía client ở mức `300–500` users. Đánh đổi: yêu cầu cài đặt/chạy CLI Locust trong phiên đo. |
| **Ablation Toggle Strategy** | ConfigMap patch tạm ngoài Git | Duy trì nhánh Helm values thứ hai lâu dài | Giữ cấu hình canonical sạch, tránh drift song song giữa hai pipeline. Đánh đổi: quy trình benchmark cần chạy bước patch & khôi phục có kiểm soát. |
| **Result Reporting** | Deterministic `--dry-run` + `TBD` template | Ghi ước lượng lý thuyết vào bảng kết quả | Bảo đảm trung thực học thuật; số liệu chỉ được điền sau khi hoàn tất $n \ge 5$ phiên chạy live trên `k3d`. |

---

## 5. Verification & CI Guardrails

1. **Offline Unit Tests (chạy mặc định trong CI, không cần Docker):**
   - `pytest tests/unit/test_wan_netem.py -v` — xác nhận validate biên tham số, từ chối `:latest`, tạo danh sách lệnh `tc netem` chuẩn, và cơ chế `finally` dọn dẹp qdisc khi gặp ngoại lệ/signal.
   - `pytest tests/unit/test_ablation_benchmark.py -v` — xác nhận chế độ `--dry-run`, parse Locust CSV, cấu trúc đầu ra `results.json`/`summary.csv`/`report.md`.
2. **Static Security & Lint Checks:**
   - `ruff check infra/scripts/wan_netem.py infra/scripts/run_ablation_benchmark.py tests/unit/test_wan_netem.py tests/unit/test_ablation_benchmark.py`
   - `bandit -r infra/scripts/wan_netem.py infra/scripts/run_ablation_benchmark.py -lll` (không sử dụng `shell=True`).
3. **Live Experiment Commands (sau khi bật Docker Desktop & `make up`):**
   - Kiểm chứng kết hợp độ trễ WAN và steady-state 5 phút:
     ```bash
     python3 infra/scripts/wan_netem.py run --profile intercontinental-wan -- \
       python3 infra/scripts/run_ablation_benchmark.py --mode split-pipeline --preset steady-300
     ```
   - Kiểm chứng soak test 15 phút (500 users):
     ```bash
     python3 infra/scripts/wan_netem.py run --profile intercontinental-wan -- \
       python3 infra/scripts/run_ablation_benchmark.py --mode split-pipeline --preset soak-500
     ```
   - Xác minh qdisc đã được xóa sạch sau phiên đo bằng `python3 infra/scripts/wan_netem.py status`.
