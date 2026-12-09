# Cẩm nang Toàn diện AI Engine V4.6 (`MC-CausalGraph-AIOps`): Từ Con Số 0 Đến Bảo vệ Đồ án Tốt nghiệp

> **Dành cho ai?** Tài liệu này được viết riêng cho bạn — **người mới bắt đầu trong lĩnh vực Trí tuệ Nhân tạo (AI)** nhưng được giao xây dựng, đánh giá và bảo vệ một hệ thống AI giám sát đa đám mây (**AIOps**) cho đồ án cuối kỳ / khóa luận tốt nghiệp.
>
> **Cam kết của tài liệu:**
> - **Không giả định bạn đã biết AI, Deep Learning hay Toán xác suất nâng cao.** Mọi khái niệm đều đi theo 4 bước: *(1) Ví dụ đời thường dễ hình dung → (2) Bản chất toán học giải thích từng ký hiệu → (3) Tính tay bằng con số thật → (4) Chỉ rõ nằm ở file nào, hàm nào trong mã nguồn*.
> - **100% số liệu, công thức, tên lớp, tên file đều khớp chính xác với mã nguồn và kết quả thực nghiệm V4.6 hiện tại trong kho lưu trữ này** — không có số liệu bịa đặt hay lý thuyết suông.
> - **Đọc xong bạn sẽ làm chủ được cả 3 thứ:** Hiểu bản chất AI của mình, đọc hiểu & sửa được code thực tế, và **tự tin trả lời mọi câu hỏi phản biện hóc búa của hội đồng**.

---

## Lộ trình Đọc Theo 3 Cấp độ

Tùy quỹ thời gian hiện tại, bạn có thể đọc theo 3 lộ trình:

| Lộ trình | Thời gian | Đọc các chương nào? | Mục tiêu đạt được |
| :--- | :---: | :--- | :--- |
| **Cấp 1 — Nắm bức tranh lớn & chuẩn bị slide** | ~45 phút | Chương 1 → Chương 2 → Chương 10 → Chương 12 | Hiểu bài toán, biết AI V4.6 hơn luật tĩnh & V3 ở đâu, thuộc 15 câu trả lời bảo vệ đồ án. |
| **Cấp 2 — Hiểu tường tận toàn bộ 6 trụ cột AI** | ~2–3 giờ | Đọc liền mạch Chương 1 → Chương 9 + Phụ lục A | Hiểu sâu cơ chế từng trụ cột (STGAT, Bảo toàn lưu lượng, Conformal-EVT, Martingale, Drain Log, Causal PageRank, Theil-Sen/MK, RAG). |
| **Cấp 3 — Làm chủ mã nguồn & tự chạy thực nghiệm** | ~1 ngày | Đọc toàn bộ + mở từng file ở Chương 11 & tự chạy lệnh | Biết chính xác từng hàm trong `ai-engine/`, tự tinh chỉnh `model_config_v4.yaml`, tự train, benchmark và demo live. |

---

## Mục lục Chi tiết

1. [Chương 1: Nền tảng AI & Machine Learning cho Người Mới (AI 101)](#chương-1-nền-tảng-ai--machine-learning-cho-người-mới-ai-101)
2. [Chương 2: Bức tranh Bài toán — Tại sao Luật Tĩnh, Thống kê, Đọc Log Thô & AI Cũ (V3) Thất bại?](#chương-2-bức-tranh-bài-toán--tại-sao-luật-tĩnh-thống-kê-đọc-log-thô--ai-cũ-v3-thất-bại)
3. [Chương 3: Dữ liệu Đầu vào — 8 Đặc trưng Thực thể Phổ quát, Tiền xử lý Không Rò rỉ & Tăng cường Vật lý](#chương-3-dữ-liệu-đầu-vào--8-đặc-trưng-thực-thể-phổ-quát-tiền-xử-lý-không-rò-rỉ--tăng-cường-vật-lý)
4. [Chương 4: Trụ cột 1 & 1b — Mạng Đồ thị Không–Thời gian `MC-STGAT` & Định luật Bảo toàn Lưu lượng Đồ thị](#chương-4-trụ-cột-1--1b--mạng-đồ-thị-khôngthời-gian-mc-stgat--định-luật-bảo-toàn-lưu-lượng-đồ-thị)
5. [Chương 5: Trụ cột 2 & 2b — Hiệu chuẩn Conformal-EVT, Conformal Test Martingale & Giám sát Concept Drift](#chương-5-trụ-cột-2--2b--hiệu-chuẩn-conformal-evt-conformal-test-martingale--giám-sát-concept-drift)
6. [Chương 6: Trụ cột 3 — Trí tuệ Log Trực tuyến với Grafana Loki & Thuật toán Drain](#chương-6-trụ-cột-3--trí-tuệ-log-trực-tuyến-với-grafana-loki--thuật-toán-drain)
7. [Chương 7: Trụ cột 4 — Khoanh vùng Nguyên nhân Gốc Đồ thị Nhân quả Đa phương thức (`MC-CausalRCA`)](#chương-7-trụ-cột-4--khoanh-vùng-nguyên-nhân-gốc-đồ-thị-nhân-quả-đa-phương-thức-mc-causalrca)
8. [Chương 8: Trụ cột 5 & 6 — Dự báo Chủ động Pre-Failure, Bộ nhớ Sự cố & Runbook RAG](#chương-8-trụ-cột-5--6--dự-báo-chủ-động-pre-failure-bộ-nhớ-sự-cố--runbook-rag)
9. [Chương 9: Một Chu kỳ 10 Giây Thời gian Thực Diễn ra Như Thế Nào? (End-to-End & Prometheus `:9108`)](#chương-9-một-chu-kỳ-10-giây-thời-gian-thực-diễn-ra-như-thế-nào-end-to-end--prometheus-9108)
10. [Chương 10: 6 Tầng Kiểm chứng Khoa học & Câu chuyện Cải tiến V4.5 → V4.6](#chương-10-6-tầng-kiểm-chứng-khoa-học--câu-chuyện-cải-tiến-v45--v46)
11. [Chương 11: Bản đồ Toàn bộ Mã nguồn, Giải mã `model_config_v4.yaml` & Sổ tay Thực hành A→Z](#chương-11-bản-đồ-toàn-bộ-mã-nguồn-giải-mã-model_config_v4yaml--sổ-tay-thực-hành-az)
12. [Chương 12: Cẩm nang Bảo vệ Đồ án — 15 Câu hỏi Hóc búa của Hội đồng & Cách Trả lời Đỉnh cao](#chương-12-cẩm-nang-bảo-vệ-đồ-án--15-câu-hỏi-hóc-búa-của-hội-đồng--cách-trả-lời-đỉnh-cao)
13. [Phụ lục A: Từ điển 45 Thuật ngữ AI & AIOps (A–Z)](#phụ-lục-a-từ-điển-45-thuật-ngữ-ai--aiops-az)

---

# Chương 1: Nền tảng AI & Machine Learning cho Người Mới (AI 101)

Nếu bạn chưa từng học môn Machine Learning nào trước đây, hãy đọc chậm chương này. Toàn bộ hệ thống phức tạp phía sau thực chất đều đứng trên **7 viên gạch nền tảng** rất đời thường dưới đây.

## 1.1. AI, Machine Learning, Deep Learning và AIOps khác nhau thế nào?

Hãy tưởng tượng 4 vòng tròn đồng tâm lồng vào nhau:

```text
┌──────────────────────────────────────────────────────────────────────┐
│  AI (Trí tuệ Nhân tạo): Mọi kỹ thuật giúp máy tính "hành xử thông    │
│  minh" như con người (từ luật if/else cho đến mạng nơ-ron sâu).      │
│  ┌────────────────────────────────────────────────────────────────┐  │
│  │  Machine Learning (Học máy - ML): Thay vì lập trình viên viết  │  │
│  │  sẵn luật cứng ("nếu CPU > 85% thì báo lỗi"), ta cho máy tính  │  │
│  │  TỰ HỌC quy luật từ dữ liệu lịch sử.                           │  │
│  │  ┌──────────────────────────────────────────────────────────┐  │  │
│  │  │  Deep Learning (Học sâu - DL): Một nhánh của ML dùng     │  │  │
│  │  │  Mạng Nơ-ron nhiều lớp (Neural Network) để tự học những  │  │  │
│  │  │  mối quan hệ phi tuyến, chuỗi thời gian và đồ thị cực    │  │  │
│  │  │  kỳ phức tạp mà công thức cổ điển không diễn tả nổi.     │  │  │
│  │  └──────────────────────────────────────────────────────────┘  │  │
│  └────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────┘
  ↳ AIOps (AI for IT Operations): Ứng dụng AI/ML/DL vào vận hành hệ thống
    CNTT (giám sát server, phát hiện sự cố, tìm nguyên nhân gốc rễ, dự báo
    sập hệ thống, đề xuất cách xử lý tự động).
```

**Ví dụ đời thường — "Bác sĩ theo dõi bệnh nhân":**
- **Luật tĩnh (Static Rules)** giống như chiếc đồng hồ báo thức chỉ biết kêu khi nhịp tim > 120 lần/phút. Nếu bệnh nhân đang **nằm ngủ yên** mà nhịp tim 105 lần/phút (rất nguy hiểm!), đồng hồ vẫn im re vì chưa vượt 120. Ngược lại, nếu bệnh nhân đang **chạy bộ** nên nhịp tim lên 130 (hoàn toàn bình thường!), đồng hồ lại hú còi báo động giả!
- **AI Engine V4.6 (`MC-CausalGraph-AIOps`)** giống như một **bác sĩ chuyên khoa giàu kinh nghiệm**:
  - Bác sĩ nhìn thấy bệnh nhân đang chạy bộ (`QPS` tăng mạnh) → dự đoán nhịp tim (`CPU`, `RAM`) phải tăng tương ứng → **không báo động giả**.
  - Bác sĩ nhìn thấy bệnh nhân nằm yên (`QPS` thấp) nhưng tim đập 105, hơi thở gấp nhẹ liên tục nhiều phút → **bắt được bệnh ngầm (`Conformal Test Martingale`)**.
  - Bác sĩ đọc luôn cả kết quả xét nghiệm máu (`Loki Logs`) và chụp CT mạch máu (`Tempo Traces`) để biết chính xác **cơ quan nào bị bệnh trước** (`Causal PageRank RCA`) và **dự báo bao lâu nữa sẽ nguy kịch** (`Proactive Pre-Failure`).

---

## 1.2. Tại sao ta dùng Học Tự Giám Sát (`Self-Supervised Learning`) chứ KHÔNG phải Học Có Giám Sát (`Supervised Learning`)?

Trong Machine Learning có 3 kiểu học chính:

| Kiểu học | Cách hoạt động | Có phù hợp cho giám sát hệ thống microservices không? |
| :--- | :--- | :--- |
| **Học Có Giám Sát (*Supervised Learning*)** | Bạn phải gán nhãn sẵn hàng nghìn mẫu: *"mẫu này là lỗi CPU"*, *"mẫu này là lỗi DB"*, *"mẫu kia là bình thường"*. | **KHÔNG đủ!** Vì trong thực tế sản xuất (*production*), lỗi thật rất hiếm (99.9% thời gian hệ thống chạy bình thường) và **luôn xuất hiện các kiểu lỗi hoàn toàn mới chưa từng gặp** (*zero-day / novel faults*). Nếu chỉ học phân loại các lỗi cũ, mô hình sẽ mù tịt trước lỗi mới! |
| **Học Không Giám Sát (*Unsupervised Learning*)** | Không cần nhãn, gom cụm hoặc cô lập điểm lạ (vd. *Isolation Forest*). | Dễ bỏ sót các mối quan hệ theo thời gian và cấu trúc gọi giữa các dịch vụ (thực nghiệm cho thấy *Isolation Forest* chỉ bắt được `9/19` lỗi held-out và `0/3` lỗi CPU!). |
| **Học Tự Giám Sát (*Self-Supervised Learning*) — Cách V4.6 sử dụng!** | Chỉ huấn luyện trên **dữ liệu lúc hệ thống chạy bình thường** (`anomaly_label == 0`). Ta tự tạo ra các "bài tập đố vui" ngay từ chính dữ liệu bình thường: *"Nếu tôi che giấu CPU của dịch vụ A, chỉ cho bạn xem lượng người dùng (QPS) và trạng thái 5 dịch vụ hàng xóm, bạn đoán xem CPU của A đáng lẽ phải bằng bao nhiêu?"* | **CỰC KỲ PHÙ HỢP!** Khi mô hình đã thuộc làu "luật vật lý lúc hệ thống khỏe mạnh", thì **bất kỳ lỗi nào — kể cả lỗi chưa từng thấy bao giờ** — cũng sẽ làm thực tế **lệch khỏi kỳ vọng khỏe mạnh** $\Rightarrow$ bị phát hiện ngay! |

> **Câu thần chú dễ nhớ cho hội đồng:** *"Hệ thống AI V4.6 không cần học thuộc hàng nghìn kiểu lỗi. Nó học **quy luật cân bằng khỏe mạnh** của cả hệ sinh thái đa đám mây bằng Học Tự Giám Sát; hễ thực tế vi phạm quy luật cân bằng đó, hệ thống phát hiện được cả lỗi quen lẫn lỗi hoàn toàn mới."*

---

## 1.3. Dữ liệu đi vào AI trông như thế nào? (Feature Vector, Sliding Window, Tensor)

Máy tính không hiểu "web đang chậm". Nó chỉ hiểu **con số**.

1. **Đặc trưng (*Feature*):** Một chỉ số đo được của dịch vụ tại một thời điểm. Trong hệ thống của ta, mỗi dịch vụ có đúng **8 đặc trưng** (`F = 8`): lưu lượng (`qps`), độ trễ server, độ trễ client, tỷ lệ lỗi 5xx, CPU, RAM đỉnh, sàn RAM 2 phút, tốc độ dọn rác JVM GC.
2. **Vector đặc trưng (*Feature Vector*):** 8 con số đó xếp thành một hàng ngang:
   $$
   \mathbf{x}_e^{(t)} = [x_1, x_2, x_3, x_4, x_5, x_6, x_7, x_8] \in \mathbb{R}^8
   $$
   trong đó $e$ là một **thực thể (*Entity*)** ví dụ `azure:teastore-persistence`, còn $t$ là thời điểm lấy mẫu (cứ mỗi **10 giây** lấy 1 mẫu).
3. **Cửa sổ trượt (*Sliding Window*):** Chỉ nhìn 1 thời điểm duy nhất thì không biết CPU đang **tăng vọt**, **đứng yên**, hay **đang giảm về bình thường**. Vì vậy ta gom **12 thời điểm liên tiếp** (`W = 12`, tức $12 \times 10\text{s} = 120\text{ giây} = 2\text{ phút}$ gần nhất) thành một bảng `12 hàng × 8 cột`. Cứ sau 10 giây, bỏ dòng cũ nhất ở đầu, thêm dòng mới nhất ở cuối — giống như khung cửa sổ trượt dọc theo trục thời gian!
4. **Tensor 3 chiều của cả hệ thống đa đám mây `(N, W, F)`:**
   - Trong hệ thống cũ **V3**, mô hình chỉ nhìn từng dịch vụ riêng lẻ: đầu vào là ma trận `(12, 8)`.
   - Trong hệ thống **V4.6 (`MC-STGAT`)**, ta gom đồng thời **tất cả $N$ dịch vụ đang chạy trên các đám mây** (ví dụ $N = 6$ dịch vụ trên AWS & Azure) vào chung một khối số 3 chiều (**Tensor**) có kích thước **`(N=6, W=12, F=8)`**!
   - Lúc huấn luyện theo từng lô (*mini-batch*) gồm `B = 32` khung cảnh cùng lúc, tensor có kích thước **`(B=32, N=6, W=12, F=8)`**.

```text
         F = 8 đặc trưng (qps, srv_lat, cli_lat, 5xx, cpu, ram, floor, gc)
         ┌─────────────────────────────────┐
         │ t-11: [ ... 8 con số ... ]      │
W = 12   │ t-10: [ ... 8 con số ... ]      │  ← 1 dịch vụ (vd: aws:teastore-webui)
bước     │  ...                            │
(120s)   │ t-0 : [ ... 8 con số ... ]      │
         └─────────────────────────────────┘
              × N = 6 dịch vụ xếp chồng lên nhau = Khối Tensor (6, 12, 8)!
```

---

## 1.4. Chuẩn hóa Z-Score (`Standardization`) là gì? Tại sao bắt buộc phải làm?

Hãy nhìn đơn vị của 8 đặc trưng thô:
- `qps` của `persistence`: dao động từ `20` đến `1,160` request/giây.
- `server_latency_p95`: khoảng `0.005` giây (5 ms).
- `gc_pause_rate`: khoảng `0.001` giây/giây.

Nếu nhét thẳng `1160` và `0.001` vào mạng nơ-ron, mạng sẽ chỉ để ý đến con số lớn (`1160`) mà "lờ tịt" con số nhỏ (`0.001`), dù `gc_pause_rate` tăng từ `0.001` lên `0.05` (tăng 50 lần!) là dấu hiệu chết người sắp OOM!

**Giải pháp — Chuẩn hóa Z-Score theo từng dịch vụ (`Per-Entity Robust Z-Score`):**
Ta đo xem giá trị hiện tại $x$ đang **cách mức bình thường (trung vị $\text{median}$) bao nhiêu lần độ dao động bình thường ($\text{scale}$)**:

$$
z = \text{clip}\left(\frac{x - \text{median}}{\text{scale}},\; -10,\; +10\right)
$$

- $z = 0$: Đúng bằng mức bình thường mọi ngày của chính dịch vụ đó.
- $z = +1$: Cao hơn bình thường 1 đơn vị dao động (vẫn bình thường).
- $z = +5$: Cao bất thường gấp 5 lần biên độ dao động thông thường (rất đáng ngờ!).
- $z = -2$: Thấp hơn mức bình thường 2 đơn vị (ví dụ ban đêm ít khách).

Nhờ vậy, **mọi đặc trưng đều về chung một thang đo** không phụ thuộc đơn vị (ms, %, request/s), và **một mạng nơ-ron duy nhất dùng chung cho mọi dịch vụ** dù `persistence` có 35 QPS còn `recommender` chỉ có 2.5 QPS!

---

## 1.5. Mạng Nơ-ron học như thế nào? (Forward Pass, Loss, Backpropagation, Epoch, Early Stopping)

Hãy hình dung mạng nơ-ron như một **cỗ máy có `209,581` núm vặn điều chỉnh** (gọi là **trọng số / tham số — *parameters / weights***).

1. **Khởi tạo ngẫu nhiên:** Ban đầu `209,581` núm vặn đều đặt bừa → mạng đoán lung tung, sai bét.
2. **Lan truyền xuôi (*Forward Pass*):** Đưa 1 lô 32 khung ảnh dữ liệu bình thường `(32, 6, 12, 8)` vào mạng, mạng tính ra dự đoán $(\hat{\mu}, \hat{\sigma})$.
3. **Tính Hàm mất mát (*Loss Function*):** Đo xem mạng đoán sai nhiều hay ít so với thực tế. Sai càng nhiều, `Loss` càng cao.
4. **Lan truyền ngược (*Backpropagation*) & Cập nhật trọng số (*Optimizer — AdamW*):** Dùng đạo hàm (giải tích) để biết: *"Muốn Loss giảm xuống, núm vặn số 1 phải vặn sang trái một chút, núm vặn số 2 vặn sang phải một chút..."*. Tốc độ vặn gọi là **Learning Rate** (`lr = 0.0018`).
5. **1 Epoch:** Một lượt mạng học qua **toàn bộ** tập dữ liệu huấn luyện (`11,864` cửa sổ).
6. **Overfitting (Học vẹt) & Early Stopping (Dừng sớm):**
   - Nếu cho học quá lâu (ví dụ 200 epoch), mạng sẽ **học thuộc lòng cả nhiễu ngẫu nhiên** trong tập Train (*Overfitting*) — giống học sinh học vẹt đề cương, gặp đề thi thật (tập Validation / Held-Out) thì làm sai.
   - Ta kiểm tra điểm `Val Loss` sau mỗi epoch trên tập Validation tách biệt. Trong `train_v4.py`, nếu sau `9` epoch liên tiếp (`early_stopping_patience = 9`) mà `Val Loss` không giảm thêm, ta **dừng sớm** và lưu lại bộ trọng số tốt nhất (ở V4.6 là **Epoch 10**, `Best Val NLL = -2.189122`).

---

## 1.6. Rò rỉ Dữ liệu (`Data Leakage`) — "Tội ác lớn nhất" trong đồ án AI & Cách ta tránh tuyệt đối

**Data Leakage** xảy ra khi thông tin từ tập kiểm tra (*Validation / Test*) vô tình "lọt" vào quá trình huấn luyện (*Train*). Ví dụ kinh điển sinh viên hay mắc phải:
- Tính `mean`/`std` trên **toàn bộ file CSV** rồi mới chia 80% Train / 20% Val → thông tin tương lai đã lọt vào tham số chuẩn hóa!
- Cắt cửa sổ trượt `12 bước` trước rồi mới chia ngẫu nhiên Train/Val → cửa sổ `[t=1..12]` nằm ở Train còn cửa sổ `[t=2..13]` nằm ở Val: chúng **giống nhau tới 11/12 bước**! Mạng sẽ đạt điểm giả tạo 99.9% trên Val nhưng ra chạy thật thì thất bại thảm hại.

**Cách V4.6 chống Data Leakage 100% (`ai-engine/training/train_v4.py`):**
1. **Chia thời gian theo khối (*Blocked Split*) + Vùng đệm (*Embargo = 12 bước*) TRƯỚC KHI làm mọi thứ.** (Xem chi tiết ở Chương 3.3).
2. Chỉ tính `entity_baselines.json`, `slo_guards.json`, và học tỷ lệ bảo toàn lưu lượng **duy nhất trên phần Train** (`fit_scope = "train_only"`).
3. Kiểm chứng tự động bằng lệnh khẳng định (`assert`): `tr_stamps & val_stamps == ∅` (**0 timestamp chồng lấn** giữa Train và Val).
4. Tập đánh giá cuối cùng (**Held-Out Normal** 896 chu kỳ và **19 lỗi Held-Out** + **5 chiến dịch tiêm lỗi live** + **69 ca RCAEval**) là dữ liệu hoàn toàn tách biệt, mô hình **chưa từng thấy trong đời**.

---

## 1.7. Đọc hiểu các Chỉ số Đánh giá Hiệu năng (Metrics)

Khi đọc các bảng kết quả ở Chương 10 và trả lời hội đồng, bạn chỉ cần nắm chắc **7 chỉ số vàng** sau:

| Chỉ số | Tên tiếng Anh | Ý nghĩa dễ hiểu | Càng cao hay càng thấp càng tốt? |
| :--- | :--- | :--- | :---: |
| **FPR** | *False Positive Rate* | **Tỷ lệ báo động giả:** Trong 100 lần hệ thống hoàn toàn bình thường, AI bấm còi báo nhầm bao nhiêu lần? (Hệ thống thực tế phải gần `0%`, nếu báo giả liên tục kỹ sư sẽ tắt luôn AI!). | **Càng THẤP càng tốt** (V4.6: `0.00%` Held-Out) |
| **Recovery Tail FPR** | *Post-Fault Recovery FPR* | **Đuôi báo giả sau phục hồi:** Sau khi sự cố đã được sửa xong, AI có còn "kêu dai" thêm hàng phút nữa không? | **Càng THẤP càng tốt** (V4.6: `0.67%` vs V3 `14.33%`) |
| **Recall (Detection)** | *True Positive Rate* | **Tỷ lệ phát hiện lỗi:** Trong tổng số lỗi thật xảy ra, AI bắt được bao nhiêu phần trăm? | **Càng CAO càng tốt** (V4.6: `100%`) |
| **ROC-AUC** | *Area Under ROC Curve* | Đo khả năng **tách bạch** điểm số lúc lỗi cao hơn điểm số lúc bình thường trên mọi mức ngưỡng (`0.5` = đoán mò tung đồng xu, `1.0` = tách hoàn hảo). | **Càng gần `1.0` càng tốt** (V4.6: `0.9671`) |
| **PR-AUC** | *Precision-Recall AUC* | Giống ROC-AUC nhưng **khắt khe hơn rất nhiều** khi lỗi hiếm gặp (như trong AIOps). Rất nhạy với báo động giả! | **Càng gần `1.0` càng tốt** (V4.6: `0.9228` vs V3 `0.6329`) |
| **TTD** | *Time to Detect* | **Thời gian phát hiện:** Tính từ giây tiêm lỗi đến giây đầu tiên AI phát cảnh báo (đơn vị: giây). | **Càng NHỎ càng tốt** |
| **AC@k & MRR** | *Accuracy@k & Mean Reciprocal Rank* | Dùng cho **khoanh vùng nguyên nhân gốc (RCA)**: `AC@1` = % số ca AI xếp đúng dịch vụ thủ phạm ở **hạng #1**; `AC@3` = nằm trong Top-3; `MRR` = trung bình của $1/\text{hạng}$ (đứng #1 được `1.0`, đứng #2 được `0.5`, đứng #3 được `0.33`). | **Càng CAO càng tốt** (V4.6 trên RCAEval: `87.0%` AC@1, `MRR 0.9191`) |

---

# Chương 2: Bức tranh Bài toán — Tại sao Luật Tĩnh, Thống kê, Đọc Log Thô & AI Cũ (V3) Thất bại?

## 2.1. Hệ thống Mục tiêu: Đa Đám Mây 3 Cụm Kubernetes & Ứng dụng Microservices TeaStore

Đồ án của bạn vận hành một nền tảng giám sát đa đám mây (**Multi-Cloud Observability Platform**) mô phỏng chân thực bằng **3 cụm Kubernetes (`k3d`)** nối với nhau qua mạng WAN giả lập có độ trễ thực (`tc/netem`: RTT `10ms ± 2ms`, mất gói `0.1%`, mã hóa `mTLS 1.3`):

```text
  Cụm aws-k3d (Compute Spoke)                     Cụm azure-k3d (Data Spoke)
  ┌──────────────────────────────────┐            ┌──────────────────────────────┐
  │ • aws:teastore-webui (Cổng vào)  │───WAN────▶ │ • azure:teastore-persistence │
  │ • aws:teastore-auth (Đăng nhập)  │  (10ms)    │   (Tầng dữ liệu JPA/ORM)     │
  │ • aws:teastore-image (Ảnh SP)    │            │ • MariaDB / MySQL (teadb)    │
  │ • aws:teastore-recommender (Gợi ý)│           │ • OTel Edge Collector        │
  │ • aws:teastore-registry (Đăng ký)│            └──────────────┬───────────────┘
  │ • OTel Edge Collector            │                           │
  └────────────────┬─────────────────┘                           │
                   │      OTLP/gRPC + mTLS 1.3 (Metrics + Logs + Traces)
                   └──────────────────────┬──────────────────────┘
                                          ▼
                        Cụm hub-k3d (Trung tâm Giám sát)
  ┌────────────────────────────────────────────────────────────────────────────┐
  │  OTel Hub Gateway ──▶ Prometheus/Thanos (Metrics :9090)                    │
  │                   ──▶ Grafana Tempo     (Distributed Traces :3200)         │
  │                   ──▶ Grafana Loki      (Container Logs :3100)             │
  │                   ──▶ Grafana UI (:3000) · Pyrra SLO · Alertmanager/Robusta│
  └───────────────────────────────────────┬────────────────────────────────────┘
                                          ▼
         ┌─────────────────────────────────────────────────────────────────┐
         │    AI ENGINE V4.6 (MC-CausalGraph-AIOps) — Chạy thời gian thực  │
         │    • Đọc Metrics + Traces + Logs mỗi 10 giây (~6–10 ms trên CPU)│
         │    • Xuất 20 metrics AI (:9108) -> Grafana Panels 7–10          │
         │    • Gửi Incident Intelligence Brief -> Terminal / JSON / Telegram│
         └─────────────────────────────────────────────────────────────────┘
```

**Luồng một khách hàng xem trang sản phẩm `/product?id=7`:**
1. Khách hàng gửi HTTP tới `aws:teastore-webui`.
2. `webui` lần lượt gọi `aws:teastore-auth` (kiểm tra phiên), `azure:teastore-persistence` (truy vấn SQL MariaDB xuyên mạng WAN lấy thông tin sản phẩm — trung bình ~6 lời gọi cho mỗi trang!), `aws:teastore-recommender` (lấy danh sách gợi ý), `aws:teastore-image` (lấy ảnh sản phẩm).
3. Riêng `aws:teastore-registry` là dịch vụ đăng ký địa chỉ (*Service Discovery*), chỉ nhận nhịp tim (*heartbeat*) định kỳ từ các dịch vụ chứ **không tỉ lệ với lượng khách hàng**.

> **Chi tiết này rất quan trọng!** Lát nữa ở Chương 4 & Chương 7 bạn sẽ thấy sự khác biệt giữa 5 dịch vụ nghiệp vụ và nút hạ tầng `teastore-registry` đóng vai trò quyết định đến thiết kế toán học của V4.6.

---

## 2.2. Tại sao KHÔNG THỂ chỉ dùng Luật Tĩnh, Thống kê Cổ điển, Đọc Log Thô hay AI Cũ (V3)?

Đây là câu hỏi **quan trọng số 1** khi bạn bảo vệ đồ án (*"Sao không viết mấy dòng PromQL `CPU > 85%` cho nhanh, bày đặt AI làm gì?"*). Thực nghiệm trên chính cụm thật của chúng ta đã chứng minh **5 điểm mù chết người** của các cách làm truyền thống:

### Điểm mù 1: Lỗi tàng hình dưới ngưỡng SLO (*Below-SLO / Gray Failures*) — Luật tĩnh & Thống kê 3.5-Sigma mù 100%
Giả sử có mã độc đào tiền ảo chạy ngầm hoặc vòng lặp treo nhẹ chiếm **34% CPU** trên `aws:teastore-recommender` (`stealth_cpu_miner`), trong khi hệ thống ít khách, độ trễ chỉ `5 ms`, HTTP trả `200 OK`, **0 dòng log lỗi**.
- Luật tĩnh hỏi: `CPU > 85%?` → Sai (`34% < 85%`). `Latency > 500ms?` → Sai. → **Im lặng!**
- Thống kê `3.5-Sigma` hỏi: `|z| > 3.5?` → Sai (`z_cpu ≈ 2.7 < 3.5`). → **Im lặng!**
- **AI V4.6** biết: *"Với lượng QPS nhỏ xíu hiện tại, `recommender` chỉ nên dùng ~3% CPU, nhưng nó lại đang ăn 34% CPU liên tục nhiều chu kỳ!"* → `Conformal Test Martingale` tích lũy bằng chứng và **bắt gọn sau 87s (độ tin cậy 94%)**!

### Điểm mù 2: Lỗi Bảo toàn Lưu lượng (*Traffic Amplification* & *Silent Blackhole*) — HTTP 200 OK, 0 Log lỗi!
- **Bão truy vấn nội bộ (`stealth_traffic_amplification`):** Một client nội bộ hoặc lỗi vòng lặp retry bắn thẳng `175 QPS` vào `azure:teastore-persistence` (gấp **5× bình thường**), trong khi `webui/auth/image` vẫn bình thường. Vì máy mạnh nên độ trễ vẫn `4.8 ms`, CPU chỉ `9.4%`, HTTP `200 OK`, **0 dòng log lỗi**! Mọi luật tĩnh, 3.5-Sigma, Mahalanobis, AI V3 đều thấy "mọi thứ đều xanh đẹp!".
- **Hố đen lưu lượng thầm lặng (`stealth_silent_blackhole`):** Lỗi cấu hình định tuyến / feature flag làm `webui` không còn gọi `aws:teastore-recommender` nữa (`QPS` tụt `-96%` từ `2.33/s → 0.09/s`), nhưng `webui` vẫn trả trang web `HTTP 200 OK` (chỉ thiếu phần gợi ý sản phẩm, gây mất doanh thu âm thầm!). **0 lỗi 5xx, 0 log lỗi, Pod vẫn Running 1/1, Probe 200 OK!**
- **Chỉ AI V4.6 (`GraphTrafficConservationModel`)** kiểm tra quy luật bảo toàn lưu lượng giữa các dịch vụ trên đồ thị mới bắt được cả hai loại lỗi này với độ chính xác **100% (`0%` báo động giả khi có Flash Crowd thật tăng tải 4.4×–100×!)**.

### Điểm mù 3: Hiệu ứng Domino lan truyền (*Cascading Failure*) — Sụp đổ hoàn toàn trên hệ thống lớn
Khi MariaDB bị khóa bảng làm `azure:teastore-persistence` chậm lên `400ms`, thì `aws:teastore-webui` (vì gọi `persistence` nhiều lần trong 1 trang) sẽ chậm vọt lên `1,650ms`!
- Luật tĩnh, 3.5-Sigma, và cả AI V3 thấy điểm bất thường của `webui` (`4.6`) **cao hơn** `persistence` (`3.1`) → **đổ lỗi sai cho `webui`**!
- Trên hệ thống lớn **41 microservices (Train Ticket — RCAEval)**, luật 3-Sigma **sụp đổ hoàn toàn xuống `22.2%` AC@1** (tìm sai 4 trên 5 ca!).
- **AI V4.6 (`MC-CausalRCA`)** chạy **Causal Personalized PageRank** trên đồ thị gọi dịch vụ kết hợp thời gian tự xử lý `T_self` từ Trace và log Drain → đạt **`83.3%` AC@1 / `100%` AC@3** trên 41 dịch vụ!

### Điểm mù 4: 4 Lỗi cấu trúc của AI thế hệ cũ (V3: GRU + TCN Autoencoder độc lập)
Kiểm định sâu mã nguồn và thực nghiệm V3 đã phơi bày 4 điểm yếu cốt lõi:
1. **Đường tắt đồng nhất (*Identity Shortcut*) ở TCN:** Chiều nén ẩn `latent_dim = 16` lại **lớn hơn** chiều đầu vào `input_dim = 8` → mạng chỉ cần "copy-paste" đầu vào sang đầu ra (`val_loss = 0.000048`) mà không thực sự học quy luật!
2. **Bùng nổ số học OOD & Rò rỉ sai số tái tạo (*Reconstruction Error Leakage*):** Khi gặp lỗi `http_5xx` nặng ngoài phân phối train, điểm MSE của V3 **bùng nổ lên `7,569.1`** và nghiêm trọng hơn, sai số từ cột `error_rate_5xx` bị **lan sang làm hỏng phần tái tạo cột RAM**, khiến V3 đổ lỗi nhầm **`max_pod_ram_pct` sai lệch `×47,240`** dù RAM hoàn toàn bình thường! Tương tự trong `cpu_saturation`, V3 nổ MSE `4,231.7` và đổ lỗi RAM `×19,339`.
3. **Đuôi báo động giả sau phục hồi (`14.33%` Recovery Tail FPR):** Vì Autoencoder V3 tái tạo nguyên cửa sổ 12 bước (120 giây), nên ngay cả khi sự cố đã sửa xong, dữ liệu lỗi cũ vẫn nằm trong cửa sổ suốt 2 phút làm AI tiếp tục báo động giả!
4. **Mù đồ thị & mù Log Loki:** V3 chấm từng dịch vụ rời rạc và bỏ không toàn bộ dữ liệu log trong Grafana Loki.

### Điểm mù 5: Phản ứng muộn & Quá tải Log thô
- Khi pod bị rò rỉ bộ nhớ (*Memory Leak*), luật tĩnh chỉ báo khi RAM gần chạm nóc `82%` → kỹ sư không kịp trở tay trước khi Kubernetes giết pod (`OOMKilled`).
- Đổ hàng nghìn dòng log thô vào Grafana khiến kỹ sư mất hàng chục phút lọc tay giữa lúc sự cố đang cháy (*Alert Fatigue*).

---

## 2.3. Hành trình Tiến hóa Khoa học: V2 → V3 → V4.0 → V4.1 → V4.2 → V4.3 → V4.5 → V4.6

Thay vì "code một lần rồi xong", hệ thống được phát triển theo đúng phương pháp **Kỹ thuật Thực nghiệm Lặp (*Iterative Scientific Engineering*)**: mỗi phiên bản đều chạy benchmark/live để **tự tìm ra lỗ hổng của chính mình**, sửa bằng nguyên lý toán học chặt chẽ, rồi kiểm chứng lại:

| Thế hệ | Kiến trúc cốt lõi | Thành tựu nổi bật | Hạn chế phát hiện được thúc đẩy bước tiếp theo |
| :--- | :--- | :--- | :--- |
| **V2** | GRU + TCN Autoencoder (chưa `log1p(qps)`) | Chứng minh khả thi mô hình phổ quát 8 đặc trưng. | Bị `26` báo động giả trên flash crowd 100 user. |
| **V3** | Thêm `log1p(qps)` + dữ liệu random-users + ngưỡng `1.6` | `0/333` FP trên flash crowd 100 user; bắt tốt lỗi kinh điển. | Rò rỉ RAM `×47,240`, Recovery Tail FPR `14.33%`, mù đồ thị, mù log Loki, mù `5/5` lỗi tàng hình. |
| **V4.0 (Iter 1)** | Ra đời **6 trụ cột `MC-CausalGraph-AIOps`**: MC-STGAT 3 đầu + Conformal-EVT + Drain Log + CausalRCA + Forecaster + RAG | `0.00%` HO FPR, cắt Recovery FPR xuống `2.00%`, ROC-AUC `0.9522`, PR-AUC `0.8490`. | Ablation phát hiện `fc_head` cộng tuyến tính làm pha loãng lỗi duy trì; log baseline tự nhiễm sau chu kỳ lỗi đầu tiên; lỗi `from_dict`. |
| **V4.1 (Iter 2)** | Đổi `fc` thành onset booster `max(eq, fc)`, nâng `σ_min=0.30`, chống tự nhiễm log, GC heap-pinning forecaster | PR-AUC nhảy vọt `+6.9` điểm (`0.849 → 0.918`), cảnh báo sớm Memory Leak `+20s` trước V3. | Còn `1/896` FP flash crowd ở `α = 0.004`. |
| **V4.2** | Siết rủi ro Conformal-EVT `α = 0.003` + quy gán cân bằng `√σ` | `0.00%` HO FPR, `0.33%` Rec FPR (giảm 43× vs V3). | Live `run01` phơi bày 4 edge case thực chiến (MariaDB WARN, `registry` chiếm PageRank, rớt span WAN, nhãn Outage). |
| **V4.3 (Iter 4)** | Phân cấp `WARN` tường minh, `active_callee_floor` chống `registry` hijack, WAN spanmetrics fallback, Physical Plausibility Guards | Live `run02` đạt `5/5` service PASS + `0` FP phục hồi; RCAEval Train Ticket nhảy lên `83.3%` AC@1 / `100%` AC@3! | Thử thách tiêm lỗi tàng hình phơi bày 4 điểm mù với lỗi dưới ngưỡng `z = 2.4–2.9` và bão/rớt lưu lượng `200 OK`. |
| **V4.5 (Iter 5)** | Thêm **Pillar 1b** (`GraphTrafficConservationModel` Ridge) + **Pillar 2b** (`ConformalMartingaleMonitor`) + QPS-aware CPU gating + nối ngưỡng per-entity | Mở khóa phát hiện `5/5` lỗi tàng hình live (`run03`). | Kiểm định đối kháng phơi bày **5 lỗ hổng sâu** (Ridge giữ `registry` hỏng ở flash 5–10×; trượt ngưỡng JSON `5.53 → 4.95`; `peak_score` dính khóa Martingale; `rate([1m])` rolloff làm Rec FPR `4.00%`; 5 EW giả trên 100u flash). |
| **V4.6 (Final)** | **Sửa triệt để cả 5 lỗ hổng V4.5:** Bảo toàn lưu lượng **tỉ lệ cặp bất biến tỷ lệ + trung vị Byzantine**, bảo toàn chính xác `upper_tail_quantiles`, xả Martingale 2 bước đơn điệu tích lũy + mở khóa `peak_score` + cold-boot QPS gating, Forecaster nhận thức flash crowd, báo đồng thời `co_active_entities` | **`0.00%` HO FPR (`0/896` cả Alert lẫn EW giả!)**, Rec FPR **`0.67%`** (All-36: **`0.55%`**, cắt 21.4× vs V3), ROC/PR-AUC **`0.9671` / `0.9228`**, RCAEval **`87.0%` AC@1**, Live `run03`/`run04`/`run05` đạt **`100%` Det & Loc, `0.00%` FP** (kể cả qua Flash 4.4× & Lỗi kép xuyên cloud!). | Bản hoàn thiện sẵn sàng cho báo cáo & bảo vệ đồ án. |

---

# Chương 3: Dữ liệu Đầu vào — 8 Đặc trưng Thực thể Phổ quát, Tiền xử lý Không Rò rỉ & Tăng cường Vật lý

## 3.1. Giải mã 8 Đặc trưng Thực thể Phổ quát (`8 Universal Entity Features`)

Thay vì tạo hàng trăm cột đóng cứng kiểu `webui_cpu`, `auth_cpu`, `persistence_cpu` (hễ thêm dịch vụ mới hay sang cụm mới là phải viết lại code và train lại từ đầu!), ta thiết kế một **ngôn ngữ chung đúng 8 chiều** cho **mọi microservice trên mọi đám mây** (`ai-engine/configs/model_config_v4.yaml:19-37`, `ai-engine/data/collector.py`):

| # | Tên đặc trưng | Vai trò vật lý | Biến đổi & Nhóm | Sàn độ lệch (`scale_floor`) | Tại sao cần đặc trưng này? |
| :-: | :--- | :--- | :--- | :---: | :--- |
| **0** | `qps` | Số request/giây dịch vụ nhận được | **`log1p(qps)`** · **Ngoại sinh (*Exogenous*)** | `0.25` | Biến "đầu vào tải" giải thích vì sao CPU/RAM tăng lúc đông khách; đồng thời là đầu vào cho Định luật Bảo toàn Lưu lượng. |
| **1** | `server_latency_p95` | Thời gian xử lý đầu-cuối (giây) của 95% request chậm nhất | Nội sinh · Phạt chiều tăng (`UPPER_BOUND`) | `0.035` s (35 ms) | Đo trực tiếp trải nghiệm chậm của dịch vụ. Dùng P95 vì trung bình hay che giấu đuôi chậm, còn P99 hay nhiễu 1 request lẻ. |
| **2** | `client_latency_p95` | Thời gian chờ (giây) khi dịch vụ này gọi dịch vụ khác | Nội sinh · `UPPER_BOUND` | `0.035` s (35 ms) | Phản ánh trực tiếp nghẽn mạng WAN xuyên cloud hoặc downstream chậm (`client_p95 - server_p95` bóc tách trễ WAN!). |
| **3** | `error_rate_5xx` | Tốc độ lỗi HTTP 5xx (lỗi/giây) | Nội sinh · `UPPER_BOUND` | `0.10` /s | Phát hiện lỗi ứng dụng, crash, exception trả 500/502/503/504. |
| **4** | `max_pod_cpu_pct` | % CPU của **pod bận nhất** tính theo 1 core (`rate(jvm_cpu_time_seconds_total[1m])`) | Nội sinh · `UPPER_BOUND` | `12.0` % | Dùng **`max by (cloud, service)`** (không dùng `avg`!) để khi scale 1 → 3 pod mà 1 pod bị treo CPU 100%, tín hiệu **không bị pha loãng**! |
| **5** | `max_pod_ram_pct` | % JVM Heap đang dùng của pod cao nhất | Nội sinh · `UPPER_BOUND` | `12.0` % | Bắt đỉnh sử dụng bộ nhớ tức thời của pod nóng nhất. |
| **6** | `ram_floor_2m_pct` | **Giá trị nhỏ nhất** của `max_pod_ram_pct` trong 120 giây gần nhất | Nội sinh · `UPPER_BOUND` | `10.0` % | **Bí quyết phân biệt Memory Leak vs JVM GC bình thường!** Lúc bình thường RAM lên 80% rồi GC dọn tụt về 40% → sàn 2m vẫn là 40%. Khi rò rỉ thật, GC không dọn được → sàn 2m dâng dần lên 60% → 75% → 85%! |
| **7** | `gc_pause_rate` | Tổng thời gian JVM phải dừng toàn bộ (*stop-the-world*) để dọn rác mỗi giây (`s/s`) | Nội sinh · `UPPER_BOUND` | `0.015` s/s | Khi sắp OOM, JVM cuống cuồng chạy Full GC liên tục làm `gc_pause_rate` vọt mạnh từ `~0.001` lên `>0.05 s/s`. |

### Tại sao cần `physical_scale_floors` (Sàn độ lệch vật lý)?
Hãy tưởng tượng dịch vụ chạy bình thường 4 tiếng không có một lỗi 5xx nào: toàn bộ cột `error_rate_5xx` trong tập Train đều bằng `0.0` → độ lệch chuẩn $\sigma = 0$. Nếu không có sàn `scale_floor = 0.10`, thì khi xuất hiện lỗi nhỏ xíu `0.001/s`, phép chia $(0.001 - 0) / 0$ sẽ gây **chia cho 0 (vô cực)**! Sàn vật lý `scale = max(IQR/MAD/std, scale_floor)` bảo vệ công thức Z-Score luôn ổn định và mang đúng ý nghĩa kỹ thuật (vd. CPU lệch dưới 12% chưa phải chuyện to tát; latency lệch dưới 35ms chỉ là nhiễu mạng bình thường).

### Tại sao `qps` phải đi qua biến đổi `log1p(qps)`?
`log1p(q)` là hàm $\ln(1 + q)$. Khi xảy ra Flash Crowd 100 user, `persistence` tăng từ `30 QPS` lên `1,160 QPS`:
- Nếu không dùng `log1p`: $z_{\text{qps}} = (1160 - 30) / 10 = +113$ → bị cắt kịch trần `+10`, làm mạng mất sạch thông tin tỷ lệ!
- Khi dùng `log1p`: $\ln(1+30) = 3.43$, $\ln(1+1160) = 7.06$ → tăng chỉ $+3.63$, cực kỳ mượt mà, tuyến tính theo **bội số** (tăng gấp đôi tải luôn cộng thêm cùng một khoảng $\ln 2 \approx 0.693$)!

---

## 3.2. Ví dụ Tính Tay: Một Mẫu Dữ liệu đi qua Tiền xử lý & Nén `asinh`

Giả sử tại thời điểm $t$, dịch vụ `aws:teastore-recommender` đang bị tiêm lỗi tàng hình `stealth_cpu_miner`:
- Số liệu thô đo từ Prometheus: `qps = 2.40/s`, `max_pod_cpu_pct = 34.2%`, `error_rate_5xx = 0.0`.
- Baseline học từ tập Train của `aws:teastore-recommender`:
  - `log1p(qps)`: `median = 1.25`, `scale = 0.40`
  - `max_pod_cpu_pct`: `median = 1.8%`, `scale = 12.0%` (dùng sàn vật lý `12.0%`)

**Bước 1 — Biến đổi `log1p` cho `qps`:**
$$
\tilde{q} = \ln(1 + 2.40) = \ln(3.40) \approx 1.224
$$

**Bước 2 — Chuẩn hóa Robust Z-Score & cắt biên `[-10, +10]`:**
$$
z_{\text{qps}} = \frac{1.224 - 1.25}{0.40} = -0.065 \quad (\text{tải hoàn toàn bình thường!})
$$
$$
z_{\text{cpu}} = \frac{34.2 - 1.8}{12.0} = +2.70 \quad (\text{dưới mức } 3.5\sigma \text{ của luật thống kê!})
$$

**Bước 3 — Nén mượt song ánh `asinh` (`compress_z`, `stgat_predictor.py:71-73`, với `scale s = 2.5`):**
$$
h(z) = s \cdot \operatorname{asinh}\!\left(\frac{z}{s}\right) = 2.5 \cdot \ln\!\left(\frac{z}{2.5} + \sqrt{\left(\frac{z}{2.5}\right)^2 + 1}\right)
$$

Hãy xem điều kỳ diệu của hàm $h(z)$ này qua bảng tính tay:

| Giá trị $z$ đầu vào | Giá trị nén $h(z)$ (`s = 2.5`) | Ý nghĩa thực tế |
| :---: | :---: | :--- |
| $z = 0.5$ (bình thường) | $h(0.5) = 0.497$ | Gần như giữ nguyên tuyến tính ($h(z) \approx z$) — không làm mất chi tiết vùng bình thường! |
| $z = 2.7$ (lỗi CPU tàng hình) | $h(2.7) = 2.342$ | Vẫn giữ nguyên tín hiệu mạnh rõ ràng! |
| $z = 10.0$ (lỗi `http_5xx` cực đoan) | $h(10.0) = 5.237$ | Thay vì phình to gấp 10× rồi bình phương lên thành $100$ (gây nổ MSE `7,569` ở V3!), $h(z)$ chỉ tăng chậm theo logarit và **có hàm ngược chính xác** (`decompress_z = s * sinh(y / s)`)! |

---

## 3.3. Chia Tập Dữ liệu `Cycle-Level Blocked Split + Embargo` (Tuyệt đối 0 Rò rỉ)

Toàn bộ dữ liệu huấn luyện V4.6 đến từ **3 chiến dịch chạy sạch trên lab** (`model_config_v4.yaml:10-13`):
1. `20261112_teastore_normal-baseline_run02` (`1,440` chu kỳ = 4 giờ chạy tải ổn định & biến thiên)
2. `20261127_teastore_random-users_run01_clean` (`286` chu kỳ người dùng ngẫu nhiên lên xuống)
3. `20261127_teastore_random-users_run02_clean` (`291` chu kỳ người dùng ngẫu nhiên phiên 2)

Tổng cộng **`2,017` chu kỳ** (`0` dòng lỗi hay thiếu dữ liệu bị loại). Hàm `split_cycles_blocked()` (`ai-engine/training/train_v4.py:64-111`) chia trục thời gian thành các **khối 60 chu kỳ (`split_block_rows = 60`, tương đương 10 phút)**, cứ **5 khối lấy khối thứ 5 làm Validation (`val_every_n_blocks = 5`, ~20%)**, và **bỏ trống một vùng đệm cách ly (`embargo_rows = 12` chu kỳ = đúng bằng `window_size`)** ở hai bên mỗi khối Validation:

```text
Trục thời gian:
[ Block 0: TRAIN (60) ][ Block 1: TRAIN (60) ][ Block 2: TRAIN (60) ][ Block 3: TRAIN (48) | EMBARGO (12) ][ Block 4: VAL (60) ][ EMBARGO (12) | Block 5: TRAIN (48) ] ...
                                                                                              ▲ Vùng đệm cách ly 120s ▲
                                                                       Đảm bảo KHÔNG có 1 bước thời gian nào trong cửa sổ 12 bước của Train chạm sang Val!
```

**Kết quả kiểm toán chính xác từ `ai-engine/models/saved_v4/threshold_config.json`:**
- Chu kỳ Train: `1,104 + 228 + 228 = 1,560` chu kỳ → tạo ra **`1,483` cửa sổ đồ thị gốc**.
- Chu kỳ Embargo (bỏ đi để cách ly tuyệt đối): `96 + 12 + 12 = 120` chu kỳ.
- Chu kỳ Validation: `240 + 46 + 51 = 337` chu kỳ → tạo ra **`295` cửa sổ đồ thị kiểm định hoàn toàn tách biệt** (`295 × 6 = 1,770` mẫu thực thể dùng để hiệu chuẩn Conformal-EVT).
- Số timestamp dùng chung giữa Train và Val: **`0`**.

---

## 3.4. Tăng cường Dữ liệu Theo Vật lý (`Physics-Informed Augmentation`, chỉ trên Tập Train!)

Tại sao `1,483` cửa sổ gốc được nhân lên thành **`11,864` cửa sổ huấn luyện** (`1,483 × 8 = 11,864`) trong hàm `augment_graph_training_windows()` (`train_v4.py:211-296`)?

Vì trong 4 giờ thu thập dữ liệu bình thường, có thể chưa từng xảy ra **cơn bão 200 user thật**, hoặc chưa từng có đúng pha răng cưa GC cực đại. Nếu không dạy mô hình các quy luật vật lý này, ra thực tế nó sẽ tưởng Flash Crowd hay răng cưa GC là lỗi! Do đó ta tạo thêm **7 bản sao vật lý hợp lệ** (chỉ trên Train, **không bao giờ** đụng vào Val):

1. **Bản gốc (1×):** Dữ liệu sạch nguyên bản.
2. **Vi nhiễu cảm biến (`Micro-jitter`, 1×):** Cộng nhiễu Gaussian siêu nhỏ $\mathcal{N}(0, 0.04)$ để mô hình không bị quá nhạy với dao động đo lường nhỏ.
3. **4 Chế độ tải phối hợp đa đám mây (`Coordinated Workload Regimes`, 4×):**
   - Đêm vắng (`qps -0.70`, `cpu -0.35`, `ram -0.25`, `lat -0.10`)
   - Giờ làm việc (`qps +0.65`, `cpu +0.45`, `ram +0.30`, `lat +0.12`)
   - Cao điểm (`qps +1.45`, `cpu +0.90`, `ram +0.55`, `lat +0.22`)
   - Flash Crowd cực đại (`qps +2.20`, `cpu +1.20`, `ram +0.75`, `lat +0.30`)
   - *Ý nghĩa:* Dạy `eq_head` hiểu đường cong co giãn tài nguyên theo tải (*workload-to-resource elasticity manifold*) vượt xa mức đỉnh từng thấy trong tập Train!
4. **Răng cưa JVM trước khi GC (`Healthy Pre-GC Sawtooth`, 1×):** Cho `max_pod_ram_pct` tăng tuyến tính từ `-0.2` lên `+1.7` dọc cửa sổ 12 bước trong khi `ram_floor_2m_pct` giữ nguyên thấp → dạy mô hình **không báo giả khi JVM nạp RAM trước nhịp dọn rác định kỳ**.
5. **Bộ nhớ đệm ấm sau đợt cao điểm (`Healthy Warm-Cache Retention`, 1×):** Cho cả `max_pod_ram_pct` và `ram_floor_2m_pct` đứng cao hơn một chút (do Hibernate/JPA giữ cache sau khi phục vụ 100 user) **nhưng `gc_pause_rate` hoàn toàn im ắng ($\le 0.1$) và độ trễ nhanh** → loại bỏ báo động giả sau các đợt Flash Crowd lớn!

---

# Chương 4: Trụ cột 1 & 1b — Mạng Đồ thị Không–Thời gian `MC-STGAT` & Định luật Bảo toàn Lưu lượng Đồ thị

Đây là **trái tim học sâu (Deep Learning)** của toàn hệ thống, nằm gọn trong file [`ai-engine/models/stgat_predictor.py`](../ai-engine/models/stgat_predictor.py). Mặc dù mạnh mẽ hơn vượt trội so với mọi baseline, toàn bộ mạng `MultiCloudSTGAT` chỉ có **`209,581` tham số** (nặng chỉ **`850 KB`** trên đĩa, chạy trọn 6 dịch vụ chỉ mất **`6.0 ms`** trên CPU thông thường, **không cần GPU**!).

## 4.1. Tổng quan Kiến trúc `MultiCloudSTGAT` & Phân bổ `209,581` Tham số

```mermaid
flowchart TD
    IN["Đầu vào đồng bộ: X ∈ R^(N × 12 × 8) + Ma trận kề topo A_topo ∈ R^(N × N)"]
    COMP["Nén song ánh asinh: h(z) = 2.5 · asinh(z / 2.5)"]
    IN --> COMP

    subgraph PastBranch["Nhánh Quá khứ (11 bước 0..10) — Tuyệt đối không nhìn bước hiện tại t=11!"]
        TENC["MultiScaleTemporalEncoder (67,265 params)<br/>Conv1d(k=3) + Conv1d(k=5) + 2-layer GRU + Recency Attn<br/>→ h_temp ∈ R^(N × 64)"]
        GAT["2 × CrossCloudGraphAttention (66,946 params)<br/>4-Head Attention + topo_bias · A_topo + FFN<br/>→ h_graph ∈ R^(N × 64)"]
        GATE["Fusion Gate + LayerNorm (8,384 params)<br/>→ h_fused ∈ R^(N × 64)"]
        TENC --> GAT --> GATE
        TENC --> GATE
    end

    subgraph ExoBranch["Nhánh Tải Ngoại sinh (CHỈ thấy QPS — 0% rò rỉ sức khỏe!)"]
        EXO["exo_encoder GRU (3,456 params)<br/>Input: [qps_comp(t), Δqps(t)] → h_exo ∈ R^(N × 32)"]
    end

    COMP --> TENC
    COMP --> EXO

    subgraph FiveHeads["5 Đầu Tự Giám Sát (Heteroscedastic Huber-NLL: μ, σ ∈ [0.30, 3.0])"]
        H1["Head 1: eq_head (11,536 params)<br/>Structural Causal Equilibrium<br/>Input: h_exo(i) + Peer_Agg(j≠i)<br/>→ (μ_eq, σ_eq) — ZERO SELF-HEALTH LEAKAGE!"]
        H2["Head 2: forecast_head (5,200 params)<br/>Causal Onset Booster<br/>Input: h_fused(0..10) → (μ_fc, σ_fc)"]
        H3["Head 3: cond_head (27,856 + 4,736 params)<br/>Exact LOFO Conditional Predictor<br/>Che từng đặc trưng k → (μ_lofo, σ_lofo)"]
        H4["Head 4: cons_head (8,482 params)<br/>Neural Peer QPS Conservation<br/>Input: CHỈ hàng xóm j≠i → (μ_cons, σ_cons)"]
        H5["Head 5: horizon_head (5,720 params)<br/>Dự báo quỹ đạo 3 bước tương lai (30s)"]
    end

    EXO --> H1
    TENC -->|"Peer Agg (j≠i)"| H1
    EXO -->|"Peer Agg (j≠i)"| H4
    TENC -->|"Peer Agg (j≠i)"| H4
    GATE --> H2
    GATE --> H3
    GATE --> H5

    H1 & H2 & H3 --> SCORE["Gating Định hướng + Top-2/RMS Pooling<br/>→ entity_scores + Zero-Leakage Counterfactual Attribution"]
    H4 --> CONS_OUT["Bổ trợ Trụ cột 1b (QPS Conservation Residual)"]
    H5 --> PRED_OUT["Bổ trợ Trụ cột 5 (Proactive Horizon Risk Boost)"]
```

| Thành phần (`Module`) | Số tham số | Vai trò chính |
| :--- | ---: | :--- |
| `temporal_encoder` | `67,265` | Hiểu diễn biến **theo thời gian** (ngắn hạn + dài hạn) của từng dịch vụ trong 11 bước quá khứ (`0..10`). |
| `gat_layers` (2 lớp × 4 đầu) | `66,946` | Truyền thông tin **xuyên dịch vụ & xuyên đám mây** (AWS ↔ Azure) trên đồ thị gọi dịch vụ. |
| `cond_head` + `curr_node_proj` | `32,592` | Dự đoán từng đặc trưng $k$ khi **che $k$ đi** (*Leave-One-Feature-Out*) để phát hiện phá vỡ tương quan đa biến. |
| `eq_head` | `11,536` | **Vũ khí chủ lực:** Dự đoán sức khỏe kỳ vọng CHỈ từ `qps` + hàng xóm (`j ≠ i`), triệt tiêu 100% rò rỉ tái tạo. |
| `cons_head` | `8,482` | Dự đoán `qps` kỳ vọng CHỈ từ hàng xóm (`j ≠ i`) trong mạng nơ-ron. |
| `fusion_gate` + `fusion_norm` | `8,384` | Cổng trộn linh hoạt giữa trạng thái riêng (`h_temp`) và trạng thái đồ thị (`h_graph`). |
| `horizon_head` | `5,720` | Dự báo xu hướng 3 bước tiếp theo (`30s`) hỗ trợ Trụ cột 5 (Dự báo chủ động). |
| `forecast_head` | `5,200` | Khuếch đại cú sốc khởi phát tức thời (*Onset Booster*). |
| `exo_encoder` | `3,456` | Mã hóa quỹ đạo tải ngoại sinh `[qps_comp(t), Δqps(t)]` cho `eq_head`. |
| **TỔNG CỘNG** | **`209,581`** | **Siêu nhẹ (`~850 KB`), inference `6.0 ms` trên CPU!** |

---

## 4.2. Giải phẫu từng Khối bên trong `MC-STGAT`

### Khối A: Bộ mã hóa Thời gian Đa Tỷ lệ (`MultiScaleTemporalEncoder`, `stgat_predictor.py:121-158`)
Tại sao dùng tới 3 cơ chế nối tiếp (`Conv1d` + `GRU` + `Recency Attention`)?
- **Nhánh `Conv1d` nhân quả song song (`kernel_size=3` và `kernel_size=5`):** Mạng tích chập 1 chiều giống như 2 chiếc kính lúp trượt dọc trục thời gian — kính nhỏ (`k=3`, 30 giây) bắt các cú nhảy đột ngột (sốc WAN, bão 5xx); kính lớn (`k=5`, 50 giây) bắt các xu hướng chậm hơn (bắt đầu rò rỉ RAM). Lưu ý cắt `[:, :, :t_len]` để đảm bảo **nhân quả (*causal*)** — không nhìn trước tương lai!
- **Mạng hồi quy 2 lớp `GRU` (`hidden_dim=64`):** GRU (*Gated Recurrent Unit*) đọc lần lượt từ bước `t=0` đến `t=10` và duy trì một "trí nhớ ẩn" (*hidden state*) ghi nhớ ngữ cảnh cả 110 giây.
- **Chú ý ưu tiên gần đây (`Recency Attention`):** Thay vì chỉ lấy trạng thái cuối `h_last`, mạng tính trọng số chú ý trên tất cả 11 bước quá khứ cộng thêm độ lệch tuyến tính `linspace(-0.5, +0.5)` ưu tiên các bước mới hơn, rồi lấy trung bình `0.5 * h_last + 0.5 * h_attn`.

### Khối B: Mạng Chú ý Đồ thị Xuyên Đám Mây (`CrossCloudGraphAttention`, `stgat_predictor.py:161-212`)
Mỗi microservice trên AWS và Azure là một **đỉnh (*node*)** của đồ thị. Mạng GAT (*Graph Attention Network*) cho phép mỗi dịch vụ "ngó sang hỏi thăm" các dịch vụ liên kết với nó:

$$
\text{Attention}(i, j) = \operatorname{softmax}_j\!\left(\frac{\mathbf{q}_i \cdot \mathbf{k}_j^\top}{\sqrt{d_h}} + \gamma_{\text{topo}} \cdot A_{\text{topo}}[i, j]\right)
$$

- $\mathbf{q}_i, \mathbf{k}_j \in \mathbb{R}^{16}$ (*Query* và *Key* trên mỗi đầu trong 4 đầu chú ý, $d_h = 64 / 4 = 16$): Mạng **tự học** mức độ liên quan động giữa dịch vụ $i$ và $j$ từ dữ liệu.
- $A_{\text{topo}}[i, j]$: **Ma trận kề topo sống** xây từ các cạnh gọi thực tế thu được từ **Tempo Distributed Traces** (và ưu tiên cấu trúc mềm `DEFAULT_SERVICE_PRIOR_EDGES` khi thiếu trace). Tham số học được `topo_bias_scale` (khởi tạo `1.5`) giúp mạng ưu tiên các cặp có thật sự gọi nhau (như `webui ↔ persistence`).
- **Siêu năng lực — Bất biến Hoán vị (*Permutation Equivariance*) & Động số lượng thực thể ($N$ tùy ý):**
  - Để ý rằng trong toàn bộ `MultiCloudSTGAT`, **không hề có bảng tra tên dịch vụ cố định** (`nn.Embedding(6, ...)` bị cấm tuyệt đối!). Mọi dịch vụ dùng **chung một bộ trọng số**.
  - Trong khi huấn luyện (`train_v4.py:418-427`), ở mỗi batch ta **xáo trộn ngẫu nhiên thứ tự các dịch vụ** (`torch.randperm`) và ở **15% số batch ta tắt ngẫu nhiên 1 dịch vụ** (`node_mask`).
  - **Hệ quả thực tế:** Khi bạn mở rộng thêm cụm mới (ví dụ thêm `gcp-k3d`), thêm microservice mới, hay scale pod từ 1 lên 5 bản sao, `MC-STGAT` chạy được **ngay lập tức (zero-shot)** mà không cần sửa 1 dòng code hay huấn luyện lại! (Đã kiểm chứng bằng unit test cho $N \in \{1, 3, 6, 9\}$ trong `test_v4_engine.py:73-90`).

### Khối C: Hàm Mất Mát Bất Đồng Phương Sai (`Heteroscedastic Huber-NLL`, `stgat_predictor.py:535-552`)
Autoencoder thông thường (V3) chỉ dự đoán 1 con số duy nhất $\hat{\mu}$ và đo bình phương sai số $(x - \hat{\mu})^2$. Điều này rất bất công: `max_pod_ram_pct` vốn dao động răng cưa lớn hơn `error_rate_5xx` rất nhiều!

MC-STGAT dự đoán **cả kỳ vọng $\hat{\mu}$ lẫn độ không chắc chắn $\hat{\sigma} = \exp(0.5 \cdot \text{logvar}) \in [0.30, 3.0]$** (khống chế bằng hàm $\tanh$ mượt, `_split_gaussian` ở dòng 339–344), và tối ưu hàm mất mát **Heteroscedastic Huber-NLL**:

$$
\mathcal{L}_{\text{NLL}}(y, \hat{\mu}, \log \hat{\sigma}^2) = \frac{1}{2}\left(\frac{2\beta \cdot \operatorname{SmoothL1}_\beta(\hat{\mu}, y)}{\hat{\sigma}^2} + \log \hat{\sigma}^2\right) + 0.03 \cdot (\log \hat{\sigma}^2)^2
$$

**Trực giác cực hay:**
- Nếu một đặc trưng rất ổn định (như `error_rate_5xx` luôn quanh 0), mạng sẽ tự học $\hat{\sigma} \approx 0.30$ (rất nhỏ) → chỉ cần sai lệch nhỏ cũng tạo điểm chuẩn hóa $(y - \hat{\mu})/\hat{\sigma}$ rất lớn!
- Nếu một đặc trưng tự nhiên dao động mạnh (như `max_pod_ram_pct`), mạng sẽ tự học $\hat{\sigma} \approx 0.8\text{–}1.2$ (rộng hơn) → giảm báo động giả!
- Nhờ dùng `SmoothL1` (Huber) thay vì bình phương thuần, một điểm nhiễu đơn lẻ trong tập Train không thể kéo lệch trọng số.
- Tại sao ép sàn $\sigma_{\min} \approx 0.30$ (`min_logvar = -2.4`)? Vì ở V4.0 (`σ_min = 0.18`), những đặc trưng quá êm làm phép chia cho $0.18$ khuếch đại nhiễu nhỏ gây báo giả; nâng lên `0.30` ở V4.1 đã đẩy Held-Out PR-AUC vọt thêm `+6.9` điểm!

### Khối D: Bí mật của 3 Đầu Chấm Điểm Chính (`eq_head`, `forecast_head`, `cond_head`)

Tổng hàm mất mát khi huấn luyện (`train_v4.py:463`):
$$
\mathcal{L}_{\text{total}} = 1.0\,\mathcal{L}_{\text{eq}} + 0.6\,\mathcal{L}_{\text{fc}} + 0.8\,\mathcal{L}_{\text{cond}} + 0.45\,\mathcal{L}_{\text{cons}} + 0.25\,\mathcal{L}_{\text{hor}}
$$

#### 1. `eq_head` — Đầu Cân bằng Nhân quả Cấu trúc (*Structural Causal Equilibrium*, trọng số chấm điểm `0.62`)
Đây là **đột phá kiến trúc quan trọng nhất** phân biệt V4.6 với mọi Autoencoder kinh điển. Hãy xem đầu vào của `eq_head` cho thực thể $i$ (`predict_structural_equilibrium`, dòng 382–420):
1. Quỹ đạo tải ngoại sinh `qps` của $i$: `h_exo[i]` (đi qua `exo_encoder`).
2. Ngữ cảnh của **các dịch vụ hàng xóm $j \ne i$** (`_aggregate_peers` nhân ma trận trọng số với $(1 - I)$, **triệt tiêu tuyệt đối đường chéo tự thân $i = j$!**): gồm `peer_exo_curr`, `peer_exo_mean`, và `peer_h_temp`.

> **Bất biến toán học tuyệt đối (*Zero Self-Health Leakage Invariant*):**
> 7 chỉ số sức khỏe của chính thực thể $i$ (`server_latency`, `client_latency`, `error_rate_5xx`, `cpu`, `ram`, `ram_floor`, `gc`) **KHÔNG BAO GIỜ xuất hiện ở đầu vào của `eq_head` cho thực thể $i$**!

Hãy xem **4 phép màu** tự động nảy sinh từ 1 nguyên lý này:
1. **0% Rò rỉ tái tạo:** Nếu `error_rate_5xx` của dịch vụ $i$ bùng nổ lên `+10`, đầu ra dự đoán $(\hat{\mu}^{\text{eq}}_i, \hat{\sigma}^{\text{eq}}_i)$ của dịch vụ $i$ thay đổi đúng **`0.00000004`** (`< 1e-6`, kiểm chứng bằng unit test!). Do đó nó **không bao giờ đổ lỗi nhầm sang RAM** như V3 (`×47,240`)!
2. **Không bao giờ "chai lì" khi lỗi kéo dài nhiều giờ:** Một bộ dự báo chuỗi thời gian thông thường (*forecaster*) nếu thấy CPU ở mức 100% suốt 3 phút sẽ tự thích nghi đoán bước tiếp theo cũng là 100% → sai số tụt về 0 → mất cảnh báo! (Thực nghiệm Ablation ở Chương 10 chứng minh: **bỏ `eq_head` làm mất ngay `11/36` lỗi và `4/4` lỗi CPU!**). Ngược lại, `eq_head` luôn dựa vào `qps` và hàng xóm để biết: *"Với QPS này, CPU lẽ ra chỉ là 5%, không phải 100%!"* → giữ vững cảnh báo suốt thời gian sự cố!
3. **Hết lỗi là sạch điểm ngay lập tức:** Ngay khi sửa xong sự cố, chỉ số bước hiện tại $t=11$ trở về bình thường → hiệu `target - mu_eq` về `0` ngay lập tức, **không bị kéo đuôi báo giả 120 giây** như Autoencoder V3 (cắt Recovery Tail FPR hơn **21×**!).
4. **Miễn nhiễm Flash Crowd:** Khi 100 user ùa vào làm `qps` tăng mạnh, `eq_head` nhìn thấy `qps` cao → tự nâng kỳ vọng `CPU`, `RAM`, `latency` tương ứng → sai số vẫn nhỏ → **`0.00%` báo động giả!**

#### 2. `forecast_head` — Bộ Khuếch đại Khởi phát Nhân quả (*Causal Onset Booster*, trọng số `0.08`)
- Dự đoán bước hiện tại $t=11$ từ quá khứ $0..10$ theo dạng bước nhảy (*residual delta*): $\hat{\mu}^{\text{fc}} = h(x_{t-1}) + \Delta\hat{\mu}$.
- **Bài học từ Ablation Iter 1 → Iter 2:** Ở V4.0, ta trộn tuyến tính $0.6 \cdot d^{\text{eq}} + 0.2 \cdot d^{\text{fc}}$, nhưng khi lỗi kéo dài sang giây thứ 30, $d^{\text{fc}} \to 0$ làm **pha loãng** điểm của `eq_head`! Từ V4.1 trở đi (`stgat_predictor.py:690-693`), ta đổi thành **toán tử không pha loãng**:
  $$
  \text{eff\_fc} = \max\left(d^{\text{eq}},\; d^{\text{fc}}\right)
  $$
  Nhờ đó khi sự cố mới nổ ra (cú sốc tức thời), `fc` đẩy điểm vọt lên bắt nhanh hơn; còn khi sự cố kéo dài, nó không bao giờ kéo điểm tụt xuống!

#### 3. `cond_head` — Dự đoán Có Điều kiện Che Lần Lượt (`Exact LOFO Conditional Predictor`, trọng số `0.30`)
- Trong lúc chạy thật (`lofo_conditional_predict`, dòng 507–532), ta muốn biết: *"Nếu che đặc trưng số $k$ của bước hiện tại đi, nhìn 7 đặc trưng còn lại của nó + quá khứ + hàng xóm, đặc trưng $k$ đáng lẽ phải bằng bao nhiêu?"*
- Thay vì chạy vòng lặp `for` 8 lần chậm chạp, ta nhân bản tensor thành batch `B × 8` cùng ma trận mặt nạ đơn vị `eye(8)` và chạy **1 lượt duy nhất** rồi lấy đường chéo `torch.diagonal`!
- **Tác dụng:** Bắt cực nhạy những lỗi **phá vỡ hiệp phương sai tinh vi dưới ngưỡng SLO** (ví dụ `QPS` giảm nhưng `latency` lại tăng nhẹ lên `160ms` và `CPU` lên `52%` — Stress Test A mà Luật tĩnh, 3.5-Sigma và V3 đều bỏ sót!).

---

## 4.3. Gating Định hướng, Top-2 Pooling & Quy gán Phản thực (`Counterfactual Attribution`)

Sau khi có sai số chuẩn hóa có dấu `signed_res = (target_comp - mu) / sigma` từ 3 đầu, điểm thực thể được tính qua 3 bước thông minh (`stgat_predictor.py:555-800`):

### Bước 1: Gating Định hướng Thông minh (`_apply_directional_gating`, dòng 555–611)
1. **Chỉ phạt chiều xấu cho các chỉ số bão hòa trên (`UPPER_BOUND_SATURATION_METRICS`):** Nếu `server_latency` nhanh hơn bình thường ($z < 0$) hoặc `CPU` thấp hơn bình thường ($z < 0$), đó là tin TỐT chứ không phải lỗi → cắt về `0` (`clamp(min=0)` và nếu $x_{\text{curr}} \le 0.15$ thì bằng `0`).
2. **Gating CPU nhận thức tải & Khởi động lạnh (*Workload-Aware & Cold-Boot CPU Gating*, V4.5/V4.6):**
   - Khi hệ thống trả lời khỏe (`response_healthy = True`), ta **CHỈ giảm trọng số** (`×0.35`) cho CPU mức vừa (`z < 3.0`) khi **thực sự đang có Flash Crowd (`qps_z > 0.75`)** HOẶC khi pod vừa **khởi động lạnh / bật lại từ `QPS ≈ 0`** (`qps_cold_boot_ramp`: JVM đang biên dịch JIT nên CPU tăng ngắn hạn).
   - **Ngược lại, khi `QPS` đang êm (`qps_z <= 0.75`) mà CPU tự nhiên chạy 34% (`stealth_cpu_miner`)**, hệ thống **GIỮ NGUYÊN 100% tín hiệu CPU** (không bị che mù như V4.2!).
3. **Chống đếm kép Bộ nhớ đệm ấm (*Warm-Cache Anti-Double-Count*, dòng 708–725):** Vì `max_pod_ram_pct` và `ram_floor_2m_pct` đo cùng một vùng nhớ JVM Heap, khi hệ thống trả lời khỏe và `gc_pause_rate` hoàn toàn yên ắng (`gc_z < 1.0`), chỉ số yếu hơn trong 2 cột RAM được giảm trọng số `×0.25` để không chiếm luôn cả 2 vị trí trong Top-2 Pooling sau flash crowd. Khi có Memory Leak thật (`gc_z >= 1.0`), cả hai kênh bật hết công suất!

### Bước 2: Gộp Điểm Top-2 + RMS (`Top-K Pooling`, dòng 729–733)
$$
\text{score}_e = 0.70 \cdot \text{Mean}(\text{Top}_2(\mathbf{f}_e)) + 0.30 \cdot \sqrt{\frac{1}{8}\sum_{k=1}^{8} f_{e,k}^2}
$$

**Tại sao KHÔNG dùng trung bình cộng 8 đặc trưng như V3?**
Khi pod bị treo 100% CPU (`f_cpu = 7.0`) nhưng 7 chỉ số kia vẫn ổn (`0.0`), lấy trung bình cộng chia cho 8 sẽ pha loãng điểm xuống còn $7/8 = 0.875$ → **mất sạch lỗi!** (Nghiên cứu Ablation ở Chương 10 chứng minh bỏ Top-K dùng Mean-Pool làm tỷ lệ phát hiện tụt từ **`36/36 (100%)` xuống `0/36 (0%)`**!). Ngược lại, `0.70 * Top2 + 0.30 * RMS` vừa bắt sắc bén lỗi đơn đặc trưng, vừa thưởng thêm điểm cho lỗi kép (Memory Leak làm cả RAM + Floor + GC cùng tăng).

### Bước 3: Quy gán Phản thực Không Rò rỉ (*Zero-Leakage Counterfactual Attribution*, dòng 739–795)
Khi phát hiện bất thường (`entity_scores > 1.2`), làm sao giải thích chính xác cho kỹ sư **đặc trưng nào là thủ phạm**?
- Đầu tiên tính độ lệch cân bằng $\sqrt{\sigma}$ từ đầu không rò rỉ `eq_head` và `fc_head`: `cf_raw = 0.72 * bal_eq + 0.28 * bal_fc`.
- Tiếp theo thực hiện **Can thiệp Phản thực (*Counterfactual Intervention*)** cho từng đặc trưng nội sinh $k$:
  > *"Giả sử ta lấy tay sửa riêng đặc trưng $k$ về đúng giá trị bình thường kỳ vọng $\hat{\mu}^{\text{eq}}_k$, giữ nguyên 7 đặc trưng kia, rồi cho qua `lofo_conditional_predict` — tổng năng lượng dị thường giảm đi bao nhiêu?"*
  - Đặc trưng nào khi "chữa" nó mà tổng bất thường sụp giảm mạnh nhất chính là thủ phạm thật!
- Trộn `0.62 * bal_eq + 0.18 * bal_fc + 0.20 * sqrt(cf_drop)` và chuẩn hóa tổng thành `100%`.
- **Kết quả thực nghiệm (`benchmark_v46_final.json`):** Trong kịch bản `http_5xx`, V3 đổ lỗi nhầm RAM là thủ phạm #1 (`×47,240`), còn V4.6 quy gán **`error_rate_5xx = 84.9%`**, rò rỉ sang RAM chỉ `7.3%` — đúng **6/6 kịch bản lỗi**!

---

## 4.4. Trụ cột 1b (Đột phá V4.6): Định luật Bảo toàn Lưu lượng Đồ thị Bất biến Tỷ lệ & Chịu Lỗi Byzantine (`GraphTrafficConservationModel`)

Mã nguồn: [`ai-engine/models/stgat_predictor.py:821-1110`](../ai-engine/models/stgat_predictor.py#L821-L1110).

### Trực giác vật lý siêu dễ hiểu: "Quán Phở & Tỉ lệ Bát – Đũa – Quẩy"
Hãy tưởng tượng một quán phở: trung bình mỗi 1 khách vào cửa (`webui`) sẽ gọi **6 miếng bò** (`persistence`), **1.9 cốc trà đá** (`image`), **1 đôi đũa** (`auth`), và **0.5 đĩa quẩy** (`recommender`). Riêng chiếc đồng hồ treo tường (`teastore-registry`) thì dù quán có 1 khách hay 1,000 khách, nó vẫn cứ kêu tích tắc 1 nhịp/giây!

- **Khi Flash Crowd (giờ trưa đông gấp 10 lần):** Tất cả 5 thứ cùng tăng **đúng gấp 10 lần** → **tỷ lệ giữa chúng KHÔNG HỀ ĐỔI!**
- **Khi bị Bão khuếch đại lưu lượng (`stealth_traffic_amplification`):** Khách vào cửa vẫn 10 người, trà đá/đũa/quẩy bình thường, nhưng bếp tự nhiên phải nấu lượng bò tương đương **50 khách** (`persistence` tăng 5×) → **vi phạm định luật bảo toàn!**
- **Khi bị Hố đen lưu lượng thầm lặng (`stealth_silent_blackhole`):** Khách vào cửa vẫn đông, bò/trà/đũa bình thường, nhưng đột nhiên **chẳng ai gọi đĩa quẩy nào** (`recommender` tụt `-96%` về `0.09 QPS`) dù khách vẫn ăn và thanh toán vui vẻ (`HTTP 200 OK`) → **vi phạm định luật bảo toàn!**

### Tại sao V4.6 bỏ Hồi quy Ridge (V4.5) để chuyển sang **Tỉ lệ Cặp Bất biến Tỷ lệ + Đồng thuận Trung vị Byzantine**?

Ở bản thử nghiệm V4.5, mô hình dùng Hồi quy tuyến tính Ridge trên `log1p(qps)`: $\widehat{\log(1+q_i)} = \sum_{j \ne i} w_{ij}\log(1+q_j) + b_i$. Nhưng khi kiểm định đối kháng sâu, ta phát hiện **2 lỗ hổng toán học của Ridge**:
1. **Ridge vẫn gán trọng số âm cho `teastore-registry` (`w = -1.11`)** và tổng trọng số $\sum w_{ij}$ khác 1 → khi Flash Crowd tăng 5–10× ngoài tầm tập Train, công thức bị sai lệch hệ thống tới **`-9.2σ` (báo động giả Blackhole!)**.
2. **Ridge chết khi thiếu 1 hàng xóm** (ví dụ 1 pod `image` đang restart nên không có số liệu → công thức `all(p in svc_map)` từ chối chạy → mù bảo toàn!).

**Giải pháp toán học đẹp tuyệt đối của V4.6 (`scale_invariant_robust_pairwise_conservation`):**

1. **Học tỷ lệ cặp bất biến tỷ lệ (chỉ trên tập Train, kiểm định trên tập Val):**
   Với mọi cặp dịch vụ $(i, j)$ ($i \ne j$), tính tỷ lệ trung vị hình học qua các phiên chạy:
   $$
   r_{i,j} = \exp\!\left(\frac{1}{|R|}\sum_{r \in R} \ln\left(\operatorname{median}_{t \in r} \frac{q_i(t)}{q_j(t)}\right)\right)
   $$
   Chỉ giữ lại hàng xóm $j$ nếu **cả tương quan Pearson $\ge 0.85$ lẫn $R^2$ tỷ lệ $\ge 0.80$** trên Train và giữ vững trên Val!
   - **Kết quả tự động (không hề hardcode tên dịch vụ!) từ `saved_v4/threshold_config.json`:**

| Dịch vụ $i$ | Có liên kết (`coupled`)? | $R^2$ trên Val | Các hàng xóm tin cậy $j$ & Tỷ lệ $r_{i,j}$ thực học được | Max $\lvert z\rvert$ trên Val |
| :--- | :---: | :---: | :--- | :---: |
| `teastore-persistence` | ✅ Có | **`0.9491`** | `6.11×webui`, `6.29×auth`, `3.34×image`, `11.92×recommender` | `2.07` |
| `teastore-webui` | ✅ Có | **`0.9959`** | `1.02×auth`, `0.53×image`, `0.164×persistence`, `1.94×recommender` | `1.21` |
| `teastore-auth` | ✅ Có | **`0.9961`** | `0.98×webui`, `0.52×image`, `0.159×persistence`, `1.93×recommender` | `1.13` |
| `teastore-image` | ✅ Có | **`0.9937`** | `1.87×webui`, `1.91×auth`, `0.30×persistence`, `3.63×recommender` | `1.13` |
| `teastore-recommender` | ✅ Có | **`0.9891`** | `0.51×webui`, `0.51×auth`, `0.275×image`, `0.084×persistence` | `1.15` |
| `teastore-registry` | ❌ **Tự loại!** | `0.0000` | **`[]` — Tự động loại khỏi MỌI danh sách hàng xóm dự báo!** | `0.00` |

2. **Đồng thuận Trung vị Byzantine (Điểm gãy 50% — *50% Breakdown Point*):**
   Tại thời điểm $t$, mỗi hàng xóm đang hoạt động $j$ bỏ một "phiếu dự đoán" $r_{i,j} \cdot q_j(t)$. Ta lấy **TRUNG VỊ (*median*)** của tất cả các phiếu:
   $$
   \hat{q}_i(t) = \operatorname{median}_{j \in \text{avail\_peers}(i)} \left(r_{i,j} \cdot q_j(t)\right), \qquad z^{\text{cons}}_i(t) = \frac{\ln(1 + q_i(t)) - \ln(1 + \hat{q}_i(t))}{\text{scale}_i}
   $$

   **Ví dụ tính tay bằng số đo THẬT từ cụm live — Lỗi Kép Đồng Thời Xuyên Cloud (`run05: stealth_dual_simultaneous`, mốc `2026-12-05T18:58:30Z`)!**
   Tại chu kỳ thật này trên 3 cụm Kubernetes: `azure:persistence` đang bị bão `192.15 QPS`, `aws:recommender` đang bị hố đen `0.11 QPS`, còn 3 dịch vụ khỏe là `webui = 7.86 QPS`, `auth = 7.86 QPS`, `image = 13.47 QPS` (riêng `registry = 5.67 QPS` đã tự động bị loại!). Dùng đúng tỷ lệ $r_{i,j}$ và độ lệch chuẩn $\text{scale}_i$ trong `saved_v4/threshold_config.json` (`scale_persistence = 0.241`, `scale_recommender = 0.220`):
   - **Dự đoán cho `azure:persistence` từ 4 hàng xóm:**
     - Phiếu `webui`: $6.108 \times 7.855 = 47.98$
     - Phiếu `auth`: $6.290 \times 7.855 = 49.41$
     - Phiếu `image`: $3.340 \times 13.473 = 45.00$
     - Phiếu `recommender` *(đang bị hố đen!)*: $11.917 \times 0.109 = 1.30$ *(phiếu rác!)*
     - **Trung vị của `[1.30, 45.00, 47.98, 49.41]`** $= (45.00 + 47.98)/2 = \mathbf{46.49 \approx 46.5\text{ QPS}}$! Phiếu rác `1.30` bị loại hoàn toàn!
     - So với thực tế `192.15 QPS`:
       $$
       z = \frac{\ln(1 + 192.15) - \ln(1 + 46.49)}{0.241} = \frac{5.263 - 3.861}{0.241} = \mathbf{+5.82\sigma} \ge 4.6\sigma
       $$
       $\Rightarrow$ **BẮT GỌN `TRAFFIC_AMPLIFICATION_STORM`!**
   - **Dự đoán cho `aws:recommender` từ 4 hàng xóm:**
     - Phiếu `webui`: $0.512 \times 7.855 = 4.02$
     - Phiếu `auth`: $0.515 \times 7.855 = 4.04$
     - Phiếu `image`: $0.275 \times 13.473 = 3.71$
     - Phiếu `persistence` *(đang bị bão!)*: $0.0839 \times 192.145 = 16.12$ *(phiếu rác!)*
     - **Trung vị của `[3.71, 4.02, 4.04, 16.12]`** $= (4.02 + 4.04)/2 = \mathbf{4.03\text{ QPS}}$! (Và $0.109 \le 0.25 \times 4.03$).
     - So với thực tế `0.11 QPS`:
       $$
       z = \frac{\ln(1 + 0.109) - \ln(1 + 4.03)}{0.220} = \frac{0.103 - 1.615}{0.220} = \mathbf{-6.87\sigma}
       $$
       $\Rightarrow$ **BẮT GỌN `SILENT_TRAFFIC_BLACKHOLE`!**
   - **Dự đoán cho 3 hàng xóm vô tội (`webui`, `auth`, `image`):** 1 phiếu rác cực cao (`persistence`) + 1 phiếu rác cực thấp (`recommender`) nằm ở hai đầu mút → **trung vị vẫn nằm đúng giữa hai hàng xóm khỏe** (`webui: +0.07σ`, `auth: +0.17σ`, `image: -0.37σ`) + bước **Minh oan Phản thực (`Counterfactual Peer Exoneration`, dòng 1077–1087)** thay thế các thực thể vi phạm bằng $\hat{q}$ của chúng để xác nhận lại → **0 hàng xóm vô tội bị đổ lỗi!**
   - **Kiểm tra bất biến tỷ lệ 100×:** Nhân toàn bộ `qps` với `k = 100` → mọi $r_{i,j} \cdot (100 q_j) = 100 \cdot (r_{i,j} q_j)$ → $z^{\text{cons}}_i \approx 0.000$ → **0 báo động giả ở mọi quy mô Flash Crowd từ `0.01×` đến `1000×`!**

3. **Ranh giới bất đối xứng & Cổng xả hồi phục (`v4_engine.py:346-384`):**
   - `AMPLIFICATION`: $z \ge \tau_z$ (`4.6`) và $q_{\text{obs}} \ge \max(2.2 \hat{q},\; \hat{q} + 10)$.
   - `BLACKHOLE`: $-z \ge \min(\tau_z, \max(3.4, 0.76 \tau_z)) \approx 3.5$, hàng xóm đang có lưu lượng ($\ge 1.5$ QPS), $\hat{q} \ge 1.0$, và $q_{\text{obs}} \le 0.25\,\hat{q}$.
   - **Xả hồi phục nhận thức chiều (`V4.6`):** Vì Prometheus dùng `rate([1m])` giảm dần trong 60 giây sau khi tắt lỗi, ngay khi thấy `obs_q` đang quay đầu về bình thường (`≤ 0.88 × prev_q` lúc xả bão, hoặc `≥ 1.35 × prev_q` lúc xả hố đen, hoặc `abs_z` rơi $\ge 0.45$/tick), bộ đếm liên tiếp xóa ngay về `0` → **0 báo động giả pha phục hồi!**

---

# Chương 5: Trụ cột 2 & 2b — Hiệu chuẩn Conformal-EVT, Conformal Test Martingale & Giám sát Concept Drift

Mã nguồn: [`ai-engine/models/conformal_evt.py`](../ai-engine/models/conformal_evt.py).

## 5.1. Tại sao Không thể Chọn Ngưỡng "bằng Mắt" hay P99 Thông thường?

Sau khi mạng `MC-STGAT` tính ra điểm bất thường $S_e^{(t)}$ (ví dụ `0.4` hay `6.8`), ta phải quyết định: **từ mức nào trở lên mới là sự cố?**
- Ở V3, kỹ sư phải chạy `threshold_sweep.py` thử từng con số (`1.2`, `1.4`, `1.6`...) bằng tay — không có bảo đảm toán học nào về tỷ lệ báo động giả trên dữ liệu tương lai, và không biết điểm `6.8` hiếm gấp mấy lần điểm `5.6`.
- Nếu chỉ lấy **P99** (phân vị 99% của tập Validation): tỷ lệ báo động giả lý thuyết vẫn là `1%` (chạy mỗi 10s → 1 tiếng báo giả ~3–4 lần, rất phiền!), và với chỉ `1,770` mẫu Validation, bạn **không thể ước lượng trực tiếp phân vị `99.7%` hay `99.99%`** bằng đếm phần trăm thông thường vì chỉ có vài mẫu ở đuôi!

## 5.2. Trụ cột 2: Split Conformal Prediction + Lý thuyết Giá trị Cực trị (`EVT-GPD`)

Hệ thống V4.6 kết hợp 2 nền tảng thống kê hiện đại (**NeurIPS 2021, ICLR 2024, KDD 2017**):

### Bước 1 — Split Conformal $p$-value (Không cần giả định phân phối chuẩn!)
Giả sử trên tập Validation hoàn toàn tách biệt (dữ liệu bình thường mà mô hình chưa từng học), ta thu được $N_{\text{cal}} = 1,770$ điểm bất thường $s_1 \le s_2 \le \dots \le s_{1770}$.
Khi có một điểm mới $s_{\text{new}}$ từ hệ thống sống, ta đếm xem có bao nhiêu điểm trong 1,770 điểm bình thường lớn hơn hoặc bằng $s_{\text{new}}$ (gọi số lượng đó là $k$):

$$
p_{\text{emp}}(s_{\text{new}}) = \frac{k + 1}{N_{\text{cal}} + 1}
$$

- **Định lý Conformal Prediction:** Nếu dữ liệu bình thường mới có tính hoán đổi (*exchangeable*) với tập Validation (bất kể phân phối hình dạng méo mó thế nào — **không cần giả định hình chuông Gaussian!**), thì xác suất báo động giả đơn bước luôn bị chặn chặt:
  $$
  \mathbb{P}_{\text{normal}}\!\left(p(S_{\text{new}}) \le \alpha\right) \le \alpha
  $$
- Với $\alpha = 0.003$ và yêu cầu `min_consecutive_breaches = 2` (cùng 1 thực thể vượt ngưỡng 2 chu kỳ liên tiếp), tỷ lệ báo động giả lý thuyết rơi xuống mức cực nhỏ ($\sim \alpha^2 = 9 \times 10^{-6}$)!
- Ta còn đổi $p$-value sang **Độ bất ngờ Shannon (*Shannon Surprise Bits*)**:
  $$
  \text{Surprise} = -\log_2(p)
  $$
  - $p = 0.50 \implies 1.0\text{ bit}$ (bình thường như tung đồng xu).
  - $p = 0.003 \implies 8.38\text{ bits}$ (ngưỡng báo động!).
  - $p = 10^{-4} \implies 13.3\text{ bits}$ (sự cố chắc chắn 99.99%!).

### Bước 2 — Ngoại suy Đuôi Cực trị (`Peaks-Over-Threshold / Generalized Pareto Distribution — GPD`)
Định lý **Pickands–Balkema–de Haan** trong Lý thuyết Giá trị Cực trị (*EVT*) phát biểu: với **hầu hết mọi phân phối xác suất trong tự nhiên**, phần đuôi vượt quá một ngưỡng cao $u$ (ở ta chọn phân vị $Q_{0.88} = 0.7924$, gồm $n_{\text{tail}} = 213$ điểm đuôi) luôn tuân theo **Phân phối Pareto Tổng quát (GPD)** với 2 tham số $(\xi, \beta)$:

$$
\mathbb{P}(S - u > y \mid S > u) = \left(1 + \frac{\xi y}{\beta}\right)^{-1/\xi}
$$

Trong `saved_v4/threshold_config.json`, hệ thống khớp được bằng Maximum Likelihood có chặn biên ổn định (`_fit_gpd_tail`, `conformal_evt.py:31-62`):
- $u = 0.7924$, $\xi = 0.25$ (tham số hình dạng đuôi, chặn trong $[-0.25, +0.25]$ chống bùng nổ đuôi nặng), $\beta = 0.335245$ (tham số tỷ lệ).
- Nhờ hàm đuôi mượt GPD này, khi điểm sự cố vượt quá giá trị lớn nhất từng thấy trong Validation, $p$-value **không bị kẹt phẳng ở $1/1771$** mà giảm mượt xuống $10^{-4}, 10^{-6}, 10^{-9}$, giúp phân biệt rõ lỗi nhẹ với lỗi thảm họa!
- Từ công thức ngược của GPD cộng hệ số an toàn `safety_margin = 1.05`, hệ thống tự động tính ra **ngưỡng toàn cục `τ_global = 5.5315`** ứng với $\alpha = 0.003$!

### Bước 3 — Co cụm Phân cấp theo Thực thể (`Hierarchical Shrinkage`) & Bài học V4.6 về Bảo toàn `upper_tail_quantiles`
- Mỗi dịch vụ có độ ồn khác nhau (`teastore-registry` rất êm $u = 0.38$, còn `teastore-webui` sôi động hơn $u = 1.11$).
- Thay vì dùng chung 1 ngưỡng cứng cho tất cả, `ConformalEVTCalibrator.threshold(entity_id)` (`conformal_evt.py:284-296`) co cụm ngưỡng riêng $\tau_e$ về phía ngưỡng toàn cục $\tau_g$:
  $$
  \tau_{\text{eff}}(e) = \operatorname{clip}\!\left(0.45\,\tau_e + 0.55\,\tau_g,\; 0.85\,\tau_g,\; 1.12\,\tau_g\right)
  $$
  - Kết quả thực tế cho 6 dịch vụ TeaStore chuẩn trên 3 cụm: **`τ = 4.7018`** (nhạy hơn `5.5315` của toàn cục, nên bắt được cả lỗi phá vỡ tương quan dưới SLO!).
  - Nếu có dịch vụ/cloud hoàn toàn mới chưa từng có trong tập Val, hệ thống **tự động kế thừa $\tau_g = 5.5315$** (zero-shot)!
  - **Cơ chế tính $p$-value phân cấp bảo thủ (`score_entity`, dòng 298–326):** Cờ vượt ngưỡng kiểm tra trực tiếp `score > τ_eff(e)`, trong khi $p$-value xuất ra được trộn bảo thủ $p = 0.6\,p_{\text{entity}} + 0.4\,p_{\text{global}}$. Vì vậy ở Stress Test A (Chương 10.4), dù `score = 5.63 > τ = 4.7018` đã vượt ngưỡng thực thể (`breached = True`), $p$-value trộn bảo thủ vẫn hiển thị `0.0040` (`n_cal = 295` của thực thể có sàn thực nghiệm $1/296 \approx 0.0034$).
- **Bài học kỹ thuật V4.6 (`upper_tail_quantiles`):** Khi lưu phân phối ra file JSON `threshold_config.json`, ta nén 1,770 điểm xuống 256 điểm lưới đều (`quantiles`). Ở V4.5, khi đọc lại JSON, việc tính lại phân vị `Q_{0.995}` trên lưới thô 256 điểm làm ngưỡng bị **trượt từ `5.5315` tụt xuống `4.9547`** (gây báo giả!). Ở **V4.6** (`conformal_evt.py:65-123`), ta lưu thêm đúng 13 điểm lưới đuôi siêu mịn `_UPPER_TAIL_GRID = (0.90, 0.95, ..., 0.995, 0.997, 0.998, 0.999, 1.0)` → sai số trượt ngưỡng sau lưu/đọc JSON giảm xuống **`0.0000`**!

---

## 5.3. Trụ cột 2b (Đột phá V4.5/V4.6): Conformal Test Martingale (`ConformalMartingaleMonitor`)

Mã nguồn: [`ai-engine/models/conformal_evt.py:433-622`](../ai-engine/models/conformal_evt.py#L433-L622).

### Vấn đề: Làm sao bắt được lỗi tàng hình có $p \approx 0.012$ (chưa vượt ngưỡng đơn bước $\alpha = 0.003$)?
Giả sử `aws:teastore-recommender` đang chạy mã độc `stealth_cpu_miner` ở mức `34% CPU`:
- Điểm `MC-STGAT` ở mỗi chu kỳ là `~3.2` — **nhỏ hơn ngưỡng đơn bước `4.7018`**, ứng với $p_t \approx 0.012$ (vẫn lớn hơn $\alpha = 0.003$).
- Nếu ta hạ ngưỡng đơn bước xuống `3.0` để bắt nó → **thảm họa!** Hệ thống sẽ dính đầy báo động giả mỗi khi mạng hơi giật 1 giây!
- **Nhưng hãy suy nghĩ theo xác suất:** Gặp $p_t = 0.012$ trong **1 chu kỳ lẻ** có thể là ngẫu nhiên (xác suất 1.2%). Nhưng gặp $p_t = 0.012$ **liên tiếp 6 chu kỳ liền** (60 giây)? Xác suất ngẫu nhiên chỉ còn $(0.012)^6 \approx 3 \times 10^{-12}$ (**3 phần nghìn tỷ**)!

### Trực giác đời thường — "Sòng bạc Công bằng" (Vovk & Fedorova, ICML 2003 / 2012)
Hãy tưởng tượng bạn bước vào một sòng bạc với số vốn ban đầu `log_wealth = 0` ($M_0 = 1$). Mỗi chu kỳ 10 giây, hệ thống đưa ra 1 con số $p_t \in (0, 1]$, và bạn đặt cược theo **hàm cược lũy thừa (*Power Betting Function*)** với $\varepsilon = 0.65$:

$$
f_\varepsilon(p_t) = \varepsilon \cdot p_t^{\varepsilon - 1} = 0.65 \cdot p_t^{-0.35}
$$

**Điều kỳ diệu toán học:** Khi hệ thống chạy bình thường, $p_t$ phân bố đều trên $(0, 1]$, nên kỳ vọng tiền thắng của bạn đúng bằng:
$$
\mathbb{E}_{p \sim U(0,1)}[f_\varepsilon(p)] = \int_0^1 \varepsilon p^{\varepsilon - 1}\,dp = 1 \quad (\text{trò chơi công bằng — bạn KHÔNG thể giàu lên mãi!})
$$

Theo **Bất đẳng thức Ville (*Ville's Inequality*)** trong lý thuyết Martingale, xác suất để vốn $M_t$ vượt quá ngưỡng $e^\lambda$ khi hệ thống bình thường luôn $\le e^{-\lambda}$! Trong hệ thống ta làm việc trên miền logarit dạng **CUSUM** (tích lũy vốn `C_t` không bao giờ âm) với tham số trích từ `saved_v4/threshold_config.json`:
- $\varepsilon = 0.65$, độ trôi trừ $\delta = 0.42$, ngưỡng `log_threshold = 5.20`, cổng vào `p_gate = 0.045`, cổng xả `p_clear = 0.14`, số bước tối thiểu `min_consecutive = 4`, sàn điểm `min_score_floor = 2.25`, giới hạn 1 bước `max_step = 1.65`:

$$
\Delta_t = \operatorname{clip}\!\left(\ln(0.65) - 0.35 \ln(p_t) - 0.42,\; -2.5,\; 1.65\right)
$$
$$
C_t = \max\left(0,\; \min(30.0,\; C_{t-1} + \Delta_t)\right)
$$

### Ví dụ Tính Tay Bằng Số Thật!
1. **Khi hệ thống bình thường ($p_t = 0.50$):**
   $$
   \Delta_t = -0.431 - 0.35(-0.693) - 0.42 = -0.608 < 0 \implies C_t = \max(0, C_{t-1} - 0.608) = 0
   $$
   Vốn luôn nằm im ở **`0.0`!**
2. **Khi có 2 tick nhiễu đột xuất ($p_1 = p_2 = 0.001$) rồi khỏe lại ($p_3 = 0.50$):**
   - Tick 1: $\Delta_1 = +1.57 \implies C_1 = 1.57$, `consec = 1 < 4` (không báo!)
   - Tick 2: $\Delta_2 = +1.57 \implies C_2 = 3.14$, `consec = 2 < 4` (không báo!)
   - Tick 3 ($p_3 = 0.50 > 0.14$): Xả ngay còn `0.20 × 3.14 - 0.61 = 0.02`, `consec = 0` → **triệt tiêu hoàn toàn nhiễu thoáng qua!**
3. **Khi bị lỗi tàng hình `stealth_cpu_miner` (`score = 3.2`, $p_t = 0.010$ liên tục):**
   - Mỗi chu kỳ: $\Delta_t = -0.431 - 0.35(-4.605) - 0.42 = +0.761$ nats!
   - Tick 1: `0.76` · Tick 2: `1.52` · Tick 3: `2.28` · Tick 4: `3.04` · Tick 5: `3.81` · Tick 6: `4.57` · **Tick 7: `5.33 >= 5.20` & `consec = 7 >= 4` → BẬT CẢNH BÁO!** (Thực tế trong live `run03`, bắt sau `87.2s`, độ tin cậy `94%`, 0 dòng log lỗi!).

### Cải tiến Sống còn của V4.6: Xả Phục hồi 2 Bước Đơn Điệu & Mở Khóa `peak_score` (`conformal_evt.py:501-527`)
Trong kiểm định live V4.5, ta gặp 2 tình huống cực kỳ tinh vi và đã sửa triệt để ở V4.6:
1. **Đuôi trễ `rate([1m])` của Prometheus:** Sau khi tắt `stealth_cpu_miner`, chỉ số CPU của Prometheus dùng cửa sổ 1 phút nên giảm **tuyến tính từng nấc nhỏ ~12%/tick** (`6.96 → 6.61 → 5.85 → 4.70`), khiến V4.5 vẫn còn tưởng là lỗi và sinh `4.00%` Rec FPR + 1 FP ở `run04`. V4.6 thêm điều kiện **`two_step_collapse`** (giảm đơn điệu liên tiếp 2 bước `s < 0.92 * prev_s` và `prev_s < 0.96 * prev2_s` và tổng giảm `≤ 0.82 * prev2_s`) → xóa ngay `log_wealth` khi đang phục hồi, **cắt Rec FPR 6× (`4.00% → 0.67%`)** mà KHÔNG bao giờ xả nhầm khi lỗi đang dao động (`3.3 → 4.6 → 2.95` không đơn điệu!).
2. **Mở khóa `peak_score`:** Khi lỗi tinh vi `subtle_db` đang ở mặt bằng `3.2` nhưng có 1 tick vọt lên `8.41`, ở V4.5 biến `peak_score = 8.41` dính cứng mãi mãi khiến mọi tick `3.2` sau đó bị hiểu nhầm là "đang rơi sâu dưới 50% đỉnh" → khóa chết Martingale! Ở V4.6, `severe_peak_collapse` yêu cầu đang thực sự giảm (`s < 0.90 * prev_s`) và **đặt lại `peak_score = s`** ngay khi xả → phát hiện liên tục 5/8 chu kỳ trong live `run05`!

---

## 5.4. Giám sát Trôi Phân phối Có Cổng Chống Nhiễm Sự Cố (`AdaptiveConformalDriftMonitor`, dòng 350–430)

Sau vài tuần triển khai thực tế, hệ thống có thể được nâng cấp phiên bản Java mới hoặc có thêm nhóm khách hàng mới làm hành vi "bình thường" thay đổi dần (**Concept Drift**). Bộ giám sát phân biệt rõ 3 tình huống:
1. **Dịch chuyển tải lành tính (*Benign Workload Shift*):** `|qps_ema| > 2.5` nhưng dịch vụ trả lời khỏe và không có sự cố → ghi nhận `workload_shift_detected = True`, **không báo lỗi**.
2. **Trôi phân phối thật (*Concept Drift*):** Dùng kiểm định tuần tự **Page-Hinkley** trên điểm số của các mẫu **đã xác minh khỏe mạnh**:
   $$
   m_T = \sum_{t=1}^{T} (s_t - \bar{s}_t - \delta_{\text{PH}}), \qquad \text{PH}_T = m_T - \min_{1 \le k \le T} m_k
   $$
   Nếu sau ít nhất 30 mẫu khỏe mà $\text{PH}_T > \lambda_{\text{PH}} = 12.0$ → bật metric `ai_drift_detected = 1` nhắc kỹ sư chạy `make ai-train-v4` để hiệu chuẩn lại! Đồng thời cập nhật $\alpha_{t+1} = \alpha_t + \gamma(\alpha - \text{err}_t)$ theo **Adaptive Conformal Inference (ACI, NeurIPS 2021)**.
3. **Cổng an toàn chống nhiễm sự cố (*Incident Safety Gate*, dòng 402):** Nếu `incident_active == True` hoặc `response_healthy == False`, bộ giám sát **ĐÓNG BĂNG 100%** — tuyệt đối không bao giờ học nhầm sự cố thành "bình thường mới"!

---

# Chương 6: Trụ cột 3 — Trí tuệ Log Trực tuyến với Grafana Loki & Thuật toán Drain

Mã nguồn: [`ai-engine/models/log_intelligence.py`](../ai-engine/models/log_intelligence.py).

## 6.1. Tại sao Đổ Log Thô vào Grafana Không Đủ?

Trong một hệ thống microservices, chỉ trong 1 phút sự cố có thể sinh ra **hàng nghìn dòng log hỗn độn** trông giống nhau nhưng khác nhau ở thời gian, địa chỉ IP, mã request, số mili-giây:
```text
2026-12-05T01:00:01Z ERROR HikariPool-1 connection timeout after 3001ms to 10.42.0.9:3306
2026-12-05T01:00:05Z ERROR HikariPool-2 connection timeout after 3045ms to 10.42.0.14:3306
```
Nếu kỹ sư phải mở Grafana Loki tự `grep` bằng mắt giữa lúc dịch vụ đang cháy, mất 15–30 phút là chuyện thường. Hơn nữa, đôi khi có **lỗi thầm lặng trong log (*Silent Log-Only Exception Storm*)** — ví dụ kết nối DB bị lỗi trong một luồng nền nhưng chưa làm vỡ độ trễ HTTP — mọi công cụ chỉ nhìn metric đều mù!

**AI Engine V4.6 tự động đọc trực tiếp Loki mỗi 10 giây** qua API `/loki/api/v1/query_range` với bộ lọc thực tế `{exporter="OTLP", job=~"teastore-.*|mariadb|mysql"}` (`LokiLogClient`, dòng 534–716):
- Tự giải gói định dạng JSON OTLP (`{"body": "...", "resources": {"cloud.provider": ..., "service.name": ...}}`).
- **Tự ánh xạ log MariaDB / `teastore-db` về thực thể `azure:teastore-persistence`** (dòng 701–703) để các cảnh báo khóa bảng / hết kết nối từ cơ sở dữ liệu bổ trợ trực tiếp cho tầng Persistence!
- Có thời hạn timeout cứng (`2.5s`) và suy giảm nhẹ nhàng (*graceful degradation*): nếu Loki tạm mất kết nối, AI ghi `ai_loki_query_ok = 0` và vẫn chạy bình thường bằng Metrics + Traces!

---

## 6.2. Thuật toán Khai phá Mẫu Log Trực tuyến `Drain` (`StreamingDrainParser`, dòng 144–253)

**Drain** (He et al., *ICWS 2017*) là thuật toán gom cụm dòng log thành **Mẫu log (*Log Template*)** chạy trong thời gian **$O(1)$ theo độ sâu cây cố định** (chỉ 3 tầng!), không cần huấn luyện trước và chạy cực nhanh trên CPU.

### Ví dụ Từng Bước với 2 Dòng Log `HikariPool` Thật:

**Bước 1 — Tiền xử lý che biến động (`preprocess_log_message`, dòng 37–53 & 114–125):**
Dùng 8 biểu thức chính quy (*regex*) thay thế các giá trị thay đổi bằng thẻ chuẩn nhưng **giữ nguyên mã lỗi HTTP `5xx`/`4xx` và tên class Java**:
- Thời gian ISO → `<TS>`, UUID → `<UUID>`, Hex/TraceID → `<HEX>`, IP:Port → `<IP>`, thời lượng/dung lượng (`3001ms`, `50MB`) → `<DUR>`, số rời → `<NUM>`.
- Dòng 1 biến thành 9 token: `[<TS>, ERROR, HikariPool-1, connection, timeout, after, <DUR>, to, <IP>]`
- Dòng 2 biến thành 9 token: `[<TS>, ERROR, HikariPool-2, connection, timeout, after, <DUR>, to, <IP>]`

**Bước 2 — Định tuyến qua Cây Tiền tố Cố định 3 Tầng (`_tree`):**
```text
             [Gốc Cây Drain]
                    │
        Tầng 1: Độ dài câu (len = 9)
                    │
        Tầng 2: Token thứ 0 (_token_key("<TS>") = "<*>")
                    │
        Tầng 3: Token thứ 1 (_token_key("ERROR") = "ERROR")
                    │
        Lá cây: Danh sách tối đa 40 mẫu cụm (_DrainCluster)
```
Cả 2 dòng đi vào **cùng 1 lá cây** chỉ sau 3 phép tra từ điển `dict`!

**Bước 3 — So sánh độ tương đồng & Trộn thẻ đại diện `<*>` (`sim_threshold = 0.50`):**
- So sánh từng vị trí giữa Dòng 1 và Dòng 2: khớp `8/9` vị trí (`sim = 0.89 >= 0.50`)!
- Vị trí duy nhất khác nhau (`HikariPool-1` vs `HikariPool-2`) được hợp nhất thành `<*>`:
  - **Template chung:** `<TS> ERROR <*> connection timeout after <DUR> to <IP>`
- Hàng nghìn dòng log giống nhau giờ chỉ còn **1 dòng mẫu duy nhất** kèm bộ đếm `incident_count`!

---

## 6.3. Phân cấp Mức độ Nghiêm trọng, 8 Nhãn Ngữ nghĩa & Chấm Điểm Bất thường Log

### Bài học thực chiến từ Live `run01`: Phân cấp `WARN` tường minh (`classify_severity`, dòng 90–107)
Trong chiến dịch live `run01`, sau khi phục hồi mạng WAN khoảng 90 giây, MariaDB tự động đóng các kết nối cũ nhàn rỗi và ghi 13 dòng log:
`[Warning] Aborted connection 42 to db: 'teadb' (Got timeout reading communication packets)`
Ban đầu vì dòng này có chữ `timeout`, bộ phân loại cũ gắn nhầm nó thành `ERROR` gây 2 tick báo giả ở pha phục hồi!
**Cách sửa khoa học (V4.3 → V4.6):** Kiểm tra theo thứ bậc nghiêm ngặt:
1. `FATAL` (`OUTOFMEMORYERROR`, `OOMKILL`, `PANIC`...) — trọng số `4.0`
2. `HARD_ERROR` (`ERROR`, `SEVERE`, `EXCEPTION`, `DEADLOCK`, `500/502/503/504`...) — trọng số `2.5`
3. **`EXPLICIT_WARN` (`WARN`, `WARNING`) — trọng số `1.4`** *(ưu tiên TRƯỚC từ khóa mềm!)*
4. `SOFT_ERROR` (`FAILED`, `TIMEOUT`, `REFUSED`... chỉ khi không có thẻ WARN) — trọng số `2.5`
5. `SOFT_WARN` (`SLOW`, `RETRY`, `DEGRADED`...) / `INFO` (`0.4`).

Đồng thời trích xuất **8 Nhãn Ngữ nghĩa Lỗi (`_SEMANTIC_TAG_PATTERNS`, dòng 78–87)**: `OOM_MEMORY`, `GC_PRESSURE`, `DB_ERROR_LOCK`, `NETWORK_TIMEOUT`, `HTTP_5XX`, `CODE_EXCEPTION`, `DISK_IO`, `AUTH_ERROR`.

### Công thức Điểm Bất thường Log (`LogAnomalyAnalyzer._score_counts`, dòng 361–368)
$$
\text{LogScore} = 0.40\,\min(8, z_{\text{err\_burst}}) + 0.35\,\min(8, S_{\text{novel}}) + 0.15\,(5 \cdot \text{JS\_Div}) + 0.10\,\min(5, z_{\text{warn}}) + 0.25\,\min(6, B_{\text{tags}})
$$

- $z_{\text{err\_burst}}$: Số dòng lỗi hiện tại tăng vượt mức bình thường bao nhiêu lần (dùng trung vị + IQR).
- $S_{\text{novel}}$: Xuất hiện **mẫu log lỗi hoàn toàn mới** chưa từng thấy trong baseline (`1.35 * log1p(novel_err_lines)`).
- $\text{JS\_Div} \in [0, 1]$ (*Jensen-Shannon Divergence*): Đo độ khác biệt giữa phân bố tần suất mẫu log hiện tại và phân bố bình thường.
- $B_{\text{tags}}$: Điểm thưởng khi xuất hiện đột biến các nhãn ngữ nghĩa nguy hiểm (`OOM_MEMORY`, `DB_ERROR_LOCK`, `CODE_EXCEPTION` có trọng số `1.6`).

### 2 Cơ chế Sống còn: Chống Tự Nhiễm Baseline & Chắt lọc Top-3 Mẫu Log Nguyên nhân Gốc
1. **Cổng chống tự nhiễm (*Anti-Self-Poisoning Gate*, dòng 455–468):** Baseline log chỉ được học khi dịch vụ đang khỏe (`safe_to_learn_log = True`) **VÀ** bản thân cửa sổ log hiện tại không đáng ngờ (`log_anomaly_score < 1.8` và không có đột biến lỗi). Nếu không có cổng này (như lỗi phát hiện ở V4.0), khi xảy ra *Silent Log-Only Fault*, chu kỳ lỗi đầu tiên sẽ bị học ngược vào baseline khiến chu kỳ thứ 2 biến mất cảnh báo!
2. **Chắt lọc Top-3 Mẫu Log Gốc (`distilled_templates`, dòng 370–397):** Xếp hạng từng mẫu log bằng công thức:
   $$
   \text{rank\_score} = \ln(1 + \text{count}) \cdot \ln(1 + \text{lift}) \cdot w_{\text{sev}} \cdot (1.5\text{ nếu mới}) \cdot (1.3\text{ nếu có tag})
   $$
   trong đó $\text{lift} = (\text{count} + 0.5) / (\text{baseline\_avg} + 0.5)$ đo mức tăng đột biến so với ngày thường. Nhờ đó, **hàng nghìn dòng log thô được nén thành đúng 3 dòng mẫu log sắc bén nhất** đưa thẳng vào báo cáo sự cố!
3. **Phát hiện Lỗi Log Thầm Lặng (*Silent Log-Only Fault*):** Nếu 2 chu kỳ liên tiếp `log_anomaly_score >= 3.5` và `error_lines >= 2`, AI V4.6 tự động phát cảnh báo `[SILENT_LOG_EXCEPTION_STORM]` ngay cả khi mọi metric vẫn đang bằng `0.0`!

---

# Chương 7: Trụ cột 4 — Khoanh vùng Nguyên nhân Gốc Đồ thị Nhân quả Đa phương thức (`MC-CausalRCA`)

Mã nguồn: [`ai-engine/models/causal_rca.py`](../ai-engine/models/causal_rca.py).

Khi hệ thống đã biết **CÓ SỰ CỐ**, câu hỏi tiếp theo của kỹ sư trực chiến là: **"Cụ thể dịch vụ NÀO trên đám mây NÀO gây ra sự cố, lỗi loại GÌ, và lan truyền sang ai?"**

## 7.1. Tại sao "Chọn Dịch vụ Có Điểm Bất thường Cao Nhất" Luôn Sai Khi Có Lỗi Lan Truyền?

Hãy xét lại tình huống thực tế kinh điển trong Stress Test C (`benchmark_suite.py`):
- `MariaDB` bị khóa bảng (`db_lock`) → `azure:teastore-persistence` chậm `450ms` (điểm STGAT = `3.1`).
- `aws:teastore-webui` phải gọi `persistence` nhiều lần liên tiếp nên tổng thời gian chờ phình lên `580ms` (điểm STGAT = **`4.6`** — cao hơn cả thủ phạm!).
- Nếu bạn lấy `argmax(score)` như cách làm ngây thơ → đổ lỗi oan cho `aws:teastore-webui`! Kỹ sư đi restart `webui` nhưng lỗi vẫn còn nguyên!

## 7.2. Bước 1 — Bóc tách Distributed Trace Xuyên Đám Mây (`TempoTraceAnalyzer`)

Từ các dấu vết phân tán (*Distributed Traces*) lưu trong Grafana Tempo, hệ thống trích xuất được 4 đại lượng vật lý vàng:
1. **Độ trễ mạng WAN cô lập ($T_{\text{WAN}}$):**
   $$
   T_{\text{WAN}}(\text{Cloud}_A \to S_i) = \min\!\left(\Delta_{\text{pre}}(S_i),\; \Delta_{\text{post}}(S_i)\right)
   $$
   - *Quy tắc vật lý bổ sung khi Tempo rớt span lúc WAN nghẽn nặng (`causal_rca.py:640-653`):* Nếu `client_latency_p95 - server_latency_p95 >= 65ms` trong khi `server_latency_p95 <= 55ms`, `client_z >= 2.0`, CPU không bão hòa và không có lỗi bảo toàn lưu lượng → suy luận chính xác trễ nằm trên đường truyền mạng xuyên đám mây (`T_WAN_inferred`)!
2. **Thời gian tự xử lý nội tại ($T_{\text{self}}$) & Tỷ lệ tự xử lý (`self_time_ratio`):**
   $$
   T_{\text{self}}(S) = \max\!\left(0,\; T_{\text{server}}(S) - \sum_{c \in \text{children}(S)} T(c) - T_{\text{WAN}}\right), \qquad \text{sr}(S) = \frac{T_{\text{self}}(S)}{T_{\text{server}}(S)}
   $$
   - Nhìn vào ví dụ `db_lock` trong Stress Test C ở trên:
     - `aws:teastore-webui`: $T_{\text{server}} = 580\text{ms}$, $T_{\text{self}} = 18\text{ms}$ $\implies \text{sr} = \mathbf{0.031}$ (**96.9% thời gian chỉ ngồi chờ người khác!** → nạn nhân!).
     - `azure:teastore-persistence`: $T_{\text{server}} = 450\text{ms}$, $T_{\text{self}} = 440\text{ms}$ (và có $T_{\text{DB}} = 395\text{ms}$) $\implies \text{sr} = \mathbf{0.978}$ (**thủ phạm thật!**).
3. **Thời gian truy vấn SQL ($T_{\text{DB}}$):** Từ các span `db.system="mysql"`.
4. **Các cạnh gọi trực tiếp (`call_edges: caller -> callee`):** Dựng thành đồ thị có hướng `nx.DiGraph`!

## 7.3. Bước 2 — Thuật toán Causal Personalized PageRank (`causal_graph_pagerank`, dòng 167–260)

### Trực giác đời thường: "Trò chơi Truyền Trách nhiệm Xuôi Dòng"
Hãy tưởng tượng bạn là Google PageRank nhưng thay vì xếp hạng độ uy tín trang web, bạn xếp hạng **mức độ chịu trách nhiệm gây lỗi** của từng dịch vụ:
1. Mỗi dịch vụ $u$ ban đầu nhận một điểm bằng chứng cục bộ đa phương thức (*Multimodal Local Evidence*, dòng 557):
   $$
   \text{ev}(u) = \text{Metric}(u) + 0.55\,\text{Log}(u) + \text{IntrinsicBonus}(u) + \text{TrafficConsBonus}(u) + \text{MartingaleBonus}(u)
   $$
   kèm trọng số **Thứ tự thời điểm khởi phát (*BARO Temporal Onset Precedence*)**: dịch vụ nào vượt ngưỡng **sớm nhất** (`onset_precedence = 1.0`) được ưu tiên lớn hơn dịch vụ vỡ sau (`0.2`), vì **nguyên nhân luôn xảy ra trước hệ quả**!
2. Bây giờ ta cho một người đi dạo ngẫu nhiên trên đồ thị có hướng `caller -> callee` (`r = (1 - d) · personal + d · (r @ T)` với hệ số tắt dần `d = 0.55`):
   - Nếu `u` (`webui`) có gọi xuống `v` (`persistence`) mà `v` **cũng đang bất thường**, VÀ tỷ lệ tự xử lý `sr(u)` của `u` rất thấp → `u` sẽ **chuyển tới ~80–92% khối lượng trách nhiệm của mình xuôi theo mũi tên xuống `v`**!
   - Ngược lại, nếu `u` (`webui`) bị lỗi 5xx nhưng **mọi dịch vụ nó gọi đều hoàn toàn khỏe mạnh** → không có mũi tên nào hợp lệ để truyền đi (`trans[u, u] = 1.0`) → `u` giữ nguyên 100% trách nhiệm (**không bao giờ đổ lỗi oan xuống downstream!**).

### 3 Thiết kế Đắt giá Học từ Chạy Thật trên Cụm Live:
1. **Chống chiếm đoạt bởi nút hạ tầng khỏe (`active_callee_floor`, dòng 212–231):** Mọi dịch vụ TeaStore đều gọi `aws:teastore-registry`. Nếu không lọc, bước đi ngẫu nhiên sẽ đổ khối lượng về `registry` dù `registry` hoàn toàn khỏe (`score = 0.015`)! Ta đặt sàn: **chỉ chuyển trách nhiệm sang `callee` có $\text{ev}(v) \ge \max(0.05 \cdot \max \text{ev},\; 0.25)$**. Chính 2 dòng code này vừa sửa sạch lỗi trên TeaStore live `db_lock`, vừa **đẩy điểm trên hệ thống 41 dịch vụ Train Ticket (RCAEval) vọt lên `83.3%` AC@1 và `100.0%` AC@3**!
2. **Nút hố cấu trúc (`sink_nodes`, dòng 219–223 & 560–563):** Khi một dịch vụ bị `SILENT_TRAFFIC_BLACKHOLE` hoặc `TRAFFIC_AMPLIFICATION_STORM`, lỗi lưu lượng nằm ngay tại nó → khóa `trans[i, i] = 1.0` để không truyền nhầm trách nhiệm sang các dịch vụ mà nó từng gọi.
3. **Báo cáo Đồng thời Nhiều Thủ phạm (`co_active_entities`, dòng 802–843 — mới ở V4.6!):** Hầu hết các công cụ AIOps chỉ in đúng 1 thủ phạm hạng #1 nên nếu **2 dịch vụ trên 2 đám mây cùng lỗi một lúc** (`run05`: `azure:persistence` Amplification + `aws:recommender` Blackhole), lỗi thứ 2 sẽ bị che khuất! V4.6 quét toàn bộ các thực thể từ hạng #2 trở đi và nếu có vi phạm bảo toàn lưu lượng hoặc Martingale/Conformal độc lập, nó xuất tường minh **`[CO_ACTIVE:...]`** vào danh sách nguyên nhân và trường `co_active_entities`!

## 7.4. Bước 3 — Phân loại Cơ chế Lỗi bằng Prototype Embedding 16 Chiều & Phát hiện Lỗi Lạ (`classify_fault_mechanism`, dòng 263–419)

Thay vì viết hàng trăm dòng `if/else` giòn dễ gãy, V4.6 biểu diễn trạng thái sự cố của dịch vụ gốc bằng một **vector dấu vân tay 16 chiều** gồm:
- 7 chiều từ Quy gán Phản thực Metric (`srv_lat, cli_lat, err_5xx, cpu, ram_max, ram_floor, gc`)
- 3 chiều từ Tỷ trọng Bóc tách Trace (`trace_wan_share, trace_db_share, trace_self_share`)
- 4 chiều từ Nhãn Ngữ nghĩa Log Drain (`log_oom_gc, log_db, log_net, log_5xx_exc`)
- 2 chiều từ Định luật Bảo toàn Lưu lượng (`qps_cons_surge, qps_cons_drop`)

Sau đó tính **Độ tương đồng Cosine (*Cosine Similarity*)** giữa vector quan sát `obs_vec` với **9 vector mẫu chuẩn (`FAULT_PROTOTYPES`)**, cộng/trừ **Rào chắn Tính Khả thi Vật lý (*Physical Plausibility Guards*)** (ví dụ: cấm tuyệt đối gắn nhãn `MEMORY_LEAK_GC_STALL` nếu `RAM_Floor < 60%` và `GC < 0.015 s/s`; cấm gắn `SERVICE_CPU_BOTTLENECK` nếu pod đang nhàn rỗi; nhận diện riêng `SERVICE_AVAILABILITY_OUTAGE` khi `probe_ok = False` và `model_alert = False`), rồi đưa qua Softmax nhiệt độ `0.18` để ra xác suất tự tin (%).

**Đầy đủ 10 loại lỗi có sẵn + Phát hiện Lỗi Hoàn toàn Mới:**
1. `CROSS_CLOUD_WAN_DELAY`
2. `DATABASE_BOTTLENECK`
3. `MEMORY_LEAK_GC_STALL`
4. `SERVICE_CPU_BOTTLENECK`
5. `HTTP_5XX_APPLICATION_ERROR`
6. `SILENT_LOG_EXCEPTION_STORM`
7. `SUBTLE_CORRELATION_DEGRADATION`
8. `TRAFFIC_AMPLIFICATION_STORM`
9. `SILENT_TRAFFIC_BLACKHOLE`
10. `SERVICE_AVAILABILITY_OUTAGE`
11. **`UNKNOWN_NOVEL_FAULT`** — nếu độ tương đồng Cosine với tất cả mẫu chuẩn đều nhỏ hơn `0.42` (`novelty_distance = 1 - cos`), hệ thống **trung thực thừa nhận đây là kiểu lỗi mới chưa từng biết** thay vì đoán bừa!

---

# Chương 8: Trụ cột 5 & 6 — Dự báo Chủ động Pre-Failure, Bộ nhớ Sự cố & Runbook RAG

## 8.1. Trụ cột 5: Dự báo Chủ động Trước Khi Sập (`ProactiveHealthForecaster`)

Mã nguồn: [`ai-engine/models/predictive_health.py`](../ai-engine/models/predictive_health.py).

### Thách thức: Phân biệt "Răng cưa JVM GC Bình thường" vs "Rò rỉ Bộ nhớ Thật"
Hãy nhìn đồ thị RAM của một ứng dụng Java (JVM):

```text
  % RAM   [BÌNH THƯỜNG — Răng cưa JVM GC]            [RÒ RỈ BỘ NHỚ — Memory Leak]
  90% ─┐                                         90% ─┐                       ╭─── OOM Cliff (88%)!
       │   /\    /\    /\    /\                       │                  ╭───╯
  75% ─┤  /  \  /  \  /  \  /  \                 75% ─┤             ╭───╯  ← GC cố dọn nhưng
       │ /    \/    \/    \/    \                     │        ╭───╯         RAM không tụt nữa!
  40% ─┼/────────────────────────── sàn phẳng!   40% ─┼───────╯              (sàn tăng đơn điệu!)
       └─────────────────────────▶ thời gian          └─────────────────────────▶ thời gian
```

Nếu dùng hồi quy tuyến tính OLS bình thường trên 1 nhịp răng cưa đang lên, nó sẽ báo nhầm OOM liên tục! Vì vậy Trụ cột 5 kết hợp **2 công cụ thống kê phi tham số cực kỳ bền vững** (`_theil_sen_and_mk`, dòng 27–73) trên cửa sổ lịch sử 4 phút (`240s`):

1. **Độ dốc Trung vị Theil-Sen (*Theil-Sen Median Slope*):**
   Tính độ dốc nối giữa **mọi cặp điểm $(i, j)$** trong lịch sử: $m_{ij} = \frac{v_j - v_i}{t_j - t_i}$ (đơn vị `%/giây`), rồi lấy **trung vị** của tất cả $m_{ij}$ (và dải phân vị thực nghiệm `[P15, P85]` — khoảng tin cậy 70% bền vững của độ dốc, sau đó mở rộng thận trọng thành khoảng tin cậy `[ci_lo, ci_hi]` của thời gian vỡ ngưỡng!). Dù có vài điểm nhiễu đột biến, trung vị vẫn không hề bị kéo lệch!
2. **Kiểm định Đơn điệu Mann-Kendall ($Z_{\text{MK}}$):**
   Đếm số cặp tăng ($v_j > v_i$) trừ số cặp giảm ($v_j < v_i$) để tính thống kê $S$, rồi chuẩn hóa:
   $$
   Z_{\text{MK}} = \frac{S \mp 1}{\sqrt{\frac{n(n-1)(2n+5)}{18}}}
   $$
   Nếu $Z_{\text{MK}} \ge 2.2$ → chứng minh có **xu hướng tăng đơn điệu có ý nghĩa thống kê** (chứ không phải răng cưa lên rồi tụt!).

### 3 Chế độ Bắt Rò rỉ Sớm & Cổng Nhận thức Flash Crowd V4.6 (`predictive_health.py:176-256`)
1. **`is_floor_leak`:** Sàn 2 phút `ram_floor_2m_pct` tự tăng đơn điệu (`slope > 1.5%/phút`, `Z_MK >= 2.2`, tăng thực $\ge 7\%$, đã đạt $\ge 58\%$, kèm `GC >= 0.015 s/s` hoặc `floor >= 74%`).
2. **`is_gc_heap_pinning` (Đột phá bắt sớm trước khi sàn 2 phút kịp dâng!):** Khi rò rỉ nhanh, `ram_floor_2m_pct` bị trễ 120s do còn nhớ đáy cũ, nhưng ta thấy **đỉnh RAM bị ghim cứng $\ge 75\%$ suốt 3 chu kỳ liền trong khi tốc độ dừng GC vọt $\ge 0.035\text{ s/s}$ và tiếp tục tăng**! Chính cơ chế này đã bắt Memory Leak thực tế (`run03`) sớm hơn AI V3 đúng **`+20.0 giây`** (và sớm hơn `90 giây` trước khi `ram_floor` chạm 75%)!
3. **`is_slow_creep`:** Bắt rò rỉ tàng hình chậm (`1.5–3%/phút`, trần dưới `82%`) khi cả đáy 4 mẫu gần nhất ($\ge 68\%$) lẫn GC đều leo thang đơn điệu.
4. **Cổng Nhận thức Flash Crowd (`is_flash_qps_surge`, V4.6, dòng 180–189):** Khi lượng người dùng bất ngờ tăng gấp $\ge 1.8\times$ ($\ge 25$ QPS), JVM tạo nhiều đối tượng tạm ở *Young Generation* nên GC tăng tự nhiên trong vài chục giây — KHÔNG phải Memory Leak! V4.6 chặn cảnh báo `gc_heap_pinning`/`slow_creep` khi QPS đang phóng vọt trừ khi sàn 2 phút thực sự tăng $\ge 5\%$ → kết quả: **`0/896 (0.000%)` cảnh báo sớm giả** trên toàn bộ tập erratic, workday và **100-user flash crowd**!

Từ độ dốc hiệu dụng `eff_slope` (đơn vị **`%/giây`**, ví dụ `1.5%/phút = 0.025%/giây`), hệ thống ước lượng **Thời gian tới ngưỡng OOM (`88%`)**:
$$
\text{Time-to-Breach (TTF)} = \frac{88.0 - \text{curr\_level}}{\text{eff\_slope}} \quad \text{(giây, kèm khoảng tin cậy } [\text{ci\_lo},\, \text{ci\_hi}])
$$
(Ngoài ra còn theo dõi **Latency Creep** — độ trễ P95 bò tăng đơn điệu `>48 ms/phút` tiến sát ngưỡng SLO!).

---

## 8.2. Trụ cột 6: Bộ nhớ Sự cố (`IncidentMemoryBank`) & Hệ thống Runbook RAG Cục bộ (`RunbookRAGAdvisor`)

### 1. Bộ nhớ Dấu vân tay Sự cố (`ai-engine/models/incident_memory.py`)
- Lưu trữ các sự cố đã xác minh kèm **vector dấu vân tay 16 chiều** đã chuẩn hóa đơn vị vào file [`ai-engine/models/saved_v4/incident_memory.json`](../ai-engine/models/saved_v4/incident_memory.json) (được khởi tạo sẵn với 8 kịch bản chuẩn: WAN delay, MariaDB lock, JVM Memory Leak, CPU Saturation, HTTP 5xx, Silent Log Storm, Traffic Amplification, Silent Blackhole).
- Khi có sự cố mới, `retrieve_similar(embedding, top_k=2, min_similarity=0.55)` tính tích vô hướng (**Cosine Similarity**) tìm ngay Top-2 sự cố tương tự nhất trong quá khứ cùng cách đã xử lý thành công (*Case-Based Reasoning*).

### 2. Runbook RAG Cục bộ Không Cần API Key (`ai-engine/models/remediation.py`)
Tại sao ta dùng **TF-IDF Local RAG** thay vì gọi API ChatGPT/Gemini?
- **Tốc độ `< 1 ms`** (không tốn 3–8 giây gọi mạng ra ngoài), **chi phí `0 đồng`**, chạy **100% offline/on-premise** (bảo mật dữ liệu nội bộ), **tất định (*deterministic*)** và **0% bịa lệnh (*zero hallucination*)**!
- Lúc khởi động, `RunbookRAGAdvisor` đọc và lập chỉ mục toàn bộ tài liệu vận hành thật của dự án trong [`docs/runbooks/runbook-01..07*.md`](runbooks/) bằng `TfidfVectorizer(ngram_range=(1, 2), max_features=2000)`, tự động bóc tách các mục `## How to confirm`, `## First mitigations`, lệnh CLI trong khối code bash và mục cảnh báo `### What NOT to do` (*footguns*).
- Cuối cùng, `synthesize_incident_brief()` ghép toàn bộ 6 trụ cột thành **Bản Tóm tắt Trí tuệ Sự cố (*Incident Intelligence Brief*)** 7 phần ngắn gọn, đẩy thẳng ra Terminal, file JSON, Prometheus `:9108`, Grafana Panels 7–10 và Telegram (được `html.escape` an toàn chống lỗi phân tích HTML):

```text
┌────────────────────────────────────────────────────────────────────────────┐
│  [DATABASE_BOTTLENECK] azure:teastore-persistence (conf=90%)               │
│  | Conformal p=0.0004 (11.3 bits surprise)                                 │
├────────────────────────────────────────────────────────────────────────────┤
│ 1. Chuỗi Nhân quả : db:MariaDB (T_DB=351ms)                                │
│                     -> azure:teastore-persistence [ROOT_CAUSE]             │
│                     -> aws:teastore-webui [CASCADING_SYMPTOM]              │
│ 2. Phản thực "Tại sao":                                                    │
│    • server_latency_p95: observed z=+6.40 vs expected z=+0.12 ± 0.42 (89%) │
│ 3. Top-3 Mẫu Log Chắt lọc (Loki Drain):                                    │
│    • (azure:persistence) [ERROR NEW][DB_ERROR_LOCK] x15.0:                 │
│      HikariPool-<NUM> - Connection is not available timed out after <DUR>  │
│ 4. Dự báo sớm     : Không có nguy cơ OOM trong 600s tới                    │
│ 5. Sự cố tương tự : seed_mariadb_lock_contention (similarity=0.96)         │
│ 6. Runbook & Bước xử lý : docs/runbooks/runbook-07-teastore-database-latency.md │
│    • Kiểm tra SHOW FULL PROCESSLIST, tìm session đang giữ khóa bảng...     │
│    • ⚠️ KHÔNG làm: Không restart pod WebUI khi nguyên nhân ở MariaDB!      │
└────────────────────────────────────────────────────────────────────────────┘
```

---

# Chương 9: Một Chu kỳ 10 Giây Thời gian Thực Diễn ra Như Thế Nào? (End-to-End & Prometheus `:9108`)

Khi bạn chạy `make ai-run-v4`, file [`ai-engine/inference/detector.py`](../ai-engine/inference/detector.py) khởi động một vòng lặp vô hạn cách nhau đúng **10 giây** (`--interval 10`) và mở một máy chủ HTTP tại cổng **`:9108`** (`/metrics`) cho Prometheus trong `hub-k3d` tới lấy số liệu.

## 9.1. Luồng 8 Bước Trong Mỗi Chu kỳ 10 Giây

```text
[Giây thứ T] Bắt đầu 1 chu kỳ giám sát
   │
   ├─▶ Bước 1: Active Probe (`probe_webui_health`)
   │     Gọi thử HTTP GET `/product?id=7` (xuyên qua AWS -> Azure -> MariaDB)
   │     → ghi nhận `probe_ok` (True/False) & `probe_ms`.
   │
   ├─▶ Bước 2: Vectorized Discovery & PromQL (`PrometheusVectorClient.collect_all_entities`)
   │     Tự phát hiện tất cả thực thể `(cloud_provider, service_name)` đang sống,
   │     thu 8 đặc trưng + delta histogram mới nhất + tính `ram_floor_2m_pct` (120s thực).
   │     (Nếu mất kết nối Prometheus hoặc thiếu thực thể bắt buộc -> báo UNKNOWN, KHÔNG báo HEALTHY giả!)
   │
   ├─▶ Bước 3: Chuẩn hóa & Cập nhật Cửa sổ 12 Bước (`EntityCalibrator`)
   │     Áp `log1p(qps)` -> Robust Z-Score -> clip [-10, +10] -> đẩy vào bộ đệm trượt W=12.
   │     (Dịch vụ hoàn toàn mới -> tự động học baseline qua 30 mẫu khỏe vào file overlay `.runtime.json`!)
   │
   ├─▶ Bước 4: Bóc tách Distributed Trace (`TempoTraceAnalyzer`)
   │     Truy vấn Grafana Tempo (:3200, ngân sách tối đa 4s) -> tính `T_WAN`, `T_self`, `T_DB`,
   │     và đồ thị cạnh gọi trực tiếp `call_edges: caller -> callee`.
   │
   ├─▶ Bước 5: Chạy Bộ Điều phối V4.6 (`MultiCloudAIOpsV4Engine.score_graph_cycle`, ~6–10ms CPU!)
   │     5a. `MC-STGAT`: chấm điểm cả 6 dịch vụ cùng lúc + quy gán phản thực (`counterfactual_attr`).
   │     5b. `GraphTrafficConservationModel`: kiểm tra định luật bảo toàn lưu lượng tỉ lệ cặp Byzantine.
   │     5c. `LokiLogClient` + `LogAnomalyAnalyzer`: lấy log OTLP 30s gần nhất -> Drain -> Top-3 mẫu log.
   │     5d. `ConformalEVTCalibrator` + `ConformalMartingaleMonitor` + `DualSlidingWindowScorer`:
   │         tính p-value conformal, log_wealth Martingale, và quyết định `sustained_anomaly` riêng từng dịch vụ.
   │     5e. `ProactiveHealthForecaster`: Theil-Sen + Mann-Kendall + GC heap pinning -> Time-to-OOM/SLO.
   │     5f. `AdaptiveConformalDriftMonitor`: kiểm tra trôi phân phối (đóng băng nếu đang có sự cố!).
   │
   ├─▶ Bước 6: Nếu CÓ SỰ CỐ (`incident_active == True`):
   │     6a. `MultimodalCausalRCAEngine.localize()`: Causal Personalized PageRank + Phân loại 10 cơ chế lỗi
   │         + Liệt kê `co_active_entities` (nếu có nhiều dịch vụ lỗi cùng lúc!).
   │     6b. `IncidentMemoryBank.retrieve_similar()` + `RunbookRAGAdvisor.advise()`
   │         -> tổng hợp `Incident Intelligence Brief` 7 phần!
   │
   ├─▶ Bước 7: Xuất kết quả đa kênh (Closed-Loop Observability):
   │     • Cập nhật toàn bộ 20 Prometheus metrics trên `:9108` -> Grafana Dashboard 01 (Panels 7–10).
   │     • In chẩn đoán ra Terminal & lưu bản ghi đầy đủ vào file JSON (`--output`).
   │     • Nếu ALERT & qua cooldown 60s -> gửi Telegram HTML Brief (nếu không bật `--disable-telegram`).
   │
   └─▶ Bước 8: Ngủ phần thời gian còn lại tới mốc `T + 10s`.
```

---

## 9.2. Bảng Tra cứu Đầy đủ Các Metrics Prometheus Xuất trên `:9108`

Toàn bộ danh sách trích trực tiếp từ hàm `format_prometheus_metrics()` ([`ai-engine/inference/detector.py:1018-1164`](../ai-engine/inference/detector.py#L1018-L1164)):

| Nhóm | Tên Metric Prometheus | Nhãn (`labels`) | Ý nghĩa & Cách đọc trên Grafana |
| :--- | :--- | :--- | :--- |
| **Sức khỏe Engine** | `ai_engine_up` | — | `1` nếu tiến trình AI đang sống (`0` kích hoạt alert `AIAnomalyInferenceDown` → `runbook-06`). |
| | `ai_engine_last_inference_timestamp_seconds` | — | Dấu thời gian Unix của chu kỳ suy luận gần nhất (phát hiện treo tiến trình). |
| | `ai_tempo_query_ok` / `ai_loki_query_ok` | — | `1` = kết nối Tempo/Loki thành công; `0` = đang chạy chế độ suy giảm an toàn. |
| | `ai_probe_latency_ms` | `status="ok"\|"failed"` | Độ trễ (ms) của Synthetic Probe `/product?id=7`. |
| **Quyết định Tổng** | `ai_detector_verdict` | `verdict="HEALTHY"\|"TRANSIENT"\|"ALERT"\|"UNKNOWN"` | `1` cho trạng thái hiện hành của toàn cụm. |
| | `ai_detector_model_alert` / `ai_detector_guard_alert` | — | Tách bạch cảnh báo đến từ **AI Model** vs **SLO Guard** tất định. |
| **Điểm AI Thực thể** | `ai_reconstruction_error` | `cloud_provider, service_name, model="mc_stgat_v4"` | Điểm bất thường `MC-STGAT` hiện tại của từng dịch vụ (ngưỡng chuẩn `4.7018`). |
| | `ai_anomaly_likelihood_percent` | `cloud_provider, service_name, model="mc_stgat_v4"` | Xác suất rủi ro đã hiệu chuẩn (`0–100%`, neo `50%` đúng tại ngưỡng quyết định). |
| | `ai_entity_sustained_anomaly` | `cloud_provider, service_name` | `1` khi chính dịch vụ đó xác nhận sự cố bền vững. |
| **Trụ cột 2 & 2b (V4.6)** | `ai_conformal_p_value` | `cloud_provider, service_name` | $p$-value Conformal-EVT (`(0, 1]`; càng nhỏ càng dị thường, `< 0.003` là vượt chuẩn). |
| | `ai_conformal_martingale_log_wealth` | `cloud_provider, service_name` | Vốn cược `log_wealth` của Conformal Test Martingale (vượt `5.20` → bắt lỗi tàng hình!). |
| | `ai_drift_detected` | `cloud_provider, service_name` | `1` khi Page-Hinkley + ACI phát hiện dữ liệu bình thường đã trôi phân phối cần train lại. |
| **Trụ cột 1b (V4.6)** | `ai_traffic_conservation_z` | `cloud_provider, service_name` | Z-score có dấu của Định luật Bảo toàn Lưu lượng (`>+4.6` = bão khuếch đại, `<-3.5` = hố đen ngầm!). |
| **Trụ cột 3 & 4** | `ai_log_anomaly_score` | `cloud_provider, service_name` | Điểm bất thường log Drain trực tuyến từ Loki (`≥ 3.5` → Silent Log Storm). |
| | `ai_causal_rca_score` | `cloud_provider, service_name` | Điểm trách nhiệm gốc (`0–1`) từ Causal Personalized PageRank (cao nhất = thủ phạm #1!). |
| | `ai_rca_component_latency_ms` | `component="wan"\|"self"\|"db"` | Thành phần độ trễ bóc tách từ Tempo Trace (ms). |
| **Trụ cột 5** | `ai_early_warning_risk_percent` | `cloud_provider, service_name, warning_type` | Rủi ro cảnh báo sớm trước khi vỡ OOM/SLO (`0–100%`). |
| | `ai_predicted_time_to_breach_seconds` | `cloud_provider, service_name` | Thời gian dự báo còn lại (giây) tới ngưỡng OOM `88%` hoặc Latency SLO (`-1` = an toàn). |

---

# Chương 10: 6 Tầng Kiểm chứng Khoa học & Câu chuyện Cải tiến V4.5 → V4.6

Toàn bộ kết quả dưới đây được trích xuất nguyên bản từ các tệp JSON bất biến trong `experiments/processed/` và báo cáo [`experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md`](../experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md).

## 10.1. Tầng 1 — 102 Unit & Regression Tests Tự động (`tests/chaos/`)

Chạy bằng `.venv/bin/pytest tests/chaos/ -v` (**102/102 PASS**, trong đó 87 test nền tảng + 15 test kiến trúc & hồi quy live của V4.6 trong `tests/chaos/test_v4_engine.py`):
- Kiểm chứng toán học **Zero Self-Health Leakage** (`diff < 1e-6`) và **Zero Self-QPS Leakage** (`diff < 1e-6`).
- Kiểm chứng **Bất biến hoán vị** & chạy động $N \in \{1, 3, 6, 9\}$ dịch vụ.
- Kiểm chứng **0.0000 trượt ngưỡng JSON** khi lưu/đọc `ConformalEVTCalibrator`.
- Kiểm chứng **Bảo toàn lưu lượng bất biến tỷ lệ** trên Flash Crowd `100×`, đêm vắng `0 QPS`, thiếu 1 peer, loại hoàn toàn `teastore-registry`, và bắt đồng thời lỗi kép trái dấu (`Amplification + Blackhole`) mà không đổ oan hàng xóm.
- Kiểm chứng **Martingale** chịu được jitter, xả sạch theo đuôi `rate([1m])`, không bị khóa cứng `peak_score`.
- Kiểm chứng **Forecaster** 0 báo giả trên răng cưa GC và Flash Crowd young-gen GC nhưng bắt sớm Memory Leak.
- Kiểm chứng **Anti-self-poisoning** của Drain, phân cấp `WARN` MariaDB, chống `registry` chiếm PageRank, và đầy đủ 20 Prometheus metrics.

## 10.2. Tầng 2 — Đối chứng Trực tiếp 6 Phương pháp trên Tập Held-Out Đa Đám Mây (`benchmark_v46_final.json`)

Đánh giá trên **896 chu kỳ bình thường held-out** chưa từng thấy (`erratic` 270 + `workday` 289 + **`100-user flash crowd` 337**) và **19 lỗi held-out** (cùng tổng thể **36 lỗi quan sát được** từ 12 chiến dịch thực tế):

| Phương pháp | Held-Out FPR (896 mẫu) | Recovery Tail FPR | Phát hiện (Held-Out / All-36) | Khoanh vùng (HO / All-36) | ROC-AUC (HO / All-36) | PR-AUC (HO / All-36) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Static Threshold Rules | `0.11%` | `0.00%` | `19/19` / `36/36` | `89.5%` / `91.7%` | `0.8959` / `0.9112` | `0.8455` / `0.8884` |
| Robust 3.5-Sigma Z-Score | `1.00%` | `2.67%` | `19/19` / `36/36` | `100%` / `97.2%` | `0.9376` / `0.9363` | `0.9007` / `0.9170` |
| Mahalanobis Distance | `1.23%` | `0.00%` | `19/19` / `36/36` | `100%` / `97.2%` | `0.9387` / `0.9364` | `0.9042` / `0.9253` |
| Isolation Forest | `2.46%` | `7.67%` | `9/19` / `20/36` | `31.6%` / `36.1%` | `0.6029` / `0.5742` | `0.2334` / `0.2612` |
| AI Engine V3 (GRU+TCN AE) | `0.00%` | `14.33%` | `19/19` / `36/36` | `100%` / `97.2%` | `0.9209` / `0.9344` | `0.6329` / `0.7121` |
| **AI Engine V4.6 (Final)** | **`0.00%`** (`0` EW giả!) | **`0.67%`** / **`0.55%`** *(cắt **21.4×** vs V3!)* | **`19/19` / `36/36` (`100%`)** | **`100%` / `100%`** | **`0.9671` / `0.9683`** | **`0.9228` / `0.9323`** |

> **Con số biết nói:** AI Engine V4.6 là phương pháp **DUY NHẤT** đạt đồng thời: `0.00%` Held-Out FPR, `0/896` cảnh báo sớm giả, `100%` phát hiện & `100%` khoanh vùng trên toàn bộ 36 lỗi, cắt đuôi phục hồi `21.4×` so với V3, và đứng **#1 tuyệt đối** ở cả ROC-AUC (`0.9683`) lẫn PR-AUC (`0.9323`)!

## 10.3. Tầng 3 — Nghiên cứu Cắt bỏ Thành phần (*Ablation Study*)

Thử tắt từng thành phần cốt lõi để chứng minh **không có bộ phận nào thừa thãi**:
- **Nghiên cứu cắt bỏ riêng các đầu mạng `MC-STGAT` lõi (`V4.2`, không bật Martingale/Conservation để đo thuần đóng góp từng đầu — `benchmark_v4_final.json`):**
  - **Bỏ `Structural Equilibrium Head` (`eq_head`):** Tỷ lệ phát hiện rơi mạnh từ `36/36 (100%)` xuống **`25/36 (69%)`**, **bỏ sót `4/4` lỗi CPU** vì bộ dự báo chuỗi thời gian tự thích nghi vào lỗi kéo dài!
  - **Bỏ `Top-K Pooling` (quay về trung bình cộng 8 đặc trưng như V3):** Rớt thảm xuống **`0/36 (0%)`** vì lỗi đơn đặc trưng bị pha loãng!
  - **Bỏ `LOFO Conditional Head`:** Tăng gấp đôi Recovery FPR (`0.18% → 0.37%`) và mất khả năng quy gán can thiệp phản thực chéo đặc trưng.
- **Trên toàn bộ pipeline `V4.6` (`benchmark_v46_final.json`, khi Martingale & Conservation vẫn bật):**
  - Bỏ `eq_head` làm PR-AUC rơi mạnh `0.9323 → 0.8843`; bỏ `LOFO` gây thêm `2` FP held-out (`0.22%`) và tăng Recovery FPR `0.55% → 1.28%`; bỏ `Top-K` làm **tăng gấp đôi thời gian phát hiện TTD trung vị** (`32.8s → 66.4s`, CPU TTD vọt `63.4s → 98.3s`)!
- **Bỏ `Martingale + Traffic Conservation` (`AI V4-Core` trên live stealth `run03`/`run04`/`run05`):** Rớt từ **`100%` (`5/5`, `3/3`, `3/3`)** xuống chỉ còn **`20%`, `0%`, `0%`**!

## 10.4. Tầng 4 — 5 Bài Stress-Test "Vượt Luật Tĩnh & Autoencoder Độc Lập"

| Bài kiểm tra khó | Luật tĩnh | 3.5-Sigma | AI V3 | **AI Engine V4.6** |
| :--- | :---: | :---: | :---: | :--- |
| **A. Phá vỡ tương quan dưới ngưỡng SLO** (`P95=160ms<500ms`, `CPU=52%<85%`, `z=2.9<3.5`) | ❌ | ❌ | ❌ (`0.24<1.6`) | ✅ **BẮT** (`score=5.63 > 4.70`, $p=0.004$) |
| **B. Triệt tiêu Bùng nổ OOD & Rò rỉ RAM** (`http_5xx` & `cpu_sat`) | — | — | ❌ Nổ `7569`, đổ lỗi RAM `×47,240` | ✅ Ổn định `7.04`/`11.07`, **`6/6` đúng**, RAM leak chỉ `5.6%–7.3%` |
| **C. Tách Nguyên nhân gốc vs Lan truyền** (`persistence 3.1` → `webui 4.6`) | ❌ `webui` | ❌ `webui` | ❌ `webui` | ✅ **`azure:persistence`** (`DATABASE_BOTTLENECK`, `89.8%`) |
| **D. Lỗi Log Thầm Lặng** (`HikariPool timeout` khi mọi metric = `0.0`) | ❌ | ❌ | ❌ | ✅ **BẮT & chắt lọc Top-3 mẫu log**, miễn nhiễm tự nhiễm |
| **E. Dự báo Chủ động Pre-OOM** (`memory_leak` thực tế) | `52.4s` (phản ứng) | Sau vỡ ngưỡng | `72.4s` | ✅ **Cảnh báo sớm `52.4s` (`+20.0s` trước V3, `0/896` EW giả!)** |

## 10.5. Tầng 5 — Benchmark Công khai Quốc tế **RCAEval** (69 Sự cố Đa Phương Thức, `benchmark_rcaeval_v46_final.json`)

Kiểm chứng trên **3 hệ thống microservices hoàn toàn khác TeaStore** (viết bằng Go, C#, Node.js, Python, Java Spring Boot) từ chuẩn peer-reviewed **RCAEval (ASE'24 / WWW'25)**:

| Phương pháp | Online Boutique (`RE2-OB`, 11 svcs) | Sock Shop (`RE2-SS`, 13 svcs) | **Train Ticket (`RE2-TT`, 41 svcs)** | Code Faults (`RE3-OB`) | **Tổng 69 ca AC@1** | **AC@3** | **MRR** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Static 3-Sigma Rule | `83.3%` | `55.6%` | **`22.2%`** *(sụp đổ!)* | `100.0%` | `63.8%` | `81.2%` | `0.7500` |
| Metrics-Only Robust Shift (BARO) | `77.8%` | `72.2%` | `22.2%` | `100.0%` | `66.7%` | `85.5%` | `0.7800` |
| Metrics + Drain Logs (Không Trace) | `83.3%` | **`77.8%`** | `16.7%` | `100.0%` | `68.1%` | `82.6%` | `0.7727` |
| Metrics + Trace Causal Graph | `88.9%` | `72.2%` | `77.8%` | `100.0%` | `84.1%` | `97.1%` | `0.9082` |
| **MC-CausalRCA V4.6 (M+L+T+Graph)** | **`88.9%`** (`100%` AC@3) | **`77.8%`** | **`83.3%`** (**`100%` AC@3**) | **`100.0%`** | **`87.0%`** (**`+23.2%`**) | **`97.1%`** | **`0.9191`** |

## 10.6. Tầng 6 — Tiêm Lỗi Thật Trực tiếp trên 3 Cụm Kubernetes (`run01`–`run05`) & Câu chuyện 5 Lỗi Sâu V4.5 → V4.6

Thay vì chỉ chạy trên file CSV có sẵn, ta trực tiếp tiêm lỗi vào JVM, MariaDB, mạng `tc/netem`, và định tuyến trên **3 cụm Kubernetes thật** (`run_stealth_faults.py`), nơi mọi lỗi đều có **HTTP 200 OK, dưới ngưỡng SLO, và 0 dòng log ERROR** (`run05`):

- **`run03` (5 lỗi tàng hình live):** `stealth_cpu_miner` (34.2% CPU), `stealth_subtle_db_contention` (106.9ms P95), `stealth_traffic_amplification` (5× QPS), `stealth_silent_blackhole` (-96% QPS), `stealth_slow_mem_creep` (69.5% RAM).
  - Raw Loki Log: `1/5` · Static Rules: `1/5` (`0/5` loc) · 3.5-Sigma / Mahalanobis: `2/5` (`1/5` loc) · Isolation Forest / AI V3: **`0/5`** · AI V4-Core: `1/5`.
  - **AI V4.6 Full (Alert-Only công bằng):** **`5/5 (100%)` phát hiện, `5/5 (100%)` định vị đúng gốc, `0/39 (0.00%)` FP!**
- **`run04` (xác nhận độc lập):** **AI V4.6 Full:** **`3/3 (100%)` det, `3/3 (100%)` loc, `0.00%` FP** (cả ở `settle=30s` lẫn `settle=20s`!).
- **`run05` (Chiến dịch Đối kháng Live — Flash Crowd 4.4× + Lỗi Kép Đồng Thời Xuyên Cloud, 0 dòng Loki ERROR toàn chiến dịch!):**
  - `benign_flash_ramp` (+42 user, QPS `94 → 382/s` = 4.4×): **`0/7` FP, `0` EW giả**.
  - `stealth_cpu_miner` (41.2% CPU) & `stealth_subtle_db_contention` (96ms P95): **Bắt live 100%, `0` FP phục hồi**.
  - `stealth_dual_simultaneous` (cùng lúc `aws:recommender` Blackhole `0.1/s` + `azure:persistence` Amplification `192/s`): **Bắt & định vị đồng thời CẢ HAI dịch vụ xuyên đám mây** (`all_targets_localized = true`, `0` hàng xóm bị đổ oan, `0/31` FP!). Toàn bộ 7 baseline kia đạt **`0/3` localization**!

### Câu chuyện Kỹ thuật Thực chiến: 5 Lỗi Sâu Tìm Thấy Ở V4.5 & Cách V4.6 Sửa Dứt Điểm
*(Rất ăn điểm khi kể cho hội đồng thấy bạn thực sự kiểm định phản biện sâu chứ không chỉ chạy code!)*
1. **Ridge Conservation hỏng ở Flash Crowd 5–10×** (vì giữ trọng số âm cho `teastore-registry` và chết khi thiếu 1 peer) → **V4.6 thay bằng Tỉ lệ Cặp Bất biến Tỷ lệ + Đồng thuận Trung vị Byzantine** (tự loại `registry`, bất biến `0.01×–1000×`, chịu lỗi kép & thiếu peer).
2. **Trượt ngưỡng Conformal-EVT khi lưu/đọc JSON (`5.5315 → 4.9547`)** (do nén 256 điểm lưới đều làm mất độ phân giải vùng `Q_{0.995}`) → **V4.6 lưu kèm 13 điểm lưới đuôi `upper_tail_quantiles`** (`0.0000` trượt ngưỡng).
3. **`peak_score` dính cứng khóa chết Martingale** sau 1 tick spike lẻ trong lỗi `subtle_db` → **V4.6 mở khóa `peak_score = s` khi xả** + thêm **xả 2 bước đơn điệu tích lũy** bắt đúng đuôi `rate([1m])` (cắt Rec FPR 6×: `4.00% → 0.67%`).
4. **Forecaster báo 5 cảnh báo sớm OOM giả trên 100-user flash crowd** (do Young-Gen GC tăng tự nhiên lúc bùng tải) → **V4.6 thêm cổng `is_flash_qps_surge`** (`0/896` EW giả).
5. **Lỗi kép bị che khuất hạng #2 & nhiễu `T_WAN = 22ms` lúc Amplification** → **V4.6 chặn WAN khi có vi phạm bảo toàn lưu lượng & xuất `co_active_entities`**.

---

# Chương 11: Bản đồ Toàn bộ Mã nguồn, Giải mã `model_config_v4.yaml` & Sổ tay Thực hành A→Z

## 11.1. Bản đồ Mã nguồn (Muốn Sửa Gì Thì Mở File Nào?)

| Tệp tin | Vai trò | Class / Hàm trọng tâm cần đọc |
| :--- | :--- | :--- |
| [`ai-engine/configs/model_config_v4.yaml`](../ai-engine/configs/model_config_v4.yaml) | Cấu hình trung tâm V4.6 | Tất cả siêu tham số của 6+2 trụ cột (xem bảng 11.2). |
| [`ai-engine/models/stgat_predictor.py`](../ai-engine/models/stgat_predictor.py) | Trụ cột 1 & 1b | `MultiScaleTemporalEncoder`, `CrossCloudGraphAttention`, `MultiCloudSTGAT`, `compute_stgat_directional_scores`, `GraphTrafficConservationModel`. |
| [`ai-engine/models/conformal_evt.py`](../ai-engine/models/conformal_evt.py) | Trụ cột 2 & 2b | `ConformalEVTDistribution`, `ConformalEVTCalibrator`, `AdaptiveConformalDriftMonitor`, `ConformalMartingaleMonitor`. |
| [`ai-engine/models/log_intelligence.py`](../ai-engine/models/log_intelligence.py) | Trụ cột 3 | `StreamingDrainParser`, `classify_severity`, `LogAnomalyAnalyzer`, `LokiLogClient`. |
| [`ai-engine/models/causal_rca.py`](../ai-engine/models/causal_rca.py) | Trụ cột 4 | `build_call_graph`, `causal_graph_pagerank`, `classify_fault_mechanism`, `MultimodalCausalRCAEngine`, `localize_multimodal_rcaeval_case`. |
| [`ai-engine/models/predictive_health.py`](../ai-engine/models/predictive_health.py) | Trụ cột 5 | `_theil_sen_and_mk`, `ProactiveHealthForecaster`. |
| [`ai-engine/models/incident_memory.py`](../ai-engine/models/incident_memory.py) | Trụ cột 6a | `IncidentMemoryBank` (`retrieve_similar`, `build_default_seed`). |
| [`ai-engine/models/remediation.py`](../ai-engine/models/remediation.py) | Trụ cột 6b | `RunbookRAGAdvisor`, `synthesize_incident_brief`. |
| [`ai-engine/inference/v4_engine.py`](../ai-engine/inference/v4_engine.py) | Nhạc trưởng Runtime | `MultiCloudAIOpsV4Engine` (`score_graph_cycle` — dùng chung y hệt cho live, replay & test!). |
| [`ai-engine/inference/detector.py`](../ai-engine/inference/detector.py) | Vòng lặp Live & Exporter | `PrometheusVectorClient`, `TempoTraceAnalyzer`, `format_prometheus_metrics`, `format_telegram_alert`. |
| [`ai-engine/training/train_v4.py`](../ai-engine/training/train_v4.py) | Pipeline Huấn luyện | `split_cycles_blocked`, `build_graph_windows`, `augment_graph_training_windows`, `train_mc_stgat`. |
| [`ai-engine/evaluation/benchmark_suite.py`](../ai-engine/evaluation/benchmark_suite.py) | Benchmark 1–3 | So sánh 6 phương pháp + Ablation + 5 bài Stress-Test. |
| [`ai-engine/evaluation/rcaeval_benchmark.py`](../ai-engine/evaluation/rcaeval_benchmark.py) | Benchmark 4 | Đánh giá trên bộ công khai RCAEval (69 sự cố đa phương thức). |
| [`ai-engine/evaluation/stealth_eval.py`](../ai-engine/evaluation/stealth_eval.py) | Benchmark 6 | Chấm công bằng Alert-Only 8 phương pháp trên dữ liệu live tàng hình. |
| [`ai-engine/evaluation/generate_thesis_plots.py`](../ai-engine/evaluation/generate_thesis_plots.py) | Vẽ 6 biểu đồ đồ án | Sinh `fig1`–`fig6` (200 DPI) vào `experiments/reports/figures/`. |
| [`tests/chaos/test_v4_engine.py`](../tests/chaos/test_v4_engine.py) | Kiểm thử kiến trúc V4.6 | 15 test bất biến toán học & hồi quy live (trong tổng số 102 test `tests/chaos/`). |
| [`tests/chaos/run_stealth_faults.py`](../tests/chaos/run_stealth_faults.py) | Tiêm lỗi tàng hình live | Tiêm 7 kịch bản (5 stealth + dual + benign flash ramp) lên 3 cụm k3d. |
| `ai-engine/models/saved_v4/` | Artifacts đã huấn luyện | `stgat_predictor.pt` (850 KB), `threshold_config.json`, `entity_baselines.json`, `incident_memory.json`, `model_v4_sha256.txt`. |

---

## 11.2. Giải mã Các Tham số Chính trong `ai-engine/configs/model_config_v4.yaml`

| Khối cấu hình | Tham số tiêu biểu | Giá trị V4.6 | Ý nghĩa & Tác động nếu bạn thay đổi |
| :--- | :--- | :---: | :--- |
| `data` | `window_size` / `embargo_rows` | `12` / `12` | Cửa sổ 120s (`12 × 10s`) và vùng đệm cách ly 120s chống rò rỉ dữ liệu. |
| `model` | `hidden_dim` / `num_heads` / `asinh_scale` | `64` / `4` / `2.5` | Kích thước ẩn 64, 4 đầu GAT, nén mượt `asinh` (giảm `asinh_scale` nén mạnh outlier hơn). |
| `model.scoring` | `eq_weight` / `forecast_weight` / `cond_weight` / `topk_pool` | `0.62` / `0.08` / `0.30` / `2` | Tỷ trọng 3 đầu chấm điểm & Top-2 pooling (đừng đổi `topk_pool` thành `8` kẻo pha loãng lỗi CPU!). |
| `conformal_evt` | `alpha` / `tail_quantile` / `safety_margin` | `0.003` / `0.88` / `1.05` | Giảm `alpha` → ngưỡng cao hơn (ít báo giả hơn, bắt chậm ~1 tick); tăng `alpha` → nhạy hơn. |
| `conformal_martingale` | `epsilon` / `drift_delta` / `base_log_threshold` / `min_consecutive` | `0.65` / `0.42` / `5.2` / `4` | Giảm `base_log_threshold` hoặc `min_consecutive` → bắt lỗi tàng hình nhanh hơn nhưng dễ tăng nhẹ FP. |
| `traffic_conservation` | `min_r2` / `z_threshold` / `min_consecutive` | `0.80` / `4.6` / `2` | Chỉ ghép các dịch vụ có $R^2 \ge 0.80$ (tự loại `registry`); yêu cầu 2 tick liên tiếp vượt `4.6σ`. |
| `log_intelligence` | `lookback_seconds` / `silent_fault_threshold` / `sim_threshold` | `30` / `3.5` / `0.50` | Cửa sổ truy vấn Loki 30s, ngưỡng báo lỗi log thầm lặng `3.5`, độ tương đồng trộn Drain `0.50`. |
| `predictive_health` | `history_seconds` / `oom_ram_floor_cliff_pct` / `max_horizon_seconds` | `240` / `88.0` / `600` | Nhìn lịch sử 4 phút, dự báo thời gian chạm trần OOM `88%` trong tầm nhìn 10 phút. |

---

## 11.3. Sổ tay Thực hành Lệnh A → Z (Tái lập 100% Kết quả)

```bash
# 0. Kích hoạt môi trường ảo Python của dự án (hoặc truyền PYTHON=.venv/bin/python trước lệnh make)
source .venv/bin/activate

# 1. Chạy toàn bộ 102 unit & regression tests (offline, ~10 giây, không cần Kubernetes!)
.venv/bin/pytest tests/chaos/ -v

# 2. Huấn luyện lại từ đầu AI Engine V4.6 + hiệu chuẩn Conformal/Martingale/Conservation (~5 phút trên CPU)
PYTHON=.venv/bin/python make ai-train-v4

# 3. Chạy lại toàn bộ Benchmark 1–3 (6 phương pháp + Ablation + 5 bài Stress-Test)
.venv/bin/python ai-engine/evaluation/benchmark_suite.py --output experiments/processed/benchmark_v46_final.json

# 4. Chạy lại Benchmark công khai quốc tế RCAEval (69 sự cố đa phương thức)
.venv/bin/python ai-engine/evaluation/rcaeval_benchmark.py \
  --datasets RE2-OB RE2-SS RE2-TT RE3-OB --max-per-fault 3 \
  --output experiments/processed/benchmark_rcaeval_v46_final.json

# 5. Vẽ lại toàn bộ 6 biểu đồ độ phân giải 200 DPI vào experiments/reports/figures/
.venv/bin/python ai-engine/evaluation/generate_thesis_plots.py

# 6. Chạy AI Engine V4.6 thời gian thực (khi 3 cụm k3d đang chạy: make status)
#    Mở Grafana: http://localhost:3000 (Dashboard 01 Panels 7–10) & Metrics: http://localhost:9108/metrics
PYTHON=.venv/bin/python AI_METRICS_HOST=0.0.0.0 make ai-run-v4

# 7. Chạy chiến dịch tiêm lỗi tàng hình & đối kháng LIVE trên 3 cụm k3d + chấm điểm 8 phương pháp
.venv/bin/python tests/chaos/run_stealth_faults.py \
  --config ai-engine/configs/model_config_v4.yaml \
  --scenarios benign_flash_ramp stealth_cpu_miner stealth_subtle_db_contention stealth_dual_simultaneous \
  --output experiments/raw/my_live_demo_run
.venv/bin/python ai-engine/evaluation/stealth_eval.py \
  experiments/raw/my_live_demo_run --settle 30 \
  --output experiments/processed/my_live_demo_eval.json
```

---

# Chương 12: Cẩm nang Bảo vệ Đồ án — 15 Câu hỏi Hóc búa của Hội đồng & Cách Trả lời Đỉnh cao

Đọc kỹ và tập trả lời 15 câu này trước buổi bảo vệ — **95% câu hỏi của giảng viên phản biện đều rơi vào đây!**

### Câu 1: *"Tại sao em phải dùng AI phức tạp vậy? Chỉ cần viết luật PromQL (`CPU > 85%`, `Latency > 500ms`) hay thống kê 3-Sigma không đủ sao?"*
> **Trả lời:** Thưa thầy/cô, em đã thực nghiệm đối chứng trực tiếp trên cùng 3 cụm Kubernetes thật (`run03`, `run04`, `run05`) và bộ benchmark quốc tế RCAEval. Luật tĩnh và thống kê 3.5-Sigma thất bại ở **3 loại sự cố thực tế**:
> 1. **Lỗi tàng hình dưới ngưỡng SLO** (`CPU 34%`, `DB 107ms`, `RAM 69.5%`, 0 dòng log lỗi): Luật tĩnh và V3 bỏ sót gần hết (`0/5` đến `1/5`), còn V4.6 bắt **`5/5 (100%)`** nhờ `Conformal Test Martingale`.
> 2. **Lỗi bảo toàn lưu lượng HTTP 200 OK** (bão khuếch đại 5× và hố đen rớt `-96%` QPS): mọi luật tĩnh/thống kê/autoencoder đều mù 100%, chỉ V4.6 bắt được nhờ `GraphTrafficConservationModel`.
> 3. **Hệ thống microservices lớn bị lan truyền domino:** Trên Train Ticket 41 dịch vụ (RCAEval), luật 3-Sigma **sụp đổ xuống `22.2%` AC@1**, còn V4.6 đạt **`83.3%` AC@1 và `100%` AC@3**.

### Câu 2: *"Em chỉ huấn luyện AI trên dữ liệu bình thường, không có nhãn lỗi — làm sao nó nhận diện được lỗi?"*
> **Trả lời:** Em dùng phương pháp **Học Tự Giám Sát (*Self-Supervised Learning*)**: mạng `MC-STGAT` học "phương trình cân bằng khỏe mạnh" của hệ thống (biết với mức tải `QPS` và trạng thái các dịch vụ hàng xóm hiện tại, thì CPU/RAM/độ trễ của dịch vụ này *đáng lẽ* phải bằng bao nhiêu). Khi xảy ra bất kỳ lỗi nào — kể cả lỗi mới chưa từng xuất hiện — trạng thái quan sát sẽ **lệch khỏi cân bằng kỳ vọng**, tạo ra điểm bất thường lớn và $p$-value Conformal siêu nhỏ. Nhờ vậy hệ thống không cần hàng nghìn nhãn lỗi mà vẫn phát hiện được cả lỗi lạ (*novel faults*).

### Câu 3: *"Mô hình có bị Data Leakage (rò rỉ dữ liệu) khi chia Train/Validation không?"*
> **Trả lời:** Tuyệt đối không ạ. Trong `train_v4.py`, em chia tập ở mức **chu kỳ đồng bộ theo khối 60 bước (*Blocked Split*)** kèm **vùng đệm cách ly *Embargo = 12 bước* (đúng bằng kích thước cửa sổ trượt)** ở hai bên mỗi khối Validation, và kiểm chứng tự động `train_timestamps ∩ val_timestamps = ∅` (**0 timestamp chồng lấn**). Mọi thống kê chuẩn hóa (`entity_baselines.json`), `slo_guards`, tỷ lệ bảo toàn lưu lượng và phép tăng cường dữ liệu đều **chỉ chạy trên tập Train**. Hiệu chuẩn Conformal-EVT & Martingale chỉ chạy trên tập Val tách rời, và đánh giá cuối cùng chạy trên **896 chu kỳ Held-Out + 5 chiến dịch tiêm lỗi live + 69 ca RCAEval** mà mô hình chưa từng nhìn thấy.

### Câu 4: *"Sao em không dùng Transformer lớn (TimeGPT/PatchTST) hay gọi API ChatGPT/LLM Agent cho 'hiện đại'?"*
> **Trả lời:** Có 3 lý do kỹ thuật thực tiễn: (1) Hệ thống giám sát phải chạy **thời gian thực** với độ trễ thấp trên máy trạm CPU thông thường (không GPU) — mạng `MC-STGAT` chỉ có **`209,581` tham số (`850 KB`)**, chạy trọn 6 dịch vụ chỉ **`6.0 ms/chu kỳ`** (dùng `< 0.1%` ngân sách 10s), trong khi LLM/Foundation model tốn vài giây và cần GPU đắt tiền; (2) Gọi API LLM ra ngoài gây **rủi ro rò rỉ dữ liệu vận hành** và có nguy cơ **ảo giác bịa lệnh (*hallucination*)** khi gợi ý sửa lỗi; còn `RunbookRAGAdvisor` cục bộ TF-IDF của em chạy `< 1 ms`, tất định 100%, bám sát đúng tài liệu `docs/runbooks/` của hệ thống; (3) Ta vẫn có thể mở rộng thêm *Local Small LLM* làm lớp tóm tắt ngôn ngữ tự nhiên ở hướng phát triển tương lai.

### Câu 5: *"Tại sao AI V4.6 lại không bị 'rò rỉ sai số sang RAM' và 'đuôi phục hồi 14.33%' như AI V3?"*
> **Trả lời:** Ở V3, Autoencoder nhận cả 8 chỉ số của dịch vụ $i$ làm đầu vào để tái tạo chính nó trong 12 bước → khi `5xx` bùng nổ, sai số nén qua bottleneck lan sang cột RAM (`×47,240`) và giữ lịch sử lỗi suốt 120s. Ở V4.6, em thiết kế **Structural Causal Equilibrium Head (`eq_head`)**: đầu vào cho thực thể $i$ **tuyệt đối loại trừ toàn bộ 7 chỉ số sức khỏe của chính $i$** (chỉ nhìn `qps` của $i$ và các hàng xóm $j \ne i$, kết hợp nén mượt `asinh`). Em đã chứng minh bằng unit test: nhiễu `5xx = +10` làm thay đổi đầu ra `mu_eq` đúng `4.47e-8` (**0% rò rỉ**!), và ngay khi lỗi được sửa, hiệu `target - mu_eq` về 0 lập tức, cắt đuôi phục hồi **21.4×** (từ `14.33%` xuống `0.67%`).

### Câu 6: *"Tại sao hệ thống cần tới 6 trụ cột + 2 mở rộng? Có bị làm quá phức tạp (*over-engineered*) không?"*
> **Trả lời:** Mỗi trụ cột giải quyết đúng 1 bài toán không thể thay thế và đều được chứng minh bằng **Nghiên cứu Cắt bỏ (*Ablation Study*)**:
> - Bỏ `eq_head` → mất `11/36` lỗi & `4/4` CPU.
> - Bỏ `Top-K Pooling` → rớt xuống `0/36`.
> - Bỏ `Martingale + Traffic Conservation` → rớt từ `100%` (`5/5` & `3/3`) xuống `20%` & `0%` trên lỗi tàng hình live.
> - Bỏ `Trace Causal Graph` trên RCAEval 41 dịch vụ → rớt từ `83.3%` xuống `16.7%` AC@1.
> - Bỏ `Drain Log` → mù 100% trước lỗi log thầm lặng (`Silent Log-Only Fault`).
> - Bỏ `Proactive Forecaster` → không có cảnh báo sớm `Time-to-OOM` (`+20s` trước V3).

### Câu 7: *"Khi scale pod từ 1 lên 5 pod, hoặc thêm cụm Cloud mới (GCP) / microservice mới, có phải huấn luyện lại AI không?"*
> **Trả lời:** **Không cần train lại!** Nhờ 3 thiết kế bất biến: (1) 8 đặc trưng dùng phép toán bất biến theo số pod (`max by`, `histogram_quantile`, `rate`); (2) `MC-STGAT` không có bảng tra tên dịch vụ cố định, mọi nút chia sẻ trọng số và được train bằng xáo trộn hoán vị + node dropout 15% nên chạy được với $N$ thực thể bất kỳ; (3) Dịch vụ mới tự động hiệu chuẩn Z-score online qua 30 mẫu khỏe (`entity_baselines.runtime.json`) và tự kế thừa phân phối Conformal-EVT toàn cục ($\tau = 5.5315$). Tuy nhiên, riêng `GraphTrafficConservationModel` cần thu thập dữ liệu bình thường của dịch vụ mới để học tỷ lệ $r_{i,j}$ (em cũng ghi rõ đây là hướng mở rộng tự thích ứng online trong mục giới hạn).

### Câu 8: *"Nếu đang chạy mà lượng khách tăng vọt gấp 5–10 lần (Flash Sale / Flash Crowd), AI có báo động giả ầm ĩ không?"*
> **Trả lời:** Em đã kiểm chứng khắc nghiệt trên **cả 2 mặt trận**: (1) Trên tập held-out `flash_run04` (**100 user, `1,160 QPS`**, 337 chu kỳ), V4.6 đạt **`0/337` báo động giả và `0/337` cảnh báo sớm OOM giả** (trong khi 3.5-Sigma dính 9 FP, Mahalanobis 11 FP, V2 cũ 26 FP); (2) Trên cụm live thật **`run05` (`benign_flash_ramp`: tăng đột biến 4.4× từ `94 → 382 QPS`)**, V4.6 đạt **`0/7` FP và `0` EW giả**; (3) Trên unit test mô phỏng **Flash Crowd `100×`**, định luật bảo toàn lưu lượng cặp vẫn đạt **`0` vi phạm** vì tỷ lệ $q_i / q_j$ hoàn toàn bất biến tỷ lệ!

### Câu 9: *"Làm sao em chắc chắn thuật toán không bị 'học tủ' (*overfit*) vào duy nhất ứng dụng TeaStore?"*
> **Trả lời:** Em đã đánh giá nguyên bản thuật toán **MC-CausalRCA + Online Drain** không hề tinh chỉnh lại trên bộ benchmark công khai quốc tế **RCAEval (ASE'24 / WWW'25)** gồm **69 sự cố đa phương thức** của 3 ứng dụng hoàn toàn xa lạ: Online Boutique (11 dịch vụ Go/C#/Node), Sock Shop (13 dịch vụ), và Train Ticket (**41 dịch vụ** Spring Boot). Kết quả đạt **`87.0%` AC@1 (`97.1%` AC@3, `MRR 0.9191`)**, vượt luật tĩnh `+23.2%` tổng thể và `+61.1%` trên Train Ticket 41 dịch vụ!

### Câu 10: *"Conformal Prediction và Conformal Test Martingale khác gì nhau? Tại sao cần cả hai?"*
> **Trả lời:** `Conformal-EVT` là kiểm định **đơn bước cực trị** ($\alpha = 0.003$, $\tau = 4.70–5.53$): nó bắt cực nhanh các sự cố rõ rệt (WAN 200ms, HTTP 5xx, DB Lock nặng) trong 16–32 giây với bảo đảm toán học chặn chặt báo động giả. Còn `Conformal Test Martingale` là kiểm định **tích lũy tuần tự theo thời gian** dựa trên Bất đẳng thức Ville: nó gom nhiều chu kỳ có $p$-value ở mức vừa ($p \in [0.004, 0.045]$) liên tiếp $\ge 4$ lần để bắt gọn các lỗi tàng hình dưới ngưỡng SLO (34% CPU, 107ms DB) mà không phải hạ thấp ngưỡng đơn bước. Hai cơ chế bổ trợ nhau hoàn hảo!

### Câu 11: *"Nếu Grafana Loki hoặc Grafana Tempo bị sập trong lúc vận hành thì AI Engine có bị chết theo không?"*
> **Trả lời:** **Không ạ!** Cả `LokiLogClient` (timeout 2.5s) và `TempoTraceAnalyzer` (ngân sách tối đa 4s/chu kỳ) đều có cơ chế **suy giảm nhẹ nhàng (*graceful degradation*)**: nếu Loki mất kết nối, AI ghi `ai_loki_query_ok = 0` và vẫn phát hiện + RCA bằng Metrics + Traces; nếu Tempo mất span hoặc sập, AI ghi `ai_tempo_query_ok = 0`, tự dùng cấu trúc đồ thị mặc định `DEFAULT_SERVICE_PRIOR_EDGES` và quy tắc vật lý `client_latency_p95 - server_latency_p95` để tiếp tục chẩn đoán. Chỉ khi **Prometheus (nguồn metric chính)** lỗi hoặc thiếu thực thể bắt buộc, AI mới báo `UNKNOWN` chứ tuyệt đối không báo `HEALTHY` giả!

### Câu 12: *"Tại sao dự báo OOM (Trụ cột 5) không bị đánh lừa bởi chu kỳ dọn rác răng cưa của JVM?"*
> **Trả lời:** Vì 3 lớp bảo vệ: (1) Em dùng đặc trưng `ram_floor_2m_pct` (giá trị đáy 120s) kết hợp ước lượng phi tham số **Theil-Sen** và kiểm định đơn điệu **Mann-Kendall ($Z \ge 2.2$)** — răng cưa JVM lên rồi tụt nên độ dốc sàn $\approx 0$ và không đơn điệu; (2) Với chế độ bắt nhanh `GC-thrashing heap pinning`, hệ thống đòi hỏi đỉnh RAM bị ghim cứng $\ge 75\%$ suốt 3 chu kỳ liền *đồng thời* tốc độ dừng GC leo thang $\ge 0.035\text{ s/s}$; (3) Có cổng nhận thức tải `is_flash_qps_surge` chặn cảnh báo nhầm Young-Gen GC lúc tăng tải đột biến. Kết quả đạt **`0/896` (0.000%) cảnh báo sớm giả** và bắt sớm Memory Leak thật **+20 giây trước AI V3**!

### Câu 13: *"Nếu cùng một lúc có 2 dịch vụ trên 2 đám mây khác nhau đều gặp sự cố thì AI xử lý thế nào?"*
> **Trả lời:** Đây chính là kịch bản đối kháng **`stealth_dual_simultaneous` ở chiến dịch live `run05`**! Trong đó `aws:teastore-recommender` bị Blackhole (`0.1 QPS`) và `azure:teastore-persistence` bị Amplification (`192 QPS`) **cùng lúc**. Nhờ `GraphTrafficConservationModel` dùng **đồng thuận trung vị Byzantine** (chịu hỏng đến 50% số hàng xóm) và `causal_rca` quét bổ sung trường **`co_active_entities`**, V4.6 phát hiện và định vị chính xác **đồng thời cả hai thủ phạm xuyên đám mây** (`all_targets_localized = true`) với 0 hàng xóm bị đổ lỗi nhầm!

### Câu 14: *"Em nói `Drift Monitor` theo dõi trôi phân phối — lỡ hệ thống đang bị sự cố kéo dài thì nó có tưởng đó là 'trôi phân phối bình thường' rồi tự tắt cảnh báo không?"*
> **Trả lời:** **Tuyệt đối không!** Cả `AdaptiveConformalDriftMonitor` lẫn `LogAnomalyAnalyzer` đều có **Cổng An toàn Chống Tự Nhiễm (*Incident Safety Gate / Anti-Self-Poisoning Gate*)**: hễ đang có bất kỳ cờ sự cố nào (`conformal`, `martingale`, `traffic_conservation`, `silent_log`) hoặc `response_healthy == False`, bộ cập nhật baseline **đóng băng hoàn toàn** (đã có unit test `test_drift_monitor_freezes_during_incidents` và `test_drain_template_mining_and_anti_poisoning` kiểm chứng).

### Câu 15: *"Hạn chế trung thực nhất của hệ thống hiện tại và hướng phát triển tiếp theo là gì?"*
> **Trả lời:** *(Hội đồng RẤT thích sinh viên trung thực khoa học!)* Hệ thống còn 4 giới hạn đã ghi nhận rõ trong báo cáo:
> 1. **Môi trường lab 3 cụm `k3d` trên 1 máy chủ vật lý:** Dùng chung CPU/RAM host và giả lập WAN bằng `tc/netem`, nên TTD có dao động cỡ $\pm 1$ chu kỳ (`10s`).
> 2. **Định vị 1 phía WAN trên topology 3 cụm:** Vì chỉ có 1 liên kết xuyên cloud duy nhất (`aws ↔ azure`), trễ WAN làm chậm đúng liên kết đó nên chưa có đường thứ 3 để minh oan từng phía cloud (cần $\ge 3$ spoke cloud như mô hình 4 cụm).
> 3. **Đuôi phục hồi ngoại tuyến cực nhỏ (`0.67%` = 2/300 mẫu held-out):** Do độ trễ tự nhiên của hàm `rate([1m])` trong Prometheus (dù đã giảm `21.4×` so với V3 và đạt `0.00%` trên toàn bộ live `run03`–`run05`).
> 4. **Hướng mở rộng:** Đóng gói container triển khai AI Engine V4.6 trực tiếp trên cụm `hub-k3d` (Phase 5), học trực tuyến tỉ lệ bảo toàn lưu lượng cho dịch vụ hoàn toàn mới, và tích hợp vòng phản hồi kỹ sư (*Active Feedback Loop*) + *Local Small LLM*.

---

# Phụ lục A: Từ điển 45 Thuật ngữ AI & AIOps (A–Z)

| Thuật ngữ | Giải thích ngắn gọn, dễ nhớ |
| :--- | :--- |
| **Ablation Study** | Nghiên cứu cắt bỏ: tắt từng thành phần của mô hình để đo xem thành phần đó thực sự đóng góp bao nhiêu. |
| **AC@k (Accuracy@k)** | Tỷ lệ % sự cố mà AI xếp đúng thủ phạm thật vào Top-$k$ danh sách nghi phạm (AC@1 = đoán trúng ngay hạng #1). |
| **ACI (Adaptive Conformal Inference)** | Phương pháp cập nhật mềm mức ý nghĩa $\alpha_t$ theo thời gian để đối phó dịch chuyển phân phối (NeurIPS 2021). |
| **AIOps** | *AI for IT Operations* — dùng AI tự động phát hiện sự cố, tìm nguyên nhân gốc và gợi ý khắc phục cho hệ thống CNTT. |
| **Anomaly Detection** | Phát hiện bất thường — tìm ra hành vi lệch khỏi trạng thái hoạt động bình thường. |
| **Anti-Self-Poisoning** | Chống tự nhiễm độc: không cho phép dữ liệu lỗi chui vào làm bẩn baseline bình thường. |
| **`asinh` Compression** | Phép nén $s\cdot\operatorname{asinh}(z/s)$: giữ gần tuyến tính quanh 0 nhưng nén logarit các giá trị ngoại lai cực lớn, có hàm ngược chính xác. |
| **Autoencoder (AE)** | Mạng nơ-ron nén đầu vào rồi tái tạo lại chính nó (kiến trúc của V3 cũ; dễ mắc lỗi rò rỉ tái tạo và đường tắt đồng nhất). |
| **Backpropagation** | Thuật toán lan truyền ngược sai số bằng đạo hàm để cập nhật trọng số mạng nơ-ron trong lúc huấn luyện. |
| **BARO** | Thuật toán RCA đo độ dịch chuyển bền vững (median/IQR) kết hợp thứ tự thời điểm khởi phát (*ESEC/FSE 2024*). |
| **Blocked Split + Embargo** | Chia tập Train/Val theo từng khối thời gian liền mạch kèm vùng đệm bỏ trống giữa ranh giới để chặn 100% rò rỉ dữ liệu. |
| **Byzantine-Robust Median** | Lấy trung vị của nhiều phiếu dự đoán từ các hàng xóm — vẫn đúng ngay cả khi gần một nửa số hàng xóm bị hỏng hoặc đưa số liệu sai! |
| **Cascading Failure** | Hiệu ứng domino: dịch vụ phía sau chậm/lỗi làm các dịch vụ gọi nó ở phía trước cũng chậm/lỗi theo. |
| **Causal Personalized PageRank** | Biến thể PageRank đi dọc đồ thị gọi `caller -> callee` để dồn điểm trách nhiệm về dịch vụ gốc bị nghẽn thật sự. |
| **Concept Drift** | Trôi phân phối: quy luật "bình thường" của hệ thống thay đổi dần theo thời gian (vd. sau nâng cấp phần mềm). |
| **Conformal Prediction** | Khung thống kê tạo $p$-value có bảo đảm tỷ lệ báo động giả trên mẫu hữu hạn mà **không cần giả định phân phối chuẩn**. |
| **Conformal Test Martingale** | Kiểm định tuần tự dạng "đặt cược công bằng" (Vovk–Fedorova) tích lũy nhiều $p$-value trung bình liên tiếp để bắt lỗi tàng hình. |
| **Conv1d (Causal)** | Mạng tích chập 1 chiều trượt trên chuỗi thời gian, chỉ nhìn quá khứ (không nhìn tương lai). |
| **Cosine Similarity** | Đo góc giữa 2 vector (từ `-1` đến `+1`); gần `+1` nghĩa là 2 sự cố có hình dạng dấu vân tay rất giống nhau. |
| **Counterfactual Attribution** | Quy gán phản thực: trả lời câu hỏi *"Nếu đặc trưng $k$ trở về bình thường thì mức độ lỗi giảm bao nhiêu?"*. |
| **Data Leakage** | Rò rỉ thông tin từ tập kiểm thử vào tập huấn luyện — làm kết quả đánh giá bị ảo, không tin cậy được. |
| **Drain** | Thuật toán khai phá mẫu log trực tuyến bằng cây tiền tố cố định 3 tầng (*ICWS 2017*), chạy $O(1)$ mỗi dòng log. |
| **Early Stopping** | Dừng huấn luyện sớm khi `Val Loss` không còn cải thiện để tránh học vẹt (*Overfitting*). |
| **Endogenous vs Exogenous** | Biến **ngoại sinh** (`qps` — tải do người dùng bên ngoài đưa vào) vs Biến **nội sinh** (CPU, RAM, độ trễ, 5xx — phản ứng bên trong dịch vụ). |
| **EVT / POT / GPD** | Lý thuyết Giá trị Cực trị (*Extreme Value Theory*), *Peaks-Over-Threshold* dùng phân phối *Generalized Pareto* để ngoại suy đuôi hiếm. |
| **Flash Crowd** | Lưu lượng người dùng bình thường đột ngột tăng gấp nhiều lần (vd. giờ mở bán Flash Sale). |
| **FPR (False Positive Rate)** | Tỷ lệ báo động giả trên tổng số chu kỳ bình thường. |
| **GAT (Graph Attention Network)** | Mạng nơ-ron đồ thị dùng cơ chế Attention để mỗi nút tự học mức độ ảnh hưởng từ các nút hàng xóm. |
| **GRU (Gated Recurrent Unit)** | Mạng nơ-ron hồi quy nhẹ hơn LSTM nhưng giữ trí nhớ chuỗi thời gian rất hiệu quả. |
| **Held-Out Set** | Tập dữ liệu kiểm tra độc lập hoàn toàn, tuyệt đối không dùng để huấn luyện hay chọn tham số. |
| **Heteroscedastic NLL** | Hàm mất mát cho phép mô hình dự đoán cả trung bình $\hat{\mu}$ lẫn độ bất định $\hat{\sigma}$ riêng cho từng điểm dữ liệu. |
| **Jensen-Shannon Divergence** | Thước đo đối xứng trong `[0, 1]` đo sự khác biệt giữa 2 phân bố xác suất (dùng cho phân bố mẫu log). |
| **LOFO (Leave-One-Feature-Out)** | Lần lượt che đi 1 đặc trưng và dùng các đặc trưng còn lại dự đoán nó để phát hiện phá vỡ tương quan đa biến. |
| **Mann-Kendall Test** | Kiểm định thống kê phi tham số kiểm tra xem chuỗi số có xu hướng tăng/giảm đơn điệu có ý nghĩa hay không. |
| **MRR (Mean Reciprocal Rank)** | Trung bình nghịch đảo thứ hạng của đáp án đúng ($\frac{1}{N}\sum 1/\text{rank}_i$, tối đa `1.0`). |
| **Multimodal AIOps** | Kết hợp đồng thời cả 3 trụ cột dữ liệu quan sát: **Metrics** (chỉ số) + **Logs** (nhật ký) + **Traces** (dấu vết phân tán). |
| **OOD (Out-of-Distribution)** | Dữ liệu rơi ra xa ngoài miền phân phối từng gặp khi huấn luyện. |
| **Permutation Equivariance** | Bất biến hoán vị: đảo thứ tự danh sách dịch vụ ở đầu vào thì đầu ra cũng đảo đúng tương ứng, giá trị không đổi! |
| **PR-AUC / ROC-AUC** | Diện tích dưới đường cong Precision–Recall và đường cong ROC (đo khả năng phân tách bình thường vs lỗi trên mọi ngưỡng). |
| **RAG (Retrieval-Augmented Generation)** | Truy hồi tài liệu liên quan (ở đây là Runbook vận hành thật) để tạo hướng dẫn khắc phục có căn cứ, không bịa đặt. |
| **RCA (Root Cause Analysis)** | Phân tích & khoanh vùng nguyên nhân gốc rễ (tìm đúng dịch vụ và cơ chế gây lỗi). |
| **Self-Supervised Learning** | Học tự giám sát: tự tạo mục tiêu dự đoán từ chính dữ liệu không nhãn (dữ liệu bình thường). |
| **Shannon Surprise Bits** | $-\log_2(p)$: đổi $p$-value thành đơn vị "bit bất ngờ" trực quan (càng nhiều bit, sự kiện càng cực hiếm). |
| **Theil-Sen Slope** | Trung vị độ dốc của mọi cặp điểm — ước lượng xu hướng siêu bền vững, miễn nhiễm với nhiễu và răng cưa. |
| **Zero-Shot Generalization** | Khả năng chạy tốt ngay lập tức trên thực thể/hệ thống mới mà không cần huấn luyện lại. |

---

> **Tài liệu liên quan trong dự án:**
> - Tóm tắt vận hành & bảng chỉ số nhanh: [`ai-engine/README.md`](../ai-engine/README.md)
> - Báo cáo thực nghiệm chi tiết & 6 biểu đồ đồ án: [`experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md`](../experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md)
> - Quyết định kiến trúc AIOps: [`docs/architecture/decisions/ADR-0013-why-ai-anomaly-detection-and-rca.md`](architecture/decisions/ADR-0013-why-ai-anomaly-detection-and-rca.md)
> - Tổng quan nền tảng & hạ tầng 3 cụm: [`README.md`](../README.md)
