# 导语逆工作流夜间实验结论

时间：2026-06-20  
目标：验证作者提出的「导语 -> 设定 -> 框架 -> 正文」链路是否适合作为文辞AI的新工作流，并给出可落地方案。

## 一句话结论

建议做成一个新的「导语定制 / 逆工作流」模式，与原系统四步工作流并行存在，而不是替换原流程，也不是复用当前第4步导语优化。

推荐链路是：A契约抽取 + C生产强约束 + B有限补全。

也就是：先把导语当成「爆点契约」锁死，再反推设定和章纲；创意发散只允许补导语没有说清的部分，不能改掉导语里的事实。

## 实验计划

本轮设计了三类策略对照：

1. A_contract_first：先抽取不可违背的导语契约，再反推设定、人物、冲突、章纲。
2. B_doubao_iterative：先诊断爆款差距，再给多套设定方案，选一套展开。
3. C_production_guarded：所有设定字段标注来源，区分 explicit / inferred / creative_fill，再生成可控框架。

补充验证了 Hybrid 方案：A 契约抽取 + C 来源标注/校验 + B 有限创意补全。

## 关键实验结果

可解析 quick 实验给出的评分：

| 策略 | 导语忠实度 | 可写性 | 因果性 | 产品适配 |
| --- | ---: | ---: | ---: | ---: |
| A 契约优先 | 10 | 7 | 9 | 6 |
| B 豆包式迭代 | 6 | 9 | 7 | 9 |
| C 生产强约束 | 8 | 8 | 8 | 8 |

长实验的原始评审倾向 A：它最能守住导语事实，例如「真性情」「因为有钱」「黑户」「童养夫」「被拐卖来的」这些爆点不会丢。

quick 实验倾向 C：它更适合产品化，因为它能把内容拆成「导语明示 / 合理推断 / 创意填充」，可审核、可追踪、可复用。

Hybrid 原始返回虽然 JSON 过长导致解析失败，但内容方向支持混合方案：先锁导语契约，再做有限补全，最后输出带校验清单的章纲。

## 样例导语的契约抽取

以用户给的样例为例，必须锁死的契约包括：

1. 男友核心人设是「真性情，说话从不过脑」。
2. 女主具备经济优势，男友公开说「因为有钱啊」。
3. 男友是黑户，且被女主解救。
4. 人口普查/警察/户口本是高潮场景，不能换成完全无关场景。
5. 最终爆点必须由男友主动说出「童养夫」「被拐卖来的」。
6. 女主期待他闭嘴，但他下一秒继续爆雷，这是导语的反转节奏。

这些不是普通关键词，而是正文必须兑现的「阅读承诺」。

## 推荐产品链路

产品形态必须是双模式并行：

1. 原系统模式：继续保留现有「AI拆解 -> AI改编 -> AI重写 -> 导语优化」工作流。
2. 导语定制模式：新增「导语 -> 契约 -> 设定 -> 框架 -> 正文」逆工作流，服务作者先给导语、再反推正文的场景。

两个模式可以共享底层正文生成能力，但入口、状态、提示词、数据结构和用户心智应分开，避免互相污染。

1. 导语输入：作者粘贴导语或爆款开头。
2. 导语契约抽取：输出事实、不可违背项、悬念空白、风险词。
3. 爆款差距诊断：只诊断缺口，不直接改题材。
4. 有限补全：给 2-3 个设定补全方向，只补「未说明」部分。
5. 设定反推：每个字段标注来源：intro_explicit / intro_inferred / creative_fill。
6. 框架生成：每章映射 contract_ids，说明本章兑现哪个导语契约。
7. 正文生成：把 intro_contract、tagged_setting、chapter_contract_map 传入第3步生成器。
8. 一致性校验：检查正文是否遗漏导语契约、是否创意偏移、是否敏感处理失控。

## 与现有项目的关系

当前项目里第4步导语优化更像「正文 -> 导语」或「原导语润色」，不是用户提出的逆工作流。

代码核查结论：

- 前端第3步启动正文生成时只传 framework_text/title/model/source_text/task_id，没有传 intro_text 或 intro_contract。
- 后端 `/api/pipeline/write/start` 也没有接收 intro_text/intro_contract，再传给 run_write_job。
- rewrite engine 的 generation_pipeline 已有 intro_text 参数，但当前逻辑主要是在正文生成后把导语 prepend 到开头；它不是上游生成约束。
- 当前 novel_introduction/generate_intro.py 是从完整正文生成导语，并检索历史导语样例，方向与「先导语反推正文」相反。

所以实现时不要只改第4步提示词，也不要把原系统主流程改成逆工作流。应该新增一个并行的逆工作流入口，并让该模式下的第3步正文生成真的吃到契约约束。

## MVP 实施建议

第一版建议做 5 个最小模块，作为与原系统并行的新模式：

1. 新增「导语定制」入口：用户输入导语样例；原系统入口和四步流程保持不变。
2. 后端新增 `/api/reverse-intro/analyze`：生成 intro_contract。
3. 后端新增 `/api/reverse-intro/plan`：生成 tagged_setting、creative_fill_options、chapter_contract_map。
4. 扩展 `/api/pipeline/write/start`：仅在导语定制模式下允许传 intro_contract、generation_brief、intro_text；原系统调用保持兼容。
5. 扩展 generation_pipeline：在导语定制模式下把导语契约放进每章生成 prompt，而不是只在最后 prepend 导语；原系统模式不受影响。

## 风险与工程要求

1. B 类「豆包式发散」容易跑偏，可能把现实都市样例改成奇幻、系统、黑客等题材；只能作为 creative_fill 的候选，不应直接主导正文。
2. 「童养夫」「拐卖」「黑户」是敏感词，不能简单屏蔽，否则导语爆点会丢；应做上下文风险处理，要求正文明确这是角色话术/误解/悬念，不宣扬畸形关系。
3. 长 JSON 输出不稳定，夜间实验里长实验和 Hybrid 都出现解析失败；生产链路必须拆成短调用，并加入 JSON schema、超时、重试、降级。
4. 当前最稳的工程形态不是一次性「导语到正文」，而是分阶段生成：契约 -> 设定 -> 章纲 -> 正文 -> 校验。

## 最终结论

作者说的链路是成立的，而且确实是一个「逆工作流」：不是正文写完再包装导语，而是用导语倒逼故事设定、章纲和正文兑现。

但它不能照搬豆包式自由共创。文辞AI更适合做成「契约驱动的可控生产」：

- A 负责不跑偏；
- C 负责可审核、可落地；
- B 只负责补空白、提选项。

建议下一步直接做并行 MVP：先支持导语定制模式输入导语并生成「契约 + 设定 + 6/10章框架」，确认作者接受度后，再把契约接入该模式下的第3步正文生成；原系统工作流继续保留，不被替换。

## 实验证据文件

- experiments/reverse_intro_workflow/outputs/reverse_intro_quick_20260618_200030.md
- experiments/reverse_intro_workflow/outputs/reverse_intro_experiment_20260618_195602.md
- experiments/reverse_intro_workflow/outputs/reverse_intro_hybrid_20260619_035534.md
- experiments/reverse_intro_workflow/run_reverse_intro_quick_experiment.py
- experiments/reverse_intro_workflow/run_reverse_intro_experiment.py
- experiments/reverse_intro_workflow/run_reverse_intro_hybrid_experiment.py
