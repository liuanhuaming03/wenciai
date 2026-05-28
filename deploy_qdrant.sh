#!/usr/bin/env bash
# ============================================================
# Qdrant 云端向量库一键部署脚本 (wenciai_v3)
# 基于 Qdrant云端向量库部署记录_v2 + 本地连接云端Qdrant向量库配置
# 部署日期: 2026-05-11
# ============================================================
set -euo pipefail

# —— 颜色输出 ——
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
ok()    { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
err()   { echo -e "${RED}[ERR]${NC}   $*"; }
banner(){ echo -e "\n${GREEN}============================================================${NC}"; echo -e "${GREEN} $*${NC}"; echo -e "${GREEN}============================================================${NC}\n"; }

# ============================================================
# 配置变量 (按实际环境修改)
# ============================================================
PROJECT_ROOT="${PROJECT_ROOT:-/www/wwwroot/wenciai_v3}"
NRE_DIR="${PROJECT_ROOT}/novel-rewrite-engine"
CORPUS_ROOT="${CORPUS_ROOT:-${NRE_DIR}/data/corpus_100}"
VENV_DIR="${VENV_DIR:-/www/data/rag_venv}"
QDRANT_STORAGE="${QDRANT_STORAGE:-/www/data/qdrant_storage}"
MODEL_DIR="${MODEL_DIR:-/www/data/models/sbert-local}"
QDRANT_PORT="${QDRANT_PORT:-6333}"
QDRANT_CONTAINER="${QDRANT_CONTAINER:-wenciai-qdrant}"

# API Key (从环境变量或 .env 读取,运行前必须设置)
VOLC_API_KEY="${VOLC_API_KEY:-}"

# —— 参数解析 ——
SKIP_QDRANT=false
SKIP_MODEL=false
SKIP_SPLIT=true
SKIP_OUTLINES=false
SKIP_CHUNKS=false
SKIP_VERIFY=false
DRY_RUN=false

usage() {
    cat <<EOF
用法: bash deploy_qdrant.sh [选项]

选项:
  --project-root PATH    项目根目录 (默认: /www/wwwroot/wenciai_v3)
  --corpus-root PATH     RAG 语料根目录 (默认: novel-rewrite-engine/data/corpus_100)
  --volc-key KEY         火山引擎 API Key
  --skip-qdrant          跳过 Qdrant Docker 部署
  --skip-model           跳过嵌入模型部署
  --run-split            在服务器上执行语料拆解（默认使用已上传的本地拆解结果）
  --skip-split           跳过语料拆解
  --skip-outlines        跳过梗概库构建
  --skip-chunks          跳过正文片段库构建
  --skip-verify          跳过最终验证
  --dry-run              仅打印将要执行的步骤,不实际执行
  -h, --help             显示帮助

示例:
  # 全新环境一键部署
  bash deploy_qdrant.sh --volc-key "your-api-key"

  # 仅重建正文片段库 (Qdrant + 模型 + 梗概库已就绪)
  bash deploy_qdrant.sh --skip-qdrant --skip-model --skip-outlines

  # 试跑: 只打印步骤不执行
  bash deploy_qdrant.sh --dry-run
EOF
    exit 0
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --project-root) PROJECT_ROOT="$2"; shift 2 ;;
        --corpus-root)  CORPUS_ROOT="$2"; shift 2 ;;
        --volc-key)     VOLC_API_KEY="$2"; shift 2 ;;
        --skip-qdrant)  SKIP_QDRANT=true; shift ;;
        --skip-model)   SKIP_MODEL=true; shift ;;
        --run-split)    SKIP_SPLIT=false; shift ;;
        --skip-split)   SKIP_SPLIT=true; shift ;;
        --skip-outlines) SKIP_OUTLINES=true; shift ;;
        --skip-chunks)  SKIP_CHUNKS=true; shift ;;
        --skip-verify)  SKIP_VERIFY=true; shift ;;
        --dry-run)      DRY_RUN=true; shift ;;
        -h|--help)      usage ;;
        *) err "未知参数: $1"; usage ;;
    esac
done

NRE_DIR="${PROJECT_ROOT}/novel-rewrite-engine"
CORPUS_ROOT="${CORPUS_ROOT:-${NRE_DIR}/data/corpus_100}"
VENV_DIR="${VENV_DIR:-/www/data/rag_venv}"

# ============================================================
# 工具函数
# ============================================================
run() {
    if $DRY_RUN; then
        echo -e "  ${YELLOW}[DRY-RUN]${NC} $*"
    else
        info "执行: $*"
        eval "$@"
    fi
}

check_root() {
    if [[ $EUID -ne 0 ]]; then
        err "请用 root 运行此脚本"
        exit 1
    fi
}

step_pass()  { ok "$1 ✓"; }
step_fail()  { err "$1 ✗"; exit 1; }

# ============================================================
# Step 0: 前置检查
# ============================================================
preflight() {
    banner "Step 0: 前置检查"

    # 检查必要命令
    for cmd in docker python3 pip3 curl; do
        if command -v $cmd &>/dev/null; then
            ok "命令可用: $cmd"
        else
            step_fail "缺少命令: $cmd"
        fi
    done

    # 检查项目目录
    if [[ ! -d "$PROJECT_ROOT" ]]; then
        err "项目目录不存在: $PROJECT_ROOT"
        warn "请确认项目已部署到此路径,或使用 --project-root 指定正确路径"
        exit 1
    fi
    ok "项目目录: $PROJECT_ROOT"

    # 检查 novel-rewrite-engine
    if [[ ! -d "$NRE_DIR" ]]; then
        step_fail "RAG 引擎目录不存在: $NRE_DIR"
    fi
    ok "RAG 引擎: $NRE_DIR"

    # 检查数据源
    local bestseller_dir="${CORPUS_ROOT}/bestseller"
    local outline_dir="${CORPUS_ROOT}/outline"
    if [[ ! -d "$bestseller_dir" ]]; then
        step_fail "正文语料目录不存在: $bestseller_dir"
    fi
    run mkdir -p "$outline_dir"
    local bestseller_count=$(ls "$bestseller_dir/"*.txt 2>/dev/null | wc -l)
    local outline_count=$(ls "$outline_dir/"*拆解结果.txt 2>/dev/null | wc -l)
    info "数据源: $CORPUS_ROOT"
    info "数据源: bestseller ${bestseller_count} 篇, outline ${outline_count} 篇"

    # 检查 API Key
    if [[ -z "$VOLC_API_KEY" ]]; then
        # 尝试从 .env 读取
        if [[ -f "$PROJECT_ROOT/.env" ]]; then
            VOLC_API_KEY=$(grep -E '^VOLCENGINE_API_KEY=' "$PROJECT_ROOT/.env" | head -1 | cut -d'=' -f2-)
        fi
    fi
    if [[ -z "$VOLC_API_KEY" ]]; then
        err "未设置 VOLC_API_KEY, 请用 --volc-key 指定或写入 .env"
        exit 1
    fi
    ok "API Key 已配置 (长度: ${#VOLC_API_KEY})"
    export VOLCENGINE_API_KEY="${VOLCENGINE_API_KEY:-$VOLC_API_KEY}"
    export NOVEL_SPLIT_API_KEY="${NOVEL_SPLIT_API_KEY:-$VOLC_API_KEY}"

    # 检查配置文件
    for conf in "$NRE_DIR/config/generator/novel_config.json" "$NRE_DIR/config/rag/rag_chunk_build.json" "$NRE_DIR/config/rag/rag_outline_build.json"; do
        if [[ -f "$conf" ]]; then
            ok "配置文件: $(basename $conf)"
        else
            step_fail "缺少配置文件: $conf"
        fi
    done
}

# ============================================================
# Step 1: Qdrant Docker 部署
# ============================================================
deploy_qdrant() {
    banner "Step 1: Qdrant Server 部署"

    if $SKIP_QDRANT; then
        warn "跳过 Qdrant 部署 (--skip-qdrant)"
        return
    fi

    # 1.1 创建存储目录
    if [[ ! -d "$QDRANT_STORAGE" ]]; then
        run mkdir -p "$QDRANT_STORAGE"
        run chmod 755 "$QDRANT_STORAGE"
        ok "存储目录已创建: $QDRANT_STORAGE"
    else
        ok "存储目录已存在: $QDRANT_STORAGE"
    fi

    # 1.2 检查是否已有容器在运行
    if docker ps --format '{{.Names}}' | grep -q "^${QDRANT_CONTAINER}$"; then
        warn "容器 $QDRANT_CONTAINER 已在运行中"
        info "如果需要重建,请手动执行: docker stop $QDRANT_CONTAINER && docker rm $QDRANT_CONTAINER"
    elif docker ps -a --format '{{.Names}}' | grep -q "^${QDRANT_CONTAINER}$"; then
        warn "容器 $QDRANT_CONTAINER 已存在但未运行,尝试启动..."
        run docker start "$QDRANT_CONTAINER"
    else
        # 1.3 启动新容器
        info "启动 Qdrant Docker 容器..."
        run docker run -d --restart always --name "$QDRANT_CONTAINER" \
            -p ${QDRANT_PORT}:6333 \
            -v "${QDRANT_STORAGE}:/qdrant/storage" \
            qdrant/qdrant:latest
        ok "容器已启动"
    fi

    # 1.4 等待 Qdrant 就绪
    info "等待 Qdrant 就绪..."
    for i in $(seq 1 20); do
        if curl -s "http://127.0.0.1:${QDRANT_PORT}" &>/dev/null; then
            ok "Qdrant 已就绪 (尝试 $i 次)"
            break
        fi
        sleep 2
    done

    # 1.5 验证挂载
    info "验证数据挂载..."
    local host_collections=$(ls "$QDRANT_STORAGE/collections/" 2>/dev/null | wc -l)
    local container_collections=$(docker exec "$QDRANT_CONTAINER" ls /qdrant/storage/collections/ 2>/dev/null | wc -l)
    info "宿主机 collection 数: $host_collections, 容器内 collection 数: $container_collections"

    # 1.6 健康检查
    run "curl -s http://127.0.0.1:${QDRANT_PORT}/collections | python3 -m json.tool | head -10"
    ok "Qdrant Server 部署完成"
}

# ============================================================
# Step 2: 嵌入模型部署
# ============================================================
deploy_model() {
    banner "Step 2: 嵌入模型部署"

    if $SKIP_MODEL; then
        warn "跳过模型部署 (--skip-model)"
        return
    fi

    if [[ -f "$MODEL_DIR/model.safetensors" ]]; then
        ok "模型已存在: $MODEL_DIR ($(du -sh "$MODEL_DIR" | cut -f1))"
    else
        warn "模型未找到: $MODEL_DIR"
        warn "模型文件需要从本地 Mac 打包上传,无法自动下载 (避免 hf-mirror 问题)"
        echo ""
        info "请按以下步骤操作:"
        echo ""
        echo "  # 在本地 Mac 上执行:"
        echo "  python3 -c \""
        echo "  from sentence_transformers import SentenceTransformer"
        echo "  m = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')"
        echo "  m.save('/Users/ruanjingyi/Desktop/sbert-local')"
        echo "  \""
        echo "  cd ~/Desktop && tar -czhf sbert-local.tar.gz sbert-local/"
        echo "  scp sbert-local.tar.gz root@124.174.31.51:/www/data/"
        echo ""
        echo "  # 然后在服务器上执行:"
        echo "  mkdir -p $MODEL_DIR"
        echo "  tar -xzf /www/data/sbert-local.tar.gz -C $MODEL_DIR"
        echo "  ls -lh $MODEL_DIR/model.safetensors  # 期望 449MB"
        echo ""
        if ! $DRY_RUN; then
            warn "模型未就绪,脚本将继续但后续构建会失败"
            read -p "按回车继续(跳过模型),或 Ctrl+C 退出..."
        fi
    fi

    # 验证模型加载
    if [[ -f "$MODEL_DIR/model.safetensors" ]]; then
        if [[ -f "$VENV_DIR/bin/python" ]]; then
            run "$VENV_DIR/bin/python -c \"from sentence_transformers import SentenceTransformer; m = SentenceTransformer('$MODEL_DIR'); v = m.encode(['测试']); print(f'维度: {v.shape}'); assert v.shape == (1, 384), '维度不对'\""
            ok "模型加载验证通过 (384维)"
        fi
    fi
}

# ============================================================
# Step 3: Python 环境检查
# ============================================================
setup_python_env() {
    banner "Step 3: Python 环境 (独立于项目, 位于 /www/data/rag_venv)"

    if [[ ! -f "$VENV_DIR/bin/python3" ]]; then
        info "创建独立虚拟环境..."
        run python3 -m venv "$VENV_DIR"
        run "$VENV_DIR/bin/pip" install --upgrade pip -q
        run "$VENV_DIR/bin/pip" install torch --index-url https://download.pytorch.org/whl/cpu
        run "$VENV_DIR/bin/pip" install qdrant-client sentence-transformers tqdm requests
        ok "环境创建完成: $VENV_DIR"
    else
        ok "环境已存在: $VENV_DIR"
    fi

    # 快速验证
    if "$VENV_DIR/bin/python3" -c "from qdrant_client import QdrantClient; from sentence_transformers import SentenceTransformer; print('OK')" 2>/dev/null; then
        ok "依赖验证通过"
    else
        warn "依赖缺失,重新安装..."
        run "$VENV_DIR/bin/pip" install torch --index-url https://download.pytorch.org/whl/cpu
        run "$VENV_DIR/bin/pip" install qdrant-client sentence-transformers tqdm requests
    fi
}

# ============================================================
# Step 4: 配置文件检查与修复
# ============================================================
setup_config() {
    banner "Step 4: 配置文件"

    # 4.1 确保 novel_config.json 中 Qdrant URL 正确
    local config_file="$NRE_DIR/config/generator/novel_config.json"
    if [[ -f "$config_file" ]]; then
        # 检查 rag_settings.url
        local rag_url=$("$VENV_DIR/bin/python" -c "
import json
c = json.load(open('$config_file'))
print(c.get('rag_settings', {}).get('url', ''))
" 2>/dev/null)
        local outline_url=$("$VENV_DIR/bin/python" -c "
import json
c = json.load(open('$config_file'))
print(c.get('outline_rag', {}).get('url', ''))
" 2>/dev/null)

        if [[ "$rag_url" != "http://127.0.0.1:6333" || "$outline_url" != "http://127.0.0.1:6333" ]]; then
            info "更新 rag_settings.url → http://127.0.0.1:6333"
            if $DRY_RUN; then
                echo -e "  ${YELLOW}[DRY-RUN]${NC} $VENV_DIR/bin/python - <<PY"
            else
                "$VENV_DIR/bin/python" - <<PY
import json
f = '$config_file'
with open(f, encoding='utf-8') as r:
    c = json.load(r)
c['rag_settings']['url'] = 'http://127.0.0.1:6333'
c['outline_rag']['url'] = 'http://127.0.0.1:6333'
with open(f, 'w', encoding='utf-8') as w:
    json.dump(c, w, ensure_ascii=False, indent=2)
print('config updated')
PY
            fi
        fi
        ok "novel_config.json: rag_settings.url + outline_rag.url → http://127.0.0.1:6333"
    fi

    # 4.2 确保 .env 有 QDRANT_URL
    if [[ -f "$PROJECT_ROOT/.env" ]]; then
        if ! grep -q "^QDRANT_URL=" "$PROJECT_ROOT/.env" 2>/dev/null; then
            echo "QDRANT_URL=http://127.0.0.1:6333" >> "$PROJECT_ROOT/.env"
            ok ".env: 已追加 QDRANT_URL"
        else
            ok ".env: QDRANT_URL 已配置"
        fi
    fi

    # 4.3 确保 model_api_keys.json 存在
    local keys_file="$NRE_DIR/config/secrets/model_api_keys.json"
    if [[ ! -f "$keys_file" ]]; then
        info "创建 model_api_keys.json..."
        run mkdir -p "$(dirname "$keys_file")"
        cat > "$keys_file" << EOF
{
  "volc": {
    "api_key": "",
    "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "model_id": "deepseek-v3-2-251201"
  }
}
EOF
        ok "model_api_keys.json 已创建 (api_key 由环境变量注入)"
    else
        ok "model_api_keys.json 已存在"
    fi
}

# ============================================================
# Step 5: 构建向量库
# ============================================================
build_collections() {
    banner "Step 5: 拆解语料并构建向量库"

    cd "$NRE_DIR"

    # 设置环境变量
    export QDRANT_URL="http://127.0.0.1:6333"
    export RAG_EMBED_MODEL="$MODEL_DIR"
    export CHUNK_INPUT_DIR="${CORPUS_ROOT}/bestseller"
    export CHUNK_OUTLINE_DIR="${CORPUS_ROOT}/outline"
    export OUTLINE_INPUT_DIR="${CORPUS_ROOT}/outline"
    export CORPUS_BESTSELLER_DIR="$CHUNK_INPUT_DIR"
    export CORPUS_OUTLINE_DIR="$OUTLINE_INPUT_DIR"
    export VOLC_API_KEY="$VOLC_API_KEY"
    export VOLCENGINE_API_KEY="${VOLCENGINE_API_KEY:-$VOLC_API_KEY}"
    export NOVEL_SPLIT_API_KEY="${NOVEL_SPLIT_API_KEY:-$VOLC_API_KEY}"
    export PYTHONPATH="$PROJECT_ROOT/backend:$NRE_DIR:$NRE_DIR/generators/rag:$NRE_DIR/generators:${PYTHONPATH:-}"

    info "CHUNK_INPUT_DIR=$CHUNK_INPUT_DIR"
    info "OUTLINE_INPUT_DIR=$OUTLINE_INPUT_DIR"

    if $SKIP_SPLIT; then
        warn "使用已上传的本地拆解结果，跳过服务器语料拆解"
    else
        banner "  5.0 拆解当前语料库"
        run "$VENV_DIR/bin/python3" scripts/split_corpus_outlines.py
    fi

    local outline_count
    outline_count=$(find "$OUTLINE_INPUT_DIR" -maxdepth 1 -type f -name '*拆解结果.txt' | wc -l | tr -d ' ')
    local body_count
    body_count=$(find "$CHUNK_INPUT_DIR" -maxdepth 1 -type f -name '*.txt' | wc -l | tr -d ' ')
    info "拆解结果: ${outline_count} 篇 / 正文: ${body_count} 篇"
    if [[ "$outline_count" -eq 0 || "$outline_count" -lt "$body_count" ]]; then
        step_fail "拆解结果不完整，请先在本地完成拆解并上传 ${OUTLINE_INPUT_DIR}"
    fi

    # 5.1 梗概库
    if $SKIP_OUTLINES; then
        warn "跳过梗概库构建 (--skip-outlines)"
    else
        banner "  5.1 构建梗概库 (splitter_outlines)"
        run "$VENV_DIR/bin/python" scripts/rebuild_rag.py --skip-chunks --skip-export
    fi

    # 5.2 正文片段库
    if $SKIP_CHUNKS; then
        warn "跳过正文片段库构建 (--skip-chunks)"
    else
        banner "  5.2 构建正文片段库 (tomato_novels)"
        run "$VENV_DIR/bin/python" scripts/rebuild_rag.py --skip-outlines --skip-export
    fi

    # 5.3 导出工作台
    banner "  5.3 导出 RAG 工作台"
    run "$VENV_DIR/bin/python" scripts/rebuild_rag.py --skip-chunks --skip-outlines
}

# ============================================================
# Step 6: 验证
# ============================================================
verify_deployment() {
    banner "Step 6: 部署验证"

    if $SKIP_VERIFY; then
        warn "跳过验证 (--skip-verify)"
        return
    fi

    # 6.1 Qdrant 服务
    info "6.1 Qdrant 服务状态"
    if curl -s "http://127.0.0.1:${QDRANT_PORT}/collections" | python3 -m json.tool 2>/dev/null | grep -q "tomato_novels"; then
        ok "Qdrant API 正常, 包含 tomato_novels 集合"
    else
        step_fail "Qdrant 集合验证失败"
    fi

    # 6.2 集合数据量
    info "6.2 集合数据量"
    local outlines_count=$(curl -s "http://127.0.0.1:${QDRANT_PORT}/collections/splitter_outlines" | python3 -c "import sys,json; print(json.load(sys.stdin)['result']['points_count'])" 2>/dev/null || echo "0")
    local chunks_count=$(curl -s "http://127.0.0.1:${QDRANT_PORT}/collections/tomato_novels" | python3 -c "import sys,json; print(json.load(sys.stdin)['result']['points_count'])" 2>/dev/null || echo "0")
    echo "  splitter_outlines: ${outlines_count} 条 (期望 ~341)"
    echo "  tomato_novels:     ${chunks_count} 条 (期望 ~4138)"

    if [[ "$outlines_count" -gt 300 ]] && [[ "$chunks_count" -gt 3000 ]]; then
        ok "集合数据量正常"
    else
        warn "集合数据量偏低,请检查构建日志"
    fi

    # 6.3 持久化
    info "6.3 持久化验证"
    run "ls -la $QDRANT_STORAGE/collections/ 2>/dev/null || echo '  (目录为空或不存在)'"
    run "du -sh $QDRANT_STORAGE/ 2>/dev/null"

    # 6.4 抽样数据质量
    info "6.4 抽样数据质量"
    curl -s -X POST "http://127.0.0.1:${QDRANT_PORT}/collections/tomato_novels/points/scroll" \
        -H "Content-Type: application/json" \
        -d '{"limit":3,"with_payload":true,"with_vector":false}' \
        | python3 -c "
import sys, json
data = json.load(sys.stdin)
points = data.get('result', {}).get('points', [])
for p in points:
    meta = p.get('payload', {})
    print(f\"  id={p['id'][:20]}... type={meta.get('record_type','?')}/{meta.get('snippet_type','')} phase={meta.get('story_phase_tag','?')} func={meta.get('scene_function_tag','?')}\")
" 2>/dev/null

    # 6.5 标签缓存
    local cache_count=$(ls "$NRE_DIR/outputs/chunk_label_cache/"*.json 2>/dev/null | wc -l)
    info "LLM 标签缓存: ${cache_count} 个文件"
    if [[ "$cache_count" -gt 0 ]]; then
        ok "LLM 标注管道正常工作"
    fi
}

# ============================================================
# Step 7: 重启 Web 服务 (可选)
# ============================================================
restart_web_service() {
    banner "Step 7: Web 服务"

    if systemctl is-active --quiet wenciai 2>/dev/null; then
        info "重启 wenciai 服务..."
        run systemctl restart wenciai
        ok "wenciai 服务已重启"
    elif [[ -f "$PROJECT_ROOT/gunicorn_conf.py" ]]; then
        info "检测到 gunicorn 配置,但未通过 systemd 管理"
        warn "请手动重启后端使 RAG 配置生效:"
        echo "  cd $PROJECT_ROOT && gunicorn -c gunicorn_conf.py wsgi:app"
    else
        warn "未检测到 Web 服务管理方式,请手动重启后端"
    fi
}

# ============================================================
# 主流程
# ============================================================
main() {
    banner "Qdrant 云端向量库一键部署 (wenciai_v3)"

    if $DRY_RUN; then
        warn "DRY-RUN 模式: 仅打印步骤,不实际执行"
    fi

    echo "配置概览:"
    echo "  项目根目录:    $PROJECT_ROOT"
    echo "  RAG 引擎:      $NRE_DIR"
    echo "  RAG 语料:      $CORPUS_ROOT"
    echo "  虚拟环境:      $VENV_DIR"
    echo "  Qdrant 存储:   $QDRANT_STORAGE"
    echo "  嵌入模型:      $MODEL_DIR"
    echo "  Qdrant 端口:   $QDRANT_PORT"
    echo ""

    check_root
    preflight
    deploy_qdrant
    deploy_model
    setup_python_env
    setup_config
    build_collections
    verify_deployment
    restart_web_service

    banner "部署完成!"
    echo ""
    echo "验证命令:"
    echo "  curl http://127.0.0.1:${QDRANT_PORT}/collections | python3 -m json.tool"
    echo "  docker ps | grep ${QDRANT_CONTAINER}"
    echo "  ls $QDRANT_STORAGE/collections/"
    echo ""
    echo "本地连接 (Mac 开发机):"
    echo "  在 .env 中设置: QDRANT_URL=http://124.174.31.51:6333"
    echo "  curl http://124.174.31.51:6333/collections"
    echo ""
}

main "$@"
