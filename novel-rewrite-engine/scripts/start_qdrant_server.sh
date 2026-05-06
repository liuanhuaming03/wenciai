#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
QDRANT_STORAGE="${QDRANT_STORAGE:-$ROOT_DIR/data/rag_db/qdrant_server_storage}"
QDRANT_PORT="${QDRANT_PORT:-6333}"
QDRANT_GRPC_PORT="${QDRANT_GRPC_PORT:-6334}"

mkdir -p "$QDRANT_STORAGE"

LOCAL_QDRANT="$ROOT_DIR/.local/bin/qdrant"

if [[ -x "$LOCAL_QDRANT" ]]; then
  echo "Starting local Qdrant binary on http://127.0.0.1:$QDRANT_PORT"
  echo "Storage: $QDRANT_STORAGE"
  exec env QDRANT__STORAGE__STORAGE_PATH="$QDRANT_STORAGE" \
    QDRANT__SERVICE__HTTP_PORT="$QDRANT_PORT" \
    QDRANT__SERVICE__GRPC_PORT="$QDRANT_GRPC_PORT" \
    "$LOCAL_QDRANT" --disable-telemetry
fi

if command -v qdrant >/dev/null 2>&1; then
  echo "Starting Qdrant binary on http://127.0.0.1:$QDRANT_PORT"
  echo "Storage: $QDRANT_STORAGE"
  exec env QDRANT__STORAGE__STORAGE_PATH="$QDRANT_STORAGE" \
    QDRANT__SERVICE__HTTP_PORT="$QDRANT_PORT" \
    QDRANT__SERVICE__GRPC_PORT="$QDRANT_GRPC_PORT" \
    qdrant --disable-telemetry
fi

if command -v docker >/dev/null 2>&1; then
  echo "Starting Qdrant Docker container on http://127.0.0.1:$QDRANT_PORT"
  echo "Storage: $QDRANT_STORAGE"
  exec docker run --rm \
    --name wenciai-qdrant \
    -p "$QDRANT_PORT:6333" \
    -p "$QDRANT_GRPC_PORT:6334" \
    -v "$QDRANT_STORAGE:/qdrant/storage" \
    qdrant/qdrant:latest
fi

cat <<EOF
未找到 qdrant 或 docker，暂时无法自动启动 Qdrant Server。

可选安装方式：
1. 安装 Docker 后重新运行：
   bash scripts/start_qdrant_server.sh

2. 安装 Qdrant 二进制后重新运行：
   QDRANT__STORAGE__STORAGE_PATH="$QDRANT_STORAGE" qdrant --disable-telemetry

服务启动后，在另一个终端执行：
   export QDRANT_URL=http://127.0.0.1:$QDRANT_PORT
   python3.13 scripts/rebuild_rag.py

然后再启动后端，多个正文生成任务就会共享同一个 Qdrant Server。
EOF
exit 1
