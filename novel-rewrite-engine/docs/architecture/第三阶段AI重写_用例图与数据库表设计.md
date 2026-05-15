# 第三阶段 AI 重写：当前项目用例图与数据库表设计

> 历史方案文档：本文是未来数据库化/后台化阶段的设计参考，部分输出路径沿用早期 `outputs/` 口径。当前本地生成器路径以 `data/output/` 和当前架构文档为准。

本文档已按当前项目真实文件结构重写，主要参考：

- `generators/novel_generator.py`
- `generators/outline_schema.py`
- `generators/rag/build_outline_rag.py`
- `generators/rag/build_chunk_rag.py`
- `docs/architecture/当前系统数据库表设计.md`
- `docs/architecture/当前项目目录总览.md`
- `data/output/chapter_blueprints/*_blueprint.json`
- `data/output/generated_novels/references/*_references.json`

---

## 1. 先说明和旧稿不同的地方

这次修订，重点把文档从“平台化设想”改成“当前项目真实结构”。

### 1.1 已修正的不一致点

1. 删掉了旧的不存在路径。
   旧稿里的 `generators/legacy/novel_generator_monolith.py` 并不在当前项目中，真实文件是 `generators/novel_generator.py`。

2. 不再把 `outline_stage` 当成独立主对象。
   当前阶段信息主要在 `chapter_cards[*].stage`、`chapter_cards[*].stage_index` 中；`stage_outline` 是聚合结果，不是当前项目里的独立持久化实体。

3. 不再把 `session / user / project / editor` 当成当前代码已有字段。
   当前项目是本地生成链路，真实持久化的是文件和 Qdrant，不是在线平台编辑系统。

4. 不再假设 `chapter_plan` 和 `scene_card` 已经有独立文件。
   当前实际落点是：
   - `chapter_plan` 在 `outputs/chapter_blueprints/*_blueprint.json` 的 `chapters`
   - `scene_card` 在 `outputs/generated_novels/references/*_references.json` 的每章 `scene_card`

5. 不再把“重写”理解成独立任务系统。
   当前“第三阶段 AI 重写”在项目里实际表现为：
   输入梗概 -> 蓝图 -> 分章规划 -> 场景卡 -> RAG 检索 -> 逐章生成 -> 摘要接续 -> 输出整本小说

---

## 2. 当前项目定位

可以把当前项目理解成一个“梗概驱动、逐章生成、带 RAG 召回和章节接续”的小说生成系统。

对外主链是：

```text
输入梗概
-> 解析梗概结构
-> 提炼故事蓝图
-> 生成章节规划
-> 每章生成场景卡
-> 每章执行正文 RAG 检索
-> 每章生成正文
-> 生成上章摘要
-> 拼接整本小说
```

对当前项目来说，最关键的不是“平台上的编辑状态”，而是下面三类真实资产：

1. 语料资产：
   `data/outline`、`data/bestseller`

2. 检索资产：
   `data/rag_db/qdrant_db`，集合 `splitter_outlines`、`tomato_novels`

3. 运行产物：
   `outputs/chapter_blueprints`、`outputs/generated_novels/result`、`outputs/generated_novels/references`

---

## 3. 当前项目里的核心对象

按当前代码和输出结构，主对象建议整理成这几层：

```text
source_book
-> source_outline
-> source_character
-> source_chapter_card

generation_run
-> generation_blueprint
-> generation_chapter_plan
-> generation_scene_card
-> generation_chapter
-> generation_summary
-> generation_reference_trace
-> generation_reference_hit

rag_record
```

其中最重要的几个对应关系是：

- `source_outline`、`source_character`、`source_chapter_card` 来自 `parse_outline_book()`
- `generation_blueprint` 来自 `extract_blueprint()`
- `generation_chapter_plan` 来自 `plan_chapters()`
- `generation_scene_card` 来自 `build_scene_card()`
- `generation_reference_trace` 来自 `_chapter_reference_payload()` 和 `save_reference_files()`
- `generation_summary` 来自 `gen_summary()`
- `rag_record` 是 Qdrant payload 的关系型镜像

---

## 4. 当前用例图

下面用 Mermaid 表达当前项目的真实生成链路。

```mermaid
flowchart LR
    U[使用者]

    subgraph SYS[第三阶段 AI 重写系统]
        A(输入梗概 txt)
        B(解析结构化梗概)
        C(提炼蓝图 blueprint)
        D(梗概库检索 splitter_outlines)
        E(抽取导语 few-shot)
        F(生成章节规划 chapter plan)
        G(逐章生成 scene card)
        H(正文库检索 tomato_novels)
        I(生成章节正文)
        J(可选润色)
        K(生成上章摘要)
        L(保存 references)
        M(拼接整本小说)
        N(输出 result txt)
    end

    S1[(data/outline)]
    S2[(data/bestseller)]
    S3[(Qdrant)]
    S4[(outputs)]

    U --> A
    A --> B
    B --> C
    C --> D
    D --> E
    C --> F
    F --> G
    G --> H
    E --> I
    H --> I
    G --> I
    I --> J
    J --> K
    I --> L
    K --> G
    J --> M
    M --> N

    S1 --> B
    S2 --> S3
    B --> S3
    D --> S3
    H --> S3
    C --> S4
    F --> S4
    L --> S4
    N --> S4
```

---

## 5. 当前数据主线

把这条链路换成数据库语言后，更准确的表达是：

```text
source_book
-> source_outline
-> source_character
-> source_chapter_card

generation_run
-> generation_blueprint
-> generation_chapter_plan
-> generation_scene_card
-> generation_chapter
-> generation_summary
-> generation_reference_trace
-> generation_reference_hit
```

这里有两个关键点：

1. `stage` 不是当前项目的独立主表，而是 `source_chapter_card` 和 `generation_chapter_plan` 的字段。
2. `scene_card` 现在是章节级对象，已经有真实结构，但真实落点在 references JSON 里，而不是独立文件。

---

## 6. 当前真实持久化结构

### 6.1 梗概库

当前梗概库集合：

- `splitter_outlines`

主要记录类型：

- `outline_book`
- `character_profile`
- `chapter_card`

这些记录的来源是 `generators/rag/build_outline_rag.py`，底层结构来自 `parse_outline_book()`。

### 6.2 正文库

当前正文库集合：

- `tomato_novels`

当前正文记录最关键的维度有：

- `content_role`
  - `intro`
  - `chapter_scene`
  - `paywall_candidate`
- `chunk_level`
  - 当前主用 `L1`

### 6.3 蓝图输出

`outputs/chapter_blueprints/*_blueprint.json` 当前稳定结构是：

```json
{
  "title": "...",
  "blueprint": {
    "genre": "...",
    "protagonist": "...",
    "antagonist": "...",
    "opening_hook": "...",
    "core_conflict": "...",
    "emotional_engine": "...",
    "core_reversal": "...",
    "must_payoffs": [],
    "chapter_functions": [],
    "escalation_curve": [],
    "taboo_phrases": []
  },
  "chapters": [
    {
      "chapter": 1,
      "plot": "...",
      "emotion": "...",
      "hook": "...",
      "emotion_arc": "...",
      "beat_count": 4,
      "function": "...",
      "stage": "...",
      "pacing": "...",
      "chapter_function": "...",
      "conflict_type": [],
      "article_emotion": [],
      "reader_emotion": [],
      "key_events": [],
      "key_characters": [],
      "scene_list": [],
      "evidence_list": [],
      "hook_strength": "..."
    }
  ]
}
```

### 6.4 References 输出

`outputs/generated_novels/references/*_references.json` 当前稳定结构是：

```json
{
  "title": "...",
  "model": "...",
  "outline_sources": [],
  "fewshot_sources": [],
  "fewshot_examples": [],
  "fewshot_preview": [],
  "chapters": [
    {
      "chapter": 1,
      "plot": "...",
      "emotion": "...",
      "hook": "...",
      "emotion_arc": "...",
      "beat_count": 4,
      "function": "...",
      "scene_card": {
        "opening": "...",
        "beats": [],
        "chapter_end_hook": "..."
      },
      "query_labels": [],
      "groups": {},
      "group_items": {},
      "per_source": {},
      "per_source_by_label": {},
      "distances_by_label": {},
      "diagnostics": {}
    }
  ]
}
```

这也是为什么当前数据库表设计一定要有：

- `generation_scene_card`
- `generation_reference_trace`
- `generation_reference_hit`

---

## 7. 推荐数据库表结构

下面按“当前项目真实结构可直接映射”的方式设计。

### 7.1 语料资产表

#### `source_books`

来源书主表。

| 字段名 | 含义 |
|---|---|
| `book_id` | 书 ID |
| `source_file` | 来源文件 |
| `title` | 标题 |
| `source_type` | `bestseller` / `outline` / `generated` |
| `chapter_count` | 章节数 |
| `character_count` | 人物数 |
| `extra_json` | 其他补充信息 |
| `created_at` | 创建时间 |

#### `source_outlines`

书级梗概结构。

| 字段名 | 含义 |
|---|---|
| `outline_id` | 梗概 ID |
| `book_id` | 所属书 ID |
| `source_file` | 来源文件 |
| `title` | 标题 |
| `world_setting` | 世界观 |
| `core_trope_json` | 核心梗 |
| `core_conflict` | 核心冲突 |
| `story_background` | 故事背景 |
| `opening_conflict` | 开场冲突 |
| `protagonist_profile` | 主角画像 |
| `mainline_events_json` | 主线事件 |
| `ending_summary` | 结局 |
| `one_line_hook` | 一句话卖点 |
| `genre_tags_json` | 类型标签 |
| `style_tags_json` | 风格标签 |
| `stage_outline_json` | 阶段聚合信息 |
| `raw_sections_json` | 原始分段 |
| `schema_version` | schema 版本 |
| `created_at` | 创建时间 |

#### `source_characters`

角色卡。

| 字段名 | 含义 |
|---|---|
| `character_id` | 角色 ID |
| `book_id` | 所属书 ID |
| `outline_id` | 所属梗概 ID |
| `name` | 名字 |
| `role_type` | 角色类型 |
| `role_position` | 角色定位 |
| `tags_json` | 标签 |
| `image_desc` | 外形描述 |
| `personality` | 性格 |
| `key_experiences_json` | 关键经历 |
| `extra_attributes_json` | 扩展属性 |
| `created_at` | 创建时间 |

#### `source_chapter_cards`

章节卡。

| 字段名 | 含义 |
|---|---|
| `chapter_card_id` | 章节卡 ID |
| `book_id` | 所属书 ID |
| `outline_id` | 所属梗概 ID |
| `chapter_no` | 章节号 |
| `stage` | 阶段 |
| `stage_index` | 阶段序号 |
| `title_hint` | 提示标题 |
| `plot_summary` | 剧情摘要 |
| `article_emotion_json` | 文内情绪 |
| `reader_emotion_json` | 读者情绪 |
| `pacing` | 节奏 |
| `chapter_function` | 章节功能 |
| `conflict_type_json` | 冲突类型 |
| `key_events_json` | 关键事件 |
| `key_characters_json` | 关键人物 |
| `scene_list_json` | 场景列表 |
| `evidence_list_json` | 证据列表 |
| `hook_type` | 钩子类型 |
| `hook_strength` | 钩子强度 |
| `input_status` | 输入映射状态 |
| `mapped_chunk_ids_json` | 已映射 chunk |
| `next_chapter_expectation` | 下章期待 |
| `notes` | 备注 |
| `created_at` | 创建时间 |

### 7.2 RAG 镜像表

#### `rag_records`

Qdrant payload 镜像。

| 字段名 | 含义 |
|---|---|
| `record_id` | 业务记录 ID |
| `collection_name` | 集合名 |
| `record_type` | 记录类型 |
| `book_id` | 来源书 ID |
| `source` | 来源文件 |
| `title` | 来源标题 |
| `chapter_no` | 来源章节号 |
| `chunk_id` | chunk ID |
| `content_role` | 内容角色 |
| `chunk_level` | chunk 层级 |
| `document_text` | 展示文本 |
| `retrieval_text` | 检索文本 |
| `semantic_tag` | 语义标签 |
| `style_tag` | 风格标签 |
| `chapter_function` | 章节功能 |
| `narrative_function` | 叙事功能 |
| `story_phase_tag` | 故事阶段标签 |
| `scene_function_tag` | 场景功能标签 |
| `conflict_type_text` | 冲突类型文本 |
| `event_tag_text` | 事件标签文本 |
| `emotion_tag_text` | 情绪标签文本 |
| `reader_effect_tag_text` | 读者效果标签文本 |
| `scene_tag_text` | 场景标签文本 |
| `evidence_tag_text` | 证据标签文本 |
| `payload_json` | 完整 payload |
| `created_at` | 创建时间 |

### 7.3 生成运行表

#### `generation_runs`

一次完整生成。

| 字段名 | 含义 |
|---|---|
| `run_id` | 运行 ID |
| `title` | 标题 |
| `input_path` | 输入路径 |
| `input_filename` | 输入文件名 |
| `model_name` | 模型名 |
| `target_min_chars` | 目标最小字数 |
| `target_max_chars` | 目标最大字数 |
| `actual_chars` | 实际字数 |
| `chapter_count` | 章节数 |
| `enable_polish` | 是否润色 |
| `humanized` | 是否生活气 |
| `extra_requirement` | 额外要求 |
| `config_path` | 配置路径 |
| `format_config_path` | 格式配置路径 |
| `result_path` | 结果路径 |
| `blueprint_path` | 蓝图路径 |
| `reference_json_path` | references JSON 路径 |
| `reference_md_path` | references Markdown 路径 |
| `status` | 状态 |
| `error_message` | 错误信息 |
| `started_at` | 开始时间 |
| `finished_at` | 结束时间 |

#### `generation_blueprints`

蓝图实体。

| 字段名 | 含义 |
|---|---|
| `blueprint_id` | 蓝图 ID |
| `run_id` | 所属运行 ID |
| `genre` | 类型 |
| `protagonist` | 主角概括 |
| `antagonist` | 对立面概括 |
| `opening_hook` | 开篇抓手 |
| `core_conflict` | 核心冲突 |
| `emotional_engine` | 情绪引擎 |
| `core_reversal` | 核心反转 |
| `must_payoffs_json` | 必兑现点 |
| `chapter_functions_json` | 章节功能串 |
| `escalation_curve_json` | 升级曲线 |
| `taboo_phrases_json` | 禁用表达 |
| `raw_blueprint_json` | 原始蓝图 JSON |
| `created_at` | 创建时间 |

#### `generation_chapter_plans`

章节规划。

| 字段名 | 含义 |
|---|---|
| `chapter_plan_id` | 章节规划 ID |
| `run_id` | 所属运行 ID |
| `blueprint_id` | 所属蓝图 ID |
| `chapter_no` | 章节号 |
| `plot` | 剧情 |
| `emotion` | 主情绪 |
| `hook` | 钩子 |
| `emotion_arc` | 情绪弧 |
| `beat_count` | 分拍数 |
| `function_name` | `function` 字段 |
| `stage` | 阶段 |
| `pacing` | 节奏 |
| `chapter_function` | 章节功能 |
| `conflict_type_json` | 冲突类型 |
| `article_emotion_json` | 文内情绪 |
| `reader_emotion_json` | 读者情绪 |
| `key_events_json` | 关键事件 |
| `key_characters_json` | 关键人物 |
| `scene_list_json` | 场景列表 |
| `evidence_list_json` | 证据列表 |
| `hook_strength` | 钩子强度 |
| `raw_plan_json` | 原始规划 JSON |
| `created_at` | 创建时间 |

#### `generation_scene_cards`

场景卡实体。

| 字段名 | 含义 |
|---|---|
| `scene_card_id` | 场景卡 ID |
| `run_id` | 所属运行 ID |
| `chapter_plan_id` | 所属章节规划 ID |
| `chapter_no` | 章节号 |
| `opening` | 本章开场 |
| `beats_json` | 分拍列表 |
| `chapter_end_hook` | 章末钩子 |
| `raw_scene_card_json` | 原始场景卡 JSON |
| `created_at` | 创建时间 |

#### `generation_chapters`

最终逐章正文。

| 字段名 | 含义 |
|---|---|
| `chapter_id` | 章节 ID |
| `run_id` | 所属运行 ID |
| `chapter_plan_id` | 所属章节规划 ID |
| `scene_card_id` | 所属场景卡 ID |
| `chapter_no` | 章节号 |
| `chapter_title` | 章节标题 |
| `chapter_text` | 最终正文 |
| `word_count` | 字数 |
| `result_path` | 结果文件路径 |
| `created_at` | 创建时间 |
| `updated_at` | 更新时间 |

#### `generation_summaries`

章节摘要，用于下一章接续。

| 字段名 | 含义 |
|---|---|
| `summary_id` | 摘要 ID |
| `run_id` | 所属运行 ID |
| `chapter_id` | 所属章节 ID |
| `chapter_no` | 章节号 |
| `what` | 本章发生了什么 |
| `who_won` | 谁占优 |
| `revealed_info` | 揭露信息 |
| `char_state` | 人物状态 |
| `open_threads_json` | 未收线索 |
| `hook` | 钩子 |
| `last_lines` | 末尾承接句 |
| `raw_summary_json` | 原始摘要 JSON |
| `created_at` | 创建时间 |

#### `generation_reference_traces`

每章检索轨迹的聚合表。

| 字段名 | 含义 |
|---|---|
| `trace_id` | 轨迹 ID |
| `run_id` | 所属运行 ID |
| `chapter_id` | 所属章节 ID |
| `chapter_no` | 章节号 |
| `plot` | 本章剧情 |
| `emotion` | 本章情绪 |
| `hook` | 本章钩子 |
| `emotion_arc` | 情绪弧 |
| `beat_count` | 分拍数 |
| `function_name` | 章节功能名 |
| `scene_card_json` | 场景卡 JSON |
| `query_labels_json` | 检索标签 |
| `groups_json` | 文本分组结果 |
| `per_source_json` | 来源分布 |
| `per_source_by_label_json` | 按标签来源分布 |
| `distances_by_label_json` | 各标签距离 |
| `diagnostics_json` | 诊断信息 |
| `raw_trace_json` | 原始 trace |
| `created_at` | 创建时间 |

#### `generation_reference_hits`

单条召回命中表。

| 字段名 | 含义 |
|---|---|
| `trace_hit_id` | 命中 ID |
| `trace_id` | 所属轨迹 ID |
| `query_label` | 检索标签 |
| `source_file` | 来源文件 |
| `source_title` | 来源标题 |
| `chunk_id` | chunk ID |
| `source_chapter_no` | 来源章节号 |
| `content_role` | 内容角色 |
| `chapter_function` | 章节功能 |
| `narrative_function` | 叙事功能 |
| `semantic_tag` | 语义标签 |
| `style_tag` | 风格标签 |
| `scene_function_tag` | 场景功能标签 |
| `story_phase_tag` | 故事阶段标签 |
| `matched_chapter_beat` | 命中拍点 |
| `distance` | 向量距离 |
| `text_content` | 命中文本 |
| `payload_json` | 原始 payload |
| `created_at` | 创建时间 |

---

## 8. 最小可落地 MVP

如果你们现在只想先把“第三阶段 AI 重写项目”落成可查库结构，最小建议是先建这 8 张：

1. `generation_runs`
2. `generation_blueprints`
3. `generation_chapter_plans`
4. `generation_scene_cards`
5. `generation_chapters`
6. `generation_summaries`
7. `generation_reference_traces`
8. `generation_reference_hits`

如果后面要做语料侧检索诊断，再补这 5 张：

1. `source_books`
2. `source_outlines`
3. `source_characters`
4. `source_chapter_cards`
5. `rag_records`

---

## 9. 推荐关系图

```mermaid
erDiagram
    source_books ||--o{ source_outlines : has
    source_outlines ||--o{ source_characters : has
    source_outlines ||--o{ source_chapter_cards : has

    generation_runs ||--|| generation_blueprints : generates
    generation_runs ||--o{ generation_chapter_plans : expands
    generation_chapter_plans ||--o{ generation_scene_cards : derives
    generation_runs ||--o{ generation_chapters : outputs
    generation_chapters ||--o{ generation_summaries : has
    generation_chapters ||--o{ generation_reference_traces : logs
    generation_reference_traces ||--o{ generation_reference_hits : includes
```

---

## 10. 结论

如果完全按当前项目真实代码和真实文件结构来建库，最稳的主干不是旧稿里的：

```text
outline -> blueprint -> chapter_plan -> scene_card -> novel_chapter(带编辑流)
```

而应该是：

```text
source_outline -> source_chapter_card
generation_run -> generation_blueprint -> generation_chapter_plan -> generation_scene_card
generation_run -> generation_chapter -> generation_summary -> generation_reference_trace -> generation_reference_hit
rag_record
```

这样做有 4 个直接好处：

1. 和当前代码结构一致，不需要为了文档去发明项目里并不存在的对象。
2. 和当前输出文件一致，可以直接把 `outputs/` 和 Qdrant 数据回填进库。
3. 后面如果要接工作台、复盘、评分分析，字段已经够用。
4. 如果未来真要做人工编辑，再单独补 `chapter_versions` 即可，不会破坏当前主链。
