#!/bin/bash

set -e

PROJECT_DIR="/www/wwwroot/wenciai_v3"
GIT_URL="https://gitee.com/ruan-jingyi-03/wenciai.git"
GIT_BRANCH="main"

PYTHON_BIN="/usr/bin/python3"
VENV_DIR="$PROJECT_DIR/backend/venv"
PIP_BIN="$VENV_DIR/bin/pip"
GUNICORN_BIN="$VENV_DIR/bin/gunicorn"
GUARD_BIN="$VENV_DIR/bin/python"

APP_MODULE="wsgi:app"
APP_PORT="5002"
APP_USER="www"
APP_GROUP="www"

PID_FILE="$PROJECT_DIR/gunicorn.pid"
LOG_DIR="/www/wwwlogs/python/wenciai_v3"
ACCESS_LOG="$LOG_DIR/gunicorn_access.log"
ERROR_LOG="$LOG_DIR/gunicorn_error.log"
HEADLESS_GUARD_LOG="$LOG_DIR/headless_guard.log"
RUNTIME_DIR="$PROJECT_DIR/runtime"
HEADLESS_GUARD_PID="$RUNTIME_DIR/headless_guard.pid"
HEADLESS_GUARD_SCRIPT="$PROJECT_DIR/novel-splitter/scripts/headless_guard.py"

ENV_FILE="$PROJECT_DIR/.env"

export HOME=/root
export PYTHONDONTWRITEBYTECODE=1
export PYTHONUNBUFFERED=1

echo "--------------------------------------------------------"
echo ">>> 文辞AI 自动化部署启动: $(date '+%Y-%m-%d %H:%M:%S')"
echo "--------------------------------------------------------"

git config --global --add safe.directory "$PROJECT_DIR"

cd "$PROJECT_DIR"

echo "[Step 1] 正在拉取最新代码..."
git fetch origin
git reset --hard "origin/$GIT_BRANCH"

echo "[Step 2] 检查 Python 虚拟环境..."
if [ ! -d "$VENV_DIR" ]; then
    echo ">>> 创建虚拟环境: $VENV_DIR"
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"

echo "[Step 3] 升级 pip/setuptools/wheel"
"$PIP_BIN" install --upgrade pip setuptools wheel

echo "[Step 4] 安装 Python 依赖..."
"$PIP_BIN" install -r "$PROJECT_DIR/backend/requirements.txt"

echo "[Step 5] 检查 .env 文件..."
if [ ! -f "$ENV_FILE" ]; then
    echo "[ERROR] 未检测到 $ENV_FILE"
    exit 1
fi

echo "[Step 6] 准备日志目录..."
mkdir -p "$LOG_DIR"
mkdir -p "$RUNTIME_DIR"
touch "$ACCESS_LOG" "$ERROR_LOG"
chown -R "$APP_USER":"$APP_GROUP" "$LOG_DIR"

echo "[Step 7] 停止旧服务..."
if [ -f "$PID_FILE" ]; then
    OLD_PID=$(cat "$PID_FILE" || true)
    if [ -n "$OLD_PID" ] && ps -p "$OLD_PID" > /dev/null 2>&1; then
        kill -TERM "$OLD_PID" || true
        sleep 5
        if ps -p "$OLD_PID" > /dev/null 2>&1; then
            kill -9 "$OLD_PID" || true
        fi
    fi
    rm -f "$PID_FILE"
fi

PORT_PIDS=$(lsof -tiTCP:"$APP_PORT" -sTCP:LISTEN || true)
if [ -n "$PORT_PIDS" ]; then
    kill -TERM $PORT_PIDS || true
    sleep 3
    STILL_RUNNING=$(lsof -tiTCP:"$APP_PORT" -sTCP:LISTEN || true)
    if [ -n "$STILL_RUNNING" ]; then
        kill -9 $STILL_RUNNING || true
    fi
fi

echo "[Step 7.5] 注入 RAG/Qdrant 环境变量..."
export QDRANT_URL="${QDRANT_URL:-http://127.0.0.1:6333}"
export RAG_EMBED_MODEL="${RAG_EMBED_MODEL:-/www/data/models/sbert-local}"
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
export TRANSFORMERS_OFFLINE="${TRANSFORMERS_OFFLINE:-$HF_HUB_OFFLINE}"
echo "QDRANT_URL=$QDRANT_URL"
echo "RAG_EMBED_MODEL=$RAG_EMBED_MODEL"
echo "HF_HUB_OFFLINE=$HF_HUB_OFFLINE"
echo "TRANSFORMERS_OFFLINE=$TRANSFORMERS_OFFLINE"

echo "[Step 7.6] 预清理异常 headless 浏览器进程..."
if [ -f "$HEADLESS_GUARD_SCRIPT" ]; then
    "$GUARD_BIN" "$HEADLESS_GUARD_SCRIPT" \
        --kill \
        --max-rss-mb 900 \
        --max-total-rss-mb 1200 \
        --min-available-mb 1536 \
        --min-age-seconds 60 \
        --log-file "$HEADLESS_GUARD_LOG" || true
fi

echo "[Step 8] 启动 Gunicorn..."
"$GUNICORN_BIN" \
    --daemon \
    --chdir "$PROJECT_DIR" \
    --workers 1 \
    --threads 2 \
    --worker-class sync \
    --user "$APP_USER" \
    --group "$APP_GROUP" \
    --bind "0.0.0.0:$APP_PORT" \
    --pid "$PID_FILE" \
    --access-logfile "$ACCESS_LOG" \
    --error-logfile "$ERROR_LOG" \
    --log-level info \
    "$APP_MODULE"

sleep 5

echo "[Step 9] 健康检查..."
if curl -fsS "http://127.0.0.1:$APP_PORT/api/workflow/metadata" >/dev/null; then
    echo ">>> 部署成功，服务已启动: http://127.0.0.1:$APP_PORT"
else
    echo "[ERROR] 服务启动失败，请检查日志："
    echo "tail -f $ERROR_LOG"
    exit 1
fi

echo "[Step 10] 启动 headless 守护..."
if [ -f "$HEADLESS_GUARD_SCRIPT" ]; then
    pkill -f "headless_guard.py --loop" >/dev/null 2>&1 || true
    nohup "$GUARD_BIN" "$HEADLESS_GUARD_SCRIPT" \
        --loop \
        --kill \
        --interval-seconds 600 \
        --max-rss-mb 900 \
        --max-total-rss-mb 1200 \
        --min-available-mb 1536 \
        --min-age-seconds 180 \
        --pid-file "$HEADLESS_GUARD_PID" \
        --log-file "$HEADLESS_GUARD_LOG" >/dev/null 2>&1 &
    sleep 1
    if pgrep -af "headless_guard.py --loop" >/dev/null 2>&1; then
        echo ">>> headless 守护已启动，日志：$HEADLESS_GUARD_LOG"
    else
        echo "[WARN] headless 守护未成功启动，请手动检查：tail -f $HEADLESS_GUARD_LOG"
    fi
fi

echo "--------------------------------------------------------"
echo ">>> 文辞AI 部署完成: $(date '+%Y-%m-%d %H:%M:%S')"
echo "--------------------------------------------------------"
