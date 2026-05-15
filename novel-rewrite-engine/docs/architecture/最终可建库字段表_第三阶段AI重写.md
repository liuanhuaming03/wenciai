# 最终可建库字段表：第三阶段 AI 重写

> 历史方案文档：本文用于后续数据库建模参考，部分输出路径沿用早期 `outputs/` 口径。当前本地生成器实际输出请以 `data/output/` 为准。

本文档已按当前项目真实结构修订，主要对齐这些事实：

- 当前主生成入口是 `generators/novel_generator.py`
- 当前梗概结构来自 `generators/outline_schema.py`
- 当前持久化结果主要是：
  - `data/output/chapter_blueprints/*_blueprint.json`
  - `data/output/generated_novels/result/*.txt`
  - `data/output/generated_novels/references/*_references.json`
  - `data/output/generated_novels/references/*_references.md`
  - `data/rag_db/qdrant_db/*`
- 当前项目不是“平台编辑系统”，代码里并没有真实落库的 `user_id`、`editor_id`、`project_id`、`edited_content`

---

## 1. 先修正旧稿里的几个不一致点

旧稿里有几处和当前项目结构不一致，已经按下面口径收敛：

1. 不再把 `outline_stage` 当成必建独立表。
   当前代码里阶段信息主要落在章节卡字段 `stage`、`stage_index` 上；`stage_outline` 只是从章节卡聚合出来的结果。

2. 不再把 `session / novel / novel_chapter` 设计成带编辑流的平台表。
   当前项目只产出生成结果，没有真实的在线编辑字段流。

3. 不再把 `chapter_plan`、`scene_card` 说成已经有独立文件持久化。
   当前实际情况是：
   - `chapter_plan` 落在 `*_blueprint.json` 的 `chapters`
   - `scene_card` 落在 `*_references.json` 的每章 `scene_card`

4. 运行主键更适合统一成 `run_id`，而不是先假设平台级 `session_id`。

---

## 2. 最推荐的建库方式

按当前项目，建议拆成两层：

1. 运行层：
   对应一次次小说生成，直接承接当前输出文件。

2. 语料层：
   对应 `data/outline`、`data/bestseller` 和 Qdrant payload 的关系型镜像。

如果要最快落地，先建运行层；如果后面要做 RAG 排查和工作台，再补语料层。

---

## 3. 现在最建议先建的核心表

### 3.1 运行层必建

1. `generation_runs`
2. `generation_blueprints`
3. `generation_chapter_plans`
4. `generation_scene_cards`
5. `generation_chapters`
6. `generation_summaries`
7. `generation_reference_traces`
8. `generation_reference_hits`

### 3.2 语料层建议补建

9. `source_books`
10. `source_outlines`
11. `source_characters`
12. `source_chapter_cards`
13. `rag_records`

### 3.3 可选表

14. `chapter_versions`

这张表只在后面真的接入人工编辑时再建。

---

## 4. 最终字段表

### 4.1 `generation_runs`

对应一次完整生成任务，直接映射当前脚本运行和输出文件。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `run_id` | varchar(64) | 主键，建议 `title_timestamp` 或 UUID |
| `title` | varchar(255) | 小说标题 |
| `input_path` | varchar(500) | 输入梗概路径 |
| `input_filename` | varchar(255) | 输入文件名 |
| `model_name` | varchar(128) | 使用模型 |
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

### 4.2 `generation_blueprints`

对应 `extract_blueprint()` 输出和 `*_blueprint.json` 的 `blueprint` 部分。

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

### 4.3 `generation_chapter_plans`

对应 `plan_chapters()` 输出和 `*_blueprint.json` 的 `chapters` 列表。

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

### 4.4 `generation_scene_cards`

对应 `build_scene_card()` 结果；当前虽然没有单独文件，但每章 `scene_card` 已进入 references JSON。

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

### 4.5 `generation_chapters`

对应最终逐章正文。这里按当前项目真实结构，只保留生成结果，不预埋编辑平台字段。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `chapter_id` | varchar(64) | 主键 |
| `run_id` | varchar(64) | 所属运行 ID |
| `chapter_plan_id` | varchar(64) | 对应章节规划 ID |
| `scene_card_id` | varchar(64) | 对应场景卡 ID |
| `chapter_no` | int | 章节号 |
| `chapter_title` | varchar(255) | 章节标题，可由 `第X章` 或后续规则生成 |
| `chapter_text` | longtext | 最终保存正文 |
| `word_count` | int | 本章字数 |
| `result_path` | varchar(500) | 所属结果文件路径 |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |

### 4.6 `generation_summaries`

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

### 4.7 `generation_reference_traces`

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

### 4.8 `generation_reference_hits`

对应 references 里 `group_items` 展开的单条召回记录。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `trace_hit_id` | varchar(64) | 主键 |
| `trace_id` | varchar(64) | 所属 trace ID |
| `query_label` | varchar(64) | 如 `对话参考片段` |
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
| `matched_chapter_beat` | text | 命中的拍点 |
| `distance` | decimal(10,6) | 向量距离 |
| `text_content` | longtext | 命中文本 |
| `payload_json` | longtext | 原始命中 payload |
| `created_at` | datetime | 创建时间 |

### 4.9 `source_books`

对应 `data/corpus/bestseller/*.txt` 和 `data/corpus/outline/*.txt` 的来源书级资产。

| 字段名 | 类型建议 | 说明 |
|---|---|---|
| `book_id` | varchar(64) | 主键，如 `novel_009` |
| `source_file` | varchar(255) | 来源文件名 |
| `title` | varchar(255) | 标题 |
| `source_type` | varchar(32) | `bestseller` / `outline` / `generated` |
| `chapter_count` | int | 章节数 |
| `character_count` | int | 人物数 |
| `extra_json` | longtext | 其他附加字段 |
| `created_at` | datetime | 创建时间 |

### 4.10 `source_outlines`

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
| `schema_version` | varchar(64) | 当前为 `outline_schema` |
| `created_at` | datetime | 创建时间 |

### 4.11 `source_characters`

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

### 4.12 `source_chapter_cards`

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

### 4.13 `rag_records`

对应 Qdrant payload 的关系型镜像表，用来承接 `splitter_outlines` 和 `tomato_novels`。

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

### 4.14 `chapter_versions`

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
source_books
-> source_outlines
-> source_characters
-> source_chapter_cards

generation_runs
-> generation_blueprints
-> generation_chapter_plans
-> generation_scene_cards
-> generation_chapters
-> generation_summaries
-> generation_reference_traces
-> generation_reference_hits

rag_records
```

可选补充：

```text
generation_chapters
-> chapter_versions
```

---

## 6. 现在最推荐的落地策略

如果你们现在想最快落库：

1. 先建 `generation_runs` 到 `generation_reference_hits` 这 8 张运行层表。
2. 先把现有 `outputs/` 里的 JSON 和 TXT 扫进去。
3. 后面如果要做 RAG 排查，再补 `source_*` 和 `rag_records`。

如果你们想一步到位：

1. 运行层 8 张
2. 语料层 5 张
3. 可选编辑表 1 张

这样和当前项目文件、函数输出、Qdrant payload 才是完全对齐的。
