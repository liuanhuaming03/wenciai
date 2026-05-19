# RAG 建库章节策略说明

## 结论

小说生成器的输入拆解和 RAG 语料库建库拆解是两条不同链路：

- `data/input/`：给小说生成器使用，继续固定 10 章。
- `data/corpus/outline/`：给 RAG 建库使用，必须尊重原文真实章节数。

生成器最终仍输出 10 章，第 4 章仍是唯一付费卡点；这不代表语料库里的爆款原文也要被硬拆成 10 章。

## 为什么要区分

生成输入固定 10 章，是为了让 `chapter_plan`、第 4 章付费卡点、第 10 章收束这些生成链路稳定工作。

RAG 语料库的目标不同：它要忠实保留爆款原文结构。原文 6 章就应该有 6 张 chapter card，原文 15 章就应该有 15 张 chapter card。如果建库时强行拆成 10 章，会造成：

- 梗概库的 `chapter_cards` 与正文库真实 `chapter_no` 不一致。
- 正文 chunk 映射到错误的章节卡。
- `story_phase / scene_function / mapped_outline_events` 偏移。
- 双 RAG 召回相似章节时定位不准。

## 拆解脚本模式

默认模式仍是生成输入模式：

```bash
python3.13 novel-splitter/novel_splitter1.0.py source.txt -o output.txt
```

这个模式会要求输出固定 10 章，适合放入：

```text
novel-rewrite-engine/data/input/
```

RAG 语料建库模式使用：

```bash
python3.13 novel-splitter/novel_splitter1.0.py source.txt -o output.txt --rag-corpus-mode
```

等价参数：

```bash
--preserve-source-chapters
```

这个模式会要求：

- `【八、小说大纲】` 章节数等于原文实际章节数。
- 不补齐为 10 章。
- 不合并、不拆分、不重排原文章节。
- 阶段按章节进度百分比分配：0%-30% 为起，30%-60% 为承，60%-80% 为转，80%-100% 为合。

## 批量抓取链路

`novel-splitter/scripts/daily_rank_once_pipeline.py` 默认用于历史爆款/RAG 语料处理，因此会自动给拆解脚本传入：

```bash
--rag-corpus-mode
```

如果确实要旧的固定 10 章行为，可以加：

```bash
--fixed-10-outline
```

## 梗概库建库

`build_outline_rag.py` 会读取拆解结果并写入：

- `chapter_card_count`
- `source_chapter_count`
- `chapter_count_mode`

其中：

- `fixed_10`：章节卡数量为 10。
- `source_chapters`：章节卡数量不是 10，按原文章节保留。
- `unknown`：未解析到章节卡。

梗概库召回相似书时，主要看全书层面的题材、核心梗、冲突、关系、主线事件；章节卡只是补充，不要求候选书也必须是 10 章。

## 正文库建库

`build_chunk_rag.py` 继续按原文真实章节切正文。映射 chapter card 时优先使用真实 `chapter_no`。

如果某个正文章节没有对应的 chapter card，只做轻量 fallback，不把第 10 章卡强行套到其他章节上。

## 生成时如何使用非 10 章参考书

生成器自己的 `chapter_plan` 仍固定 10 章。

正文 RAG 召回时，不依赖“参考书章节号必须等于当前生成章节号”，而是按以下信息匹配：

- `candidate_book_ids`
- `story_phase`
- `scene_function`
- `snippet_type`
- route intent

所以参考库可以来自 6 章、10 章、15 章小说，但生成结果仍稳定是 10 章。

## 重建库前的建议流程

1. 用 `--rag-corpus-mode` 重新拆解语料原文。
2. 把结果放入 `data/corpus/outline/`。
3. 抽查非 10 章小说的章节卡数量是否等于原文章节数。
4. 再运行 `scripts/rebuild_rag.py` 或对应的梗概库/正文库构建脚本。

本次代码改动不会自动重建向量库。只有当你准备把新的 corpus outline 正式用于检索时，才需要重建双 RAG。
