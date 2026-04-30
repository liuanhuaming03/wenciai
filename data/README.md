# 数据目录说明

- `bestseller/`：爆款正文语料。
- `outline/`：爆款拆解/梗概语料。
- `input/`：当前待生成输入。
- `rag_db/`：本地 Qdrant 向量库，可重建，不入库。

后续目标是把语料整理为：

```text
data/
  corpus/
    bestseller/
    outline/
  input/
    active/
    examples/
  rag_db/
  profiles/
```

目前暂不移动现有语料路径，避免影响生成器配置。

