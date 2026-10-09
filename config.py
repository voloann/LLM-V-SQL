# config.py
import os

# Chỉnh sửa tên mô hình tại đây, hoặc đặt biến môi trường LLM_MODEL khi chạy (run_2models.sh dùng cách này):
SELECTED_MODEL = os.environ.get("LLM_MODEL", "qwen2.5-coder-16k")
