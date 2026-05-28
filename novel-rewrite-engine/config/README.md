# 配置目录说明

配置现在按用途分层，运行时代码通过 `generators/core/config_paths.py` 统一解析路径。新路径优先生效，少量旧根路径仍作为兼容兜底。

## 目录结构

```text
config/
  generator/
    runtime.json
    prompts/
      scene_card.md
      chapter_writer.md
      summary.md
      global_pad.md
    examples/
      positive_examples.json
      negative_examples.json
    dictionaries/
      defaults.json
      source_progress.json
      text_quality.json
    format_control.json
    novel_config.json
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

## 分工

- `generator/runtime.json`：小说生成运行参数，包含字数、模型、路径、RAG 运行时策略和全书补写 token 等。
- `generator/prompts/*.md`：按阶段拆分的 prompt。运行时会解析 `## system`、`## user`、`## blocks.xxx` 等 section 并合并为旧配置键。
- `generator/examples/*.json`：正向例子和负样本禁令，按阶段分组，方便后续逐步接入 prompt。
- `generator/dictionaries/*.json`：默认值、原文进度规则、文本质量词表等硬规则/词典映射。
- `generator/format_control.json`：格式控制配置，包含段落、对话、推送、弹幕等后处理规则。
- `generator/novel_config.json`：迁移期兼容入口和兜底。运行时优先读取拆分文件，再叠加到旧结构上，现有 `c("...")` 调用不需要改。
- `taxonomy/outline_schema_taxonomy.json`：梗概解析使用的标准标签枚举。
- `taxonomy/outline_schema_hints.json`：梗概解析使用的关键词、hook、章节功能和风格提示映射。
- `taxonomy/chunk_tag_taxonomy.md`：chunk 标签口径说明。
- `rag/rag_chunk_build.json`：正文库建库参数、scene 推断规则和 RAG 入库标签映射。
- `rag/rag_outline_build.json`：梗概库建库参数。
- `rag/semantic_chunker.json`：语义切块阈值配置。
- `rag/chunk_labeler.json`：scene chunk 标注器参数、outline 映射、合法标签和 fallback hint 词表。
- `rag/chunk_label_schema.json`：chunk 标注输出 schema。
- `rag/chunk_label_prompt.md`：chunk 标注 prompt 模板。
- `secrets/system_config.template.json`：系统配置模板。
- `secrets/model_api_keys.json`：本地私密密钥文件，不入库。

## 命名规则

- 当前生效文件不再使用 `_v1`、`_v2` 这类版本后缀。
- 若后续需要保留历史版本，放到归档目录或 Git 历史中，不在运行时文件名里表达版本。
- 新增规则优先放入已有配置分层，不新增平行配置文件。
