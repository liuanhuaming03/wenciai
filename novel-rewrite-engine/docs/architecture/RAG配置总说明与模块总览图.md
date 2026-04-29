# RAG配置总说明与模块总览图

本文档用于回答两件事：

1. 当前 `RAG` 相关配置分别放在哪里、各自控制什么
2. 当前项目里 `scripts / cli / pipeline / runtime_facade / planning / writing / io / rag / core / v18` 的关系是什么

这份说明基于当前仓库真实结构整理，不再按“未来理想结构”描述。

## 1. 当前 RAG 配置总览

当前和 RAG 直接相关的配置，已经分成 4 份 JSON 加 2 份标签/提示文件：

| 文件 | 作用 | 主要被谁读取 |
| --- | --- | --- |
| `config/rag_chunk_build_v19.json` | 正文库建库配置 | `generators/rag/build_chunk_rag_v19.py` |
| `config/chunk_labeler_v1.json` | scene chunk 标注规则配置 | `generators/rag/chunk_labeler_v1.py` |
| `config/rag_outline_build_v19.json` | 梗概库建库配置 | `generators/rag/build_outline_rag_v19.py` |
| `config/semantic_chunker_v1.json` | 语义切块阈值配置 | `generators/rag/semantic_chunker_v1.py` |
| `config/chunk_label_schema_v2.json` | chunk 标注输出 schema | `generators/rag/chunk_labeler_v1.py` |
| `config/chunk_label_prompt_v2.md` | chunk 标注 prompt 模板 | `generators/rag/chunk_labeler_v1.py` |

另外还有两份和 RAG 间接相关的配置：

| 文件 | 作用 |
| --- | --- |
| `config/novel_config_v18.json` | 运行时 RAG 检索策略、route、few-shot、质检与生成设置 |
| `config/model_api_keys.json` | 本地模型密钥，RAG 标注器和生成器都会读取 |

## 2. 每份 RAG 配置控制什么

### 2.1 `rag_chunk_build_v19.json`

对应脚本：
- [generators/rag/build_chunk_rag_v19.py](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/rag/build_chunk_rag_v19.py)

当前主要分成 6 组：

1. `vector_store`
   - 正文库集合名
   - 是否重置集合
   - 默认 embedding 模型
   - 默认 chunk 标注模型名

2. `chunking`
   - `l1_chunk_min / l1_chunk_max`
   - `l1_chunk_min_sentences / l1_chunk_max_sentences`
   - `intro_max_sentences`
   - `split_mode`
   - `semantic_break_percentile`
   - `chunk_overlap_sentences`

3. `paywall`
   - 哪一章当作付费卡点章
   - 末尾几个 chunk 标为 `paywall_candidate`

4. `semantic_tagging`
   - 五大语义标签优先级
   - `Conflict / Plot / Character / Emotion / Setting` 的词表

5. `action_analysis`
   - `verbs`
   - `noise_words`
   - `body_reaction_hints`
   - `action_pattern_hints`

6. `scene_inference`
   - `event_hints`
   - `emotion_hints`
   - `reader_effect_hints`
   - `relation_state_hints`
   - `hook_tag_map`

适合继续调这里的场景：
- 想改正文 chunk 的默认长度和句数
- 想改语义标签词表
- 想改动作/身体反应判断
- 想改付费卡点章默认策略

### 2.2 `chunk_labeler_v1.json`

对应脚本：
- [generators/rag/chunk_labeler_v1.py](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/rag/chunk_labeler_v1.py)

当前主要分成 4 组：

1. `runtime`
   - `label_batch_size`
   - `section_text_max`
   - `chapter_context_max`

2. `outline_mapping`
   - `primary_outline_tags`
   - `valid_primary_outline_tags`
   - `legacy_semantic_map`
   - `section_outline_rule_map`

3. `tag_sets`
   - `story_phase_tags`
   - `scene_function_tags`
   - `semantic_focus_tags`

4. `hint_words`
   - `question_hints`
   - `lie_hints`
   - `evidence_hints`
   - `truth_hints`
   - `decision_hints`
   - `execute_hints`
   - `public_hints`
   - `relationship_hints`
   - `hook_hints`
   - `payoff_hints`
   - `ending_hints`

适合继续调这里的场景：
- 想改 LLM 标注批大小
- 想改 outline 到主标签的映射规则
- 想扩充 `story_phase / scene_function / semantic_focus` 合法集合
- 想改回退判定时依赖的提示词

### 2.3 `rag_outline_build_v19.json`

对应脚本：
- [generators/rag/build_outline_rag_v19.py](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/rag/build_outline_rag_v19.py)

当前主要分两组：

1. `vector_store`
   - 梗概库集合名
   - 是否重置集合
   - 默认 embedding 模型

2. `input`
   - 输入文件后缀

适合继续调这里的场景：
- 想换 outline collection 名
- 想控制是否每次重建都 reset
- 想改梗概拆解结果文件命名规范

### 2.4 `semantic_chunker_v1.json`

对应脚本：
- [generators/rag/semantic_chunker_v1.py](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/generators/rag/semantic_chunker_v1.py)

当前主要只有一组：

1. `thresholds`
   - `anchor_overlap_threshold`
   - `default_break_percentile`
   - `default_min_len_ratio`
   - `default_overlap_sentences`

适合继续调这里的场景：
- 想让语义切块更敏感或更保守
- 想改变锚点句的断点触发概率
- 想控制 chunk 之间默认是否 overlap

## 3. 当前配置读取边界

现在可以把 RAG 配置大致理解成 3 层：

1. 离线建库层
   - `rag_chunk_build_v19.json`
   - `rag_outline_build_v19.json`
   - `semantic_chunker_v1.json`

2. 标注层
   - `chunk_labeler_v1.json`
   - `chunk_label_schema_v2.json`
   - `chunk_label_prompt_v2.md`

3. 在线运行层
   - `novel_config_v18.json`

也就是说：
- 建库时的默认阈值和词表，尽量不要再塞回 Python 脚本
- 在线生成时的 route、few-shot、召回策略，仍然主要在 `novel_config_v18.json`

## 4. 环境变量优先级

当前这些 RAG 脚本仍然保留了环境变量覆盖能力，所以运行时优先级一般是：

1. 环境变量
2. `config/*.json`
3. 脚本里的最后兜底值

例如：
- `CHUNK_DB_DIR`
- `CHUNK_INPUT_DIR`
- `CHUNK_LABEL_MODEL`
- `OUTLINE_DB_DIR`
- `OUTLINE_INPUT_DIR`
- `RAG_EMBED_MODEL`

所以如果你发现“明明 JSON 改了但没生效”，优先检查是不是外部环境变量覆盖了它。

## 5. 当前模块总览图

下面这张图描述的是“当前真实主调用链”，不是未来理想图。

```mermaid
flowchart TD
    S["scripts/<br/>对外命令入口层"] --> C["generators/cli.py<br/>命令行入口"]
    S --> RB["generators/rag/*.py<br/>离线建库与工作台脚本"]

    C --> P["generators/pipeline.py<br/>主编排层"]
    C --> V["generators/novel_generator_v18.py<br/>兼容入口 / 运行时配置"]

    P --> F["generators/runtime_facade.py<br/>统一运行时桥接层"]

    F --> PL["planning/<br/>蓝图 / 章节规划 / scene card"]
    F --> W["writing/<br/>生成 / 润色 / 质检 / 摘要 / 后处理"]
    F --> I["io/<br/>输入读取 / checkpoint / blueprint / references"]
    F --> R["rag/runtime/<br/>在线检索 / rerank / few-shot / source utils"]
    F --> K["core/<br/>配置 / JSON / 文本工具 / budget"]
    F --> V

    RB --> RO["build_outline_rag_v19.py<br/>梗概库构建"]
    RB --> RC["build_chunk_rag_v19.py<br/>正文库构建"]
    RB --> RL["chunk_labeler_v1.py<br/>scene chunk 标注"]
    RB --> RS["semantic_chunker_v1.py<br/>语义切块"]

    RO --> CFG1["config/rag_outline_build_v19.json"]
    RC --> CFG2["config/rag_chunk_build_v19.json"]
    RL --> CFG3["config/chunk_labeler_v1.json<br/>+ schema/prompt"]
    RS --> CFG4["config/semantic_chunker_v1.json"]

    R --> Q["data/rag_db/qdrant_db<br/>Qdrant 本地库"]
    RO --> Q
    RC --> Q

    V --> CFGV18["config/novel_config_v18.json<br/>config/format_control_v18.json"]
    RL --> KEY["config/model_api_keys.json"]
    V --> KEY
```

## 6. 最短理解方式

如果只记一件事，可以记成下面这句：

- `scripts` 是对外入口
- `cli -> pipeline -> runtime_facade` 是主生成调用链
- `planning / writing / io / rag / core` 是真实实现层
- `novel_generator_v18.py` 现在更像兼容壳和运行时配置承载点
- `generators/rag/*.py` 负责离线建库，相关硬编码正在逐步迁入 `config/*.json`

## 7. 当前最推荐的维护规则

1. 新的默认阈值、词表、标签集合，优先放进 `config/*.json`
2. 新的算法逻辑，放进 `generators/` 对应模块
3. 不再把大段词表继续硬写进 `build_*` 或 `labeler_*` 脚本
4. 运行时 route 和生成策略，优先看 `novel_config_v18.json`
5. 离线建库参数，优先看这 4 份 RAG JSON
