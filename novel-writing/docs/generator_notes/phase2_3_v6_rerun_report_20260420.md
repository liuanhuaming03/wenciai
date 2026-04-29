# Phase 2 / Phase 3 v6.0 重跑记录

日期：2026-04-20  
对应计划：[phase2_3_v6_plan.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/generator_notes/phase2_3_v6_plan.md)

## 1. 本轮重跑范围

本轮按 `phase2_3_v6_plan.md` 完成了两部分工作：

1. 规则层 v6 重定义并重跑 `phase1 / phase2 / phase3`
2. LLM 层改为 `pairwise K=3` 架构并做全量快速验证

本轮涉及的脚本改动落在：

- `system/pipeline/phase1_build_reference.py`
- `system/pipeline/phase2_feature_validation.py`
- `system/pipeline/phase3_build_scorer.py`
- `system/pipeline/phase1_pairwise_features.py`（新增）

## 2. 本轮实际执行方式

### 2.1 规则层

已按 v6 定义重提规则特征，输出目录为：

- [outputs/phase1/v6](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v6)

本轮规则层总特征数为 `22` 个：

- 原有 `P01-P13`
- 信息密度 `I1-I4`
- 结构层 `S01-S03`
- AI 病症层只保留 `A01 / A04`

其中 `A02 / A03 / A05` 已按 v6 计划彻底放弃，不再进入本轮特征矩阵。

### 2.2 传统 LLM 打分层

`phase2.v6` 仍临时沿用了 v5 的 `L01-L05` 聚合结果，只用于验证“旧打分架构是否仍然失败”，对应文件为：

- [outputs/phase1/v5/llm_features_r1_joint/llm_feature_agg.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v5/llm_features_r1_joint/llm_feature_agg.csv)

这部分不是 v6 的重点，只是为了让 `phase2.v6` 在最终结论里继续明确地把旧 LLM 架构排除掉。

### 2.3 Pairwise 层

v6 新增了联合五维的 pairwise 脚本，采用：

- 模型：`deepseek`
- 比较次数：`K=3`
- 五个维度联合一条请求返回 `PW01-PW05`
- 全量样本：`678` 篇（爆款 `513`，AI `165`）
- 总比较行数：`2034`
- 成功数：`2034 / 2034`

输出目录为：

- [outputs/phase1/v6/pairwise_k3_full](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v6/pairwise_k3_full)

核心文件：

- [pairwise_raw.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v6/pairwise_k3_full/pairwise_raw.csv)
- [pairwise_agg.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v6/pairwise_k3_full/pairwise_agg.csv)
- [pairwise_summary.json](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v6/pairwise_k3_full/pairwise_summary.json)

## 3. 本轮产出目录

### Phase 2 v6.0

- [outputs/phase2/phase2.v6](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v6)

核心文件：

- [phase2_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v6/phase2_analysis_report.md)
- [phase2_validation_results.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v6/phase2_validation_results.csv)
- [phase2_candidate_features.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v6/phase2_candidate_features.csv)

### Phase 3 v6.0

- [outputs/phase3/phase3.v6](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v6)

核心文件：

- [phase3_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v6/phase3_analysis_report.md)
- [phase3_feature_weights.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v6/phase3_feature_weights.csv)
- [phase3_scores.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v6/phase3_scores.csv)
- [phase3_summary.json](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v6/phase3_summary.json)

## 4. Phase 2 v6.0 结果概览

本轮 `Phase 2 v6.0` 总结：

- 总特征数：`27`
- 显著特征数：`19`
- 入选 `Phase 3` 的特征数：`15`
- 规则层入选：`15`
- 传统 LLM 打分层入选：`0`

和 v5 对比：

- 总特征数：`30 -> 27`
- 显著特征数：`21 -> 19`
- 入选特征数：`14 -> 15`

v6 的真实变化不是“大幅扩容”，而是：

- 删掉了 3 个已确认错误的病症指标：`A02 / A03 / A05`
- 在规则层里新增了 1 个真正入选的新指标：`I3`

也就是说，v6 的规则层结果更像一次**收缩后的小幅净扩容**。

## 5. 规则层逐项结果

### 5.1 真正成功的项：I3 最终入选

`I3_narrative_turn_density` 本轮结果：

- 爆款均值：`0.0681`
- AI 均值：`0.0215`
- delta：`-0.3206`
- 成功入选 `Phase 3`

需要诚实说明的一点是：  
这次 `I3` 的 delta 并没有达到计划里“理想状态”的 `<= -0.4`，它只是稳定地过了本轮实际使用的 `0.3` 门槛。

所以 `I3` 的结论应该写成：

**v6 最终让 I3 进入了评分器，但更接近“门槛调整后正式纳入”，而不是“信号大幅增强”。**

### 5.2 I2 摆脱了零值区，但仍未过线

`I2_action_inertia_ratio` 本轮结果：

- 爆款均值：`0.0260`
- AI 均值：`0.0296`
- delta：`+0.2086`
- 未入选

和 v5 最大的区别是：

- v5 是两组都几乎 `0`
- v6 已经不再是完全零值特征

这说明 v6 对 `I2` 的重写是有意义的，它至少把特征从“完全无效”拉到了“有值、方向也对”的状态。  
但问题也很明确：

- 效应量还不够，距离 `+0.3` 仍有明显差距

因此 `I2` 的定位是：

**从“完全失败”变成了“初步建立，但区分力仍不足”。**

### 5.3 P10 方向修正成功，但强度仍不够

`P10_strong_verb_density` 在 v5 里是明显错方向；  
v6 改成“反击词章节集中度方差”后，结果变成：

- 爆款均值：`0.5096`
- AI 均值：`0.3071`
- delta：`-0.2125`

这说明：

- 方向终于翻回来了
- 理论假设是对的
- 但效应量还不足以入选

所以 `P10` 本轮不是失败，而是：

**方向修正成功，但还不够强。**

### 5.4 明确失败的项：S01 / S03

`S01_opening_hook_strength`：

- 爆款均值：`0.2212`
- AI 均值：`0.3139`
- delta：`+0.1629`
- 方向仍错

`S03_suppress_counter_density`：

- 爆款均值：`0.00461`
- AI 均值：`0.00491`
- delta：`+0.1697`
- 方向仍错

这两个结果说明，v6 对 `S01 / S03` 的重新定义没有成功建立出爆款更高的信号。

其中：

- `S01` 依然更像在抓 AI 的“显性开篇钩子堆砌”
- `S03` 的“压制后短对话反击”逻辑还没有转化为稳定的爆款优势特征

### 5.5 明确失败的项：A01 / A04

`A01_dialogue_tag_density`：

- 爆款均值：`0.00252`
- AI 均值：`0.00112`
- delta：`-0.0430`
- 方向反了

`A04_uplift_density`：

- 爆款均值：`0.02793`
- AI 均值：`0.01969`
- delta：`-0.0416`
- 方向反了

这意味着 v6 的两个“AI 病症修复项”都没有成功，结论非常直接：

- `A01` 改成“对话段内密度”后并没有抓到 AI 更高
- `A04` 扩词表后也没有形成 AI 高于爆款的稳定特征

换句话说：

**A01 / A04 在本轮里不仅没增强，反而更明确地说明当前定义不成立。**

## 6. Phase 3 v6.0 结果

本轮 `Phase 3 v6.0` 总结：

- 入选特征总数：`15`
- 规则层入选：`15`
- Pairwise / 传统 LLM 层入选：`0`
- 爆款均分：`72.14`
- AI 均分：`30.13`
- 爆款中位数：`75.00`
- AI 中位数：`30.00`

这说明 v6 的最终评分器仍然是**纯规则层**，并且整体分离度与 v5 基本处在同一稳定区间：

- v5：爆款 `72.62` / AI `30.00`
- v6：爆款 `72.14` / AI `30.13`

它没有明显变差，也没有因为新增 `I3` 而出现大幅跃升。

### 6.1 v6 最终入选的 15 个规则特征

- `P04_monologue_ratio`
- `P08_top10_repeat_ratio`
- `P02_paragraph_len_std`
- `P01_sentence_avg_len`
- `P12_question_ratio`
- `I4_plot_progress_density`
- `P06_pos_emotion_density`
- `P05_redup_density`
- `P07_neg_emotion_density`
- `P03_para_sentence_std`
- `S02_ending_hook_strength`
- `I1_fact_anchor_density`
- `I3_narrative_turn_density`
- `P09_first_person_density`
- `P11_exclaim_ratio`

相比 v5，唯一新增入选的是：

- `I3_narrative_turn_density`

### 6.2 v6 权重最高的特征

本轮前 8 个主导权重仍然集中在旧基线规则层：

| 特征 | 权重 |
| --- | ---: |
| `P04` | `0.181` |
| `P08` | `0.167` |
| `P01` | `0.133` |
| `I4` | `0.108` |
| `P05` | `0.092` |
| `P02` | `0.054` |
| `P12` | `0.046` |
| `P06` | `0.040` |

新入选的 `I3` 权重为：

- `0.0239`

说明它已经成为有效维度，但还不是主导特征。

## 7. Pairwise K=3 全量验证结果

这是 v6 最关键的新尝试，也是本轮最明确的失败结论。

### 7.1 运行结果

- 总比较行数：`2034`
- 成功数：`2034`
- 聚合后文章数：`678`

五个维度的中位胜率如下：

| 维度 | 爆款中位胜率 | AI 中位胜率 | 平均 item std | 是否通过 |
| --- | ---: | ---: | ---: | --- |
| `PW01` 爽感节奏 | `0.667` | `0.667` | `0.400` | 否 |
| `PW02` 人物真实感 | `0.333` | `0.333` | `0.298` | 否 |
| `PW03` 对话质感 | `0.667` | `0.667` | `0.304` | 否 |
| `PW04` 视角代入感 | `0.667` | `0.667` | `0.386` | 否 |
| `PW05` 细节有效性 | `0.333` | `0.667` | `0.339` | 否 |

验收标准要求：

- 爆款胜率中位数 `> 0.5`
- AI 胜率中位数 `< 0.3`
- 平均稳定性 `< 0.2`

结果是：

- 五个维度无一满足
- 多个维度里爆款和 AI 中位数完全一样
- 所有维度的稳定性都明显差于要求

### 7.2 合成后结果更差

按 `pairwise_score_mean` 聚合后：

- 爆款组中位数：`46.67`
- AI 组中位数：`53.33`

也就是说，pairwise 合成结果不仅没有把爆款放得更高，反而让 **AI 组中位数更高**。

这说明 v6 计划里“比较判断比打分更诚实”的假设，在当前 `DeepSeek + 当前 prompt + 当前采样方式` 这一组合下，没有成立。

### 7.3 对 pairwise 的实际判断

这轮 pairwise 的结论不能写成“还差一点”，而应该写成：

**全量 K=3 验证已经明确失败。**

失败原因可能来自三层：

1. `DeepSeek` 仍然没有形成稳定的番茄爆款比较判断能力
2. `K=3` 的参照采样太稀，单篇波动过大
3. “爆款 vs 爆款” 的内部比较本身就不满足计划里设想的验收逻辑，导致爆款中位数不一定天然大于 `0.5`

但无论原因来自哪一层，工程结论都一样：

- 当前 pairwise 结果不能进入 `Phase 3 v6.0`
- v6 最终评分器仍应保持纯规则层

## 8. 本轮最终结论

如果把 v6 拆开看，它的结果可以概括成三句话：

1. **规则层有局部成功：`I3` 最终进入评分器，`I2 / P10` 也从“完全无效”推进到了“方向基本对但仍偏弱”。**
2. **结构重定义项 `S01 / S03` 和 AI 病症项 `A01 / A04` 本轮都没有成立。**
3. **pairwise K=3 全量验证后明确失败，因此 v6 最终仍然只能落在纯规则层评分器。**

所以 v6 的真实定位不是“完成 LLM 层重建”，而是：

**在规则层做了一次诚实的收缩与复核，新增 `I3`，同时用全量实验把 pairwise 这条路也验证掉了。**

## 9. 一句话结论

**v6 最终完成了两件事：规则层把 `I3` 真正纳入评分器，使可用规则特征从 `14` 增加到 `15`；同时通过 `2034` 次全量 pairwise 比较，明确证明当前 DeepSeek 的比较架构也无法形成可用的番茄爆款 LLM 层。最终 `phase3.v6` 仍应视为纯规则层评分器，分离度稳定，但没有达成计划中“规则层显著扩容 + Pairwise 层建立”的目标。**
