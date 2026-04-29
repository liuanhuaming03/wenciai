# Phase 2 / Phase 3 v4.0 重跑记录

日期：2026-04-14  
对应标准：[scoring_standards_v4.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/standards/scoring_standards_v4.md)

## 1. 本轮重跑范围

本轮基于 `scoring_standards_v4.md`，重新对齐并执行了 `Phase 2 / Phase 3` 的新版实验流程。

本轮实际落地的改动集中在规则层与信息密度层：

1. 第一层规则特征由旧 `R` 系列正式切换为 `P01-P13`
2. 第二层信息密度特征按 v4 重写 `I1 / I2 / I3`，并新增 `I4`
3. `Phase 2` 的验收门槛改为按特征分别设定
4. `Phase 3` 的评分器版本切换到 `phase3_v4.0`，并将 `P13` 继续视为带上限的诊断项

对应脚本改动落在：

- `system/pipeline/phase1_build_reference.py`
- `system/pipeline/phase2_feature_validation.py`
- `system/pipeline/phase3_build_scorer.py`

## 2. 本轮实际执行方式

### 规则层

规则特征已按 v4 口径重新提取，输出目录为：

- `outputs/phase1/v4`

### LLM 层

本轮**没有重跑 v4 Prompt 版 LLM 打分**。  
因为这次用户请求是“阅读最新评分标准后重新跑 `phase2/phase3`”，所以这轮 `Phase 2` 里沿用的是现有 LLM 聚合结果作为第三层基线输入：

- `outputs/phase1/v2/llm_features_r1/llm_feature_agg.csv`

这意味着：

- 本轮 `P / I` 两层结果是按 v4 新定义重算的
- 本轮 `L01-L05` 仍然只是沿用旧的 `r1` 结果做筛查
- 因此这份报告里关于第三层的结论，只能视为“当前基线仍未通过”，不能视为“v4 Prompt 已完成复核”

## 3. 本轮产出目录

### Phase 2 v4.0

- [phase2.v4](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v4)

核心文件：

- [phase2_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v4/phase2_analysis_report.md)
- [phase2_validation_results.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v4/phase2_validation_results.csv)
- [phase2_candidate_features.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v4/phase2_candidate_features.csv)

### Phase 3 v4.0

- [phase3.v4](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v4)

核心文件：

- [phase3_analysis_report.md](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v4/phase3_analysis_report.md)
- [phase3_feature_weights.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v4/phase3_feature_weights.csv)
- [phase3_scores.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v4/phase3_scores.csv)

## 4. Phase 2 v4.0 结果概览

本轮 `Phase 2 v4.0` 总结：

- 总特征数：`22`
- 显著特征数：`17`
- 入选 `Phase 3` 的特征数：`12`
- 规则层入选：`12`
- LLM 层入选：`0`

说明这轮 v4 重跑后，评分器仍然是 **纯规则层版本**，但第一层和第二层的有效特征数量比 v2 更完整。

## 5. 这轮最重要的结果

### 5.1 第一层整体是成功扩充，不只是换名

v4 里第一层新增或重定向后，真正跑出来的新有效项主要有：

| 特征 | delta | 结果 |
| --- | ---: | --- |
| `P03_para_sentence_std` | `-0.417` | 通过，成功入选 |
| `P11_exclaim_ratio` | `-0.254` | 通过，成功入选 |
| `P12_question_ratio` | `-0.621` | 通过，成功入选 |

说明：

1. `P03` 从“段均句数”改成“段落句数标准差”以后，确实跑出了节奏差异
2. `P11 / P12` 之前的低信号，基本可以确认主要就是切句和标点识别问题
3. 第一层现在已经不只是旧版强项复用，而是新增了三类真正可进评分器的节奏特征

同时，v2 里已经稳定的核心强特征在 v4 里基本保持住了：

| 特征 | v2 delta | v4 delta |
| --- | ---: | ---: |
| `P04_monologue_ratio` | `-0.922` | `-0.972` |
| `P08_top10_repeat_ratio` | `-0.894` | `-0.894` |
| `P01_sentence_avg_len` | `-0.715` | `-0.715` |
| `P02_paragraph_len_std` | `-0.730` | `-0.718` |
| `P05_redup_density` | `-0.472` | `-0.494` |

这说明 v4 没有破坏原本最有效的规则骨架。

### 5.2 信息密度层是“部分修复成功”，但还没整体跑通

本轮四个信息密度特征表现如下：

| 特征 | v2 delta | v4 delta | 结果 |
| --- | ---: | ---: | --- |
| `I1_fact_anchor_density` | `+0.165` | `-0.333` | 方向修正成功，但未过 `0.4` 门槛 |
| `I2_action_inertia_ratio` | `+0.028` | `-0.003` | 仍未成功，且方向不对 |
| `I3_narrative_turn_density` | `-0.584` | `-0.272` | 方向正确，但强度掉出门槛 |
| `I4_plot_progress_density` | `—` | `-0.581` | 新建成功，直接入选 |

对四项分别判断：

#### I1

这是这轮最值得肯定的修复之一。  
`I1` 终于从 v2 的“方向反了”变成了“爆款更高”，说明“事实词 + 推进词联合判断”确实解决了原先把 AI 数字/机构词误判成有效信息的问题。

但它现在还没有达到 v4 设定的 `delta <= -0.4` 门槛，所以只能算：

**方向修对了，但强度还不够。**

#### I2

`I2` 这轮依然没有跑出来，而且方向也没有满足“AI 更高”的预期。  
说明“段落级动作密度 + 推进词近零”的定义仍然没有准确命中 AI 文的典型惰性动作段。

当前判断是：

- 规则仍偏严
- `push_density < 0.01` 可能过于苛刻
- 动作词表和推进词表之间还存在误杀/漏杀

#### I3

`I3` 仍然保持了“爆款更高”的方向，但效应量从 `-0.584` 降到了 `-0.272`，未过 v4 门槛。

这说明两件事：

1. v4 的扩词和排除词设计，至少目前这版实现还没有增强信号
2. 这一版 `I3` 更可能把一些爆款里本来有用的“顺承式推进词”也一起冲掉了

因此这轮结论不是“`I3` 失效”，而是：

**`I3` 目前被重新定义后变弱了，需要继续调词表。**

#### I4

`I4_plot_progress_density` 是本轮信息密度层最明确的新增成功项：

- 爆款均值：`0.258`
- AI 均值：`0.171`
- delta：`-0.581`

这说明“剧情推进速度”作为独立维度是成立的，而且它成功补上了 v2 完全没有覆盖到的“状态真的发生改变了吗”这一层感知。

### 5.3 第三层当前仍未进入评分器

本轮沿用的 `L01-L05` 基线结果依然全部未通过验收。

其中仍然最偏的是：

| 特征 | delta | 结论 |
| --- | ---: | --- |
| `L05` | `+0.267` | 仍有明显误判 |
| `L03` | `+0.087` | 仍未翻方向 |
| `L01` | `+0.051` | 接近零，但仍未翻方向 |

因为这轮没有重跑 v4 Prompt，所以这里不能解读为“v4 第三层失败”，只能解读为：

**当前已保存的 LLM 基线结果依旧不能进入 v4 评分器。**

## 6. Phase 3 v4.0 结果概览

本轮 `Phase 3 v4.0` 总结：

- 入选特征总数：`12`
- 规则层入选：`12`
- LLM 层入选：`0`
- 爆款均分：`73.08`
- AI 均分：`30.07`
- 爆款中位数：`75.00`
- AI 中位数：`30.00`

对应校准参数仍然完成了目标对齐：

- 爆款 `P50 -> 75`
- AI `P50 -> 30`

## 7. v4 评分器当前真正看重什么

本轮权重最高的特征是：

1. `P04_monologue_ratio`：`0.196`
2. `P08_top10_repeat_ratio`：`0.180`
3. `P01_sentence_avg_len`：`0.144`
4. `I4_plot_progress_density`：`0.117`
5. `P05_redup_density`：`0.099`

这说明 v4 评分器的主轴已经变成：

- 内心推进感
- 重复强化钩子
- 句级信息承载
- 剧情推进速度

相比 v2，一个非常关键的变化是：

**信息密度层不再只靠 `I3` 苦撑，而是已经由 `I4` 真正进入了评分器主结构。**

## 8. 对 v4.0 的总体判断

### 已确认成功的部分

- `P03` 成功从无效定义修成有效特征
- `P11 / P12` 的标点识别问题被实质修复
- `I1` 成功修正了方向错误
- `I4` 成功建立，并直接进入评分器
- 原有强规则特征没有被破坏

### 部分成功但未完成的部分

- `I1` 方向修正成功，但还没达到 v4 强门槛
- `I3` 仍然是正向特征，但新版实现削弱了它的区分力
- `P09` 叙事型第一人称仍有效，但强度明显弱于旧版总第一人称口径

### 当前仍未解决的部分

- `I2` 依然没有建立成功
- `P10` 改成“强动作动词”后信号明显变弱，说明词表还需要继续修
- 第三层 `L01-L05` 还没有进入评分器

## 9. 建议的下一步

1. 优先继续迭代 `I2`，这是当前信息密度层唯一仍完全没站起来的项。
2. 调整 `I3` 的排除词策略，避免把爆款中的有效推进也一起扣掉。
3. 回头检查 `P10` 的强动词词表，当前口径可能过窄，导致有效动作被漏计。
4. 如果要真正完成 v4 全量验证，下一步应补跑一轮 **v4 Prompt 版 `phase1_llm_features`**，再重新筛一次 `L01-L05`。

## 10. 一句话结论

**这轮 v4 重跑是有效升级，不只是换命名：第一层成功补进了 `P03 / P11 / P12`，第二层成功新建了 `I4`，并把 `I1` 从方向错误修回正向；但 `I2 / I3 / P10` 仍需继续迭代，第三层也还需要真正按 v4 Prompt 重跑后才能定版。**
