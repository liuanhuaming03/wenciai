# 配置目录说明

配置现在按用途分层，运行时代码通过 `generators/core/config_paths.py` 统一解析路径。新路径优先生效，少量旧根路径仍作为兼容兜底。

## 目录结构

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

## 分工

- `generator/novel_config.json`：小说生成主配置，包含字数、模型、RAG 运行时策略、文本质检和 prompt。
- `generator/format_control.json`：格式控制配置，包含段落、对话、推送、弹幕等后处理规则。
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
