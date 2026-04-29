# 现代言情 RAG 管线（梗概检索 → 原文片段 → 生成）方案

日期：2026-04-07  
目标：降低生成小说“AI味”，让模型在真实爆款文本的节奏与句式约束下写作，但避免照抄。

---

## 1. 思路分析（优点 / 风险）

### 优点
1. **两段检索更精准**：先用梗概找“最像的故事”，再从这些原文中抽取片段，避免全库无差别检索。
2. **叙事风格更稳定**：同题材小说往往在节奏、用词、对话密度上接近，能减少“AI句式漂移”。
3. **可控度更高**：Top-N 小说 + 片段筛选规则可控，方便实验与调参。

### 风险与注意点
1. **梗概质量决定上限**：梗概若过短或模板化，检索会偏，导致喂给模型的片段“方向错”。
2. **重复与模板化污染**：原文中含作者口播/广告/章节标题，必须过滤。
3. **“碎片照抄”风险**：必须强调“模仿风格而不是复用内容”，并控制片段长度与数量。

结论：该思路正确，但必须完善“梗概质量 + 片段过滤 + 风格约束提炼”三个环节。

---

## 2. 管线总体流程

**输入**：用户梗概  
**输出**：用于生成的“风格参考片段 + 写作约束器 + 结构提示”

### Pipeline Step
1. **小说原文 → 梗概库（自动梗概）**
2. **梗概检索 → Top-N 小说**
3. **从 Top-N 原文中抽片段 → 过滤与去重**
4. **提炼“写作约束器”**
5. **组合成 RAG 提示词喂给大模型**

---

## 3. 数据路径（当前环境）

**梗概库（已有 100 条）**  
`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results`

**原文小说库（100 本）**  
`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels`

---

## 4. 关键设计细节

### 4.1 梗概生成（原文 → 梗概）
当前仅保留 **Splitter 单模式**：
1. 使用 `novel_splitter_v18.py` 生成完整拆解结果
2. 从拆解结果中抽取核心梗概字段
3. 生成最终入库梗概

输出统一存入 `top100_results`，保持 **文件名与原文一一对应**，便于回链。

### 4.2 梗概向量检索（输入梗概 → Top-N）
建议：
1. 使用 **独立的“梗概向量库”**（小而准）
2. 检索时融合：
   - 故事冲突文本
   - 角色关系摘要
   - 题材标签

### 4.3 原文片段抽取（Top-N → 片段集）
抽取规则：
1. 切分粒度：**180–260字滑窗 + 50字重叠**
2. 过滤：
   - 章节标题、作者口播、平台推广、互动文字
   - 过短片段（<80字）
   - 纯对话碎片（对话>90%）
3. 去重：语义近似片段只保留 1 条

### 4.4 写作约束器（从片段中提炼）
从 Top-K 片段里统计：
1. **平均句长**
2. **对话占比**
3. **常见动作动词**

输出成 3 条“语气约束”，喂给模型：
- “平均句长约 X 字，保持短句节奏。”
- “对话占比约 X%，用冲突台词推进。”
- “常见动作动词：A/B/C，动作具体化。”

---

## 5. 具体实现方案（落地步骤）

### Step 1：梗概生成脚本
**输入**：`model_romantic_novels/*.txt`  
**输出**：`top100_results/*.txt`  
脚本职责：
1. 逐本读原文
2. 用 `novel_splitter_v18.py` 生成完整拆解结果
3. 从拆解结果中抽取最终梗概
4. 写入梗概文件（文件名对齐）
5. 同目录可保留 `_拆解结果.txt`，但后续入库时会自动排除

### Step 2：梗概向量库构建
**脚本**：`build_outline_rag_db_v18.py`  
**库名**：`splitter_outlines`  
元信息：
```json
{"source": "XX.txt", "title": "...", "outline_type": "splitter", "splitter_result_file": "XX_拆解结果.txt"}
```

### Step 3：原文片段库构建
**脚本**：`build_rag_db_v18.py`  
**库名**：`tomato_novels`  
改进点已完成：
- 滑窗切分
- 清洗噪音
- 统计日志

### Step 4：生成器接入双层检索
**修改**：`novel_generator_v18.py`  
流程：
1. 用输入梗概检索 **梗概库** → Top-N 原文
2. 只在这些原文范围内检索片段（可用 metadata 过滤）
3. 组合片段 + 写作约束器 → prompt

---

## 6. 关键参数建议（初始值）

| 参数 | 推荐值 | 说明 |
|------|--------|------|
| Top-N 小说 | 5–8 | 小于5容易偏差，超过10会稀释风格 |
| 片段长度 | 180–260 | 太短风格弱，太长易抄 |
| 片段总长度 | 800–1200 | 控制 prompt 负载 |
| 对话占比阈值 | 20–75% | 避免全对话或全叙述 |

---

## 7. 交付结果（接下来可以做）

1. ✅ 梗概库构建脚本  
2. ✅ 梗概向量库构建脚本  
3. ✅ 原文向量库构建脚本（已在 v18）  
4. ✅ novel_generator_v18 双层检索接入  
5. ✅ 生成 prompt 接入“写作约束器”  

---

## 8. 关键落地命令（后续执行）

```bash
# Step 1: 用 Splitter 单模式生成梗概
/Users/xiaoruan/Desktop/3.25-26小软/.venv/bin/python /Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outlines_from_novels_v18.py \
  --input "/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels" \
  --output "/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results" \
  --splitter-output "/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results" \
  --splitter-preset deepseek \
  --overwrite

# Step 2: 构建 Splitter 梗概向量库
/Users/xiaoruan/Desktop/3.25-26小软/.venv/bin/python /Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outline_rag_db_v18.py

# Step 3: 构建原文片段向量库
/Users/xiaoruan/Desktop/3.25-26小软/.venv/bin/python /Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_rag_db_v18.py

# Step 4: 生成器调用
python3 /Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_generator_v18.py "你的梗概.txt"
```

---

如果你确认这个方向，我可以直接帮你补齐：
1. **梗概生成脚本**（原文→梗概）
2. **梗概向量库构建脚本**
3. **v18 双层检索接入**
