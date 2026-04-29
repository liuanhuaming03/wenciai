# Qdrant迁移与语义切块MVP方案

这版改造的目标是：

- 保留现有逐章生成和 trace 结构
- 正文库和梗概库完全切到 `Qdrant`
- 把正文切块从“纯规则组句”升级为“章节内语义切块优先，失败回退规则切块”

## 已接入的文件

- `/Users/xiaoruan/Desktop/4.10 小软/small_system_v2/generators/rag/vector_store_adapter.py`
- `/Users/xiaoruan/Desktop/4.10 小软/small_system_v2/generators/rag/semantic_chunker_v1.py`
- `/Users/xiaoruan/Desktop/4.10 小软/small_system_v2/generators/rag/build_chunk_rag_v19.py`
- `/Users/xiaoruan/Desktop/4.10 小软/small_system_v2/generators/rag/build_outline_rag_v19.py`
- `/Users/xiaoruan/Desktop/4.10 小软/small_system_v2/generators/rag/export_rag_db.py`
- `/Users/xiaoruan/Desktop/4.10 小软/small_system_v2/generators/novel_generator_v18.py`

## 现在的结构

### 向量库层

- 统一使用 `Qdrant` 本地持久化
- 通过 `vector_store_adapter.py` 暴露相同接口：
  - `add(...)`
  - `query(...)`
  - `get(...)`
  - `count()`

### 正文切块层

- `intro` 仍然整段保留，不切分
- `chapter` 默认走 `semantic` 模式
- `semantic` 模式会：
  - 先切句
  - 对句子做 embedding
  - 计算相邻句语义断点
  - 优先在高断点处分出 scene
- 如果语义切块失败，会自动回退旧的规则切块

## 最小使用方式

前提是本地已安装 `qdrant-client`。

正文库：

```bash
python3 generators/rag/build_chunk_rag_v19.py --model fallback --split-mode semantic
```

梗概库：

```bash
python3 generators/rag/build_outline_rag_v19.py
```

生成器会直接读取同一路径下的 Qdrant 本地库，不再需要切换后端参数。

## 推荐使用顺序

1. 安装 `qdrant-client`
2. 用 `semantic split` 重建两套库
3. 导出并验证 HTML 和生成器检索结果

## 这一版的边界

- 这版是最小 MVP，不改你现有标签体系
- 主标签仍然是章节卡继承
- `Qdrant` 过滤只覆盖当前主链已用到的查询结构：
  - 精确匹配
  - `$in`
  - `$and`
- 更复杂的 hybrid / BM25 / rerank 这版还没加

## 下一步最值得做的增强

- 给 `Qdrant` 增加 sparse / hybrid 检索
- 把 `retrieval_text` 单独作为检索文本主字段
- 给语义切块加入“章节卡拍点锚定”，让断点更贴近章节功能
