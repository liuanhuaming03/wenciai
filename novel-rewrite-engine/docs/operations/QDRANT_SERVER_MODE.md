# Qdrant Server 模式

本项目默认可以使用本地文件型 Qdrant：

```bash
data/rag_db/qdrant_db
```

本地文件型 Qdrant 适合单任务调试，但不适合多个小说生成任务同时运行。多个进程同时打开同一个本地 Qdrant 文件目录时，会出现类似错误：

```text
Storage folder ... is already accessed by another instance of Qdrant client
```

解决方式是改用 Qdrant Server。所有生成任务都连接同一个服务，不再直接抢占本地文件锁。

## 1. 启动 Qdrant Server

项目提供了启动脚本：

```bash
cd novel-rewrite-engine
bash scripts/start_qdrant_server.sh
```

脚本会优先使用本机 `qdrant` 命令；如果没有，则尝试使用 Docker。

默认服务地址：

```bash
http://127.0.0.1:6333
```

默认服务数据目录：

```bash
data/rag_db/qdrant_server_storage
```

## 2. 写入 RAG 数据

新开一个终端，设置服务地址后重建 RAG：

```bash
cd novel-rewrite-engine
export QDRANT_URL=http://127.0.0.1:6333
python3.13 scripts/rebuild_rag.py
```

这一步会把两个集合写入 Qdrant Server：

```text
tomato_novels
splitter_outlines
```

## 3. 启动后端

后端启动时也要带同一个 `QDRANT_URL`：

```bash
cd backend
export QDRANT_URL=http://127.0.0.1:6333
./venv313/bin/python app.py
```

如果是从项目根目录启动，也可以：

```bash
export QDRANT_URL=http://127.0.0.1:6333
cd backend
./venv313/bin/python app.py
```

## 4. 验证

确认服务可访问：

```bash
curl http://127.0.0.1:6333/collections
```

确认生成器能查到片段：

```bash
cd novel-rewrite-engine
export QDRANT_URL=http://127.0.0.1:6333
python3.13 - <<'PY'
from generators import novel_generator as ng
col = ng._get_rag_collection()
print("collection_ok=", bool(col))
if col:
    print("count=", col.count())
PY
```

`collection_ok=True` 且 `count` 大于 0，说明正文生成时可以使用 RAG 参考片段。

## 5. 注意事项

- `QDRANT_URL` 不设置时，系统仍回退到本地文件型 Qdrant。
- 多任务并发生成时，建议必须设置 `QDRANT_URL`。
- `data/rag_db/qdrant_server_storage` 是运行时数据，不建议提交到 Git。
