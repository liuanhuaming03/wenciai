# Generator 配置说明

当前生成器配置分成四类，运行时由 `generators/core/config_loader.py` 的
`load_generator_config()` 合并成旧版 `novel_config.json` 形状。

- `runtime.json`：字数、模型、路径、RAG 开关、全书补写等运行参数。
- `prompts/`：按阶段存放 prompt，Markdown 的 `##` section 会映射回旧键。
- `examples/`：正向例子和负样本禁令，按阶段分组。
- `dictionaries/`：默认值、原文进度、文本质量等规则词典。
- `format_control.json`：格式处理器配置，仍单独读取。
- `novel_config.json`：迁移期兜底文件。拆分文件优先生效，旧文件用于兼容和对照。

新增配置时优先放入上述分层，不再把 prompt、运行参数和词典混回一个大 JSON。
