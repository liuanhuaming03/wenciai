# 文档入口

更新日期：2026-06-01

这里是 `novel-rewrite-engine` 当前保留文档索引。旧 MVP、旧三阶段数据库化方案、旧脚本清单和旧目录结构文档已经删除，避免和当前结构混用。

## 当前有效文档

- [当前项目目录总览](architecture/当前项目目录总览.md)
- [RAG配置总说明与模块总览图](architecture/RAG配置总说明与模块总览图.md)
- [脚本功能与生成阶段说明](operations/脚本功能与生成阶段说明.md)
- [RAG建库章节策略说明](operations/RAG建库章节策略说明.md)
- [Qdrant Server Mode](operations/QDRANT_SERVER_MODE.md)
- [硬编码收口说明](operations/硬编码收口说明.md)

## 字段与设计参考

- [小说梗概强映射字段规范](architecture/小说梗概强映射字段规范_精简版.md)
- [小说梗概模板字段设计与 Chunk 规范](architecture/小说梗概模板字段设计_章节剧情卡Schema_正文Chunk标签规范.md)
- [当前系统数据库表设计](architecture/当前系统数据库表设计.md)
- [按语言风格类型精准召回方案](design_notes/按语言风格类型精准召回方案.md)

## 当前推荐命令

```bash
python3 scripts/run_generation.py data/input/xxx_拆解结果.txt
python3 scripts/rebuild_rag.py
python3 scripts/split_corpus_outlines.py
python3 scripts/validate_config.py
python3 scripts/clean_runtime_artifacts.py
```

线上完整 RAG 重建从项目根目录运行：

```bash
cd /www/wwwroot/wenciai_v3
bash rebuild_rag.sh
```
