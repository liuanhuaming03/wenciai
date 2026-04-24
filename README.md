# Wenciai

一个以中文网文生产流程为核心的 Python 项目集合，当前仓库主要包含小说生成、小说改编工作流和文本拆分工具三部分。

## 仓库结构

```text
.
├── novel-writing/               # 小说生成主链路
├── novel-adaptation-workflow/   # 爆款小说拆解与改编工作流
├── novel-splitter/              # 小说拆分与预处理工具
├── requirements.deploy.txt      # 部署依赖
├── wsgi.py                      # WSGI 入口
├── uwsgi.ini                    # uWSGI 配置
└── gunicorn_conf.py             # Gunicorn 配置
```

## 子项目说明

### 1. `novel-writing`

小说生成主链路，聚焦：

- Splitter 梗概生成
- 双层 RAG 构建
- v18 逐章生成
- 格式控制与评分流程

常见目录：

- `generators/`：生成与 RAG 构建脚本
- `pipeline/`：特征处理、校验、打分流程
- `scorers/`：评分器相关实现
- `docs/`：设计文档与实验记录

### 2. `novel-adaptation-workflow`

基于 Flask 的小说拆解与改编工作流，支持：

- 爆款拆解文本解析
- 人物关系抽取
- 世界观 / 题材替换
- 故事主线与小说框架生成

启动示例：

```bash
cd novel-adaptation-workflow
pip install -r requirements.txt
python app.py
```

默认访问地址：

```text
http://localhost:5001
```

### 3. `novel-splitter`

用于小说文本拆分、预处理和输入输出整理，适合作为生成链路前置步骤。

## 快速开始

### 环境准备

建议使用 Python 3.10+ 虚拟环境。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.deploy.txt
```

### 本地运行 Web 工作流

```bash
cd novel-adaptation-workflow
python app.py
```

### 生产部署

仓库根目录已包含以下部署文件：

- `wsgi.py`
- `uwsgi.ini`
- `gunicorn_conf.py`
- `宝塔部署步骤（最外层部署）.md`

如果你是在服务器或宝塔面板上部署，建议优先参考 `宝塔部署步骤（最外层部署）.md`。

## 说明

- 当前 Gitee 仓库以“代码版上传”为主，未包含本地大型数据目录和生成结果。
- 如需完整运行 RAG、训练或批量生成流程，请在本地自行准备数据目录与模型配置。
- `.venv/`、运行缓存、PID 文件和部分大体积数据目录已默认加入 `.gitignore`。
