# RAG 检索增强生成 —— 完整技术文档

> 适用于文辞AI (wenciai_v3) `novel-rewrite-engine`，基于 Qdrant 混合向量检索 + 8 路渐进查询 + 多维度重排序。

---

## 一、总览：一次 RAG 检索的完整数据流

```
Query 文本 (如 "梗概:现实世界\n题材:都市\n主角:林辰宇\n...")
    │
    ▼
┌─ PHASE 1: 向量化 ──────────────────────────────────────────┐
│  Dense (稠密): SentenceTransformer → 384维 L2归一化向量      │
│  Sparse (稀疏): 中文分词 + bigram/trigram → MD5哈希 → TF-IDF │
└────────────────────────────────────────────────────────────┘
    │
    ▼
┌─ PHASE 2: Qdrant 混合检索 ─────────────────────────────────┐
│  Prefetch A: Dense Cosine 搜索 (语义相似)                    │
│  Prefetch B: Sparse Lexical 搜索 (关键词命中)                │
│  Fusion: RRF (Reciprocal Rank Fusion) 合并排序               │
│  返回: Top-32 候选 + 元数据过滤 (record_type/snippet_type等) │
└────────────────────────────────────────────────────────────┘
    │
    ▼
┌─ PHASE 3: 渐进式多级检索 ──────────────────────────────────┐
│  Stage 1: strict_phase_function (全约束，最精确)              │
│  Stage 2: phase_only (放宽 scene_function)                   │
│  Stage 3: function_only (放宽 story_phase)                   │
│  Stage 4: role_only (仅 content_role)                       │
│  Stage 5: level_only (仅 chunk_level，最宽松)                │
│  每级: 召回 → 质量过滤 → 重排序 → 来源限制 → 去重             │
│  满足 4 条即停止，不再放宽                                    │
└────────────────────────────────────────────────────────────┘
    │
    ▼
┌─ PHASE 4: 多维度重排序 (Reranker) ─────────────────────────┐
│  final = sim×0.60 + overlap×0.12 + bonus×0.28               │
│  bonus = route_bonus×0.42 + detail_bonus×0.58               │
│  detail_bonus: 30+ 条标签匹配规则 (phase/function/emotion等) │
└────────────────────────────────────────────────────────────┘
    │
    ▼
┌─ PHASE 5: 上下文拼接 ──────────────────────────────────────┐
│  8 路标签按优先级排序 → 去重 → 截断 ≤2500字 → 注入 Prompt     │
│  {rag_context} 占位符替换 → LLM 生成章节正文                  │
└────────────────────────────────────────────────────────────┘
```

---

## 二、Phase 1: Query 文本向量化

**文件**: `generators/rag/workspace/vector_store.py`

### 2.1 Dense 向量（稠密语义向量）

```python
# generators/rag/workspace/vector_store.py
dense_vector = embedder([query_text])[0]
```

- **模型**: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
- **维度**: 384
- **归一化**: `normalize_embeddings=True`，使 Cosine 距离等价于点积
- **用途**: 捕获查询文本的整体语义意图

### 2.2 Sparse 向量（稀疏关键词向量）

```python
# generators/rag/workspace/vector_store.py
def build_sparse_vector(text: str, max_features: int = 160):
    tokens = _tokenize_sparse(text)  # 中文分词 + bigram/trigram
    for token in tokens:
        idx = md5(token) % 2_000_000    # 哈希到 200万 空间
        freq[idx] += 1.0
    # 取 Top-160，值 = 1.0 + log(freq)
```

分词策略 (`_tokenize_sparse`, line 38-55):
1. 提取英文单词和 CJK 字符
2. 对紧凑文本生成字级 **bigram + trigram**（如 "女主反击" → `["女主", "主反", "反击", "女主反", "主反击"]`）
3. 每个 token 用 MD5 哈希到整数索引（模 2,000,000）
4. 统计 TF 频率 → `1.0 + log(freq)` 作为权重，取 Top-160

**用途**: 捕获精确关键词命中。比如查询中有 "加密狗""违约金"，稀疏向量能直接匹配到库中包含这些词的 chunk。

---

## 三、Phase 2: Qdrant 混合检索

**文件**: `generators/rag/workspace/vector_store.py`, `_hybrid_search()`

### 3.1 RRF (Reciprocal Rank Fusion)

```python
# generators/rag/workspace/vector_store.py
response = client.query_points(
    collection_name=self.collection_name,
    prefetch=[
        Prefetch(query=dense_vector,  using="dense",  filter=..., limit=max(n*3, 16)),
        Prefetch(query=sparse_vector, using="lexical", filter=..., limit=max(n*3, 16)),
    ],
    query=FusionQuery(fusion=Fusion.RRF),
    limit=n_results,
)
```

两路并行预取：
- **Dense 路**: Cosine 相似度，取 `max(n*3, 16)` = 96 个候选
- **Sparse 路**: 稀疏向量匹配，取 96 个候选

**RRF 融合公式**（近似）:
```
RRF_score(d) = Σ 1/(k + rank_i(d))
```
其中 k=60（Qdrant 默认），rank_i 是文档在第 i 路检索中的排名。两路都排前面的文档得分更高。

### 3.2 元数据过滤 (where filter)

检索时同时应用 Qdrant `Filter`，约束条件包括：

| 过滤字段 | 示例值 | 用途 |
|----------|--------|------|
| `record_type` | `body_chunk` / `style_snippet` | 区分正文块和样式片段 |
| `snippet_type` | `dialogue` / `action` / `emotion` / `setting` / `hook` | 样式片段子类型 |
| `chunk_level` | `L1` / `L2` / `snippet` | 块级别 |
| `content_role` | `chapter_scene` / `paywall_candidate` / `intro` | 内容角色 |
| `story_phase_tag` | `pressure_build` / `public_reversal` | 故事阶段 |
| `scene_function_tag` | `counterattack_execute` / `evidence_drop` | 场景功能 |

### 3.3 返回结果解析

```python
# generators/rag/workspace/vector_store.py
{
    "documents":  [[doc1, doc2, ...]],   # 文档文本
    "metadatas":  [[{...}, {...}, ...]], # 元数据 (60+ 字段)
    "distances":  [[d1, d2, ...]],       # 距离 = max(0, 1-score)
    "scores":     [[s1, s2, ...]],       # RRF 融合分数
}
```

每条结果携带 **60+ 元数据字段**，包括 `story_phase_tag`、`scene_function_tag`、`semantic_focus_tags_text`、`emotion_tag_text`、`source`、`chapter_no` 等。

---

## 四、Phase 3: 渐进式多级检索

**文件**: `generators/rag/runtime/retrieval_pipeline.py`, `run_queries()` (line 622)

### 4.1 8 路查询文本构建

每一路查询从共享 `base` 开始，追加标签特定的字段：

```python
base = [
    f"梗概:{outline[:500]}",
    f"题材:{blueprint.genre}",
    f"主角:{blueprint.protagonist}",
]
```

| # | 标签 | record_type 过滤 | 特有字段 |
|---|------|-----------------|----------|
| 1 | 对话参考片段 | `style_snippet` / `dialogue` | 对话触发器、冲突语气词 |
| 2 | 动作描写参考片段 | `style_snippet` / `action` | 动作模式、身体反应标签、节奏 |
| 3 | 叙事推进参考片段 | `body_chunk` | 冲突类型、关键事件、上章摘要 |
| 4 | 情绪参考片段 | `style_snippet` / `emotion` | 文章情绪、读者情绪、情绪引擎 |
| 5 | 环境承压参考片段 | `style_snippet` / `setting` | 场景开头、节奏标签 |
| 6 | 冲突/反击参考片段 | `body_chunk` | 冲突类型、证据列表 |
| 7 | 章尾钩子参考片段 | `style_snippet` / `hook` | 上章悬念、卡点要求 |
| 8 | 付费卡点参考片段 | `body_chunk` (仅第4章) | paywall_candidate 角色标记 |

### 4.2 5 级渐进策略

```python
# retrieval_pipeline.py:288-309
Stage 1: strict_phase_function  → levels + roles + story_phase + scene_function
Stage 2: phase_only             → levels + roles + story_phase (去掉scene_function)
Stage 3: function_only          → levels + roles + scene_function (去掉story_phase)
Stage 4: role_only              → levels + roles (去掉所有标签过滤)
Stage 5: level_only             → levels (仅块级别，最宽松)
```

每一级：
1. **查询 Qdrant**: `col.query(query_texts=[q], n_results=32, where=filter)`
2. **质量过滤**: `style_route_candidate_ok()` —— 验证候选片段的基本质量
3. **重排序**: `rerank_chunk_candidates()` —— 计算综合分数
4. **来源限制 + 去重**: 每来源最多 `max_per_source_per_label`(默认2)条
5. **达标即停**: 收集到 ≥4 条后，跳过后续更宽松的级别

### 4.3 Fallback 机制

如果 5 级都为零，从 fallback 池中取 Rerank 分数最高的 1 条强制纳入。

---

## 五、Phase 4: 多维度重排序 (Reranker)

**文件**: `generators/rag/runtime/reranker.py`

### 5.1 评分公式

```python
final_score = base_sim × 0.60 + overlap × 0.12 + bonus_score × 0.28

bonus_score = route_bonus × 0.42 + detail_bonus × 0.58
```

### 5.2 三项分数详解

#### base_sim (基础相似度, 权重 60%)
从 Qdrant RRF 融合分数提取。若缺失，回退为 `1/(1+distance)`。

#### overlap (关键词重叠, 权重 12%)
```python
ngram_overlap_score(rerank_text, candidate_anchor_text)
```
- `rerank_text`: 本章剧情 + 拍点列表（不用于检索，仅用于重排序）
- `candidate_anchor_text`: 候选片段的 24+ 元数据字段拼接
- 计算字符 bigram/trigram 的 Jaccard 重叠度

#### route_bonus (路由匹配, 权重 42%×28%=11.8%)
| 匹配项 | 加分 |
|--------|------|
| snippet_type 与查询标签一致 | +0.24~0.26 |
| chunk_level = L1 或 snippet | +0.04 |
| record_type = style_snippet (样式查询) | +0.06 |
| content_role = paywall_candidate (付费查询) | +0.20 |
| body_chunk 用于样式查询 | **-0.08** (惩罚) |

#### detail_bonus (标签匹配, 权重 58%×28%=16.2%)
30+ 条条件规则，最重要的：

| 匹配项 | 加分 |
|--------|------|
| `scene_function_tag` 命中 | **+0.18** |
| `story_phase_tag` 命中 | **+0.16** |
| `narrative_function` 命中 | +0.14 |
| `semantic_tag` (legacy) 命中 | +0.12 |
| `emotion_tags` 重叠 | +0.10 |
| `reader_effect_tags` 重叠 | +0.08 |
| `body_reaction_tags` 命中 (动作查询) | +0.18 |
| `action_pattern` 命中 (动作查询) | +0.20 |
| `hook_suspend` 命中 (钩子查询) | +0.14 |
| source_prior (来源书加分) | +0.02~0.13 |

---

## 六、Phase 5: 上下文拼接与 Prompt 注入

**文件**: `generators/writing/chapter_writer.py`

### 6.1 最终上下文组装

```python
# retrieval_pipeline.py:783-801
label_order = [
    "对话参考片段", "动作描写参考片段", "情绪参考片段",
    "环境承压参考片段", "章尾钩子参考片段", "冲突/反击参考片段",
    "叙事推进参考片段", "付费卡点参考片段",
]
# 按优先级拼接，全域去重，总字数 ≤ 2500
```

最终输出格式：
```
[对话参考片段]
"你凭什么这么做。"
我盯着他，后槽牙都咬紧了。

[动作描写参考片段]
他一拳砸在桌上，杯子跳了起来。
...
```

### 6.2 Prompt 注入

```python
# chapter_writer.py
rag_context = get_rag_bundle(outline, blueprint, ch, scene_card, prev_summary, ...)
prompt = template.replace("{rag_context}", rag_context)
```

最终发给 LLM 的 User Prompt 结构：
```
[梗概] {outline}
[蓝图] {blueprint}
[本章信息] 剧情/情绪/章节功能/场景卡...
[上章摘要] {prev_summary}
[参考片段] {rag_context}          ← RAG 检索结果
[导语 Few-Shot] {fewshot_examples} ← 爆款书开头示例
[写作规则] {style_rules}
[格式规则] {format_rules}
[硬性要求] 10条必须遵守的规则
[硬性禁令] 11条禁止事项
[字数要求] 约{ budget }字
直接输出正文：
```

---

## 七、两阶段 RAG 架构

本系统使用 **两阶段** RAG：

### 阶段 1: 梗概 RAG（生成前执行一次）
- **集合**: `splitter_outlines` (341 条，来自 22 本爆款书)
- **目的**: 找到与用户大纲最相似的 Top-4 爆款书
- **查询**: 3 路加权（outline_book 0.42 + chapter_card 0.40 + character_profile 0.18）
- **输出**: `sources` 列表 → 用于正文 RAG 的来源加偏和 few-shot 示例

### 阶段 2: 正文 RAG（每章执行一次）
- **集合**: `tomato_novels` (4138 条，正文块 + 样式片段)
- **目的**: 检索风格参考片段注入 Prompt
- **查询**: 8 路并行 + 5 级渐进 + Rerank
- **输出**: ≤2500 字的 RAG 上下文

---

## 八、关键配置

| 参数 | 默认值 | 位置 | 说明 |
|------|--------|------|------|
| `embed_model` | paraphrase-multilingual-MiniLM-L12-v2 | novel_config.json | 嵌入模型，384维 |
| `max_query_chars` | 1200 | novel_config.json | 查询文本最大字数 |
| `max_total_chars` | 2500 | novel_config.json | RAG 上下文总字数上限 |
| `per_query_top_k` | 4 | novel_config.json | 每路最终取几条 |
| `query_fetch_multiplier` | 8 | novel_config.json | 原始召回倍数 |
| `max_per_source` | 3 | novel_config.json | 单来源书最多贡献几条 |
| `max_per_source_per_label` | 2 | novel_config.json | 单来源书每路最多贡献几条 |
| `collection_name` | tomato_novels | novel_config.json | 正文向量库集合名 |
| `outline_rag.collection_name` | splitter_outlines | novel_config.json | 梗概向量库集合名 |

---

## 九、文件索引

| 文件 | 职责 |
|------|------|
| `generators/rag/workspace/vector_store.py` | Qdrant 适配器：稠密+稀疏+RRF 混合检索、嵌入器初始化 |
| `generators/rag/runtime/retrieval_pipeline.py` | 查询构建、渐进检索、结果聚合、上下文组装 |
| `generators/rag/runtime/reranker.py` | 30+ 条规则重排序、综合评分 |
| `generators/rag/runtime/fewshot_builder.py` | Few-shot 示例构建 |
| `generators/rag/runtime/source_utils.py` | 来源别名、来源限制 |
| `generators/rag/build_chunk_rag.py` | 正文向量库构建（切块→标注→样式片段→写入） |
| `generators/rag/build_outline_rag.py` | 梗概向量库构建 |
| `generators/rag/chunk_labeler.py` | LLM 标注 + 规则 Gate |
| `generators/rag/semantic_chunker.py` | 语义分块 |
| `generators/novel_generator.py` | RAG 初始化、get_rag_bundle()、配置加载 |
| `generators/writing/chapter_writer.py` | Prompt 模板替换、`{rag_context}` 注入 |
| `config/novel_config.json` | RAG 参数配置（rag_settings + outline_rag） |
