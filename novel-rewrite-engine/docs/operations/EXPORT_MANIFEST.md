# novel-rewrite-engine 当前工程清单

更新日期：2026-05-14

本文档记录当前小说生成器仓库的主要目录、入口命令和本地运行资产。旧版导出目录名 `small_system_v2` 已不再作为当前结构口径。

## 目录结构

```text
config/        分层配置：generator、taxonomy、rag、secrets
data/          输入、输出、语料、Qdrant RAG 数据和待清洗爆款库
docs/          当前说明、历史方案、操作记录
generators/    生成器主链路：规划、写作、RAG、IO、core
scorer/        爆款特征提取与规则评分器
scripts/       标准运行脚本、分析脚本和格式处理脚本
```

## 标准命令

```bash
python3.13 scripts/run_generation.py "data/input/508_许你一场流星念_拆解结果.txt" --model gpt5.4 --save-blueprint
python3.13 scripts/rebuild_rag.py
python3.13 scripts/score_results.py
python3.13 scripts/analyze_bestseller_corpus.py --corpus data/corpus_100 --include-bestsellers
python3.13 scripts/diagnose_generation.py --latest
python3.13 scripts/validate_config.py
```

## 密钥说明

`config/secrets/model_api_keys.json` 是本地密钥文件，默认不应提交。运行前请在本机填写：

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
- 生成编排：`generators/generation_pipeline.py`
- 运行时适配：`generators/runtime_adapter.py`
- 兼容内核：`generators/novel_generator.py`
- 配置加载：`generators/core/config_loader.py`
- 模型调用：`generators/core/llm_client.py`
- RAG 运行时：`generators/rag/runtime/`
- 写作/规划/IO 门面：`generators/writing/`、`generators/planning/`、`generators/io/`

## 最近验证

- 配置校验入口：`scripts/validate_config.py`
- 标准生成入口：`scripts/run_generation.py`
- 当前生成结果默认写入：`data/output/generated_novels/`
- 章节蓝图和 reference trace 默认写入：`data/output/chapter_blueprints/`、`data/output/generated_novels/references/`
