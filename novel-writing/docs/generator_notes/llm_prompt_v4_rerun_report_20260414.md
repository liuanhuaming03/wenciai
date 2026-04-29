# LLM Prompt v4 重跑记录

日期：2026-04-14  
对应标准：[scoring_standards_v4.md](/Users/xiaoruan/Desktop/4.10%20小软/system/docs/standards/scoring_standards_v4.md)

## 1. 本轮做了什么

本轮已将 `system/pipeline/phase1_llm_features.py` 的 `L01-L05` Prompt 正式切到 v4 口径，并完成一次全量 `repeat=1` 重跑。

重点改动包括：

- `L01` 增加“情绪波峰 / 事件触发 / 张弛节奏”判断
- `L02` 增加“处境逻辑 / 利益逻辑 / 情绪逻辑”判断
- `L03` 明确高分应是“短、硬、有张力”的强关系对话
- `L04` 从“视角稳定性”重定向为“视角病症检测”
- `L05` 改成“删掉之后剧情/情绪是否受影响”的有效细节测试

## 2. 本轮产出

### LLM 重跑结果

- [outputs/phase1/v4/llm_features_r1](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v4/llm_features_r1)

核心文件：

- [llm_feature_raw.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v4/llm_features_r1/llm_feature_raw.csv)
- [llm_feature_agg.csv](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v4/llm_features_r1/llm_feature_agg.csv)
- [llm_feature_summary.json](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase1/v4/llm_features_r1/llm_feature_summary.json)

### 重算后的 Phase 2 / Phase 3

- [outputs/phase2/phase2.v4_prompt_r1](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase2/phase2.v4_prompt_r1)
- [outputs/phase3/phase3.v4_prompt_r1](/Users/xiaoruan/Desktop/4.10%20小软/outputs/phase3/phase3.v4_prompt_r1)

## 3. 运行情况

本轮全量样本共 `678` 篇：

- 爆款：`513`
- AI：`165`
- `repeat = 1`
- 模型：`deepseek`

运行结果：

- 总请求数：`678`
- 成功数：`678`
- 失败数：`0`

说明这版 Prompt 在调用层和 JSON 输出层都已经稳定。

## 4. Phase 2 结果

本轮 `Phase 2` 总结：

- 总特征数：`22`
- 显著特征数：`19`
- 入选 `Phase 3` 的特征数：`12`
- 规则层入选：`12`
- LLM 层入选：`0`

本轮 5 个 LLM 特征结果如下：

| 特征 | 爆款均值 | AI 均值 | delta | 结果 |
| --- | ---: | ---: | ---: | --- |
| `L01` | `8.745` | `8.958` | `+0.211` | 方向仍错 |
| `L02` | `7.963` | `8.018` | `+0.046` | 仍无区分力 |
| `L03` | `8.423` | `8.752` | `+0.321` | 方向更错，且偏差放大 |
| `L04` | `9.234` | `8.776` | `-0.258` | 方向修正成功，但未过门槛 |
| `L05` | `8.043` | `8.224` | `+0.157` | 偏差缩小，但仍未翻方向 |

## 5. 这轮 Prompt 重跑的核心判断

### 5.1 最明确的成功项：L04 被拉回正确方向

旧版里 `L04` 还是“视角稳定性”，几乎没有区分力。  
这轮改成“视角病症检测”后：

- `L04 delta = -0.258`

这说明 v4 对 `L04` 的重定向是对的，模型开始能把爆款和 AI 在“上帝视角残留 / 自我旁白感 / 摄像机感”上区分开。

但问题是它还没有达到验收门槛：

- 目标：`delta <= -0.3`
- 当前：`-0.258`

所以结论是：

**L04 已经方向修正成功，但还差最后一小段强度。**

### 5.2 L05 有改善，但还没翻盘

`L05` 这轮是：

- 爆款均值：`8.043`
- AI 均值：`8.224`
- delta：`+0.157`

相比前一版的更大偏差，这次已经有改善，说明“删掉测试”对限制 AI 的空转细节误判是有效的。  
但它依然没有翻成负值，说明模型还是会把一部分铺排型描写当成“细节丰富”。

### 5.3 L03 反而变差了

`L03` 这轮是：

- delta：`+0.321`

这是本轮最差的 LLM 指标。  
说明模型在新版 Prompt 下，仍然会把 AI 更工整、更完整的对话误判成“自然”，而没有真正优先识别“强关系对话”的短硬张力。

### 5.4 L01 / L02 仍然接近高分天花板

`L01 / L02` 两组分数都还是偏高：

- `L01` 爆款 `8.745`，AI `8.958`
- `L02` 爆款 `7.963`，AI `8.018`

说明这两个维度还没有有效拉开“爆款感”和“完成度感”的差别。

## 6. 对 Phase 3 的影响

由于本轮依然没有任何 `L` 特征通过验收，所以：

- `phase3.v4_prompt_r1` 仍然是纯规则层评分器
- 结果与上一版 `phase3.v4` 保持一致

当前 `Phase 3` 总结：

- 入选特征总数：`12`
- 规则层入选：`12`
- LLM 层入选：`0`
- 爆款均分：`73.08`
- AI 均分：`30.07`
- 爆款中位数：`75.00`
- AI 中位数：`30.00`

## 7. 一句话结论

**这轮 v4 Prompt 重跑最有价值的成果是把 `L04` 从“无效指标”修到了“方向正确但差一点过线”；`L05` 也有一定改善。但 `L01 / L02 / L03 / L05` 仍未进入可用状态，所以当前 v4 评分器依然只能定位为“规则层已成型、LLM 层仍在迭代中”的版本。**
