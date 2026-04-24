# 当前评分规则与标准定义（从 Phase 2 开始）

日期：2026-04-13  
适用范围：当前工作区内已落地的 `Phase 2 / Phase 3` 流程，重点覆盖 **v2.0 当前实际生效版本**

## 1. 这份文档的定位

这份文档不是实验背景介绍，而是当前评分体系的“定义手册”。  
目标是把从 `Phase 2` 开始的规则说清楚，包括：

1. 当前有哪些特征参与验证
2. 特征怎样被判定“有效”
3. 特征怎样进入 `Phase 3`
4. `Phase 3` 怎样从特征接近度算成最终分数
5. 当前哪些规则只是“计划中”，哪些已经真正落地

---

## 2. 当前版本结论先行

如果只看当前已经跑通并可直接使用的版本：

- 当前真正可用的版本是：`phase2.v2 + phase3.v2`
- 当前真正生效的是：**纯规则层评分器**
- 当前还没有正式启用：**LLM 层综合评分**
- 当前已经废弃：旧 `R15_d5_info_density_penalty`
- 当前信息密度维度中真正生效的只有：`I3_narrative_turn_density`

所以当前最准确的定义是：

> **当前评分器是一个基于 Phase 2 v2.0 筛选后的规则特征、并在 Phase 3 v2.0 中完成稳健尺度校准的“爆款参照系接近度评分器”。**

---

## 3. Phase 2 的任务定义

`Phase 2` 的作用不是直接给小说打分，而是：

1. 验证特征是否真能区分“爆款”与“AI 生成”
2. 剔除无效特征、错误方向特征、冗余特征
3. 产出可以进入 `Phase 3` 的候选特征集合

换句话说，`Phase 2` 是 **特征验收层**。

---

## 4. Phase 2 当前纳入验证的特征集合

当前 `Phase 2 v2.0` 总共验证 `23` 个特征，分为两层。

### 4.1 规则特征（18 个）

- `R01_sentence_avg_len`
- `R02_para_avg_sentences`
- `R03_dialogue_ratio`
- `R04_redup_density`
- `R05_pos_emotion_density`
- `R05_neg_emotion_density`
- `R06_exclaim_ratio`
- `R07_question_ratio`
- `R08_first_person_density`
- `R09_chapter_rhythm_std`
- `R10_verb_density`
- `R11_monologue_ratio`
- `R12_paragraph_len_std`
- `R13_top10_repeat_ratio`
- `R14_character_mention_density`
- `I1_fact_anchor_density`
- `I2_action_inertia_ratio`
- `I3_narrative_turn_density`

### 4.2 LLM 特征（5 个）

- `L01`
- `L02`
- `L03`
- `L04`
- `L05`

---

## 5. Phase 2 的统计检验标准

当前 `Phase 2` 的基础统计流程是：

1. 对每个特征分别取：
   - 爆款组
   - AI 生成组
2. 进行 `Mann-Whitney U` 检验
3. 对所有特征的 `p_value` 做 `FDR BH` 校正
4. 计算效应量 `Cliff's delta`

### 5.1 当前核心统计字段

每个特征都会产出以下关键字段：

- `bestseller_mean`
- `ai_mean`
- `median_bestseller`
- `median_ai`
- `mw_statistic`
- `p_value`
- `p_value_fdr_bh`
- `cliffs_delta_ai_minus_bestseller`
- `effect_magnitude`
- `significant_fdr_0_05`

### 5.2 当前显著性标准

当前要先满足：

- `FDR p < 0.05`

### 5.3 当前效应量标准

当前还要满足：

- `|Cliff's delta| >= 0.3`

在当前脚本里，这个门槛写成：

```text
keep_initial = significant_fdr_0_05 AND abs_cliffs_delta >= 0.3
```

这意味着：

- 仅仅“统计显著”还不够
- 还必须有足够的实际区分力

---

## 6. Cliff's delta 的方向定义

当前系统使用的是：

```text
cliffs_delta_ai_minus_bestseller
```

含义是：

- `delta > 0`：AI 组整体高于爆款组
- `delta < 0`：爆款组整体高于 AI 组

所以在解读时：

- 对于“爆款应该更高”的正向特征，理想方向是 `delta < 0`
- 对于“AI 应该更高”的负向特征，理想方向是 `delta > 0`

---

## 7. 效应量等级划分标准

当前脚本里的 `Cliff's delta` 分级标准是：

- `< 0.147`：`negligible`
- `< 0.33`：`small`
- `< 0.474`：`medium`
- `>= 0.474`：`large`

不过需要注意：

> 在当前 `Phase 2 v2.0` 的实际入选逻辑里，真正决定是否进入下一轮的不是这个文字标签，而是 `|delta| >= 0.3`。

也就是说：

- `small` 里一部分特征仍可能入选
- 但 `negligible` 基本不会入选

---

## 8. Phase 2 的方向性约束

在统计显著和效应量通过之后，当前系统还会做 **人工规则型方向校验**。

### 8.1 信息密度相关特征的方向约束

#### `I1_fact_anchor_density`

预期方向：

- 爆款更高
- 所以必须 `delta < 0`

如果 `delta >= 0`，会被标记为：

```text
wrong_direction_bestseller_should_be_higher
```

#### `I3_narrative_turn_density`

预期方向同样是：

- 爆款更高
- 必须 `delta < 0`

否则同样剔除。

#### `I2_action_inertia_ratio`

这是负向特征，预期方向是：

- AI 更高
- 必须 `delta > 0`

如果 `delta <= 0`，会被标记为：

```text
wrong_direction_ai_should_be_higher
```

---

## 9. LLM 特征的额外验收标准

`L01-L05` 不仅要通过统计标准，还要通过额外的 LLM 验收规则。

### 9.1 当前 LLM 层的验收条件

某个 `L` 特征要想进入 `Phase 3`，当前要求至少满足：

1. `delta < 0`
   - 即爆款得分必须高于 AI
2. `|delta| >= 0.3`
   - 必须有实际区分力
3. `median_bestseller <= 7.5`
   - 避免天花板效应
4. 平均重复标准差 `< 1.5`
   - 当前脚本使用 `avg_repeat_std`

只要不满足，就会被标记为：

```text
llm_acceptance_failed
```

### 9.2 当前 LLM 层的实际状态

虽然本轮 Prompt 已经重写，但当前实际结果是：

- `L01-L05` 全部没有通过验收
- 所以当前 `Phase 3 v2.0` 中：
  - `selected_llm_feature_count = 0`

因此当前版本 **没有启用 LLM 层综合评分**。

---

## 10. 冗余特征剔除规则

即使某些特征都通过了显著性和方向校验，当前系统还会再做一层：

- **相关性冗余剔除**

### 10.1 当前冗余阈值

若两个已通过初筛的特征相关系数满足：

```text
abs(corr) >= 0.85
```

则只保留排序更靠前的那个。

### 10.2 当前排序依据

优先级由以下顺序决定：

1. `abs_cliffs_delta` 更高优先
2. `p_value_fdr_bh` 更小优先

被冗余剔除的特征会标记为：

```text
high_corr_with_{feature}
```

---

## 11. Phase 2 当前“正式入选”定义

一个特征当前要进入 `Phase 3`，必须同时满足：

1. `FDR p < 0.05`
2. `|delta| >= 0.3`
3. 方向符合该特征定义
4. 若是 LLM 特征，还要满足 LLM 额外验收标准
5. 不被高相关冗余剔除

最终会写入字段：

```text
selected_for_phase3 = True
```

并同时写入：

```text
selected_layer = rule / llm
```

---

## 12. 当前 Phase 2 v2.0 的实际入选结果

当前 `phase2.v2` 一共入选 `10` 个特征，全部来自规则层：

- `R11_monologue_ratio`
- `R13_top10_repeat_ratio`
- `R12_paragraph_len_std`
- `R01_sentence_avg_len`
- `I3_narrative_turn_density`
- `R08_first_person_density`
- `R05_pos_emotion_density`
- `R04_redup_density`
- `R05_neg_emotion_density`
- `R10_verb_density`

当前未入选但常被关注的特征：

- `R09_chapter_rhythm_std`
- `I1_fact_anchor_density`
- `I2_action_inertia_ratio`
- `R14_character_mention_density`
- `L01-L05`

---

## 13. Phase 3 的任务定义

`Phase 3` 的作用是：

1. 用 `Phase 2` 筛出的特征建立爆款参照系
2. 把“离爆款中心有多近”转成单维接近度
3. 把所有单维接近度汇总成 `0-100` 的综合分

所以 `Phase 3` 是 **评分器构建层**。

---

## 14. Phase 3 的参照系定义

当前 `Phase 3` 只用 **爆款组** 来定义每个特征的参考分布。

对每个入选特征，当前都会计算：

- `p10`
- `p25`
- `p50`
- `p75`
- `p90`
- `scale`

其中最关键的是：

- `center = p50`
- `scale = IQR / 1.35`

这里：

```text
IQR = p75 - p25
```

也就是说，当前版本已经不用普通标准差做尺度，而改成了更稳健的分位数尺度。

---

## 15. 单特征接近度定义

当前每个特征的接近度使用高斯核形式：

```text
single_feature_closeness = exp(-0.5 * ((x - center) / scale)^2)
```

性质是：

- 当样本值接近爆款中位数时，接近度接近 `1`
- 偏离越远，接近度越低
- 理论范围在 `(0, 1]`

这一步的含义是：

> 系统不再问“你像不像 AI”，而是在问“你离爆款特征中心有多近”。

---

## 16. Phase 3 权重定义

### 16.1 原始权重

当前权重的基础来源仍然是：

```text
raw_weight = abs(Cliff's delta)
```

也就是：

- 在 `Phase 2` 中区分力越强的特征
- 在 `Phase 3` 中初始权重越高

### 16.2 R09 权重上限规则

若 `R09` 入选，当前脚本会强制加上：

```text
R09 raw_weight <= 8% of total raw_weight
```

目的是避免格式残留信号重新主导评分器。

### 16.3 低贡献降权规则

当前系统还会根据 **实际接近度贡献差** 再做一次降权。

定义：

```text
contribution = mean_closeness(bestseller) - mean_closeness(ai)
```

如果某特征：

```text
contribution < 0.05
```

则其原始权重会乘以：

```text
0.4
```

然后重新归一化。

也就是说：

> 即使一个特征在 Phase 2 里统计上看起来不错，但如果它进入 Phase 3 后对两组接近度差的真实贡献很小，也会被进一步压权。

---

## 17. 规则层与 LLM 层的合成规则

当前 `Phase 3 v2.0` 的设计是双层结构：

- 规则层
- LLM 层

### 17.1 规则层分数

```text
rule_score_raw = Σ(rule_weight_i * closeness_i)
```

### 17.2 LLM 层分数

```text
llm_score_raw = Σ(llm_weight_i * closeness_i)
```

### 17.3 综合原始分

如果 LLM 层存在有效特征，则：

```text
total_raw = rule_score_raw * 0.65 + llm_score_raw * 0.35
```

如果没有有效 LLM 特征，则：

```text
total_raw = rule_score_raw
```

### 17.4 当前实际状态

由于当前 `selected_llm_feature_count = 0`，所以当前版本实际上退化为：

```text
total_raw = rule_score_raw
```

也就是说，**当前在用的评分器本质上仍然是纯规则层评分器。**

---

## 18. 线性校准规则

当前系统不会直接把 `raw_closeness * 100` 当最终分，而是再做一次线性校准。

目标是：

- 爆款中位数对齐到 `75`
- AI 中位数对齐到 `30`

当前公式：

```text
a = (best_target - ai_target) / (best_median_raw - ai_median_raw)
b = best_target - a * best_median_raw
final_score = clip(a * total_raw + b, 0, 100)
```

在当前 `phase3.v2` 中，对应参数为：

- `a = 204.98514491351332`
- `b = -72.47599074048199`

---

## 19. 当前最终分数字段定义

在当前 `phase3_scores.csv` 里，主要字段含义如下：

- `raw_closeness`
  - 校准前综合原始接近度
- `rule_raw`
  - 校准前规则层原始分
- `llm_raw`
  - 校准前 LLM 层原始分
- `rule_score`
  - `rule_raw * 100`
- `llm_score`
  - `llm_raw * 100`
- `phase3_score`
  - 校准后的最终分
- `total_score`
  - 当前等于 `phase3_score`
- `grade`
  - 当前字母等级
- `weak_dims`
  - 当前接近度最低的 3 个维度
- `version_tag`
  - 当前版本号，如 `phase3_v2.0`

---

## 20. 当前字母等级标准

当前分级规则是：

- `A`：`>= 85`
- `B`：`>= 70`
- `C`：`>= 55`
- `D`：`>= 40`
- `F`：`< 40`

这套标准目前只是评分器输出层的便捷分档，不等同于“人工质量等级”。

---

## 21. 当前最重要的版本差异

### 21.1 相比 v1，当前已经改变的部分

1. `R09` 不再因章节格式差异主导评分
2. `R15` 已被替换思路，不再作为现行特征使用
3. `Phase 3` 尺度从更脆弱的方式切到 `IQR / 1.35`
4. 增加了低贡献降权
5. 增加了规则层 / LLM 层分离结构
6. 增加了线性中位数校准

### 21.2 当前仍未完全落地的计划项

1. `I1 + I2 + I3` 还没有组合成最终 `ID_composite`
2. LLM 层虽然重写了 Prompt，但还没有正式进入总分
3. 当前真正进入评分器的信息密度代理只有 `I3`

---

## 22. 当前实际可执行的“评分标准一句话版”

如果只用一段话概括当前从 `Phase 2` 到 `Phase 3` 的规则：

> 先用 `Mann-Whitney U + FDR + Cliff's delta` 验证特征是否显著且有足够区分力，再做方向校验和高相关冗余剔除；进入 `Phase 3` 后，以爆款中位数为中心、`IQR / 1.35` 为尺度计算单特征接近度，用 `|delta|` 作为基础权重并叠加 `R09` 上限与低贡献降权，最后通过中位数校准把综合原始接近度映射到 0–100 分。

---

## 23. 当前版本最该记住的事实

1. 当前评分器的本体是 **规则层评分器**。
2. 当前 `Phase 2` 的真正硬门槛是：`FDR < 0.05` 且 `|delta| >= 0.3`。
3. 当前 `Phase 3` 的核心不是“像不像 AI”，而是“离爆款中位数有多近”。
4. 当前 LLM 层还没有真正并入最终综合分。
5. 当前最稳的强特征仍然是：
   - `R11`
   - `R13`
   - `R12`
   - `R01`

---

## 24. 当前参考文件

建议后续一起对照看的文件：

- [phase2_3_v2_plan.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/generator_notes/phase2_3_v2_plan.md)
- [phase2_3_v2_rerun_report_20260413.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/generator_notes/phase2_3_v2_rerun_report_20260413.md)
- [phase2_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v2/phase2_analysis_report.md)
- [phase3_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v2/phase3_analysis_report.md)

---

## 25. 一句话结尾

**当前从 Phase 2 开始的评分标准，已经从“看起来能区分”升级成了“有明确统计验收、方向约束、权重规则和分数校准”的一套可复用评分规范；但它目前仍是规则层主导的 v2 版，而不是最终完整版。**
