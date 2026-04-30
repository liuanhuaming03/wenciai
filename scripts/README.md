# scripts 目录说明

这里放项目的对外命令入口和维护脚本，不直接承载核心业务逻辑。

推荐理解方式：

- `scripts/`：给人直接运行的稳定命令层
- `generators/`：真正承载生成、RAG、规划、写作实现的内部模块层

当前脚本：

- `validate_config.py`：校验核心 JSON 配置是否存在且合法。
- `clean_runtime_artifacts.py`：清理 `.DS_Store`、`__pycache__`、`*.pyc` 等运行垃圾。
- `run_generation.py`：统一小说生成入口，调用 `generators.cli`。
- `run_rag_workspace.py`：统一 RAG 工作台启动入口。
- `rebuild_rag.py`：一键重建 chunk/outline RAG 并导出工作台数据。
- `score_results.py`：批量评分入口。
- `freeze_final_version.py`：把满意结果复制到 `outputs/final_versions/`。

日常建议：

- 跑生成：`python3.13 scripts/run_generation.py`
- 启动 RAG 工作台：`python3.13 scripts/run_rag_workspace.py`
- 重建 RAG：`python3.13 scripts/rebuild_rag.py`
- 校验配置：`python3.13 scripts/validate_config.py`

如果需要改生成逻辑，不在 `scripts/` 里改，而是去 `generators/` 对应模块修改。
