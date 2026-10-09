"""Chấm lại EX theo question_id cho một lần chạy, kèm EX theo mức độ khó và theo CSDL.

    python3 score_ex.py results_loan/bird500/<model>/predict_dev.json --data data/mini_dev_sqlite.json
    python3 score_ex.py results_loan/<model>/predict_dev.json            # 6 câu data/Test.json

Ghép dự đoán với gold theo question_id (không theo thứ tự), bỏ câu trùng, so kết quả theo tập như BIRD,
giới hạn 30 giây mỗi câu, mở CSDL chỉ đọc. Câu không có dự đoán tính là sai.
"""
import argparse
import json
import os
import sqlite3
import time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
LEVELS = ["simple", "moderate", "challenging"]


def run(db, sql, limit=30.0):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    start = time.time()
    con.set_progress_handler(lambda: 1 if time.time() - start > limit else 0, 10000)
    try:
        return set(con.execute(sql).fetchall()), None
    except Exception as e:  # noqa: BLE001
        return None, str(e)
    finally:
        con.close()


def pct(ok, n):
    return f"{100 * ok / n:5.1f}% ({ok}/{n})" if n else "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pred")
    ap.add_argument("--data", default=os.path.join(HERE, "data", "Test.json"))
    ap.add_argument("--verbose", action="store_true", help="in từng câu (mặc định chỉ in khi ít hơn 20 câu)")
    args = ap.parse_args()

    pred = json.load(open(args.pred, encoding="utf-8"))
    gold = {}
    for x in json.load(open(args.data, encoding="utf-8")):
        gold.setdefault(str(x["question_id"]), x)
    verbose = args.verbose or len(gold) < 20
    by_level, by_db = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    errors = defaultdict(int)
    ok_all = 0
    for qid, x in gold.items():
        db = os.path.join(HERE, "mini_dev_databases", x["db_id"], f"{x['db_id']}.sqlite")
        sql = str(pred.get(qid, "")).split("\t")[0]
        g, _ = run(db, x["SQL"])
        p, err = run(db, sql) if sql else (None, "không có dự đoán")
        good = p is not None and p == g
        ok_all += good
        for d, k in ((by_level, x["difficulty"]), (by_db, x["db_id"])):
            d[k][0] += good
            d[k][1] += 1
        if err:
            errors[err.split(":")[0]] += 1
        if verbose:
            print(f"  {qid:>5} {x['difficulty']:11s} {'ĐÚNG' if good else 'SAI '}  {err or ''}")
    print(f"Dự đoán có trong file: {sum(1 for q in gold if q in pred)}/{len(gold)}")
    print("EX theo mức độ khó: " + ", ".join(f"{l} {pct(*by_level[l])}" for l in LEVELS if by_level[l][1]))
    if len(by_db) > 1:
        print("EX theo CSDL:")
        for db in sorted(by_db):
            print(f"  {db:26s} {pct(*by_db[db])}")
    if errors:
        print("SQL không chạy được: " + ", ".join(f"{k} {v}" for k, v in sorted(errors.items(), key=lambda kv: -kv[1])))
    print(f"EX theo question_id (bỏ câu trùng): {ok_all}/{len(gold)} = {100 * ok_all / len(gold):.1f}%")


if __name__ == "__main__":
    main()
