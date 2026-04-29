# 文档总入口

这一层只保留当前有效的架构说明，统一到 v18 生成链路。

## 当前系统定位

当前系统是“**Splitter 单模式梗概构建 + 双层RAG + v18生成 + v18格式控制**”。

主流程：

1. 原文 -> `build_outlines_from_novels_v18.py`（调用 `novel_splitter_v18.py`）
2. 梗概入库 -> `build_outline_rag_db_v18.py`（collection: `splitter_outlines`）
3. 原文片段入库 -> `build_rag_db_v18.py`（collection: `tomato_novels`）
4. 输入梗概生成 -> `novel_generator_v18.py`
5. 格式后处理 -> `format_control_v18.py` + `format_control_v18.json`

## 常用命令（v18）

```bash
# 1) Splitter 生成梗概
/Users/xiaoruan/Desktop/3.25-26小软/.venv/bin/python /Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outlines_from_novels_v18.py \
  --input "/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels" \
  --output "/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results" \
  --splitter-output "/Users/xiaoruan/Desktop/3.30 小软/故事梗概/top100_results" \
  --splitter-preset deepseek \
  --overwrite

# 2) 构建梗概向量库
/Users/xiaoruan/Desktop/3.25-26小软/.venv/bin/python /Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_outline_rag_db_v18.py

# 3) 构建原文片段向量库
/Users/xiaoruan/Desktop/3.25-26小软/.venv/bin/python /Users/xiaoruan/Desktop/3.25-26小软/system/generators/build_rag_db_v18.py

# 4) 生成小说
python3 /Users/xiaoruan/Desktop/3.25-26小软/system/generators/novel_generator_v18.py "你的梗概.txt"
```

## 文档分类（当前保留）

除了这份总说明外，其余文档统一按用途放在子目录：

- `architecture/`
  系统结构、目录映射

- `standards/`
  评分标准、规则文档

- `analysis/`
  对照总结、风格分析

- `generator_notes/`
  当前主文档：
  [novel_generator_system_v18_overview.md](/Users/xiaoruan/Desktop/3.25-26小软/system/docs/generator_notes/novel_generator_system_v18_overview.md)  
  [rag_pipeline_v18.md](/Users/xiaoruan/Desktop/3.25-26小软/system/docs/generator_notes/rag_pipeline_v18.md)

- `references/`
  外部参考资料和原始材料

## 以后新增文档怎么放

- 系统设计、目录映射：
  放 `architecture/`

- 评分规则、判断标准：
  放 `standards/`

- 版本对照、分析总结：
  放 `analysis/`

- 生成器优化记录：
  放 `generator_notes/`

- 外部资料、论文、下载材料：
  放 `references/`

根层不要再新增新的说明文件，默认只保留这 1 份 `README.md`。
