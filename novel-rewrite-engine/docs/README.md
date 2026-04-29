# 文档入口

这里是当前小说生成系统的文档索引。

## 架构与结构

- [项目工程结构整理与模块化规划](architecture/项目工程结构整理与模块化规划.md)
- [当前项目目录总览](architecture/当前项目目录总览.md)
- [当前最终版小说生成器结构](architecture/当前最终版小说生成器结构.md)
- [当前小说生成器全流程说明](architecture/当前小说生成器全流程说明.md)
- [当前检索增强生成与小说生成器结构](architecture/当前检索增强生成与小说生成器结构.md)
- [RAG配置总说明与模块总览图](architecture/RAG配置总说明与模块总览图.md)
- [当前系统数据库表设计](architecture/当前系统数据库表设计.md)
- [第三阶段 AI 重写 MVP 落地方案](architecture/第三阶段AI重写_MVP落地方案_登录持久化续写.md)
- [Qdrant迁移与语义切块MVP方案](architecture/Qdrant迁移与语义切块MVP方案.md)
- [小说梗概强映射字段规范](architecture/小说梗概强映射字段规范_精简版.md)
- [小说梗概模板字段设计与Chunk规范](architecture/小说梗概模板字段设计_章节剧情卡Schema_正文Chunk标签规范.md)

## 设计笔记

- [按语言风格类型精准召回方案](design_notes/按语言风格类型精准召回方案.md)
- [核心问题诊断与改进方向](design_notes/核心问题诊断与改进方向.md)

## 操作与资产

- [历史生成小说保留清单](operations/历史生成小说保留清单.md)
- [重复文件整理记录](operations/重复文件整理记录.md)

## 当前推荐入口

```bash
python3.13 scripts/run_generation.py
python3.13 scripts/run_rag_workspace.py
python3.13 scripts/rebuild_rag.py
python3.13 scripts/score_results.py
python3.13 scripts/validate_config.py
python3.13 scripts/clean_runtime_artifacts.py
python3.13 scripts/freeze_final_version.py
```
