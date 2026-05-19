# novel-rewrite-engine 完整结构与执行说明

本文是 `novel-rewrite-engine` 的系统总手册，用来说明当前小说生成器由哪些结构组成、每个部分负责什么、使用哪些数据和标签、调用哪些 prompt、以及从输入梗概到最终小说输出的完整执行方式。

这份文档优先描述当前真实代码结构，而不是历史规划。排查生成问题、修改 RAG、修改场景卡、调整 prompt、接入爆款库时，建议先阅读本文，再进入具体模块。

## 1. 系统总览

`novel-rewrite-engine` 是一个面向短篇商业小说的生成系统。它的核心目标是：根据输入的拆解梗概，生成一篇结构完整、10 章、第一人称、带爽文节奏和付费卡点的小说。

当前主链路是：

```text
输入拆解结果
  -> 配置加载
  -> 梗概结构解析 outline_schema
  -> 蓝图 blueprint
  -> 梗概库召回相似书 outline_rag
  -> 导语 few-shot
  -> 章节计划 chapter_plan
  -> 场景卡 scene_card
  -> 正文库多路 RAG
  -> 正文生成 chapter_writer
  -> 润色/质检/格式控制
  -> 摘要接续 summary
  -> 导语 intro
  -> result / references / blueprint 输出
```

当前关键约束：

- 生成小说固定为 10 章。
- 第 4 章结尾是唯一付费卡点，第 5 章负责兑现第 4 章吊起的期待。
- RAG 分为两层：梗概库负责找相似来源书，正文片段库负责给每章提供写法参考。
- `reference JSON` 是最重要的调试产物，里面保留了蓝图、章节计划、场景卡、RAG 诊断、最终正文和质量问题。
- 当前系统的主入口是 `scripts/run_generation.py`，`generators/novel_generator.py` 主要作为兼容入口和运行时配置承载层。

## 2. 项目目录结构

当前项目的主要目录如下：

```text
novel-rewrite-engine/
  scripts/
  generators/
    core/
    planning/
    rag/
      runtime/
    writing/
    io/
  config/
    generator/
    taxonomy/
    rag/
    secrets/
  data/
  docs/
  novel_introduction/
  outputs/analysis/
```

### 2.1 `scripts/`

对外命令入口。这里的脚本适合用户直接运行，内部再调用 `generators/` 中的实现。

常见脚本：

- `run_generation.py`：稳定生成入口。
- `rebuild_rag.py`：重建梗概库和正文库。
- `validate_config.py`：配置校验。
- `analyze_bestseller_corpus.py`：爆款语料分析。
- `diagnose_generation.py`：生成结果诊断。
- `score_results.py`：生成结果评分。
- `freeze_final_version.py`：冻结满意版本。
- `format_tomato_all_like_model_romantic.py`：把外部 tomato_all 统一成当前语料格式。
- `backend_generate.py`：后端调用入口。
- `clean_runtime_artifacts.py`：清理运行产物。

### 2.2 `generators/`

核心生成器代码。当前已经从早期大文件逐步拆成标准模块：

- `cli.py`：命令行标准入口。
- `generation_pipeline.py`：整本小说生成主编排。
- `runtime_adapter.py`：运行时桥接层，主流程通过它访问配置、模型、RAG、规划和写作模块。
- `novel_generator.py`：兼容入口、运行时状态和配置承载层。
- `outline_schema.py`：梗概结构解析与梗概检索文本构造。
- `format_control.py`：正文格式后处理。

### 2.3 `generators/core/`

基础能力层：

- `config_loader.py`：加载 JSON 配置。
- `config_paths.py`：统一解析配置路径。
- `llm_client.py`：模型调用封装。
- `json_utils.py`：JSON 解析和修复辅助。
- `text_utils.py`：文本处理工具。
- `budgeting.py`：字数预算计算。

这一层不直接理解小说剧情，主要服务上层模块。

### 2.4 `generators/planning/`

规划层，负责把梗概转成可执行写作结构：

- `blueprint.py`：提炼故事蓝图。
- `chapter_plan.py`：生成或解析 10 章节奏表。
- `scene_card.py`：逐章生成场景卡。
- `outline_schema_config.py`：加载梗概解析标签和 hint。

规划层是防止“剧情后面的放到前面”“每章开头相似”“正文空泛”的第一道结构保障。

### 2.5 `generators/rag/`

RAG 建库和导出层：

- `build_outline_rag.py`：构建梗概库。
- `build_chunk_rag.py`：构建正文片段库。
- `semantic_chunker.py`：语义切块。
- `chunk_labeler.py`：对 chunk 做标签标注。
- `vector_store.py`：向量库适配。
- `export_rag_db.py`：导出 RAG 数据用于调试。

### 2.6 `generators/rag/runtime/`

运行时检索层：

- `retrieval_pipeline.py`：每章多路召回、阶段放宽、trace 记录。
- `reranker.py`：根据路线、标签、相似来源书 prior 做 rerank。
- `fewshot_builder.py`：根据相似来源书提取导语 few-shot。
- `source_utils.py`：来源书名称归一化、source 限定和 prior 构造。

这里是排查 RAG 召回少、召回偏、排序前后差异的核心位置。

### 2.7 `generators/writing/`

写作与后处理层：

- `chapter_writer.py`：生成单章正文。
- `polisher.py`：润色、轻量润色、低信息段修复。
- `quality_checks.py`：文本质检。
- `postprocess.py`：正文后处理。
- `summary.py`：章节摘要与下一章接续信息。

### 2.8 `generators/io/`

输入输出层：

- `input_reader.py`：读取输入梗概。
- `output_writer.py`：保存小说、导语、reference、blueprint。
- `trace_writer.py`：组装每章 reference payload。

### 2.9 `config/`

配置层，当前按用途分为：

```text
config/
  generator/
    novel_config.json
    format_control.json
  taxonomy/
    outline_schema_taxonomy.json
    outline_schema_hints.json
    chunk_tag_taxonomy.md
  rag/
    rag_chunk_build.json
    rag_outline_build.json
    semantic_chunker.json
    chunk_labeler.json
    chunk_label_schema.json
    chunk_label_prompt.md
  secrets/
    system_config.template.json
    model_api_keys.json
```

当前生效文件不再使用 `_v1`、`_v2` 版本后缀。历史版本应交给 Git 或归档目录，不在运行时文件名中体现。

### 2.10 `data/`

数据目录，承载输入、语料、向量库和生成结果：

- `data/input/`：输入拆解结果。
- `data/corpus/`：当前生产语料。
- `data/corpus_100/`：轻量爆款基线样本。
- `data/bestsellers/`：待清洗爆款大库。
- `data/rag_db/`：Qdrant 本地向量库。
- `data/output/`：生成结果、reference、blueprint、checkpoint。

### 2.11 `docs/`

文档目录：

- `docs/architecture/`：架构和数据流。
- `docs/operations/`：操作说明和维护记录。
- `docs/design_notes/`：设计思路、问题诊断、方案草稿。

### 2.12 `novel_introduction/`

导语生成模块。主流程在完整正文生成后调用它生成导语，并把导语写入单独文件，也可以并入第一章前面。

### 2.13 `outputs/analysis/`

分析报告目录，常见内容包括：

- 爆款基线报告。
- 生成结果诊断报告。
- 评分辅助输出。

## 3. 对外脚本说明

### 3.1 `scripts/run_generation.py`

用途：生成小说的稳定入口。

典型命令：

```bash
python3.13 scripts/run_generation.py data/input/508_许你一场流星念_拆解结果.txt --model gpt5.4 --save-blueprint
```

读取：

- `data/input/*.txt`
- `config/generator/novel_config.json`
- `config/generator/format_control.json`
- RAG 向量库
- 模型密钥配置

输出：

- `data/output/generated_novels/result/*.txt`
- `data/output/generated_novels/result/*_intro.txt`
- `data/output/generated_novels/references/*_references.json`
- `data/output/generated_novels/references/*_references.md`
- `data/output/chapter_blueprints/*_blueprint.json`
- checkpoint 文件

是否会改 RAG：不会。

排查方式：优先看终端输出、reference JSON、blueprint JSON。

### 3.2 `scripts/rebuild_rag.py`

用途：重建梗概库和正文库。

典型命令：

```bash
python3.13 scripts/rebuild_rag.py
```

读取：

- `data/corpus/outline/`
- `data/corpus/bestseller/`
- `config/rag/*.json`

输出：

- `data/rag_db/qdrant_db`
- RAG 导出数据
- chunk label cache

是否会改 RAG：会。这是重建向量库的入口。

排查方式：如果修改了切片、metadata、embedding 模型、正文库输入语料，就需要重建；如果只改运行时 query 或 prompt，不需要重建。

### 3.3 `scripts/validate_config.py`

用途：校验配置文件是否存在、JSON 是否合法、关键配置段是否齐全。

典型命令：

```bash
python3.13 scripts/validate_config.py
```

读取：

- `config/generator/novel_config.json`
- `config/generator/format_control.json`
- `config/taxonomy/*.json`
- `config/rag/*.json`
- `config/secrets/system_config.template.json`

输出：终端 `[OK]` 或错误提示。

是否会改 RAG：不会。

### 3.4 `scripts/analyze_bestseller_corpus.py`

用途：分析爆款语料库，生成轻量基线报告。

典型命令：

```bash
python3.13 scripts/analyze_bestseller_corpus.py data/corpus_100
```

读取：

- `data/corpus`
- `data/corpus_100`
- `data/bestsellers`

输出：

- `outputs/analysis/bestseller_profile_report.json`
- `outputs/analysis/bestseller_profile_report.md`

是否会改 RAG：不会。它只做分析。

### 3.5 `scripts/diagnose_generation.py`

用途：结合正文和 reference JSON 诊断生成问题。

典型命令：

```bash
python3.13 scripts/diagnose_generation.py data/output/generated_novels/result/xxx.txt
```

读取：

- 生成正文。
- 对应 reference JSON。
- 爆款基线报告。

输出：

- `outputs/analysis/*_diagnosis.json`
- `outputs/analysis/*_diagnosis.md`

是否会改 RAG：不会。

排查重点：

- 开头同质。
- 后文提前。
- 场景卡空泛。
- RAG 偏题。
- 正文没落实 beats。
- 语言流水账。

### 3.6 `scripts/score_results.py`

用途：对生成结果做评分。

典型命令：

```bash
python3.13 scripts/score_results.py data/output/generated_novels/result/xxx.txt
```

输出：评分报告。

是否会改 RAG：不会。

### 3.7 `scripts/freeze_final_version.py`

用途：把满意版本复制到最终版本目录，用于归档。

是否会改 RAG：不会。

### 3.8 `scripts/format_tomato_all_like_model_romantic.py`

用途：把外部“下载小说存储库”中的 `tomato_all` 统一成当前语料格式，并模仿 `model_romantic_novels_all` 的结构输出最终格式。

当前目标输出只保留：

```text
tomato_all/
tomato_all_single_chapter_fixed/
README.md
```

是否会改 RAG：不会。它只做语料格式处理，后续是否入库需要另行重建 RAG。

### 3.9 `scripts/backend_generate.py`

用途：后端服务调用生成器时使用的入口。

是否会改 RAG：不会。

### 3.10 `scripts/clean_runtime_artifacts.py`

用途：清理运行时产物、缓存或临时文件。

是否会改 RAG：按具体参数而定，使用前应看脚本说明。

## 4. 配置体系说明

### 4.1 `config/generator/novel_config.json`

这是小说生成主配置，也是最重要的运行时配置。

主要配置段：

| 配置段 | 作用 |
| --- | --- |
| `word_count` | 总字数、固定 10 章、单章上下限、重点章节加字。 |
| `llm_settings` | 默认模型、重试次数、各阶段温度、支持模型。 |
| `paths` | 输入、输出、语料、向量库等路径。 |
| `generation_defaults` | 兜底剧情、兜底情绪、兜底情绪弧、兜底场景开头、兜底 beat 功能。 |
| `commercial_structure` | 第 1 章开场暴击、第 4 章付费卡点、第 5 章兑现。 |
| `text_quality_control` | 文本质检规则、语言精度规则、通用 detector 和兼容替换。 |
| `rag_settings` | 正文库运行时召回配置。 |
| `outline_rag` | 梗概库召回配置。 |
| `model_display_labels` | 模型显示名。 |
| `prompt_blocks` | 各阶段可复用 prompt 块。 |
| 各阶段 prompt | 蓝图、章节计划、场景卡、正文、润色、摘要等 prompt。 |

`word_count` 当前关键值：

- `total_chapters`：10。
- `total_min` / `total_max`：整本目标区间。
- `chapter_min` / `chapter_max`：单章目标区间。
- `boosted_indices`：重点章节加字。

`llm_settings` 当前支持模型包括：

- `deepseek`
- `doubao`
- `kimi`
- `deepseek-v4`
- `gemini`
- `claude`
- `gpt5.4`

`rag_settings` 当前关键项：

- `enabled`：是否启用正文库 RAG。
- `collection_name`：正文库集合名，当前为 `tomato_novels`。
- `per_query_top_k`：每路参考片段目标数量。
- `max_candidate_sources`：正文召回最多使用多少个相似来源书。
- `max_per_source`：每个来源整体数量限制。
- `max_per_source_per_label`：每个路由里单来源数量限制。
- `query_fetch_multiplier` / `query_fetch_min`：每次向量召回的候选量。
- `route_target_defaults`：各路由目标标签。
- `style_profile_metrics`：风格指标。
- `style_snippet_quality`：style snippet 质量过滤。

`outline_rag` 当前关键项：

- `collection_name`：梗概库集合名，当前为 `splitter_outlines`。
- `top_n_sources`：相似来源书数量，当前已扩大到 8。
- `query_section_keys`：梗概库查询使用的字段。

### 4.2 `config/generator/format_control.json`

格式控制配置，主要负责：

- 文本段落格式。
- 标点规则。
- 空行控制。
- 微博热搜格式约束。
- 聊天、短信、电话、弹幕等语境格式。

它通常在正文生成后处理阶段生效。

### 4.3 `config/taxonomy/outline_schema_taxonomy.json`

梗概解析的枚举标签表。主要字段：

- `role_types`：人物角色类型。
- `chapter_functions`：章节功能。
- `conflict_types`：冲突类型。
- `pacing`：节奏。
- `hook_types`：钩子类型。
- `scene_tags`：场景标签。
- `evidence_tags`：证据标签。

这些标签会影响章节计划、蓝图增强、RAG 目标标签和 reference 结构。

### 4.4 `config/taxonomy/outline_schema_hints.json`

梗概解析 hint 和规则映射。主要字段：

- `chapter_function_hints`：根据关键词判断章节功能。
- `conflict_hints`：冲突类型 hint。
- `scene_hints`：场景类型 hint。
- `evidence_hints`：证据类型 hint。
- `hook_type_hints`：hook 类型 hint。
- `hook_type_pacing_rules`：hook 和节奏关系。
- `hook_strength_rules`：hook 强度规则。
- `genre_tag_hints`：题材标签 hint。
- `style_tag_hints`：风格标签 hint。

这部分是“规则型中文硬编码”收口后的主要维护点之一。

### 4.5 `config/rag/rag_chunk_build.json`

正文库建库配置。主要字段：

- `vector_store`：向量库配置。
- `input`：正文语料输入。
- `chunking`：切片策略。
- `paywall`：付费卡点识别。
- `semantic_tagging`：语义标签。
- `action_analysis`：动作候选、动作强度、动作模式分析。
- `scene_inference`：scene function、chapter function、event tags、semantic focus 等推断映射。

修改这个文件通常会影响入库 metadata。如果修改了切片、检索文本、metadata 或 embedding 模型，通常需要重建 RAG。

### 4.6 `config/rag/chunk_labeler.json`

chunk 标注器配置。主要字段：

- `runtime`：标注器运行参数。
- `outline_mapping`：正文 chunk 和梗概章节的映射。
- `tag_sets`：可用标签集合。
- `hint_words`：兜底 hint 词表。
- `fallback_scene_function_rules`：LLM 标注不可用时的场景功能兜底规则。

`hint_words` 不是给正文生成直接使用的词表，而是 chunk labeler 在建库/标注阶段用于辅助判断标签的轻量规则。

### 4.7 `config/rag/chunk_label_schema.json`

chunk 标注任务 schema。主要说明：

- 标注任务版本。
- LLM 负责哪些字段。
- 系统负责哪些字段。
- 输出 JSON schema。
- metadata 写回计划。

它定义了标注阶段“LLM 可以判断什么，系统应该写什么”。

### 4.8 `config/rag/rag_outline_build.json`

梗概库建库配置。用于把 `data/corpus/outline/` 中的拆解梗概构造成 `splitter_outlines` 集合。

### 4.9 `config/rag/semantic_chunker.json`

语义切块阈值配置。用于控制正文拆分时如何切成 chunk。

### 4.10 `config/secrets/`

密钥与模板：

- `system_config.template.json`：系统配置模板。
- `model_api_keys.json`：本地模型密钥文件，不应提交。

## 5. Prompt 体系说明

当前 prompt 主要集中在 `config/generator/novel_config.json`。

### 5.1 规划阶段 prompt

| Prompt | 用途 |
| --- | --- |
| `blueprint_system_prompt` | 蓝图生成的系统提示词。 |
| `blueprint_prompt_prefix` | 蓝图生成时拼接在梗概前的任务说明。 |
| `blueprint_schema` | 要求模型输出的蓝图 JSON 结构。 |
| `chapter_plan_system_prompt` | 章节计划系统提示词。 |
| `chapter_plan_prompt` | 章节计划生成提示词。 |
| `chapter4_paywall_prompt` | 第 4 章付费卡点要求。 |
| `scene_card_system_prompt` | 场景卡生成系统提示词。 |
| `scene_card_format` | 场景卡输出 JSON 格式。 |

规划阶段 prompt 影响：

- 蓝图是否能抓住核心冲突。
- 章节顺序是否合理。
- 第 4 章是否形成付费卡点。
- 场景卡是否具体、是否有可拍摄动作和后果。

### 5.2 正文生成 prompt

| Prompt | 用途 |
| --- | --- |
| `generate_system_prompt` | 正文生成系统提示词。 |
| `generate_prompt` | 正文生成主模板。 |

`generate_prompt` 会拼入：

- 梗概。
- 蓝图。
- 本章剧情、情绪、章节功能、情绪弧、beat_count。
- 场景卡。
- 上章摘要。
- RAG 参考片段。
- 导语 few-shot。
- 风格规则。
- 格式规则。
- 硬性要求和禁令。
- 字数要求。
- 付费卡点要求。
- 上章最后两句。

正文 prompt 影响最终小说语言和章节落地程度。

### 5.3 润色和摘要 prompt

| Prompt | 用途 |
| --- | --- |
| `polish_system_prompt` | 润色系统提示词。 |
| `polish_prompt` | 常规润色。 |
| `polish_light_prompt` | 轻量润色。 |
| `summary_system_prompt` | 摘要系统提示词。 |
| `summary_prompt` | 章节摘要和接续信息提取。 |
| `global_pad_prompt` | 全局补字或扩展时使用。 |

润色 prompt 影响语言质感、动作句是否自然、是否减少 AI 味。摘要 prompt 影响下一章衔接。

### 5.4 `prompt_blocks`

`prompt_blocks` 是可复用 prompt 片段：

| Block | 用途 |
| --- | --- |
| `framework_base_prompt` | 商业短篇总纲。 |
| `blueprint_editor_prompt` | 蓝图编辑要求。 |
| `human_flavor_prompt` | 强化生活气和人味。 |
| `blueprint_quality_boost` | 蓝图质量增强。 |
| `scene_card_quality_boost` | 场景卡质量增强。 |
| `opening_blast_prompt` | 第一章开场暴击。 |
| `polish_style_boost` | 润色风格增强。 |
| `novel_quality_boost` | 正文质量维度。 |
| `blueprint_execution_prompt` | 蓝图和场景卡执行原则。 |

如果需求是“当前 prompt 不要修改”，不要改这些字段，也不要改各阶段 prompt 模板。

## 6. 生成主链路执行方式

### 6.1 输入读取

入口：

- `scripts/run_generation.py`
- `generators/cli.py`
- `generators/io/input_reader.py`

执行方式：

1. CLI 解析输入文件、标题、模型、配置路径、是否润色、是否保存蓝图等参数。
2. 加载 `novel_config.json` 和 `format_control.json`。
3. 读取输入梗概文件。
4. 从文件名或梗概内容中推断标题。
5. 调用 `generation_pipeline.generate_novel()`。

输入通常是：

```text
data/input/*_拆解结果.txt
```

### 6.2 梗概结构解析 `outline_schema`

模块：

- `generators/outline_schema.py`
- `generators/planning/outline_schema_config.py`

执行方式：

1. 读取拆解结果文本。
2. 解析章节卡、标题、核心梗概。
3. 根据 taxonomy 和 hints 推断章节功能、冲突、场景、证据、hook 类型等。
4. 生成用于梗概库检索的 retrieval text。

输出包括：

- `chapter_cards`
- `book_id`
- `source_file`
- `chapter_function`
- `conflict_type`
- `scene_list`
- `evidence_list`
- `hook_type`
- `hook_strength`
- `style_tags`

使用的数据和标签：

- `outline_schema_taxonomy.json`
- `outline_schema_hints.json`

### 6.3 蓝图 `blueprint`

模块：

- `generators/planning/blueprint.py`

输入：

- 原始梗概。
- 模型名。
- `blueprint_system_prompt`。
- `blueprint_prompt_prefix`。
- `blueprint_schema`。
- `prompt_blocks.blueprint_quality_boost`。
- `prompt_blocks.framework_base_prompt`。

输出：

- `genre`
- `protagonist`
- `antagonist`
- `opening_hook`
- `core_conflict`
- `emotional_engine`
- `core_reversal`
- `must_payoffs`
- `chapter_functions`
- `escalation_curve`
- `taboo_phrases`

执行方式：

1. 把梗概和蓝图 schema 拼成 prompt。
2. 调用 LLM。
3. 尝试解析 JSON。
4. 如果 JSON 不合法，走修复逻辑。
5. 返回蓝图给后续章节计划、场景卡、正文生成使用。

调试：

- 使用 `--save-blueprint` 会输出 `data/output/chapter_blueprints/*_blueprint.json`。
- 如果蓝图出现占位词或空泛字段，通常说明模型没有严格执行 JSON 或提示词，后续会依赖章节计划和原梗概继续兜底。

### 6.4 梗概库召回 `outline_rag`

模块：

- `generators/rag/runtime/retrieval_pipeline.py`
- `generators/rag/runtime/source_utils.py`
- `generators/rag/runtime/fewshot_builder.py`

集合：

- `splitter_outlines`

输入：

- 原始梗概。
- 蓝图。
- `outline_rag.query_section_keys`

执行方式：

1. 根据梗概和蓝图构造 outline query。
2. 在梗概库中查询相似拆解结果。
3. 聚合不同 section 的命中。
4. 输出 top 相似来源书。
5. 这些来源书成为正文库召回的 `candidate_book_ids` 和 source prior。

当前默认：

- `outline_rag.top_n_sources = 8`

输出：

- `outline_sources`
- `fewshot_sources`
- 导语 few-shot examples

注意：

- 梗概库召回的作用是找相似书和风格锚点。
- 它不是正文片段，不直接塞进正文 prompt。

### 6.5 章节计划 `chapter_plan`

模块：

- `generators/planning/chapter_plan.py`

输入：

- 原始梗概。
- 蓝图。
- 总章节数。
- `generation_defaults`。
- `chapter_plan_prompt`。

输出每章：

- `chapter`
- `plot`
- `emotion`
- `hook`
- `chapter_function`
- `emotion_arc`
- `beat_count`

执行方式：

1. 优先从拆解梗概中直接提取章节卡。
2. 如果输入中已有明确章节结构，就保留原章节结构。
3. 如果结构不足，再按配置和 prompt 生成或兜底。
4. 最终得到 10 章计划。

用途：

- 控制剧情顺序。
- 控制每章功能。
- 控制情绪曲线。
- 给场景卡和 RAG query 提供本章目标。

排查：

- 如果“剧情后面的放到前面”，先看 `chapter_plan.plot`。
- 如果每章功能空泛，看 `chapter_function` 和 `emotion_arc`。

### 6.6 场景卡 `scene_card`

模块：

- `generators/planning/scene_card.py`

输入：

- 原始梗概。
- 蓝图。
- 当前章计划。
- 上章摘要。
- 导语 few-shot。
- `scene_card_system_prompt`。
- `scene_card_format`。
- `prompt_blocks.scene_card_quality_boost`。
- `prompt_blocks.blueprint_execution_prompt`。
- 第 1 章额外使用 `opening_blast_prompt`。

输出：

- `opening`：本章第一场如何切入。
- `beats`：本章场面拆分。
- `chapter_end_hook`：整章结尾钩子。

每个 beat 的字段：

- `beat`
- `dialogue_trigger`
- `physical_detail`
- `consequence`
- `hook`
- `beat_budget`
- `beat_function`

执行方式：

1. 拼接梗概、蓝图、本章计划、上章摘要、few-shot 和场景卡格式。
2. 调用 LLM 输出 JSON。
3. 解析 JSON。
4. 如果 JSON 解析失败或没有 beats，调用 JSON 修复。
5. 返回场景卡。

当前已知问题：

- LLM 可能返回“JSON 合法但字段为空”的场景卡。
- 当前代码只检查是否有 `beats`，没有字段级质量闸门。
- 如果场景卡异常，`generation_pipeline.py` 会兜底成只有 opening、空 beats 的结构，debug 中可能只剩“当前章节概览”。

建议修复方向：

- 增加字段级校验。
- 对空字段场景卡做一次 LLM 修复。
- 修复失败后本地补齐，保证进入正文和 RAG 的 scene_card 永远不空。

### 6.7 正文库多路 RAG

模块：

- `generators/rag/runtime/retrieval_pipeline.py`
- `generators/rag/runtime/reranker.py`

集合：

- `tomato_novels`

输入：

- 当前章计划。
- 场景卡。
- 上章摘要。
- 蓝图。
- 相似来源书 `outline_sources`。

当前路线：

- 对话参考片段。
- 动作描写参考片段。
- 叙事推进参考片段。
- 情绪参考片段。
- 环境承压参考片段。
- 冲突/反击参考片段。
- 章尾钩子参考片段。
- 第 4 章额外付费卡点参考片段。

query 设计：

```text
本章简述: ...
检索目标: ...
```

当前结构中，query 不再塞入完整梗概，而是使用：

- `chapter_query_brief`
- route intent

原因：

- 避免 query 被长梗概挤满。
- 避免半句截断。
- 让正文库召回更聚焦当前章和当前路线。

候选书限制：

1. 先由梗概库召回相似来源书。
2. 正文库召回时优先限制在这些 `candidate_book_ids`。
3. rerank 时给相似来源书 prior 加权。

阶段放宽：

```text
strict_phase_function
  -> phase_only
  -> function_only
  -> role_only
  -> level_only
```

每个阶段会记录：

- `raw_hits`
- `quality_hits`
- `reranked_hits`
- `selected_delta`
- `selected_after`

最终输出：

- `groups`
- `group_items`
- `rag_context`
- `diagnostics`
- `per_source`
- `per_source_by_label`

### 6.8 正文生成 `chapter_writer`

模块：

- `generators/writing/chapter_writer.py`

输入：

- 原始梗概。
- compact blueprint。
- 当前章计划。
- compact scene_card。
- 上章摘要。
- RAG 参考片段。
- 导语 few-shot。
- 字数预算。
- 是否第 4 章。

执行方式：

1. 压缩蓝图，只保留对正文有用字段。
2. 压缩场景卡，只保留 opening、beats、chapter_end_hook。
3. 拼接 `generate_prompt`。
4. 调用 LLM 生成正文。
5. 触发 reference callback，保存 RAG trace 和 prompt 相关信息。

正文硬性要求：

- 第一人称。
- 禁止章节标题。
- 不切第三人称全知。
- 每章开头尽快进入冲突。
- 不写无推进生活流。
- 不提前兑现后文章节底牌。
- RAG 只学习写法，不照抄剧情。

### 6.9 后处理、质检、润色

模块：

- `generators/writing/postprocess.py`
- `generators/writing/polisher.py`
- `generators/writing/quality_checks.py`
- `generators/format_control.py`

执行顺序大致为：

1. 正文基础后处理。
2. 检查是否存在低信息空转段。
3. 必要时调用低信息修复。
4. 如果启用润色，调用常规 polish。
5. 如果润色后字数偏移过大，降级到 light polish。
6. 如果仍偏移过大，跳过润色，保留原文。
7. 运行质量检查，记录 `quality_issues`。

当前经常看到的终端信息：

- `润色... 完成`
- `轻量完成`
- `跳过(偏移)`

`跳过(偏移)` 的含义是润色结果相对原文字数或内容偏差过大，系统为了避免改坏剧情而保留原文。

### 6.10 摘要接续 `summary`

模块：

- `generators/writing/summary.py`

输入：

- 当前章正文。

输出：

- 当前章发生了什么。
- 角色状态。
- 已揭露信息。
- 未解决问题。
- 最后两句。
- 章尾 hook。

用途：

- 作为下一章的 `prev_summary`。
- 让下一章能接住上一章。
- 给 RAG rerank 提供上下文。
- 给 reference trace 记录章节状态。

### 6.11 导语生成 `intro`

模块：

- `novel_introduction/generate_intro.py`

执行方式：

1. 整本正文生成完成。
2. 如果 `NOVEL_INTRO_ENABLED` 没有关掉，则调用导语模块。
3. 根据完整正文生成导语。
4. 输出独立导语文件。

关闭方式：

```bash
NOVEL_INTRO_ENABLED=0 python3.13 scripts/run_generation.py data/input/xxx.txt --model gpt5.4
```

注意：

- 导语和第一章开头有一定重复是正常现象。
- 如果重复过长，应排查导语模块，而不是章节生成。

### 6.12 输出保存

模块：

- `generators/io/output_writer.py`
- `generators/io/trace_writer.py`

输出：

```text
data/output/generated_novels/result/*.txt
data/output/generated_novels/result/*_intro.txt
data/output/generated_novels/references/*_references.json
data/output/generated_novels/references/*_references.md
data/output/chapter_blueprints/*_blueprint.json
data/output/generated_novels/checkpoint/*_checkpoint.txt
```

## 7. RAG 建库链路

RAG 分为离线建库和运行时召回。离线建库负责把语料变成向量库和 metadata；运行时召回负责根据当前输入找到参考片段。

### 7.1 梗概库

模块：

- `generators/rag/build_outline_rag.py`

输入：

- `data/corpus/outline/`

集合：

- `splitter_outlines`

用途：

- 根据输入梗概找相似书。
- 输出 `candidate_book_ids` 和 style anchors。
- 给 few-shot 提供来源书。
- 给正文库召回提供 source 限定。

梗概库不直接提供正文写作片段。

### 7.2 正文库

模块：

- `generators/rag/build_chunk_rag.py`
- `generators/rag/semantic_chunker.py`
- `generators/rag/chunk_labeler.py`

输入：

- `data/corpus/bestseller/`
- 或后续清洗后的爆款正文语料。

集合：

- `tomato_novels`

典型 metadata 字段：

| 字段 | 含义 |
| --- | --- |
| `record_type` | 记录类型，如 body_chunk、style_snippet。 |
| `chunk_level` | chunk 层级，如 L1、snippet。 |
| `snippet_type` | 片段类型，如 dialogue、action、emotion、setting、hook。 |
| `source` | 来源文件。 |
| `title` | 来源小说标题。 |
| `chapter_no` | 来源章节号。 |
| `story_phase_tag` | 故事阶段标签。 |
| `scene_function_tag` | 场景功能标签。 |
| `semantic_tag` | 语义焦点。 |
| `content_role` | 内容角色，如 chapter_scene、paywall_candidate。 |
| `emotion_tags` | 情绪标签。 |
| `reader_effect_tags` | 读者效果标签。 |
| `pacing_tags` | 节奏标签。 |
| `action_candidate` | 是否适合作为动作参考片段。 |
| `action_strength_bucket` | 动作强度桶。 |
| `action_pattern_tag` | 动作模式标签。 |
| `body_reaction_tags` | 身体反应标签。 |
| `dialogue_pressure` | 对话压迫强度。 |
| `conflict_tone` | 冲突语气。 |
| `label_source` | 标签来源，如 LLM、fallback、规则。 |

字段来源：

- 原文解析：标题、章节号、source。
- 规则推断：部分阶段、功能、动作候选。
- LLM 标注：scene chunk 的细粒度标签。
- fallback rule：LLM 不可用或低置信时的兜底标签。

### 7.3 什么时候需要重建 RAG

需要重建：

- 修改正文语料。
- 修改梗概库语料。
- 修改切片逻辑。
- 修改入库 retrieval text。
- 修改 metadata 字段。
- 修改 embedding 模型。
- 修改 Qdrant collection 结构。

不需要重建：

- 只改运行时 query 构造。
- 只改 rerank 权重。
- 只改 prompt。
- 只改场景卡生成。
- 只改 reference/debug 展示。

## 8. 标签体系说明

### 8.1 梗概/章节标签

来源：

- `config/taxonomy/outline_schema_taxonomy.json`
- `config/taxonomy/outline_schema_hints.json`

主要标签：

- 角色类型。
- 章节功能。
- 冲突类型。
- 节奏。
- hook 类型。
- 场景标签。
- 证据标签。
- 风格标签。

用途：

- 梗概解析。
- 章节计划。
- 蓝图增强。
- RAG 目标构造。
- reference 展示。

### 8.2 正文 chunk 标签

来源：

- `config/rag/rag_chunk_build.json`
- `config/rag/chunk_labeler.json`
- `config/rag/chunk_label_schema.json`

主要标签：

- `story_phase_tag`
- `scene_function_tag`
- `semantic_tag`
- `snippet_type`
- `action_pattern_tag`
- `body_reaction_tags`
- `emotion_tags`
- `reader_effect_tags`
- `pacing_tags`
- `content_role`

用途：

- 正文库过滤。
- 多路 RAG 召回。
- rerank 加权。
- rag-debug 展示。

### 8.3 生成时质量标签

来源：

- `novel_config.json` 的 `text_quality_control`
- `generators/writing/quality_checks.py`

常见问题：

- 主语缺失。
- 身体部位作主语。
- 机械动作链。
- 弱修饰。
- 语言精度问题。
- 低信息生活流。

用途：

- 润色修复。
- 质量报告。
- 生成诊断。

## 9. Reference Trace 调试说明

`*_references.json` 是当前最重要的调试文件。

顶层常见字段：

- `title`
- `blueprint`
- `chapter_plan`
- `outline_sources`
- `fewshot_sources`
- `chapters`

每章常见字段：

- `chapter`
- `plot`
- `emotion`
- `hook`
- `chapter_function`
- `emotion_arc`
- `beat_count`
- `scene_card`
- `query_labels`
- `groups`
- `group_items`
- `per_source`
- `per_source_by_label`
- `distances_by_label`
- `diagnostics`
- `rag_context`
- `final_context`
- `model_answer`
- `feedback`
- `quality_issues`

### 9.1 `scene_card`

用于检查：

- 开头是否具体。
- beats 是否完整。
- 是否出现后文提前。
- 是否每章开头同质。
- 是否出现字段空值。

### 9.2 `diagnostics`

每个 RAG 路由都有 diagnostics。常见字段：

- `requested`：目标数量。
- `min_required`：最低要求。
- `query_text`：向量召回 query。
- `chapter_query_brief`：本章简述。
- `candidate_book_ids`：候选来源书。
- `source_filter_enabled`：是否启用来源书限定。
- `stages`：逐级放宽阶段。
- `selected`：最终入 prompt 数量。
- `per_source`：各来源贡献数量。

每个 stage 常见字段：

- `stage`
- `source_limited`
- `raw_hits`
- `quality_hits`
- `reranked_hits`
- `selected_before`
- `selected_after`
- `selected_delta`
- `_vector_recall_sample`
- `_pre_rerank_sample`
- `_post_rerank_sample`

### 9.3 常见排查路径

场景卡空：

1. 看 `chapters[*].scene_card`。
2. 如果只有 opening、beats 为空，说明场景卡生成异常或兜底太弱。
3. 如果 beat 只有 `beat`，其他字段为空，说明 LLM 返回了合法但不完整 JSON。

动作召回少：

1. 看 `diagnostics["动作描写参考片段"].stages`。
2. 对比 `raw_hits`、`quality_hits`、`reranked_hits`。
3. 如果 strict 阶段为 0，但 role_only 有结果，说明标签过滤太严。
4. 如果 quality_hits 低，说明动作质量过滤或 chunk metadata 太窄。

后文提前：

1. 看 `chapter_plan.plot` 是否已经提前写了后文章节信息。
2. 看 `scene_card.beats` 是否提前兑现底牌。
3. 看正文 `model_answer` 是否自行提前解释。

每章开头相似：

1. 看 `scene_card.opening`。
2. 看 `model_answer` 第一段。
3. 看 RAG 章尾钩子和环境承压片段是否重复来源。

RAG 召回偏题：

1. 看 `candidate_book_ids` 是否与输入梗概相似。
2. 看 route query 是否过泛。
3. 看 `_vector_recall_sample` 与 `_post_rerank_sample`。
4. 看最终 `group_items` 是否被 rerank 修正。

正文没落实 beat：

1. 对比 `scene_card.beats` 和 `model_answer`。
2. 看 `generate_prompt` 中压缩后的 scene_card 是否丢了关键字段。
3. 看 quality issues 是否提示空转或动作链问题。

## 10. 爆款闭环说明

当前系统不建议继续盲目堆结构，而是建立轻量闭环：

```text
爆款库分析
  -> 相似书选择
  -> 生成
  -> scorer
  -> diagnosis
  -> 小步改进
```

相关脚本：

- `scripts/analyze_bestseller_corpus.py`
- `scripts/score_results.py`
- `scripts/diagnose_generation.py`

相关数据：

- `data/corpus`
- `data/corpus_100`
- `data/bestsellers`
- 外部 `tomato_all`
- 外部 `tomato_all_single_chapter_fixed`

当前策略：

- `data/corpus_100` 或 `data/corpus` 作为稳定基线。
- `data/bestsellers` 先做清洗、去重、分类、章节统计。
- `tomato_all` 先统一格式，再决定是否进入 RAG。
- 不直接把全部大库塞进生产 RAG，避免重复污染和风格漂移。

爆款闭环的目标不是新增复杂画像系统，而是帮助回答：

- 当前生成结果哪里不像爆款。
- 是章节计划问题、场景卡问题、RAG 问题，还是语言质检问题。
- 下一步应该只改哪 1-2 个最弱点。

## 11. 当前常见问题与对应结构

### 11.1 “剧情后面的放到前面”

优先检查：

- `chapter_plan.plot`
- `scene_card.beats`
- `generate_prompt` 的硬性禁令是否被模型违反。
- `model_answer` 是否自行提前解释。

主要责任层：

- 章节计划。
- 场景卡。
- 正文生成。

### 11.2 “每章开头相似”

优先检查：

- `scene_card.opening`
- 每章 `model_answer` 第一段。
- RAG 参考是否总是同一类开头。

主要责任层：

- 场景卡。
- 正文 prompt。
- RAG 开头/钩子片段。

### 11.3 “场景卡为空或只有章节概览”

优先检查：

- `scene_card` 是否有 `beats`。
- beat 字段是否有空值。
- `generation_pipeline.py` 是否走了异常兜底。

主要责任层：

- `scene_card.py`
- 场景卡质量校验。
- 本地 fallback builder。

### 11.4 “动作描写参考片段少”

优先检查：

- `diagnostics["动作描写参考片段"].stages`
- `raw_hits`
- `quality_hits`
- `reranked_hits`
- `action_candidate`
- `action_strength_bucket`
- `snippet_type=action`

主要责任层：

- 正文库 metadata。
- 动作 route 的 base where。
- 动作质量过滤。
- candidate source 限定。

### 11.5 “小说语言不够爆款”

优先检查：

- RAG 来源书是否相似。
- `fewshot_sources` 是否合适。
- `score_results.py` 和 `diagnose_generation.py` 输出。
- `quality_checks` 是否提示动作链、主语缺失、弱修饰。

主要责任层：

- 相似书选择。
- 正文 RAG。
- 正文 prompt。
- 润色/质检。

## 12. 推荐维护顺序

当你想改进生成器时，建议按这个顺序判断，不要一次改太多：

1. 看输入梗概是否足够结构化。
2. 看 `chapter_plan` 是否顺序正确。
3. 看 `scene_card` 是否具体、字段完整。
4. 看 RAG 候选书是否相似。
5. 看每路参考片段是否足够且不偏题。
6. 看正文是否执行场景卡。
7. 看润色是否改坏或跳过。
8. 看 scorer 和 diagnosis 的弱项。
9. 只针对最弱的 1-2 个问题做小改。

如果修改会影响入库数据，再考虑重建 RAG；如果只是运行时行为，通常不需要重建。

