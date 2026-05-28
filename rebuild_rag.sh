#!/usr/bin/env bash
# 一键拆解当前语料库、重建云端向量库，并重启线上服务。
set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-/www/wwwroot/wenciai_v3}"
NRE_DIR="${PROJECT_ROOT}/novel-rewrite-engine"
CORPUS_ROOT="${CORPUS_ROOT:-${NRE_DIR}/data/corpus_100}"
VENV_DIR="${VENV_DIR:-/www/data/rag_venv}"
MODEL_DIR="${MODEL_DIR:-/www/data/models/sbert-local}"
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
QDRANT_PORT="${QDRANT_PORT:-6333}"
WEB_SERVICE="${WEB_SERVICE:-wenciai}"
FORCE_RESPLIT="${FORCE_RESPLIT:-0}"
SKIP_SPLIT="${SKIP_SPLIT:-1}"
SKIP_RESTART="${SKIP_RESTART:-0}"
SPLIT_LIMIT="${SPLIT_LIMIT:-0}"
REQUIRE_COMPLETE_OUTLINES="${REQUIRE_COMPLETE_OUTLINES:-1}"
LOG_FILE="${LOG_FILE:-/tmp/rag_rebuild.log}"

log() { echo "[$(date '+%F %T')] $*"; }
fail() { echo "[ERR] $*" >&2; exit 1; }

cd "$NRE_DIR"

export RAG_EMBED_MODEL="$MODEL_DIR"
export CHUNK_INPUT_DIR="${CORPUS_ROOT}/bestseller"
export CHUNK_OUTLINE_DIR="${CORPUS_ROOT}/outline"
export OUTLINE_INPUT_DIR="${CORPUS_ROOT}/outline"
export CORPUS_BESTSELLER_DIR="$CHUNK_INPUT_DIR"
export CORPUS_OUTLINE_DIR="$OUTLINE_INPUT_DIR"
export PYTHONPATH="$PROJECT_ROOT/backend:$NRE_DIR:$NRE_DIR/generators:$NRE_DIR/generators/rag:${PYTHONPATH:-}"
export VOLC_API_KEY="${VOLC_API_KEY:-}"
export VOLCENGINE_API_KEY="${VOLCENGINE_API_KEY:-}"
export NOVEL_SPLIT_API_KEY="${NOVEL_SPLIT_API_KEY:-}"

if [[ ! -d "$CHUNK_INPUT_DIR" ]]; then
    fail "正文语料目录不存在: $CHUNK_INPUT_DIR"
fi
mkdir -p "$OUTLINE_INPUT_DIR" outputs/chunk_label_cache

if [[ -z "$VOLCENGINE_API_KEY" && -f "$PROJECT_ROOT/.env" ]]; then
    VOLCENGINE_API_KEY=$(grep -E '^VOLCENGINE_API_KEY=' "$PROJECT_ROOT/.env" | head -1 | cut -d'=' -f2- || true)
    export VOLCENGINE_API_KEY
fi
if [[ -z "$VOLC_API_KEY" ]]; then
    VOLC_API_KEY="$VOLCENGINE_API_KEY"
    export VOLC_API_KEY
fi
if [[ -z "$NOVEL_SPLIT_API_KEY" ]]; then
    NOVEL_SPLIT_API_KEY="$VOLCENGINE_API_KEY"
    export NOVEL_SPLIT_API_KEY
fi
if [[ -z "$VOLCENGINE_API_KEY" ]]; then
    fail "未找到 VOLCENGINE_API_KEY，请写入 $PROJECT_ROOT/.env 或在执行前导出环境变量"
fi

log "项目: $PROJECT_ROOT"
log "语料: $CORPUS_ROOT"
log "正文目录: $CHUNK_INPUT_DIR"
log "拆解目录: $OUTLINE_INPUT_DIR"
log "Qdrant: $QDRANT_URL"
log "嵌入模型: $RAG_EMBED_MODEL"

if [[ "$SKIP_SPLIT" != "1" ]]; then
    split_args=()
    if [[ "$FORCE_RESPLIT" == "1" ]]; then
        split_args+=(--force)
    fi
    if [[ "$SPLIT_LIMIT" != "0" ]]; then
        split_args+=(--limit "$SPLIT_LIMIT")
    fi
    log "Step 1/4 拆解当前语料库"
    "$VENV_DIR/bin/python3" scripts/split_corpus_outlines.py "${split_args[@]}" 2>&1 | tee /tmp/corpus_split.log
else
    log "Step 1/4 使用已上传的本地拆解结果 (SKIP_SPLIT=1)"
fi

outline_count=$(find "$OUTLINE_INPUT_DIR" -maxdepth 1 -type f -name '*拆解结果.txt' | wc -l | tr -d ' ')
body_count=$(find "$CHUNK_INPUT_DIR" -maxdepth 1 -type f -name '*.txt' | wc -l | tr -d ' ')
log "拆解结果: ${outline_count} 篇 / 正文: ${body_count} 篇"
if [[ "$outline_count" -eq 0 ]]; then
    fail "拆解结果为空，停止重建向量库"
fi
if [[ "$REQUIRE_COMPLETE_OUTLINES" == "1" && "$outline_count" -lt "$body_count" ]]; then
    fail "拆解结果少于正文语料，请先在本地完成拆解并上传 ${OUTLINE_INPUT_DIR}；如需临时允许不完整结果，设置 REQUIRE_COMPLETE_OUTLINES=0"
fi

log "Step 2/4 清理标签缓存"
rm -rf outputs/chunk_label_cache/*

log "Step 3/4 构建向量库并导出工作台"
"$VENV_DIR/bin/python3" scripts/rebuild_rag.py 2>&1 | tee "$LOG_FILE"

echo ""
echo "outlines: $(curl -s "${QDRANT_URL}/collections/splitter_outlines" | python3 -c 'import sys,json;print(json.load(sys.stdin)["result"]["points_count"])') 条"
echo "chunks:  $(curl -s "${QDRANT_URL}/collections/tomato_novels" | python3 -c 'import sys,json;print(json.load(sys.stdin)["result"]["points_count"])') 条"

if [[ "$SKIP_RESTART" != "1" ]]; then
    log "Step 4/4 重新链接线上服务"
    if systemctl is-active --quiet "$WEB_SERVICE" 2>/dev/null; then
        systemctl restart "$WEB_SERVICE"
        log "服务已重启: $WEB_SERVICE"
    else
        log "未检测到 systemd 服务 $WEB_SERVICE，请按线上部署方式手动重启后端"
    fi
else
    log "Step 4/4 跳过服务重启 (SKIP_RESTART=1)"
fi

log "done"
