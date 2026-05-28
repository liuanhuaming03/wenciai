# Qdrant 云端向量库部署记录 v3 (2026-05-11 更新)

> 适配 wenciai_v3 项目，使用独立 Python 环境 `/www/data/rag_venv`，不依赖 wenciai_v3。
> 记录正文片段库 (`tomato_novels`) + 梗概库 (`splitter_outlines`) 完整部署流程。

---

## 一、环境概览

### 服务器
| 项目 | 详情 |
|---|---|
| 服务器 | 火山引擎 ECS，内网 IP `8.130.8.158`，公网 IP `124.174.31.51` |
| 管理面板 | 宝塔 |
| 操作系统 | Ubuntu (用户 `root`,主机名 `iv-yekkx381ds4c5qv827fq`) |
| Docker | 已安装 |

### 关键路径
| 用途 | 路径 |
|---|---|
| 项目根目录 | `/www/wwwroot/wenciai_v3` |
| RAG 引擎目录 | `/www/wwwroot/wenciai_v3/novel-rewrite-engine` |
| Python 虚拟环境 | `/www/wwwroot/wenciai_v3/.venv` |
| 嵌入模型本地路径 | `/www/data/models/sbert-local` (466MB) |
| Qdrant 持久化目录 | `/www/data/qdrant_storage` |
| Qdrant 数据归属 | `/www/data/qdrant_storage/collections/{splitter_outlines,tomato_novels}` |
| 配置文件目录 | `/www/wwwroot/wenciai_v3/novel-rewrite-engine/config/` |
| 数据源(正文) | `data/corpus/bestseller/*.txt` (21 篇) |
| 数据源(梗概) | `data/corpus/outline/*_拆解结果.txt` (22 篇) |
| .env 主配置 | `/www/wwwroot/wenciai_v3/.env` |
| LLM 标签缓存 | `outputs/chunk_label_cache/` |

### 当前部署状态(已验证可用)

| 组件 | 状态 |
|---|---|
| Qdrant Server (Docker) | ✅ 运行中,挂载持久化正常 |
| 嵌入模型 sbert-local | ✅ 466MB 完整加载,384 维 |
| `splitter_outlines` 梗概库 | ✅ 341 条 (outline_book 22 + character_profile 90 + chapter_card 244) |
| `tomato_novels` 正文片段库 | ✅ 4138 条 (snippet 2537 + L1 1601),47MB 持久化 |
| LLM 标签流水线 | ✅ 火山方舟 ARK + DeepSeek,缓存机制工作 |

---

## 二、Qdrant Server 部署

### 启动命令(标准)
```bash
docker run -d --restart always --name wenciai-qdrant \
  -p 6333:6333 \
  -v /www/data/qdrant_storage:/qdrant/storage \
  qdrant/qdrant:latest
```

### ⚠️ 部署前必须先确认挂载目录存在

> 这是上次部署最大的坑——挂载点 `/www/data/qdrant_storage` 不存在时,Docker 会"静默"挂载失败,数据写到容器内部,容器重启后全部丢失。

```bash
# 必须先做这一步
mkdir -p /www/data/qdrant_storage
chmod 755 /www/data/qdrant_storage

# 启动后立即验证两边内容一致(关键!)
docker exec wenciai-qdrant ls -la /qdrant/storage/
ls -la /www/data/qdrant_storage/
# 两边必须看到相同的 aliases/, collections/, raft_state.json
```

### 健康检查
```bash
curl -s http://127.0.0.1:6333/collections | python3 -m json.tool
```

---

## 三、嵌入模型部署 (sbert-local)

### 模型基本信息
- **模型**: `paraphrase-multilingual-MiniLM-L12-v2` (sentence-transformers)
- **向量维度**: 384
- **大小**: 466MB

### 关键文件清单(必须齐全)
```
/www/data/models/sbert-local/
├── 1_Pooling/
├── config.json
├── config_sentence_transformers.json
├── model.safetensors          ← 449MB,核心权重
├── modules.json
├── README.md
├── sentence_bert_config.json
├── tokenizer.json              ← 17MB
└── tokenizer_config.json
```

### 部署方式: 本地 Mac 打包上传(推荐)

**避坑**: 不要从服务器走 hf-mirror 下载——网络不稳定,且 HF 缓存目录是软链接结构,tar 打包后会断裂。**正确做法是在 Mac 上用 `SentenceTransformer.save()` 导出实体文件**:

```bash
# 在 Mac 本地执行
python3 -c "
from sentence_transformers import SentenceTransformer
m = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
m.save('/Users/ruanjingyi/Desktop/sbert-local')
"

# 打包并上传
cd /Users/ruanjingyi/Desktop
tar -czhf sbert-local.tar.gz sbert-local/
# 从本地传模型到服务器（需要知道服务器公网 IP，如 124.174.31.51）
scp sbert-local.tar.gz root@124.174.31.51:/www/data/
# 如果 SSH 端口不是 22，用 scp -P <端口>
```

### 服务器端解压
```bash
mkdir -p /www/data/models/sbert-local
tar -xzf /www/data/sbert-local.tar.gz -C /www/data/models/sbert-local
ls -lh /www/data/models/sbert-local/   # 期望看到 model.safetensors 449MB
```

### 加载验证
```bash
source /www/wwwroot/wenciai_v3/.venv/bin/activate
python3 -c "
from sentence_transformers import SentenceTransformer
m = SentenceTransformer('/www/data/models/sbert-local')
v = m.encode(['测试中文 embedding'])
print('维度:', v.shape)  # 期望: (1, 384)
"
```

---

## 四、Python 环境与依赖

### 虚拟环境（独立于项目，位于 /www/data/）

```bash
# 创建独立环境（不依赖 wenciai_v3 或 wenciai_v2 目录）
python3 -m venv /www/data/rag_venv

# 安装依赖 (CPU 版 PyTorch)
/www/data/rag_venv/bin/pip install --upgrade pip
/www/data/rag_venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
/www/data/rag_venv/bin/pip install qdrant-client sentence-transformers tqdm requests

# 验证
/www/data/rag_venv/bin/python3 -c "from qdrant_client import QdrantClient; from sentence_transformers import SentenceTransformer; print('环境就绪')"
```

当前版本:
- torch 2.11.0+cpu
- sentence-transformers 5.4.1
- qdrant-client 1.17.1
- tqdm 4.67.3
- requests 2.33.1

> ⚠️ 不要装默认 PyTorch(会拉 1GB+ CUDA 全家桶,服务器无 GPU,白浪费空间)。
> ⚠️ 环境放在 `/www/data/rag_venv` 而非项目目录下，删项目不影响向量库重建。

---

## 五、配置文件

### 5.1 `config/model_api_keys.json` (火山 LLM 调用配置)

```json
{
  "_comment": "chunk_labeler 用 'volc' 别名读取本配置",
  "volc": {
    "api_key": "",
    "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "model_id": "deepseek-v3-2-251201"
  },
  "volcengine": {
    "api_key": "",
    "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "model_id": "deepseek-v3-2-251201"
  }
}
```

**关键**:
- 顶层 key 必须叫 `volc`(chunk_labeler 默认 `model_name="volc"`,会去查 `MODEL_CFG["volc"]`)
- `volcengine` 顶层留作兼容旧引用
- `api_key` 字段留空,**靠环境变量注入**(更安全)

### 5.2 `.env` (项目主配置)

路径: `/www/wwwroot/wenciai_v3/.env`

```bash
# 文辞AI 环境配置
OAUTH_ENABLED=true
FLASK_ENV=production
FLASK_SECRET_KEY=<生产环境强密钥>
KANBAN_BASE_URL=https://manager.tianzhi8888.com
KANBAN_CLIENT_ID=wenci
KANBAN_CLIENT_SECRET=<看板系统颁发>
KANBAN_REDIRECT_URI=http://124.174.31.51/auth/callback
FRONTEND_URL=http://124.174.31.51

# 火山引擎 API Key (Flask 主程序读)
VOLCENGINE_API_KEY=<火山方舟 API Key>

# RAG 构建相关 (chunk_labeler 读 VOLC_API_KEY,需要单独 export 或写入)
VOLC_API_KEY=<同上,值与 VOLCENGINE_API_KEY 一致>
QDRANT_URL=http://127.0.0.1:6333
RAG_EMBED_MODEL=/www/data/models/sbert-local
```

> ⚠️ `chunk_labeler.py` 内部用 `_pick_model_config("volc")` 读 key,环境变量名是 `VOLC_API_KEY` 而非 `VOLCENGINE_API_KEY`。.env 里两个都写,两边都能用。

### 5.3 其它配置文件(无需手动修改,git 同步)

| 文件 | 用途 |
|---|---|
| `config/rag_chunk_build.json` | 切块参数 / 向量库参数 / 标签词表 |
| `config/rag_outline_build.json` | 梗概库构建参数 |
| `config/chunk_label_schema_v2.json` | LLM 标签 schema |
| `config/chunk_label_prompt_v2.md` | LLM 标签 prompt 模板 |
| `config/chunk_labeler.json` | 标注运行时参数(批大小、上下文长度等) |
| `config/chunk_tag_taxonomy_v1.md` | 标签体系定义 |
| `config/format_control.json` | 生成格式控制 |
| `config/novel_config.json` | 小说生成主配置 |
| `config/outline_schema_hints.json` | 梗概 schema 提示 |
| `config/outline_schema_taxonomy.json` | 梗概类型分类 |
| `config/semantic_chunker.json` | 语义切块参数 |

---

## 六、构建命令

### 6.0 一键重建（推荐）

```bash
bash /www/wwwroot/wenciai_v3/rebuild_rag.sh
```

脚本自动设置环境变量、清缓存、全量重建并输出结果数量。

### 6.1 构建梗概库 (splitter_outlines)

```bash
cd /www/wwwroot/wenciai_v3/novel-rewrite-engine

export QDRANT_URL=http://127.0.0.1:6333
export RAG_EMBED_MODEL=/www/data/models/sbert-local
export PYTHONPATH="$PWD:$PYTHONPATH"

/www/data/rag_venv/bin/python3 scripts/rebuild_rag.py --skip-chunks --skip-export
```

预期结果:
- 22 篇 outline 文件 → 341 条向量(outline_book 22 + character_profile 90 + chapter_card 244)
- 耗时: < 1 分钟(无需调 LLM)

### 6.2 构建正文片段库 (tomato_novels)

```bash
cd /www/wwwroot/wenciai_v3/novel-rewrite-engine

export QDRANT_URL=http://127.0.0.1:6333
export RAG_EMBED_MODEL=/www/data/models/sbert-local
export PYTHONPATH="$PWD:$PYTHONPATH"
 export VOLC_API_KEY="<火山方舟 API Key>"

/www/data/rag_venv/bin/python3 scripts/rebuild_rag.py --skip-outlines --skip-export 2>&1 | tee /tmp/rag_chunk.log
```

预期结果:
- 21 篇 → 约 4100 条向量(snippet ~2500 + L1 ~1600)
- 耗时: 2-5 分钟(LLM 调用 + 缓存命中,实际 LLM 调用约 300 次)

### 6.3 一次性全量重建

```bash
/www/data/rag_venv/bin/python3 scripts/rebuild_rag.py 2>&1 | tee /tmp/rag_full.log
```

注意 `rag_chunk_build.json` 中 `reset_collection: true`,每次重建会清空 collection。

### 6.4 关于 `--help`

```
usage: rebuild_rag.py [-h] [--skip-chunks] [--skip-outlines] [--skip-export]

  --skip-chunks    跳过正文 chunk RAG 重建
  --skip-outlines  跳过梗概 RAG 重建
  --skip-export    跳过 RAG workspace 导出
```

注意:**没有 `--limit` 参数**。如果要小规模试跑,需要手动挪走数据(下面一节)。

---

## 七、小规模试跑技巧

如果担心一次性烧 token 过多,先试跑 2 篇:

```bash
cd /www/wwwroot/wenciai_v3/novel-rewrite-engine/data/corpus

# 备份 + 只留 2 篇
mkdir -p bestseller_full_backup outline_full_backup
mv bestseller/*.txt bestseller_full_backup/
mv outline/*.txt outline_full_backup/

cp bestseller_full_backup/001_*.txt bestseller/
cp bestseller_full_backup/004_*.txt bestseller/
cp outline_full_backup/001_*.txt outline/
cp outline_full_backup/004_*.txt outline/

# 试跑(几十秒)
cd ..
python3 scripts/rebuild_rag.py --skip-outlines --skip-export

# 试跑通过后,还原全量数据
cd data/corpus
cp bestseller_full_backup/*.txt bestseller/
cp outline_full_backup/*.txt outline/
```

---

## 八、验证清单

### 8.1 Qdrant 服务
```bash
# 容器在跑
docker ps | grep qdrant

# API 响应
curl -s http://127.0.0.1:6333/collections | python3 -m json.tool
# 期望: {"collections": [{"name":"splitter_outlines"},{"name":"tomato_novels"}]}
```

### 8.2 collection 状态
```bash
# 梗概库
curl -s http://127.0.0.1:6333/collections/splitter_outlines | python3 -m json.tool | grep -E "points_count|status"
# 期望: status=green, points_count=341

# 正文片段库
curl -s http://127.0.0.1:6333/collections/tomato_novels | python3 -m json.tool | grep -E "points_count|status"
# 期望: status=green, points_count≈4138
```

### 8.3 持久化验证(关键!)
```bash
ls -la /www/data/qdrant_storage/collections/
du -sh /www/data/qdrant_storage/
# 期望: 包含 splitter_outlines/ 和 tomato_novels/, 总大小 ~50MB
```

### 8.4 抽样看一条数据
```bash
curl -s -X POST http://127.0.0.1:6333/collections/tomato_novels/points/scroll \
  -H "Content-Type: application/json" \
  -d '{"limit":1,"with_payload":true,"with_vector":false}' | python3 -m json.tool | head -40
```

期望看到:`scene_summary`、`narrative_function`、`emotion_tag_text`、`reader_effect_tag_text` 等字段有具体内容。

---

## 九、关于 label_source 字段(避坑说明)

构建完成后会看到:
```
标签来源分布:
  fallback_rule        3597
  llm_scene_label_v2    541
```

**这看起来像 87% 都用了规则 fallback,但其实不是**。

`label_source = fallback_rule` 实际表示"sanitize 时启用了字段补全",**不代表"完全靠规则"**。代码 v25 的设计:LLM 先打一遍标 → patcher 校验/补全字段 → 只要有任何字段被 patcher 改过就标记为 fallback_rule。

**判断 LLM 是否真在工作的正确方法**:看 `outputs/chunk_label_cache/` 缓存文件数 + 抽样看 `narrative_function` / `story_phase_tag` 是否有精准的中英对应。

```bash
# 缓存数 = 实际 LLM 调用次数
ls outputs/chunk_label_cache/ | wc -l

# 抽 100 条 fallback_rule 看真实质量
curl -s -X POST http://127.0.0.1:6333/collections/tomato_novels/points/scroll \
  -H "Content-Type: application/json" \
  -d '{"limit":100,"filter":{"must":[{"key":"label_source","match":{"value":"fallback_rule"}}]}}' \
  | python3 -m json.tool | grep -E "narrative_function|story_phase" | head -20
```

如果看到 `narrative_function: "证据形成"` + `story_phase_tag: "truth_assembly"` 这种语义对齐的标签,说明 LLM 真在工作,质量没问题。

---

## 十、常见错误与排查

| 错误 | 根因 | 解决 |
|---|---|---|
| 启动 Qdrant 后 storage 目录 link count = 0 | 挂载目录不存在 | `mkdir -p /www/data/qdrant_storage` 后重启容器 |
| `Service internal error: Can't create directory for collection` | 同上,挂载断裂 | 同上 |
| `model.safetensors not found` | hf-mirror 下载断流 | 改从 Mac 本地打包上传 |
| `model_type key missing in config.json` | tar 打包了软链接 | 用 `SentenceTransformer.save()` 导出实体文件再 tar |
| `ModuleNotFoundError: chunk_labeler` | PYTHONPATH 没设 | `export PYTHONPATH="$PWD/generators/rag:$PWD/generators:$PYTHONPATH"` |
| `火山引擎 ARK 模型配置不完整` | 环境变量名错或 json 缺 volc 顶层 key | 检查 `VOLC_API_KEY`(不是 `VOLCENGINE_API_KEY`)+ json 顶层有 `volc` |
| 401 Unauthorized | API key 失效或被禁用 | 火山控制台重新生成 |
| 全部 chunk 标签都是 fallback_rule(占比 100%) | LLM 配置不通 | 跑 `chunk_labeler._pick_model_config("volc")` 看 api_key/base_url/model_id 是否齐 |
| 标签来源 87% 都是 fallback_rule | **正常情况,见第九节** | 看缓存数和抽样验证 |

---

## 十一、安全清单(密钥管理)

⚠️ **必须做的安全实践**:

1. **API Key 不入 git**: `.env` 加入 `.gitignore`,`config/model_api_keys.json` 的 `api_key` 字段保持空字符串
2. **临时 export 用空格前缀**: ` export VOLC_API_KEY="..."` (前置空格,bash `HISTCONTROL=ignorespace` 默认会跳过)
3. **Key 泄露后立即轮换**: 火山控制台 → API Key 管理 → 删除旧 key + 生成新 key
4. **截图前打码**: 任何包含 .env / json 内容的截图,先把 `api_key` / `secret` 字段值用 `***` 替换

---

## 十二、API 端点速查

火山方舟 ARK (DeepSeek):
```
Base URL: https://ark.cn-beijing.volces.com/api/v3
Model:    deepseek-v3-2-251201
两种端点:
  /chat/completions  (标准 OpenAI 兼容)
  /responses         (新版 Response API,chunk_labeler 用这个)
```

测试 key + model 是否能用:
```bash
curl -sS -X POST https://ark.cn-beijing.volces.com/api/v3/chat/completions \
  -H "Authorization: Bearer $VOLC_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v3-2-251201","messages":[{"role":"user","content":"hi"}],"max_tokens":5}'
```

---

## 十三、下次部署的最快路径

### 全新环境从零部署

```bash
# 一键部署（自动完成以下所有步骤）
bash /www/wwwroot/wenciai_v3/deploy_qdrant.sh --volc-key "你的APIKey"
```

或手动按顺序:

1. **建挂载目录** → `mkdir -p /www/data/qdrant_storage`
2. **起 Qdrant 容器** → 上面 `docker run` 命令
3. **创建独立 Python 环境** → `python3 -m venv /www/data/rag_venv`
4. **装依赖** → `/www/data/rag_venv/bin/pip install torch qdrant-client sentence-transformers tqdm requests`
5. **本地打包模型** → Mac 上 `SentenceTransformer.save()` + scp 到 `/www/data/models/sbert-local`
6. **一键重建** → `bash /www/wwwroot/wenciai_v3/rebuild_rag.sh`

### 已有环境仅重建向量库

```bash
bash /www/wwwroot/wenciai_v3/rebuild_rag.sh
```

预计总耗时: **5-10 分钟**（无需重建环境，仅 LLM 标注 + 向量写入）

---

**记录人**: 阮景怡 (xiaoruan)
**最后部署日期**: 2026-05-11
**部署状态**: ✅ 全部组件可用（独立环境 `/www/data/rag_venv`）
