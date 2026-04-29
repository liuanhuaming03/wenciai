# 小说生成系统（最终版 v18）

当前目录已收敛为单一主链路：`Splitter梗概 -> 双层RAG -> v18逐章生成 -> v18格式控制`。

## 主入口

- 生成主脚本：
  [novel_generator_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_generator_v18.py)
- 文档总入口：
  [README.md](/Users/xiaoruan/Desktop/3.25-26小软/system/docs/README.md)

## 必需脚本

- [build_outlines_from_novels_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outlines_from_novels_v18.py)
- [novel_splitter_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_splitter_v18.py)
- [build_outline_rag_db_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outline_rag_db_v18.py)
- [build_rag_db_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_rag_db_v18.py)
- [novel_generator_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_generator_v18.py)

## 必需配置

- [novel_config_v18.json](/Users/xiaoruan/Desktop/3.25-26小软/system/config/novel_config_v18.json)
- [format_control_v18.json](/Users/xiaoruan/Desktop/3.25-26小软/system/config/format_control_v18.json)
- [format_control_v18.py](/Users/xiaoruan/Desktop/3.25-26小软/system/generators/format_control_v18.py)
- [model_api_keys.json](/Users/xiaoruan/Desktop/3.25-26小软/system/config/model_api_keys.json)
- [hook_tags.json](/Users/xiaoruan/Desktop/3.25-26小软/system/config/hook_tags.json)

## 关键目录

- 原文库：`/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels`
- 梗概库：`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results`
- 输入梗概：`/Users/xiaoruan/Desktop/3.30 小软/故事梗概/modern_romantic_batch_results`
- 梗概向量库：`system/data/rag_db/modern_romantic_outlines`（collection: `splitter_outlines`）
- 片段向量库：`system/data/rag_db/modern_romantic_novel`（collection: `tomato_novels`）
- 输出结果：`system/outputs/generated_novels/result`
- 断点目录：`system/outputs/generated_novels/checkpoint`

## 推荐执行顺序

1. 运行 `build_outlines_from_novels_v18.py` 生成 Splitter 梗概。
2. 运行 `build_outline_rag_db_v18.py` 构建 `splitter_outlines`。
3. 运行 `build_rag_db_v18.py` 构建原文片段库。
4. 运行 `novel_generator_v18.py` 进行生成。
