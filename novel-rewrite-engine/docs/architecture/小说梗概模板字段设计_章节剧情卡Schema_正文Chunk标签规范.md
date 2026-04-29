# 小说梗概模板字段设计 + 章节剧情卡 Schema + 正文 Chunk 标签规范

## 文档说明

本文档用于规范小说生成系统中的三类核心数据结构：

1. 梗概模板字段设计
2. 章节剧情卡 Schema
3. 正文 Chunk 标签规范

本规范面向以下目标：

- 支持统一梗概模板的结构化解析
- 支持梗概与正文的稳定对齐
- 支持按章节功能、桥段功能、情绪和节奏进行检索
- 支持为大模型生成提供结构参考、桥段参考与语言参考

本文档特别适用于以下类型小说：

- 都市高爽文
- 复仇打脸文
- 逆袭反杀文
- 婚恋冲突文
- 带球跑/净身出户/身份冒用/证据反击类作品

---

## 一、总体设计思路

系统整体结构建议分为三层：

```text
书级梗概模板
→ 章节剧情卡
→ 正文 Chunk
```

也就是说：

- 一本书对应一份完整梗概模板
- 每一章对应一张章节剧情卡
- 每一张章节剧情卡下挂多个正文 Chunk
- 正文 Chunk 分为一级 Chunk 与二级 Chunk

推荐用途如下：

- 书级模板：用于母题检索、类型检索、角色匹配
- 章节剧情卡：用于梗概与正文之间的主对齐
- 正文 Chunk：用于精细检索与生成参考

---

## 二、梗概模板字段设计

建议表名：`outline_book`

### 2.1 字段总表

| 字段名 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| book_id | string | 是 | 书唯一 ID |
| title | string | 否 | 书名或项目名 |
| world_setting | string | 是 | 世界观，如“现实世界” |
| trope_list | array[string] | 是 | 核心梗列表 |
| core_conflict | string | 是 | 核心冲突 |
| story_background | string | 是 | 故事背景 |
| opening_conflict | string | 是 | 开场冲突 |
| protagonist_profile | string | 是 | 主角画像 |
| mainline_events | array[string] | 是 | 主线事件链 |
| ending_summary | string | 是 | 结局概述 |
| one_line_hook | string | 是 | 一句话卖点 |
| character_profiles | array[object] | 是 | 人物小传列表 |
| stage_outline | array[object] | 是 | 起承转合阶段概览 |
| chapter_cards | array[object] | 是 | 章节剧情卡列表 |
| genre_tags | array[string] | 否 | 类型标签 |
| style_tags | array[string] | 否 | 风格标签 |
| source_file | string | 否 | 来源文件名 |
| version | string | 否 | 模板版本 |
| created_at | string | 否 | 创建时间 |

### 2.2 核心字段定义建议

#### 2.2.1 `world_setting`

用于定义作品基础世界观。

建议值：

- 现实世界
- 现代都市
- 架空现代
- 古代
- 近未来
- 其他

#### 2.2.2 `trope_list`

核心梗必须拆为数组，不建议保存成长句。

示例：

```json
["冒用身份", "自证清白", "手撕绿茶", "完美复仇"]
```

或

```json
["怀孕被弃", "净身出户", "带球跑", "逆袭打脸"]
```

#### 2.2.3 `mainline_events`

主线事件建议拆成事件链数组，每个节点只表达一个关键动作。

示例：

```json
[
  "发现身份被冒用",
  "调查手机号与网贷异常",
  "识破伪造证据漏洞",
  "搜集关键证据",
  "布局让反派自曝",
  "通过法律与舆论反击"
]
```

---

## 三、人物小传结构设计

建议表名：`outline_character_profile`

### 3.1 字段表

| 字段名 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| character_id | string | 是 | 人物唯一 ID |
| book_id | string | 是 | 所属书 ID |
| name | string | 是 | 人物名 |
| role_type | string | 是 | 角色类型 |
| role_position | string | 是 | 定位 |
| tags | array[string] | 是 | 标签 |
| image_desc | string | 否 | 外形描述 |
| personality | string | 是 | 性格 |
| background | string | 否 | 背景 |
| key_experiences | array[string] | 是 | 关键经历 |
| strengths | array[string] | 否 | 优点 |
| weaknesses | array[string] | 否 | 缺点 |
| emotional_arc | array[string] | 否 | 情感变化 |
| final_outcome | string | 否 | 最终结局 |

### 3.2 `role_type` 推荐枚举

建议统一以下角色类型：

- protagonist
- antagonist
- male_lead
- female_lead
- ally
- guardian
- catalyst
- victim
- authority
- parent

---

## 四、章节剧情卡 Schema

建议表名：`outline_chapter_card`

章节剧情卡是整套系统最核心的中间层，用于连接：

- 梗概模板
- 正文 Chunk
- 检索系统
- 生成系统

### 4.1 字段表

| 字段名 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| chapter_card_id | string | 是 | 章节卡唯一 ID |
| book_id | string | 是 | 所属书 ID |
| chapter_no | int | 是 | 章节号 |
| stage | string | 是 | 所属阶段：起/承/转/合 |
| stage_index | int | 否 | 阶段顺序 |
| title_hint | string | 否 | 章节短标题 |
| plot_summary | string | 是 | 本章剧情摘要 |
| article_emotion | array[string] | 是 | 文章情绪 |
| reader_emotion | array[string] | 是 | 读者情绪 |
| pacing | string | 是 | 本章节奏 |
| chapter_function | string | 是 | 本章叙事功能 |
| conflict_type | array[string] | 是 | 冲突类型 |
| key_events | array[string] | 是 | 本章关键事件 |
| key_characters | array[string] | 是 | 本章核心人物 |
| scene_list | array[string] | 否 | 本章主要场景 |
| evidence_list | array[string] | 否 | 本章涉及证据 |
| hook_type | string | 否 | 钩子类型 |
| hook_strength | string | 否 | 钩子强度 |
| input_status | string | 否 | 映射状态 |
| mapped_chunk_ids | array[string] | 否 | 对应正文 Chunk ID |
| next_chapter_expectation | string | 否 | 下一章预期推进 |
| notes | string | 否 | 备注 |

### 4.2 核心字段规范

#### 4.2.1 `stage`

建议固定枚举：

- 起
- 承
- 转
- 合

#### 4.2.2 `chapter_function`

建议统一使用以下枚举之一：

- 开场指控
- 危机降临
- 初步怀疑
- 主角受压
- 初次反击
- 证据发现
- 调查推进
- 冲突升级
- 核心反转触发
- 关键证据成型
- 布局设局
- 公开对峙
- 真相揭露
- 反派崩溃
- 舆论反转
- 法律推进
- 名誉恢复
- 情感切断
- 结局收束
- 新生开启

#### 4.2.3 `conflict_type`

支持多选，建议统一标签集合：

- 身份冒用
- 诬陷栽赃
- 婚恋背叛
- 婆媳压迫
- 社交舆论攻击
- 财产争夺
- 生育危机
- 身世疑点
- 法律反击
- 公开打脸
- 情感对峙
- 职场影响
- 征信危机
- 证据攻防
- 关系决裂

#### 4.2.4 `pacing`

建议固定为：

- 慢
- 中慢
- 中速
- 中快
- 快
- 爆发

#### 4.2.5 `hook_type`

建议枚举：

- 悬念钩子
- 证据钩子
- 情绪钩子
- 反转钩子
- 危机钩子
- 关系钩子
- 舆论钩子
- 法律钩子
- 收束钩子

### 4.3 JSON Schema

```json
{
  "type": "object",
  "required": [
    "chapter_card_id",
    "book_id",
    "chapter_no",
    "stage",
    "plot_summary",
    "article_emotion",
    "reader_emotion",
    "pacing",
    "chapter_function",
    "conflict_type",
    "key_events",
    "key_characters"
  ],
  "properties": {
    "chapter_card_id": { "type": "string" },
    "book_id": { "type": "string" },
    "chapter_no": { "type": "integer" },
    "stage": {
      "type": "string",
      "enum": ["起", "承", "转", "合"]
    },
    "stage_index": { "type": "integer" },
    "title_hint": { "type": "string" },
    "plot_summary": { "type": "string" },
    "article_emotion": {
      "type": "array",
      "items": { "type": "string" }
    },
    "reader_emotion": {
      "type": "array",
      "items": { "type": "string" }
    },
    "pacing": {
      "type": "string",
      "enum": ["慢", "中慢", "中速", "中快", "快", "爆发"]
    },
    "chapter_function": { "type": "string" },
    "conflict_type": {
      "type": "array",
      "items": { "type": "string" }
    },
    "key_events": {
      "type": "array",
      "items": { "type": "string" }
    },
    "key_characters": {
      "type": "array",
      "items": { "type": "string" }
    },
    "scene_list": {
      "type": "array",
      "items": { "type": "string" }
    },
    "evidence_list": {
      "type": "array",
      "items": { "type": "string" }
    },
    "hook_type": { "type": "string" },
    "hook_strength": {
      "type": "string",
      "enum": ["低", "中", "高"]
    },
    "input_status": {
      "type": "string",
      "enum": ["unmapped", "partially_mapped", "mapped"]
    },
    "mapped_chunk_ids": {
      "type": "array",
      "items": { "type": "string" }
    },
    "next_chapter_expectation": { "type": "string" },
    "notes": { "type": "string" }
  }
}
```

---

## 五、正文 Chunk 标签规范

建议表名：`body_chunk`

### 5.1 Chunk 分层建议

#### 一级 Chunk（L1）

- 类型：场景级 / 事件级大块
- 建议长度：300–800 字
- 作用：对应章节剧情卡，提供整段叙事参考

#### 二级 Chunk（L2）

- 类型：桥段级 / 功能级小块
- 建议长度：120–300 字
- 作用：用于精细检索、仿写、风格迁移

### 5.2 字段表

| 字段名 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| chunk_id | string | 是 | Chunk 唯一 ID |
| book_id | string | 是 | 所属书 ID |
| chapter_no | int | 是 | 所属章节 |
| chunk_level | string | 是 | L1 或 L2 |
| parent_chunk_id | string | 否 | 二级块对应一级块 ID |
| start_pos | int | 否 | 起始位置 |
| end_pos | int | 否 | 结束位置 |
| chunk_text | string | 是 | 原文内容 |
| chunk_summary | string | 是 | 片段摘要 |
| event_tag | array[string] | 是 | 事件标签 |
| narrative_function | string | 是 | 叙事功能 |
| conflict_type | array[string] | 是 | 冲突类型 |
| emotion_tag | array[string] | 是 | 文本情绪 |
| reader_effect_tag | array[string] | 是 | 读者体验 |
| pacing_tag | string | 是 | 节奏 |
| style_tag | array[string] | 否 | 文风标签 |
| character_tag | array[string] | 是 | 涉及人物 |
| dominant_character | string | 否 | 主导人物 |
| relation_state | array[string] | 否 | 人物关系状态 |
| scene_tag | array[string] | 否 | 场景标签 |
| time_state | string | 否 | 现实/回忆/插叙/倒叙 |
| dialogue_density | string | 否 | 对话密度 |
| evidence_tag | array[string] | 否 | 证据元素 |
| hook_tag | array[string] | 否 | 钩子标签 |
| mapped_chapter_card_id | string | 是 | 对应章节剧情卡 ID |
| mapped_outline_event | array[string] | 否 | 对应主线事件 |
| prev_chunk_id | string | 否 | 上一块 ID |
| next_chunk_id | string | 否 | 下一块 ID |
| vector_ready | boolean | 否 | 是否已向量化 |
| quality_score | number | 否 | 质量分数 |

### 5.3 标签集合规范

#### 5.3.1 `event_tag`

建议固定如下标签集合：

- 收到指控
- 遭遇羞辱
- 被迫离开
- 线索发现
- 怀疑加深
- 调查取证
- 身份异常
- 证据对比
- 不在场证明
- 社交舆论攻击
- 职场受波及
- 监控调取
- 证据锁定
- 主角布局
- 三方对峙
- 宴会入场
- 证据公开
- 反派狡辩
- 反派崩溃
- 真相自曝
- 警方立案
- 舆论反转
- 财产返还
- 最后通话
- 关系切断
- 新生开启
- 生产危机
- 孩子身世疑点
- 关键信物揭示
- 报案咨询
- 法律制裁

#### 5.3.2 `narrative_function`

建议固定以下枚举：

- 铺垫
- 指控
- 受压
- 怀疑
- 调查
- 证据形成
- 试探
- 设局
- 对峙
- 揭露
- 打脸
- 崩溃
- 追责
- 反转
- 收束
- 新生

#### 5.3.3 `emotion_tag`

建议统一如下标签：

- 冷静
- 压抑
- 紧张
- 不安
- 困惑
- 疏离
- 心寒
- 愤怒
- 决绝
- 冰冷
- 疲惫
- 释然
- 温暖
- 希望
- 羞辱
- 绝望
- 坚定
- 悬疑
- 讽刺
- 爽感

#### 5.3.4 `reader_effect_tag`

建议统一如下标签：

- 好奇
- 疑惑
- 揪心
- 愤怒
- 不公感
- 憋闷
- 期待反击
- 解气
- 紧张期待
- 释然
- 畅快
- 心疼主角
- 厌恶反派
- 毛骨悚然
- 豁然开朗
- 对新关系期待

#### 5.3.5 `relation_state`

建议统一如下标签：

- 前任对立
- 婚姻破裂
- 母子依附
- 闺蜜支持
- 被误解
- 暂时合作
- 守护者介入
- 公开决裂
- 情感切断
- 缓慢靠近
- 信任建立

#### 5.3.6 `scene_tag`

建议统一如下标签：

- 机场
- 家中
- 公寓
- 派出所
- 咖啡厅
- 星巴克
- 医院
- 产房
- 走廊
- 公司
- 电梯
- 小区
- 便利店
- 银行
- 宴会厅
- 订婚宴现场
- 电话沟通
- 网络舆论空间

#### 5.3.7 `time_state`

固定取值：

- 现实
- 回忆
- 插叙
- 倒叙

#### 5.3.8 `dialogue_density`

固定取值：

- 低
- 中
- 高

#### 5.3.9 `evidence_tag`

建议统一如下标签：

- 短信截图
- 微博发帖
- 通话记录
- 手机号记录
- 出入境记录
- 合影证明
- 银行监控
- 人脸比对
- 网贷记录
- 账户流水
- 身份证复印件
- 医保卡记录
- 监控截图
- 房卡记录
- 酒液检测报告
- 律师意见
- 报警回执
- 正式笔录
- 长微博澄清

### 5.4 正文 Chunk JSON Schema

```json
{
  "type": "object",
  "required": [
    "chunk_id",
    "book_id",
    "chapter_no",
    "chunk_level",
    "chunk_text",
    "chunk_summary",
    "event_tag",
    "narrative_function",
    "conflict_type",
    "emotion_tag",
    "reader_effect_tag",
    "pacing_tag",
    "character_tag",
    "mapped_chapter_card_id"
  ],
  "properties": {
    "chunk_id": { "type": "string" },
    "book_id": { "type": "string" },
    "chapter_no": { "type": "integer" },
    "chunk_level": {
      "type": "string",
      "enum": ["L1", "L2"]
    },
    "parent_chunk_id": { "type": "string" },
    "start_pos": { "type": "integer" },
    "end_pos": { "type": "integer" },
    "chunk_text": { "type": "string" },
    "chunk_summary": { "type": "string" },
    "event_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "narrative_function": { "type": "string" },
    "conflict_type": {
      "type": "array",
      "items": { "type": "string" }
    },
    "emotion_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "reader_effect_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "pacing_tag": {
      "type": "string",
      "enum": ["慢", "中慢", "中速", "中快", "快", "爆发"]
    },
    "style_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "character_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "dominant_character": { "type": "string" },
    "relation_state": {
      "type": "array",
      "items": { "type": "string" }
    },
    "scene_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "time_state": {
      "type": "string",
      "enum": ["现实", "回忆", "插叙", "倒叙"]
    },
    "dialogue_density": {
      "type": "string",
      "enum": ["低", "中", "高"]
    },
    "evidence_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "hook_tag": {
      "type": "array",
      "items": { "type": "string" }
    },
    "mapped_chapter_card_id": { "type": "string" },
    "mapped_outline_event": {
      "type": "array",
      "items": { "type": "string" }
    },
    "prev_chunk_id": { "type": "string" },
    "next_chunk_id": { "type": "string" },
    "vector_ready": { "type": "boolean" },
    "quality_score": { "type": "number" }
  }
}
```

---

## 六、关联关系规范

建议采用如下关联结构：

```text
book
→ chapter_card
→ body_chunk
```

推荐层级关系：

```text
book_id = novel_001
  ├── chapter_card_id = novel_001_ch01
  │     ├── L1 chunk A
  │     │     ├── L2 chunk A1
  │     │     ├── L2 chunk A2
  │     ├── L1 chunk B
  │           ├── L2 chunk B1
  ├── chapter_card_id = novel_001_ch02
```

---

## 七、命名规范

### 7.1 `book_id`

```text
novel_001
novel_002
```

### 7.2 `chapter_card_id`

```text
novel_001_ch01
novel_001_ch02
```

### 7.3 `chunk_id`

```text
novel_001_ch08_l1_01
novel_001_ch08_l2_03
```

### 7.4 `character_id`

```text
novel_001_char_001
novel_001_char_002
```

---

## 八、最小可用版本建议

如果当前阶段需要先快速落地，建议优先保留最小字段集。

### 8.1 梗概模板最小字段

- book_id
- trope_list
- core_conflict
- mainline_events
- character_profiles
- chapter_cards

### 8.2 章节剧情卡最小字段

- chapter_card_id
- chapter_no
- stage
- plot_summary
- article_emotion
- reader_emotion
- pacing
- chapter_function
- key_events
- key_characters

### 8.3 正文 Chunk 最小字段

- chunk_id
- chapter_no
- chunk_level
- chunk_text
- chunk_summary
- event_tag
- narrative_function
- emotion_tag
- reader_effect_tag
- pacing_tag
- character_tag
- mapped_chapter_card_id

---

## 九、推荐使用流程

推荐整体流程如下：

1. 将输入梗概解析为统一 `outline_book`
2. 自动生成每章 `outline_chapter_card`
3. 对正文进行两级切分
4. 为每个正文 Chunk 打标签
5. 将正文 Chunk 映射到章节剧情卡
6. 新梗概输入时，先检索相似书级母题
7. 再检索相似章节剧情卡
8. 最后召回对应正文 Chunk
9. 给大模型提供：
   - 1 个一级 Chunk 作为结构参考
   - 2–3 个二级 Chunk 作为桥段与语言参考

---

## 十、附：可复制模板骨架

### 10.1 梗概模板骨架

```json
{
  "book_id": "",
  "title": "",
  "world_setting": "",
  "trope_list": [],
  "core_conflict": "",
  "story_background": "",
  "opening_conflict": "",
  "protagonist_profile": "",
  "mainline_events": [],
  "ending_summary": "",
  "one_line_hook": "",
  "genre_tags": [],
  "style_tags": [],
  "character_profiles": [],
  "stage_outline": [],
  "chapter_cards": []
}
```

### 10.2 章节剧情卡骨架

```json
{
  "chapter_card_id": "",
  "book_id": "",
  "chapter_no": 0,
  "stage": "",
  "stage_index": 0,
  "title_hint": "",
  "plot_summary": "",
  "article_emotion": [],
  "reader_emotion": [],
  "pacing": "",
  "chapter_function": "",
  "conflict_type": [],
  "key_events": [],
  "key_characters": [],
  "scene_list": [],
  "evidence_list": [],
  "hook_type": "",
  "hook_strength": "",
  "input_status": "",
  "mapped_chunk_ids": [],
  "next_chapter_expectation": "",
  "notes": ""
}
```

### 10.3 正文 Chunk 骨架

```json
{
  "chunk_id": "",
  "book_id": "",
  "chapter_no": 0,
  "chunk_level": "",
  "parent_chunk_id": "",
  "start_pos": 0,
  "end_pos": 0,
  "chunk_text": "",
  "chunk_summary": "",
  "event_tag": [],
  "narrative_function": "",
  "conflict_type": [],
  "emotion_tag": [],
  "reader_effect_tag": [],
  "pacing_tag": "",
  "style_tag": [],
  "character_tag": [],
  "dominant_character": "",
  "relation_state": [],
  "scene_tag": [],
  "time_state": "",
  "dialogue_density": "",
  "evidence_tag": [],
  "hook_tag": [],
  "mapped_chapter_card_id": "",
  "mapped_outline_event": [],
  "prev_chunk_id": "",
  "next_chunk_id": "",
  "vector_ready": false,
  "quality_score": 0
}
```

---

## 十一、文档结论

本规范的核心目标不是单纯“把梗概存起来”或“把正文切开”，而是建立一套可控的小说数据结构，使系统能够实现：

- 相似母题检索
- 相似章节功能检索
- 相似桥段片段检索
- 梗概到正文的稳定映射
- 用结构化方式向大模型提供高质量参考上下文

当梗概模板、章节剧情卡、正文 Chunk 三层结构全部建立后，系统就可以从“模糊召回正文”升级为：

**相似母题 → 相似章节功能 → 相似桥段片段 → 控制生成**

这将显著提升生成小说与爆款小说之间在结构、桥段、情绪与节奏上的相似度。
