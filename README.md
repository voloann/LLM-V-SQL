# LLM-V

## Dataset của paper
```
Link git: https://bird-bench.github.io/
Link dataset: https://github.com/bird-bench/mini_dev
Câu để truy vấn trong paper: https://huggingface.co/datasets/birdsql/bird_mini_dev/viewer/default/mini_dev_mysql?row=0
```


## Tổng quan
```
Ngôn ngữ sử dụng: python
CSDL để chạy: SQLlite
Mô hình LLM: local thông qua LM studio (mô hình hiện tại là qwen/qwen3-4b-2507)
CSDL test trong đây là superhero
Tổng số câu test là 6 câu
```

## Thư mục
```
Demo Test-to-SQL/
├── .venv/: mô trường python ảo cần tạo
├── config.py: chỉnh sửa mô hình LM studio
├── create_views_LLM.py: bước 0 tạo table mapping
├── prompts.py: tổng hợp 3 câu prompts
├── requirements.txt
├── run_demo_LLM.py: demo và đánh giá mô hình
├── v_sql_pipeline_LLM.py: Mô hình V-SQL 2 stage
├── data/
│   ├── Test.json: 6 câu để test
│   ├── mini_dev_sqllite.json: toàn bộ 500 câu SQL
├── evaluation/
│   ├── evaluation_ex.py
│   └── evaluation_utils.py
├── mini_dev_databases/
│   └── superhero/
│       └── superhero.sqlite
```

## Cách chạy
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 run_demo_LLM.py
```
Khi chạy xong sẽ tạo ra 2 file: view_mappings.json (bước 0) và predict_dev.json (file json dự đoán kết quả)





## Chạy 500 câu mini-dev với Ollama (bản sửa)
```
bash run_2models.sh                        # 500 câu, qwen3-4b-2507-16k rồi qwen2.5-coder-16k (chạy tiếp nếu bị dừng)
bash run_2models.sh qwen2.5-coder-16k      # một model
LIMIT=3 bash run_2models.sh                # thử nhanh 3 câu
DATA=data/Test.json bash run_2models.sh    # 6 câu cũ
```
Kết quả: results_loan/bird500/<model>/ (run.log, view_mappings.json, predict_dev.json, predict_detail.json, score_ex.txt).

Những gì đã sửa so với bản gốc:
- mini_dev_databases/: thêm liên kết tới 10 CSDL còn lại trong ../mini_dev_data/MINIDEV/dev_databases.
- run_demo_LLM.py: thêm --data, --out_dir, --resume, --limit, --quiet; lưu kết quả sau mỗi câu; chạy SQL chỉ đọc, tối đa 30 giây.
- create_views_LLM.py: view_schema cho bước B có đủ mọi view kèm cột thật (bản cũ chỉ lấy cột của view đầu tiên);
  ghép mọi khối ```sql```; max_tokens 3000; báo view lỗi và khi bị cắt.
- v_sql_pipeline_LLM.py: dừng hẳn khi mất kết nối LLM; temperature vẫn 0.5, đổi bằng LLM_TEMPERATURE.
- prompts.py: đóng khối ```sql``` ở prompt bước C.
- evaluation/: sắp ground truth theo question_id cho khớp dự đoán (mini_dev_sqlite.json không theo thứ tự), mở CSDL chỉ đọc.
- score_ex.py: chấm lại theo question_id, kèm EX theo mức độ khó và theo CSDL.

## Kết quả 500 câu (Ollama, Mac M4 Pro 48GB, ngữ cảnh 16K, có evidence, temperature 0.5)
| Model | simple (148) | moderate (250) | challenging (102) | tổng (500) | SQL lỗi khi chạy | v_ lọt vào final SQL |
|---|---|---|---|---|---|---|
| qwen3:4b-instruct-2507-q4_K_M | 86 (58,1%) | 97 (38,8%) | 25 (24,5%) | 208 (41,6%) | 66 | 0 |
| qwen2.5-coder:7b | 77 (52,0%) | 81 (32,4%) | 25 (24,5%) | 183 (36,6%) | 127 | 33 |

Theo cặp: cùng đúng 124, chỉ Qwen3 đúng 85, chỉ Coder đúng 58, McNemar p = 0,029 (chấm lại trên máy khác, tổng lệch 1 câu mỗi model).
Lỗi hay gặp: sai tên cột; hàm không có trong SQLite (DIVIDE/SUBTRACT chép từ evidence, YEAR, LEFT của MySQL); Coder 7B để lọt tên view.
Chi tiết từng câu: results_loan/bird500/<model>/predict_detail.json. Phân tích trong báo cáo, Mục 5.6.
