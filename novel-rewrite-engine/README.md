# novel-rewrite-engine

更新日期：2026-06-01

`novel-rewrite-engine` 是文辞AI第三步 AI重写和第四步导语优化的核心引擎。它接收上游拆解/改编后的框架，结合章节规划、原文进度、RAG 参考和章节记忆，生成 10 章短篇正文；导语能力位于 `novel_introduction/`。

## 入口命令

```bash
# 本地生成正文
python3 scripts/run_generation.py data/input/xxx_拆解结果.txt

# 后端第三步桥接入口：由 backend/services/rewrite_engine 调用
python3 scripts/backend_generate.py

# 重建引擎内部 RAG
python3 scripts/rebuild_rag.py

# 按真实章节拆 corpus_100 的梗概库输入
python3 scripts/split_corpus_outlines.py

# 启动 Qdrant Server
bash scripts/start_qdrant_server.sh

# 校验配置
python3 scripts/validate_config.py

# 清理 __pycache__ 等运行垃圾
python3 scripts/clean_runtime_artifacts.py
```

线上完整 RAG 重建优先从项目根目录运行：

```bash
cd /www/wwwroot/wenciai_v3
bash rebuild_rag.sh
```

## 目录结构

```text
novel-rewrite-engine/
├── scripts/                    # 对外命令入口
│   ├── run_generation.py
│   ├── backend_generate.py
│   ├── rebuild_rag.py
│   ├── split_corpus_outlines.py
│   ├── start_qdrant_server.sh
│   ├── validate_config.py
│   ├── clean_runtime_artifacts.py
│   └── audit_unused_code.py
├── generators/                 # 核心生成实现
│   ├── generation_pipeline.py
│   ├── runtime_adapter.py
│   ├── novel_generator.py
│   ├── cli.py
│   ├── format_control.py
│   ├── outline_schema.py
│   ├── core/
│   ├── planning/
│   ├── writing/
│   ├── io/
│   └── rag/
│       ├── build/
│       ├── runtime/
│       ├── export/
│       └── workspace/
├── config/                     # 生成、RAG、taxonomy、密钥模板
├── data/                       # 输入、语料、RAG DB、生成输出
├── outputs/                    # RAG 导出、trace、分析报告等运行产物
├── novel_introduction/         # 正文生成导语
├── scorer/
├── docs/
└── legacy/
```

## 生成流程

```text
上游最终框架 / 拆解结果
    │
    ▼
读取输入与结构化章节
    │
    ▼
梗概/RAG 相似源约束
    │
    ▼
逐章循环
    ├── 章节输入
    ├── 原文进度参考
    ├── 场景卡
    ├── RAG 多路召回
    ├── few-shot 注入
    ├── 正文生成
    ├── 格式清洗
    └── 章节记忆
    │
    ▼
保存正文、trace、reference、运行产物
```

## RAG 结构

```text
generators/rag/
├── build/       # build_chunk_rag / build_outline_rag / chunk_labeler / semantic_chunker
├── runtime/     # retrieval_pipeline / reranker / fewshot_builder / source_utils
├── export/      # export_rag_db
└── workspace/   # vector_store，Qdrant 适配
```

当前线上建议使用 Qdrant Server：

```text
QDRANT_URL=http://127.0.0.1:6333
RAG_EMBED_MODEL=/www/data/models/sbert-local
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
```

主要集合：

- `tomato_novels`：正文和风格参考片段。
- `splitter_outlines`：梗概、人物、章节卡参考。

## 导语生成

导语能力仍在：

```text
novel_introduction/generate_intro.py
```

它使用正文、偏好指南、few-shot 示例和本地导语素材，输出分析、候选、复核和最终导语到 `novel_introduction/outputs/`。

## 运行产物

以下目录是运行产物或可重建数据，不应当被当成稳定源代码：

- `data/output/`
- `data/rag_db/`
- `outputs/rag_exports/`
- `outputs/rag_traces/`
- `outputs/chunk_label_cache/`
- `outputs/phase3/`

## 相关文档

- `docs/architecture/当前项目目录总览.md`
- `docs/operations/脚本功能与生成阶段说明.md`
- `../docs/RAG检索增强生成技术文档.md`
- `../docs/第三步小说改编逻辑说明.md`
