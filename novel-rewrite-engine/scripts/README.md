# scripts 目录说明

这里放项目的对外命令入口和维护脚本，不直接承载核心业务逻辑。

推荐理解方式：

- `scripts/`：给人直接运行的稳定命令层
- `generators/`：真正承载生成、RAG、规划、写作实现的内部模块层

当前脚本：

- `validate_config.py`：校验核心 JSON 配置是否存在且合法。
- `clean_runtime_artifacts.py`：清理 `.DS_Store`、`__pycache__`、`*.pyc` 等运行垃圾。
- `run_generation.py`：统一小说生成入口，调用 `generators.cli`。
- `rebuild_rag.py`：一键重建 chunk/outline RAG 并导出工作台数据。
- `split_corpus_outlines.py`：按真实章节拆解 `corpus_100` 梗概库输入，用于建库，不替代线上第一阶段拆解脚本。
- `build_corpus_all.py`：把 `tomato_all_formatted_all/tomato_all_single_chapter_fixed` 同步为 `data/corpus_all`，并可继续调用 `split_corpus_outlines.py` 拆 outline。
- `query_corpus_split_progress.py`：查询 `corpus_all` 这类批量拆解任务的当前进度、最近完成文件和粗略 ETA。
- `backend_generate.py`：后端第三步写作桥接入口，读取 stdin JSON 并输出 JSONL 进度事件。
- `audit_unused_code.py`：生成当前链路代码审计清单，输出到 `docs/operations/unused_code_audit.md`。
- `start_qdrant_server.sh`：启动本地 Qdrant server 模式。

已归档脚本：

- 旧分析、诊断、评分、冻结满意版本、外部 tomato_all 格式化脚本已移动到 `../legacy/scripts/`。
- legacy 脚本仅供人工参考和恢复，不属于当前主阅读链路。

日常建议：

- 跑生成：`python3.13 scripts/run_generation.py`
- 查看 RAG 检索链路：启动主服务后打开 `http://127.0.0.1:5002/rag-debug`
- 重建 RAG：`python3.13 scripts/rebuild_rag.py`
- 拆 `corpus_100` 梗概：`python3.13 scripts/split_corpus_outlines.py`
  默认走 `deepseek-v4` 别名；若本地 `config/secrets/model_api_keys.json` 中该别名映射到 `deepseek-v4-pro`，拆解会直接走 `v4pro`。
- 构建 `corpus_all` 正文库：`python3.13 scripts/build_corpus_all.py`
- 构建 `corpus_all` 并继续拆 outline：`python3.13 scripts/build_corpus_all.py --split-outlines --split-resume-existing`
- 查看 `corpus_all` 拆解进度：`python3.13 scripts/query_corpus_split_progress.py`
- 校验配置：`python3.13 scripts/validate_config.py`
- 审计未使用代码：`python3.13 scripts/audit_unused_code.py`

如果需要改生成逻辑，不在 `scripts/` 里改，而是去 `generators/` 对应模块修改。
