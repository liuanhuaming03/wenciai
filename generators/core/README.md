# core 模块

这里承载主生成器的基础设施能力，避免 `novel_generator_v18.py` 继续堆积底层工具。

当前文件：

- `config_loader.py`：JSON 配置加载、点路径读取、prompt block 读取、项目路径解析。
- `llm_client.py`：火山引擎 ARK / DeepSeek Responses API 调用。
- `json_utils.py`：LLM JSON 输出提取与裸引号修复。
- `text_utils.py`：字数统计和硬截断。
- `budgeting.py`：章节字数预算、整本裁剪、整本补写。

设计原则：

- `core` 不依赖 `planning`、`writing`、`rag`、`pipeline`。
- 主生成器可以保留旧函数名作为薄包装，但底层实现应放在这里。
- 后续新增通用能力时，优先判断是否能放入 `core`，避免继续塞进主脚本。
