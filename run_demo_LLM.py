import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from create_views_LLM import build_view_mappings
from v_sql_pipeline_LLM import run_v_sql_inference

HERE = os.path.dirname(os.path.abspath(__file__))


def execute_sqlite_query(db_path: str, sql_query: str, timeout: float = 30.0):
    """Thực thi câu SQL trên SQLite (chỉ đọc, tối đa 30 giây) và trả về kết quả (tối đa 5 dòng xem trước)."""
    if not os.path.exists(db_path):
        return f"[!] Không tìm thấy file CSDL: {db_path}"
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        start = time.time()
        conn.set_progress_handler(lambda: 1 if time.time() - start > timeout else 0, 10000)
        cursor = conn.cursor()
        cursor.execute(sql_query)
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            return "[] (Kết quả rỗng)"
        # Giới hạn in tối đa 5 dòng để không bị tràn màn hình
        preview = rows[:5]
        suffix = f" ... (Tổng {len(rows)} dòng)" if len(rows) > 5 else f" (Tổng {len(rows)} dòng)"
        return f"{preview}{suffix}"
    except Exception as e:
        return f"[Lỗi thực thi SQLite]: {e}"


def clean_sql_string(text: str) -> str:
    """Loại bỏ thẻ <think>...</think> (nếu dùng model thinking) và markdown thừa."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    if "```sql" in text:
        text = text.split("```sql")[1].split("```")[0]
    elif "```" in text:
        text = text.split("```")[1].split("```")[0]
    return " ".join(text.replace("\t", " ").replace("\n", " ").split())


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=4, ensure_ascii=False)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description="V-SQL (bản của Loan). Mặc định chạy 6 câu data/Test.json như cũ.")
    ap.add_argument("--data", default="data/Test.json", help="data/Test.json (6 câu) hoặc data/mini_dev_sqlite.json (500 câu)")
    ap.add_argument("--out_dir", default=".", help="nơi ghi predict_dev.json, predict_detail.json, view_mappings.json")
    ap.add_argument("--resume", action="store_true", help="bỏ qua các câu đã có trong predict_dev.json của out_dir")
    ap.add_argument("--limit", type=int, default=0, help="chỉ chạy N câu đầu (thử nhanh)")
    ap.add_argument("--quiet", action="store_true", help="không in prompt và kết quả xem trước của từng câu")
    args = ap.parse_args()

    data_path = args.data
    os.makedirs(args.out_dir, exist_ok=True)
    pred_path = os.path.join(args.out_dir, "predict_dev.json")
    detail_path = os.path.join(args.out_dir, "predict_detail.json")
    view_path = os.path.join(args.out_dir, "view_mappings.json") if args.out_dir != "." else None
    db_root_path = "mini_dev_databases"
    eval_script = "evaluation/evaluation_ex.py"

    if not os.path.exists(data_path):
        print(f"[!] Không tìm thấy file dữ liệu: {data_path}")
        return

    # 2. Đọc file câu hỏi kiểm thử (đọc trước để chỉ sinh view cho các CSDL cần dùng)
    with open(data_path, "r", encoding="utf-8") as f:
        ground_truth_list = json.load(f)
    if args.limit:
        ground_truth_list = ground_truth_list[:args.limit]
        data_path = os.path.join(args.out_dir, "data_subset.json")  # để bước đánh giá dùng đúng tập con
        save_json(data_path, ground_truth_list)
    db_ids = sorted({item["db_id"] for item in ground_truth_list})
    missing = [d for d in db_ids if not os.path.exists(os.path.join(db_root_path, d, f"{d}.sqlite"))]
    if missing:
        print(f"[!] Thiếu CSDL trong {db_root_path}/: {', '.join(missing)} (chạy run_2models.sh để tạo liên kết)")
        return

    # 1. Kiểm tra và in Table Mapping
    print("--- KIỂM TRA BỘ TABLE MAPPINGS (LM STUDIO) ---")
    views_dict = build_view_mappings(view_path, db_ids)
    print(f"[*] Đã có sẵn mapping của {len(views_dict)} database.")

    for db_name, cfg in views_dict.items():
        print(f"\n[+] Table Mapping cho DB '{db_name}':")
        mapping_rule = cfg.get("view_mapping_rules", "").strip()
        print(mapping_rule if mapping_rule else "(Chưa có mapping rule)")
    print("-" * 50)

    predictions, details = {}, {}
    if args.resume and os.path.exists(pred_path):
        predictions = json.load(open(pred_path, encoding="utf-8"))
        if os.path.exists(detail_path):
            details = json.load(open(detail_path, encoding="utf-8"))
        print(f"[*] --resume: đã có {len(predictions)} câu, chạy tiếp phần còn lại.")

    print(f"\n=== BẮT ĐẦU CHẠY V-SQL VỚI LM STUDIO ({len(ground_truth_list)} câu) ===")
    t_start, n_done = time.time(), 0

    for idx, item in enumerate(ground_truth_list):
        q_id = str(item["question_id"])
        if q_id in predictions:
            continue
        db_id = item["db_id"]
        question = item["question"]

        # Bốc tách evidence từ dataset (hỗ trợ cả key 'evidence' hoặc 'hint')
        evidence = item.get("evidence", "") or item.get("hint", "")

        gold_sql = item.get("SQL", "")
        db_file = os.path.join(db_root_path, db_id, f"{db_id}.sqlite")

        print(f"\n[Câu hỏi {idx + 1}/{len(ground_truth_list)} - ID: {q_id}] DB: {db_id}")
        if not args.quiet:
            print(f"User Query: {question}")
            if evidence:
                print(f"Evidence  : {evidence}")

        db_cfg = views_dict.get(db_id, {})

        # Chạy quy trình 2 Stage của V-SQL kèm tham số evidence
        t0 = time.time()
        dummy_sql, final_sql = run_v_sql_inference(question, db_cfg, evidence=evidence, verbose=not args.quiet)

        # Làm sạch chuỗi SQL
        dummy_sql_clean = clean_sql_string(dummy_sql)
        final_sql_clean = clean_sql_string(final_sql)

        # Hiển thị kết quả Stage 1 và Stage 2
        print(f"Stage 1 (Dummy SQL): {dummy_sql_clean}")
        print(f"Stage 2 (Final SQL): {final_sql_clean}")

        # Thực thi câu lệnh trực tiếp trên SQLite và in kết quả
        pred_res = execute_sqlite_query(db_file, final_sql_clean)
        if not args.quiet:
            print("\n--- KẾT QUẢ THỰC THI TRÊN SQLITE ---")
            gold_res = execute_sqlite_query(db_file, gold_sql)
            print(f"-> Predicted Result : {pred_res}")
            print(f"-> Gold SQL Result  : {gold_res}")
        elif pred_res.startswith("[Lỗi"):
            print(f"-> {pred_res}")
        n_done += 1
        avg = (time.time() - t_start) / n_done
        left = sum(1 for x in ground_truth_list if str(x["question_id"]) not in predictions) - 1
        print(f"({time.time() - t0:.1f}s; trung bình {avg:.1f}s/câu, còn {left} câu ~ {left * avg / 60:.0f} phút)")
        print("-" * 50)

        # Định dạng chuẩn bắt buộc của file đánh giá BIRD: "{SQL}\t{db_id}"
        predictions[q_id] = f"{final_sql_clean}\t{db_id}"
        details[q_id] = {"db_id": db_id, "difficulty": item.get("difficulty"), "dummy_sql": dummy_sql_clean,
                         "final_sql": final_sql_clean, "secs": round(time.time() - t0, 1)}
        # 3. Ghi file kết quả sau mỗi câu để dừng giữa chừng không mất dữ liệu (chạy tiếp bằng --resume)
        save_json(pred_path, predictions)
        save_json(detail_path, details)

    print(f"\n[+] Đã lưu kết quả vào: {pred_path}")

    # 4. Kích hoạt script đánh giá EX
    if os.path.exists(eval_script):
        print("\n=== BẮT ĐẦU ĐÁNH GIÁ EXECUTION ACCURACY (EX) ===", flush=True)
        with open(eval_script, "r", encoding="utf-8") as f:
            eval_code = f.read()
        gt_arg = "--ground_truth_path" if "--ground_truth_path" in eval_code else "--ground_truth_sql_path"

        cmd = [
            sys.executable, eval_script,
            "--db_root_path", db_root_path,
            "--predicted_sql_path", pred_path,
            gt_arg, data_path,
            "--num_cpus", "4",
            "--meta_time_out", "30.0"
        ]
        subprocess.run(cmd)
    else:
        print(f"\n[!] Không tìm thấy script {eval_script}")


if __name__ == "__main__":
    main()
