# 文辞AI wenciai_v3

更新日期：2026-06-01

`wenciai_v3` 是当前文辞AI四阶段小说生产工作台。前端提供 AI拆解、AI改编、AI重写、导语优化四个入口；后端负责 API、任务状态、MySQL 持久化和引擎桥接；`novel-rewrite-engine` 负责正文生成、RAG 检索、trace 和导语生成。

## 当前项目结构

```text
wenciai_v3/
├── frontend/
│   ├── index.html                    # 主工作台，四阶段入口
│   ├── css/style.css                 # 全局样式和编辑器布局
│   ├── js/workflow/
│   │   ├── common.js                 # 通用状态、API、任务、编辑器辅助
│   │   ├── init.js                   # 页面初始化
│   │   ├── task1-split.js            # AI拆解
│   │   ├── task2-adapt.js            # AI改编
│   │   ├── task3-write.js            # AI重写
│   │   └── task4-intro-edit.js       # 导语优化
│   ├── generation_trace.html         # 第三步生成 trace
│   ├── rag_debug.html                # RAG 调试页
│   └── rag_library.html              # RAG 库检查页
├── backend/
│   ├── app.py                        # Flask 主入口
│   ├── db/ models/ repositories/     # MySQL ORM 和仓储层
│   ├── routes/                       # trace/history 等拆分路由
│   ├── services/                     # workflow、rewrite、intro、RAG 服务
│   └── tests/                        # 后端测试和快照
├── novel-rewrite-engine/
│   ├── scripts/                      # run_generation/backend_generate/rebuild_rag 等入口
│   ├── generators/                   # 规划、写作、RAG、IO、trace
│   ├── novel_introduction/           # 根据正文生成导语
│   ├── data/                         # 输入、语料、RAG DB、生成输出
│   └── outputs/                      # RAG 导出、trace、评分报告等运行产物
├── novel-splitter/                   # 第一阶段拆书能力
├── docs/                             # 当前文档、部署说明、RAG 和数据库说明
├── deploy_bt.sh                      # 宝塔一键部署
├── rebuild_rag.sh                    # corpus_100 拆解 + RAG 重建
└── deploy_qdrant.sh                  # Qdrant Server 部署辅助
```

更完整的文档入口见 [docs/当前项目结构与文档索引.md](docs/当前项目结构与文档索引.md)。

## 本地运行

后端默认端口是 `5002`。

```bash
cd /Users/xiaoruan/Desktop/wenciai_v3/backend
source venv/bin/activate
python app.py
```

前端可以直接打开本地静态文件：

```bash
open /Users/xiaoruan/Desktop/wenciai_v3/frontend/index.html
```

常用健康检查：

```bash
curl -fsS http://127.0.0.1:5002/api/workflow/metadata
curl -fsS http://127.0.0.1:5002/api/tasks?user_id=999
```

## 线上部署

生产路径统一为：

```text
/www/wwwroot/wenciai_v3
```

日常部署只走一套命令：

```bash
cd /www/wwwroot/wenciai_v3
git pull --ff-only origin main
bash deploy_bt.sh
```

部署脚本会拉取最新代码、准备后端依赖、注入 RAG/Qdrant 环境变量、重启 Gunicorn 并做健康检查。

## RAG / Qdrant

线上标准配置：

```text
QDRANT_URL=http://127.0.0.1:6333
RAG_EMBED_MODEL=/www/data/models/sbert-local
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
```

重建当前 `corpus_100` 向量库：

```bash
cd /www/wwwroot/wenciai_v3
bash rebuild_rag.sh
```

该脚本会按真实章节拆解默认语料 `corpus_100`，重建 `tomato_novels` 和 `splitter_outlines`，并导出 `novel-rewrite-engine/data/output/rag_exports/` 供调试页查看。

如果要切到全量爆款库，可先执行：

```bash
cd novel-rewrite-engine
python3.13 scripts/build_corpus_all.py
python3.13 scripts/build_corpus_all.py --split-outlines --split-resume-existing
```

随后用环境变量切换建库目标：

```bash
CORPUS_ROOT=/www/wwwroot/wenciai_v3/novel-rewrite-engine/data/corpus_all bash rebuild_rag.sh
```

## 核心调试入口

- `frontend/generation_trace.html`：查看第三步生成全过程、提示词、RAG 链路、章节输入输出。
- `frontend/rag_debug.html`：检查检索命中和 Qdrant 状态。
- `frontend/rag_library.html`：查看 RAG 导出库、标签、记录分布。
- `backend/output/`：后端运行输出。
- `novel-rewrite-engine/outputs/rag_traces/`：RAG 和生成 trace。
- `/www/wwwlogs/python/wenciai_v3/`：线上 Gunicorn 日志。

## 当前注意事项

- 不再使用旧 `frontend/js/main.js` 单文件模式，工作流逻辑已经拆到 `frontend/js/workflow/`。
- 不再使用旧 `/www/wwwroot/wenciai` 或 `/www/wwwroot/wenciai_v2` 作为当前部署路径。
- 第三步 AI重写不再依赖旧蓝图兜底，当前以第二步最终框架、章节规划、原文拆解结果、RAG 参考和章节记忆作为主要输入。
- 第四步导语优化由 `novel-rewrite-engine/novel_introduction/` 提供能力。
