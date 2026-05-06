# 生成器目录说明

当前兼容入口仍是：

```bash
python3.13 generators/novel_generator.py
```

但日常运行更建议从仓库根目录的 `scripts/` 发起，而不是直接敲这里的内部文件。

## 当前定位

- `novel_generator.py`：主小说生成器的兼容入口，当前主要保留运行时配置、兼容转发和少量桥接能力。
- `format_control.py`：正文格式后处理。
- `outline_schema.py`：梗概结构解析和检索文本构造。
- `rag/`：RAG 建库、向量库适配、导出、HTML 工作台。

## 当前已开始拆分的模块

- `core/`：已经承载配置加载、模型客户端、JSON 工具、文本工具。
- `planning/`：提供蓝图、章节规划、场景卡、梗概 schema 的标准入口。
- `writing/`：提供 prompt、正文生成、润色、质量检测的标准入口。
- `io/`：提供输入读取、输出保存、trace 写出的标准入口。
- `rag/runtime/`：提供 RAG 召回、rerank、few-shot、source 工具标准入口。
- `generation_pipeline.py`：主生成流程标准入口。
- `cli.py`：命令行标准入口。
- `runtime_adapter.py`：集中承接运行时适配访问，优先调用标准模块，只在配置和状态层面触达 `novel_generator.py`。

## 与 scripts 的关系

- `scripts/`：对外命令层，适合直接运行
- `generators/`：内部实现层，适合开发和复用

所以这里不追求“所有文件都适合用户直接启动”，而是追求“模块职责清楚、实现可以被入口层调用”。

## 兼容说明

`novel_generator.py` 仍是当前完整兼容入口，但核心实现已经大部分迁入对应子模块：

- `planning/`：蓝图、章节规划、场景卡
- `writing/`：prompt、生成、润色、质检
- `io/`：输入输出与引用追踪
- `rag/runtime/`：few-shot、source 归一化、检索、rerank

当前结构已经进一步收口成：

- `cli.py`：真实命令行入口
- `generation_pipeline.py`：真实主编排入口
- `runtime_adapter.py`：统一运行时桥接层，主流程经由它访问标准模块
- `novel_generator.py`：兼容入口 + 运行时配置/状态承载点

也就是说，当前结构已经从“模块壳 + 大文件实现”过渡到“模块真实实现 + 统一桥接层 + 兼容入口”的状态。现在 `generation_pipeline.py -> runtime_adapter.py -> planning/writing/io/rag/core` 已经是主要调用链，`novel_generator.py` 更接近兼容壳而不是新的主开发入口。
