#!/bin/zsh
set -euo pipefail

if [[ -f "$HOME/.zshrc" ]]; then
  source "$HOME/.zshrc"
fi

PROJECT_DIR="/Users/anan/PycharmProjects/wenciai/novel-splitter"
COOKIE_FILE="$PROJECT_DIR/scripts/changdu/cookies/changdu_cookie_final.json"
PYTHON_BIN="${PYTHON_BIN:-python3}"
TARGET_DATE="${1:-}"
RETAIN_DAYS="${RETAIN_DAYS:-7}"
TOP_N="${TOP_N:-20}"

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
  --changdu-cookie-file "$COOKIE_FILE"
