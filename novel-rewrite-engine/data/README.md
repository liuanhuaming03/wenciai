# 数据目录说明

`data/` 是当前生成器的数据和运行产物根目录。现在的口径是：语料、输入、输出、向量库都放在这里；外部下载库先在桌面原目录处理，不直接混入主链路。

## 当前结构

```text
data/
  corpus/        稳定 RAG 语料库，包含正文和梗概拆解
  corpus_100/    小规模稳定爆款基线库
  bestsellers/   待清洗的大规模爆款库，暂不直接进入生产 RAG
  input/         当次待生成的梗概输入
  output/        生成正文、蓝图、reference、评分和分析报告
  rag_db/        本地 Qdrant 向量库，可重建，不进 Git
```

## 关键约定

- 小说生成输入放 `data/input/`。
- 小说生成结果放 `data/output/generated_novels/`。
- 蓝图和章节计划放 `data/output/chapter_blueprints/`。
- 爆款基线、生成诊断和评分报告放 `data/output/analysis/`、`data/output/scorer_reports/`。
- `data/bestsellers/` 先做分析、清洗和分类，不直接接入当前 RAG。
