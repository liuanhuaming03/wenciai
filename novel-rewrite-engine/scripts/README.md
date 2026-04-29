# scripts 目录说明

这里放项目维护脚本，不直接承载业务逻辑。

当前脚本：

- `validate_config.py`：校验核心 JSON 配置是否存在且合法。
- `clean_runtime_artifacts.py`：清理 `.DS_Store`、`__pycache__`、`*.pyc` 等运行垃圾。
- `run_generation.py`：标准小说生成入口。
- `run_rag_workspace.py`：标准 RAG 工作台启动入口。
- `rebuild_rag.py`：一键重建 chunk/outline RAG 并导出工作台数据。
- `score_results.py`：批量评分生成结果。
- `freeze_final_version.py`：把满意结果复制到 `outputs/final_versions/`。
- `run_generation.py`：统一小说生成入口，透传参数给 `generators/novel_generator_v18.py`。
- `rebuild_rag.py`：统一 RAG 重建/刷新入口，调用 RAG workspace 刷新脚本。
- `freeze_final_version.py`：把满意的生成小说复制到 `outputs/final_versions/`。
- `score_results.py`：批量评分入口；当前会先检查评分器依赖是否完整。
