#!/bin/zsh
set -euo pipefail

if [[ -f "$HOME/.zshrc" ]]; then
  source "$HOME/.zshrc"
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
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
  --changdu-cookie-file "$COOKIE_FILE"
