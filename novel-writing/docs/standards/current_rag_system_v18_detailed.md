# 当前 `system` 小说生成器 RAG 系统详解（v18）

日期：2026-04-13  
对应主生成器：`system/generators/novel_generator_v18.py`  
对应配置：`system/config/novel_config_v18.json`

---

## 1. 文档目标

这份文档不是泛泛介绍“什么是 RAG”，而是专门解释当前 `system` 目录里小说生成器的 **真实 RAG 实现结构**。

重点回答 5 个问题：

1. 当前 RAG 系统到底由哪些库、哪些脚本组成
2. 数据是怎么从“原文小说”一步步变成“生成时可检索素材”的
3. 生成时的双层检索到底怎么串起来
4. 检索结果是怎么进入 Prompt 的
5. 当前实现有哪些优点、限制和潜在风险

---

## 2. 一句话总结

当前 v18 的 RAG 不是单层“全文检索 + 片段喂给模型”，而是一个 **双层 RAG**：

1. 先用输入梗概检索“最像的故事梗概”
2. 再用这些候选故事的 `source` 去约束原文片段检索范围
3. 最后按片段风格标签分组，把片段和“从片段统计出的写作约束器”一起注入逐章生成 Prompt

可以把它理解成：

`输入梗概 -> 梗概向量库筛故事 -> 原文向量库筛片段 -> 约束提炼 -> Prompt -> 逐章生成`

---

## 3. 系统在代码中的位置

当前 RAG 相关实现主要分布在 4 个核心文件里：

1. [novel_generator_v18.py](/Users/xiaoruan/Desktop/4.10%20小软/system/generators/novel_generator_v18.py)
2. [build_outline_rag_db_v18.py](/Users/xiaoruan/Desktop/4.10%20小软/system/generators/build_outline_rag_db_v18.py)
3. [build_rag_db_v18.py](/Users/xiaoruan/Desktop/4.10%20小软/system/generators/build_rag_db_v18.py)
4. [novel_config_v18.json](/Users/xiaoruan/Desktop/4.10%20小软/system/config/novel_config_v18.json)

补充参考文档：

1. [rag_pipeline_v18.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/generator_notes/rag_pipeline_v18.md)
2. [novel_generator_system_v18_overview.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/generator_notes/novel_generator_system_v18_overview.md)

---

## 4. RAG 系统的整体结构

### 4.1 分层结构

当前 RAG 实际上有两层数据库：

1. **梗概向量库**
   用来回答“和当前输入最像的是哪几篇故事”
2. **原文片段向量库**
   用来回答“这些相似故事里，哪些文本片段最值得拿来做风格参考”

这两层分工非常明确：

- 梗概库负责“选方向”
- 原文片段库负责“给风格”

如果少了第一层，第二层就会退化成全库无差别捞片段，容易把风格捞歪。  
如果少了第二层，第一层只能告诉模型“像哪本书”，但给不了真正的语言和节奏约束。

### 4.2 运行时结构图

```text
输入梗概
  ↓
extract_blueprint() 提炼蓝图
  ↓
get_top_sources_from_outline()
  ↓
梗概向量库 splitter_outlines
  ↓
返回 Top-N source 文件名
  ↓
generate_chapter() -> get_rag_bundle()
  ↓
原文片段向量库 tomato_novels
  ↓
按 style_tag + source 过滤做五路检索
  ↓
rag_context + rag_constraints
  ↓
写入 generate_prompt
  ↓
LLM 逐章生成
```

---

## 5. 数据层：RAG 依赖什么数据

### 5.1 原文小说库

当前原文片段库的数据源来自原始现代言情小说文本。

在代码里，`build_rag_db_v18.py` 默认使用：

`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels`

它的作用只有一个：**提供真实的人类写作片段**。

这些原文并不会直接整本喂给生成器，而是先被清洗、切块、向量化，变成“可检索片段库”。

### 5.2 梗概库

梗概库的数据源是通过 splitter 生成的最终梗概文件，而不是完整 `_拆解结果.txt`。

`build_outline_rag_db_v18.py` 明确做了两件事：

1. 只收 `.txt`
2. 排除所有 `_拆解结果.txt`

这很重要，因为完整拆解结果包含大量结构说明、人物小传、大纲字段，会污染“梗概相似度检索”。

所以梗概库入库的其实是“精炼版故事梗概”，它更适合做语义召回。

### 5.3 两层数据之间的连接键

两层库真正能串起来，靠的是 metadata 里的 `source` 字段。

梗概库中每条记录都有：

```json
{
  "source": "xxx.txt",
  "title": "...",
  "outline_type": "splitter",
  "splitter_result_file": "xxx_拆解结果.txt"
}
```

原文片段库中每条 chunk 也都有：

```json
{
  "source": "xxx.txt",
  "title": "...",
  "chunk_id": 123,
  "char_len": 240,
  "style_tag": "dialogue"
}
```

因此第一层梗概检索拿到的 `source`，就能直接变成第二层片段检索的过滤条件。

---

## 6. 建库层：两个向量库是怎么建出来的

## 6.1 梗概向量库构建：`build_outline_rag_db_v18.py`

### 6.1.1 目标

把 splitter 最终梗概做成一个小而准的向量库，用来找“相似故事”。

### 6.1.2 默认参数

代码里关键参数如下：

- 输入目录：`OUTLINE_DIR`
- 默认 DB 路径：`system/data/rag_db/modern_romantic_outlines`
- collection 名：`splitter_outlines`
- 嵌入模型：`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
- `RESET_COLLECTION = True`

这意味着每次重建时会删掉旧 collection，再重新入库。

### 6.1.3 入库逻辑

脚本的流程很直接：

1. 初始化 Chroma PersistentClient
2. 加载句向量模型
3. 删除旧 collection
4. 遍历输入目录中的梗概文件
5. 过滤掉 `_拆解结果.txt`
6. 读取文件全文作为 document
7. 写入 metadata 和 ids
8. 批量 add 到 collection

### 6.1.4 这层库的特点

它是一个 **文档级库**，不是 chunk 级库。

也就是说：

- 一篇梗概 = 一条向量记录
- 检索返回的是“哪几篇故事最像”
- 不是返回某个局部段落

这是它和原文片段库最本质的区别。

---

## 6.2 原文片段向量库构建：`build_rag_db_v18.py`

### 6.2.1 目标

把原文小说切成适合模仿“节奏、对话、动作、情绪”的片段库。

### 6.2.2 默认参数

脚本里当前主要参数是：

- `DB_DIR = system/data/rag_db/modern_romantic_novel`
- `COLLECTION_NAME = tomato_novels`
- `CHUNK_MIN = 180`
- `CHUNK_MAX = 260`
- `CHUNK_OVERLAP = 50`
- `MIN_PARA_LEN = 80`
- `RESET_COLLECTION = True`

这些参数决定了 chunk 的粒度很偏“节奏型参考片段”，而不是长上下文知识块。

### 6.2.3 入库前清洗

`_clean_text()` 会先按行去掉噪声文本，包括：

- 章节标题
- 作者有话说
- 读者互动
- 本章完
- 感谢收藏/打赏/推荐
- 平台规则/审核提示

这一步的意义很大，因为生成器一旦学到这些平台模板，很容易把“作者口播腔”带进正文。

### 6.2.4 段落保留

`_paragraphs()` 会按空行切段，只保留长度大于 `MIN_PARA_LEN=80` 的段落。

这表示：

- 太短的段落不会进入库
- 纯碎片、纯单句反应段会被削弱
- 入库片段更偏向“有完整语言纹理”的正文段

### 6.2.5 chunk 切分

`_slice_with_overlap()` 的策略是：

1. 滑窗长度 `180-260`
2. 尽量在句号、问号、叹号、分号、省略号处切断
3. 保留 `50` 字 overlap

目的不是还原原文结构，而是得到“既足够短，又能保持句群节奏”的参考块。

### 6.2.6 风格标签 `style_tag`

这是当前 v18 RAG 的一个关键增强。

`_tag_style()` 会给每个 chunk 打一个粗标签：

- `dialogue`
- `action`
- `emotion`
- `mixed`

判定逻辑很简单：

- 对话符号占比高：`dialogue`
- 动作动词命中较多：`action`
- 情绪词命中较多：`emotion`
- 否则：`mixed`

这套标注不是高精度语义分类，而是为运行时检索提供一个足够便宜的过滤器。

它的作用不是“理解文本”，而是把片段分层，方便生成器按用途取料。

### 6.2.7 metadata 设计

每个 chunk 会记录：

- `source`
- `title`
- `chunk_id`
- `char_len`
- `style_tag`

其中最重要的是：

- `source`：给双层检索做源小说过滤
- `style_tag`：给五路查询做风格过滤

---

## 7. 运行时检索层：生成器怎么真正用 RAG

## 7.1 开关与配置

`novel_generator_v18.py` 通过配置里的两段开关控制是否启用双层 RAG：

### `rag_settings`

控制原文片段库：

- `enabled`
- `db_dir`
- `collection_name`
- `per_query_top_k`
- `max_per_source`
- `max_query_chars`
- `max_chunk_chars`
- `max_total_chars`
- `constraints_enabled`
- `constraint_sample_chars`

### `outline_rag`

控制梗概库：

- `enabled`
- `db_dir`
- `collection_name`
- `top_n_sources`
- `max_query_chars`

只要这两个都开着，生成器就是完整双层 RAG；  
如果关掉其中之一，就会退化成部分或完全无 RAG。

---

## 7.2 collection 初始化

运行时有两个懒加载函数：

- `_get_outline_collection()`
- `_get_rag_collection()`

它们都用了 `@lru_cache(maxsize=1)`，这表示：

- 一个进程内只初始化一次 collection
- 后续章节生成不会反复打开数据库
- 这可以减少连接和模型初始化开销

### 7.2.1 梗概库嵌入函数

梗概库使用：

- `embedding_functions.DefaultEmbeddingFunction()`

### 7.2.2 原文片段库嵌入函数

原文库使用：

- `SentenceTransformerEmbeddingFunction`
- 模型名默认是 `paraphrase-multilingual-MiniLM-L12-v2`

这意味着两层库当前的 embedding 方案并不完全一致。

这是一个值得注意的实现细节：

- 梗概库更像“快速可用”
- 原文片段库更强调与建库阶段一致

如果未来要进一步稳定召回质量，可以考虑把两层 embedding 统一。

---

## 7.3 第一层检索：输入梗概 -> 相似 source

对应函数：

- `build_outline_query()`
- `get_top_sources_from_outline()`

### 7.3.1 查询文本怎么构造

`build_outline_query()` 不是直接拿整篇梗概去查，而是拼成一个更有结构的 query：

- 梗概正文前 800 字
- 蓝图中的 `genre`
- `protagonist`
- `core_conflict`

也就是说，梗概检索不是只看故事摘要，而是把“题材、主角、核心冲突”也加入查询语义。

### 7.3.2 返回结果是什么

`get_top_sources_from_outline()` 最后只返回一个列表：

```python
["001_xxx.txt", "098_xxx.txt", ...]
```

也就是 source 文件名列表。

这层不返回具体片段，不返回 title 文本，也不返回分数给生成器消费。  
它唯一的职责就是：**圈定原文检索范围**。

---

## 7.4 第二层检索：章节级五路查询

对应函数：

- `build_rag_queries()`
- `get_rag_bundle()`

这是当前系统最核心的运行时 RAG 逻辑。

### 7.4.1 为什么不是“一条 query”

当前系统没有把“本章需要的风格”压成一条 query，而是拆成多路：

- 对话
- 动作/叙事
- 情绪
- 冲突/反击
- 第 4 章额外的付费卡点

这么做的原因很现实：

- 一条 query 容易让召回出来的片段风格混杂
- 模型最后拿到的参考材料会“平均化”
- 生成文本更容易变平

所以 v18 选择按用途拆开查，然后再分组拼回 Prompt。

### 7.4.2 五路查询的内容

`get_rag_bundle()` 会构造这些 query：

1. `dia_q`
   目标：高冲突短句对话
2. `plot_q`
   目标：动作/叙事推进
3. `emo_q`
   目标：压迫感、紧张、爽感、甜感句式
4. `conflict_q`
   目标：证据反杀、当众揭穿、翻盘、反击
5. `paywall_q`
   目标：付费卡点、悬念截断、章末反转
   只在第 4 章启用

这些 query 都会混合以下上下文：

- 输入梗概前 300 字
- 蓝图里的题材、主角、核心冲突、情绪引擎
- 本章剧情
- 场景卡 opening
- 上章摘要

这说明当前 RAG 检索不是“全书级静态检索”，而是 **章节级动态检索**。

每一章的检索 query 都会随着章节剧情推进而变化。

---

## 7.5 第二层检索的过滤方式

`get_rag_bundle()` 的查询不是裸查，而是两个条件同时作用：

### 7.5.1 `style_tag` 过滤

每条 query 都带不同的 `where_filter`：

- 对话 query -> `style_tag = dialogue`
- 动作 query -> `style_tag in [action, mixed]`
- 情绪 query -> `style_tag in [emotion, mixed]`
- 冲突 query -> `style_tag in [conflict, mixed]`
- 付费 query -> `style_tag = paywall`

需要注意一点：

当前 `build_rag_db_v18.py` 实际只会写出：

- `dialogue`
- `action`
- `emotion`
- `mixed`

它**并不会产出** `conflict` 或 `paywall` 标签。

这意味着：

- `conflict` / `paywall` 这两路查询在当前库里大概率会触发降级
- 最终会退回成“无 style_tag 过滤的普通查询”

这是当前实现里非常关键的一个现实情况：

**代码已经为更细的标签结构留好了接口，但建库脚本还没有真正把这些标签生产出来。**

### 7.5.2 `source` 过滤

`_merge_where(where_filter, sources)` 会把第一层梗概检索出来的 Top-N `source` 合并进第二层 where 条件。

也就是说，第二层原文片段检索不是在全库里找，而是：

**只在第一层判定为“相似故事”的那几本书里继续找片段。**

这正是双层 RAG 能比单层更稳的原因。

---

## 7.6 去重与配额控制

`get_rag_bundle()` 里还有三个很重要的保护机制：

### 7.6.1 文本去重

`seen_text` 用来避免完全重复片段进入 prompt。

### 7.6.2 每 source 限制

`max_per_source`

默认配置是 `3`，意思是：

- 同一本小说最多提供 3 段参考
- 避免 prompt 被某一本小说统治

### 7.6.3 总长度限制

最终上下文还会受到：

- `max_chunk_chars`
- `max_total_chars`

约束。

默认值：

- 每段最多 `260` 字
- 全部参考片段总计最多 `1200` 字

这三个限制组合起来，目的是控制两件事：

1. 降低照抄风险
2. 防止 Prompt 被 RAG 挤爆

---

## 8. 约束提炼层：RAG 不只是给片段，还会给“写作约束器”

这部分是 v18 很重要、也很容易被忽略的设计。

对应函数：

- `_extract_rag_constraints()`

它做的不是向量检索，而是对已经拿到的 `rag_context` 再做一层“统计摘要”。

### 8.1 提炼哪些约束

当前会从片段样本里提炼：

1. 句长均值
2. 句长标准差
3. 短句比例
4. 感叹/反问密度
5. 口语字密度
6. 动作字密度
7. 段首人称/动词起首占比
8. 连续短段簇数量
9. 叠词频率
10. 对话占比与对话均长
11. 高频动作动词

最后这些统计会被转写成自然语言约束，比如：

- 平均句长约多少字
- 对话占比约多少
- 高频动作词有哪些
- 要保持高密推进
- 禁止泛抒情空话

### 8.2 为什么这一步很关键

因为片段本身只提供“例子”，但模型不一定能稳定抽象出规律。

而 `rag_constraints` 直接把规律写成了 Prompt 中的硬约束，相当于：

- `rag_context` 提供示范
- `rag_constraints` 提供提纲

这会比只给片段更稳，也更不依赖模型临场总结能力。

---

## 9. Prompt 注入层：RAG 在 Prompt 中怎么出现

逐章生成时，`generate_chapter()` 会调用：

- `get_rag_bundle(...)`

然后把结果注入到 `generate_prompt` 的两个槽位：

1. `{rag_context}`
2. `{rag_constraints}`

配置文件里的模板结构是：

```text
[参考片段（仅作风格与细节参考，不照抄、不标注来源）]
{rag_context}

[写作约束器（从参考片段提炼的语气/节奏提示）]
{rag_constraints}
```

并且 `generate_system_prompt` 还额外追加了一条明确说明：

> 模仿参考片段的句式节奏和对话密度，但内容必须完全原创，不得照抄任何片段。

所以当前系统不是把 RAG 当“知识事实库”来用，而是把它当成：

- 风格参考器
- 节奏约束器
- 局部句法模仿样本库

---

## 10. 当前 RAG 的真实优点

### 10.1 它不是泛检索，而是章节级动态检索

很多生成系统的 RAG 是整篇固定一次查完，后面章节一直复用同一批片段。  
当前 v18 不是这样。

它会随着章节剧情变化，重新构造 query，所以：

- 第一章会偏开场冲突
- 中段会偏推进和情绪
- 第四章会额外拉付费卡点

这让 RAG 真正参与了“章节节奏控制”。

### 10.2 它把“像哪本书”和“像哪种句子”拆开了

第一层决定方向，第二层决定语言形态。  
这是当前系统最正确的一点。

### 10.3 它已经开始从“检索片段”进化到“提炼写作统计”

`rag_constraints` 这层让系统开始从例子中抽象规律，这是当前实现很有价值的地方。

---

## 11. 当前 RAG 的主要限制和问题

## 11.1 `conflict` / `paywall` 标签尚未真正落地

运行时查询已经在用：

- `style_tag = conflict`
- `style_tag = paywall`

但建库脚本还不会写出这两种标签。

这意味着相关查询逻辑在当前版本并没有完全兑现设计目标。

这是一个典型的“接口先写了，数据层还没跟上”的状态。

## 11.2 梗概库与原文库的 embedding 方案不完全一致

梗概库用 `DefaultEmbeddingFunction`，原文片段库用 `SentenceTransformerEmbeddingFunction`。

这不是致命问题，但会让两层召回的语义空间不完全统一。

## 11.3 约束提炼是启发式统计，不是真正的风格建模

当前 `rag_constraints` 很实用，但它本质上是规则统计，不是学习式摘要。  
它能给出“句长、对话、动作密度”的约束，但还不能理解更深的：

- 爽点兑现方式
- 反转铺垫结构
- 角色冲突递进

## 11.4 双层 RAG 依赖梗概质量

如果输入梗概本身写得很泛，第一层就可能把故事召回歪，第二层再精细也只能在错误候选里捞片段。

所以当前系统的上限仍然很依赖：

- 输入梗概质量
- `extract_blueprint()` 提炼质量

---

## 12. 当前 RAG 的实际定位

当前系统里的 RAG 不是知识问答型 RAG，也不是情节检索型 RAG。  
它更准确的定位应该是：

**面向小说生成的风格控制型双层 RAG。**

它的职责不是告诉模型“事实是什么”，而是让模型在写作时更像真实爆款小说：

- 更像真实对话
- 更像真实冲突推进
- 更像真实短篇爽文节奏
- 少一点 AI 平滑感

---

## 13. 如果以后继续改，最值得优先升级的地方

### 13.1 先补齐 `style_tag`

最值得优先做的是让建库脚本真正产出：

- `conflict`
- `paywall`

这样运行时的五路查询才能完全发挥出来。

### 13.2 统一 embedding 方案

让梗概库和原文片段库使用统一 embedding 模型，会让两层检索更一致。

### 13.3 给梗概 query 加标签字段

如果未来梗概库里也存题材标签、冲突标签、角色关系标签，第一层召回还可以更稳。

### 13.4 让约束器从“统计”升级为“统计 + LLM 归纳”

当前 `_extract_rag_constraints()` 已经不错，但未来可以考虑：

- 先统计
- 再让 LLM 用固定 schema 总结成更强的写作器

这样能更贴近“真正可控的风格模板”。

---

## 14. 最终结论

当前 `system` 里的小说生成器 RAG 系统，已经不是一个简单的“向量库外挂”，而是一个完整的 **双层、章节级、带风格约束提炼的生成辅助系统**。

它的核心价值在于三点：

1. 用梗概库先缩小候选故事范围
2. 用原文片段库给真实语言节奏参考
3. 用约束提炼把“参考片段”转成可执行的写作规则

如果要用一句话评价当前实现：

**方向是对的，结构已经成型，运行时链路也基本闭合；但数据标签层和部分细粒度召回设计还没有完全兑现，是一个“已经很好用，但仍有明显升级空间”的 v18 RAG 系统。**

