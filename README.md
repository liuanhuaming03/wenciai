# small_system_v2 小说生成系统

这是一个本地短篇小说生成系统，核心能力包括：

- 根据梗概/拆解结果生成 10 章短篇小说。
- 使用 Qdrant RAG 从爆款库召回结构、语言风格、few-shot 参考片段。
- 对正文做格式后处理、语言质检和低信息句修复。
- 导出 RAG trace，可在 HTML 工作台中查看召回片段和 few-shot 注入。
- 使用评分器对生成小说做规则评分。

## 推荐运行入口

对外统一优先使用 `scripts/`：

```bash
python3.13 scripts/run_generation.py
python3.13 scripts/run_rag_workspace.py
python3.13 scripts/rebuild_rag.py
python3.13 scripts/validate_config.py
python3.13 scripts/clean_runtime_artifacts.py
python3.13 scripts/freeze_final_version.py
python3.13 scripts/score_results.py
```

内部兼容入口仍然保留：

```bash
python3.13 generators/novel_generator_v18.py
python3.13 -m generators.cli
python3.13 generators/rag/run_rag_workspace.py
```

## 重要目录

- `config/`：生成器、格式控制、RAG 标注、模型模板等配置。
- `data/`：爆款正文库、拆解梗概、待生成输入、本地 Qdrant 数据库。
- `generators/`：核心实现层，承载小说生成、格式控制、RAG 建库和运行时逻辑。
- `generators/core/`：已抽离的基础设施模块，包括配置加载、模型调用、JSON 工具和文本工具。
- `generators/planning/`：蓝图、章节规划、场景卡等规划层标准入口。
- `generators/writing/`：正文生成、润色、质量检测等写作层标准入口。
- `generators/io/`：输入读取、输出保存、trace 写出等 IO 层标准入口。
- `generators/rag/runtime/`：RAG 运行时召回、rerank、few-shot、source 工具标准入口。
- `outputs/`：生成小说、蓝图、引用片段、RAG 导出、评分报告。
- `docs/`：系统结构、RAG 方案、操作说明和历史记录。
- `scripts/`：对外命令入口和工程维护脚本，推荐日常从这里启动。
- `scorer/`：规则评分器目录，用于评估生成小说并输出评分报告。

## 目录分工

当前建议按下面的方式理解这两层：

- `scripts/`：给人和终端直接使用的稳定入口层
- `generators/`：给系统内部复用的实现层

也就是说：

- 日常运行、重建、评分、清理：优先走 `scripts/`
- 核心流程拆分、模块开发、能力复用：看 `generators/`

## 兼容关系

当前为了保证功能不变，`generators/novel_generator_v18.py` 仍保留为完整兼容实现。新模块已经提供标准入口，后续新增能力优先放入对应模块；对外命令则尽量统一挂到 `scripts/`。

```text
对外入口：scripts/run_generation.py、scripts/run_rag_workspace.py、scripts/rebuild_rag.py 等
内部入口：generators/cli.py + generators/pipeline.py
兼容入口：generators/novel_generator_v18.py
基础能力：generators/core/
规划能力：generators/planning/
写作能力：generators/writing/
RAG运行时：generators/rag/runtime/
IO能力：generators/io/
```

## 文档入口

优先阅读：

- `docs/README.md`
- `docs/architecture/项目工程结构整理与模块化规划.md`
- `docs/architecture/当前小说生成器全流程说明.md`
- `docs/architecture/当前最终版小说生成器结构.md`

## 维护原则

- 不把 `config/model_api_keys.json` 提交到仓库。
- 不把 `data/rag_db/`、`outputs/rag_exports/`、`outputs/chunk_label_cache/` 当作源码维护。
- 历史生成小说默认本地保留，不随源码一起版本化。
- 改风格优先改配置，改流程才改 Python。
- 新代码优先放入标准模块目录，避免继续扩大 `novel_generator_v18.py`。
