# 生成器目录说明

当前稳定入口仍是：

```bash
python3.13 generators/novel_generator_v18.py
```

## 当前文件

- `novel_generator_v18.py`：主小说生成器，当前仍是兼容入口和主流程实现。
- `format_control_v18.py`：正文格式后处理。
- `outline_schema_v1.py`：梗概结构解析和检索文本构造。
- `rag/`：RAG 建库、向量库适配、导出、HTML 工作台。

## 当前已开始拆分的模块

- `core/`：已经承载配置加载、模型客户端、JSON 工具、文本工具。
- `planning/`：提供蓝图、章节规划、场景卡、梗概 schema 的标准入口。
- `writing/`：提供 prompt、正文生成、润色、质量检测的标准入口。
- `io/`：提供输入读取、输出保存、trace 写出的标准入口。
- `rag/runtime/`：提供 RAG 召回、rerank、few-shot、source 工具标准入口。
- `pipeline.py`：主生成流程标准入口。
- `cli.py`：命令行标准入口。

## 兼容说明

`novel_generator_v18.py` 仍是当前完整兼容实现。新模块已经建立标准入口，部分模块目前以 wrapper 方式调用兼容实现，这是为了保证现有功能不变。后续迁移时，只需要逐步把具体实现从兼容文件搬入对应模块即可。
