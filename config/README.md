# 配置目录说明

当前运行仍读取根层配置文件，以保证现有命令不受影响。

## 当前生效文件

- `novel_config_v18.json`：小说生成主配置，包含 prompt、RAG 召回策略、语言质检、字数和模型设置。
- `format_control_v18.json`：格式控制配置，包含段落、对话、推送、弹幕等后处理规则。
- `chunk_label_schema_v2.json`：RAG chunk 标签 schema。
- `chunk_label_prompt_v2.md`：RAG chunk 标签标注 prompt。
- `chunk_tag_taxonomy_v1.md`：标签体系说明。
- `rag_chunk_build_v19.json`：正文库建库默认参数、词表、动作/事件提示配置。
- `chunk_labeler_v1.json`：scene chunk 标注器默认参数、outline 映射和提示词配置。
- `rag_outline_build_v19.json`：梗概库建库默认参数。
- `semantic_chunker_v1.json`：语义切块阈值配置。
- `outline_schema_taxonomy.json`：梗概结构解析使用的标准标签枚举。
- `outline_schema_hints.json`：梗概结构解析使用的关键词提示映射。
- `system_config.template.json`：系统配置模板。
- `model_api_keys.json`：本地私密密钥文件，不入库。

## 当前 RAG 配置分工

- `rag_chunk_build_v19.json`：控制正文库构建时的 chunk 参数、tag 词表、动作判定和 scene 推断提示。
- `chunk_labeler_v1.json`：控制 scene labeler 的 batch、outline 映射、合法标签集合和 fallback hint 词表。
- `rag_outline_build_v19.json`：控制梗概库 collection 名、reset 和输入文件后缀。
- `semantic_chunker_v1.json`：控制语义切块的默认阈值。

更完整的说明见：
- [RAG配置总说明与模块总览图](/Users/xiaoruan/Desktop/small_system_v2_final_engineered_export_20260429/docs/architecture/RAG配置总说明与模块总览图.md)

## 目标分层

- `generator/`：后续放生成主配置、prompt 和文本质检规则。
- `format/`：后续放格式控制配置。
- `rag/`：后续放 RAG 路由、schema、标签体系。
- `scorer/`：后续放评分器配置。
