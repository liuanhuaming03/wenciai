# Qdrant Server 模式部署指南

## 背景

项目 RAG 功能依赖 Qdrant 向量库，支持两种模式：

| 模式 | 配置 | 并发支持 | 适用场景 |
|------|------|---------|---------|
| 本地文件 | 零配置 | 不支持 | 单任务、开发调试 |
| **Server** | 设 `QDRANT_URL` 环境变量 | 支持 | 生产环境、多任务并发 |

本地文件模式在多个生成任务同时运行时会出现错误：

```
Storage folder ... is already accessed by another instance of Qdrant client
```

生产环境建议使用 Server 模式。

---

## 第一步：启动 Qdrant Server

SSH 到服务器，进入项目目录：

```bash
cd /www/wwwroot/wenciai_v3/novel-rewrite-engine
bash scripts/start_qdrant_server.sh
```

脚本会自动选择可用方式启动（优先级：本地二进制 > 系统命令 > Docker）。

服务默认运行在 `http://127.0.0.1:6333`，数据存储在 `data/rag_db/qdrant_server_storage/`。

### 如果三种方式都没有

宝塔上装 Docker 最方便：

```bash
yum install docker -y && systemctl start docker
```

然后重新运行启动脚本。

---

## 第二步：重建 RAG 向量数据

另开一个终端，推荐直接从项目根目录执行当前一键重建脚本：

```bash
cd /www/wwwroot/wenciai_v3
bash rebuild_rag.sh
```

如果只想单独运行引擎内部 RAG 重建脚本，再使用：

```bash
cd /www/wwwroot/wenciai_v3/novel-rewrite-engine
export QDRANT_URL=http://127.0.0.1:6333
python3 scripts/rebuild_rag.py
```

这一步把原始语料编码成向量，写入 Qdrant Server 的两个集合：
- `tomato_novels` — 正文参考片段
- `splitter_outlines` — 梗概相似小说检索

---

## 第三步：后端配置环境变量

### 方式一：宝塔 Python 项目配置

在宝塔「网站 → Python 项目」中，添加环境变量：

```
QDRANT_URL=http://127.0.0.1:6333
```

### 方式二：.env 文件

在项目根目录的 `.env` 文件中添加一行：

```
QDRANT_URL=http://127.0.0.1:6333
```

然后重启后端服务。日常部署时 `deploy_bt.sh` 会自动注入当前线上默认值。

---

## 第四步：验证

确认 Qdrant 服务可访问：

```bash
curl http://127.0.0.1:6333/collections
```

返回 JSON 中包含 `tomato_novels` 和 `splitter_outlines` 两个集合即表示正常。

确认生成器能检索到片段：

```bash
cd novel-rewrite-engine
export QDRANT_URL=http://127.0.0.1:6333
python3 - <<'PY'
from generators import novel_generator as ng
col = ng._get_rag_collection()
print("collection_ok =", bool(col))
if col:
    print("count =", col.count())
PY
```

`collection_ok = True` 且 `count > 0`，说明第三步 AI 重写正文时能正常命中参考片段。也可以打开 `https://wenci.tianzhi8888.com/rag-debug` 和 `https://wenci.tianzhi8888.com/rag-library` 做可视化验证。

---

## 注意事项

- `QDRANT_URL` 不设置时，系统自动回退到本地文件模式
- `data/rag_db/qdrant_server_storage/` 是运行时数据，不要提交到 Git
- 多任务并发时**必须**设置 `QDRANT_URL`
