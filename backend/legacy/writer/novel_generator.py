#!/usr/bin/env python3
"""
Archived: not used by current generation chain.

番茄热榜短篇小说生成器 v18

功能：
  - 根据梗概生成10章短篇小说（8k-12k字）
  - 番茄热榜风格：对话密、节奏快、第一人称、强钩子
  - 第4章内置付费卡点提示词
  - 章节间内容连贯（摘要接续）
  - 取消AI词库替换（保留原词输出）
  - 三模型接口可选（DeepSeek / Kimi / Qwen）
  - 中文小说排版：顶格/缩进可配置，段间格式可配置
  - 爆款格式后处理：短句切分、噪音行清理、对话段落化
  - [v18新增] RAG检索升级：按style_tag分类检索（对话/动作/情绪），
    分组展示给模型，提示词明确要求模仿句式节奏而非照抄内容

依赖：
  novel_config_v18.json   — 提示词和参数
  model_api_keys.json     — API密钥
"""

import argparse, json, os, re, sys, time
from datetime import datetime
from pathlib import Path
from functools import lru_cache
import requests

# ═══════════════════════════════════════════
#  路径
# ═══════════════════════════════════════════
ROOT       = Path(__file__).resolve().parent
CFG_PATH   = ROOT / "config" / "novel_config_v18.json"
FORMAT_CFG_PATH = ROOT / "config" / "format_control_v18.json"
FORMAT_LIB_PATH = ROOT / "format_control_v18.py"
KEYS_PATH  = ROOT / "config" / "model_api_keys.json"
# output/data 目录放在 backend/ 级别
_BACKEND_ROOT = ROOT.parent.parent  # backend/
OUT_DIR    = _BACKEND_ROOT / "output" / "generated_novels"
OL_DIR     = _BACKEND_ROOT / "data"  / "outlines"


# ═══════════════════════════════════════════
#  配置加载
# ═══════════════════════════════════════════
def _load(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"【警告】{path.name} 加载失败: {e}")
    else:
        print(f"【警告】文件未找到: {path}")
    return {}

C  = _load(CFG_PATH)          # 主配置
FC = _load(FORMAT_CFG_PATH)   # 格式控制配置
KC = _load(KEYS_PATH)         # 模型密钥

def _get(conf: dict, key: str, default=None):
    cur = conf
    for k in key.split("."):
        if not isinstance(cur, dict): return default
        cur = cur.get(k)
        if cur is None: return default
    return cur

def c(key: str, default=None):
    return _get(C, key, default)

def f(key: str, default=None):
    v = _get(FC, key, None)
    return default if v is None else v

def cfgv(key: str, default=None):
    """格式相关读取：优先格式配置，其次主配置。"""
    v = f(key, None)
    if v is not None:
        return v
    return c(key, default)

def _load_formatter():
    if not FORMAT_LIB_PATH.exists():
        return None
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("format_control_v18", FORMAT_LIB_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        print(f"【警告】格式控制脚本加载失败: {e}")
        return None

FMT = _load_formatter()

# 字数参数
W_MIN    = c("word_count.total_min",    8000)
W_TARGET = c("word_count.total_target", 9000)
W_MAX    = c("word_count.total_max",    12000)
N_CH     = c("word_count.total_chapters", 10)

# 模型列表
MODELS   = c("llm_settings.supported_models", ["volcengine"])
DEF_MOD  = c("llm_settings.default_model", "volcengine")
TEMPS    = c("llm_settings.temperatures", {})
RAG_CFG  = c("rag_settings", {}) or {}
OUTLINE_RAG = c("outline_rag", {}) or {}


# ═══════════════════════════════════════════
#  模型配置
# ═══════════════════════════════════════════
def _build_model_cfg() -> dict:
    result = {}
    for name in [k for k in KC if not k.startswith("_")]:
        def pick(env, keys, fb=""):
            v = os.getenv(env, "").strip()
            if v: return v
            cur = KC
            for k in keys:
                if not isinstance(cur, dict): break
                cur = cur.get(k)
            return cur.strip() if isinstance(cur, str) and cur.strip() else fb
        result[name] = {
            "api_key":  pick(f"{name.upper()}_API_KEY",  [name, "api_key"]),
            "base_url": pick(f"{name.upper()}_BASE_URL", [name, "base_url"]),
            "model_id": pick(f"{name.upper()}_MODEL_ID", [name, "model_id"]),
        }
    return result

MODEL_CFG = _build_model_cfg()


# ═══════════════════════════════════════════
#  LLM调用
# ═══════════════════════════════════════════
def llm(system: str, user: str, model: str = DEF_MOD,
        max_tokens: int = 1600, temperature: float = 0.85) -> str:
    conf    = MODEL_CFG.get(model, {})
    api_key = conf.get("api_key", "").strip()
    if not api_key:
        raise RuntimeError(f"[{model}] API Key 未配置")

    is_volc = "volces.com" in conf.get("base_url", "")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    retry   = c("llm_settings.retry_times", 3)
    sleep   = c("llm_settings.retry_sleep", 2)

    if is_volc:
        url     = conf["base_url"].rstrip("/") + "/responses"
        payload = {
            "model":             conf["model_id"],
            "stream":            False,
            "temperature":       temperature,
            "max_output_tokens": int(max_tokens),
            "input": [{"role": "user", "content": [
                {"type": "input_text", "text": f"{system}\n\n{user}"}
            ]}],
        }
    else:
        url     = conf["base_url"].rstrip("/") + "/chat/completions"
        payload = {
            "model":       conf["model_id"],
            "temperature": temperature,
            "stream":      False,
            "messages":    [{"role": "system", "content": system},
                            {"role": "user",   "content": user}],
            "max_tokens":  int(max_tokens),
        }

    last_err = None
    for attempt in range(1, retry + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=120)
            r.raise_for_status()
            d = r.json()
            return (d["output"][0]["content"][0]["text"].strip() if is_volc
                    else d["choices"][0]["message"]["content"].strip())
        except Exception as e:
            last_err = e
            if attempt < retry:
                print(f"\n  【重试{attempt}】{e}")
                time.sleep(sleep * attempt)
    raise last_err


# ═══════════════════════════════════════════
#  RAG 检索（可选）
# ═══════════════════════════════════════════
def _rag_enabled() -> bool:
    return bool(RAG_CFG.get("enabled", False))


def _outline_rag_enabled() -> bool:
    return bool(OUTLINE_RAG.get("enabled", False))


@lru_cache(maxsize=1)
def _get_rag_collection():
    if not _rag_enabled():
        return None
    # 支持相对路径（相对于项目根目录）和绝对路径
    db_dir = Path(RAG_CFG.get("db_dir", ""))
    if not db_dir.is_absolute():
        db_dir = (ROOT.parent.parent / db_dir).resolve()
    if not db_dir.exists():
        print(f"【RAG】数据库路径不存在：{db_dir}")
        return None
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except Exception as e:
        print(f"【RAG】chromadb 不可用，已跳过：{e}")
        return None
    try:
        client = chromadb.PersistentClient(path=str(db_dir))
        # 与 build_rag_db_v2.py 保持一致，使用多语言句向量模型
        _embed_model = os.getenv(
            "RAG_EMBED_MODEL",
            str(RAG_CFG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        )
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=_embed_model
        )
        name = RAG_CFG.get("collection_name", "tomato_novels")
        return client.get_or_create_collection(name=name, embedding_function=ef)
    except Exception as e:
        print(f"【RAG】向量库初始化失败：{e}")
        return None


@lru_cache(maxsize=1)
def _get_outline_collection():
    if not _outline_rag_enabled():
        return None
    db_dir = Path(OUTLINE_RAG.get("db_dir", "")).expanduser()
    if not db_dir.is_absolute():
        db_dir = (ROOT.parent.parent / db_dir).resolve()
    if not db_dir.exists():
        print(f"【梗概RAG】数据库路径不存在：{db_dir}")
        return None
    try:
        import chromadb
        from chromadb.utils import embedding_functions
    except Exception as e:
        print(f"【梗概RAG】chromadb 不可用，已跳过：{e}")
        return None
    try:
        client = chromadb.PersistentClient(path=str(db_dir))
        _embed_model = os.getenv(
            "RAG_EMBED_MODEL",
            str(OUTLINE_RAG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        )
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=_embed_model
        )
        name = OUTLINE_RAG.get("collection_name", "romantic_outlines")
        return client.get_or_create_collection(name=name, embedding_function=ef)
    except Exception as e:
        print(f"【梗概RAG】向量库初始化失败：{e}")
        return None


@lru_cache(maxsize=1)
def _load_sentence_templates() -> dict:
    path_str = str(RAG_CFG.get("sentence_template_path", "")).strip()
    if not path_str:
        return {}
    p = Path(path_str)
    if not p.is_absolute():
        p = (ROOT.parent.parent / p).resolve()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"【RAG】句式模板加载失败：{e}")
        return {}


def _query_templates(key: str, fallback: list) -> list:
    data = _load_sentence_templates()
    vals = data.get(key, []) if isinstance(data, dict) else []
    vals = [v.strip() for v in vals if isinstance(v, str) and v.strip()]
    return vals or fallback


def build_outline_query(outline: str) -> str:
    parts = [
        f"梗概:{outline[:800]}",
    ]
    q = "\n".join([p for p in parts if p.strip()])
    max_chars = int(OUTLINE_RAG.get("max_query_chars", 800))
    return q[:max_chars]


def get_top_sources_from_outline(outline: str) -> list:
    if not _outline_rag_enabled():
        return []
    col = _get_outline_collection()
    if not col:
        return []
    top_n = int(OUTLINE_RAG.get("top_n_sources", 8))
    query = build_outline_query(outline)
    try:
        res = col.query(query_texts=[query], n_results=top_n, include=["metadatas", "distances"])
    except Exception as e:
        print(f"【梗概RAG】检索失败：{e}")
        return []
    metas = (res or {}).get("metadatas", [[]])
    dists = (res or {}).get("distances", [[]])
    metas = metas[0] if metas and isinstance(metas[0], list) else []
    dists = dists[0] if dists and isinstance(dists[0], list) else []
    hits = []
    for idx, m in enumerate(metas):
        if not isinstance(m, dict):
            continue
        src = m.get("source")
        if not src or any(hit.get("source") == src for hit in hits):
            continue
        dist = dists[idx] if idx < len(dists) else None
        sim = 0.0 if dist is None else 1.0 / (1.0 + max(float(dist), 0.0))
        hits.append({
            "source": src,
            "distance": None if dist is None else round(float(dist), 6),
            "score": round(sim, 6),
        })
    return hits


def build_rag_queries(outline: str, ch: dict,
                      scene_card: dict, prev_summary: dict) -> list:
    base = [
        f"梗概:{outline[:300]}",
    ]
    plot_q = "\n".join(base + [
        f"本章剧情:{ch.get('plot','')}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        f"上章摘要:{(prev_summary or {}).get('what','')}",
    ])
    emo_q = "\n".join(base + [
        f"情绪:{ch.get('emotion','')}",
        "压迫感/紧张/爽感/甜感的场景句式",
    ])
    dia_q = "\n".join(base + [
        "高冲突短句对话",
        "情绪直接的台词与动作",
        f"本章剧情:{ch.get('plot','')}",
    ])
    max_chars = int(RAG_CFG.get("max_query_chars", 600))
    return [plot_q[:max_chars], emo_q[:max_chars], dia_q[:max_chars]]


def _pack_rag_chunks(docs: list) -> str:
    max_each = int(RAG_CFG.get("max_chunk_chars", 260))
    max_total = int(RAG_CFG.get("max_total_chars", 1200))
    out, total, seen = [], 0, set()
    for d in docs:
        if not d:
            continue
        s = re.sub(r"\s+", " ", d).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        if len(s) > max_each:
            s = s[:max_each].rstrip("，,。.!！?？") + "。"
        if total + len(s) > max_total:
            break
        out.append(s)
        total += len(s)
    return "\n".join(out)


def _normalize_source_name(source: str) -> str:
    s = str(source or "").strip()
    if not s:
        return ""
    return re.sub(r"^0*(\d+)_", lambda m: f"{int(m.group(1))}_", s)


def _source_aliases(source: str) -> list:
    s = str(source or "").strip()
    if not s:
        return []
    aliases = []

    def add(val: str):
        if val and val not in aliases:
            aliases.append(val)

    add(s)
    normalized = _normalize_source_name(s)
    add(normalized)

    match = re.match(r"^(\d+)_(.+)$", normalized)
    if match:
        number = int(match.group(1))
        suffix = match.group(2)
        for width in (2, 3):
            add(f"{number:0{width}d}_{suffix}")
    return aliases


def _expand_source_names(sources: list) -> list:
    expanded = []
    for source in sources or []:
        for alias in _source_aliases(source):
            if alias not in expanded:
                expanded.append(alias)
    return expanded


def _source_names(source_hits: list) -> list:
    names = []
    for item in source_hits or []:
        src = item.get("source") if isinstance(item, dict) else item
        normalized = _normalize_source_name(src)
        if normalized and normalized not in names:
            names.append(normalized)
    return names


def _build_source_limits(source_hits: list, base_limit: int) -> dict:
    if not source_hits:
        return {}
    hits = [h for h in source_hits if isinstance(h, dict) and h.get("source")]
    if not hits:
        return {src: base_limit for src in _source_names(source_hits)}
    scores = [float(h.get("score", 0.0) or 0.0) for h in hits]
    lo, hi = min(scores), max(scores)
    span = hi - lo
    limits = {}
    for rank, hit in enumerate(hits, 1):
        src = _normalize_source_name(hit["source"])
        score = float(hit.get("score", 0.0) or 0.0)
        norm = 1.0 if span <= 1e-9 else (score - lo) / span
        if rank == 1 or norm >= 0.80:
            limit = max(base_limit + 2, 5)
        elif rank <= 2 or norm >= 0.55:
            limit = max(base_limit + 1, 4)
        elif norm <= 0.20:
            limit = 1
        else:
            limit = base_limit
        limits[src] = limit
    return limits

def _extract_rag_constraints(text: str) -> str:
    if not text:
        return "（无）"
    sample_max = int(RAG_CFG.get("constraint_sample_chars", 1200))
    t = text[:sample_max]
    paras = [p.strip() for p in re.split(r"\n+", t) if p.strip()]
    sents = [s.strip() for s in re.split(r"[。！？!?]", t) if s.strip()]

    if not sents:
        return "（无）"

    # 1) 句长均值 / 2) 句长标准差 / 3) 短句比例
    sent_lens = [len(s) for s in sents]
    avg_len = int(sum(sent_lens) / max(len(sent_lens), 1))
    mean = sum(sent_lens) / max(len(sent_lens), 1)
    std_len = (sum((x - mean) ** 2 for x in sent_lens) / max(len(sent_lens), 1)) ** 0.5
    short_ratio = int(sum(1 for x in sent_lens if x < 8) * 100 / max(len(sent_lens), 1))

    # 4) 感叹+反问密度
    rhetorical_words = ["难道", "怎么", "凭什么", "为什么", "谁给你的"]
    exclaim_q = t.count("！") + t.count("!") + t.count("？") + t.count("?")
    rhetoric_hit = sum(t.count(w) for w in rhetorical_words)
    exq_density = int((exclaim_q + rhetoric_hit) * 100 / max(len(sents), 1))

    # 5) 口语字密度
    oral_particles = ["吧", "呢", "啊", "嘛", "呀", "哎", "哦", "呗", "哈"]
    oral_cnt = sum(t.count(w) for w in oral_particles)
    oral_density = round(oral_cnt * 100 / max(len(t), 1), 2)

    # 6) 动作字密度
    action_verbs = [
        "推", "拽", "扯", "抓", "攥", "掐", "压", "逼", "退", "靠", "砸", "扔", "撞",
        "扑", "跪", "抬", "掀", "甩", "拍", "冲", "盯", "钉", "按"
    ]
    action_cnt = sum(t.count(v) for v in action_verbs)
    action_density = round(action_cnt * 100 / max(len(t), 1), 2)

    # 7) 段首词型分布（人称/动词起首）
    pronouns = set("我你他她它咱您")
    verb_heads = set("说问看盯推拽扯抓攥掐压逼退靠砸扔撞扑跪抬掀甩拍冲笑哭骂")
    pv_head = 0
    for p in paras:
        c0 = p[0]
        if c0 in pronouns or c0 in verb_heads:
            pv_head += 1
    para_start_ratio = int(pv_head * 100 / max(len(paras), 1))

    # 8) 连续短段数（连续>=3个单句段）
    short_para_flags = [len(re.split(r"[。！？!?]", p)) <= 2 and len(p) <= 40 for p in paras]
    streak = 0
    runs_ge3 = 0
    for flag in short_para_flags:
        if flag:
            streak += 1
        else:
            if streak >= 3:
                runs_ge3 += 1
            streak = 0
    if streak >= 3:
        runs_ge3 += 1

    # 9) 叠词频率
    redup_cnt = len(re.findall(r"([\u4e00-\u9fff])\1", t))
    redup_density = round(redup_cnt * 100 / max(len(t), 1), 2)

    # 10) 对话均长 + 对话占比（沿用）
    dialog_sents = [s for s in sents if ("“" in s or "【" in s or "”" in s or "】" in s)]
    dialog_ratio = int(len(dialog_sents) * 100 / max(len(sents), 1))
    dialog_avg_len = int(sum(len(s) for s in dialog_sents) / max(len(dialog_sents), 1)) if dialog_sents else 0

    # 11) 身体感受/直接心理比值
    direct_psy = ["感到", "觉得", "心里想", "内心", "意识到", "不禁", "涌上", "莫名", "蓦然", "情不自禁", "难以言喻"]
    body_feel = ["手心", "手指", "心跳", "心脏", "喉咙", "背脊", "脸", "眼眶", "腿", "发抖", "颤", "汗", "沉甸甸", "紧缩"]
    direct_cnt = sum(t.count(w) for w in direct_psy)
    body_cnt = sum(t.count(w) for w in body_feel)
    body_ratio = round(body_cnt / max(direct_cnt, 1), 2)

    # 12) 否定强化密度
    negation_strong = ["什么都没", "什么也没", "从没有", "从来没", "一次都没", "根本没", "根本不", "完全没", "根本不可能", "一点都不"]
    neg_cnt = sum(t.count(w) for w in negation_strong)
    neg_density = round(neg_cnt * 1000 / max(len(t), 1), 2)

    # 13) 纯动作行比例
    action_units = [p.strip() for p in re.split(r"[\n。！？!?]+", t) if p.strip()]
    pure_action_verbs = set("走站坐推拽转抬压扯抓打关拿放翻找按扔塞掀甩拍砸开冲退靠扑跪")
    info_words = ["发现", "知道", "原来", "竟然", "显示", "记录", "转账", "证据", "监控", "合同", "报告"]
    emo_words = ["疼", "痛", "怕", "慌", "汗", "抖", "颤", "冷", "麻", "酸"]
    pure_action_cnt = 0
    for unit in action_units:
        if len(unit) >= 16:
            continue
        if not any(v in unit for v in pure_action_verbs):
            continue
        if any(w in unit for w in info_words):
            continue
        if any(w in unit for w in emo_words):
            continue
        if any(w in unit for w in ['"', "“", "”", "说", "问", "道"]):
            continue
        pure_action_cnt += 1
    pure_action_ratio = int(pure_action_cnt * 100 / max(len(action_units), 1))

    # 高频动作动词（用于具体化）
    freq = []
    for v in action_verbs:
        cnt = t.count(v)
        if cnt:
            freq.append((cnt, v))
    freq.sort(reverse=True)
    top_verbs = "/".join([v for _, v in freq[:5]]) if freq else "推/盯/扯"

    return "\n".join([
        f"1. 句长均值≈{avg_len}字，句长标准差≈{std_len:.1f}，短句(<8字)占比≈{short_ratio}%。",
        f"2. 感叹/反问密度≈{exq_density}%（保持冲突语气但避免连续堆叠）。",
        f"3. 口语字密度≈{oral_density}%（吧/呢/啊等），避免过书面或过口水。",
        f"4. 动作字密度≈{action_density}%；高频动作词：{top_verbs}。",
        f"5. 段首人称/动词起首占比≈{para_start_ratio}%，优先直接起句。",
        f"6. 连续短段簇(>=3段)出现{runs_ge3}次，控制碎段节奏。",
        f"7. 叠词频率≈{redup_density}%（慢慢/轻轻类克制使用）。",
        f"8. 对话占比≈{dialog_ratio}%，对话均长≈{dialog_avg_len}字。",
        f"9. 身体感受/直接心理比值≈{body_ratio}，优先身体反应，不要空泛心理独白。",
        f"10. 否定强化密度≈{neg_density}/千字，可用根本不/一点都不强化立场。",
        f"11. 纯动作行比例≈{pure_action_ratio}%，避免无信息动作连刷。",
        "12. 禁止泛抒情空话，句子必须绑定动作/情绪/冲突信息点。",
        "13. 保持高密推进：每段只做一件事，优先冲突与结果。",
    ])


def _merge_where(where_filter: dict, sources: list) -> dict:
    if not sources:
        return where_filter
    src_where = {"source": {"$in": _expand_source_names(sources)}}
    if not where_filter:
        return src_where
    return {"$and": [where_filter, src_where]}


def _rag_level_where(base_where: dict | None, levels: list[str], content_roles: list[str] | None = None) -> dict:
    clauses = []
    if base_where:
        clauses.append(base_where)
    if levels:
        clauses.append({"chunk_level": {"$in": levels}})
    if content_roles:
        clauses.append({"content_role": {"$in": content_roles}})
    if not clauses:
        return {}
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


_LAST_RAG_TRACE = {}


def get_rag_bundle(outline: str, ch: dict,
                   scene_card: dict, prev_summary: dict,
                   sources: list = None,
                   is_ch4: bool = False) -> tuple:
    """
    v18升级：五路查询，利用 build_rag_db_v18 的多维度 metadata。
      - dialogue查询 → style_tag=dialogue（对话密集段）
      - action查询   → style_tag=action/mixed（动作/叙事段）
      - emotion查询  → style_tag=emotion/mixed（情绪/心理段）
      - conflict查询 → style_tag=conflict（冲突/反击段）
      - paywall查询  → style_tag=paywall（付费卡点段，仅第4章）
    返回带标签分组的 rag_context，让模型清楚每段片段的用途。
    """
    global _LAST_RAG_TRACE
    if not _rag_enabled():
        _LAST_RAG_TRACE = {}
        return "", "（无）"
    col = _get_rag_collection()
    if not col:
        _LAST_RAG_TRACE = {}
        return "", "（无）"

    per_k          = int(RAG_CFG.get("per_query_top_k", 4))
    max_per_source = int(RAG_CFG.get("max_per_source", 3))
    max_chars      = int(RAG_CFG.get("max_query_chars", 600))
    max_each       = int(RAG_CFG.get("max_chunk_chars", 260))
    src_names      = _source_names(sources or [])
    src_set        = set(src_names)
    source_limits  = _build_source_limits(sources or [], max_per_source)
    emo_templates = _query_templates("emotion", [
        "手心全是汗。",
        "我盯着他，后槽牙都咬紧了。",
        "空气像一下子绷住了。",
    ])
    dia_templates = _query_templates("dialogue", [
        "你凭什么这么做。",
        "现在轮到你解释了。",
        "我一句都不会再忍。",
    ])
    conflict_templates = _query_templates("conflict", [
        "证据拍在桌上那一刻，全场都安静了。",
        "他以为我会退，我偏要当众翻盘。",
        "我把那句话原封不动还给了他。",
    ])
    paywall_templates = _query_templates("paywall", [
        "就在这时，我手机震了。",
        "他递过来的东西，让我当场愣住。",
        "门开的一瞬间，我看见了那张脸。",
    ])

    base = [
        f"梗概:{outline[:300]}",
    ]
    plot_q = "\n".join(base + [
        f"本章剧情:{ch.get('plot','')}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        f"上章摘要:{(prev_summary or {}).get('what','')}",
    ])[:max_chars]
    emo_q = "\n".join(base + [
        f"情绪:{ch.get('emotion','')}",
        *emo_templates,
    ])[:max_chars]
    dia_q = "\n".join(base + [
        *dia_templates,
        f"本章剧情:{ch.get('plot','')}",
    ])[:max_chars]
    conflict_q = "\n".join(base + [
        *conflict_templates,
        f"本章剧情:{ch.get('plot','')}",
    ])[:max_chars]
    paywall_q = "\n".join(base + [
        *paywall_templates,
        f"本章剧情:{ch.get('plot','')}",
        f"钩子:{ch.get('hook','')}",
    ])[:max_chars]

    # 五路查询规格：(query, where_filter, label)
    scene_levels = ["scene", "intro"]
    query_specs = [
        (
            dia_q,
            _rag_level_where({"style_tag": "dialogue"}, scene_levels),
            {"style_tag": "dialogue"},
            "对话参考片段",
        ),
        (
            plot_q,
            _rag_level_where({"style_tag": {"$in": ["action", "mixed"]}}, scene_levels),
            {"style_tag": {"$in": ["action", "mixed"]}},
            "动作/叙事参考片段",
        ),
        (
            emo_q,
            _rag_level_where({"style_tag": {"$in": ["emotion", "mixed"]}}, scene_levels),
            {"style_tag": {"$in": ["emotion", "mixed"]}},
            "情绪参考片段",
        ),
        (
            conflict_q,
            _rag_level_where({"style_tag": {"$in": ["conflict", "mixed"]}}, scene_levels),
            {"style_tag": {"$in": ["conflict", "mixed"]}},
            "冲突/反击参考片段",
        ),
    ]
    # 第4章额外检索付费卡点片段
    if is_ch4:
        query_specs.append(
            (
                paywall_q,
                _rag_level_where(
                    {"style_tag": "paywall"},
                    ["scene"],
                    ["paywall_candidate"],
                ),
                {"style_tag": "paywall"},
                "付费卡点参考片段",
            ),
        )

    def run_queries(use_source_filter: bool = True):
        groups: dict = {}
        group_items: dict = {}
        seen_text = set()
        per_source = {}
        distances_by_label = {}
        for q, where_filter, legacy_where, label in query_specs:
            try:
                res = col.query(
                    query_texts=[q],
                    n_results=per_k,
                    where=_merge_where(where_filter, sources or []) if use_source_filter else where_filter,
                )
            except Exception:
                # 旧版知识库无 style_tag，降级为无过滤
                res = col.query(query_texts=[q], n_results=per_k)

            docs  = (res or {}).get("documents", [[]])
            metas = (res or {}).get("metadatas", [[]])
            dists = (res or {}).get("distances", [[]])
            docs  = docs[0]  if docs  and isinstance(docs[0],  list) else []
            metas = metas[0] if metas and isinstance(metas[0], list) else []
            dists = dists[0] if dists and isinstance(dists[0], list) else []

            if not docs and where_filter != legacy_where:
                try:
                    res = col.query(
                        query_texts=[q],
                        n_results=per_k,
                        where=_merge_where(legacy_where, sources or []) if use_source_filter else legacy_where,
                    )
                except Exception:
                    res = col.query(query_texts=[q], n_results=per_k)

                docs  = (res or {}).get("documents", [[]])
                metas = (res or {}).get("metadatas", [[]])
                dists = (res or {}).get("distances", [[]])
                docs  = docs[0]  if docs  and isinstance(docs[0],  list) else []
                metas = metas[0] if metas and isinstance(metas[0], list) else []
                dists = dists[0] if dists and isinstance(dists[0], list) else []

            for d, m, dist in zip(docs, metas, dists or [None] * len(docs)):
                if not d:
                    continue
                s = re.sub(r"\s+", " ", d).strip()
                if not s or s in seen_text:
                    continue
                src = _normalize_source_name((m or {}).get("source", "unknown"))
                if use_source_filter and src_set and src not in src_set:
                    continue
                src_limit = source_limits.get(src, max_per_source)
                if per_source.get(src, 0) >= src_limit:
                    continue
                per_source[src] = per_source.get(src, 0) + 1
                seen_text.add(s)
                if len(s) > max_each:
                    s = s[:max_each].rstrip("，,。.!！?？") + "。"
                item = {
                    "text": s,
                    "source": src,
                    "chapter_no": str((m or {}).get("chapter_no", "") or ""),
                    "chapter_title": str((m or {}).get("chapter_title", "") or ""),
                    "section_type": str((m or {}).get("section_type", "") or ""),
                    "chunk_level": str((m or {}).get("chunk_level", "") or ""),
                    "content_role": str((m or {}).get("content_role", "") or ""),
                    "style_tag": str((m or {}).get("style_tag", "") or ""),
                    "sentence_count": int((m or {}).get("sentence_count", 0) or 0),
                    "char_len": int((m or {}).get("char_len", len(s)) or len(s)),
                    "distance": None if dist is None else round(float(dist), 6),
                }
                groups.setdefault(label, []).append(s)
                group_items.setdefault(label, []).append(item)
                if dist is not None:
                    distances_by_label.setdefault(label, []).append(float(dist))
        return groups, group_items, per_source, distances_by_label

    try:
        groups, group_items, per_source, distances_by_label = run_queries(use_source_filter=True)
        if not groups and sources:
            print("【RAG】指定来源未召回，已回退到全库检索。")
            groups, group_items, per_source, distances_by_label = run_queries(use_source_filter=False)

    except Exception as e:
        print(f"【RAG】检索失败：{e}")
        _LAST_RAG_TRACE = {}
        return "", "（无）"

    if not groups:
        _LAST_RAG_TRACE = {
            "query_labels": [label for _, _, _, label in query_specs],
            "groups": {},
            "group_items": {},
            "per_source": {},
            "constraints": "（无）",
            "distances_by_label": {},
        }
        return "", "（无）"

    # 拼接分组文本，总字数限制
    max_total = int(RAG_CFG.get("max_total_chars", 1200))
    # 优先顺序：对话 > 冲突/反击 > 动作/叙事 > 情绪 > 付费卡点
    label_order = [
        "对话参考片段", "冲突/反击参考片段",
        "动作/叙事参考片段", "情绪参考片段", "付费卡点参考片段",
    ]
    sections, total = [], 0
    for label in label_order:
        chunks = groups.get(label, [])
        if not chunks:
            continue
        block_lines = []
        for s in chunks:
            if total + len(s) > max_total:
                break
            block_lines.append(s)
            total += len(s)
        if block_lines:
            sections.append(f"[{label}]\n" + "\n".join(block_lines))
        if total >= max_total:
            break

    ctx = "\n\n".join(sections)
    constraints = _extract_rag_constraints(ctx) if bool(RAG_CFG.get("constraints_enabled", True)) else "（无）"
    _LAST_RAG_TRACE = {
        "query_labels": [label for _, _, _, label in query_specs],
        "groups": groups,
        "group_items": group_items,
        "per_source": per_source,
        "constraints": constraints,
        "distances_by_label": distances_by_label,
    }
    return ctx, constraints


# ═══════════════════════════════════════════
#  JSON解析（含裸引号修复）
# ═══════════════════════════════════════════
def _fix_quotes(text: str) -> str:
    """把JSON字符串值内部的裸双引号替换为中文引号。"""
    try:
        json.loads(text); return text
    except json.JSONDecodeError:
        pass
    result, i, n = [], 0, len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if not in_str:
            result.append(ch)
            if ch == '"': in_str = True
            i += 1
        else:
            if ch == '\\' and i + 1 < n:
                result.append(ch); result.append(text[i+1]); i += 2
            elif ch == '"':
                j = i + 1
                while j < n and text[j] in ' \t\r\n': j += 1
                nxt = text[j] if j < n else ''
                if nxt in ',:}]' or j >= n:
                    in_str = False; result.append(ch)
                else:
                    result.append('\u201c')  # 值内裸引号→中文引号
                i += 1
            else:
                result.append(ch); i += 1
    return ''.join(result)


def parse_json(raw: str, default):
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    for old, new in {"\uff0c": ",", "\uff1a": ":"}.items():
        text = text.replace(old, new)
    b = ("[", "]") if isinstance(default, list) else ("{", "}")
    s, e = text.find(b[0]), text.rfind(b[1])
    if s != -1 and e != -1:
        text = text[s:e+1]
    try:
        return json.loads(text)
    except Exception:
        pass
    try:
        return json.loads(_fix_quotes(text))
    except Exception:
        return default


def fix_json_llm(raw: str, schema: str, model: str, expect: str = "object") -> str:
    t = "JSON object" if expect == "object" else "JSON array"
    try:
        return llm("You are a JSON fixer. Output only valid JSON.",
                   f"Fix into a valid {t}. No markdown.\nSchema: {schema}\nContent: {raw}",
                   model=model, max_tokens=1800,
                   temperature=TEMPS.get("json_repair", 0.1))
    except Exception:
        return raw


# ═══════════════════════════════════════════
#  文本工具
# ═══════════════════════════════════════════
# 文本处理函数已迁移到 system/generators/format_control_v18.py


def count_chars(text: str) -> int:
    return sum(1 for c in text if not c.isspace())


def hard_trim(text: str, max_c: int) -> str:
    if count_chars(text) <= max_c:
        return text
    non_sp = [i for i, c in enumerate(text) if not c.isspace()]
    if len(non_sp) < max_c:
        return text
    cut = non_sp[max_c - 1]
    for i in range(cut, max(cut - 400, -1), -1):
        if i < len(text) and text[i] in "。！？…」』\"'":
            return text[:i+1]
    return text[:cut]


def pick_emotion_label(text: str) -> str:
    """不做映射，保留原始情绪标签；缺失时给默认值。"""
    s = (text or "").strip()
    return s if s else "紧绷压抑"


# ═══════════════════════════════════════════
#  章节规划
# ═══════════════════════════════════════════
_CN = {"一":1,"二":2,"三":3,"四":4,"五":5,
       "六":6,"七":7,"八":8,"九":9,"十":10}

def _cn2i(s: str) -> int:
    return int(s) if s.isdigit() else _CN.get(s, 0)


def _parse_outline_chapters(outline: str) -> list:
    """尝试从梗概文本直接提取10章结构（格式B：第X章：\n-剧情:...\n-文章情绪:...）"""
    lines = outline.splitlines()
    chapters, i = [], 0
    while i < len(lines):
        m = re.match(r"^第([一二三四五六七八九十\d]+)章[：:]\s*$", lines[i].strip())
        if m:
            num, plot, emotion = _cn2i(m.group(1)), "", ""
            for j in range(i+1, min(i+10, len(lines))):
                nl = lines[j].strip()
                if re.match(r"^第[一二三四五六七八九十\d]+章", nl): break
                if re.match(r"^[-•]\s*剧情[：:]", nl):
                    plot = re.sub(r"^[-•]\s*剧情[：:]\s*", "", nl)
                elif re.match(r"^[-•]\s*文章情绪[：:]", nl):
                    emotion = re.sub(r"^[-•]\s*文章情绪[：:]\s*", "", nl)
            if plot:
                chapters.append({"chapter": num, "plot": plot,
                                  "emotion": pick_emotion_label(emotion),
                                  "hook": ""})
        i += 1
    return chapters if len(chapters) == N_CH else []


def plan_chapters(outline: str, model: str) -> list:
    # 先尝试本地解析
    local = _parse_outline_chapters(outline)
    if local:
        print("  【确认】从梗概直接提取10章结构。")
        return local

    # 调LLM规划
    prompt_tmpl = c("chapter_plan_prompt", "") or ""
    prompt = prompt_tmpl.replace("{outline}", outline)
    raw    = llm(c("chapter_plan_system_prompt", "") or "",
                 prompt, model=model, max_tokens=1800,
                 temperature=TEMPS.get("chapter_plan", 0.2))
    raw    = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    s, e = raw.find("["), raw.rfind("]")
    if s != -1 and e != -1:
        raw = raw[s:e+1]
    chapters = parse_json(raw, [])

    if not isinstance(chapters, list) or len(chapters) < 5:
        print("  【警告】章节规划解析失败，重试...")
        chapters = parse_json(
            fix_json_llm(raw, "[{chapter,plot,emotion,hook}]", model=model, expect="array"),
            []
        )

    # 标准化
    result = []
    for i in range(N_CH):
        item = chapters[i] if i < len(chapters) and isinstance(chapters[i], dict) else {}
        result.append({
            "chapter": i + 1,
            "plot":    item.get("plot", "推进剧情").strip() or "推进剧情",
            "emotion": item.get("emotion", "紧绷压抑").strip() or "紧绷压抑",
            "hook":    item.get("hook", "").strip(),
        })
    return result


# ═══════════════════════════════════════════
#  场景卡
# ═══════════════════════════════════════════
def build_scene_card(outline: str, ch: dict,
                     prev_summary: dict, model: str) -> dict:
    sys_p  = c("scene_card_system_prompt", "") or ""
    fmt    = c("scene_card_format", "{}") or "{}"
    hook   = ch.get("hook", "")
    prompt = (
        f"最终框架/梗概：{outline[:500]}\n\n"
        f"本章：第{ch['chapter']}章 剧情={ch['plot']} 情绪={ch['emotion']} 钩子={hook}\n\n"
        f"上章摘要：{json.dumps(prev_summary, ensure_ascii=False)}\n\n"
        f"输出格式：{fmt}"
    )
    raw    = llm(sys_p, prompt, model=model, max_tokens=800,
                 temperature=TEMPS.get("scene_card", 0.35))
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict) or not parsed.get("beats"):
        repaired = fix_json_llm(raw, fmt, model=model, expect="object")
        parsed   = parse_json(repaired, {})
    return parsed if isinstance(parsed, dict) else {
        "opening": ch["plot"][:30],
        "beats":   [{"beat": ch["plot"], "dialogue_trigger": "冲突", "hook": ch.get("hook", "")}],
        "chapter_end_hook": ch.get("hook", ""),
    }


# ═══════════════════════════════════════════
#  正文生成
# ═══════════════════════════════════════════
def build_style_rules() -> str:
    rules = c("style_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_format_rules() -> str:
    rules = c("format_rules", None)
    if rules is None:
        rules = cfgv("bestseller_format_profile.prompt_rules", [])
    rules = rules or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_context_rules() -> str:
    rules = c("context_rules", None)
    if rules is None:
        rules = cfgv("context_format_rules.prompt_rules", [])
    rules = rules or []
    if rules:
        return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))
    # 无显式提示词时，根据配置生成简版规则文本
    lines = []
    if cfgv("context_format_rules.contexts.chat.enabled", True):
        lines.append("聊天/短信文本用【...】；电话通话对白保持“...”。")
    if cfgv("weibo_hotsearch_rules.enabled", True):
        prefix = cfgv("weibo_hotsearch_rules.prefix", "微博热搜：")
        wrap = "并包裹#话题#" if cfgv("weibo_hotsearch_rules.wrap_with_hash", True) else ""
        lines.append(f"热搜格式统一为：{prefix}{wrap}")
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(lines))


def generate_chapter(outline: str, ch: dict,
                     scene_card: dict, prev_summary: dict,
                     budget: int, model: str,
                     outline_sources: list = None,
                     is_ch4: bool = False) -> str:
    # 上章最后两句
    last_lines = prev_summary.get("last_lines", "")
    last_block = f"（必须自然衔接这两句后继续）：{last_lines}" if last_lines else "（第一章，直接从开头写起）"

    # 第4章付费卡点提示
    paywall = c("chapter4_paywall_prompt", "") if is_ch4 else ""

    sys_p  = c("generate_system_prompt", "") or ""
    # v18：追加 RAG 使用说明，让模型明确知道参考片段的用途
    sys_p += "\n写作时模仿参考片段的句式节奏和对话密度，但内容必须完全原创，不得照抄任何片段。"
    tmpl   = c("generate_prompt", "") or ""
    rag_context, rag_constraints = get_rag_bundle(
        outline, ch, scene_card, prev_summary,
        sources=outline_sources or [],
        is_ch4=is_ch4,
    )
    if not rag_context:
        rag_context = "（无）"
    prompt = (tmpl
              .replace("{outline}",      outline[:600])
              .replace("{plot}",         ch["plot"])
              .replace("{emotion}",      ch["emotion"])
              .replace("{scene_card}",   json.dumps(scene_card, ensure_ascii=False))
              .replace("{prev_summary}", json.dumps(prev_summary, ensure_ascii=False))
              .replace("{rag_context}",  rag_context)
              .replace("{rag_constraints}", rag_constraints)
              .replace("{style_rules}",  build_style_rules())
              .replace("{format_rules}", build_format_rules())
              .replace("{context_rules}", build_context_rules())
              .replace("{budget}",       str(budget))
              .replace("{paywall_note}", paywall)
              .replace("{last_lines}",   last_block))

    max_tok = min(int(budget * 2.5), 2800)
    return llm(sys_p, prompt, model=model, max_tokens=max_tok,
                temperature=TEMPS.get("generate", 0.92))


# ═══════════════════════════════════════════
#  润色
# ═══════════════════════════════════════════
def polish(text: str, model: str) -> str:
    sys_p  = c("polish_system_prompt", "") or ""
    prompt = (c("polish_prompt", "") or "").replace("{text}", text)
    return llm(sys_p, prompt, model=model,
               max_tokens=min(int(len(text) * 2.2), 3000),
               temperature=TEMPS.get("polish", 0.78))


# ═══════════════════════════════════════════
#  章节摘要（用于连贯性）
# ═══════════════════════════════════════════
def split_tag_text(value) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    return [item.strip() for item in re.split(r"[，,、；;|\n]+", text) if item.strip()]


def gen_summary(text: str, model: str, outline: str = "", chapter: dict | None = None) -> dict:
    sys_p  = c("summary_system_prompt", "") or ""
    prompt = (
        (c("summary_prompt", "") or "")
        .replace("{text}", text[:6000])
        .replace("{outline}", str(outline or "")[:6000])
        .replace("{chapter}", json.dumps(chapter or {}, ensure_ascii=False))
    )
    raw    = llm(sys_p, prompt, model=model, max_tokens=int(c("summary_max_tokens", 1600) or 1600),
                 temperature=TEMPS.get("summary", 0.3))
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict):
        parsed = {}
    parsed.setdefault("what", "")
    parsed.setdefault("end_state", {})
    if not isinstance(parsed.get("end_state"), dict):
        parsed["end_state"] = {}
    parsed["end_state"].setdefault("reality_layer", "")
    parsed["end_state"].setdefault("time_anchor", "")
    parsed["end_state"].setdefault("space", "")
    parsed["end_state"].setdefault("medium", "")
    parsed["end_state"].setdefault("present", [])
    if not isinstance(parsed["end_state"].get("present"), list):
        parsed["end_state"]["present"] = split_tag_text(parsed["end_state"].get("present"))
    parsed["end_state"]["present"] = [str(item).strip() for item in parsed["end_state"].get("present", []) if str(item).strip()]
    parsed.setdefault("ending_style", "")
    parsed.setdefault("who_won", "")
    parsed.setdefault("relations_changed", [])
    parsed.setdefault("entities_locked", [])
    parsed.setdefault("known_by_others", [])
    parsed.setdefault("known_only_by_protagonist", [])
    parsed.setdefault("seeds_planted", [])
    parsed.setdefault("open_threads", [])
    parsed.setdefault("char_state", "")
    parsed.setdefault("last_lines", "")
    for key in ("relations_changed", "entities_locked", "known_by_others", "known_only_by_protagonist", "seeds_planted", "open_threads"):
        if not isinstance(parsed.get(key), list):
            parsed[key] = split_tag_text(parsed.get(key))
        limit = 2 if key in {"seeds_planted", "open_threads"} else None
        values = [str(item).strip() for item in parsed.get(key, []) if str(item).strip()]
        parsed[key] = values[:limit] if limit else values
    # 如果模型没有提取last_lines，从原文末尾抠
    if not parsed["last_lines"]:
        sentences = re.split(r"(?<=[。！？])", text.strip())
        sentences = [s for s in sentences if s.strip()]
        parsed["last_lines"] = "".join(sentences[-2:]) if len(sentences) >= 2 else text[-100:]
    return parsed


# ═══════════════════════════════════════════
#  字数预算
# ═══════════════════════════════════════════
def calc_budget(idx: int, done: int, remaining: int) -> int:
    b_min  = c("word_count.chapter_min",      700)
    b_max  = c("word_count.chapter_max",      1400)
    b_cap  = c("word_count.chapter_hard_cap", 1500)
    boost  = c("word_count.boosted_indices",  [0, 1, 8, 9]) or []
    extra  = c("word_count.boosted_extra",    150)
    budget = max(b_min, min(b_max, (W_TARGET - done) // max(remaining, 1)))
    if idx in boost:
        budget += extra
    return min(budget, b_cap)


# ═══════════════════════════════════════════
#  全文字数调节
# ═══════════════════════════════════════════
def global_trim(chapters: list) -> list:
    res = list(chapters)
    for i in range(len(res) - 2, -1, -1):
        over = sum(count_chars(t) for t in res) - W_MAX
        if over <= 0: break
        cc = count_chars(res[i])
        res[i] = hard_trim(res[i], max(cc - min(over, int(cc * 0.35)), 500))
    return res


def global_pad(chapters: list, plan: list, model: str) -> list:
    sys_p      = c("generate_system_prompt", "") or ""
    pad_prompt = c("global_pad_prompt", "") or ""
    for _ in range(3):
        total = sum(count_chars(t) for t in chapters)
        if total >= W_MIN: break
        idx   = min(range(len(chapters)), key=lambda i: count_chars(chapters[i]))
        add   = min(W_MIN - total + 200, 600)
        tail  = chapters[idx][-400:]
        prompt = (pad_prompt
                  .replace("{add}", str(add))
                  .replace("{tail}", tail))
        try:
            extra = llm(sys_p, prompt, model=model,
                        max_tokens=int(add * 2.5),
                        temperature=TEMPS.get("global_pad", 0.82))
            chapters[idx] += "\n" + postprocess_text(extra)
        except Exception:
            break
    return chapters


# ═══════════════════════════════════════════
#  断点保存
# ═══════════════════════════════════════════
def save_ckpt(title: str, chapters: list) -> str:
    d = OUT_DIR / "checkpoint"
    d.mkdir(parents=True, exist_ok=True)
    base = re.sub(r'[\\/:" *?<>|]', "_", title).strip("_") or "novel"
    sep  = "\n\n" + "─" * 20 + "\n\n"
    blocks = [f"第{i+1}章\n\n{chapters[i]}" for i in range(len(chapters))]
    p = d / f"{base}_checkpoint.txt"
    p.write_text(f"{title}\n\n" + sep.join(blocks), encoding="utf-8")
    return str(p)


def assemble_novel_text(title: str, chapters: list[str]) -> str:
    sep = "\n\n" + "─" * 20 + "\n\n"
    blocks = [f"第{i+1}章\n\n{chapters[i]}" for i in range(len(chapters))]
    return f"{title}\n\n" + sep.join(blocks)


# ═══════════════════════════════════════════
#  主流程
# ═══════════════════════════════════════════
def generate_novel(outline: str, title: str,
                   model: str, input_filename: str = None,
                   enable_polish: bool = True,
                   progress_callback=None) -> str:

    def emit(event: str, **payload):
        if not callable(progress_callback):
            return
        try:
            progress_callback({"event": event, **payload})
        except Exception as cb_err:
            print(f"【进度回调失败】{cb_err}")

    print(f"\n{'='*55}")
    print(f"【小说】{title}")
    print(f"【模型】{model}  【目标】{W_MIN}~{W_MAX}字  【润色】{'开' if enable_polish else '关'}")
    print(f"【配置】{CFG_PATH}")
    print(f"{'='*55}\n")
    emit("started", title=title, model=model, enable_polish=enable_polish, target_min=W_MIN, target_max=W_MAX)

    # ── 阶段1：参考源匹配 ──
    print("【1/3】匹配梗概参考源...")
    outline_sources = get_top_sources_from_outline(outline)
    if outline_sources:
        preview = []
        for hit in outline_sources[:5]:
            if isinstance(hit, dict):
                preview.append(f"{hit.get('source')}({hit.get('score', 0):.3f})")
            else:
                preview.append(str(hit))
        print(f"  【梗概检索】Top来源: {', '.join(preview)}")
    else:
        print("  【梗概检索】未命中，使用全库检索")

    # ── 阶段2：章节规划 ──
    print("\n【2/3】构建10章节奏表...")
    plan = plan_chapters(outline, model)
    for ch in plan:
        print(f"  第{ch['chapter']}章 [{ch['emotion']}] {ch['plot'][:28]}")
    emit("plan_ready", plan=plan, chapter_count=len(plan))

    # ── 阶段3：逐章写作 ──
    chapters_text: list = []
    prev_summary:  dict = {}
    total_done          = 0

    print(f"\n【3/3】逐章写作...\n")

    for i, ch in enumerate(plan):
        num    = ch["chapter"]
        budget = calc_budget(i, total_done, N_CH - i)
        print(f"【第{num}章】{ch['plot'][:28]}")
        emit(
            "chapter_started",
            chapter=num,
            chapter_index=i,
            plot=ch.get("plot", ""),
            emotion=ch.get("emotion", ""),
            hook=ch.get("hook", ""),
            budget=budget,
        )

        # 场景卡
        print(f"  场景卡...", end=" ", flush=True)
        try:
            sc = build_scene_card(outline, ch, prev_summary, model)
            print("完成")
        except Exception as e:
            sc = {"opening": ch["plot"][:20], "beats": [], "chapter_end_hook": ch.get("hook", "")}
            print(f"兜底({e})")

        # 正文生成
        print(f"  写作({budget}字)...", end=" ", flush=True)
        try:
            raw = generate_chapter(outline, ch, sc, prev_summary,
                                   budget, model,
                                   outline_sources=outline_sources,
                                   is_ch4=(num == 4))
        except Exception as e:
            print(f"\n  【错误】{e}")
            raw = f"（第{num}章生成失败）"

        # 超字裁剪
        if count_chars(raw) > int(budget * 1.35):
            raw = hard_trim(raw, int(budget * 1.35))

        # 去标题 + 标点/语境格式 + 排版
        if cfgv("preprocess_rules.clean_text_whitespace", True):
            raw = FMT.clean_text_whitespace(raw) if FMT else clean_text_whitespace(raw)
        if cfgv("preprocess_rules.remove_ch_heading", True):
            raw = FMT.remove_ch_heading(raw) if FMT else remove_ch_heading(raw)
        raw = FMT.postprocess_text(raw, cfgv) if FMT else postprocess_text(raw)

        # 润色
        if enable_polish:
            print("  润色...", end=" ", flush=True)
            try:
                polished = polish(raw, model)
                if cfgv("preprocess_rules.clean_text_whitespace", True):
                    polished = FMT.clean_text_whitespace(polished) if FMT else clean_text_whitespace(polished)
                if cfgv("preprocess_rules.remove_ch_heading", True):
                    polished = FMT.remove_ch_heading(polished) if FMT else remove_ch_heading(polished)
                polished = FMT.postprocess_text(polished, cfgv) if FMT else postprocess_text(polished)
                if abs(count_chars(polished) - count_chars(raw)) / max(count_chars(raw), 1) <= 0.15:
                    raw = polished
                    print("完成", end=" ", flush=True)
                else:
                    print("跳过(偏移)", end=" ", flush=True)
            except Exception as e:
                print(f"失败({e})", end=" ", flush=True)

        cc         = count_chars(raw)
        total_done += cc
        print(f"→ {cc}字（累计{total_done}字）")

        chapters_text.append(raw)

        # 摘要（用于下一章连贯）
        if i < len(plan) - 1:
            print(f"  摘要...", end=" ", flush=True)
            try:
                prev_summary = gen_summary(raw, model, outline=outline, chapter=ch)
                print(f"✓  交接={str(prev_summary.get('ending_style') or prev_summary.get('who_won') or '')[:20]}")
            except Exception as e:
                # 降级：直接从文本末尾取
                sents = re.split(r"(?<=[。！？])", raw.strip())
                sents = [s for s in sents if s.strip()]
                prev_summary = {"last_lines": "".join(sents[-2:]) if len(sents) >= 2 else raw[-100:]}
                print(f"降级({e})")

        # 断点保存
        cp = save_ckpt(title, chapters_text)
        print(f"  断点: {cp}")
        emit(
            "chapter_completed",
            chapter=num,
            chapter_index=i,
            plot=ch.get("plot", ""),
            emotion=ch.get("emotion", ""),
            hook=ch.get("hook", ""),
            text=raw,
            word_count=cc,
            total_done=total_done,
            checkpoint_path=cp,
            summary=prev_summary,
        )
        time.sleep(1)

    # ── 字数调节 ──
    total = sum(count_chars(t) for t in chapters_text)
    print(f"\n【统计】初稿 {total} 字")
    if total > W_MAX:
        print(f"  裁剪（>{W_MAX}）...")
        chapters_text = global_trim(chapters_text)
    elif total < W_MIN:
        print(f"  补写（<{W_MIN}）...")
        chapters_text = global_pad(chapters_text, plan, model)

    # ── 拼接输出 ──
    # 格式：书名 → 空行 → 第N章 → 空行 → 　　正文 → 空行 → ── → 空行 → 第N+1章
    novel = assemble_novel_text(title, chapters_text)

    final      = sum(count_chars(t) for t in chapters_text)
    ts         = datetime.now().strftime("%Y%m%d_%H%M%S")
    base       = input_filename or re.sub(r'[\\/:" *?<>|]', "_", title).strip("_") or "novel"
    result_dir = OUT_DIR / "result"
    result_dir.mkdir(parents=True, exist_ok=True)
    out = result_dir / f"{base}_{ts}.txt"
    out.write_text(novel, encoding="utf-8")

    ok = W_MIN <= final <= W_MAX
    print(f"\n{'='*55}")
    print(f"{'【完成】' if ok else '【完成，字数略偏】'}")
    print(f"【输出】{out}")
    print(f"【字数】{final}字（目标{W_MIN}~{W_MAX}）")
    print(f"{'='*55}\n")
    emit(
        "completed",
        title=title,
        output_path=str(out),
        novel_text=novel,
        word_count=final,
        chapters=[{"chapter": i + 1, "text": chapters_text[i], "word_count": count_chars(chapters_text[i])} for i in range(len(chapters_text))],
    )
    return str(out)


# ═══════════════════════════════════════════
#  文件读取
# ═══════════════════════════════════════════
def read_file(path: str) -> tuple:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        try:
            from docx import Document
            doc = Document(path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip()), path
        except ImportError:
            raise RuntimeError("pip install python-docx")
    # txt / 其他：统一当文本读
    return Path(path).read_text(encoding="utf-8", errors="ignore"), path


def browse_outlines(override: Path = None) -> str:
    target = override or (
        Path(c("outlines_dir", "")).expanduser()
        if c("outlines_dir") else OL_DIR
    )
    if not target.exists():
        print(f"【错误】梗概目录不存在: {target}")
        return None
    files = sorted(
        [f for f in target.rglob("*") if f.is_file() and not f.name.startswith(".")],
        key=lambda f: (f.parent, f.name),
    )
    if not files:
        print(f"【错误】目录中没有文件: {target}")
        return None
    print(f"\n{'='*50}\n梗概目录：{target}\n{'='*50}")
    for i, f in enumerate(files, 1):
        sz = f.stat().st_size
        print(f"  {i}. {f.relative_to(target)}  ({sz//1024:.1f}KB)" if sz >= 1024
              else f"  {i}. {f.relative_to(target)}  ({sz}B)")
    print("="*50)
    while True:
        try:
            idx = int(input("请输入序号: ").strip()) - 1
            if 0 <= idx < len(files):
                return str(files[idx])
            print("序号超出范围")
        except ValueError:
            print("请输入数字")


def select_model() -> str:
    labels = c("model_display_labels", {}) or {}
    print(f"\n{'='*40}\n选择模型\n{'='*40}")
    for i, m in enumerate(MODELS, 1):
        print(f"  {i}. {labels.get(m, m)}")
    print("="*40)
    while True:
        s = input(f"请选择(1-{len(MODELS)}): ").strip()
        if s.isdigit() and 1 <= int(s) <= len(MODELS):
            return MODELS[int(s) - 1]
        print("无效选择")


def get_input(source: str, outline_dir: Path = None):
    if source and os.path.isfile(source):
        return *read_file(source), None   # content, filepath, model=None
    if source:
        print(f"【警告】文件未找到: {source}")
    model = select_model()
    print(f"\n{'='*40}\n梗概输入方式\n{'='*40}")
    print("  1. 从梗概目录加载\n  2. 粘贴梗概")
    print("="*40)
    while True:
        ch = input("请选择(1/2): ").strip()
        if ch == "1":
            path = browse_outlines(outline_dir)
            if path:
                content, filepath = read_file(path)
                return content, filepath, model
        elif ch == "2":
            print("\n请粘贴梗概（Ctrl+D结束）:\n")
            lines = []
            try:
                while True: lines.append(input())
            except EOFError:
                pass
            return "\n".join(lines), None, model
        else:
            print("请输入1或2")


# ═══════════════════════════════════════════
#  入口
# ═══════════════════════════════════════════
def main():
    global W_TARGET, CFG_PATH, FORMAT_CFG_PATH, C, FC

    parser = argparse.ArgumentParser(description="番茄热榜短篇小说生成器 v18")
    parser.add_argument("input",          nargs="?", default="",  help="梗概文件路径")
    parser.add_argument("--title",  "-t", default="",             help="小说标题")
    parser.add_argument("--model",  "-m", default=DEF_MOD,        choices=MODELS)
    parser.add_argument("--target",       type=int, default=W_TARGET)
    parser.add_argument("--no-polish",    action="store_true")
    parser.add_argument("--config", "-c", default="",             help="配置文件路径")
    parser.add_argument("--format-config", default="",             help="格式控制配置路径")
    parser.add_argument("--outline-dir",  default="",             help="梗概目录路径")
    args = parser.parse_args()

    if args.config and os.path.isfile(args.config):
        CFG_PATH = Path(args.config)
        C = _load(CFG_PATH)
        print(f"【配置】{CFG_PATH}")

    if args.format_config and os.path.isfile(args.format_config):
        FORMAT_CFG_PATH = Path(args.format_config)
        FC = _load(FORMAT_CFG_PATH)
        print(f"【格式配置】{FORMAT_CFG_PATH}")

    W_TARGET = args.target

    outline_dir = None
    if args.outline_dir:
        p = Path(args.outline_dir).expanduser()
        outline_dir = p if p.is_dir() else None

    # 读取梗概
    try:
        content, filepath, detected_model = get_input(args.input, outline_dir)
        if detected_model:
            args.model = detected_model
    except Exception as e:
        print(f"【错误】{e}"); sys.exit(1)

    if not content.strip():
        print("【错误】梗概为空"); sys.exit(1)

    # 文件名
    input_filename = None
    src = filepath or (args.input if args.input and os.path.isfile(args.input) else None)
    if src:
        raw_name = os.path.splitext(os.path.basename(src))[0]
        input_filename = re.sub(r"^\d+_", "", raw_name)
        input_filename = re.sub(r"[\U0001F300-\U0001F9FF\u2600-\u26FF]", "", input_filename).strip("_ ")

    # 标题推断
    title = args.title or input_filename or ""
    if not title:
        for pat in [r"故事名[称：:]\s*([^\n，。]{2,20})",
                    r"小说标题[：:]\s*([^\n，。]{2,20})",
                    r"标题[：:]\s*([^\n，。]{2,20})"]:
            m = re.search(pat, content)
            if m:
                title = m.group(1).strip(); break
    if not title:
        line  = content.strip().split("\n")[0].strip()
        line  = re.sub(r"[\U0001F300-\U0001F9FF\u2600-\u26FF\d\uFE0F]", "", line)
        title = line[:20].strip() or "novel"

    generate_novel(
        outline=content, title=title, model=args.model,
        input_filename=input_filename,
        enable_polish=not args.no_polish,
    )

if __name__ == "__main__":
    main()
