# 小说生成器系统总览 v18

日期：2026-04-07  
版本：`novel_generator_v18.py`  
目标：基于输入梗概，结合梗概库与原文片段 RAG，生成更贴近番茄爆款节奏、AI 味更低的现代言情短篇小说。

---

## 1. 系统总目标

当前这套生成器的核心目标不是“仅仅写出一个故事”，而是：

1. 根据输入梗概，稳定生成一篇 **8k–12k 字、10 章结构** 的短篇小说
2. 保留番茄热榜小说的 **强钩子、快节奏、高对话密度、第一人称爽文叙事**
3. 通过 **双层 RAG（梗概检索 + 原文片段检索）**，降低文本中的“AI味”
4. 通过蓝图、场景卡、逐章摘要、格式后处理，使整篇小说在结构、连贯性、节奏、排版上都更接近真实爆款小说

---

## 2. 系统总体架构

整套系统可以分成 6 个阶段：

1. **库存准备**
2. **梗概库构建**
3. **向量库构建**
4. **输入梗概检索**
5. **逐章生成**
6. **格式与输出**

可以简化理解为：

`原文小说库 -> 梗概库 -> 梗概向量库 + 原文片段向量库 -> 输入梗概检索 -> 蓝图 -> 章节规划 -> 场景卡 -> 逐章生成 -> 润色 -> 输出`

---

## 3. 数据层设计

### 3.1 原文小说库

当前原文库路径：

`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels`

用途：

1. 用于构建 **原文片段向量库**
2. 用于抽取 **自动梗概**
3. 作为真实爆款语言风格来源

原文库规模：

- 当前约 100 篇现代言情原文小说

---

### 3.2 梗概库

当前梗概库路径：

`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results`

用途：

1. 作为 **梗概检索库**
2. 输入梗概先和这个库做相似度匹配
3. 找出最像的 Top-N 小说，再反向约束原文片段检索

---

### 3.3 输入梗概库

当前输入梗概目录：

`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/modern_romantic_batch_results`

用途：

1. 批量测试生成器
2. 模拟未来真实用户输入梗概的场景

---

## 4. 梗概构建阶段

### 4.1 脚本

脚本：

- [build_outlines_from_novels_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outlines_from_novels_v18.py)
- [novel_splitter_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_splitter_v18.py)

作用：

把原文小说自动转化成梗概，写入 `top100_results`

当前 v18 已经改成：

1. **优先调用 `novel_splitter_v18.py`** 生成完整拆解结果
2. 从拆解结果中抽取“核心梗 / 核心冲突 / 开场冲突 / 主线事件 / 结局 / 一句话卖点”等字段
3. 拼接成可用于向量检索的高质量梗概文本
4. 若 splitter 失败，则直接记录失败并跳过，不再回退到其他梗概模式

---

### 4.2 当前梗概生成模式

#### Splitter 梗概（当前唯一模式）

这是当前系统梗概构建的首选路径。

流程：

1. 用 `novel_splitter_v18.py` 对原文做完整七大模块拆解
2. 输出 `_拆解结果.txt`
3. 从拆解结果中抽出结构化摘要字段
4. 生成最终入库梗概

优点：

1. 比普通摘要更结构化
2. 保留“核心冲突 / 主线事件 / 卖点”这类高检索价值信息
3. 更适合后续梗概向量库检索

当前已删除规则梗概与 LLM 梗概两条分支，只保留 splitter 结构化拆解这一条路径，避免梗概库来源不一致。

---

## 5. 向量库构建阶段

系统当前有两层向量库。

### 5.1 梗概向量库

脚本：

- [build_outline_rag_db_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outline_rag_db_v18.py)

库名：

- `splitter_outlines`

默认路径：

- `system/data/rag_db/modern_romantic_outlines`

作用：

把 Splitter 生成的最终梗概向量化，用于“先找相似故事”

metadata：

```json
{
  "source": "13_前夫新婚快乐，我嫁给了他的顶头大老板.txt",
  "title": "前夫新婚快乐，我嫁给了他的顶头大老板",
  "outline_type": "splitter",
  "splitter_result_file": "13_前夫新婚快乐，我嫁给了他的顶头大老板_拆解结果.txt"
}
```

说明：

1. 只入库最终梗概文件
2. 不入库 `_拆解结果.txt`
3. 这样可以避免完整拆解文本污染梗概检索结果

---

### 5.2 原文片段向量库

脚本：

- [build_rag_db_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_rag_db_v18.py)

库名：

- `tomato_novels`

默认路径：

- `system/data/rag_db/modern_romantic_novel`

作用：

把原文小说切成可检索片段，用于“把像真人写的文本片段喂给生成模型”

---

## 6. 原文片段切分逻辑

### 6.1 清洗

原文入库前会先清洗：

1. 章节标题
2. 作者有话说
3. 平台口播
4. 互动文字
5. 打赏/收藏类内容

这一步的目的：

1. 减少模板污染
2. 防止模型学到平台噪音

---

### 6.2 切分策略

当前参数：

- `CHUNK_MIN = 180`
- `CHUNK_MAX = 260`
- `CHUNK_OVERLAP = 50`

切分逻辑：

1. 保留段落边界
2. 以 180–260 字为窗口
3. 尽量在 `。！？；…` 等句末标点处切断
4. 保留 50 字重叠，减少上下文断裂

这一步的目标：

1. 让每个 chunk 既有完整的语言节奏
2. 又不会太长，避免“照抄感”

---

### 6.3 style_tag 标注

当前 `build_rag_db_v18.py` 会给每个 chunk 打一个粗粒度风格标签：

- `dialogue`
- `action`
- `emotion`
- `mixed`

判定依据：

1. 对话符号比例
2. 动作动词出现次数
3. 情绪词出现次数

用途：

后续可以按风格类型做更精准的检索，例如：

1. 专门取对话片段
2. 专门取情绪片段
3. 专门取动作/冲突片段

---

## 7. 检索阶段：双层 RAG

### 7.1 第一层：梗概检索

发生位置：

- `novel_generator_v18.py`

核心函数：

1. `_get_outline_collection()`
2. `build_outline_query()`
3. `get_top_sources_from_outline()`

流程：

1. 输入梗概 + 蓝图信息
2. 生成梗概检索 query
3. 在 `splitter_outlines` 中查 Top-N
4. 返回最相似的小说 `source`

作用：

先确定“像哪几本书”

这一步是风格收敛的关键，因为它把全库检索缩小到了更像的少数小说上。

---

### 7.2 第二层：原文片段检索

核心函数：

1. `_get_rag_collection()`
2. `get_rag_bundle()`
3. `_extract_rag_constraints()`

流程：

1. 根据本章剧情、情绪、场景卡、上章摘要构造 query
2. 在 `tomato_novels` 中检索片段
3. 如果第一层梗概检索已经得到了 Top-N 源小说，则仅在这些 source 内筛选
4. 对结果做：
   - 去重
   - 每源上限限制
   - 长度裁剪
5. 输出：
   - `rag_context`
   - `rag_constraints`

---

### 7.3 写作约束器

`rag_constraints` 是从检索片段中统计出来的“风格约束”，包括：

1. 平均句长
2. 对话占比
3. 高频动作动词

输出示意：

```text
1. 平均句长约15字，保持短句节奏。
2. 对话占比约42%，用冲突台词推进。
3. 常见动作动词：说/问/盯/拽/甩，动作具体化。
```

作用：

不是让模型抄片段，而是让模型模仿“怎么写”

---

## 8. 生成阶段：主生成器

主脚本：

- [novel_generator_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_generator_v18.py)

这个脚本是全系统核心。

它内部主要包含 8 个模块：

1. 配置加载
2. 模型调用
3. 双层 RAG
4. 蓝图提炼
5. 章节规划
6. 场景卡构建
7. 逐章生成与润色
8. 输出与断点保存

---

## 9. 蓝图阶段

### 9.1 目标

先把梗概压缩成“可生成的结构化写作蓝图”

### 9.2 输出字段

蓝图通常包含：

1. `genre`
2. `protagonist`
3. `antagonist`
4. `opening_hook`
5. `core_conflict`
6. `emotional_engine`
7. `core_reversal`
8. `must_payoffs`

### 9.3 作用

蓝图是后续所有模块的共同上游：

1. 用于章节规划
2. 用于梗概检索 query
3. 用于逐章提示词

---

## 10. 章节规划阶段

### 10.1 目标

把整篇小说拆成 10 章

### 10.2 两种来源

#### 方式 A：直接从输入梗概提取

如果用户输入梗概本身就是 `第1章 / 第2章 / 剧情 / 情绪` 格式，系统优先直接提取。

#### 方式 B：LLM 自动规划

如果输入梗概不规整，调用 LLM 生成 10 章 JSON 数组。

### 10.3 每章信息

每章包含：

1. `chapter`
2. `plot`
3. `emotion`
4. `hook`

---

## 11. 场景卡阶段

### 11.1 目标

在章节粒度之下，再把每章压缩成“更好写的场景卡”

### 11.2 内容

场景卡包含：

1. `opening`
2. `beats`
3. `chapter_end_hook`

作用：

避免模型一章写散掉，让它有更明确的局部任务。

---

## 12. 逐章生成

### 12.1 生成输入

每章写作时，模型会收到：

1. 全文梗概
2. 蓝图
3. 本章 plot / emotion
4. 场景卡
5. 上章摘要
6. `rag_context`
7. `rag_constraints`
8. 风格规则
9. 格式规则

### 12.2 目标

生成约 700–1500 字章节文本

### 12.3 特殊逻辑

第 4 章内置“付费卡点”逻辑，用于更接近番茄付费阅读节点。

---

## 13. 连贯性控制

系统通过章节摘要维持上下文连续。

### 13.1 `gen_summary()`

每章生成结束后，会总结出：

1. `what`
2. `who_won`
3. `hook`
4. `last_lines`

### 13.2 下一章使用

下一章会拿到：

1. 上章摘要
2. 上章最后两句

目标：

1. 保持剧情连续
2. 避免章与章之间像独立短文

---

## 14. 润色阶段

### 14.1 目标

对初稿进行二次压缩和张力增强

### 14.2 要求

1. 删除废话
2. 提高对话张力
3. 保持剧情不变
4. 字数偏差不超过 15%

---

## 15. 格式控制阶段

格式逻辑主要在：

- [format_control_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/format_control_v18.py)

当前生成器和格式模块都已经统一到 v18。

### 15.1 做的事情

1. 清理多余空白
2. 删除章节标题
3. 中文标点统一
4. 微博热搜格式统一
5. 聊天/短信/电话/系统通知格式统一
6. 长句切分
7. 修复引号断行
8. 修复 `】` 断行

### 15.2 目标

让最终文本更像“爆款现成稿”，减少排版上的 AI 痕迹。

---

## 16. 输出阶段

### 16.1 断点文件

每章写完会保存 checkpoint：

`system/outputs/generated_novels/checkpoint`

用途：

1. 防中断
2. 便于查看中间结果

### 16.2 最终结果

最终结果输出到：

`system/outputs/generated_novels/result`

命名方式通常为：

`小说名_时间戳.txt`

---

## 17. 当前 v18 的优势

相比早期版本，v18 的主要提升是：

1. 不再只靠 prompt 空写，而是有 **双层 RAG**
2. 不再全库乱检索，而是先用梗概缩小范围
3. 不再只喂文本片段，而是加了 **写作约束器**
4. 逐章生成有更清晰的蓝图 / 场景卡 / 摘要链路
5. 格式问题（引号、方括号、短信格式）已经被持续修复

---

## 18. 当前仍存在的问题

虽然 v18 已经明显更完整，但还有几个现实问题：

1. 原文片段库构建速度慢，日志透明度此前不足
2. 当前 `style_tag` 只是粗分类，还不够细
3. 原文片段检索还没有完全做到“对话 / 情绪 / 动作”精准分流
4. 梗概检索虽然已通，但命中的 source 里还会出现 `_拆解结果.txt` 类型文件，需要后续进一步净化
5. LLM 生成本身仍可能保留 AI 语言倾向，需要继续优化 prompt 与后处理

---

## 19. 推荐后续迭代方向

### 19.1 RAG 层

1. 把 `style_tag` 从 4 类扩展到：
   - `dialogue`
   - `action`
   - `emotion`
   - `conflict`
   - `paywall`
2. 增加片段质量分数
3. 过滤模板化片段

### 19.2 生成层

1. 进一步降低动作流水账
2. 降低比喻和抽象表达
3. 强化“冲突推进型叙述”

### 19.3 评估层

1. 结合现有评分器 V4.2
2. 对当前主版本 v18 做批量跑分与回归对比
3. 找出 AI 味下降最明显和仍残留的点

---

## 20. 当前核心脚本清单

### 生成器

- [novel_generator_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_generator_v18.py)

### 配置

- [novel_config_v18.json](/Users/xiaoruan/Desktop/3.25-26小软/system/config/novel_config_v18.json)

### 原文 -> 梗概

- [build_outlines_from_novels_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outlines_from_novels_v18.py)

### 梗概向量库

- [build_outline_rag_db_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outline_rag_db_v18.py)

### 原文片段向量库

- [build_rag_db_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_rag_db_v18.py)

### 格式控制

- [format_control_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/format_control_v18.py)

---

## 21. 一句话总结

当前 v18 已经不是“单纯的大模型写小说”，而是一套完整的 **现代言情短篇生成流水线**：

**输入梗概 -> 蓝图 -> 梗概检索 -> 原文片段检索 -> 写作约束器 -> 场景卡 -> 逐章生成 -> 摘要续写 -> 润色 -> 格式控制 -> 输出**

它现在已经具备了“像一个真正生产系统”那样工作的骨架，后面最值得继续打磨的是：**检索精度、片段质量、以及生成语气的非 AI 化。**
