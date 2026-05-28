# generator prompts

每个阶段一个 Markdown 文件。解析规则：

- `## system` 写入对应阶段 system prompt。
- `## user` 写入对应阶段 user/template prompt。
- `## format` 可存 JSON 字符串或 JSON 对象文本。
- `## style_rules`、`## format_rules`、`## context_rules` 使用 JSON array。
- `## blocks.xxx` 会合并到旧结构 `prompt_blocks.xxx`。

运行时通过 `load_generator_config()` 合并这些文件，旧的 `c("...")` 调用保持不变。
