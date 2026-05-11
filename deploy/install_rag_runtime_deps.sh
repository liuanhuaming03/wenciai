#!/usr/bin/env bash
# Install RAG/Qdrant runtime dependencies into the currently active Python env.
#
# Usage on the server:
#   cd /www/wwwroot/wenciai_v3
#   unset _BT_PROJECT_ENV && source /www/server/panel/script/btpyprojectenv.sh wenciai_v3
#   source /www/server/python_project/vhost/env/wenciai_v3.env
#   bash deploy/install_rag_runtime_deps.sh

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-/www/wwwroot/wenciai_v3}"
ENGINE_DIR="$PROJECT_ROOT/novel-rewrite-engine"
if [ -z "${PYTHON_BIN:-}" ]; then
    if command -v python >/dev/null 2>&1; then
        PYTHON_BIN="python"
    else
        PYTHON_BIN="python3"
    fi
fi
QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
RAG_EMBED_MODEL="${RAG_EMBED_MODEL:-/www/data/models/sbert-local}"
HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"

log() {
    printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$*"
}

fail() {
    printf '\n[ERROR] %s\n' "$*" >&2
    exit 1
}

cd "$PROJECT_ROOT" || fail "项目目录不存在: $PROJECT_ROOT"

log "Python 环境"
"$PYTHON_BIN" - <<'PY'
import sys
print("executable =", sys.executable)
print("version    =", sys.version.replace("\n", " "))
if sys.prefix == sys.base_prefix and sys.executable.startswith("/usr/bin/"):
    raise SystemExit(
        "当前使用的是系统 Python，不是项目虚拟环境。请先 source 宝塔项目环境，"
        "或用 PYTHON_BIN=/path/to/venv/bin/python bash deploy/install_rag_runtime_deps.sh"
    )
PY

log "升级 pip 基础工具"
"$PYTHON_BIN" -m pip install --upgrade pip setuptools wheel

log "安装 RAG/Qdrant 运行依赖"
"$PYTHON_BIN" -m pip install --upgrade \
    qdrant-client \
    sentence-transformers \
    transformers \
    torch \
    tqdm \
    requests

log "检查环境变量"
export QDRANT_URL
export RAG_EMBED_MODEL
export HF_HUB_OFFLINE
export TRANSFORMERS_OFFLINE="${TRANSFORMERS_OFFLINE:-$HF_HUB_OFFLINE}"
echo "QDRANT_URL=$QDRANT_URL"
echo "RAG_EMBED_MODEL=$RAG_EMBED_MODEL"
echo "HF_HUB_OFFLINE=$HF_HUB_OFFLINE"
echo "TRANSFORMERS_OFFLINE=$TRANSFORMERS_OFFLINE"

if [ ! -d "$ENGINE_DIR" ]; then
    fail "小说重写引擎目录不存在: $ENGINE_DIR"
fi

if [ ! -d "$RAG_EMBED_MODEL" ]; then
    echo "[WARN] RAG_EMBED_MODEL 目录不存在: $RAG_EMBED_MODEL"
    echo "[WARN] 如果服务器需要离线加载 embedding 模型，请先确认模型目录已准备好。"
fi

log "检查 Qdrant 集合"
"$PYTHON_BIN" - <<'PY'
import json
import os
import urllib.request

base = os.environ["QDRANT_URL"].rstrip("/")
for name in ("tomato_novels", "splitter_outlines"):
    url = f"{base}/collections/{name}"
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    result = data.get("result") or {}
    print(f"{name}: status={result.get('status')} points={result.get('points_count')}")
PY

log "用项目生成器自检 RAG 初始化"
cd "$ENGINE_DIR" || fail "无法进入引擎目录: $ENGINE_DIR"
"$PYTHON_BIN" - <<'PY'
from generators import novel_generator as ng

print("rag enabled:", ng._rag_enabled())
print("outline rag enabled:", ng._outline_rag_enabled())

col = ng._get_rag_collection()
print("chunk collection ok:", bool(col))
if col:
    print("chunk count:", col.count())

outline_col = ng._get_outline_collection()
print("outline collection ok:", bool(outline_col))
if outline_col:
    print("outline count:", outline_col.count())

if not col or not outline_col:
    raise SystemExit("RAG 初始化失败，请查看上方错误。")
PY

log "完成。请重启宝塔 Python 项目 / Gunicorn，让网站进程加载新依赖。"
