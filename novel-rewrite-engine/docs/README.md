# 文档入口

这里是当前小说生成系统的文档索引。优先阅读“当前有效文档”；历史规划类文档保留作背景参考，不代表当前代码结构。

## 当前有效文档

- [novel-rewrite-engine 完整结构与执行说明](architecture/novel-rewrite-engine完整结构与执行说明.md)
- [当前项目目录总览](architecture/当前项目目录总览.md)
- [当前最终版小说生成器结构](architecture/当前最终版小说生成器结构.md)
- [当前小说生成器全流程说明](architecture/当前小说生成器全流程说明.md)
- [当前检索增强生成与小说生成器结构](architecture/当前检索增强生成与小说生成器结构.md)
- [RAG配置总说明与模块总览图](architecture/RAG配置总说明与模块总览图.md)
- [脚本功能与生成阶段说明](operations/脚本功能与生成阶段说明.md)
- [爆款闭环使用说明](operations/爆款闭环使用说明.md)
- [RAG建库章节策略说明](operations/RAG建库章节策略说明.md)
- [硬编码收口说明](operations/硬编码收口说明.md)

## 操作与资产

- [历史生成小说保留清单](operations/历史生成小说保留清单.md)
- [重复文件整理记录](operations/重复文件整理记录.md)
- [Qdrant Server Mode](operations/QDRANT_SERVER_MODE.md)
- [Export Manifest](operations/EXPORT_MANIFEST.md)

## 字段与历史方案参考

- [小说梗概强映射字段规范](architecture/小说梗概强映射字段规范_精简版.md)
- [小说梗概模板字段设计与 Chunk 规范](architecture/小说梗概模板字段设计_章节剧情卡Schema_正文Chunk标签规范.md)
- [当前系统数据库表设计](architecture/当前系统数据库表设计.md)
- [第三阶段 AI 重写 MVP 落地方案](architecture/第三阶段AI重写_MVP落地方案_登录持久化续写.md)
- [Qdrant迁移与语义切块MVP方案](architecture/Qdrant迁移与语义切块MVP方案.md)
- [项目工程结构整理与模块化规划](architecture/项目工程结构整理与模块化规划.md)
- [按语言风格类型精准召回方案](design_notes/按语言风格类型精准召回方案.md)
- [核心问题诊断与改进方向](design_notes/核心问题诊断与改进方向.md)

## 当前推荐命令

```bash
python3.13 scripts/run_generation.py data/input/508_许你一场流星念_拆解结果.txt --model gpt5.4 --save-blueprint
python3.13 scripts/validate_config.py
python3.13 scripts/rebuild_rag.py
python3.13 scripts/analyze_bestseller_corpus.py data/corpus_100
python3.13 scripts/diagnose_generation.py data/output/generated_novels/result/xxx.txt
python3.13 scripts/score_results.py data/output/generated_novels/result/xxx.txt
python3.13 scripts/format_tomato_all_like_model_romantic.py --overwrite
```
