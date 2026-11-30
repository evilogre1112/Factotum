# Báo cáo Đánh giá Thực nghiệm (Factotum v1.2.0)

## Tóm tắt kết quả chính

Báo cáo tổng hợp kết quả kiểm thử Factotum v1.2.0 trên **20.064 câu** thuộc 3 bộ dữ liệu độc lập (nguồn số liệu chạy thực tế: [report_10000_20261130_185828.txt](report_10000_20261130_185828.txt), thời gian nạp RAM **`0,399 giây`** cho `122.812` cụm):

| Bộ kiểm thử | Quy mô | Câu gốc chưa xử lý (`KW-Rec`) | Đối chiếu chính (`KW-Rec`) | **Factotum v1.2.0 (`KW-Rec` / `All-KW` / `Ctx-F1`)** | Tốc độ (Trung vị / TB) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1. Văn bản chưa từng học (Held-out)** | 10.000 câu | 19,5% | Base-2g: 87,0% | **95,7% / 90,5% / 96,1%** | `2,05 ms` / `3,16 ms` |
| **2. Bộ 64 ca thực tế có từ khóa bắt buộc** | 64 câu | 23,4% | Base-2g: 70,6% | **99,2% / 98,4% / 100,0%** | `5,64 ms` / `11,46 ms` |
| **3. Đối đầu trực tiếp với LLM (Held-out)** | 893 cụm trọn nghĩa | 11,3% | Gemini: 71,2% / Claude: 68,9% | **74,7% / 59,2% / 75,5%** | `9,39 giây / 1.000 câu` |
| **4. Kiểm thử tải trên thuật ngữ đã học** | 10.000 câu | 16,7% | Base-2g: 91,1% | **99,8% / 99,4% / 99,8%** | `1,51 ms` / `3,03 ms` |

> Xem quy trình tạo dữ liệu và câu lệnh tự chạy lại toàn bộ benchmark tại [benchmark/README.md](README.md).

---

## 1. Hệ thống chỉ số đánh giá

Đánh giá tập trung vào khả năng **làm rõ ngữ cảnh và khôi phục các từ khóa thực thể cốt lõi** của câu đầu ra thay vì ép so khớp từng chữ với một câu mẫu duy nhất. Cách đo này phản ánh trực tiếp mức độ hữu ích khi Factotum đứng trước công cụ tìm kiếm, trích xuất thực thể hoặc gợi ý:

| Chỉ số | Giải thích |
| :--- | :--- |
| **`KW-Rec`** (Tỷ lệ phủ từ khóa) | Phần trăm từ khóa / thực thể bắt buộc xuất hiện nguyên vẹn trong câu đầu ra. |
| **`All-KW`** (Đủ 100% từ khóa) | Phần trăm câu khôi phục đầy đủ toàn bộ từ khóa bắt buộc của câu đó. |
| **`Ctx-F1`** (Độ sát ngữ cảnh) | Mức độ trùng khớp ngữ cảnh (tính trên các từ mang nghĩa chính, đã loại bỏ hư từ như `của`, `về`, `các`, `và`...) so với câu chuẩn. |

---

## 2. Tổng quan kết quả trên 20.000 câu (Held-out & Kiểm thử tải)

![Tổng quan Benchmark Làm rõ Ngữ cảnh Factotum](../docs/images/benchmark_overview.png)

### 2.1. Kiểm thử trên văn bản chưa từng học (125 văn bản học / 32 văn bản mới — 10.000 câu)

Tập dữ liệu gồm 157 văn bản pháp luật được tách hoàn toàn theo từng file (`seed = 42`): 125 văn bản dùng để học (`16,03 giây` dựng mô hình, `102.140` cụm) và 32 văn bản còn lại dùng để trích xuất 10.000 câu kiểm thử trọn nghĩa.

| Nhóm câu hỏi | Số câu | Câu gốc (`KW / All / F1`) | Base-1g (`KW / All / F1`) | Base-2g (`KW / All / F1`) | Factotum v1.2.0 (`KW / All / F1`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Không dấu đã có trong tập học | 3.467 | 9,3 / 0,7 / 9,2% | 80,1 / 59,4 / 80,8% (`0,02 ms`) | 99,5 / 99,1 / 99,5% (`0,02 ms`) | **99,9 / 99,7 / 99,9%** (`0,79 ms`) |
| Không dấu mới hoàn toàn | 533 | 7,0 / 0,0 / 6,5% | 69,0 / 34,0 / 70,1% (`0,02 ms`) | 90,1 / 78,4 / 90,5% (`0,03 ms`) | **90,9 / 79,2 / 90,8%** (`3,76 ms`) |
| Viết tắt hỗn hợp | 2.000 | 41,6 / 0,0 / 41,1% | 64,2 / 23,4 / 66,9% (`0,02 ms`) | 93,5 / 83,8 / 94,2% (`0,06 ms`) | **98,4 / 96,0 / 98,4%** (`4,05 ms`) |
| Thiếu 1 từ ở giữa | 2.000 | 6,1 / 0,0 / 6,6% | 64,7 / 12,2 / 71,8% (`0,02 ms`) | 74,3 / 19,1 / 81,9% (`0,03 ms`) | **92,8 / 79,9 / 94,5%** (`4,08 ms`) |
| Viết tắt toàn cụm (chuẩn & có từ neo) | 2.000 | 31,8 / 0,1 / 39,3% | 40,4 / 1,4 / 42,5% (`0,03 ms`) | 70,4 / 43,7 / 71,9% (`1,39 ms`) | **90,0 / 82,5 / 90,3%** (`5,30 ms`) |
| **Tổng cộng** | **10.000** | **19,5 / 0,2 / 21,0%** | **65,3 / 29,8 / 68,0%** (`0,02 ms`) | **87,0 / 67,9 / 88,9%** (`0,30 ms`) | **95,7 / 90,5 / 96,1%** (**`3,16 ms`**) |

**Nhận xét:**
- So với câu gốc chưa xử lý, Factotum v1.2.0 nâng tỷ lệ phủ từ khóa thêm **`+76,2%`** (`19,5% → 95,7%`) và độ sát ngữ cảnh thêm **`+75,1%`** (`21,0% → 96,1%`).
- So với `Base-2g` (Bigram + Viterbi), Factotum vượt **`+8,8%` KW-Rec** và **`+22,6%` All-KW**, cách biệt lớn nhất nằm ở các nhóm khó: **thiếu từ ở giữa** (`79,9%` vs `19,1%` All-KW), **viết tắt toàn cụm** (`82,5%` vs `43,7%` All-KW) và **viết tắt hỗn hợp** (`96,0%` vs `83,8%` All-KW).
- Tốc độ trung vị đạt **`2,05 ms/câu`** (trung bình `3,16 ms/câu`, P95 `9,42 ms`, P99 `17,34 ms`, tốc độ xử lý **`316 câu/giây`**).

### 2.2. Kiểm thử tải 10.000 câu trên thuật ngữ đã học

Đo tốc độ và độ ổn định trên kho tri thức đầy đủ (`122.812` cụm, `3.158` từ đơn sạch không từ dính, `1.674` khóa):

| Nhóm câu hỏi | Số câu | Câu gốc (`KW / All / F1`) | Base-1g (`KW / All / F1`) | Base-2g (`KW / All / F1`) | Factotum v1.2.0 (`KW / All / F1`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Không dấu | 5.000 | 9,6 / 0,4 / 9,5% | 78,3 / 53,2 / 79,2% (`0,02 ms`) | 99,3 / 98,6 / 99,4% (`0,04 ms`) | **99,8 / 99,6 / 99,8%** (`0,76 ms`) |
| Viết tắt hỗn hợp | 2.000 | 31,0 / 0,2 / 29,9% | 65,7 / 14,8 / 68,5% (`0,02 ms`) | 93,7 / 81,5 / 94,4% (`0,09 ms`) | **100,0 / 100,0 / 100,0%** (`5,20 ms`) |
| Viết tắt toàn cụm | 1.500 | 30,6 / 0,1 / 38,1% | 39,1 / 1,7 / 41,5% (`0,03 ms`) | 76,8 / 54,8 / 78,1% (`1,47 ms`) | **99,9 / 99,8 / 99,9%** (`6,08 ms`) |
| Thiếu 1 từ ở giữa | 1.500 | 7,5 / 0,0 / 8,1% | 64,6 / 11,6 / 72,2% (`0,02 ms`) | 74,7 / 19,0 / 82,3% (`0,03 ms`) | **99,3 / 97,9 / 99,5%** (`4,63 ms`) |
| **Tổng cộng** | **10.000** | **16,7 / 0,3 / 17,6%** | **67,8 / 31,6 / 70,4%** (`0,02 ms`) | **91,1 / 76,7 / 92,6%** (`0,26 ms`) | **99,8 / 99,4 / 99,8%** (**`3,03 ms`**) |

- Trung vị `1,51 ms/câu`, P95 `9,83 ms`, P99 `19,64 ms`, tốc độ **`330 câu/giây`**, vượt `Base-2g` **`+8,6%` KW-Rec** và **`+22,7%` All-KW**.
- Tổng số câu còn thiếu từ khóa trên toàn bộ 20.064 câu giảm xuống còn **`1.010` câu** (giảm **71,6%** so với `3.558` câu ở v1.0.0).

---

## 3. Bộ test 64 ca thực tế có từ khóa bắt buộc ([context_cases.json](context_cases.json))

![Kết quả trên các ca thực tế có từ khóa bắt buộc](../docs/images/context_cases_chart.png)

Bộ dữ liệu gồm 64 câu gõ thực tế có gán danh sách thực từ bắt buộc (danh từ, động từ, thuật ngữ chuyên ngành):

| Nhóm câu hỏi | Số câu | Câu gốc (`KW / All / F1`) | Base-1g (`KW / All / F1`) | Base-2g (`KW / All / F1`) | Factotum v1.2.0 (`KW / All / F1`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Viết tắt cơ quan/tổ chức chuẩn (`canonical_acronym`) | 11 | 0,0 / 0,0 / 0,0% | 0,0 / 0,0 / 6,8% (`0,03 ms`) | 54,5 / 54,5 / 70,5% (`1,72 ms`) | **100,0 / 100,0 / 100,0%** (`0,10 ms`) |
| Giải nhập nhằng ngữ cảnh (`context_disambiguation`) | 10 | 51,7 / 10,0 / 75,7% | 43,3 / 20,0 / 75,9% (`0,03 ms`) | 80,0 / 60,0 / 94,9% (`0,33 ms`) | **100,0 / 100,0 / 100,0%** (`17,80 ms`) |
| Viết tắt kèm từ neo (`contextual_acronym`) | 5 | 13,3 / 0,0 / 13,3% | 33,3 / 0,0 / 48,4% (`0,04 ms`) | 66,7 / 0,0 / 72,9% (`1,30 ms`) | **100,0 / 100,0 / 100,0%** (`5,73 ms`) |
| Bổ sung từ rơi ở giữa (`missing_word_enrichment`) | 5 | 10,0 / 0,0 / 22,3% | 20,0 / 0,0 / 67,7% (`0,01 ms`) | 20,0 / 0,0 / 76,5% (`0,01 ms`) | **100,0 / 100,0 / 100,0%** (`2,52 ms`) |
| Nhiều thực thể viết tắt (`multi_entity_context`) | 10 | 15,0 / 0,0 / 54,4% | 15,0 / 0,0 / 48,0% (`0,07 ms`) | 63,3 / 30,0 / 82,4% (`3,08 ms`) | **100,0 / 100,0 / 100,0%** (`28,62 ms`) |
| Cụm câu trọn vẹn không dấu (`repaired_clean_phrases`) | 10 | 0,0 / 0,0 / 9,5% | 53,3 / 20,0 / 74,6% (`0,03 ms`) | 100,0 / 100,0 / 100,0% (`0,04 ms`) | **100,0 / 100,0 / 100,0%** (`11,19 ms`) |
| Lỗi chính tả & câu hỏi thực tế (`typo_and_user_query`) | 13 | 55,1 / 38,5 / 72,0% | 61,5 / 30,8 / 78,7% (`0,03 ms`) | 80,8 / 61,5 / 86,1% (`0,24 ms`) | **96,2 / 92,3 / 100,0%** (`8,84 ms`) |
| **Tổng cộng** | **64** | **23,4 / 9,4 / 39,2%** | **34,1 / 12,5 / 57,2%** (`0,03 ms`) | **70,6 / 51,6 / 84,6%** (`0,99 ms`) | **99,2 / 98,4 / 100,0%** (**`11,46 ms`**) |

**Nhận xét:**
- Factotum đạt **63/64 câu đủ 100% từ khóa bắt buộc** (`99,2% KW-Rec`, `100,0% Ctx-F1`, vượt `Base-2g` **`+28,6%` KW-Rec** và **`+46,8%` All-KW**).
- 6/7 nhóm đạt **100%** tuyệt đối.

---

## 4. Lịch sử cải tiến qua các phiên bản (v1.0.0 → v1.2.0)

![Lịch sử cải tiến Factotum qua các phiên bản](../docs/images/version_progress.png)

| Phiên bản | Held-out 10k (`KW / All / F1`) | Viết tắt toàn cụm Held-out (`KW / All`) | 64 ca thực tế (`KW / All`) | Stress Test 10k (`KW / All`) | Tổng câu lỗi / 20.064 câu |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **v1.0.0** | `80,0 / 67,2 / 80,8%` | `39,0 / 28,0%` | `97,7 / 95,3%` | `95,1 / 92,5%` | `3.558` |
| **v1.0.1** | `91,9 / 84,0 / 92,5%` | `73,2 / 52,8%` | `97,7 / 95,3%` | `96,2 / 92,6%` | `2.343` (`-34,1%`) |
| **v1.1.0** | `95,8 / 91,0 / 96,2%` | `91,0 / 83,7%` | `98,4 / 96,9%` | `99,1 / 97,6%` | `1.141` (`-67,9%`) |
| **v1.1.3** | `95,8 / 91,0 / 96,2%` (`374 câu/s`) | `91,0 / 83,7%` | `98,4 / 96,9%` (`6,67 ms` P50) | `99,1 / 97,6%` (`397 câu/s`) | `1.141` (`-67,9%`) |
| **v1.2.0** | **`95,7 / 90,5 / 96,1%`** (`0,40 s` load) | **`90,0 / 82,5%`** | **`99,2 / 98,4%`** (`100%` F1) | **`99,8 / 99,4%`** (`330 câu/s`) | **`1.010`** (**`-71,6%`**) |

---

## 5. Đối đầu trực tiếp với LLM (Gemini Hydrogen & Claude Sonnet 5.5, zero-shot)

![Đối đầu trực tiếp với LLM theo thước đo Làm rõ Ngữ cảnh](../docs/images/llm_comparison.png)

Rút `1.000` câu độc nhất từ 32 văn bản chưa từng học (`seed = 42`, chia đều 4 nhóm), lọc bỏ `107` cụm kết thúc cụt lủn theo `../output/dangling_end_words.txt` còn **`893` cụm trọn nghĩa**. Hai mô hình ngôn ngữ lớn chạy ở chế độ zero-shot trên cùng một prompt (trả lời đủ `1.000/1.000` câu), sau đó toàn bộ kết quả được chấm đồng nhất theo cùng 3 chỉ số `KW-Rec / All-KW / Ctx-F1`:

| Nhóm câu hỏi | Số câu | Câu gốc (`KW / All / F1`) | **Factotum (`KW / All / F1`)** | Gemini Hydrogen, zero-shot (`KW / All / F1`) | Claude Sonnet 5.5, zero-shot (`KW / All / F1`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Không dấu mới hoàn toàn | 227 | 9,7 / 0,4 / 9,0% | **96,9 / 91,2 / 96,6%** | 93,9 / 85,9 / 93,8% | 92,5 / 80,2 / 92,8% |
| Viết tắt hỗn hợp | 219 | 31,3 / 1,4 / 28,4% | 88,5 / 70,8 / 88,2% | 88,7 / 69,9 / 88,7% | **89,0 / 72,6 / 89,1%** |
| Thiếu 1 từ ở giữa | 227 | 4,4 / 0,4 / 4,6% | **74,4 / 47,1 / 78,4%** | 73,5 / 44,9 / 76,0% | 72,9 / 46,7 / 72,9% |
| Viết tắt toàn cụm | 220 | 0,0 / 0,0 / 0,0% | **38,6 / 27,3 / 38,2%** | 27,8 / 10,9 / 26,4% | 20,3 / 5,5 / 18,4% |
| **Tổng cộng (cụm trọn nghĩa)** | **893** | **11,3 / 0,6 / 10,4%** | **74,7 / 59,2 / 75,5%** | **71,2 / 53,1 / 71,4%** | **68,9 / 51,4 / 68,5%** |
| **Thời gian chạy 1.000 câu** | | | **`9,39 giây`** (cục bộ, `1,29 MB`) | `~15 giây` (batch cloud) | `~20 phút` (cloud) |

*Lưu ý đối chiếu công bằng:* Hai LLM chạy zero-shot (không RAG, không tinh chỉnh trên 124 văn bản luật), trong khi Factotum đã học trực tiếp từ 124 văn bản cùng lĩnh vực.

---

## 6. Phân tích Điểm tin cậy & So sánh tổng hợp

![Phân tích điểm tin cậy và tổng hợp 3 bộ kiểm thử](../docs/images/confidence_calibration.png)

| Mức điểm tin cậy (`confidence`) | Số câu (Held-out) | `confidence` TB | `KW-Rec` | `All-KW` | `Ctx-F1` | Khuyến nghị ứng dụng |
| :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `90 – 100%` | 6.874 | 98,1% | **99,6%** | **99,1%** | **99,7%** | Tự động áp dụng |
| `70 – 90%` | 1.665 | 78,4% | 93,8% | 86,1% | 94,3% | Tự động áp dụng |
| `50 – 70%` | 687 | 59,4% | 88,6% | 77,7% | 88,6% | Hiển thị gợi ý |
| `30 – 50%` | 389 | 44,0% | 74,8% | 42,2% | 77,2% | Hiển thị gợi ý |
| `< 30%` | 385 | 9,6% | 68,5% | 26,8% | 72,9% | Giữ nguyên câu gốc |

Đường cong hiệu chuẩn đơn điệu hoàn hảo: ở nhóm `confidence ≥ 90%` (`6.874` câu, chiếm `68,7%` tập Held-out), tỷ lệ đủ 100% từ khóa đạt **`99,1%`** (`99,7%` Ctx-F1); ngược lại ở nhóm `< 30%` (`385` câu) giảm mạnh còn `26,8%`, giúp ứng dụng dễ dàng đặt ngưỡng an toàn.

---

## 7. Tỷ lệ tăng trưởng dữ liệu theo văn bản đầu vào

![Đường cong tăng trưởng dữ liệu Factotum](../docs/images/scaling_curve.png)

| Số văn bản | Số từ đầu vào (`N`) | Dung lượng văn bản thô | File tri thức `.txt` (chưa nén) | Số từ lưu trong kho cụm | File đóng gói `.ftm` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| 10 | 365.615 từ | 2,13 MB | 8,57 MB (**402%**) | 232.179 từ (**63,5%**) | 434,9 KB (**20,0%**) |
| 30 | 860.123 từ | 5,01 MB | 13,58 MB (**271%**) | 400.387 từ (**46,5%**) | 707,4 KB (**13,8%**) |
| 80 | 1.218.295 từ | 7,10 MB | 15,04 MB (**212%**) | 455.391 từ (**37,4%**) | 796,4 KB (**11,0%**) |
| 156 | 2.618.007 từ | 15,21 MB | 24,51 MB (**161%**) | 775.032 từ (**29,6%**) | 1,29 MB (**8,5%**, nén `11,8 : 1`) |

Khi số văn bản tăng gần 16 lần (`10 → 156` văn bản), kích thước file `.ftm` chỉ tăng khoảng 3 lần (`434,9 KB → 1,29 MB`, tỷ lệ tăng trưởng dưới tuyến tính $S_{\text{ftm}} \propto N^{0.56}$).

---

## 8. So sánh tổng quan với các phương pháp khác

Số liệu `Base-1g`, `Base-2g` và `Factotum v1.2` lấy từ Held-out 10.000 câu và bộ `context_cases.json`; cột `LLM (zero-shot)` tham chiếu kết quả đo trực tiếp trên `893` cụm trọn nghĩa ở mục 5:

| Tiêu chí | `Base-1g` (Unigram) | `Base-2g` (Bigram + Viterbi) | **Factotum v1.2** | SymSpell / Edit Distance* | LLM (zero-shot) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Làm rõ ngữ cảnh (Held-out 10.000 câu) | `65,3%` KW-Rec | `87,0%` KW-Rec (`67,9%` All-KW) | **`95,7%` KW-Rec (`90,5%` All-KW)** | Không hỗ trợ viết tắt/dấu | `68,9% – 71,2%` KW-Rec (mục 5) |
| Giải nhập nhằng & nhiều thực thể (64 ca) | `34,1%` KW-Rec | `70,6%` KW-Rec (`51,6%` All-KW) | **`99,2%` KW-Rec (`98,4%` All-KW)** | Không | Cao* |
| Viết tắt toàn cụm (Held-out 2.000 câu) | `40,4%` KW-Rec | `70,4%` KW-Rec (`43,7%` All-KW) | **`90,0%` KW-Rec (`82,5%` All-KW)** | Không | `20,3% – 27,8%` KW-Rec (mục 5) |
| Bổ sung từ rơi ở giữa (Held-out 2.000 câu) | `12,2%` All-KW | `19,1%` All-KW | **`79,9%` All-KW (`94,5%` Ctx-F1)** | Không | `44,9% – 46,7%` All-KW (mục 5) |
| Sửa lỗi chính tả & gõ Telex | Không | Không | Có, giữ nguyên từ đúng | Tốt (từng từ đơn) | Tốt |
| Tự học từ dữ liệu nội bộ | Nhanh | Nhanh | `~16 giây` (bản C++) | Nhanh | Chậm, thường cần GPU |
| Dung lượng lưu trữ / RAM | Vài MB | Vài MB | `~1,3 MB` `.ftm` / nạp `0,40 s` | Rất nhỏ | `400 MB` – hàng chục GB* |
| Tốc độ xử lý (trung vị) | `0,02 ms/câu` | `0,30 ms/câu` | `1,51 – 2,05 ms/câu` | `< 1 ms/câu`* | `~15 ms` (batch) – `1,2 s/câu` |

*\*Khoảng tham khảo định tính tùy kiến trúc mô hình và phần cứng.*

---

## 9. Giới hạn của bộ kiểm thử

- Các văn bản quy phạm pháp luật có độ lặp mẫu câu hành chính cao, nên khi tách theo file vẫn có thể còn trùng lặp một phần cấu trúc câu; chưa đánh giá chéo sang lĩnh vực khác (như y tế, tài chính).
- Hai bộ 10.000 câu được trích xuất tự động từ các cụm trọn nghĩa trong văn bản thực tế; riêng bộ 64 câu [context_cases.json](context_cases.json) được thiết kế thủ công cho các tình huống nhập nhằng, viết tắt kèm từ neo và câu hỏi thực tế.
