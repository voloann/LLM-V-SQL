# LLM-V-SQL: Tái hiện & Mở rộng Framework V-SQL

Dự án tái hiện nghiên cứu **V-SQL: A View-based Two-stage Text-to-SQL Framework** (2024) trên bộ dữ liệu chuẩn **BIRD mini-dev** (500 câu hỏi trên 11 CSDL).

- **Tài liệu phân tích chuyên sâu:** [PROJECT_PLAN_V-SQL.md](PROJECT_PLAN_V-SQL.md)
- **Kế hoạch & bảng kiểm soát tiến độ:** [PROJECT_TRACKER.md](PROJECT_TRACKER.md)

---

## 1. Cài đặt (làm một lần)

Cần có:
- Python >= 3.10
- Node.js 20.19+ hoặc 22.12+ (Vite 8 yêu cầu)
- Ollama, nếu chạy model cục bộ (xem mục 2)

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install                    # cài concurrently cho lệnh npm run dev
npm install --prefix frontend  # cài React, Vite
python download_minidev.py     # tải 11 CSDL BIRD mini-dev (repo chỉ kèm sẵn superhero)
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
npm install
npm install --prefix frontend
python download_minidev.py
```

`data/mini_dev_sqlite.json` (500 câu) và các bộ view trong `views/` đã có sẵn trong repo.

---

## 2. Chuẩn bị model

Mọi model được khai báo trong [model_registry.py](model_registry.py). Tên model truyền vào lệnh phải trùng tên trong file này.

| Tên model | Chạy ở đâu | Cần chuẩn bị |
|---|---|---|
| `gpt-6-luna` | OpenAI API, tính phí | File key |
| `qwen3-4b-2507-16k` | Ollama, cục bộ | Model Ollama context 16k |
| `qwen2.5-coder-16k` | Ollama, cục bộ (Qwen2.5-Coder 7B) | Model Ollama context 16k |
| `qwen2.5-coder-32b-16k` | Ollama, cục bộ, cần nhiều RAM | Model Ollama context 16k |

### GPT-6 Luna (API)

Đặt API key vào `~/.config/llm-v-sql/llm.key`. File chỉ có một dòng là key.

```bash
mkdir -p ~/.config/llm-v-sql && chmod 700 ~/.config/llm-v-sql
```

Mở file `~/.config/llm-v-sql/llm.key` bằng trình soạn thảo, dán key vào, lưu lại, rồi:

```bash
chmod 600 ~/.config/llm-v-sql/llm.key
```

Muốn để key ở chỗ khác thì đặt biến môi trường `LLM_KEY_FILE`. Key chỉ được đọc ở server, không nằm trong repo và không gửi về trình duyệt.

### Model cục bộ (Ollama)

1. Cài Ollama từ trang chính thức, mở app hoặc chạy `ollama serve`. Server mặc định ở `http://localhost:11434` (đổi bằng biến `OLLAMA_URL`).
2. Tải model gốc:
   ```bash
   ollama pull qwen3:4b-instruct-2507-q4_K_M
   ```
   ```bash
   ollama pull qwen2.5-coder:7b
   ```
   ```bash
   ollama pull qwen2.5-coder:32b
   ```
3. Tạo bản context 16k với đúng tên trong `model_registry.py`. Context mặc định của Ollama ngắn, prompt có schema kèm mô tả cột có thể bị cắt. Với mỗi model, tạo một file `Modelfile` gồm hai dòng rồi chạy `ollama create`:

   | Model gốc (`FROM`) | Tên tạo ra |
   |---|---|
   | `qwen3:4b-instruct-2507-q4_K_M` | `qwen3-4b-2507-16k` |
   | `qwen2.5-coder:7b` | `qwen2.5-coder-16k` |
   | `qwen2.5-coder:32b` | `qwen2.5-coder-32b-16k` |

   Ví dụ cho 7B, `Modelfile`:
   ```
   FROM qwen2.5-coder:7b
   PARAMETER num_ctx 16384
   ```
   ```bash
   ollama create qwen2.5-coder-16k -f Modelfile
   ```
4. Kiểm tra: `ollama list` phải có 3 tên đuôi `-16k`.

> Các script đời đầu (`run_demo_LLM.py`, và `run_experiment.py` khi chạy riêng) đọc model từ biến `LLM_BASE_URL`, `SELECTED_MODEL` trong [config.py](config.py), mặc định là LM Studio ở `http://localhost:1234/v1`. Web demo và `scripts/run_benchmark.py` không dùng cấu hình này: chúng lấy model từ `model_registry.py`.

---

## 3. Chạy web (backend + frontend)

Một lệnh chạy cả hai, từ thư mục gốc, sau khi đã kích hoạt `.venv`:

```bash
npm run dev
```

- Frontend (hot-reload): `http://localhost:5173`
- Backend FastAPI: `http://localhost:8000`, tài liệu API ở `/docs`
- `Ctrl + C` tắt cả hai.
- Cổng 8000 đã bị chiếm thì đổi cổng backend, frontend tự proxy theo: `API_PORT=8001 npm run dev`

Hoặc chạy riêng từng phần ở hai terminal:

```bash
API_PORT=8001 .venv/bin/python api_server.py
```

```bash
API_PORT=8001 npm --prefix frontend run dev
```

Backend ([api_server.py](api_server.py), [pipeline_api.py](pipeline_api.py), [pipeline_demo.py](pipeline_demo.py)) chỉ nghe ở `127.0.0.1` và chỉ nhận request từ `localhost`, mở database ở chế độ chỉ đọc. Nếu đã `npm run build`, backend tự phục vụ luôn `frontend/dist`.

### Demo báo cáo

Mở hai trang đầu của mục **Tương tác & Học thuật** ở thanh bên:

- **Hành trình thực nghiệm:** các lần chạy theo thứ tự thực hiện, lý do của từng lần và kết quả.
- **Chạy pipeline từng bước:** chọn câu hỏi, framework, model, bộ view, rồi xem đầu vào và đầu ra của từng bước.
  - *Phát lại kết quả đã lưu:* không gọi model, không tốn tiền, không cần mạng. Nên dùng khi trình bày.
  - *Gọi model thật:* cần Ollama đang chạy (model cục bộ) hoặc file key (GPT-6 Luna), xem mục 2. Mỗi lần chạy có hạn mức tiền riêng. Kết quả lưu ở `outputs/demo_runs/<id>/`.

---

## 4. Tái lập kết quả (CLI)

Chỉ cần gọi `scripts/run_benchmark.py`. File này chạy `run_experiment.py --method direct`, rồi `run_experiment.py --method vsql`, mỗi lần là một tiến trình con. `run_experiment.py` gọi pipeline trong [v_sql_pipeline_LLM.py](v_sql_pipeline_LLM.py), cũng là các hàm mà web demo dùng. Trong lúc chạy, `run_benchmark.py` chấm từng câu trên kết nối chỉ đọc: SQL cuối chạy trên bảng gốc, Dummy SQL chạy trên view tạm.

### Bước 1. Tạo `questions.json` trong thư mục chạy

```bash
mkdir -p outputs/luna_500_paper && cp data/mini_dev_sqlite.json outputs/luna_500_paper/questions.json
```

Muốn chạy ít câu hơn thì chỉ giữ các câu cần chạy trong file này, cùng định dạng (`question_id`, `db_id`, `question`, `evidence`, `SQL`, `difficulty`). Mẫu 100 câu tạo bằng `scripts/make_sample.py`.

### Bước 2. Chạy

```bash
python scripts/run_benchmark.py outputs/luna_500_paper gpt-6-luna --view-mode paper --schema-mode described --budget 1 --port 8770
```

| Tham số | Ý nghĩa |
|---|---|
| `out_dir` (bắt buộc) | Thư mục chạy: đọc `questions.json`, ghi kết quả vào đây |
| `model` (bắt buộc) | Tên model trong `model_registry.py` |
| `--view-mode` | Bộ view cho V-SQL: `paper` (cấu hình chính), `manual`, `fk`, `gold` |
| `--schema-mode` | Schema trong prompt Direct và Stage 1: `names` (chỉ tên cột) hoặc `described` (thêm kiểu dữ liệu và mô tả cột) |
| `--budget` | Dừng khi chi phí gọi model vượt số USD này. Model cục bộ dùng `0` |
| `--port` | Cổng trang theo dõi tiến độ, `http://localhost:<port>` |
| `--label` | Tên hiển thị trên trang theo dõi (tuỳ chọn) |

Kết quả:
- `<out_dir>/direct/trace.jsonl` và `<out_dir>/vsql/trace.jsonl`: SQL từng bước
- `<out_dir>/per_question.jsonl`: kết quả từng câu
- `<out_dir>/metrics.json`: EX theo độ khó và theo database, McNemar, phân loại lỗi

Bị ngắt thì chạy lại đúng lệnh cũ. Script đọc lại trace và chỉ chạy những câu còn thiếu.

### Các script khác

```bash
scripts/run_main_config_benchmark.sh                 # cấu hình chính cho 3 model Qwen, lần lượt từng model
python build_views.py                                # dựng lại views/fk, views/gold, views/paper và views/coverage_report.json
scripts/run_view_extension_benchmark.sh 0.6          # V-SQL 500 câu với 3 bộ view, tối đa $0.60 mỗi lượt
python scripts/analyze_view_extension.py             # so sánh theo từng câu, ghi outputs/view_extension_analysis.json
```

Kết quả 7B đời đầu được chấm lại trên bảng gốc bằng `scripts/rescore_physical.py`. `scripts/run_benchmarks.py` là script đời đầu (view `manual`, chỉ tên cột), không dùng cho số liệu báo cáo.

### Bộ view

| Bộ view | Cách tạo | Lưu ý |
|---|---|---|
| `manual` | 27 view viết tay từ các phép join trong gold SQL | Phủ 279/798 cột |
| `paper` | `manual` thêm các cột gold SQL cần, cộng view `LEFT JOIN` cho tổ hợp bảng dùng từ 3 câu trở lên | **Cấu hình chính.** Bám cách paper mô tả nhưng không phải bộ view của paper, vì paper không công bố |
| `fk` | `manual` thêm mọi cột, và thêm view cho từng bảng còn thiếu theo khóa ngoại | Mở rộng của nhóm. Phần mở rộng không đọc gold SQL |
| `gold` | `manual` thêm đúng cột và mọi tổ hợp join mà gold SQL cần | Đối chứng cho cảnh báo của paper. View INNER JOIN có thể làm mất dòng |

### Kết quả cấu hình chính

View `paper`, schema có kiểu và mô tả cột, 500 câu, chấm trên bảng gốc, mỗi model chạy một lần.

| Model | Direct | Stage 1 | V-SQL | Chỉ Direct đúng / chỉ V-SQL đúng | p |
|---|---|---|---|---|---|
| Qwen3 4B | 47.4% | 36.6% | 42.2% | 66 / 40 | 0.015 |
| Qwen2.5-Coder 7B | 49.8% | 36.2% | 38.6% | 92 / 36 | < 0.001 |
| Qwen2.5-Coder 32B | 56.2% | 47.4% | 54.2% | 47 / 37 | 0.33 |
| GPT-6 Luna | 61.4% | 53.8% | 58.6% | 42 / 28 | 0.12 |

---

## 5. Cấu trúc thư mục

```
LLM-V-SQL/
├── config.py                 # Cấu hình chung: temperature 0, top-p 1, max 800 token, đường dẫn, API_PORT
├── model_registry.py         # Danh sách model (Ollama, OpenAI), giá, đọc API key
├── prompts.py                # Prompt của paper (Hình 2, 4, 5) + prompt Direct
├── llm_client.py             # Gọi model qua API chuẩn OpenAI (bỏ <think>, đo token & latency)
├── v_sql_pipeline_LLM.py     # Pipeline: Direct, V-SQL (Stage 1 → Schema Linking → Stage 2)
├── run_experiment.py         # Chạy pipeline trên một tập câu, ghi trace.jsonl
├── schema_describe.py        # Thêm kiểu dữ liệu và mô tả cột vào schema (chế độ described)
├── build_views.py            # Dựng các bộ view fk, gold, paper
├── sql_eval.py               # Chạy SQL chỉ đọc và chấm EX (dùng cho web demo)
├── api_server.py             # Backend FastAPI
├── pipeline_api.py           # API của trang "Chạy pipeline từng bước"
├── pipeline_demo.py          # Điều phối lần chạy trên web: chọn câu, gọi pipeline, chấm, stream từng bước
├── experiment_runs.py        # Đọc kết quả trong outputs/ cho các trang xem kết quả
├── download_minidev.py       # Tải & giải nén 11 CSDL BIRD mini-dev
├── data/
│   ├── Test.json             # 5 câu smoke test
│   └── mini_dev_sqlite.json  # 500 câu hỏi BIRD mini-dev
├── views/                    # Các bộ view: manual, paper, fk, gold
├── evaluation/               # Bộ đánh giá EX đời đầu
├── mini_dev_databases/       # 11 CSDL SQLite
├── outputs/                  # Kết quả các lần chạy
├── frontend/                 # Giao diện React + Vite
└── scripts/
    ├── run_benchmark.py              # Chạy Direct + V-SQL, chấm điểm, tổng hợp metrics
    ├── run_main_config_benchmark.sh  # Cấu hình chính cho 3 model Qwen
    ├── make_sample.py                # Tạo mẫu 100 câu
    ├── check_gold.py                 # Kiểm tra 500 gold SQL chạy được
    └── test_*.py                     # Kiểm thử
```

---

## 6. Kiểm thử

```bash
python scripts/check_gold.py          # chạy 500 gold SQL; câu 701 và 518 chậm hơn 10 giây nên được báo timeout
python scripts/test_evaluation.py     # bộ đánh giá EX
python scripts/test_build_views.py    # dựng view
python scripts/test_pipeline_demo.py  # web demo, không gọi model thật
```
