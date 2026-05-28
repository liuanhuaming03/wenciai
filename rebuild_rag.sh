#!/usr/bin/env bash
# 一键重建云端向量库 (独立环境 /www/data/rag_venv, 不依赖 wenciai_v2)
set -euo pipefail

cd /www/wwwroot/wenciai_v3/novel-rewrite-engine

export QDRANT_URL=http://127.0.0.1:6333
export RAG_EMBED_MODEL=/www/data/models/sbert-local
export VOLC_API_KEY="${VOLC_API_KEY:-}"
export PYTHONPATH="$PWD:$PYTHONPATH"

# 从 .env 读取 API Key (如果未设置)
if [ -z "$VOLC_API_KEY" ] && [ -f /www/wwwroot/wenciai_v3/.env ]; then
    VOLC_API_KEY=$(grep -E '^VOLCENGINE_API_KEY=' /www/wwwroot/wenciai_v3/.env | head -1 | cut -d'=' -f2-)
fi

rm -rf outputs/chunk_label_cache/*
/www/data/rag_venv/bin/python3 scripts/rebuild_rag.py 2>&1 | tee /tmp/rag_rebuild.log

echo ""
echo "outlines: $(curl -s http://127.0.0.1:6333/collections/splitter_outlines | python3 -c 'import sys,json;print(json.load(sys.stdin)["result"]["points_count"])') 条"
echo "chunks:  $(curl -s http://127.0.0.1:6333/collections/tomato_novels | python3 -c 'import sys,json;print(json.load(sys.stdin)["result"]["points_count"])') 条"
echo "done"
