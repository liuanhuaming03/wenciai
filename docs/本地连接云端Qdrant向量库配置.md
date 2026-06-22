# 本地连接云端 Qdrant 向量库配置

## 前置条件

- 服务器 Qdrant Docker 容器已启动（`docker ps | grep qdrant`）
- 云端两个集合已构建：`splitter_outlines` + `tomato_novels`
- 火山引擎安全组已放行 TCP 6333 端口

## 一、本地项目需要配置的文件

### 1. `.env.local` — 本地覆盖配置

```
QDRANT_URL=http://124.174.31.51:6333
RAG_EMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
REVERSE_INTRO_QDRANT_MAX_SCAN=1200
```

后端启动时会按顺序加载 `.env`、`backend/.env`、`.env.local`、`backend/.env.local`，后加载的本地配置会覆盖前面的默认值。

### 2. 无需修改（已验证通过）

以下文件**不需要修改**，已自动支持 `QDRANT_URL` 环境变量：

| 文件 | 说明 |
|------|------|
| `backend/services/rewrite_engine/bridge.py` | `_build_env()` 使用 `os.environ.copy()`，会透传 `QDRANT_URL` 给子进程，且不在 strip 列表中 |
| `novel-rewrite-engine/generators/rag/workspace/vector_store.py` | 优先读取 `QDRANT_URL` 环境变量，有值则走 Server 模式，无值则回退本地文件模式 |
| `novel-rewrite-engine/generators/novel_generator.py` | RAG 初始化时从 `os.getenv("QDRANT_URL")` 读取 |
| `backend/app.py` | 导语定制模式会优先通过 `QDRANT_URL` 直连云端 `tomato_novels` 集合召回参考片段，失败后才降级读取本地 `rag_exports` |

## 二、验证连通性

```bash
curl http://124.174.31.51:6333/collections
```

应返回两个集合：

```json
{
  "result": {
    "collections": [
      {"name": "splitter_outlines"},
      {"name": "tomato_novels"}
    ]
  },
  "status": "ok"
}
```

## 三、启动本地项目

```bash
cd backend
python3 app.py
```

浏览器打开 `http://localhost:5002`，走三步流程。第三步「AI 重写正文」时，bridge 子进程会自动连接云端 Qdrant 检索参考片段。

## 四、调用链路

```
本地 Flask (app.py)
  → bridge.generate_novel()
    → subprocess(backend_generate.py) + env[QDRANT_URL=http://124.174.31.51:6333]
      → novel_generator._get_rag_collection()
        → vector_store.create_vector_store(url="http://124.174.31.51:6333")
          → QdrantClient(url=...) → HTTP → 云端 Qdrant Server
```

## 五、关键配置汇总

| 配置项 | 位置 | 值 |
|------|------|------|
| QDRANT_URL | 本地 `.env` | `http://124.174.31.51:6333` |
| HF_HUB_OFFLINE | 本地 `.env` | `1` (强制离线加载嵌入模型,避免 HF SSL 超时) |
| Qdrant 端口 | 服务器 Docker | `6333:6333` |
| 安全组规则 | 火山引擎控制台 | TCP 6333 入方向 |
| 容器重启策略 | 服务器 Docker | `--restart always` |
| 数据目录 | 服务器 | `/www/data/qdrant_storage` |
| 嵌入模型 | 服务器 | `/www/data/models/sbert-local` (384维) |
| Python 环境 | 服务器 | `/www/data/rag_venv` (独立,不依赖项目目录) |
| 一键重建脚本 | 服务器 | `bash /www/wwwroot/wenciai_v3/rebuild_rag.sh` |

## 六、故障排查

### RAG 返回 0 个参考片段

1. 确认 `.env.local` 中 `QDRANT_URL=http://124.174.31.51:6333`
2. 确认 `.env.local` 中 `HF_HUB_OFFLINE=1`（防止 HuggingFace SSL 超时导致 embedding 失败）
3. `curl http://124.174.31.51:6333/collections` 确认云端可达
4. 后端重启后重试

### bridge 子进程嵌入模型加载失败

`backend/services/rewrite_engine/bridge.py` 已注入 `HF_HUB_OFFLINE=1`，强制子进程使用本地缓存模型。本地需确保模型已下载到 `~/.cache/huggingface/`。
