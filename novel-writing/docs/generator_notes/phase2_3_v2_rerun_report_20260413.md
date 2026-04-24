# Phase 2 / Phase 3 v2.0 重跑记录

日期：2026-04-13  
对应计划：[phase2_3_v2_plan.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/generator_notes/phase2_3_v2_plan.md)

## 1. 本轮重跑范围

本轮基于 `phase2_3_v2_plan`，围绕三类已确认问题重新执行了 v2 版特征与评分流程：

1. `R09` 章节节奏特征重算
2. 信息密度特征由旧 `R15` 改为 `I1 / I2 / I3`
3. `L01-L05` 的 LLM Prompt 改写后重新打分

对应脚本改动落在：

- `system/pipeline/phase1_build_reference.py`
- `system/pipeline/phase1_llm_features.py`
- `system/pipeline/phase2_feature_validation.py`
- `system/pipeline/phase3_build_scorer.py`

## 2. 本轮实际执行方式

### 规则层

规则特征已按 v2 版重新提取，输出目录为：

- `outputs/phase1/v2`

### LLM 层

LLM 特征已按新 Prompt 全量重跑，输出目录为：

- `outputs/phase1/v2/llm_features_r1`

本轮实际采用的是：

- `678` 篇全量文本
- `repeat = 1`
- 模型：`deepseek`

### 与原计划的一个差异

原计划建议 LLM 层做 `×3` 重复评分。  
本轮为了在当前工作时段内完成一次完整的 `phase2/phase3 v2` 重跑，先采用了 **单次评分** 跑通方向验证和评分器校准。

这意味着：

- 本轮结论可以用于判断“方向是否修正”“哪些特征能进入评分器”
- 但 **还不能把 LLM 层稳定性结论视为最终版**
- 如果后续要正式固化 v2.0，可再补一轮 `repeat=3` 的稳定性复核

## 3. 本轮产出目录

### Phase 2 v2.0

- [phase2.v2](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v2)

核心文件：

- [phase2_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v2/phase2_analysis_report.md)
- [phase2_validation_results.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v2/phase2_validation_results.csv)
- [phase2_candidate_features.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v2/phase2_candidate_features.csv)

### Phase 3 v2.0

- [phase3.v2](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v2)

核心文件：

- [phase3_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v2/phase3_analysis_report.md)
- [phase3_feature_weights.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v2/phase3_feature_weights.csv)
- [phase3_scores.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v2/phase3_scores.csv)

## 4. Phase 2 v2.0 结果概览

本轮 `Phase 2 v2.0` 总结：

- 总特征数：`23`
- 显著特征数：`14`
- 入选 `Phase 3` 的特征数：`10`
- 规则层入选：`10`
- LLM 层入选：`0`

说明这轮 v2 重跑后，评分器仍然是 **纯规则层主导**。

## 5. 三个重点问题的结果

### 5.1 R09：格式伪信号基本被打掉

这是本轮最明确的正向结果。

`R09_chapter_rhythm_std` 在 v1 和 v2 的变化如下：

| 版本 | 爆款均值 | AI 均值 | delta |
| --- | ---: | ---: | ---: |
| v1 | 22.658 | 207.242 | +0.957 |
| v2 | 404.643 | 211.558 | -0.087 |

这说明：

1. 爆款章节解析修复后，`R09` 的“极强区分力”几乎消失了
2. 之前的超强信号确实主要来自格式差异，而不是真正的节奏质量差异
3. 本轮它已经不再进入 `Phase 3`

这部分与计划判断高度一致，说明 `R09` 的伪信号问题基本被验证并清除。

### 5.2 信息密度重设计：只跑出了 I3，I1/I2 没跑出来

本轮三个新指标表现如下：

| 特征 | delta | 结果 |
| --- | ---: | --- |
| `I1_fact_anchor_density` | `+0.165` | 方向错误，未入选 |
| `I2_action_inertia_ratio` | `+0.028` | 信号过弱，未入选 |
| `I3_narrative_turn_density` | `-0.584` | 通过，成功入选 |

这意味着：

- 本轮信息密度重设计 **没有整体成功**
- 但并不是完全失败，因为 `I3` 已经跑出了一条强信号

对这三个指标的判断：

#### I1

`I1` 的方向反了，AI 反而略高于爆款。  
这通常说明当前“事实锚点”规则仍然把 AI 文中的数字、身份词、机构词也当作了有效信息推进，区分不了“信息存在”与“信息有效”。

#### I2

`I2` 几乎没有信号，说明当前“动作惰性序列”的判定太严格，或者现代言情 AI 文里这种病症并没有被当前规则命中出来。

#### I3

`I3` 是本轮信息密度改造里唯一真正跑出来的指标：

- 爆款均值：`0.201`
- AI 均值：`0.077`
- delta：`-0.584`

说明“叙事转折密度”确实能稳定地区分爆款与 AI。

### 5.3 LLM Prompt：偏差明显缩小，但方向还没翻过来

这是本轮最重要的“部分成功”项。

五个 LLM 特征在 v1 与 v2 的 delta 对比如下：

| 特征 | v1 delta | v2 delta |
| --- | ---: | ---: |
| `L05` | `+0.644` | `+0.267` |
| `L01` | `+0.296` | `+0.051` |
| `L03` | `+0.215` | `+0.087` |
| `L02` | `+0.111` | `+0.048` |
| `L04` | `+0.090` | `+0.030` |

结论很明确：

1. 新 Prompt **确实显著压小了“AI 得分高于爆款”的偏差**
2. 但它还没有把方向真正翻成负值
3. 所以本轮依然没有任何 `L` 特征通过验收

特别是：

- `L05` 从 `+0.644` 降到 `+0.267`，说明“细节密度误判”问题被削弱了很多
- `L01` 已经接近零，但还不够说明“爆款得分更高”

所以可以把本轮 LLM Prompt 重写定义为：

**“方向修正未完成，但已经把原来的系统性偏差压缩到了更小范围。”**

## 6. Phase 3 v2.0 结果概览

本轮 `Phase 3 v2.0` 总结：

- 入选特征总数：`10`
- 规则层入选：`10`
- LLM 层入选：`0`
- 爆款均分：`71.62`
- AI 均分：`30.99`
- 爆款中位数：`75.00`
- AI 中位数：`30.00`

这一版评分器已经按计划完成了中位数校准：

- 爆款 `P50 -> 75`
- AI `P50 -> 30`

对应校准参数：

- `a = 204.9851`
- `b = -72.4760`

## 7. v2 评分器当前真正看重什么

本轮权重最高的特征是：

1. `R11_monologue_ratio`：`0.185`
2. `R13_top10_repeat_ratio`：`0.180`
3. `R12_paragraph_len_std`：`0.147`
4. `R01_sentence_avg_len`：`0.144`
5. `R04_redup_density`：`0.095`

`I3_narrative_turn_density` 已进入评分器，但当前权重只有：

- `0.047`

这说明 v2 评分器目前仍然主要由“独白推进、重复强化、段句节奏”主导，信息密度维度只通过 `I3` 以较弱形式补入。

## 8. 对 v2.0 的总体判断

### 已确认成功的部分

- `R09` 伪信号问题已被基本清除
- 评分器已切换到更稳健的 `IQR / 1.35` 尺度
- 评分中位数校准已完成
- `I3` 成为一个新的有效规则特征

### 部分成功但未完成的部分

- LLM Prompt 重写方向是对的，但还没把 `L01-L05` 真正翻成“爆款更高”

### 当前仍未解决的部分

- `I1 / I2` 还不能代表“信息密度”
- 本轮综合评分器依旧没有启用 LLM 层

## 9. 建议的下一步

1. 继续改 `I1`，把“有效信息推进”与“表面数字/名词堆积”分开。
2. 继续改 `I2`，降低规则过严带来的漏检，尤其是对短段动作链的识别。
3. LLM 层下一轮重点继续攻 `L05` 和 `L01`，因为它们虽然还没翻方向，但已经最接近修正成功。
4. 在当前阶段，把 `phase3.v2` 先作为 **规则层稳健版评分器** 使用，不要急着把它当成“规则+LLM 完整版”。

## 10. 一句话结论

**本轮 v2 重跑已经成功修正了 `R09` 的伪信号问题，也成功跑出了新的 `I3` 特征；但信息密度整体重设计和 LLM 层方向校正都还没有完全完成，因此 `phase3.v2` 目前应定位为“规则层修正版”，而不是最终完整版。**
