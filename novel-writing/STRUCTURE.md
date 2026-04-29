# 项目目录结构（最终版 v18）

```text
system/
├── README.md
├── STRUCTURE.md
│
├── generators/
│   ├── novel_generator_v18.py
│   ├── format_control_v18.py
│   ├── build_outlines_from_novels_v18.py
│   ├── build_outline_rag_db_v18.py
│   ├── build_rag_db_v18.py
│   └── novel_splitter_v18.py
│
├── config/
│   ├── novel_config_v18.json
│   ├── format_control_v18.json
│   ├── model_api_keys.json
│   ├── model_api_keys.template.json
│   ├── hook_tags.json
│   └── system_config.template.json
│
├── data/
│   └── rag_db/
│       ├── modern_romantic_outlines/    # splitter_outlines
│       └── modern_romantic_novel/       # tomato_novels
│
├── outputs/
│   └── generated_novels/
│       ├── result/
│       └── checkpoint/
│
└── docs/
    ├── README.md
    └── generator_notes/
        ├── novel_generator_system_v18_overview.md
        └── rag_pipeline_v18.md
```

## 架构主链路

1. 原文库 -> `build_outlines_from_novels_v18.py`  
调用 `novel_splitter_v18.py` 生成拆解结果，并抽取最终梗概。

2. 梗概库 -> `build_outline_rag_db_v18.py`  
只入库最终梗概文本，集合名 `splitter_outlines`。

3. 原文片段库 -> `build_rag_db_v18.py`  
切分并入库原文片段，集合名 `tomato_novels`。

4. 生成 -> `novel_generator_v18.py`  
先走梗概检索，再走片段检索，最后按章节生成并写入 `result/checkpoint`。

## 关键外部目录

- 原文小说：`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels`
- 梗概输出：`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results`
- 生成输入：`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/modern_romantic_batch_results`
