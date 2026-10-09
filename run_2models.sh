#!/bin/bash
# Chạy lại pipeline V-SQL của Loan với Ollama, mỗi model lưu kết quả riêng.
#   bash run_2models.sh                         # 500 câu mini-dev: qwen3-4b-2507-16k rồi qwen2.5-coder-16k
#   bash run_2models.sh qwen2.5-coder-16k       # chỉ một model
#   DATA=data/Test.json bash run_2models.sh     # 6 câu cũ
#   LIMIT=3 bash run_2models.sh                 # thử nhanh 3 câu đầu
#   RESTART=1 bash run_2models.sh               # xóa kết quả cũ, chạy lại từ đầu (mặc định: chạy tiếp --resume)
# Kết quả: results_loan/<bird500|test6>/<model>/ gồm run.log, view_mappings.json, predict_dev.json,
#          predict_detail.json (dummy SQL + final SQL từng câu), score_ex.txt.
# Code của Loan gọi cứng http://localhost:1234/v1 (cổng LM Studio) nên script cho Ollama nghe ở cổng 1234.
# Tắt LM Studio trước khi chạy. Đừng để máy ngủ khi chạy 500 câu (script dùng caffeinate nếu có).
set -eo pipefail
cd "$(dirname "$0")"
PORT=1234
export OLLAMA_HOST=127.0.0.1:$PORT
DATA=${DATA:-data/mini_dev_sqlite.json}
case "$DATA" in *Test.json) TAG=test6 ;; *) TAG=bird500 ;; esac
[ -n "$LIMIT" ] && TAG="${TAG}_limit$LIMIT"
MODELS=("$@")
[ ${#MODELS[@]} -eq 0 ] && MODELS=(qwen3-4b-2507-16k qwen2.5-coder-16k)

# 1. venv + thư viện. requirements.txt thiếu func_timeout, pymysql, psycopg2 mà bước đánh giá cần.
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q -r requirements.txt func_timeout pymysql psycopg2-binary

# 2. Đủ 11 CSDL: liên kết tới thư mục MINIDEV có sẵn (repo của Loan chỉ có superhero)
SRC=../mini_dev_data/MINIDEV/dev_databases
if [ -d "$SRC" ]; then
  for d in "$SRC"/*/; do
    n=$(basename "$d")
    [ -e "mini_dev_databases/$n" ] || ln -s "../$SRC/$n" "mini_dev_databases/$n"
  done
fi

# 3. Ollama ở cổng 1234
is_ollama() { curl -s -m 2 "http://$OLLAMA_HOST/api/version" | grep -q '"version"'; }
STARTED=""
if is_ollama; then
  echo "[*] Ollama đã chạy ở cổng $PORT"
elif lsof -i ":$PORT" >/dev/null 2>&1; then
  echo "[!] Cổng $PORT đang bị chương trình khác dùng (LM Studio?). Tắt nó rồi chạy lại."; exit 1
else
  echo "[*] Bật Ollama ở cổng $PORT (log: ollama_$PORT.log)"
  ollama serve > "ollama_$PORT.log" 2>&1 &
  STARTED=$!
  trap '[ -n "$STARTED" ] && kill $STARTED 2>/dev/null' EXIT
  for i in $(seq 1 30); do is_ollama && break; sleep 1; done
  is_ollama || { echo "[!] Ollama không lên, xem ollama_$PORT.log"; exit 1; }
fi

# 4. Model ngữ cảnh 16K (mặc định Ollama chỉ vài K token, prompt mô-đun C của CSDL lớn sẽ bị cắt)
make_model() {
  local name=$1 base=$2
  if ! ollama list | awk '{print $1}' | grep -qx "$name:latest"; then
    echo "[*] Tạo $name từ $base"
    ollama pull "$base"
    printf 'FROM %s\nPARAMETER num_ctx 16384\n' "$base" > "Modelfile.$name"
    ollama create "$name" -f "Modelfile.$name"
  fi
}
make_model qwen3-4b-2507-16k qwen3:4b-instruct-2507-q4_K_M   # = qwen/qwen3-4b-2507 của LM Studio
make_model qwen2.5-coder-16k qwen2.5-coder:7b

KEEP=""
command -v caffeinate >/dev/null && KEEP="caffeinate -i"

# 5. Chạy từng model
for M in "${MODELS[@]}"; do
  OUT="results_loan/$TAG/$M"
  mkdir -p "$OUT"
  [ -n "$RESTART" ] && rm -f "$OUT"/predict_dev.json "$OUT"/predict_detail.json "$OUT"/view_mappings.json
  echo; echo "==================== $M ($DATA) ===================="
  EXTRA=(--resume)
  [ -n "$LIMIT" ] && EXTRA+=(--limit "$LIMIT")
  [ "$TAG" != test6 ] && EXTRA+=(--quiet)
  LLM_MODEL="$M" PYTHONUNBUFFERED=1 $KEEP python3 run_demo_LLM.py --data "$DATA" --out_dir "$OUT" "${EXTRA[@]}" 2>&1 | tee -a "$OUT/run.log"
  GT="$DATA"; [ -n "$LIMIT" ] && GT="$OUT/data_subset.json"
  echo; echo "--- Chấm lại theo question_id ($M) ---"
  python3 score_ex.py "$OUT/predict_dev.json" --data "$GT" 2>&1 | tee "$OUT/score_ex.txt"
done
echo; echo "Xong. Kết quả trong results_loan/$TAG/<model>/"
