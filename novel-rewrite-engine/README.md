# novel-rewrite-engine 短篇小说生成系统

根据拆解后的梗概，生成 10 章、8k～12k 字的短篇小说。

---

## 运行入口

```bash
# 生成小说（主入口）
python3.13 scripts/run_generation.py "data/input/xxx_拆解结果.txt"

# 重建 RAG 向量库
python3.13 scripts/rebuild_rag.py

# 查看当前 RAG 检索链路调试页
open http://127.0.0.1:5002/rag-debug

# 验证配置完整性
python3.13 scripts/validate_config.py

# 清理 __pycache__ 等临时文件
python3.13 scripts/clean_runtime_artifacts.py

# 审计当前链路与 legacy 归档
python3.13 scripts/audit_unused_code.py
```

旧评分、诊断、满意版本冻结和外部语料格式化脚本已经移动到 `legacy/scripts/`，只作为历史参考。

---

## 目录结构

```
novel-rewrite-engine/
│
├── scripts/                    # 对外入口层（日常从这里启动）
│   ├── run_generation.py       # 生成小说
│   ├── backend_generate.py     # 后端第三步生成桥
│   ├── rebuild_rag.py          # 重建向量库
│   ├── audit_unused_code.py    # 当前链路/legacy 审计
│   ├── validate_config.py      # 配置校验
│   └── clean_runtime_artifacts.py
│
├── generators/                 # 核心实现层
│   ├── generation_pipeline.py  # 主流程编排（梗概解析→逐章写作）
│   ├── runtime_adapter.py       # 运行时适配器（依赖注入桥接）
│   ├── novel_generator.py  # 兼容层（共享状态、配置、LLM、RAG 初始化）
│   ├── cli.py                  # CLI 解析，调 generation_pipeline.py
│   ├── format_control.py   # 格式后处理实现
│   ├── outline_schema.py    # 梗概结构解析（历史位置，被多处 import）
│   │
│   ├── core/                   # 基础设施（无业务逻辑）
│   │   ├── llm_client.py       # 火山引擎 ARK / OpenAI 兼容接口
│   │   ├── config_loader.py    # JSON 配置加载、点路径读取
│   │   ├── json_utils.py       # JSON 安全解析与修复
│   │   ├── text_utils.py       # 字符计数、硬截断
│   │   └── budgeting.py        # 章节字数分配、全局裁剪/补写
│   │
│   ├── planning/               # 规划层
│   │   ├── chapter_inputs.py   # 从梗概中读取当前章节字段
│   │   ├── scene_card.py       # 四轴场景卡（scene + beats）
│   │   ├── source_progress.py  # 原文/相似正文进度参考
│   │   └── outline_schema_config.py
│   │
│   ├── writing/                # 写作层
│   │   ├── chapter_writer.py   # 正文生成（RAG 注入 + few-shot + 场景卡约束）
│   │   ├── quality_checks.py   # 语言精度规则
│   │   ├── summary.py          # 章节连续性交接单
│   │   ├── postprocess.py      # 格式清洗（缩进/分段/标点/占位符）
│   │   └── README.md
│   │
│   ├── rag/                    # RAG 层
│   │   ├── build/                    # RAG 构建期
│   │   │   ├── build_chunk_rag.py     # 构建正文向量库（tomato_novels）
│   │   │   ├── build_outline_rag.py   # 构建梗概向量库（splitter_outlines）
│   │   │   ├── chunk_labeler.py       # chunk 路由标注
│   │   │   └── semantic_chunker.py    # 语义分块
│   │   ├── runtime/                  # RAG 运行时（召回/rerank/few-shot）
│   │       ├── retrieval_pipeline.py # 加权多路召回 + 格式化
│   │       ├── fewshot_builder.py    # few-shot 示例构建
│   │       ├── reranker.py           # 按情感/叙事功能/冲突重排
│   │       └── source_utils.py       # 来源名称归一化
│   │   ├── export/                   # RAG 导出
│   │   │   └── export_rag_db.py
│   │   └── workspace/                # Qdrant 工作区适配
│   │       └── vector_store.py
│   │
│   └── io/                     # IO 层
│       ├── input_reader.py     # 读取梗概文件
│       ├── output_writer.py    # 保存小说/蓝图/参考文件
│       └── trace_writer.py     # 写出 RAG trace 元数据
│
├── config/                     # 配置（改风格/流程先看这里）
│   ├── generator/              # 生成主配置与格式控制
│   │   ├── runtime.json
│   │   ├── prompts/
│   │   ├── examples/
│   │   ├── dictionaries/
│   │   ├── novel_config.json    # 迁移期兼容兜底
│   │   └── format_control.json
│   ├── taxonomy/               # 梗概/标签枚举与 hint
│   │   ├── outline_schema_taxonomy.json
│   │   ├── outline_schema_hints.json
│   │   └── chunk_tag_taxonomy.md
│   ├── rag/                    # RAG 建库、切块、标注配置
│   │   ├── rag_chunk_build.json
│   │   ├── rag_outline_build.json
│   │   ├── semantic_chunker.json
│   │   ├── chunk_labeler.json
│   │   ├── chunk_label_schema.json
│   │   └── chunk_label_prompt.md
│   └── secrets/                # 本地密钥与系统模板
│       ├── system_config.template.json
│       └── model_api_keys.json # ← 本地保留，不进 Git
│
├── data/
│   ├── corpus/                 # 固定参考语料库（给 RAG 建库用，不常动）
│   │   ├── bestseller/         # 爆款正文（tomato_novels 向量库来源）
│   │   └── outline/            # 爆款梗概拆解（splitter_outlines 向量库来源）
│   ├── input/                  # 当次待生成的梗概（来自上游第二步产出）
│   ├── output/                 # 生成结果（运行时产出，不进 Git）
│   │   ├── generated_novels/   # 生成小说正文
│   │   ├── rag_exports/        # RAG 导出（工作台数据）
│   │   └── chunk_label_cache/  # chunk 标注缓存
│   └── rag_db/                 # Qdrant 本地向量库（运行时，不进 Git）
│
├── scorer/
│   └── final_rule_scorer.py    # 规则评分器（18 项特征，输出百分位报告）
│
└── docs/
    ├── architecture/           # 系统设计文档
    ├── design_notes/           # 设计决策与方向分析
    └── operations/             # 运营记录（历史清单、EXPORT_MANIFEST 等）
```

---

## 生成流程

```
data/input/xxx_拆解结果.txt
        │
        ▼
  [1] 梗概解析              outline_schema.py
      全书信息 / 人物 / 章节卡
        │
        ▼
  [2] 梗概 RAG              rag/runtime/retrieval_pipeline.py
      找相似书源，作为后续正文片段召回的 source 约束
        │
        ▼
  [3] 逐章写作循环
      │
      ├─ 当前章节输入        planning/chapter_inputs.py
      │   只照搬梗概中的 stage / stage_label / plot / article_emotion / reader_emotion / pacing
      │
      ├─ 原文进度参考        planning/source_progress.py
      │   原文或相似正文的事件顺序与场景密度参考
      │
      ├─ 场景卡              planning/scene_card.py
      │   四轴 scene / scene 内 beats / 章尾钩子
      │
      ├─ 字数预算            core/budgeting.py
      │
      ├─ 正文生成            writing/chapter_writer.py
      │   RAG 多路召回（正文/对话/动作/情感/钩子）
      │   + few-shot 注入 + 场景卡约束
      │
      ├─ 格式清洗            writing/postprocess.py
      │
      ├─ 语言精度规则        writing/quality_checks.py
      │
      └─ 章节记忆            writing/summary.py（连续性交接单）
        │
        ▼
  [4] 保存与收尾             io/output_writer.py
        │
        ▼
  data/output/generated_novels/result/xxx_时间戳.txt
  data/output/generated_novels/（reference JSON + Markdown + trace）
```

---

## 模块层级与依赖关系

```
scripts/            ← 用户入口，不含业务逻辑
    └─► generators/cli.py
            └─► generators/generation_pipeline.py      ← 流程编排，只调 runtime_adapter
                    └─► generators/runtime_adapter.py   ← 依赖注入适配层
                            ├─► generators/novel_generator.py  ← 共享状态
                            │       （配置常量、LLM、RAG 集合初始化）
                            ├─► planning/   ← 纯函数，依赖由 facade 注入
                            ├─► writing/    ← 纯函数，依赖由 facade 注入
                            ├─► rag/runtime/← 纯函数，依赖由 facade 注入
                            ├─► io/         ← 纯函数，依赖由 facade 注入
                            └─► core/       ← 基础设施，无业务逻辑
```

**关键设计点**：`planning/`、`writing/`、`rag/runtime/`、`io/` 都是接受依赖注入的纯函数模块，不直接持有任何全局状态。`runtime_adapter.py` 负责从 `novel_generator.py` 取出共享状态（LLM 客户端、配置读取函数、RAG 集合等）并注入进去。这样新模块可独立测试，legacy 层可逐步替换。

---

## 配置速查

改以下内容**只需动配置文件**，不用改 Python：

| 想改的内容 | 配置文件 | 字段 |
|------------|----------|------|
| 生成字数范围 | `config/generator/runtime.json` | `word_count.total_*` |
| 模型/温度 | `config/generator/runtime.json` | `llm_settings.*` |
| 各步骤 Prompt | `config/generator/prompts/*.md` | `## system` / `## user` / `## blocks.*` |
| RAG 召回权重 | `config/generator/runtime.json` | `rag_settings.*` |
| 质检触发阈值 | `config/generator/dictionaries/text_quality.json` | `text_quality_control.*` |
| 段落格式规则 | `config/generator/format_control.json` | 各格式字段 |
| 数据/输出路径 | `config/generator/runtime.json` | `paths.*` |

---

## RAG 向量库

| 集合名 | 来源 | 用途 |
|--------|------|------|
| `splitter_outlines` | `data/corpus/outline/` | 梗概相似度检索，找 few-shot 导语来源 |
| `tomato_novels` | `data/corpus/bestseller/` | 正文多路召回（对话/动作/情感/钩子等） |

首次使用需构建向量库：

```bash
python3.13 scripts/rebuild_rag.py
```

---

## 维护原则

- `config/secrets/model_api_keys.json` 只保留在本地，不进 Git。
- `data/rag_db/`、`data/output/rag_exports/`、`data/output/chunk_label_cache/` 不作为源码维护。
- 改风格 → 改 `config/`；改流程 → 改 `generators/generation_pipeline.py`；改某步骤逻辑 → 改对应模块。
- 新增能力优先放入对应模块目录（`planning/` / `writing/` / `rag/`），避免继续扩大 `novel_generator.py`。
- `data/input/` 是与上游流程的交接目录，放当次待处理的梗概文件。
