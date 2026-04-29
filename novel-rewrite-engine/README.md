# 第三部分：AI 重写引擎

这个目录是合入 `wenciai` 仓库的第三部分模块，对应“基于梗概的 AI 重写 / 检索增强小说生成”能力。

## 目录说明

```text
novel-rewrite-engine/
├── config/        # 生成、格式控制、RAG 标签与模板配置
├── data/          # 最小样例数据（梗概 / 爆款参考 / 输入）
├── docs/          # 第三部分设计文档、字段表、架构说明
├── generators/    # 核心生成引擎与 RAG 构建逻辑
├── scorer/        # 结果评分器
├── scripts/       # 标准运行脚本
└── refresh_rag_workspace.command
```

## 当前定位

这个模块目前先以“独立引擎”形式合入，原因是：

1. 仓库里已经有并列模块 `novel-splitter`、`novel-writing`。
2. 第三部分结构和现有 `backend/services/writer` 不完全同构，直接覆盖风险大。
3. 先独立落库、独立运行，后续再由 `backend` 增加调用接口会更稳。

## 已合入内容

- 第三部分生成主链代码
- 梗概解析与章节规划
- Scene Card 生成
- RAG 检索与 references 输出
- scorer
- 第三部分数据库设计与字段文档

## 本次特意未合入的内容

下面这些内容已刻意排除，避免仓库过大或泄露本地信息：

- `outputs/`
- `data/rag_db/`
- `config/model_api_keys.json`
- `__pycache__/`
- `.pyc`

如果后续需要重建 RAG 数据，可在本模块目录下重新执行脚本。

## 推荐运行方式

在仓库根目录进入本模块后运行：

```bash
cd novel-rewrite-engine
python3 scripts/run_generation.py
```

如需重建 RAG：

```bash
cd novel-rewrite-engine
python3 scripts/rebuild_rag.py
```

如需打开 RAG 工作台：

```bash
cd novel-rewrite-engine
python3 scripts/run_rag_workspace.py
```

## 后续建议

后续如果需要和主后端打通，建议新增而不是覆盖现有 writer：

- 新增 `backend/services/rewrite_engine/`
- 由后端 API 调用 `novel-rewrite-engine` 的稳定入口脚本
- 先打通“输入梗概 -> 返回生成结果”这一条最小链路

## 相关文档

- `docs/最终可建库字段表_第三阶段AI重写.md`
- `docs/第三阶段AI重写_用例图与数据库表设计.md`
