# 配置目录说明

当前运行仍读取根层配置文件，以保证现有命令不受影响。

## 当前生效文件

- `novel_config_v18.json`：小说生成主配置，包含 prompt、RAG 召回策略、语言质检、字数和模型设置。
- `format_control_v18.json`：格式控制配置，包含段落、对话、推送、弹幕等后处理规则。
- `chunk_label_schema_v2.json`：RAG chunk 标签 schema。
- `chunk_label_prompt_v2.md`：RAG chunk 标签标注 prompt。
- `chunk_tag_taxonomy_v1.md`：标签体系说明。
- `system_config.template.json`：系统配置模板。
- `model_api_keys.json`：本地私密密钥文件，不入库。

## 目标分层

- `generator/`：后续放生成主配置、prompt 和文本质检规则。
- `format/`：后续放格式控制配置。
- `rag/`：后续放 RAG 路由、schema、标签体系。
- `scorer/`：后续放评分器配置。

