# create_views.py
import os
import re
import json
import sqlite3
import sqlparse
import openai
from openai import OpenAI
from prompts import get_view_creation_prompt
from config import SELECTED_MODEL

# Kết nối Local Server của LM Studio (Ollama cũng dùng được nếu chạy ở cổng 1234, xem run_2models.sh)
LM_STUDIO_URL = "http://localhost:1234/v1"
client = OpenAI(base_url=LM_STUDIO_URL, api_key="lm-studio")

# CSDL lớn (european_football_2 ~2.4K token schema) cần nhiều token để viết đủ các CREATE VIEW; 1000 dễ bị cắt.
VIEW_MAX_TOKENS = int(os.environ.get("VIEW_MAX_TOKENS", "3000"))


def get_db_schema(sqlite_path: str) -> str:
    """Đọc cấu trúc CREATE TABLE từ SQLite."""
    conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    cursor = conn.cursor()
    cursor.execute("SELECT sql FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()
    conn.close()
    return "\n\n".join([t[0] for t in tables if t[0] is not None])


def clean_sql(text: str) -> str:
    """Lấy SQL trong các khối ```sql ... ```. Model có thể trả nhiều khối (mỗi view một khối) nên ghép hết lại."""
    blocks = re.findall(r"```(?:sql)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if blocks:
        return "\n\n".join(b.strip() for b in blocks if b.strip())
    return text.strip()


def view_headers(views_sql: str, sqlite_path: str):
    """Lược đồ view cho bước B: tên view và cột THẬT của từng view.

    Bản cũ lấy views_sql.split("FROM")[0] nên chỉ giữ cột của view ĐẦU TIÊN, bước B không thấy các view khác.
    Bản này tạo từng view dưới dạng TEMP VIEW trên kết nối chỉ đọc rồi đọc PRAGMA table_info. View nào lỗi
    (sai tên cột, sai cú pháp) thì lấy phần trước FROM của chính câu lệnh đó và ghi lỗi lại.
    """
    stmts = [s.strip().rstrip(";") for s in sqlparse.split(views_sql) if re.match(r"\s*CREATE\b", s, re.I)]
    conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    headers, errors = [], []
    for stmt in stmts:
        m = re.match(r"\s*CREATE\s+(?:TEMP\w*\s+)?VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([\w$]+)", stmt, re.I)
        if not m:
            continue
        name = m.group(1)
        try:
            conn.execute(f'DROP VIEW IF EXISTS temp."{name}"')
            conn.execute(re.sub(r"CREATE\s+(?:TEMP\w*\s+)?VIEW", "CREATE TEMP VIEW", stmt, count=1, flags=re.I))
            cols = [r[1] for r in conn.execute(f'PRAGMA temp.table_info("{name}")')]
            headers.append(f"CREATE VIEW {name} ({', '.join(cols)});")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")
            headers.append(re.split(r"\bFROM\b", stmt, maxsplit=1, flags=re.I)[0].strip())
    conn.close()
    return "\n\n".join(headers), errors, len(headers)


def generate_view_rules_for_db(db_id: str, sqlite_path: str) -> dict:
    raw_schema = get_db_schema(sqlite_path)
    prompt = get_view_creation_prompt(raw_schema)

    try:
        response = client.chat.completions.create(
            model=SELECTED_MODEL,  # LM Studio tự động nhận diện model đang nạp
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=VIEW_MAX_TOKENS,
        )
        choice = response.choices[0]
        views_sql = clean_sql(choice.message.content or "")
        if choice.finish_reason == "length":
            print(f"[!] DB {db_id}: mô-đun A bị cắt ở max_tokens={VIEW_MAX_TOKENS}, view cuối có thể dở dang.")

        view_schema_header, view_errors, n_views = view_headers(views_sql, sqlite_path)
        print(f"[*] DB {db_id}: {n_views} view, {len(view_errors)} view lỗi")
        for err in view_errors:
            print(f"    - {err}")

        return {
            "view_schema": view_schema_header,
            "view_mapping_rules": views_sql,
            "table_schemas": raw_schema,
            "view_errors": view_errors,
            "truncated": choice.finish_reason == "length",
        }
    except (openai.APIConnectionError, openai.NotFoundError) as e:
        raise RuntimeError(f"Không gọi được LLM ({SELECTED_MODEL}) tại {LM_STUDIO_URL}: {e}") from e
    except Exception as e:
        print(f"[!] Lỗi kết nối LM Studio cho DB {db_id}: {e}")
        return {
            "view_schema": f"View v_{db_id}",
            "view_mapping_rules": "",
            "table_schemas": raw_schema
        }


def build_view_mappings(out_file: str = None, db_ids=None):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    db_root = os.path.join(base_dir, "mini_dev_databases")
    out_file = out_file or os.path.join(base_dir, "data", "view_mappings.json")
    os.makedirs(os.path.dirname(out_file), exist_ok=True)

    existing_mappings = {}
    if os.path.exists(out_file):
        try:
            with open(out_file, "r", encoding="utf-8") as f:
                existing_mappings = json.load(f)
            print(f"[*] Đã có sẵn mapping của {len(existing_mappings)} database.")
        except Exception:
            existing_mappings = {}

    if not os.path.exists(db_root):
        print(f"[!] Không tìm thấy thư mục {db_root}!")
        return existing_mappings

    db_names = sorted(d for d in os.listdir(db_root) if os.path.isdir(os.path.join(db_root, d)))
    if db_ids is not None:  # chỉ sinh view cho các CSDL có câu hỏi trong tập dữ liệu đang chạy
        db_names = [d for d in db_names if d in set(db_ids)]
    for db_id in db_names:
        if db_id in existing_mappings and existing_mappings[db_id].get("view_mapping_rules"):
            print(f"[SKIP] DB '{db_id}' đã có mapping.")
            continue

        sqlite_file = os.path.join(db_root, db_id, f"{db_id}.sqlite")
        if not os.path.exists(sqlite_file):
            continue

        print(f"[CREATE] Đang tạo view mapping cho DB '{db_id}' qua LM Studio...")
        mapping_data = generate_view_rules_for_db(db_id, sqlite_file)
        existing_mappings[db_id] = mapping_data

        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(existing_mappings, f, indent=4, ensure_ascii=False)

    return existing_mappings


if __name__ == "__main__":
    build_view_mappings()
