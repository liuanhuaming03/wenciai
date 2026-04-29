# 最终可建库字段表：第三阶段 AI 重写

本文档已按当前 `wenciai` merged 仓库的真实结构修订。

这里的“当前真实结构”不再只指 `novel-rewrite-engine` 内核本身，而是指整条已经接入主项目后的调用链：

```text
frontend
-> backend/app.py
-> backend/services/rewrite_engine/bridge.py
-> novel-rewrite-engine/scripts/backend_generate.py
-> novel-rewrite-engine/generators/novel_generator_v18.py
```

当前相关真实路径主要包括：

- 后端接入入口：
  - `backend/app.py`
  - `backend/services/rewrite_engine/bridge.py`
- 第三部分引擎入口：
  - `novel-rewrite-engine/scripts/backend_generate.py`
  - `novel-rewrite-engine/generators/novel_generator_v18.py`
  - `novel-rewrite-engine/generators/outline_schema_v1.py`
- 当前真实持久化结果：
  - `novel-rewrite-engine/outputs/chapter_blueprints/*_blueprint.json`
  - `novel-rewrite-engine/outputs/generated_novels/result/*.txt`
  - `novel-rewrite-engine/outputs/generated_novels/references/*_references.json`
  - `novel-rewrite-engine/outputs/generated_novels/references/*_references.md`
  - `novel-rewrite-engine/data/rag_db/qdrant_db/*`
- 当前后端运行态快照：
  - `backend/tests/snapshots/step9_written_novel.json`

---

## 1. 先修正 merged 仓库下的真实口径

当前 merged 仓库里，第三部分已经不是“一个独立脚本目录”，而是“主项目后端可调用的独立引擎模块”。

因此建库时要分清 3 层：

1. 引擎内核层
   对应 `novel-rewrite-engine/generators/*`

2. 引擎产物层
   对应 `novel-rewrite-engine/outputs/*`

3. 主项目运行层
   对应 `backend/app.py` 里的 `WRITE_JOBS`、`job_id`、章节进度、任务状态

旧稿在 merged 仓库语境下有 3 处不够准确：

1. 只写了 `generators/novel_generator_v18.py`，没写当前真实调用入口。
   现在用户侧实际入口先经过 `backend/app.py` 和 `backend/services/rewrite_engine/bridge.py`。

2. 只拆了“运行产物表”，没覆盖“后端任务运行态”。
   当前主项目已经真实存在 `job_id / status / chapters / current_stage / checkpoint_path` 这一层。

3. 输出路径需要带上模块边界。
   现在这些输出都属于 `novel-rewrite-engine/outputs/*`，不是仓库根目录直接输出。

---

## 2. 最推荐的建库方式

按当前 merged 仓库，建议拆成 3 层：

1. 后端任务层
   对应前端发起写作、后端维护进度轮询的运行态。

2. 引擎运行层
   对应一次真正的第三部分小说生成任务及其蓝图、章节规划、scene card、references。

3. 语料层
   对应 `novel-rewrite-engine/data/outline`、`data/bestseller`、Qdrant payload 的关系型镜像。

如果你们只想先把当前 merged 仓库落成可追踪系统，建议先建前两层。

---

## 3. 当前最建议先建的核心表

### 3.1 后端任务层必建

1. `write_jobs`
2. `write_job_chapters`

### 3.2 引擎运行层必建

3. `generation_runs`
4. `generation_blueprints`
5. `generation_chapter_plans`
6. `generation_scene_cards`
7. `generation_chapters`
8. `generation_summaries`
9. `generation_reference_traces`
10. `generation_reference_hits`

### 3.3 语料层建议补建

11. `source_books`
12. `source_outlines`
13. `source_characters`
14. `source_chapter_cards`
15. `rag_records`

### 3.4 可选表

16. `chapter_versions`

只有后面真的引入人工编辑和回滚时再建。

---

## 4. 最终字段表

### 4.1 `write_jobs`

对应 `backend/app.py` 中的 `WRITE_JOBS[job_id]` 运行态。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `job_id` | varchar(64) | 主键，对应后端任务 ID |
| `title` | varchar(255) | 标题 |
| `model_name` | varchar(64) | 当前模型，merged 仓库下默认走 `volc` |
| `enable_polish` | tinyint / bool | 是否润色 |
| `status` | varchar(32) | `queued` / `running` / `completed` / `error` |
| `current_stage` | varchar(128) | 当前阶段文字，如“正在生成第 3 章” |
| `current_chapter` | int | 当前章节号 |
| `chapter_count` | int | 章节总数 |
| `completed_chapters` | int | 已完成章节数 |
| `output_path` | varchar(500) | 最终输出路径 |
| `novel_text` | longtext | 最终全文缓存 |
| `word_count` | int | 总字数 |
| `error_message` | text | 失败信息 |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |

### 4.2 `write_job_chapters`

对应后端任务里的 `chapters[]`。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `job_chapter_id` | varchar(64) | 主键 |
| `job_id` | varchar(64) | 所属任务 ID |
| `chapter_no` | int | 章节号 |
| `status` | varchar(32) | `pending` / `generating` / `completed` |
| `plot` | text | 本章剧情 |
| `emotion` | varchar(128) | 本章情绪 |
| `hook` | text | 本章钩子 |
| `budget` | int | 本章预算字数 |
| `text` | longtext | 本章正文 |
| `word_count` | int | 本章字数 |
| `checkpoint_path` | varchar(500) | 断点文件路径 |
| `summary_json` | longtext | 本章摘要结构 |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |

### 4.3 `generation_runs`

对应一次真正进入第三部分引擎的生成运行。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `run_id` | varchar(64) | 主键，建议 `title_timestamp` 或 UUID |
| `job_id` | varchar(64) / null | 对应后端任务 ID；CLI 直跑时可空 |
| `title` | varchar(255) | 小说标题 |
| `input_outline_text` | longtext | 实际传入引擎的框架文本 |
| `input_filename` | varchar(255) | 输入文件名 |
| `engine_entry` | varchar(255) | 当前可记录为 `novel-rewrite-engine/scripts/backend_generate.py` |
| `generator_entry` | varchar(255) | 当前可记录为 `novel-rewrite-engine/generators/novel_generator_v18.py` |
| `model_name` | varchar(64) | 使用模型 |
| `target_min_chars` | int | 目标最小字数 |
| `target_max_chars` | int | 目标最大字数 |
| `actual_chars` | int | 最终字数 |
| `chapter_count` | int | 章节数 |
| `enable_polish` | tinyint / bool | 是否开启润色 |
| `humanized` | tinyint / bool | 是否开启生活气要求 |
| `extra_requirement` | text | 额外要求 |
| `config_path` | varchar(500) | 主配置路径 |
| `format_config_path` | varchar(500) | 格式配置路径 |
| `result_path` | varchar(500) | 正文输出路径 |
| `blueprint_path` | varchar(500) | 蓝图输出路径 |
| `reference_json_path` | varchar(500) | references JSON 路径 |
| `reference_md_path` | varchar(500) | references Markdown 路径 |
| `status` | varchar(32) | `success` / `failed` / `partial` |
| `error_message` | text | 失败信息 |
| `started_at` | datetime | 开始时间 |
| `finished_at` | datetime | 结束时间 |

### 4.4 `generation_blueprints`

对应 `extract_blueprint()` 输出和 `novel-rewrite-engine/outputs/chapter_blueprints/*_blueprint.json` 的 `blueprint`。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `blueprint_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `genre` | varchar(128) | 类型 |
| `protagonist` | text | 主角概括 |
| `antagonist` | text | 对立面概括 |
| `opening_hook` | text | 开篇抓手 |
| `core_conflict` | text | 核心冲突 |
| `emotional_engine` | varchar(128) | 情绪引擎 |
| `core_reversal` | text | 核心反转 |
| `must_payoffs_json` | json / text | 必兑现点 |
| `chapter_functions_json` | json / text | 章节功能串 |
| `escalation_curve_json` | json / text | 升级曲线 |
| `taboo_phrases_json` | json / text | 禁用表达 |
| `raw_blueprint_json` | longtext | 原始蓝图 JSON |
| `created_at` | datetime | 创建时间 |

### 4.5 `generation_chapter_plans`

对应 `plan_chapters()` 输出和 `*_blueprint.json` 的 `chapters`。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `chapter_plan_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `blueprint_id` | varchar(64) | 所属蓝图 ID |
| `chapter_no` | int | 章节号 |
| `plot` | text | 本章剧情 |
| `emotion` | varchar(128) | 本章主情绪 |
| `hook` | text | 本章钩子 |
| `emotion_arc` | varchar(255) | 情绪弧 |
| `beat_count` | int | 分拍数 |
| `function_name` | varchar(128) | `function` 字段 |
| `stage` | varchar(32) | 阶段 |
| `pacing` | varchar(32) | 节奏 |
| `chapter_function` | varchar(128) | 章节功能 |
| `conflict_type_json` | json / text | 冲突类型 |
| `article_emotion_json` | json / text | 文内情绪 |
| `reader_emotion_json` | json / text | 读者情绪 |
| `key_events_json` | json / text | 关键事件 |
| `key_characters_json` | json / text | 关键人物 |
| `scene_list_json` | json / text | 场景列表 |
| `evidence_list_json` | json / text | 证据列表 |
| `hook_strength` | varchar(32) | 钩子强度 |
| `raw_plan_json` | longtext | 原始章节规划 JSON |
| `created_at` | datetime | 创建时间 |

### 4.6 `generation_scene_cards`

对应 `build_scene_card()` 结果；当前真实落点仍在 references JSON 中。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `scene_card_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `chapter_plan_id` | varchar(64) | 对应章节规划 ID |
| `chapter_no` | int | 章节号 |
| `opening` | text | 本章开场 |
| `beats_json` | json / text | 分拍列表 |
| `chapter_end_hook` | text | 章末钩子 |
| `raw_scene_card_json` | longtext | 原始场景卡 JSON |
| `created_at` | datetime | 创建时间 |

### 4.7 `generation_chapters`

对应最终逐章正文。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `chapter_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `job_id` | varchar(64) / null | 对应后端任务 ID |
| `chapter_plan_id` | varchar(64) | 对应章节规划 ID |
| `scene_card_id` | varchar(64) | 对应场景卡 ID |
| `chapter_no` | int | 章节号 |
| `chapter_title` | varchar(255) | 章节标题 |
| `chapter_text` | longtext | 最终保存正文 |
| `word_count` | int | 本章字数 |
| `checkpoint_path` | varchar(500) / null | 当前章节断点路径 |
| `result_path` | varchar(500) | 所属结果文件路径 |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |

### 4.8 `generation_summaries`

对应 `gen_summary()` 返回结构。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `summary_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `chapter_id` | varchar(64) | 所属章节 ID |
| `chapter_no` | int | 章节号 |
| `what` | text | 本章发生了什么 |
| `who_won` | text | 谁占优 |
| `revealed_info` | text | 揭露信息 |
| `char_state` | text | 角色状态 |
| `open_threads_json` | json / text | 未收线索 |
| `hook` | text | 章尾钩子 |
| `last_lines` | text | 末尾承接句 |
| `raw_summary_json` | longtext | 原始摘要 JSON |
| `created_at` | datetime | 创建时间 |

### 4.9 `generation_reference_traces`

对应每章 references 里的聚合级检索结果。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `trace_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `chapter_id` | varchar(64) | 所属章节 ID |
| `chapter_no` | int | 章节号 |
| `plot` | text | 本章剧情 |
| `emotion` | varchar(128) | 本章情绪 |
| `hook` | text | 本章钩子 |
| `emotion_arc` | varchar(255) | 情绪弧 |
| `beat_count` | int | 分拍数 |
| `function_name` | varchar(128) | 章节功能名 |
| `scene_card_json` | longtext | 当前章场景卡 |
| `query_labels_json` | json / text | 检索标签列表 |
| `groups_json` | longtext | 分组文本结果 |
| `per_source_json` | json / text | 来源分布 |
| `per_source_by_label_json` | json / text | 按标签分来源分布 |
| `distances_by_label_json` | json / text | 各标签距离 |
| `diagnostics_json` | longtext | 诊断信息 |
| `raw_trace_json` | longtext | 原始 trace JSON |
| `created_at` | datetime | 创建时间 |

### 4.10 `generation_reference_hits`

对应 references 里 `group_items` 展开的单条召回记录。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `trace_hit_id` | varchar(64) | 主键 |
| `trace_id` | varchar(64) | 所属 trace ID |
| `query_label` | varchar(64) | 检索类别 |
| `source_file` | varchar(255) | 来源文件 |
| `source_title` | varchar(255) | 来源标题 |
| `chunk_id` | varchar(128) | 命中 chunk ID |
| `source_chapter_no` | int | 来源章节号 |
| `content_role` | varchar(32) | `intro` / `chapter_scene` / `paywall_candidate` |
| `chapter_function` | varchar(128) | 章节功能 |
| `narrative_function` | varchar(128) | 叙事功能 |
| `semantic_tag` | varchar(64) | 语义标签 |
| `style_tag` | varchar(64) | 风格标签 |
| `scene_function_tag` | varchar(64) | 场景功能标签 |
| `story_phase_tag` | varchar(64) | 故事阶段标签 |
| `matched_chapter_beat` | text | 命中拍点 |
| `distance` | decimal(10,6) | 向量距离 |
| `text_content` | longtext | 命中文本 |
| `payload_json` | longtext | 原始 payload |
| `created_at` | datetime | 创建时间 |

### 4.11 `source_books`

对应 `novel-rewrite-engine/data/bestseller/*.txt` 和 `data/outline/*.txt` 的来源书级资产。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `book_id` | varchar(64) | 主键 |
| `source_file` | varchar(255) | 来源文件名 |
| `title` | varchar(255) | 标题 |
| `source_type` | varchar(32) | `bestseller` / `outline` / `generated` |
| `chapter_count` | int | 章节数 |
| `character_count` | int | 人物数 |
| `extra_json` | longtext | 其他附加字段 |
| `created_at` | datetime | 创建时间 |

### 4.12 `source_outlines`

对应 `parse_outline_book()` 的书级梗概结构。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `outline_id` | varchar(64) | 主键 |
| `book_id` | varchar(64) | 所属书 ID |
| `source_file` | varchar(255) | 来源文件 |
| `title` | varchar(255) | 标题 |
| `world_setting` | text | 世界观 |
| `core_trope_json` | json / text | 核心梗 |
| `core_conflict` | text | 核心冲突 |
| `story_background` | text | 故事背景 |
| `opening_conflict` | text | 开场冲突 |
| `protagonist_profile` | text | 主角画像 |
| `mainline_events_json` | json / text | 主线事件 |
| `ending_summary` | text | 结局概述 |
| `one_line_hook` | text | 一句话卖点 |
| `genre_tags_json` | json / text | 类型标签 |
| `style_tags_json` | json / text | 风格标签 |
| `stage_outline_json` | json / text | 阶段聚合信息 |
| `raw_sections_json` | longtext | 原始分段 |
| `schema_version` | varchar(64) | 当前为 `outline_schema_v1` |
| `created_at` | datetime | 创建时间 |

### 4.13 `source_characters`

对应 `character_list`。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `character_id` | varchar(64) | 主键 |
| `book_id` | varchar(64) | 所属书 ID |
| `outline_id` | varchar(64) | 所属梗概 ID |
| `name` | varchar(128) | 角色名 |
| `role_type` | varchar(64) | 角色类型 |
| `role_position` | varchar(128) | 角色定位 |
| `tags_json` | json / text | 标签 |
| `image_desc` | text | 外形描述 |
| `personality` | text | 性格 |
| `key_experiences_json` | json / text | 关键经历 |
| `extra_attributes_json` | json / text | 扩展字段 |
| `created_at` | datetime | 创建时间 |

### 4.14 `source_chapter_cards`

对应 `chapter_cards`。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `chapter_card_id` | varchar(64) | 主键 |
| `book_id` | varchar(64) | 所属书 ID |
| `outline_id` | varchar(64) | 所属梗概 ID |
| `chapter_no` | int | 章节号 |
| `stage` | varchar(32) | 阶段 |
| `stage_index` | int | 阶段序号 |
| `title_hint` | varchar(255) | 章节提示标题 |
| `plot_summary` | text | 剧情摘要 |
| `article_emotion_json` | json / text | 文内情绪 |
| `reader_emotion_json` | json / text | 读者情绪 |
| `pacing` | varchar(32) | 节奏 |
| `chapter_function` | varchar(128) | 章节功能 |
| `conflict_type_json` | json / text | 冲突类型 |
| `key_events_json` | json / text | 关键事件 |
| `key_characters_json` | json / text | 关键人物 |
| `scene_list_json` | json / text | 场景列表 |
| `evidence_list_json` | json / text | 证据列表 |
| `hook_type` | varchar(64) | 钩子类型 |
| `hook_strength` | varchar(32) | 钩子强度 |
| `input_status` | varchar(32) | 当前为 `unmapped` 等 |
| `mapped_chunk_ids_json` | json / text | 映射 chunk 列表 |
| `next_chapter_expectation` | text | 下章承接期待 |
| `notes` | text | 备注 |
| `created_at` | datetime | 创建时间 |

### 4.15 `rag_records`

对应 Qdrant payload 的关系型镜像表。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `record_id` | varchar(128) | 主键，对应 payload `_record_id` |
| `collection_name` | varchar(64) | `splitter_outlines` / `tomato_novels` |
| `record_type` | varchar(64) | `outline_book` / `chapter_card` / `character_profile` / `body_chunk` 等 |
| `book_id` | varchar(64) | 来源书 ID |
| `source` | varchar(255) | 来源文件 |
| `title` | varchar(255) | 来源标题 |
| `chapter_no` | int | 来源章节号 |
| `chunk_id` | varchar(128) | chunk ID |
| `content_role` | varchar(32) | `intro` / `chapter_scene` / `paywall_candidate` |
| `chunk_level` | varchar(32) | `L1` 等 |
| `document_text` | longtext | 展示文本 |
| `retrieval_text` | longtext | 检索文本 |
| `semantic_tag` | varchar(64) | 语义标签 |
| `style_tag` | varchar(64) | 风格标签 |
| `chapter_function` | varchar(128) | 章节功能 |
| `narrative_function` | varchar(128) | 叙事功能 |
| `story_phase_tag` | varchar(64) | 故事阶段标签 |
| `scene_function_tag` | varchar(64) | 场景功能标签 |
| `conflict_type_text` | text | 冲突类型文本 |
| `event_tag_text` | text | 事件标签文本 |
| `emotion_tag_text` | text | 情绪标签文本 |
| `reader_effect_tag_text` | text | 读者效果标签文本 |
| `scene_tag_text` | text | 场景标签文本 |
| `evidence_tag_text` | text | 证据标签文本 |
| `payload_json` | longtext | 完整 payload |
| `created_at` | datetime | 创建时间 |

### 4.16 `chapter_versions`

只有接入人工编辑后再启用。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `version_id` | varchar(64) | 主键 |
| `chapter_id` | varchar(64) | 章节 ID |
| `version_no` | int | 版本号 |
| `content` | longtext | 当前版本内容 |
| `source_type` | varchar(32) | `ai` / `editor` |
| `editor_id` | varchar(64) | 编辑人 ID |
| `created_at` | datetime | 创建时间 |

---

## 5. 最终推荐关系

```text
write_jobs
-> write_job_chapters

generation_runs
-> generation_blueprints
-> generation_chapter_plans
-> generation_scene_cards
-> generation_chapters
-> generation_summaries
-> generation_reference_traces
-> generation_reference_hits

source_books
-> source_outlines
-> source_characters
-> source_chapter_cards

rag_records
```

可选补充：

```text
generation_chapters
-> chapter_versions
```

---

## 6. 现在最推荐的落地策略

如果你们现在要围绕 merged 仓库先快速建库：

1. 先建 `write_jobs`、`write_job_chapters`
2. 再建 `generation_runs` 到 `generation_reference_hits`
3. 最后按需要补 `source_*` 和 `rag_records`

这样才能同时覆盖：

1. 前端发起任务后的后端运行态
2. 第三部分引擎的真实输出物
3. 语料与 RAG 的来源追踪
