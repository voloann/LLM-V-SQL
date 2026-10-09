# Giải thích phần cài đặt V-SQL (thư mục LLM-V-SQL)

Tài liệu này giải thích pipeline V-SQL trong thư mục này: luồng xử lý, vai trò từng file, cấu hình, cách chấm điểm, các chỗ đã sửa so với bản gốc, và cách chạy lại. Kết quả và phân tích nằm ở báo cáo (Mục 5); cách chạy nhanh nằm ở `README.md`.

## 1. Ý tưởng V-SQL tóm tắt

V-SQL (arXiv:2502.15686) sinh SQL qua hai giai đoạn, dùng view làm "lược đồ trung gian":

1. **Mô-đun A (Table Mapping):** từ lược đồ gốc D, LLM viết các câu `CREATE VIEW` gộp các bảng nối bằng khóa ngoại, tạo lược đồ view D'. Mục tiêu là để câu hỏi trả lời được với ít JOIN hơn.
2. **Mô-đun B (Dummy SQL):** LLM trả lời câu hỏi bằng SQL viết trên các view (dummy SQL). Câu này không được thực thi.
3. **Mô-đun C (SQL Reconstruction):** LLM nhận dummy SQL, định nghĩa view và lược đồ bảng gốc, rồi viết lại thành final SQL chạy trên bảng gốc, không còn tên view.

Final SQL được chạy trên SQLite và so với gold SQL để tính Execution Accuracy (EX).

## 2. Luồng chạy

```
data/mini_dev_sqlite.json (500 câu)        mini_dev_databases/<db>/<db>.sqlite (11 CSDL)
            │                                              │
            ▼                                              ▼
  run_demo_LLM.py ──► create_views_LLM.py  (Mô-đun A, mỗi CSDL 1 lần)
            │             └─► view_mappings.json: view_schema, view_mapping_rules, table_schemas
            │
            ├─► với mỗi câu hỏi: v_sql_pipeline_LLM.py
            │       ├─ Mô-đun B: prompt B(câu hỏi + evidence, view_schema)            → dummy SQL
            │       └─ Mô-đun C: prompt C(câu hỏi, dummy SQL, view_mapping_rules, table_schemas) → final SQL
            │
            ├─► predict_dev.json, predict_detail.json (lưu sau mỗi câu)
            └─► evaluation/evaluation_ex.py → EX theo mức độ khó
score_ex.py → chấm lại theo question_id, EX theo mức độ khó và theo CSDL, thống kê lỗi
```

## 3. Vai trò từng file

| File | Vai trò |
|---|---|
| `config.py` | Tên model (`SELECTED_MODEL`), đọc từ biến môi trường `LLM_MODEL` |
| `prompts.py` | Ba prompt theo Hình 2, 4, 5 của bài báo: tạo view (A), dummy SQL (B), phục dựng (C) |
| `create_views_LLM.py` | Mô-đun A: đọc `CREATE TABLE` từ SQLite, gọi LLM sinh view, kiểm tra từng view, lưu `view_mappings.json` |
| `v_sql_pipeline_LLM.py` | Mô-đun B và C: gọi LLM hai lần cho mỗi câu, tách SQL khỏi markdown |
| `run_demo_LLM.py` | Chương trình chính: đọc dữ liệu, gọi A, chạy B và C cho từng câu, lưu kết quả, gọi bước đánh giá |
| `evaluation/evaluation_ex.py`, `evaluation_utils.py` | Script EX theo BIRD (so tập kết quả, giới hạn 30 giây), có bảng theo mức độ khó |
| `score_ex.py` | Chấm lại độc lập theo `question_id`, thêm EX theo CSDL và đếm loại lỗi SQL |
| `run_2models.sh` | Chạy trọn gói trên Mac: venv, liên kết CSDL, bật Ollama ở cổng 1234, tạo model 16K, chạy hai model |
| `data/Test.json` | 6 câu thử (superhero) của bản gốc |
| `data/mini_dev_sqlite.json` | 500 câu BIRD mini-dev |
| `mini_dev_databases/` | `superhero` có sẵn; 10 CSDL còn lại là liên kết tới `../mini_dev_data/MINIDEV/dev_databases` |

## 4. Chi tiết từng mô-đun

### 4.1 Mô-đun A: sinh view (`create_views_LLM.py`)

- Đọc lược đồ gốc bằng `SELECT sql FROM sqlite_master WHERE type='table'` (CSDL mở chỉ đọc).
- Gọi LLM với prompt A, temperature 0, `max_tokens` 3000 (đổi bằng biến `VIEW_MAX_TOKENS`). Prompt yêu cầu: tên view bắt đầu bằng `v_`, không dùng alias, view không SELECT từ view khác, gộp bảng liên quan để giảm JOIN.
- Ghép tất cả khối ```` ```sql ```` trong câu trả lời (model có thể trả mỗi view một khối).
- `view_headers()` tạo lược đồ view cho mô-đun B: tạo từng view dưới dạng `TEMP VIEW` rồi đọc cột thật bằng `PRAGMA table_info`, cho ra dạng `CREATE VIEW v_x (cot1, cot2, ...);`. View nào lỗi (sai cột, sai cú pháp) thì giữ phần trước `FROM` và ghi vào `view_errors`.
- Mỗi CSDL lưu 3 trường: `view_schema` (đưa cho B), `view_mapping_rules` (định nghĩa đầy đủ, đưa cho C), `table_schemas` (lược đồ gốc, đưa cho C). Kèm `view_errors` và `truncated` (bị cắt ở `max_tokens`).
- View chỉ là văn bản trong prompt; không tạo thật trong CSDL.

### 4.2 Mô-đun B và C (`v_sql_pipeline_LLM.py`)

- Câu hỏi được nối với evidence của BIRD: `câu hỏi + "Evidence / External Knowledge: ..."`.
- **B:** prompt B gồm câu hỏi và `view_schema`, yêu cầu viết SQL không giải thích, không alias cột đầu ra, ghi rõ `bảng.cột`.
- **C:** prompt C gồm câu hỏi, dummy SQL, `view_mapping_rules` và `table_schemas`, yêu cầu: ít JOIN nhất có thể, không còn bảng của view, đúng cú pháp SQLite, ghi rõ `bảng.cột`.
- Cả hai bước dùng temperature 0,5 (giữ như bản gốc, đổi bằng `LLM_TEMPERATURE`), `max_tokens` 800.
- Nếu LLM trả rỗng: dummy SQL thành `SELECT 1`, final SQL thành `SELECT 'INFERENCE_FAILED'` (tính là sai). Nếu mất kết nối hoặc sai tên model thì dừng hẳn để chạy tiếp sau bằng `--resume`.

### 4.3 Chương trình chính (`run_demo_LLM.py`)

| Tham số | Ý nghĩa |
|---|---|
| `--data` | Tệp câu hỏi (`data/Test.json` mặc định, hoặc `data/mini_dev_sqlite.json`) |
| `--out_dir` | Nơi ghi `predict_dev.json`, `predict_detail.json`, `view_mappings.json` |
| `--resume` | Bỏ qua các câu đã có trong `predict_dev.json`, chạy tiếp phần còn lại |
| `--limit N` | Chỉ chạy N câu đầu (thử nhanh) |
| `--quiet` | Không in prompt và kết quả xem trước từng câu |

- Chỉ sinh view cho các CSDL có câu hỏi trong tệp dữ liệu.
- Sau mỗi câu: in dummy SQL, final SQL, thời gian và ước lượng thời gian còn lại; ghi kết quả ra file (ghi tạm rồi đổi tên, nên dừng giữa chừng không hỏng file).
- `predict_dev.json` theo định dạng BIRD: `{question_id: "SQL\tdb_id"}`. `predict_detail.json` lưu thêm dummy SQL, final SQL, độ khó và số giây từng câu, dùng cho phân tích lỗi.

## 5. Chấm điểm

- **EX theo BIRD:** chạy final SQL và gold SQL trên cùng CSDL, đúng khi `set(kết quả dự đoán) == set(kết quả gold)` (bỏ qua thứ tự và dòng trùng). Mỗi câu tối đa 30 giây; lỗi hoặc quá thời gian tính là sai.
- `evaluation/evaluation_ex.py` là script của bản gốc (dựa trên script chính thức của BIRD), in EX theo simple, moderate, challenging.
- `score_ex.py` chấm lại theo `question_id` (không phụ thuộc thứ tự dòng), in thêm EX theo CSDL và đếm loại lỗi SQL (`no such column`, `no such function`, ...). Hai cách chấm cho cùng kết quả trên 500 câu.
- SQL do model sinh luôn được chạy trên CSDL mở chỉ đọc, nên không thể sửa hay xóa dữ liệu gốc.

## 6. Các chỗ đã sửa so với bản gốc

| Vấn đề ở bản gốc | Ảnh hưởng | Cách sửa |
|---|---|---|
| `view_schema` lấy bằng `views_sql.split("FROM")[0]` | Mô-đun B chỉ thấy cột của view đầu tiên, phải tự bịa các view khác | Lấy đủ mọi view, kèm cột thật đọc từ SQLite |
| Ghép dự đoán với gold theo thứ tự dòng | `mini_dev_sqlite.json` không xếp theo `question_id`, nên 500 câu sẽ bị ghép lệch | Xếp gold theo `question_id` trước khi ghép |
| Prompt C thiếu dấu đóng khối mã sau dummy SQL | Prompt sai định dạng | Thêm dấu đóng |
| Chỉ có CSDL `superhero`, dữ liệu cứng 6 câu | Không chạy được 500 câu | Liên kết 10 CSDL còn lại, thêm `--data` |
| Mô-đun A `max_tokens` 1000, chỉ lấy khối SQL đầu tiên | CSDL lớn dễ bị cắt view | 3000 token, ghép mọi khối, báo khi bị cắt |
| Ghi kết quả một lần ở cuối, SQL chạy ở chế độ ghi | Dừng giữa chừng mất hết; SQL của model có thể sửa CSDL | Lưu sau mỗi câu, `--resume`, mở CSDL chỉ đọc |
| `requirements.txt` thiếu thư viện cho bước đánh giá | Bước đánh giá lỗi `ModuleNotFoundError` | `run_2models.sh` cài thêm `func_timeout`, `pymysql`, `psycopg2-binary` |

Không đổi: nội dung prompt A, B, C; temperature 0,5 ở B và C; cách đưa evidence vào câu hỏi; luồng A, B, C.

## 7. Môi trường và cách chạy

- Mac Apple M4 Pro, RAM 48GB, Python 3, Ollama.
- Model (ngữ cảnh 16K qua Modelfile `PARAMETER num_ctx 16384`):
  - `qwen3-4b-2507-16k` tạo từ `qwen3:4b-instruct-2507-q4_K_M` (tương đương `qwen/qwen3-4b-2507` của LM Studio mà bản gốc dùng)
  - `qwen2.5-coder-16k` tạo từ `qwen2.5-coder:7b`
- Code gọi cứng `http://localhost:1234/v1` (cổng LM Studio), nên `run_2models.sh` bật Ollama ở cổng 1234. Tắt LM Studio trước khi chạy.

```bash
cd LLM-V-SQL
LIMIT=3 bash run_2models.sh                 # thử 3 câu
bash run_2models.sh                         # 500 câu, hai model (chạy lại sẽ tiếp tục chỗ dừng)
bash run_2models.sh qwen2.5-coder-16k       # một model
RESTART=1 bash run_2models.sh               # xóa kết quả cũ, chạy lại từ đầu
DATA=data/Test.json bash run_2models.sh     # 6 câu của bản gốc
```

Mỗi model mất khoảng 30 đến 45 phút cho 500 câu; máy chạy liên tục nên quạt kêu to là bình thường. Ctrl+C an toàn.

Kết quả: `results_loan/bird500/<model>/` gồm `run.log`, `view_mappings.json`, `predict_dev.json`, `predict_detail.json`, `score_ex.txt`.

## 8. Kết quả tóm tắt (500 câu, có evidence)

| Model | Simple (148) | Moderate (250) | Challenging (102) | Tổng (500) | SQL lỗi khi chạy |
|---|---|---|---|---|---|
| Qwen3 4B | 86 (58,1%) | 97 (38,8%) | 25 (24,5%) | 208 (41,6%) | 66 |
| Qwen2.5-Coder 7B | 77 (52,0%) | 81 (32,4%) | 25 (24,5%) | 183 (36,6%) | 127 |
| V-SQL, GPT-3.5-turbo (bài báo) | 58,11% | 43,60% | 31,37% | 45,40% | |

Phân tích chi tiết (kiểm định McNemar, loại lỗi, hạn chế) xem báo cáo Mục 5.

## 9. Hạn chế của cài đặt

- Không có baseline một giai đoạn trong pipeline này.
- Temperature 0,5 ở B và C, mỗi model chạy một lần.
- View do LLM sinh, không thiết kế thủ công như bài báo; 2 view của Qwen3 bị lỗi cú pháp hoặc sai cột (student_club, thrombosis_prediction).
- Model nhỏ hay dùng hàm không có trong SQLite (`DIVIDE`, `YEAR`, `LEFT`) và chép các giả lệnh trong evidence vào SQL.
