# 数据目录说明

更新日期：2026-06-01

`data/` 是当前生成器的数据根目录。这里放稳定语料、当前重点 `corpus_100`、本次输入、生成输出和本地 RAG 数据。

## 当前结构

```text
data/
├── corpus/
│   ├── bestseller/      # 稳定正文语料
│   └── outline/         # 稳定梗概拆解语料
├── corpus_all/
│   ├── bestseller/      # tomato_all_single_chapter_fixed 全量正文镜像
│   └── outline/         # 复用 split_corpus_outlines.py 产出的全量梗概语料
├── corpus_100/
│   ├── bestseller/      # 当前重点正文语料
│   └── outline/         # 当前重点梗概库，按真实章节拆解
├── input/               # 当次待生成输入
├── output/
│   └── generated_novels/# 生成正文等结果
└── rag_db/              # 本地 Qdrant 数据，可重建
```

## 关键约定

- 小说生成输入放 `data/input/`。
- 小说生成结果放 `data/output/generated_novels/`。
- `corpus_100` 建库前由 `scripts/split_corpus_outlines.py` 按真实章节处理。
- `corpus_all` 由 `scripts/build_corpus_all.py` 从 `tomato_all_formatted_all/tomato_all_single_chapter_fixed/` 同步生成，再按需继续拆 outline。
- 线上完整建库从项目根目录运行 `bash rebuild_rag.sh`。
- `data/rag_db/` 是本地向量库运行数据，可重建，不应作为源代码依赖。
