#!/bin/zsh
set -euo pipefail

if [[ -f "$HOME/.zshrc" ]]; then
  source "$HOME/.zshrc"
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

# 加载 .env 环境变量（确保 VOLCENGINE_API_KEY 等变量可用）
for env_file in "$PROJECT_ROOT/.env" "$PROJECT_ROOT/backend/.env"; do
  if [[ -f "$env_file" ]]; then
    set -a
    source "$env_file"
    set +a
    break
  fi
done
PROJECT_DIR="${PROJECT_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"
DEFAULT_COOKIE_FILE="$PROJECT_DIR/scripts/changdu/cookies/changdu_cookie_final.json"
COOKIE_FILE="${COOKIE_FILE:-$DEFAULT_COOKIE_FILE}"
if [[ -x "$PROJECT_DIR/../backend/venv/bin/python" ]]; then
  PYTHON_BIN="${PYTHON_BIN:-$PROJECT_DIR/../backend/venv/bin/python}"
else
  PYTHON_BIN="${PYTHON_BIN:-python3}"
fi
TARGET_DATE="${1:-}"
RETAIN_DAYS="${RETAIN_DAYS:-7}"
TOP_N="${TOP_N:-20}"
RUNS_DIR="${RUNS_DIR:-$PROJECT_DIR/runs}"

if [[ -n "${TARGET_DATE}" ]]; then
  TARGET_ARGS=(--target-date "${TARGET_DATE}")
else
  TARGET_ARGS=()
fi

cd "$PROJECT_DIR"

"$PYTHON_BIN" "$PROJECT_DIR/scripts/daily_rank_once_pipeline.py" \
  "${TARGET_ARGS[@]}" \
  --top-n "$TOP_N" \
  --retain-days "$RETAIN_DAYS" \
  --runs-dir "$RUNS_DIR" \
  --changdu-cookie-file "$COOKIE_FILE" \
  --no-browser
