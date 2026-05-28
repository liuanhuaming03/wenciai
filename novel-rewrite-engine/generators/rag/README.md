# RAG 目录说明

当前职责：

- `build/`：构建期代码。
  - `build_chunk_rag.py`：构建正文/风格片段库。
  - `build_outline_rag.py`：构建梗概库。
  - `chunk_labeler.py`：调用模型标注 chunk 路由。
  - `semantic_chunker.py`：语义切块。
- `runtime/`：生成时召回、rerank、few-shot 组装。
- `export/`：导出 RAG 数据给调试/浏览页面。
- `workspace/`：Qdrant 向量库适配与本地工作区说明。

外部维护入口仍然是 `scripts/rebuild_rag.py`，RAG 检索链路调试页由主站提供：`http://127.0.0.1:5002/rag-debug`，页面文件在 `frontend/rag_debug.html`。
