# Báo cáo: AI Engine trên lab 3 cụm với người dùng ngẫu nhiên (model v2 → v3)

Ngày: 2026-11-27 · Branch `AI` (chưa push) · Lab: 3 cụm k3d (hub, aws, azure) trên một host 16 vCPU / 12 GiB,
netem nền `delay 10ms 2ms loss 0.1%`. aws chạy webui, auth, image, recommender, registry; azure chạy persistence
và MariaDB.

Mọi con số dưới đây lấy từ dữ liệu thô trong `experiments/raw/` và manifest trong `experiments/manifests/`.
Đây là **một lab mô phỏng trên một máy**, không phải cloud thật. Mỗi phép thử chạy một lần (không lặp nhiều seed),
nên chênh lệch cỡ một chu kỳ 10 s giữa hai model nằm trong nhiễu.

## 1. Tóm tắt

| Câu hỏi | Kết quả |
|---|---|
| v2 có bị người dùng ngẫu nhiên "lừa" không? | **Có.** Ở pha *bot_flash* (bot + đám đông đột biến), v2 báo động giả 35 chu kỳ / 2 đợt (run01) và 47 chu kỳ / 5 đợt (run02) trong khi người dùng không hề bị ảnh hưởng (p95 ≤ 526 ms, 0 lỗi). |
| Nguyên nhân | QPS của persistence lên 590–924 QPS, dữ liệu train v2 tối đa 123 QPS. z-score tuyến tính của QPS bão hòa (±10), dù QPS được coi là biến ngoại sinh, vẫn đẩy MSE vượt ngưỡng. |
| Cách sửa (v3) | Train thêm dữ liệu random-users sạch của lab 3 cụm (đã cắt các cửa sổ sự cố thật) + biến đổi `log1p` cho QPS. Ngưỡng 1.6 chọn bằng replay sweep. Đối chứng cho thấy **dữ liệu mới là thứ sửa báo động giả**; log1p giữ độ nhạy với lỗi cpu (mục 6.3). |
| v3 có hết báo động giả không? | **Có, trên held-out.** Flash crowd run04 (100 user, persistence 1160 QPS, cao hơn mọi dữ liệu train): v2 **26** chu kỳ báo động giả / 3 đợt, v3 **0**. Workday run03: cả v2 và v3 0. Mọi sự cố thật (4/4) đều bị bắt, ~21–32 s. |
| v3 có mất khả năng phát hiện lỗi không? | Không. Live 3 cụm: 2/2 lỗi WAN + 5/5 lỗi dịch vụ PASS, RCA đúng, **0 cảnh báo ở mọi pha hồi phục**, giống v2. Replay trên 26 lỗi cũ (4 cụm): 24/26 phát hiện, 23 khoanh vùng, y hệt v2. |
| Còn hạn chế nào? | Có, xem mục 8 (WAN 3 cụm không biết phía nào, TeaStore OOM ở 512 Mi, v.v.). |

## 2. Dữ liệu (dữ liệu thô bất biến, mỗi run có manifest)

| Experiment ID | Vai trò | Nội dung chính |
|---|---|---|
| `20261112_teastore_normal-baseline_run02` | Train v2 và v3 | 4 giờ tải đều trên lab 4 cụm cũ |
| `20261127_teastore_random-users_run01` | Test FP của v2 (live); phần sạch là dữ liệu train v3 | profile *default*, seed 20261127, tối đa 60 user, 65 693 request |
| `20261127_teastore_random-users_run02` | Test FP của v2 (live); held-out cho v3 sơ bộ; phần sạch là dữ liệu train v3 | seed 20261128, tối đa 80 user, 71 833 request |
| `20261127_teastore_random-users-workday_run03` | **Held-out cho v2, v3 và bản đối chứng** | profile *workday* (chưa model nào thấy), seed 20261129, tối đa 80 user, 73 839 request; v2 và v3 chạy live song song |
| `20261127_teastore_random-users-flash_run04` | **Held-out flash crowd** cho v2, v3, bản đối chứng | profile *default*, seed 20261130, tối đa 100 user (cao hơn mọi dữ liệu train); 3 detector song song |
| `20261127_teastore_fault-campaign-3c_run01/run02` | Lỗi tiêm, detector v2 live | WAN aws/azure (run01), 5 lỗi dịch vụ (run02) |
| `20261127_teastore_fault-campaign-3c-v3_run01..03` | Lỗi tiêm, detector v3 live | WAN (run01), dịch vụ (run03); run01-service và run02 bị dừng do recommender OOM (mục 7) |

Dữ liệu dẫn xuất (mỗi thư mục có `provenance.json` ghi run nguồn, hash đầu vào/đầu ra và các bước biến đổi):
`experiments/processed/<run>_clean/` do `scripts/build_clean_training_set.py` tạo: bỏ các dòng collector trong
[bắt đầu sự cố − 30 s, kết thúc sự cố + 180 s], với "sự cố" lấy **chỉ từ bản ghi của bộ sinh tải** (cửa sổ 10 s có
lỗi ≥ 5 % với ≥ 5 request, hoặc p95 ≥ 2000 ms). Không giá trị nào bị sửa.

## 3. Cách đánh giá "AI có bị lừa không"

* **Người dùng ngẫu nhiên** (`tests/locust/random_users.py`, bộ sinh tải stdlib, có seed): 7 persona (browser, buyer,
  clicker, bot không cookie, abandoner bỏ giỏ hàng, window_shopper xem ảnh, returning đăng nhập/đăng xuất), số user
  thay đổi theo đoạn 10–60 s. Profile *default* (mixed → buyers → bot_flash có đám đông đột biến → night) dùng cho
  train/test FP; profile *workday* (morning_ramp → login_storm → sale → image_heavy) giữ riêng, chưa dùng để train.
* **Sự thật nền (ground truth) lấy từ phía người dùng**, không từ detector: `scripts/analyze_detector_fp.py` đánh
  nhãn mỗi chu kỳ detector là *healthy / grey / degraded* theo bản ghi của bộ sinh tải (120 s nhìn lại). Một ALERT
  trên chu kỳ healthy là **báo động giả**; một sự cố người dùng thấy được (lỗi ≥ 5 % hoặc p95 ≥ 2 s) được tính là
  **phát hiện** nếu có ALERT trong vòng 60 s.
* **Replay** (`ai-engine/inference/replay_eval.py`) chạy lại dữ liệu collector qua từng model, chỉ phần model
  (không có logic hồi phục, SLO guard, probe của detector live), dùng để so sánh nhiều model trên cùng dữ liệu.

## 4. Chẩn đoán báo động giả của v2

| Run | Báo động giả (chu kỳ / đợt) | Tỷ lệ trên chu kỳ healthy | Entity | Pha | Sự cố thật phát hiện |
|---|---|---|---|---|---|
| run01 | 35 / 2 | 11.0 % | azure:teastore-persistence (35) | chỉ bot_flash | 3/3, ~22 s |
| run02 | 47 / 5 | 15.6 % | persistence (42), recommender (5) | chỉ bot_flash | 3/3, ~21.5 s |

Trong các đợt báo động giả, RCA của v2 chỉ ra `qps` của persistence: 590 QPS (run01) và 924 QPS (run02), trong
khi dữ liệu train v2 tối đa 123 QPS. Với chuẩn hóa z-score tuyến tính, QPS gấp 5–8 lần max train cho z bị kẹp ở
±10; trọng số "ngoại sinh" 0.15 chỉ áp dụng khi z < 3 nên ở đám đông đột biến QPS đóng góp với trọng số đầy đủ.
Người dùng trong lúc đó hoàn toàn khỏe (p95 ≤ 526 ms, 0 lỗi): **lưu lượng tăng không phải là lỗi**.

## 5. Model v3

Thay đổi (commit `16c38a7`, `43c4453`):

1. `ai-engine/models/feature_transforms.py`: biến đổi theo feature, khai báo trong config
   (`feature_transforms: {qps: log1p}`), lưu vào `entity_baselines.json` (khóa `__feature_transforms__`) để
   train, replay và detector live dùng **cùng một** biến đổi. Baseline v1/v2 không có khóa này nên không đổi.
   SLO guard vẫn học trên giá trị thô.
2. Dữ liệu train: normal-baseline_run02 + phần sạch của random-users run01 và run02 (52 344 cửa sổ train,
   1 626 cửa sổ validation tách rời, chia *blocked interleaved* có embargo, 0 cửa sổ chồng lấn).
3. Kết quả train (`ai-engine/models/saved_v3/training_report.md`): GRU best val loss 0.021341 (epoch 8),
   TCN 0.000049 (epoch 21), Isolation Forest 100 % val normal; ngưỡng thống kê 2.5017 (val p99 0.433, max 2.175);
   hiệu chuẩn likelihood verified (Brier 0.000208, ECE 0.0105, normal max 9.51 %, fault min 69.45 %).
4. Ngưỡng quyết định **1.6**, chọn bằng replay sweep trên dữ liệu tinh chỉnh (26 lỗi cũ của lab 4 cụm + run erratic;
   `experiments/processed/20261127_threshold-sweep_model-v3.json`):

| Ngưỡng | FP mẫu bình thường | Lỗi phát hiện | Khoanh vùng | Trung vị thời gian phát hiện |
|---|---|---|---|---|
| 2.5017 (train) | 3.69 % | 22/26 | 20 | 35.2 s |
| 2.0 | 4.81 % | 23/26 | 22 | 34.7 s |
| **1.6 (chọn)** | 5.29 % | **24/26** | **23** | **25.9 s** |
| v2 ở 1.6 (so sánh) | 7.14 % | 24/26 | 23 | 25.5 s |

Ngưỡng 2.5017 bỏ sót cả hai lỗi cpu. FP ở bảng này là trên dữ liệu tinh chỉnh cũ (lab 4 cụm, gồm cả pha hồi phục),
không phải held-out.

Kiểm tra sơ bộ trước khi train bản cuối: v3 sơ bộ (train **không** có run02) replay trên phần sạch của run02:
**0/291** mẫu báo động ở ngưỡng 1.6, 2.0 và 2.4628 (max-MSE p99 0.338), so với v2 **47/291** (5 đợt, p99 3.76).

## 6. Kết quả held-out

### 6.1 Workday run03 (live, v2 và v3 song song trên cùng tải)

| | Báo động giả (306 chu kỳ healthy) | Sự cố thật phát hiện | Thời gian tới ALERT đầu |
|---|---|---|---|
| v2 live | **0** | 3/3 | 22.1 / 22.1 / 32.0 s |
| v3 live | **0** | 3/3 | 22.1 / 22.1 / 32.0 s |

3 sự cố là thật, không tiêm: teastore-auth bị OOM-kill 2 lần trong *login_storm* (21:14:17Z, 21:18:07Z) và
teastore-webui khởi động lại trong *sale* (21:33:37Z). Theo pha, mọi ALERT của cả hai model đều nằm trên chu kỳ
grey/degraded; *morning_ramp* và *image_heavy* 0 ALERT.

Replay ngưỡng 1.6 trên cùng run:

| Model | Phần sạch (289 mẫu) | max-MSE p99 phần sạch | Toàn bộ (360 mẫu) |
|---|---|---|---|
| v2 | 0 báo động | 0.925 | 32 mẫu / 3 đợt (đúng 3 sự cố) |
| v3 | 0 báo động | **0.214** | 44 mẫu / 3 đợt |
| v3 không log (đối chứng) | 0 báo động | 0.213 | 38 mẫu / 3 đợt |

Giới hạn: profile *workday* có đỉnh thấp hơn đám đông đột biến (tối đa 56.5 rps) nên run03 **không** kiểm tra lại
trường hợp đã lừa v2. Vì vậy cần run04.

### 6.2 Flash crowd run04 (live, 3 detector song song, tối đa 100 user)

Đây là phép thử quyết định: cùng kiểu tải đã lừa v2 (bot + đám đông đột biến), seed mới 20261130, trần 100 user,
persistence lên tới **1160 QPS** (cao hơn mọi dữ liệu train: v2 tối đa 123, v3 tối đa 924).

| | Báo động giả (333 chu kỳ healthy) | Đợt | Sự cố thật phát hiện |
|---|---|---|---|
| v2 live | **26** (7.8 %): persistence 22, webui 3, recommender 1 | 3 | 1/1, 21.5 s |
| v3 live | **0** | 0 | 1/1, 21.5 s |
| v3 không log live | **0** | 0 | 1/1, 21.5 s |

24 báo động giả của v2 nằm trong *bot_flash*, 2 ở đầu *night* (đuôi của đám đông cuối). RCA của v2 lại chỉ
`qps` của persistence (lệch ×49) trong lúc người dùng khỏe (p95 tải ≤ 617 ms, 0 lỗi). Sự cố thật duy nhất là
recommender bị OOM-kill (container kết thúc 23:31:40Z, người dùng thấy HTTP 500 từ 23:31:34Z); cả ba detector bắt được sau 21.5 s.

Replay trên phần sạch (337 mẫu, ngưỡng 1.6):

| Model | Báo động | max-MSE p50 | p99 | max |
|---|---|---|---|---|
| v2 | 16 mẫu / 2 đợt | 0.116 | 3.483 | 3.828 |
| v3 | 0 | 0.012 | 0.660 | **1.173** (persistence) |
| v3 không log | 0 | 0.012 | 0.734 | 1.164 |

Biên an toàn của v3 ở đám đông 100 user là 1.17 so với ngưỡng 1.6, hẹp hơn nhiều so với run03 (0.71). Một đám đông
lớn hơn nữa có thể chạm ngưỡng; chưa thử (xem mục 8).

### 6.3 Đối chứng: log1p có cần không?

Bản đối chứng `model_config_v3_ablation_nolog.yaml`: cùng dữ liệu, cùng huấn luyện với v3, chỉ bỏ biến đổi log
(sàn QPS 5.0 như v2). Kết quả (`experiments/processed/20261127_ablation_log1p-qps_v3-vs-nolog.json`):

| | v3 (log1p) | v3 không log |
|---|---|---|
| Báo động giả held-out (run03 + run04, live và replay) | 0 | 0 |
| 40 lỗi đã ghi (lab 4 cụm + 3 cụm), phát hiện / khoanh vùng | **36 / 35** | 35 / 34 |
| Lỗi cpu (4 lần): ALERT đầu (s) | 78.0, 78.1, 78.7, 88.5 | 88.0, 78.1, 98.7, **bỏ sót** |
| Mẫu cảnh báo ở pha baseline/hồi phục (replay) | 62 / 546 | 62 / 546 |

Kết luận trung thực: **việc hết báo động giả là nhờ dữ liệu train mới** (lab 3 cụm, người dùng ngẫu nhiên), không
phải nhờ log1p. log1p chỉ giúp giữ độ nhạy với lỗi cpu (giả thuyết, chưa kiểm chứng: lỗi cpu làm thông lượng
recommender giảm, và trên thang log mức giảm ở QPS thấp rõ hơn). Bằng chứng còn nhỏ (4 lỗi cpu, mỗi lỗi một lần), nhưng không có phép đo nào cho thấy log1p
làm tệ hơn, nên giữ v3 có log1p.

## 7. Lỗi tiêm trên lab 3 cụm (live)

| Lỗi | v2 live: ALERT đầu (s) | v3 live: ALERT đầu (s) | RCA của v3 |
|---|---|---|---|
| Trễ WAN aws | 17.4 | 18.2 | `CROSS_CLOUD_WAN_DELAY aws->azure`, T_WAN 213 ms |
| Trễ WAN azure | 16.3 | 17.1 | `CROSS_CLOUD_WAN_DELAY aws->azure`, T_WAN 191 ms |
| cpu (recommender) | 78.7 | 88.5 | `aws:teastore-recommender max_pod_cpu_pct` |
| db_lock | 25.8 | 23.0 | `DATABASE_BOTTLENECK persistence -> MariaDB`, T_DB 350 ms |
| memory_leak (persistence) | 65.1 | 72.4 | `azure:teastore-persistence gc_pause_rate` |
| http_5xx (webui) | 22.5 | 19.3 | `aws:teastore-webui error_rate_5xx` |
| webui_outage | 42.3 (probe) | 49.1 (probe) | probe end-to-end thất bại (service dừng nên không còn telemetry cho model) |
| Pha hồi phục | 0 ALERT | **0 ALERT** | |

Mỗi model chỉ chạy một chiến dịch, nên chênh lệch một chu kỳ (10 s) là nhiễu. Runner WAN đánh FAIL cho RCA ở cả
v2 lẫn v3 **theo thiết kế**: lab 3 cụm chỉ có một đường cross-cloud (aws↔azure) nên trace chỉ biết *đường nào*
chậm, không biết *phía nào* gây chậm (mục 8).

Replay model-only trên các chiến dịch này (held-out với v3,
`experiments/processed/20261127_fault-campaign-3c_replay_v2-vs-v3.json`): cả hai 6/7 phát hiện và khoanh vùng
(webui_outage không phải tín hiệu của model). Replay cho v3 15 mẫu cảnh báo ở pha baseline/hồi phục so với 10 của v2
(phần dịch vụ 13 so với 8), chủ yếu ở đuôi sau `http_5xx`; nhưng replay không có logic hồi phục của detector, và **live v3 có 0 cảnh báo hồi phục**.

Sự cố khi chạy: ở `3c-v3_run01` (phần dịch vụ) và `run02`, JVM phụ của lệnh `FaultAgent stop` làm container
recommender vượt giới hạn 512 Mi (JVM chính đã dùng ~468 Mi lúc rảnh) và bị OOM-kill, runner dừng sau lỗi cpu.
Sửa ở `26eb7ec`: agent vốn tự dừng và giải phóng bộ nhớ đúng hạn, nên chỉ attach `stop` khi lỗi bị cắt sớm, và JVM
attach dùng cờ gọn. `run03` chạy sạch, recommender không khởi động lại.

## 8. Hạn chế và việc nên làm tiếp

1. **WAN 3 cụm không phân biệt được phía lỗi.** Với một đường aws↔azure, trễ ở phía aws hay azure cho cùng một
   trace; cần cloud thứ ba (hoặc probe một chiều) để khoanh vùng theo cloud như lab 4 cụm.
2. **webui_outage không phải tín hiệu của model**: service dừng thì không còn telemetry; bắt được nhờ probe
   end-to-end (cả v2 và v3).
3. **TeaStore OOM ở 512 Mi** là sự cố thật lặp lại trong mọi run. Số lần khởi động lại cuối phiên: image 6,
   auth 4, recommender 5 (2 lần trong số đó do JVM attach của runner lỗi, mục 7), cộng 1 lần webui; lần cuối của
   image, auth và recommender đều có lý do `OOMKilled`. Detector bắt được tất cả các lần người dùng thấy lỗi. Giới hạn **không** được nâng giữa chừng vì sẽ đổi phân bố
   feature RAM %. Khuyến nghị: nâng limit (vd. 768 Mi), thu lại dữ liệu bình thường, train lại.
4. Replay cho v3 nhiều mẫu đuôi sau lỗi hơn v2; live không thấy, nhưng mới có một chiến dịch.
   Mỗi phép thử chạy một lần; cần lặp nhiều seed để có khoảng tin cậy cho thời gian phát hiện.
   **Đám đông lớn hơn 100 user chưa thử**: biên của v3 ở run04 là 1.17 / 1.6. Nếu lưu lượng thật lớn hơn nhiều, nên
   thu thêm dữ liệu bình thường ở mức đó (tốt nhất sau khi nâng limit TeaStore) và train lại.
5. `tests/chaos/run_live.py` hàm `probe_slow_ms()` vẫn đọc `models/saved/threshold_config.json` (của v2).
6. Lab: robusta-runner và pyrra CrashLoopBackOff suốt các run (không nằm trên đường AI); Kyverno chưa cài.
7. `tests/scripts/test_task15_security_hardening_remediation.py` (yêu cầu non-root) chờ bạn quyết định; tôi không sửa.
8. **Detector triển khai vẫn dùng v2.** Muốn chuyển sang v3: chạy detector với
   `--config ai-engine/configs/model_config_v3.yaml` (trọng số `.pt` ở `ai-engine/models/saved_v3/` không commit,
   hash ở `model_v3_sha256.txt`). Việc chuyển để bạn quyết.

## 9. Commit (branch `AI`, chưa push)

| Commit | Nội dung |
|---|---|
| `b15eab9` | sửa deploy để lab 3 cụm chạy được end to end |
| `fd51a0f` | bộ sinh tải persona ngẫu nhiên, `analyze_detector_fp.py`, `build_clean_training_set.py` |
| `aeaddfe`, `c4b7758` | manifest random-users run01, run02 (v2 bị lừa ở bot_flash) |
| `16c38a7` | `feature_transforms.py` (log1p), config v3, dữ liệu run02 |
| `43c4453` | artifact model v3 (JSON; `.pt` không commit, có sha256), ngưỡng 1.6 |
| `f90b5c7` | chiến dịch lỗi 3 cụm với v2 live + replay v2/v3 |
| `f50b10d` | held-out workday run03 (v2 và v3 live), config đối chứng không log |
| `26eb7ec` | sửa runner lỗi dịch vụ (JVM attach `stop` làm recommender OOM) |
| `108fb7c` | chiến dịch lỗi 3 cụm với v3 live |
| `533958d` | held-out flash crowd run04 (3 detector live) + kết quả đối chứng log1p |
| (commit này) | báo cáo này |
