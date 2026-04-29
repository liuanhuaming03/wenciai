# 第三阶段 AI 重写：当前 merged 仓库用例图与数据库表设计

本文档已按当前 `wenciai` merged 仓库真实结构重写。

这里的“当前真实结构”包括两层：

1. 第三部分生成引擎本体
   - `novel-rewrite-engine/generators/*`

2. 主项目后端接入层
   - `backend/app.py`
   - `backend/services/rewrite_engine/bridge.py`

当前用户侧真实调用链是：

```text
frontend
-> backend/app.py
-> backend/services/rewrite_engine/bridge.py
-> novel-rewrite-engine/scripts/backend_generate.py
-> novel-rewrite-engine/generators/novel_generator_v18.py
```

---

## 1. 先说明和旧稿不同的地方

这次修订，重点把文档从“只描述第三部分引擎内核”改成“描述 merged 仓库里已经接入后的真实结构”。

### 1.1 已修正的不一致点

1. 不再只写 `generators/novel_generator_v18.py` 为入口。
   在 merged 仓库中，前端真正发起写作时先进入 `backend/app.py`，再走 `backend/services/rewrite_engine/bridge.py`。

2. 不再忽略主项目后端运行态。
   当前仓库里已经真实存在 `WRITE_JOBS`、`job_id`、章节进度、轮询状态，这些属于第三部分的“对外运行形态”。

3. 不再把输出路径写成仓库根目录视角。
   第三部分生成产物当前落在：
   - `novel-rewrite-engine/outputs/chapter_blueprints`
   - `novel-rewrite-engine/outputs/generated_novels/result`
   - `novel-rewrite-engine/outputs/generated_novels/references`

4. 不再只把“第三阶段 AI 重写”理解成离线脚本链。
   当前在 merged 仓库中，它已经是：
   - 前端可触发
   - 后端可轮询
   - 引擎子进程可执行
   - 输出物可落盘

---

## 2. 当前 merged 仓库定位

可以把当前 merged 仓库中的第三部分理解成一个“已接入主站后端的独立 AI 重写引擎”。

对外主链是：

```text
前端输入最终框架
-> 后端创建写作任务 job
-> bridge 调起第三部分引擎
-> 引擎解析梗概结构
-> 提炼蓝图
-> 生成章节规划
-> 每章生成 scene card
-> 每章执行正文 RAG 检索
-> 每章生成正文
-> 每章生成摘要接续
-> 输出整本小说
-> 后端持续返回任务进度
```

对当前 merged 仓库来说，最关键的资产不再只有“引擎输出文件”，而是 4 类：

1. 前端交互层
   `frontend/`

2. 后端运行层
   `backend/app.py`

3. 第三部分引擎层
   `novel-rewrite-engine/`

4. 语料 / 检索 / 产物层
   `novel-rewrite-engine/data/`
   `novel-rewrite-engine/outputs/`
   `novel-rewrite-engine/data/rag_db/`

---

## 3. 当前 merged 仓库里的核心对象

按当前代码真实存在的结构，主对象建议整理成 4 层：

```text
write_job
-> write_job_chapter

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

其中最重要的对应关系是：

- `write_job`、`write_job_chapter`
  - 来自 `backend/app.py` 中的任务态结构
- `source_outline`、`source_character`、`source_chapter_card`
  - 来自 `parse_outline_book()`
- `generation_blueprint`
  - 来自 `extract_blueprint()`
- `generation_chapter_plan`
  - 来自 `plan_chapters()`
- `generation_scene_card`
  - 来自 `build_scene_card()`
- `generation_summary`
  - 来自 `gen_summary()`
- `generation_reference_trace`
  - 来自 `_chapter_reference_payload()` 与 `save_reference_files()`
- `rag_record`
  - 对应 Qdrant payload 镜像

---

## 4. 当前用例图

下面用 Mermaid 表达当前 merged 仓库下的真实调用链。

```mermaid
flowchart LR
    U[用户]
    FE[前端页面]

    subgraph BE[主项目后端]
        B1(创建写作任务)
        B2(维护 job 状态)
        B3(轮询返回章节进度)
        B4(bridge 调用第三部分)
    end

    subgraph ENG[第三部分 AI 重写引擎]
        E1(输入框架文本)
        E2(解析梗概结构)
        E3(提炼蓝图 blueprint)
        E4(梗概库检索 splitter_outlines)
        E5(抽取导语 few-shot)
        E6(生成章节规划 chapter plan)
        E7(逐章生成 scene card)
        E8(正文库检索 tomato_novels)
        E9(生成章节正文)
        E10(可选润色)
        E11(生成上章摘要)
        E12(保存 references)
        E13(拼接整本小说)
        E14(输出 result txt)
    end

    S1[(outline/bestseller)]
    S2[(Qdrant)]
    S3[(engine outputs)]

    U --> FE
    FE --> B1
    B1 --> B2
    B2 --> B4
    FE --> B3
    B3 --> FE

    B4 --> E1
    E1 --> E2
    E2 --> E3
    E3 --> E4
    E4 --> E5
    E3 --> E6
    E6 --> E7
    E7 --> E8
    E5 --> E9
    E8 --> E9
    E7 --> E9
    E9 --> E10
    E10 --> E11
    E9 --> E12
    E11 --> E7
    E10 --> E13
    E13 --> E14

    S1 --> E2
    S1 --> S2
    E4 --> S2
    E8 --> S2
    E3 --> S3
    E6 --> S3
    E12 --> S3
    E14 --> S3

    E3 --> B2
    E6 --> B2
    E9 --> B2
    E11 --> B2
    E14 --> B2
```

---

## 5. 当前数据主线

把这条主线换成数据库语言后，更准确的表达是：

```text
frontend action
-> write_job
-> write_job_chapter

write_job
-> generation_run
-> generation_blueprint
-> generation_chapter_plan
-> generation_scene_card
-> generation_chapter
-> generation_summary
-> generation_reference_trace
-> generation_reference_hit

source_book
-> source_outline
-> source_character
-> source_chapter_card

rag_record
```

这里有 3 个关键点：

1. `stage` 仍然不是独立主表，而是 `source_chapter_card` 和 `generation_chapter_plan` 的字段。
2. `scene_card` 现在是章节级对象，真实落点仍在 references JSON。
3. merged 仓库下已经多了一层 `write_job` 任务态，这一层必须纳入文档。

---

## 6. 当前真实持久化结构

### 6.1 后端运行态

当前后端真实维护的任务结构位于 `backend/app.py`：

- `WRITE_JOBS[job_id]`
- `chapters[]`
- `status`
- `current_stage`
- `current_chapter`
- `checkpoint_path`
- `summary`

这部分当前主要存在于内存和快照中，不是引擎输出文件。

### 6.2 梗概库

当前梗概库集合：

- `splitter_outlines`

主要记录类型：

- `outline_book`
- `character_profile`
- `chapter_card`

来源：

- `novel-rewrite-engine/generators/rag/build_outline_rag_v19.py`
- `parse_outline_book()`

### 6.3 正文库

当前正文库集合：

- `tomato_novels`

关键维度：

- `content_role`
  - `intro`
  - `chapter_scene`
  - `paywall_candidate`
- `chunk_level`
  - 当前主用 `L1`

### 6.4 蓝图输出

当前蓝图真实路径：

- `novel-rewrite-engine/outputs/chapter_blueprints/*_blueprint.json`

稳定结构仍为：

```json
{
  "title": "...",
  "blueprint": {},
  "chapters": []
}
```

### 6.5 References 输出

当前 references 真实路径：

- `novel-rewrite-engine/outputs/generated_novels/references/*_references.json`

稳定结构仍为：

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
      "scene_card": {},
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

### 6.6 正文输出

当前正文真实路径：

- `novel-rewrite-engine/outputs/generated_novels/result/*.txt`

---

## 7. 推荐数据库表结构

下面按“当前 merged 仓库真实结构可直接映射”的方式设计。

### 7.1 后端任务表

#### `write_jobs`

前端触发写作后的任务主表。

| 字段名 | 含义 |
|---|---|
| `job_id` | 任务 ID |
| `title` | 标题 |
| `model_name` | 模型名 |
| `enable_polish` | 是否润色 |
| `status` | 任务状态 |
| `current_stage` | 当前阶段 |
| `current_chapter` | 当前章节 |
| `chapter_count` | 章节总数 |
| `completed_chapters` | 已完成章节数 |
| `output_path` | 最终输出路径 |
| `novel_text` | 最终全文缓存 |
| `word_count` | 最终字数 |
| `error_message` | 错误信息 |
| `created_at` | 创建时间 |
| `updated_at` | 更新时间 |

#### `write_job_chapters`

任务章节进度表。

| 字段名 | 含义 |
|---|---|
| `job_chapter_id` | 主键 |
| `job_id` | 所属任务 ID |
| `chapter_no` | 章节号 |
| `status` | 状态 |
| `plot` | 本章剧情 |
| `emotion` | 本章情绪 |
| `hook` | 本章钩子 |
| `budget` | 预算字数 |
| `text` | 本章正文 |
| `word_count` | 本章字数 |
| `checkpoint_path` | 断点路径 |
| `summary_json` | 摘要 JSON |
| `created_at` | 创建时间 |
| `updated_at` | 更新时间 |

### 7.2 语料资产表

#### `source_books`

来源书主表。

| 字段名 | 含义 |
|---|---|
| `book_id` | 书 ID |
| `source_file` | 来源文件 |
| `title` | 标题 |
| `source_type` | 来源类型 |
| `chapter_count` | 章节数 |
| `character_count` | 人物数 |
| `extra_json` | 其他信息 |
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
| `input_status` | 映射状态 |
| `mapped_chunk_ids_json` | 已映射 chunk |
| `next_chapter_expectation` | 下章期待 |
| `notes` | 备注 |
| `created_at` | 创建时间 |

### 7.3 RAG 镜像表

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

### 7.4 引擎运行表

#### `generation_runs`

记录一次真正进入第三部分引擎的生成。

| 字段名 | 含义 |
|---|---|
| `run_id` | 运行 ID |
| `job_id` | 对应后端任务 ID |
| `title` | 标题 |
| `input_outline_text` | 传入框架文本 |
| `input_filename` | 输入文件名 |
| `engine_entry` | 引擎入口脚本 |
| `generator_entry` | 生成器入口 |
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
| `result_path` | 正文路径 |
| `blueprint_path` | 蓝图路径 |
| `reference_json_path` | references JSON 路径 |
| `reference_md_path` | references MD 路径 |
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
| `job_id` | 对应后端任务 ID |
| `chapter_plan_id` | 所属章节规划 ID |
| `scene_card_id` | 所属场景卡 ID |
| `chapter_no` | 章节号 |
| `chapter_title` | 章节标题 |
| `chapter_text` | 最终正文 |
| `word_count` | 字数 |
| `checkpoint_path` | 断点路径 |
| `result_path` | 结果文件路径 |
| `created_at` | 创建时间 |
| `updated_at` | 更新时间 |

#### `generation_summaries`

章节摘要。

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

每章检索轨迹聚合表。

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

如果你们现在要围绕当前 merged 仓库先快速建库，最小建议是先建这 10 张：

1. `write_jobs`
2. `write_job_chapters`
3. `generation_runs`
4. `generation_blueprints`
5. `generation_chapter_plans`
6. `generation_scene_cards`
7. `generation_chapters`
8. `generation_summaries`
9. `generation_reference_traces`
10. `generation_reference_hits`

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
    write_jobs ||--o{ write_job_chapters : has

    source_books ||--o{ source_outlines : has
    source_outlines ||--o{ source_characters : has
    source_outlines ||--o{ source_chapter_cards : has

    write_jobs ||--o{ generation_runs : triggers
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

如果完全按当前 merged 仓库真实代码和真实文件结构来看，第三阶段 AI 重写最稳的数据库主干不再只是：

```text
outline -> blueprint -> chapter_plan -> scene_card -> novel_chapter
```

而应该是：

```text
write_job -> write_job_chapter
write_job -> generation_run
generation_run -> generation_blueprint -> generation_chapter_plan -> generation_scene_card
generation_run -> generation_chapter -> generation_summary -> generation_reference_trace -> generation_reference_hit
source_outline -> source_chapter_card
rag_record
```

这样做有 4 个直接好处：

1. 和 merged 仓库当前真实运行入口一致。
2. 和前端任务轮询、后端任务态一致。
3. 和第三部分引擎真实输出文件一致。
4. 后续如果再接人工编辑、评分、复盘，不需要推翻现在结构。
