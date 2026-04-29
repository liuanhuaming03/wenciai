# RAG 目录说明

当前职责：

- `build_chunk_rag_v19.py`：构建正文/风格片段库。
- `build_outline_rag_v19.py`：构建梗概库。
- `chunk_labeler_v1.py`：调用模型标注 chunk。
- `semantic_chunker_v1.py`：语义切块。
- `vector_store_adapter.py`：Qdrant 向量库适配。
- `export_rag_db.py`：导出 RAG 工作台 bundle。
- `rag_workspace.html`：本地 RAG 可视化工作台。
- `refresh_rag_workspace.py`：刷新工作台数据。
- `run_rag_workspace.py`：启动本地工作台服务。

后续建议拆成 `build/`、`runtime/`、`export/`、`workspace/` 四层。

