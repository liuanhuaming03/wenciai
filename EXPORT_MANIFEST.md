# small_system_v2 final engineered export

导出日期：2026-04-29

这是当前最终版小说生成器的工程化导出目录。导出时保留了可运行代码、配置、RAG 库、语料、工作台、评分器、文档和历史生成小说；清理了 `.git`、虚拟环境、`__pycache__`、`.DS_Store` 等运行垃圾。

## 目录结构

```text
config/        主配置、格式控制、chunk 标注配置、密钥占位模板
data/          爆款库、梗概库、输入样例、Qdrant RAG 数据
docs/          架构说明、RAG 方案、操作记录
generators/    生成器、RAG 构建、RAG 工作台、模块化门面
outputs/       历史生成小说、references、蓝图、评分报告
scorer/        规则评分器
scripts/       标准运行脚本
```

## 标准命令

```bash
python3.13 scripts/run_generation.py "data/outline/1寿司老鼠_拆解结果.txt" --humanized --save-blueprint
python3.13 scripts/run_rag_workspace.py
python3.13 scripts/rebuild_rag.py
python3.13 scripts/score_results.py
python3.13 scripts/validate_config.py
```

## 密钥说明

`config/model_api_keys.json` 在导出版中已替换为空模板。运行前请在本机填写：

```json
{
  "volc": {
    "api_key": "你的火山方舟 API Key",
    "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "model_id": "deepseek-v3-2-251201"
  }
}
```

## 当前生成器口径

- 主入口：`scripts/run_generation.py`
- CLI：`generators/cli.py`
- 生成内核：`generators/novel_generator_v18.py`
- 配置加载：`generators/core/config_loader.py`
- 模型调用：`generators/core/llm_client.py`
- RAG 运行时：`generators/rag/runtime/`
- 写作/规划/IO 门面：`generators/writing/`、`generators/planning/`、`generators/io/`

## 最近验证

- 配置校验通过：`scripts/validate_config.py`
- 标准生成入口可用：`scripts/run_generation.py --help`
- 最近一次生成结果：
  `outputs/generated_novels/result/1寿司老鼠_拆解结果_20260429_105736.txt`
