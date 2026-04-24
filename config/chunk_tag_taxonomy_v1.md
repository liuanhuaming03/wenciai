# Chunk Tag Taxonomy v1

适用范围：
- 当前 scene 级 chunk 库
- 适配 [build_chunk_rag_v19.py](../generators/rag/build_chunk_rag_v19.py) 的入库链路
- 服务目标：根据输入梗概，在写作时更精准地召回“同阶段、同功能、同写法”的参考片段

## 1. 设计目标

现有字段的问题：
- `primary_outline_tag` 更像“梗概结构归属”，适合全局分层，不适合精确锁定可复用 scene
- `matched_chapter_beat` 是章节私有文本，适合章内对齐，不适合跨小说泛化检索
- `semantic_tag` 只有 `Conflict / Plot / Character / Emotion / Setting`，过粗，难以直接指导写作参考

因此建议把 scene 标签拆成三层：

1. `story_phase_tag`
作用：锁定该 scene 在整本故事推进中的阶段位置

2. `scene_function_tag`
作用：锁定该 scene 在本章里的叙事功能

3. `semantic_focus_tags`
作用：描述该 scene 更适合被借鉴的写法侧重，用于重排，不建议单独硬过滤

## 2. 标签使用原则

硬过滤优先级：
- 第一层：`story_phase_tag`
- 第二层：`scene_function_tag`

软重排优先级：
- `semantic_focus_tags`
- `scene_summary`
- 原文向量相似度

标注基本规则：
- `story_phase_tag` 每个 chunk 只能有 1 个主标签
- `scene_function_tag` 每个 chunk 只能有 1 个主标签
- `semantic_focus_tags` 每个 chunk 可有 1 到 2 个标签
- `matched_chapter_beat_index` 继续保留，用于章内对齐
- `primary_outline_tag` 继续由系统规则生成，不交给 LLM

## 3. 第一层：Story Phase

`story_phase_tag` 用来表达“这一段 scene 处于整本故事的哪种推进阶段”。

### 枚举表

| tag | 中文名 | 判定规则 |
| --- | --- | --- |
| `opening_hook` | 开局抓手 | 开篇异常、羞辱、撞破、威胁、身份反差、核心问题首次抛出；优先用于导语和前两章强抓手 scene |
| `status_lock` | 困局坐实 | 明确主角处境、关系失衡、资源劣势、舆论压力、家庭/职场压制；重点是“问题被坐实” |
| `pressure_build` | 压力抬高 | 反派继续压迫、误会扩大、代价升级、主角被逼到更窄处境；重点是“更难了” |
| `truth_assembly` | 真相拼装 | 主角开始找证据、补线索、做推理、验证猜测、布置局面；重点是“证据链逐步成形” |
| `first_counter` | 首次反击 | 主角第一次明确出手、不再忍让，哪怕反击规模还不大；重点是“策略开始落地” |
| `paywall_turn` | 卡点转折 | 章尾或阶段尾出现信息炸弹、关键证据、身份揭露、突然翻面、重大决定；重点是“读者必须继续看” |
| `public_reversal` | 公开翻盘 | 当众揭穿、舆论反转、多人见证的打脸、正式清算；重点是“局面公开倒转” |
| `harvest_payoff` | 爽点兑现 | 追债成功、离婚成功、对方倒霉、资源回收、关系兑现；重点是“前文承诺的收益到账” |
| `ending_release` | 收尾释放 | 尾声安顿、关系稳定、新生活开启、余波落定、情绪收束；重点是“主冲突已结束” |

### 判定优先规则

当多个阶段都像时，按下面顺序判断：

1. 看这一段的结果落点，而不是开头动作
2. 如果 scene 的核心是“拿到证据/拼出真相”，优先 `truth_assembly`
3. 如果 scene 的核心是“主角第一次明确动手”，优先 `first_counter`
4. 如果 scene 发生在章尾且本质是“信息炸弹/转折悬停”，优先 `paywall_turn`
5. 如果 scene 已经进入公开对质或公开打脸，优先 `public_reversal`
6. 如果主冲突已经解决且只剩结果兑现，优先 `harvest_payoff`
7. 如果已经明显进入尾声，优先 `ending_release`

### 与 10 章短篇节奏的常见对应

这不是硬规则，只是默认先验：

- 第 1 章：`opening_hook` / `status_lock`
- 第 2-3 章：`status_lock` / `pressure_build`
- 第 4 章：`truth_assembly` / `first_counter` / `paywall_turn`
- 第 5-7 章：`truth_assembly` / `first_counter` / `public_reversal`
- 第 8-9 章：`public_reversal` / `harvest_payoff`
- 第 10 章：`harvest_payoff` / `ending_release`

## 4. 第二层：Scene Function

`scene_function_tag` 用来表达“这一段 scene 在本章里具体完成什么任务”。这是检索时最关键的一层。

### 枚举表

| tag | 中文名 | 判定规则 |
| --- | --- | --- |
| `trigger_abnormal` | 异常触发 | 新异常、新羞辱、新威胁、新发现第一次进入场面，推动 scene 启动 |
| `status_confirmation` | 处境确认 | 用具体事件坐实主角被压制、被误会、失去资源、关系恶化等处境 |
| `lie_coverup` | 谎言掩饰 | 反派或当事人解释、甩锅、编借口、转移焦点、试图遮掩真相 |
| `probe_questioning` | 试探追问 | 主角或他人开始盘问、试探、逼问、拆话术，但尚未给出实锤 |
| `evidence_drop` | 抛出证据 | 截图、录音、监控、转账、报告、聊天记录、现场物证等被拿出 |
| `truth_reveal` | 真相揭露 | 关键事实被明确说破、隐藏关系曝光、误会真相被翻开 |
| `pressure_escalation` | 冲突升级 | 对峙变激烈、威胁升级、角色翻脸、场面失控、 stakes 变大 |
| `decision_commit` | 决策落定 | 主角下决心、选择路线、确定行动、决定报案/离婚/反击/赴约 |
| `counterattack_execute` | 反击执行 | 主角真正开始实施策略：设局、回击、出手、反压、借力 |
| `public_face_slap` | 当众打脸 | 在多人面前揭穿、反杀、反转舆论、令对方下不来台 |
| `relationship_shift` | 关系转向 | 联盟形成、关系破裂、立场转变、认亲、暧昧转明、彻底决裂 |
| `hook_suspend` | 章尾悬停 | scene 重点不在解释，而在制造“然后呢”的悬念停顿 |
| `payoff_settlement` | 清算兑现 | 财务追回、法律结果、职位回收、情感兑现、反派受报应 |
| `ending_release` | 尾声安置 | 收尾场景、情绪落点、新状态稳定，已经不再承担主冲突推进 |

### 判定优先规则

1. 如果出现“证据被拿出来”，优先判断是否是 `evidence_drop`
2. 如果 evidence 后已经完成“事实被说破”，优先 `truth_reveal`
3. 如果只是盘问，还没出实锤，优先 `probe_questioning`
4. 如果主角已经开始做事，而不是嘴上决定，优先 `counterattack_execute`
5. 如果 scene 的价值主要来自多人见证，优先 `public_face_slap`
6. 如果 scene 的价值主要来自章尾停顿，优先 `hook_suspend`
7. 如果主冲突基本结束，优先 `payoff_settlement` 或 `ending_release`

### 常见混淆对

`evidence_drop` vs `truth_reveal`
- 前者强调“证据出现”
- 后者强调“真相被说破”

`decision_commit` vs `counterattack_execute`
- 前者强调“决定做”
- 后者强调“已经开始做”

`pressure_escalation` vs `public_face_slap`
- 前者强调“更激烈了”
- 后者强调“公开翻盘了”

`hook_suspend` vs `paywall_turn`
- `hook_suspend` 是 scene 功能
- `paywall_turn` 是整本阶段位置

## 5. 第三层：Semantic Focus

`semantic_focus_tags` 不是讲“这段是什么剧情”，而是讲“这段更适合参考哪种写法”。

### 枚举表

| tag | 中文名 | 判定规则 |
| --- | --- | --- |
| `dialogue_conflict` | 高压对话 | 主要参考价值在于针锋相对的对白、对话攻防、台词压迫 |
| `evidence_logic` | 证据推理 | 主要参考价值在于证据链、逻辑拆解、逐步拼真相 |
| `emotion_pressure` | 情绪压迫 | 主要参考价值在于羞辱、委屈、愤怒、恐惧、窒息等高压情绪推进 |
| `identity_status` | 身份落差 | 主要参考价值在于阶层、身份、资源、地位反差 |
| `action_reaction` | 动作反应 | 主要参考价值在于动作一出，立即引发可见反应，节奏快 |
| `relationship_tension` | 关系拉扯 | 主要参考价值在于伴侣、亲子、婆媳、上下级、盟友之间的关系张力 |
| `setting_support` | 场景承压 | 主要参考价值在于场景、环境、时间、物件对冲突形成支撑 |
| `hook_signal` | 钩子悬停 | 主要参考价值在于句尾戛然而止、信息断裂、悬念信号 |
| `payoff_emotion` | 爽点释放 | 主要参考价值在于清算后的满足感、痛快感、回收感 |
| `transition_bridge` | 过桥推进 | 主要参考价值在于承上启下、过渡、移动场景、准备下一轮推进 |

### 标注规则

- 每个 chunk 至少输出 1 个 `semantic_focus_tag`
- 最多输出 2 个
- 第一个标签写“最值得借鉴的写法”
- 第二个标签写“次要但稳定存在的写法”

### 选择建议

- 台词占比高且冲突强：优先 `dialogue_conflict`
- 有监控、截图、转账、推理拆解：优先 `evidence_logic`
- 情绪推动明显强于事件推动：优先 `emotion_pressure`
- 靠动作连锁反应推进：优先 `action_reaction`
- 章尾一句要命：优先 `hook_signal`
- 收割、清算、翻盘后的爽感：优先 `payoff_emotion`

## 6. 与当前代码字段的衔接方案

当前 [build_chunk_rag_v19.py](../generators/rag/build_chunk_rag_v19.py) 已有字段：

- 系统生成：
  - `chunk_id`
  - `section_type`
  - `chapter_no`
  - `content_role`
  - `chunk_level`
  - `sentence_start`
  - `sentence_end`
  - `sentence_count`
  - `char_len`
  - `primary_outline_tag`
  - `secondary_outline_tags_text`
  - `matched_chapter_beat_index`
  - `matched_chapter_beat`
  - `semantic_tag`

建议调整为：

- 保留：
  - `primary_outline_tag`
  - `secondary_outline_tags_text`
  - `matched_chapter_beat_index`
  - `matched_chapter_beat`
  - `semantic_tag`

- 新增：
  - `scene_summary`
  - `story_phase_tag`
  - `scene_function_tag`
  - `semantic_focus_tags_text`
  - `retrieval_text`

### 字段职责

`scene_summary`
- 1 句中文摘要
- 目标：把 scene 压缩成可检索的动作结果句

`story_phase_tag`
- 整本推进阶段

`scene_function_tag`
- 本章内叙事功能

`semantic_focus_tags_text`
- 用 `|` 拼接，兼容 Chroma metadata

`retrieval_text`
- 专门给 embedding 用的拼接文本
- 建议结构：
  - `scene_summary`
  - `story_phase_tag`
  - `scene_function_tag`
  - `semantic_focus_tags`
  - `matched_chapter_beat`
  - 原文前 120-180 字

说明：
- 当前库是直接拿原文 `chunk_text` 做 embedding
- 后续建议切为“`retrieval_text` 做 embedding，原文仍保留在 `document` 或 metadata 中”
- 这样会明显提升“按梗概找相似功能段落”的能力

## 7. 推荐的 LLM 输出职责

建议把职责分成“系统规则生成”和“LLM 生成”。

### 系统规则生成

- `primary_outline_tag`
- `secondary_outline_tags`
- `content_role`
- `is_paywall_candidate`

### LLM 生成

- `scene_summary`
- `story_phase_tag`
- `scene_function_tag`
- `semantic_focus_tags`
- `matched_chapter_beat_index`
- `confidence`
- `evidence`

## 8. 推荐的检索使用方式

生成端检索时建议使用：

1. 先根据当前章节梗概，预测目标 `story_phase_tag`
2. 再根据当前 scene card 或章节拍点，预测目标 `scene_function_tag`
3. 用这两层做 where 过滤
4. 用 `semantic_focus_tags`、`scene_summary`、`matched_chapter_beat` 做 rerank

### 推荐优先级

- 第一优先：`scene_function_tag`
- 第二优先：`story_phase_tag`
- 第三优先：`semantic_focus_tags`
- 第四优先：`matched_chapter_beat`
- 第五优先：原文向量

## 9. 最小可落地版本

如果希望先低风险上线，建议第一版只增加下面 4 个字段：

- `scene_summary`
- `story_phase_tag`
- `scene_function_tag`
- `semantic_focus_tags_text`

保留现有：

- `primary_outline_tag`
- `matched_chapter_beat_index`
- `matched_chapter_beat`
- `semantic_tag`

这样改动最小，但检索能力已经会比当前方案明显更强。

## 10. 下一步改造建议

按最稳妥顺序推进：

1. 新增 `chunk_label_schema_v2`
2. 改 `chunk_labeler_v1.py`，让 LLM 产出三层标签和 `scene_summary`
3. 改 `build_chunk_rag_v19.py`，把新字段写入 metadata
4. 先继续用原文做 embedding，验证标签召回收益
5. 第二阶段再引入 `retrieval_text` embedding

这能把“标签升级”和“向量升级”拆开，便于定位收益来源。
