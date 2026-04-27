# 爆款小说拆解改写工作流

基于 LLM 的爆款小说拆解与改编框架生成系统。用户输入爆款小说拆解文本，系统通过多步 LLM 调用，自动完成结构化解析、人物关系抽取、世界观/题材替换、人物改编、故事主线重构，最终生成全新的小说框架。

## 项目结构

```
novel-adaptation-workflow/
├── README.md                           # 项目说明文档
├── requirements.txt                    # Python 依赖
├── app.py                              # Flask Web 应用入口
│
├── utils/                              # 核心工具模块
│   ├── __init__.py
│   ├── llm_extractor.py                # LLM 调用封装（解析/生成/匹配）
│   └── hook_matcher.py                 # 核心梗标签匹配引擎
│
├── scripts/                            # 独立脚本
│   └── analyze_novel_environment.py    # 批量小说三层分析（世界观/题材/场景）
│
├── templates/                          # Flask 模板
│   └── index.html                      # Web 前端页面
│
├── static/                             # 静态资源
│   ├── css/
│   │   └── style.css                   # 页面样式
│   ├── js/
│   │   └── main.js                     # 前端交互逻辑
│   └── demo_text.txt                   # 示例爆款小说拆解文本
│
├── data/                               # 数据文件
│   ├── hook_tags.json                  # 核心梗标签库（含分类/别名/描述）
│   └── samples/                        # 参考示例文件
│       ├── 0325.rtf
│       └── 人物关系抽取示例文本.rtf
│
├── tests/                              # 测试相关
│   ├── test_steps.py                   # 工作流步骤独立测试脚本
│   └── snapshots/                      # 工作流快照（自动保存）
│       └── *.json
│
├── output/                             # 输出目录
│   └── novel_environment_output/       # 批量分析输出
│       ├── novel_analysis_raw.json
│       ├── novel_analysis_merged.json
│       └── novel_analysis_report.html
│
└── docs/                               # 文档
    ├── 爆款改编业务链路说明.md
    └── requirements.md                 # 需求规格说明书
```

## 快速开始

### 1. 安装依赖

```bash
cd novel-adaptation-workflow
pip install -r requirements.txt
```

### 2. 启动 Web 应用

```bash
python app.py
```

访问 http://localhost:5001 即可使用。

### 3. 工作流步骤

| 步骤 | 说明 | API 接口 |
|------|------|----------|
| Step 1 | 解析爆款小说拆解 + 人物关系抽取 | `POST /api/workflow/parse` |
| Step 2 | 独立人物关系抽取（可选） | `POST /api/workflow/relationships` |
| Step 3 | 选择世界观 + 题材 | 前端联动选择 |
| Step 4 | 生成候选小说方向 | `POST /api/workflow/environment` |
| Step 5 | 合并生成方向+场景+人物 | `POST /api/workflow/environment_bundle` |
| Step 6 | 合并生成主线+完整框架 | `POST /api/workflow/framework_bundle` |
| Step 7 | 生成新故事主线（独立） | `POST /api/workflow/storyline` |
| Step 8 | 生成完整小说框架（独立） | `POST /api/workflow/framework` |

### 4. 运行测试

```bash
# 列出所有快照
python tests/test_steps.py --list

# 测试指定步骤（需要先通过前端跑一遍完整流程保存快照）
python tests/test_steps.py --step 8
python tests/test_steps.py --step hook_match
```

### 5. 批量小说分析

```bash
python scripts/analyze_novel_environment.py
```

分析结果输出到 `output/novel_environment_output/` 目录。

## 技术栈

- **后端**: Python + Flask
- **前端**: HTML + CSS + JavaScript + ECharts
- **LLM**: 火山引擎 ARK API（默认）/ DeepSeek / Kimi
- **核心梗匹配**: 5层级本地匹配 + LLM 语义匹配

## 配置

默认使用火山引擎 ARK API，可通过环境变量覆盖：

```bash
export VOLCENGINE_API_KEY="your-api-key"
export VOLCENGINE_BASE_URL="https://ark.cn-beijing.volces.com/api/v3"
