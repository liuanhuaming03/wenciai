# 输出目录说明

- `generated_novels/result/`：生成小说正文。
- `generated_novels/references/`：每次生成使用的 RAG/few-shot 引用。
- 固定过程查看器：启动后端后打开 `/process-trace`，可自动加载最新生成轨迹，也可切换历史 `*_references.json`。
- `generated_novels/checkpoint/`：中途断点。
- `chapter_blueprints/`：每次生成的蓝图和章节规划。
- `rag_exports/`：RAG 工作台导出数据，可重建。
- `chunk_label_cache/`：chunk 标注缓存，可重建但能节省模型调用成本。
- `scorer_reports/`：评分报告目录。

建议后续新增：

```text
outputs/final_versions/
```

用于保存人工确认满意的最终小说版本。
