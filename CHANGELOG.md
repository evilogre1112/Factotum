# Changelog

Định dạng theo [Keep a Changelog](https://keepachangelog.com/vi/1.1.0/), đánh số phiên bản theo [SemVer](https://semver.org/lang/vi/).

## [1.2.1] - 2026-12-02

Mở rộng bảo toàn ranh giới dấu ngoặc, dấu nháy và ký hiệu ngăn cách khi truy vấn mà vẫn giữ nguyên 100% độ chính xác đỉnh của v1.2.0.

### Cải tiến chính

- **Bảo toàn đầy đủ dấu ngoặc, dấu nháy và dấu ba chấm khi khôi phục:** Hỗ trợ tách mệnh đề và giữ nguyên vị trí tự nhiên của `""`, `“”`, `''`, `‘’`, `()`, `[]`, `{}`, `«»`, `..`, `...`, `–`, `—`, `|` và gạch ngang có khoảng trắng (` - `), kể cả các cặp lồng nhau như `("...")` và ký hiệu liệt kê `(a)`, `[1]`.
- **Không làm vỡ ký hiệu đặc biệt:** Tiếp tục bảo vệ số thập phân (`0.4`, `0,5`), ngày tháng (`01.11.2024`), giờ (`08:30`), tên miền (`chinhphu.vn`), mã văn bản có gạch nối (`168/2024/NĐ-CP`) và dấu nháy đơn trong từ (`don't`).

### Kết quả Benchmark (20.064 câu — giữ nguyên đỉnh v1.2.0)

- **Held-out 10.000 câu:** **`95,7%` KW-Rec / `90,5%` All-KW / `96,1%` Ctx-F1**.
- **64 ca thực tế (`context_cases.json`):** **`99,2%` KW-Rec / `98,4%` All-KW / `100,0%` Ctx-F1** (`63/64` câu đạt 100%).
- **Stress Test 10.000 câu:** **`99,8%` KW-Rec / `99,4%` All-KW / `99,8%` Ctx-F1**.

## [1.2.0] - 2026-11-30

Nâng cao độ chính xác khôi phục câu dài không dấu, xử lý tốt hơn văn bản nhiều mệnh đề có dấu câu và rút ngắn thời gian nạp mô hình hơn 3×.

### Cải tiến chính

- **Giải mã toàn cục trên mệnh đề không dấu:** Tối ưu đồng thời cả mệnh đề thay vì khóa từng cụm rời rạc, giúp câu dài không dấu giữ đúng nghĩa mạch lạc và hạn chế lỗi ngắt cụm cụt đầu/cụt đuôi.
- **Tôn trọng ranh giới dấu câu và ký hiệu:** Tách xử lý theo mệnh đề (`,`, `.`, `;`, `:`, `?`, `!`, xuống dòng) và ký hiệu liệt kê (`a)`, `b)`, `1)`), đồng thời giữ nguyên số thập phân (`0.4`, `0,5`), ngày tháng (`01.11.2024`), giờ (`08:30`) và tên miền (`chinhphu.vn`).
- **Chèn từ thiếu an toàn hơn:** Bảo toàn ranh giới các từ ghép đã hoàn chỉnh ở hai phía và tránh lặp âm tiết thừa khi khôi phục từ bị rơi.
- **Tăng tốc nạp mô hình 3,3×:** Giảm thời gian nạp RAM từ `1,30 s` xuống còn **`0,40 s`** cho kho tri thức hơn 122.000 cụm mà vẫn giữ nguyên độ chính xác.

### Kết quả Benchmark (20.064 câu)

- **Nạp RAM:** **`0,40 s`** (`122.812` cụm).
- **Held-out 10.000 câu:** **`95,7%` KW-Rec / `90,5%` All-KW / `96,1%` Ctx-F1**.
- **64 ca thực tế:** **`99,2%` KW-Rec / `98,4%` All-KW / `100,0%` Ctx-F1** (`63/64` câu đạt 100%).
- **Stress Test 10.000 câu:** **`99,8%` KW-Rec / `99,4%` All-KW / `99,8%` Ctx-F1**.
- **Tổng số câu thiếu từ khóa / 20.064 câu:** **`1.010`** (giảm **71,6%** so với v1.0.0).

## [1.1.3] - 2026-11-28

Nâng cao độ chính xác cục bộ khi làm rõ văn bản dài gõ tắt tự nhiên (`ko`, `dc`, `ng`...).

### Cải tiến chính

- **Khôi phục viết tắt nội bộ theo độ biến dạng và xác suất thực tế:** Khi một từ ngắn bị đứt kết nối với cả từ đứng trước lẫn từ đứng sau (vd: `ko` → `kéo`), Factotum dò các ứng viên nối được cả 2 phía, bảo toàn thứ tự ký tự đã gõ và có độ biến dạng dưới 100% (vd: `vụ án dân sự ko tính vào` → `vụ án dân sự không tính vào`) — không dựa vào chữ cái đầu hay từ điển viết tắt cứng.
- **Loại bỏ thiên lệch độ dài khi xếp hạng:** So sánh tổng log-probability toàn câu thay vì trung bình theo số từ, tránh việc tách 1 từ viết tắt 2 chữ cái thành 2 từ chỉ để tăng điểm giả tạo (vd: `dc trong` không còn thành `được chào trong`, `ng mất` không còn thành `người gây mất`), trong khi vẫn giữ nguyên các viết tắt 2 từ thật (`vn` → `việt nam`, `nd` → `nhân dân` / `nghị định`).

### Kết quả Benchmark (20.064 câu — `report_10000_20261128_222828.txt`)

- Độ chính xác giữ nguyên trên cả 3 bộ (`1.141` câu còn thiếu từ khóa / 20.064 câu).
- **Held-out 10.000 câu:** P50 `1,85 ms`, Mean `2,67 ms`, P99 `12,74 ms`, **`374 câu/giây`**.
- **64 ca thực tế:** P50 `6,67 ms`, Mean `10,14 ms`.
- **Stress Test 10.000 câu:** P50 `1,55 ms`, Mean `2,52 ms`, **`397 câu/giây`**.

## [1.1.2] - 2026-11-28

Chuyển đổi toàn bộ quá trình tính xác suất chuỗi Markov sang không gian log-probability ($\sum \ln P$) để triệt tiêu tràn số thực trên câu dài.

### Cải tiến chính

- Chuyển Beam Search, xếp hạng ứng viên và tính điểm tin cậy sang tổng log-probability (`markov_log_prob`, `effective_log_prob`) — loại bỏ hiện tượng tràn về `0.000000` trên văn bản dài hàng trăm từ mà vẫn giữ nguyên 100% độ chính xác trên 20.064 câu benchmark.
- Hiển thị `logP=...` thay cho `P_markov=0.000000` trong giao diện CLI (`src/app.py`).

## [1.1.1] - 2026-11-28

Bản tối ưu tốc độ thực thi (không suy giảm độ chính xác) và nâng cao độ ổn định khi xử lý câu dài phẳng không dấu câu.

### Cải tiến chính

- **Tăng tốc truy vấn & nạp mô hình (2–3×):** Tối ưu bỏ dấu tiếng Việt, phân loại hình thái token, tính khoảng cách chỉnh sửa và giao tập ứng viên cụm từ mà vẫn giữ nguyên 100% độ chính xác trên bộ 20.064 câu.
- **Khắc phục lỗi biên đoạn trên câu dài không dấu câu:** Sửa lỗi lặp từ neo, rơi đoạn khi lát trung gian kết thúc bằng hư từ (`với`, `và`, `có`, `của`...) và ngăn nhánh chèn từ thiếu phá vỡ cụm từ đã khớp sẵn.

### Kết quả Benchmark (20.064 câu — `report_10000_20261128_185548.txt`)

- **Nạp RAM:** `3,404 s → 1,482 s` (**2,30× nhanh hơn**).
- **Held-out 10.000 câu:** **`95,8%` KW-Rec / `91,0%` All-KW / `96,2%` Ctx-F1** · Mean `8,60 ms → 3,55 ms` (**2,42× nhanh hơn**), P99 `94,96 ms → 15,62 ms` (**6,08× nhanh hơn**), `282 câu/giây`.
- **64 ca thực tế (`context_cases.json`):** **`98,4%` KW-Rec / `96,9%` All-KW / `99,7%` Ctx-F1** · P50 `12,33 ms → 10,64 ms`, Mean `24,90 ms → 14,80 ms`.
- **Stress Test 10.000 câu:** **`99,1%` KW-Rec / `97,6%` All-KW / `99,2%` Ctx-F1** · P50 `2,05 ms`, Mean `3,24 ms`, **`308 câu/giây`**.

## [1.1.0] - 2026-11-27

Bản nâng cấp lớn về chất lượng mở rộng viết tắt theo ngữ cảnh, độ chính xác khôi phục dấu và tốc độ tra cứu cụm từ.

### Cải tiến chính

- Cải thiện mạnh khả năng mở rộng viết tắt toàn cụm và viết tắt dài nhiều từ dựa trên ngữ cảnh xung quanh.
- Giảm thiểu lỗi lệch dấu thanh điệu trên các cụm từ hiếm hoặc ngoài tập huấn luyện.
- Tối ưu tốc độ tra cứu cụm con trên kho tri thức lớn.
- Tự động tách các từ tiếng Việt bị dính liền do lỗi văn bản nguồn khi nạp dữ liệu và hỗ trợ chia thư mục `data/unprocessed/` – `data/processed/` kèm chống nạp trùng bằng mã băm nội dung.

### Kết quả Benchmark (20.064 câu — `report_10000_20261127_201343.txt`)

- **Held-out 10.000 câu:** **`95,8%` KW-Rec / `91,0%` All-KW / `96,2%` Ctx-F1** (viết tắt toàn cụm đạt `91,0%` KW-Rec và `83,7%` All-KW).
- **64 ca thực tế (`context_cases.json`):** **`98,4%` KW-Rec / `96,9%` All-KW / `99,7%` Ctx-F1** (`62/64` câu đạt 100%, trung vị `12,33 ms`).
- **Stress Test 10.000 câu:** **`99,1%` KW-Rec / `97,6%` All-KW / `99,2%` Ctx-F1** (`206 câu/giây`, trung vị `2,22 ms`).
- Tổng số câu còn thiếu từ khóa trên 20.064 câu giảm **51,3%** so với v1.0.1 (`2.343 → 1.141` câu) và **67,9%** so với v1.0.0 (`3.558 → 1.141` câu).

## [1.0.1] - 2026-11-26

Cải tiến khả năng sửa lỗi chính tả đa từ, khôi phục nhiều vị trí thiếu từ trên câu dài và mở rộng bộ kiểm thử thực tế.

### Cải tiến chính

- Nâng cao độ ổn định khi làm rõ các câu dài có nhiều từ bị thiếu hoặc nhiều từ sai chính tả đứng liền nhau.
- Mở rộng bộ kiểm thử thực tế từ 30 câu lên 64 câu có từ khóa bắt buộc (`97,7%` KW-Rec).
- Held-out 10.000 câu tăng từ `80,0% → 91,9%` KW-Rec (`67,2% → 84,0%` All-KW).

## [1.0.0] - 2026-11-25

Phiên bản ổn định đầu tiên của Factotum — công cụ làm rõ ngữ cảnh & thực thể cho tiếng Việt gõ tắt, bỏ dấu, thiếu từ và sai chính tả.

### Tính năng

- Làm rõ ngữ cảnh tiếng Việt: mở rộng viết tắt chữ cái đầu (`csgt xpvphc`, `xpvphc atgt`), giải nhập nhằng theo ngữ cảnh (`nd` → `nghị định` / `nhân dân`), khôi phục dấu, bổ sung từ bị rơi ở giữa, sửa lỗi chính tả trên câu có dấu, giải mã Telex và ký tự lặp phím.
- Tự học từ tài liệu riêng (`.txt`, `.doc`, `.docx`); hỗ trợ cập nhật tri thức và xây lại dữ liệu trực tiếp trong CLI (`src/app.py`).
- File mô hình `.ftm` thuần dữ liệu (JSON nén `zlib`, không `pickle`); mô hình pháp luật mẫu `1,29 MB` học từ 156 văn bản công khai.
- Lọc câu kết thúc cụt nghĩa (`output/dangling_end_words.txt`) và trả về điểm tin cậy (`confidence`).
- Giao diện dòng lệnh (`python src/app.py`), demo web Gradio (`python demo/app.py`) và bản dùng thử tĩnh trên Hugging Face Spaces (`demo/build_space.py`).
- Bộ benchmark làm rõ ngữ cảnh & từ khóa thực thể (`benchmark/run_benchmark.py`, `benchmark/context_cases.json`) đo `KW-Rec / All-KW / Ctx-F1` trên Held-out 10.000 câu (`80,0% KW-Rec / 80,8% Ctx-F1`), 30 ca thực tế (`98,3% KW-Rec / 96,7% All-KW`) và Stress Test 10.000 câu (`95,1% KW-Rec`).
