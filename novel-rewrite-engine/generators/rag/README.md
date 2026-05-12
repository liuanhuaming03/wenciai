# RAG 目录说明

当前职责：

- `build_chunk_rag.py`：构建正文/风格片段库。
- `build_outline_rag.py`：构建梗概库。
- `chunk_labeler.py`：调用模型标注 chunk。
- `semantic_chunker.py`：语义切块。
- `vector_store.py`：Qdrant 向量库适配。
- `export_rag_db.py`：导出 RAG 数据。
- 当前 RAG 检索链路调试页由主站提供：`http://127.0.0.1:5002/rag-debug`，页面文件在 `frontend/rag_debug.html`。

后续建议拆成 `build/`、`runtime/`、`export/`、`workspace/` 四层。
