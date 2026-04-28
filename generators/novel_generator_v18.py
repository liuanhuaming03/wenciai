#!/usr/bin/env python3
"""
番茄热榜短篇小说生成器 v18

功能：
  - 根据梗概生成10章短篇小说（8k-12k字）
  - 番茄热榜风格：对话密、节奏快、第一人称、强钩子
  - 第4章内置付费卡点提示词
  - 章节间内容连贯（摘要接续）
  - 取消AI词库替换（保留原词输出）
  - 单模型接口：火山引擎 ARK
  - 中文小说排版：顶格/缩进可配置，段间格式可配置
  - 爆款格式后处理：短句切分、噪音行清理、对话段落化
  - [兼容v22库] 适配分段梗概库与 scene 片段库，
    检索时优先按梗概结构、legacy 语义标签和章节拍点重排

依赖：
  novel_config_v18.json   — 提示词和参数
  model_api_keys.json     — API密钥
"""

import argparse, json, os, re, sys, time
from datetime import datetime
from pathlib import Path
from functools import lru_cache
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))
RAG_DIR = PROJECT_ROOT / "generators" / "rag"
if str(RAG_DIR) not in sys.path:
    sys.path.append(str(RAG_DIR))

from generators.outline_schema_v1 import (
    build_outline_book_retrieval_text,
    chapter_card_map,
    parse_outline_book,
    split_outline_sections,
)
from vector_store_adapter import create_vector_store

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# ═══════════════════════════════════════════
#  路径
# ═══════════════════════════════════════════
ROOT       = Path(__file__).resolve().parent
CFG_PATH   = ROOT.parent / "config" / "novel_config_v18.json"
FORMAT_CFG_PATH = ROOT.parent / "config" / "format_control_v18.json"
FORMAT_LIB_PATH = ROOT / "format_control_v18.py"
KEYS_PATH  = ROOT.parent / "config" / "model_api_keys.json"
OUT_DIR    = ROOT.parent / "outputs" / "generated_novels"
BLUEPRINT_DIR = ROOT.parent / "outputs" / "chapter_blueprints"
INPUT_DIR  = ROOT.parent / "data" / "input"
OL_DIR     = ROOT.parent / "data" / "outline"
BESTSELLER_DIR = ROOT.parent / "data" / "bestseller"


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


def _project_path_from_cfg(key: str, default: str) -> Path:
    raw = str(c(f"paths.{key}", default) or default).strip()
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (ROOT.parent / path).resolve()


def _refresh_runtime_paths() -> None:
    global OUT_DIR, BLUEPRINT_DIR, INPUT_DIR, OL_DIR, BESTSELLER_DIR
    OUT_DIR = _project_path_from_cfg("generated_output_dir", "outputs/generated_novels")
    BLUEPRINT_DIR = _project_path_from_cfg("chapter_blueprint_output_dir", "outputs/chapter_blueprints")
    INPUT_DIR = _project_path_from_cfg("input_dir", "data/input")
    OL_DIR = _project_path_from_cfg("outline_dir", "data/outline")
    BESTSELLER_DIR = _project_path_from_cfg("bestseller_dir", "data/bestseller")


def prompt_block(key: str, default: str = "") -> str:
    return str(c(f"prompt_blocks.{key}", default) or default).strip()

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
_refresh_runtime_paths()

# 字数参数
W_MIN    = c("word_count.total_min",    8000)
W_TARGET = c("word_count.total_target", 9000)
W_MAX    = c("word_count.total_max",    12000)
N_CH     = c("word_count.total_chapters", 10)

# 模型列表
MODELS   = c("llm_settings.supported_models", ["volc"])
DEF_MOD  = c("llm_settings.default_model", "volc")
TEMPS    = c("llm_settings.temperatures", {})
RAG_CFG  = c("rag_settings", {}) or {}
OUTLINE_RAG = c("outline_rag", {}) or {}

BESTSELLER_FEWSHOT_MAX_SOURCES = 3
BESTSELLER_FEWSHOT_MAX_CHARS = 900
BESTSELLER_FEWSHOT_PER_EXAMPLE = 320


# ═══════════════════════════════════════════
#  模型配置
# ═══════════════════════════════════════════
def _build_model_cfg() -> dict:
    def pick(env_names, key_paths, fb=""):
        for env_name in env_names:
            v = os.getenv(env_name, "").strip()
            if v:
                return v
        for keys in key_paths:
            cur = KC
            for k in keys:
                if not isinstance(cur, dict):
                    cur = None
                    break
                cur = cur.get(k)
            if isinstance(cur, str) and cur.strip():
                return cur.strip()
        return fb

    # 仅保留火山引擎入口；为兼容旧配置，允许从历史 deepseek 键回读。
    return {
        "volc": {
            "api_key": pick(["VOLC_API_KEY", "ARK_API_KEY", "DEEPSEEK_API_KEY"], [["volc", "api_key"], ["deepseek", "api_key"]]),
            "base_url": pick(["VOLC_BASE_URL", "ARK_BASE_URL", "DEEPSEEK_BASE_URL"], [["volc", "base_url"], ["deepseek", "base_url"]], "https://ark.cn-beijing.volces.com/api/v3"),
            "model_id": pick(["VOLC_MODEL_ID", "ARK_MODEL_ID", "DEEPSEEK_MODEL_ID"], [["volc", "model_id"], ["deepseek", "model_id"]]),
        }
    }

MODEL_CFG = _build_model_cfg()


# ═══════════════════════════════════════════
#  LLM调用
# ═══════════════════════════════════════════
def llm(system: str, user: str, model: str = DEF_MOD,
        max_tokens: int = 1600, temperature: float = 0.85) -> str:
    conf    = MODEL_CFG.get(DEF_MOD, {})
    api_key = conf.get("api_key", "").strip()
    if not api_key:
        raise RuntimeError(f"[{DEF_MOD}] API Key 未配置")

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    retry   = c("llm_settings.retry_times", 3)
    sleep   = c("llm_settings.retry_sleep", 2)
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

    last_err = None
    for attempt in range(1, retry + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=120)
            r.raise_for_status()
            d = r.json()
            return d["output"][0]["content"][0]["text"].strip()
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


def _resolve_project_path(raw_path: str) -> Path:
    p = Path(str(raw_path or "")).expanduser()
    if p.is_absolute():
        return p
    return (ROOT.parent / p).resolve()


def _outline_query_section_keys() -> list[str]:
    keys = OUTLINE_RAG.get("query_section_keys", ["outline_book", "chapter_card", "character_profile"])
    result = []
    for key in keys or []:
        value = str(key).strip()
        if value and value not in result:
            result.append(value)
    return result


@lru_cache(maxsize=1)
def _get_rag_collection():
    if not _rag_enabled():
        return None
    # 支持相对路径（相对于项目根目录）和绝对路径
    db_dir = Path(RAG_CFG.get("db_dir", ""))
    if not db_dir.is_absolute():
        db_dir = _resolve_project_path(str(db_dir))
    if not db_dir.exists():
        print(f"【RAG】数据库路径不存在：{db_dir}")
        return None
    try:
        _embed_model = os.getenv(
            "RAG_EMBED_MODEL",
            str(RAG_CFG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        )
        name = RAG_CFG.get("collection_name", "tomato_novels")
        return create_vector_store(
            db_dir=db_dir,
            collection_name=name,
            model_name=_embed_model,
            local_files_only=True,
            reset=False,
        )
    except Exception as e:
        print(f"【RAG】向量库初始化失败：{e}")
        return None


@lru_cache(maxsize=1)
def _get_outline_collection():
    if not _outline_rag_enabled():
        return None
    db_dir = Path(OUTLINE_RAG.get("db_dir", "")).expanduser()
    if not db_dir.is_absolute():
        db_dir = _resolve_project_path(str(db_dir))
    if not db_dir.exists():
        print(f"【梗概RAG】数据库路径不存在：{db_dir}")
        return None
    try:
        _embed_model = os.getenv(
            "RAG_EMBED_MODEL",
            str(OUTLINE_RAG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        )
        name = OUTLINE_RAG.get("collection_name", "splitter_outlines")
        return create_vector_store(
            db_dir=db_dir,
            collection_name=name,
            model_name=_embed_model,
            local_files_only=True,
            reset=False,
        )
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
        p = _resolve_project_path(str(p))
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


OUTLINE_QUERY_WEIGHTS = {
    "outline_book": 0.42,
    "chapter_card": 0.40,
    "character_profile": 0.18,
}


def _parse_structured_outline_sections(text: str) -> dict:
    sections = split_outline_sections(text)
    return {
        "worldview": str(sections.get("世界观", "")).strip(),
        "background": str(sections.get("故事背景", "")).strip(),
        "characters": str(sections.get("人物小传", "")).strip(),
        "core_hook": str(sections.get("核心梗", "")).strip(),
        "synopsis": str(sections.get("故事梗概", "")).strip(),
        "selling_point": str(sections.get("一句话卖点", "")).strip(),
        "chapter_outline": str(sections.get("小说大纲", "")).strip(),
    }


def _chapter_outline_excerpt(text: str, max_chapters: int = 4) -> str:
    payload = parse_outline_book(str(text or ""), "runtime_outline.txt")
    cards = payload.get("chapter_cards", []) or []
    lines = []
    for card in cards[:max_chapters]:
        lines.append(
            f"第{card.get('chapter_no')}章 {card.get('chapter_function','')}: "
            f"{card.get('plot_summary','')} 情绪:{'|'.join(card.get('article_emotion', []) or [])}"
        )
    return "\n".join(lines).strip() or str(text)[:1200]


def _build_weighted_outline_queries(outline: str, blueprint: dict) -> list[dict]:
    payload = parse_outline_book(outline, "runtime_outline.txt")
    queries = []
    for key, weight in OUTLINE_QUERY_WEIGHTS.items():
        if key == "outline_book":
            value = build_outline_book_retrieval_text(payload)
        elif key == "chapter_card":
            chapter_lines = []
            for card in (payload.get("chapter_cards", []) or [])[:4]:
                chapter_lines.append(
                    "\n".join([
                        f"第{card.get('chapter_no')}章",
                        f"阶段:{card.get('stage', '')}",
                        f"功能:{card.get('chapter_function', '')}",
                        f"剧情:{card.get('plot_summary', '')}",
                        f"冲突:{'|'.join(card.get('conflict_type', []) or [])}",
                    ])
                )
            value = "\n\n".join(chapter_lines)
        else:
            value = "\n".join([
                f"{item.get('name','')}|{item.get('role_type','')}|{item.get('personality','')}"
                for item in (payload.get("character_profiles", []) or [])[:5]
            ])
        if not value:
            continue
        query = "\n".join([
            f"section:{key}",
            f"内容:{value[:1200]}",
            f"题材:{(blueprint or {}).get('genre','')}",
            f"主角:{(blueprint or {}).get('protagonist','')}",
            f"冲突:{(blueprint or {}).get('core_conflict','')}",
        ])
        queries.append({
            "section_key": key,
            "query": query[:int(OUTLINE_RAG.get("max_query_chars", 800))],
            "weight": float(weight),
        })
    return queries


def build_outline_query(outline: str, blueprint: dict) -> str:
    payload = parse_outline_book(outline, "runtime_outline.txt")
    parts = [
        f"梗概:{build_outline_book_retrieval_text(payload)[:800]}",
        f"题材:{(blueprint or {}).get('genre','')}",
        f"主角:{(blueprint or {}).get('protagonist','')}",
        f"冲突:{(blueprint or {}).get('core_conflict','')}",
    ]
    q = "\n".join([p for p in parts if p.strip()])
    max_chars = int(OUTLINE_RAG.get("max_query_chars", 800))
    return q[:max_chars]


def get_top_sources_from_outline(outline: str, blueprint: dict) -> list:
    if not _outline_rag_enabled():
        return []
    col = _get_outline_collection()
    if not col:
        return []
    top_n = int(OUTLINE_RAG.get("top_n_sources", 8))
    query = build_outline_query(outline, blueprint)
    weighted_queries = _build_weighted_outline_queries(outline, blueprint)
    section_keys = _outline_query_section_keys()
    query_limit = max(top_n * max(4, len(section_keys) or 1), top_n)

    def run_query(query_text: str, where_filter=None):
        kwargs = {
            "query_texts": [query_text],
            "n_results": query_limit,
            "include": ["metadatas", "distances", "scores"],
        }
        if where_filter:
            kwargs["where"] = where_filter
        return col.query(**kwargs)

    aggregated = {}

    def absorb_result(res, weight: float):
        metas = (res or {}).get("metadatas", [[]])
        dists = (res or {}).get("distances", [[]])
        scores = (res or {}).get("scores", [[]])
        metas_local = metas[0] if metas and isinstance(metas[0], list) else []
        dists_local = dists[0] if dists and isinstance(dists[0], list) else []
        scores_local = scores[0] if scores and isinstance(scores[0], list) else []
        for idx, m in enumerate(metas_local):
            if not isinstance(m, dict):
                continue
            src = str(m.get("source", "") or "").strip()
            if not src:
                continue
            dist = dists_local[idx] if idx < len(dists_local) else None
            score = scores_local[idx] if idx < len(scores_local) else None
            sim = max(float(score or 0.0), 0.0)
            if sim <= 0.0 and dist is not None:
                sim = 1.0 / (1.0 + max(float(dist), 0.0))
            section_key = str(m.get("section_key", "") or "").strip()
            cur = aggregated.setdefault(src, {
                "source": src,
                "title": str(m.get("title", "") or "").strip(),
                "distance": None,
                "score": 0.0,
                "hit_count": 0,
                "section_keys": set(),
                "weighted_hits": 0.0,
            })
            cur["hit_count"] += 1
            cur["score"] += sim * weight
            cur["weighted_hits"] += weight
            if dist is not None:
                cur["distance"] = float(dist) if cur["distance"] is None else min(cur["distance"], float(dist))
            if section_key:
                cur["section_keys"].add(section_key)

    if weighted_queries:
        for item in weighted_queries:
            section_key = str(item.get("section_key", "")).strip()
            qtext = str(item.get("query", "")).strip()
            weight = float(item.get("weight", 0.0) or 0.0)
            if not qtext or not section_key:
                continue
            try:
                res = run_query(qtext, {"section_key": section_key})
            except Exception:
                try:
                    res = run_query(qtext)
                except Exception as e:
                    print(f"【梗概RAG】分字段检索失败：{e}")
                    continue
            absorb_result(res, max(weight, 0.01))
    else:
        where_filter = {"section_key": {"$in": section_keys}} if section_keys else None
        try:
            res = run_query(query, where_filter)
        except Exception as e:
            if where_filter:
                try:
                    res = run_query(query)
                except Exception as inner_e:
                    print(f"【梗概RAG】检索失败：{inner_e}")
                    return []
            else:
                print(f"【梗概RAG】检索失败：{e}")
                return []
        absorb_result(res, 1.0)

    hits = sorted(
        aggregated.values(),
        key=lambda item: (
            -item["score"],
            -len(item["section_keys"]),
            item["distance"] if item["distance"] is not None else float("inf"),
            item["source"],
        ),
    )[:top_n]
    for hit in hits:
        hit["distance"] = None if hit["distance"] is None else round(float(hit["distance"]), 6)
        hit["score"] = round(float(hit["score"]), 6)
        hit["weighted_hits"] = round(float(hit.get("weighted_hits", 0.0) or 0.0), 3)
        hit["section_keys"] = sorted(hit["section_keys"])
    return hits


def build_rag_queries(outline: str, blueprint: dict, ch: dict,
                      scene_card: dict, prev_summary: dict) -> list:
    base = [
        f"梗概:{outline[:500]}",
        f"题材:{(blueprint or {}).get('genre','')}",
        f"主角:{(blueprint or {}).get('protagonist','')}",
    ]
    plot_q = "\n".join(base + [
        f"冲突:{(blueprint or {}).get('core_conflict','')}",
        f"本章剧情:{ch.get('plot','')}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        f"上章摘要:{(prev_summary or {}).get('what','')}",
    ])
    emo_q = "\n".join(base + [
        f"情绪:{ch.get('emotion','')}",
        f"引擎:{(blueprint or {}).get('emotional_engine','')}",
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
    max_each = int(RAG_CFG.get("max_chunk_chars", 600))
    max_total = int(RAG_CFG.get("max_total_chars", 2500))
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


def _extract_fewshot_excerpt(raw_text: str, max_chars: int = BESTSELLER_FEWSHOT_PER_EXAMPLE) -> str:
    lines = [line.strip() for line in str(raw_text or "").replace("\r", "\n").split("\n") if line.strip()]
    picked: list[str] = []
    total = 0
    for line in lines:
        if re.match(r"^第[\d一二三四五六七八九十百零]+章", line):
            if picked:
                break
            continue
        if len(line) <= 24 and "，" not in line and "。" not in line and not picked:
            continue
        picked.append(line)
        total += len(line)
        if total >= max_chars:
            break
    text = "\n".join(picked).strip()
    text = re.sub(r"\n{2,}", "\n", text)
    return text[:max_chars].strip()


@lru_cache(maxsize=1)
def _load_intro_chunk_index() -> dict[str, dict]:
    col = _get_rag_collection()
    if not col:
        return {}
    try:
        result = col.get(include=["documents", "metadatas"])
    except Exception:
        return {}
    docs = result.get("documents", []) or []
    metas = result.get("metadatas", []) or []
    intro_index: dict[str, dict] = {}
    for doc, meta in zip(docs, metas):
        meta = meta or {}
        if str(meta.get("content_role", "") or "") != "intro":
            continue
        source = _normalize_source_name(str(meta.get("source", "") or ""))
        if not source or source in intro_index:
            continue
        intro_index[source] = {
            "source": str(meta.get("source", "") or ""),
            "title": str(meta.get("title", "") or ""),
            "chunk_id": str(meta.get("chunk_id", "") or ""),
            "text": str(doc or ""),
        }
    return intro_index


def build_bestseller_fewshot_examples(source_hits: list, max_sources: int = BESTSELLER_FEWSHOT_MAX_SOURCES) -> tuple[str, list[dict]]:
    examples: list[str] = []
    used_examples: list[dict] = []
    intro_index = _load_intro_chunk_index()
    used_sources: set[str] = set()
    for item in source_hits or []:
        src = item.get("source") if isinstance(item, dict) else item
        normalized = _normalize_source_name(str(src or ""))
        intro_item = intro_index.get(normalized)
        if not intro_item or normalized in used_sources:
            continue
        excerpt = _extract_fewshot_excerpt(intro_item.get("text", ""))
        if not excerpt:
            continue
        used_sources.add(normalized)
        used_examples.append({
            "source": intro_item.get("source", ""),
            "title": intro_item.get("title", ""),
            "chunk_id": intro_item.get("chunk_id", ""),
            "content_role": "intro",
            "excerpt": excerpt,
        })
        source_label = str(intro_item.get("source", "") or normalized)
        examples.append(f"[示例{len(examples)+1} | 来源:{source_label} | 导语]\n{excerpt}")
        if len(examples) >= max_sources:
            break
    text = "\n\n".join(examples).strip()
    if len(text) > BESTSELLER_FEWSHOT_MAX_CHARS:
        text = text[:BESTSELLER_FEWSHOT_MAX_CHARS].rstrip("，,。.!！?？") + "。"
    return text, used_examples


def build_framework_guidance(extra_requirement: str = "", humanized: bool = False) -> str:
    parts = [prompt_block("framework_base_prompt")]
    if extra_requirement.strip():
        parts.append(f"【额外要求】\n{extra_requirement.strip()}")
    if humanized:
        parts.append(prompt_block("human_flavor_prompt"))
    return "\n\n".join(part for part in parts if part.strip())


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


def _rag_label_where(
    base_where: dict | None,
    levels: list[str],
    content_roles: list[str] | None = None,
    story_phases: list[str] | None = None,
    scene_functions: list[str] | None = None,
) -> dict:
    clauses = []
    if base_where:
        clauses.append(base_where)
    if levels:
        clauses.append({"chunk_level": {"$in": levels}})
    if content_roles:
        clauses.append({"content_role": {"$in": content_roles}})
    if story_phases:
        clauses.append({"story_phase_tag": {"$in": story_phases}})
    if scene_functions:
        clauses.append({"scene_function_tag": {"$in": scene_functions}})
    if not clauses:
        return {}
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _scene_card_beats(scene_card: dict) -> list[str]:
    beats = []
    for item in (scene_card or {}).get("beats", []) or []:
        if not isinstance(item, dict):
            continue
        for key in ("beat", "dialogue_trigger", "hook"):
            value = str(item.get(key, "")).strip()
            if value and value not in beats:
                beats.append(value)
    opening = str((scene_card or {}).get("opening", "")).strip()
    if opening and opening not in beats:
        beats.insert(0, opening)
    return beats[:8]


def _text_ngrams(text: str, max_chars: int = 80) -> set[str]:
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(text or ""))[:max_chars]
    grams = set()
    for n in (2, 3):
        if len(cleaned) < n:
            continue
        for idx in range(0, len(cleaned) - n + 1):
            grams.add(cleaned[idx: idx + n])
    return grams


def _ngram_overlap_score(left: str, right: str) -> float:
    left_grams = _text_ngrams(left)
    right_grams = _text_ngrams(right)
    if not left_grams or not right_grams:
        return 0.0
    inter = len(left_grams & right_grams)
    denom = max(min(len(left_grams), len(right_grams)), 1)
    return inter / denom


def _candidate_anchor_text(doc: str, meta: dict) -> str:
    parts = [
        str((meta or {}).get("scene_summary", "") or ""),
        str((meta or {}).get("chunk_summary", "") or ""),
        str((meta or {}).get("chapter_function", "") or ""),
        str((meta or {}).get("narrative_function", "") or ""),
        str((meta or {}).get("event_tag_text", "") or ""),
        str((meta or {}).get("conflict_type_text", "") or ""),
        str((meta or {}).get("emotion_tag_text", "") or ""),
        str((meta or {}).get("reader_effect_tag_text", "") or ""),
        str((meta or {}).get("pacing_tag", "") or ""),
        str((meta or {}).get("scene_tag_text", "") or ""),
        str((meta or {}).get("evidence_tag_text", "") or ""),
        str((meta or {}).get("character_tag_text", "") or ""),
        str((meta or {}).get("mapped_chapter_card_id", "") or ""),
        str((meta or {}).get("story_phase_tag", "") or ""),
        str((meta or {}).get("scene_function_tag", "") or ""),
        str((meta or {}).get("semantic_focus_tags_text", "") or ""),
        str((meta or {}).get("matched_chapter_beat", "") or ""),
        str((meta or {}).get("primary_outline_tag", "") or ""),
        str((meta or {}).get("semantic_tag", "") or ""),
        str((meta or {}).get("content_role", "") or ""),
        str((meta or {}).get("chapter_title", "") or ""),
        str((meta or {}).get("retrieval_text", "") or "")[:220],
        str(doc or "")[:180],
    ]
    return "\n".join([part for part in parts if part])


def _chapter_number(ch: dict) -> int:
    try:
        return int(str((ch or {}).get("chapter", "") or "0"))
    except Exception:
        return 0


def _split_tag_text(value) -> list[str]:
    parts = []
    for item in (value if isinstance(value, list) else [value]):
        for part in re.split(r"[|｜,，、/；;\s]+", str(item or "")):
            part = part.strip()
            if part and part not in parts:
                parts.append(part)
    return parts


def _target_emotion_tags(ch: dict, label: str) -> list[str]:
    values = []
    values.extend(_split_tag_text(str((ch or {}).get("emotion", "") or "")))
    values.extend(_split_tag_text((ch or {}).get("article_emotion", []) or []))
    values.extend(_split_tag_text((ch or {}).get("reader_emotion", []) or []))
    defaults = {
        "对话参考片段": ["紧张", "压抑", "冷静", "决绝"],
        "动作/叙事参考片段": ["紧张", "冷静", "压抑"],
        "情绪参考片段": ["压抑", "心酸", "委屈", "决绝"],
        "冲突/反击参考片段": ["愤怒", "压迫", "决绝", "冷冽"],
        "付费卡点参考片段": ["紧张", "震惊", "压迫", "决绝"],
    }
    for item in defaults.get(label, []):
        if item not in values:
            values.append(item)
    return values[:6]


def _target_reader_effect_tags(label: str, is_ch4: bool) -> list[str]:
    values = {
        "对话参考片段": ["代入", "紧张", "压迫", "好奇"],
        "动作/叙事参考片段": ["好奇", "期待", "代入"],
        "情绪参考片段": ["心酸", "揪心", "压迫", "代入"],
        "冲突/反击参考片段": ["爽感", "解气", "紧张", "期待"],
        "付费卡点参考片段": ["好奇", "震惊", "期待", "悬念"],
    }.get(label, [])
    if is_ch4 and "悬念" not in values:
        values.append("悬念")
    return values[:5]


def _target_pacing_tags(label: str, is_ch4: bool) -> list[str]:
    if label == "情绪参考片段":
        return ["中速"]
    if label in {"冲突/反击参考片段", "付费卡点参考片段"} or is_ch4:
        return ["快速", "中速"]
    return ["中速", "快速"]


def _target_story_phase_tags(label: str, ch: dict, is_ch4: bool) -> list[str]:
    chapter_no = _chapter_number(ch)
    if label == "付费卡点参考片段":
        return ["paywall_turn", "public_reversal", "truth_assembly"]
    if chapter_no <= 1:
        return ["opening_hook", "status_lock"]
    if chapter_no <= 3:
        return ["status_lock", "pressure_build", "truth_assembly"]
    if chapter_no == 4 or is_ch4:
        return ["truth_assembly", "first_counter", "paywall_turn"]
    if chapter_no <= 7:
        return ["truth_assembly", "first_counter", "pressure_build"]
    if chapter_no <= 9:
        return ["public_reversal", "harvest_payoff", "truth_assembly"]
    return ["harvest_payoff", "ending_release", "public_reversal"]


def _target_scene_function_tags(label: str) -> list[str]:
    mapping = {
        "对话参考片段": [
            "lie_coverup", "probe_questioning", "pressure_escalation",
            "public_face_slap", "relationship_shift",
        ],
        "动作/叙事参考片段": [
            "trigger_abnormal", "status_confirmation", "evidence_drop",
            "truth_reveal", "counterattack_execute",
        ],
        "情绪参考片段": [
            "status_confirmation", "pressure_escalation",
            "relationship_shift", "hook_suspend", "ending_release",
        ],
        "冲突/反击参考片段": [
            "pressure_escalation", "evidence_drop", "truth_reveal",
            "counterattack_execute", "public_face_slap",
        ],
        "付费卡点参考片段": [
            "hook_suspend", "truth_reveal", "evidence_drop",
            "public_face_slap", "counterattack_execute",
        ],
    }
    return mapping.get(label, [])


def _target_narrative_functions(label: str) -> list[str]:
    mapping = {
        "对话参考片段": ["试探", "对峙", "打脸", "揭露"],
        "动作/叙事参考片段": ["铺垫", "怀疑", "调查", "证据形成", "设局"],
        "情绪参考片段": ["受压", "怀疑", "收束", "崩溃"],
        "冲突/反击参考片段": ["对峙", "揭露", "打脸", "追责"],
        "付费卡点参考片段": ["反转", "对峙", "揭露", "打脸"],
    }
    return mapping.get(label, [])


def _target_focus_tags(label: str) -> set[str]:
    mapping = {
        "对话参考片段": {"dialogue_conflict", "relationship_tension", "action_reaction"},
        "动作/叙事参考片段": {"action_reaction", "transition_bridge", "setting_support"},
        "情绪参考片段": {"emotion_pressure", "relationship_tension", "payoff_emotion"},
        "冲突/反击参考片段": {"dialogue_conflict", "evidence_logic", "action_reaction"},
        "付费卡点参考片段": {"hook_signal", "evidence_logic", "action_reaction"},
    }
    return mapping.get(label, set())


def _rerank_chunk_candidates(
    label: str,
    rerank_text: str,
    candidates: list[tuple],
    target_story_phases: list[str] | None = None,
    target_scene_functions: list[str] | None = None,
    target_emotion_tags: list[str] | None = None,
    target_reader_effect_tags: list[str] | None = None,
    target_pacing_tags: list[str] | None = None,
) -> list[tuple]:
    target_tag_map = {
        "动作/叙事参考片段": {"Plot", "Setting"},
        "情绪参考片段": {"Emotion"},
        "冲突/反击参考片段": {"Conflict"},
        "付费卡点参考片段": {"Conflict", "Plot"},
        "对话参考片段": {"Conflict", "Plot"},
    }
    expected_tags = target_tag_map.get(label, set())
    expected_focus_tags = _target_focus_tags(label)
    expected_narrative_functions = set(_target_narrative_functions(label))
    target_story_phases = target_story_phases or []
    target_scene_functions = target_scene_functions or []
    target_emotion_tags = set(target_emotion_tags or [])
    target_reader_effect_tags = set(target_reader_effect_tags or [])
    target_pacing_tags = set(target_pacing_tags or [])
    scored = []
    for doc, meta, dist in candidates:
        meta = meta or {}
        query_score = meta.get("_query_score")
        if query_score not in (None, ""):
            base_sim = max(float(query_score), 0.0)
        else:
            base_sim = 0.0 if dist is None else 1.0 / (1.0 + max(float(dist), 0.0))
        overlap = _ngram_overlap_score(rerank_text, _candidate_anchor_text(doc, meta))
        semantic_tag = str(meta.get("semantic_tag", "") or meta.get("style_tag", "") or "")
        content_role = str(meta.get("content_role", "") or "")
        chunk_level = str(meta.get("chunk_level", "") or "")
        narrative_function = str(meta.get("narrative_function", "") or "")
        story_phase_tag = str(meta.get("story_phase_tag", "") or "")
        scene_function_tag = str(meta.get("scene_function_tag", "") or "")
        focus_tags = {
            val.strip()
            for val in str(meta.get("semantic_focus_tags_text", "") or "").split("|")
            if val.strip()
        }
        conflict_text = str(meta.get("conflict_type_text", "") or "")
        emotion_text = str(meta.get("emotion_tag_text", "") or "")
        evidence_text = str(meta.get("evidence_tag_text", "") or "")
        emotion_tags = set(_split_tag_text(emotion_text))
        reader_effect_tags = set(_split_tag_text(str(meta.get("reader_effect_tag_text", "") or "")))
        pacing_tags = set(_split_tag_text(str(meta.get("pacing_tag", "") or "")))
        bonus = 0.0
        if semantic_tag in expected_tags:
            bonus += 0.28
        if narrative_function and narrative_function in expected_narrative_functions:
            bonus += 0.18
        if story_phase_tag and story_phase_tag in target_story_phases:
            bonus += 0.18
        if scene_function_tag and scene_function_tag in target_scene_functions:
            bonus += 0.28
        if focus_tags and focus_tags & expected_focus_tags:
            bonus += 0.26
        elif expected_focus_tags and label == "对话参考片段":
            bonus -= 0.10
        if target_emotion_tags and emotion_tags & target_emotion_tags:
            bonus += 0.14
        if target_reader_effect_tags and reader_effect_tags & target_reader_effect_tags:
            bonus += 0.12
        if target_pacing_tags and pacing_tags & target_pacing_tags:
            bonus += 0.08
        if label == "冲突/反击参考片段" and conflict_text:
            bonus += 0.10
        if label == "情绪参考片段" and emotion_text:
            bonus += 0.10
        if label == "情绪参考片段" and target_emotion_tags and emotion_tags & target_emotion_tags:
            bonus += 0.08
        if label == "付费卡点参考片段" and target_reader_effect_tags and reader_effect_tags & target_reader_effect_tags:
            bonus += 0.08
        if label in {"动作/叙事参考片段", "付费卡点参考片段"} and evidence_text:
            bonus += 0.08
        if label == "付费卡点参考片段" and content_role == "paywall_candidate":
            bonus += 0.35
        if chunk_level == "L1":
            bonus += 0.08
        if str(meta.get("primary_outline_tag", "") or "") == "chapter_outline":
            bonus += 0.05
        if str(meta.get("matched_chapter_beat", "") or "").strip():
            bonus += 0.04
        score = base_sim * 0.55 + overlap * 0.20 + min(bonus, 0.50) * 0.25
        scored.append((score, doc, meta, dist))
    scored.sort(key=lambda item: (-item[0], item[3] if item[3] is not None else float("inf")))
    return [(doc, meta, dist) for _, doc, meta, dist in scored]


_LAST_RAG_TRACE = {}


def get_rag_bundle(outline: str, blueprint: dict, ch: dict,
                   scene_card: dict, prev_summary: dict,
                   sources: list = None,
                   is_ch4: bool = False) -> str:
    """
    五路查询，适配轻量版 chunk rag v22 metadata。
      - 仅检索 scene
      - outline_tag 由规则生成，仅作为过滤/排序辅助
      - LLM 只提供 beat_index，系统回填 matched_chapter_beat，生成器主要依赖 semantic_tag + content_role + beat 重排
    返回带标签分组的 rag_context，让模型清楚每段片段的用途。
    """
    global _LAST_RAG_TRACE
    if not _rag_enabled():
        _LAST_RAG_TRACE = {}
        return ""
    col = _get_rag_collection()
    if not col:
        _LAST_RAG_TRACE = {}
        return ""

    per_k          = int(RAG_CFG.get("per_query_top_k", 4))
    max_per_source = int(RAG_CFG.get("max_per_source", 3))
    max_chars      = int(RAG_CFG.get("max_query_chars", 600))
    max_each       = int(RAG_CFG.get("max_chunk_chars", 600))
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
    chapter_emotion_tags = _target_emotion_tags(ch or {}, "情绪参考片段")
    chapter_reader_tags = _target_reader_effect_tags("情绪参考片段", is_ch4)
    chapter_pacing_tags = _target_pacing_tags("动作/叙事参考片段", is_ch4)

    bp = blueprint or {}
    beat_texts = _scene_card_beats(scene_card or {})
    beat_block = "\n".join(f"- {beat}" for beat in beat_texts[:6])
    dialogue_triggers = [
        str(item.get("dialogue_trigger", "")).strip()
        for item in (scene_card or {}).get("beats", []) or []
        if isinstance(item, dict) and str(item.get("dialogue_trigger", "")).strip()
    ][:4]
    base = [
        f"梗概:{outline[:500]}",
        f"题材:{bp.get('genre','')}",
        f"主角:{bp.get('protagonist','')}",
    ]
    plot_q = "\n".join(base + [
        f"冲突:{bp.get('core_conflict','')}",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"冲突类型:{'|'.join(ch.get('conflict_type', []) or [])}",
        f"关键事件:{'|'.join(ch.get('key_events', []) or [])}",
        f"目标情绪标签:{'|'.join(chapter_emotion_tags)}",
        f"目标读者反馈:{'|'.join(chapter_reader_tags)}",
        f"目标节奏:{'|'.join(chapter_pacing_tags)}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        "本章拍点：",
        beat_block,
        f"上章摘要:{(prev_summary or {}).get('what','')}",
        f"上章揭露:{(prev_summary or {}).get('revealed_info','')}",
        f"未解悬念:{'|'.join((prev_summary or {}).get('open_threads', []) or [])}",
    ])[:max_chars]
    emo_q = "\n".join(base + [
        f"情绪:{ch.get('emotion','')}",
        f"文章情绪:{'|'.join(ch.get('article_emotion', []) or [])}",
        f"读者情绪:{'|'.join(ch.get('reader_emotion', []) or [])}",
        f"引擎:{bp.get('emotional_engine','')}",
        f"目标情绪标签:{'|'.join(chapter_emotion_tags)}",
        f"目标读者反馈:{'|'.join(chapter_reader_tags)}",
        "本章拍点：",
        beat_block,
        *emo_templates,
    ])[:max_chars]
    dia_q = "\n".join(base + [
        "本章对白触发：",
        "\n".join(dialogue_triggers),
        "本章拍点：",
        beat_block,
        f"目标情绪标签:{'|'.join(_target_emotion_tags(ch or {}, '对话参考片段'))}",
        f"目标读者反馈:{'|'.join(_target_reader_effect_tags('对话参考片段', is_ch4))}",
        *dia_templates,
        f"本章剧情:{ch.get('plot','')}",
    ])[:max_chars]
    conflict_q = "\n".join(base + [
        *conflict_templates,
        f"冲突:{bp.get('core_conflict','')}",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"冲突类型:{'|'.join(ch.get('conflict_type', []) or [])}",
        f"证据元素:{'|'.join(ch.get('evidence_list', []) or [])}",
        f"目标情绪标签:{'|'.join(_target_emotion_tags(ch or {}, '冲突/反击参考片段'))}",
        f"目标读者反馈:{'|'.join(_target_reader_effect_tags('冲突/反击参考片段', is_ch4))}",
        f"目标节奏:{'|'.join(_target_pacing_tags('冲突/反击参考片段', is_ch4))}",
        "本章拍点：",
        beat_block,
    ])[:max_chars]
    paywall_q = "\n".join(base + [
        *paywall_templates,
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"钩子:{ch.get('hook','')}",
        f"目标读者反馈:{'|'.join(_target_reader_effect_tags('付费卡点参考片段', is_ch4))}",
        f"目标节奏:{'|'.join(_target_pacing_tags('付费卡点参考片段', is_ch4))}",
        "本章拍点：",
        beat_block,
    ])[:max_chars]

    # 五路查询规格：
    # (query, rerank_text, where_filter, fallback_where, label, target_story_phases, target_scene_functions)
    scene_levels = ["L1"]
    plot_rerank = "\n".join([ch.get("plot", ""), ch.get("chapter_function", "") or ch.get("function", ""), ch.get("emotion_arc", ""), "|".join(ch.get("key_events", []) or []), (scene_card or {}).get("opening", ""), *beat_texts[:5], (prev_summary or {}).get("what", ""), (prev_summary or {}).get("revealed_info", "")])
    emo_rerank = "\n".join([ch.get("emotion", ""), ch.get("emotion_arc", ""), "|".join(ch.get("article_emotion", []) or []), "|".join(ch.get("reader_emotion", []) or []), bp.get("emotional_engine", ""), *beat_texts[:4], ch.get("hook", ""), (prev_summary or {}).get("char_state", "")])
    dia_rerank = "\n".join(dialogue_triggers + beat_texts[:4] + [ch.get("plot", ""), ch.get("chapter_function", "")])
    conflict_rerank = "\n".join([bp.get("core_conflict", ""), ch.get("plot", ""), "|".join(ch.get("conflict_type", []) or []), "|".join(ch.get("evidence_list", []) or []), *beat_texts[:5], ch.get("hook", "")])
    paywall_rerank = "\n".join([ch.get("hook", ""), ch.get("chapter_function", ""), (scene_card or {}).get("chapter_end_hook", ""), *beat_texts[-3:]])
    dia_story_phases = _target_story_phase_tags("对话参考片段", ch, is_ch4)
    plot_story_phases = _target_story_phase_tags("动作/叙事参考片段", ch, is_ch4)
    emo_story_phases = _target_story_phase_tags("情绪参考片段", ch, is_ch4)
    conflict_story_phases = _target_story_phase_tags("冲突/反击参考片段", ch, is_ch4)
    paywall_story_phases = _target_story_phase_tags("付费卡点参考片段", ch, is_ch4)
    dia_scene_functions = _target_scene_function_tags("对话参考片段")
    plot_scene_functions = _target_scene_function_tags("动作/叙事参考片段")
    emo_scene_functions = _target_scene_function_tags("情绪参考片段")
    conflict_scene_functions = _target_scene_function_tags("冲突/反击参考片段")
    paywall_scene_functions = _target_scene_function_tags("付费卡点参考片段")
    query_specs = [
        (
            dia_q,
            dia_rerank,
            _rag_label_where({"semantic_tag": {"$in": ["Conflict", "Plot"]}}, scene_levels, ["chapter_scene"], dia_story_phases, dia_scene_functions),
            _rag_level_where({"semantic_tag": {"$in": ["Conflict", "Plot"]}}, scene_levels, ["chapter_scene"]),
            "对话参考片段",
            dia_story_phases,
            dia_scene_functions,
        ),
        (
            plot_q,
            plot_rerank,
            _rag_label_where({"semantic_tag": {"$in": ["Plot", "Setting"]}}, scene_levels, ["chapter_scene"], plot_story_phases, plot_scene_functions),
            _rag_level_where({"semantic_tag": {"$in": ["Plot", "Setting"]}}, scene_levels, ["chapter_scene"]),
            "动作/叙事参考片段",
            plot_story_phases,
            plot_scene_functions,
        ),
        (
            emo_q,
            emo_rerank,
            _rag_label_where({"semantic_tag": "Emotion"}, scene_levels, ["chapter_scene"], emo_story_phases, emo_scene_functions),
            _rag_level_where({"semantic_tag": "Emotion"}, scene_levels, ["chapter_scene"]),
            "情绪参考片段",
            emo_story_phases,
            emo_scene_functions,
        ),
        (
            conflict_q,
            conflict_rerank,
            _rag_label_where({"semantic_tag": "Conflict"}, scene_levels, ["chapter_scene"], conflict_story_phases, conflict_scene_functions),
            _rag_level_where({"semantic_tag": "Conflict"}, scene_levels, ["chapter_scene"]),
            "冲突/反击参考片段",
            conflict_story_phases,
            conflict_scene_functions,
        ),
    ]
    # 第4章额外检索付费卡点片段
    if is_ch4:
        query_specs.append(
            (
                paywall_q,
                paywall_rerank,
                _rag_label_where({}, ["L1"], ["paywall_candidate"], paywall_story_phases, paywall_scene_functions),
                _rag_level_where({"semantic_tag": {"$in": ["Conflict", "Plot"]}}, scene_levels, ["chapter_scene"]),
                "付费卡点参考片段",
                paywall_story_phases,
                paywall_scene_functions,
            ),
        )

    def run_queries(use_source_filter: bool = True):
        groups: dict = {}
        group_items: dict = {}
        seen_text = set()
        per_source = {}
        distances_by_label = {}
        query_fetch_k = max(per_k * 4, 12)
        for q, rerank_text, where_filter, legacy_where, label, target_story_phases, target_scene_functions in query_specs:
            try:
                res = col.query(
                    query_texts=[q],
                    n_results=query_fetch_k,
                    where=_merge_where(where_filter, sources or []) if use_source_filter else where_filter,
                )
            except Exception:
                # where 过滤不可用时，降级为无过滤
                res = col.query(query_texts=[q], n_results=query_fetch_k)

            docs  = (res or {}).get("documents", [[]])
            metas = (res or {}).get("metadatas", [[]])
            dists = (res or {}).get("distances", [[]])
            scores = (res or {}).get("scores", [[]])
            docs  = docs[0]  if docs  and isinstance(docs[0],  list) else []
            metas = metas[0] if metas and isinstance(metas[0], list) else []
            dists = dists[0] if dists and isinstance(dists[0], list) else []
            scores = scores[0] if scores and isinstance(scores[0], list) else []

            if not docs and where_filter != legacy_where:
                try:
                    res = col.query(
                        query_texts=[q],
                        n_results=query_fetch_k,
                        where=_merge_where(legacy_where, sources or []) if use_source_filter else legacy_where,
                    )
                except Exception:
                    res = col.query(query_texts=[q], n_results=query_fetch_k)

                docs  = (res or {}).get("documents", [[]])
                metas = (res or {}).get("metadatas", [[]])
                dists = (res or {}).get("distances", [[]])
                scores = (res or {}).get("scores", [[]])
                docs  = docs[0]  if docs  and isinstance(docs[0],  list) else []
                metas = metas[0] if metas and isinstance(metas[0], list) else []
                dists = dists[0] if dists and isinstance(dists[0], list) else []
                scores = scores[0] if scores and isinstance(scores[0], list) else []

            enriched_candidates = []
            for idx, (doc, meta) in enumerate(zip(docs, metas)):
                meta_copy = dict(meta or {})
                meta_copy["_query_score"] = float(scores[idx]) if idx < len(scores) and scores[idx] is not None else None
                enriched_candidates.append((doc, meta_copy, dists[idx] if idx < len(dists) else None))
            candidates = _rerank_chunk_candidates(
                label,
                rerank_text,
                enriched_candidates,
                target_story_phases=target_story_phases,
                target_scene_functions=target_scene_functions,
                target_emotion_tags=_target_emotion_tags(ch or {}, label),
                target_reader_effect_tags=_target_reader_effect_tags(label, is_ch4),
                target_pacing_tags=_target_pacing_tags(label, is_ch4),
            )

            for d, m, dist in candidates:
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
                    "title": str((m or {}).get("title", "") or ""),
                    "chunk_id": str((m or {}).get("chunk_id", "") or ""),
                    "chapter_no": str((m or {}).get("chapter_no", "") or ""),
                    "chapter_title": str((m or {}).get("chapter_title", "") or ""),
                    "section_type": str((m or {}).get("section_type", "") or ""),
                    "chunk_level": str((m or {}).get("chunk_level", "") or ""),
                    "content_role": str((m or {}).get("content_role", "") or ""),
                    "style_tag": str((m or {}).get("style_tag", "") or (m or {}).get("semantic_tag", "") or ""),
                    "style_tag_text": str((m or {}).get("style_tag_text", "") or ""),
                    "semantic_tag": str((m or {}).get("semantic_tag", "") or ""),
                    "primary_outline_tag": str((m or {}).get("primary_outline_tag", "") or ""),
                    "scene_summary": str((m or {}).get("scene_summary", "") or ""),
                    "chunk_summary": str((m or {}).get("chunk_summary", "") or ""),
                    "chapter_function": str((m or {}).get("chapter_function", "") or ""),
                    "narrative_function": str((m or {}).get("narrative_function", "") or ""),
                    "event_tag_text": str((m or {}).get("event_tag_text", "") or ""),
                    "conflict_type_text": str((m or {}).get("conflict_type_text", "") or ""),
                    "emotion_tag_text": str((m or {}).get("emotion_tag_text", "") or ""),
                    "reader_effect_tag_text": str((m or {}).get("reader_effect_tag_text", "") or ""),
                    "pacing_tag": str((m or {}).get("pacing_tag", "") or ""),
                    "scene_tag_text": str((m or {}).get("scene_tag_text", "") or ""),
                    "evidence_tag_text": str((m or {}).get("evidence_tag_text", "") or ""),
                    "character_tag_text": str((m or {}).get("character_tag_text", "") or ""),
                    "mapped_chapter_card_id": str((m or {}).get("mapped_chapter_card_id", "") or ""),
                    "story_phase_tag": str((m or {}).get("story_phase_tag", "") or ""),
                    "scene_function_tag": str((m or {}).get("scene_function_tag", "") or ""),
                    "semantic_focus_tags_text": str((m or {}).get("semantic_focus_tags_text", "") or ""),
                    "matched_chapter_beat_index": int((m or {}).get("matched_chapter_beat_index", 0) or 0),
                    "matched_chapter_beat": str((m or {}).get("matched_chapter_beat", "") or ""),
                    "label_source": str((m or {}).get("label_source", "") or ""),
                    "label_confidence": (None if (m or {}).get("label_confidence") in (None, "") else round(float((m or {}).get("label_confidence")), 4)),
                    "sentence_count": int((m or {}).get("sentence_count", 0) or 0),
                    "char_len": int((m or {}).get("char_len", len(s)) or len(s)),
                    "query_score": (None if (m or {}).get("_query_score") in (None, "") else round(float((m or {}).get("_query_score")), 6)),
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
        return ""

    if not groups:
        _LAST_RAG_TRACE = {
            "query_labels": [spec[4] for spec in query_specs],
            "groups": {},
            "group_items": {},
            "per_source": {},
            "distances_by_label": {},
        }
        return ""

    # 拼接分组文本，总字数限制
    max_total = int(RAG_CFG.get("max_total_chars", 2500))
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
    _LAST_RAG_TRACE = {
        "query_labels": [spec[4] for spec in query_specs],
        "groups": groups,
        "group_items": group_items,
        "per_source": per_source,
        "distances_by_label": distances_by_label,
    }
    return ctx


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
#  蓝图提炼
# ═══════════════════════════════════════════
def extract_blueprint(outline: str, model: str,
                      extra_requirement: str = "",
                      humanized: bool = False) -> dict:
    schema = c("blueprint_schema", "{}") or "{}"
    prefix = c("blueprint_prompt_prefix", "") or ""
    sys_p  = c("blueprint_system_prompt", "") or ""
    framework_guidance = build_framework_guidance(extra_requirement, humanized)
    prompt = "\n\n".join(part for part in [
        framework_guidance,
        prompt_block("blueprint_editor_prompt"),
        prefix + schema,
        prompt_block("blueprint_quality_boost"),
        "Outline:\n" + outline,
    ] if str(part or "").strip())

    raw    = llm(sys_p, prompt, model=model, max_tokens=1200,
                 temperature=TEMPS.get("blueprint", 0.25))
    clean  = raw.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```[a-z]*\n?", "", clean)
        clean = re.sub(r"\n?```\s*$", "", clean).strip()

    parsed = parse_json(clean, {})
    if not isinstance(parsed, dict) or not parsed.get("genre"):
        print(f"  【蓝图警告】解析失败，修复中...\n  原始返回: {raw[:300]}")
        repaired = fix_json_llm(raw, schema, model=model, expect="object")
        parsed   = parse_json(repaired, {})
    return parsed if isinstance(parsed, dict) else {}


# ═══════════════════════════════════════════
#  章节规划
# ═══════════════════════════════════════════
_CN = {"一":1,"二":2,"三":3,"四":4,"五":5,
       "六":6,"七":7,"八":8,"九":9,"十":10}

def _cn2i(s: str) -> int:
    return int(s) if s.isdigit() else _CN.get(s, 0)


def _parse_outline_chapters(outline: str) -> list:
    payload = parse_outline_book(outline, "runtime_outline.txt")
    cards = payload.get("chapter_cards", []) or []
    chapters = []
    for card in cards:
        article_emotion = "|".join(card.get("article_emotion", []) or [])
        scene_count = max(3, min(5, len(card.get("scene_list", []) or []) or len(card.get("key_events", []) or []) or 3))
        emotions = list(card.get("article_emotion", []) or [])
        if len(emotions) >= 2:
            emotion_arc = "->".join(emotions[:3])
        elif emotions:
            emotion_arc = f"{emotions[0]}->升级"
        else:
            emotion_arc = str(card.get("pacing", "") or "压抑->爆发")
        chapters.append({
            "chapter": int(card.get("chapter_no", 0) or 0),
            "plot": str(card.get("plot_summary", "") or "推进剧情"),
            "emotion": pick_emotion_label(article_emotion),
            "hook": str(card.get("hook_type", "") or ""),
            "emotion_arc": emotion_arc,
            "beat_count": scene_count,
            "function": str(card.get("chapter_function", "") or ""),
            "stage": str(card.get("stage", "") or ""),
            "pacing": str(card.get("pacing", "") or ""),
            "chapter_function": str(card.get("chapter_function", "") or ""),
            "conflict_type": list(card.get("conflict_type", []) or []),
            "article_emotion": list(card.get("article_emotion", []) or []),
            "reader_emotion": list(card.get("reader_emotion", []) or []),
            "key_events": list(card.get("key_events", []) or []),
            "key_characters": list(card.get("key_characters", []) or []),
            "scene_list": list(card.get("scene_list", []) or []),
            "evidence_list": list(card.get("evidence_list", []) or []),
            "hook_strength": str(card.get("hook_strength", "") or ""),
        })
    return chapters[:N_CH] if len(chapters) >= N_CH else []


def plan_chapters(outline: str, blueprint: dict, model: str) -> list:
    # 先尝试本地解析
    local = _parse_outline_chapters(outline)
    if local:
        print("  【确认】从梗概直接提取10章结构。")
        return local

    # 调LLM规划
    prompt_tmpl = c("chapter_plan_prompt", "") or ""
    prompt = (prompt_tmpl
              .replace("{blueprint}", json.dumps(blueprint, ensure_ascii=False))
              .replace("{outline}", outline))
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
        try:
            beat_count = int(item.get("beat_count", 3) or 3)
        except Exception:
            beat_count = 3
        result.append({
            "chapter": i + 1,
            "plot":    item.get("plot", "推进剧情").strip() or "推进剧情",
            "emotion": item.get("emotion", "紧绷压抑").strip() or "紧绷压抑",
            "hook":    item.get("hook", "").strip(),
            "emotion_arc": str(item.get("emotion_arc", "") or item.get("emotion", "") or ""),
            "beat_count": max(3, min(5, beat_count)),
            "function": str(item.get("function", "") or item.get("chapter_function", "") or ""),
            "stage": str(item.get("stage", "") or ""),
            "pacing": str(item.get("pacing", "") or ""),
            "chapter_function": str(item.get("chapter_function", "") or ""),
            "conflict_type": list(item.get("conflict_type", []) or []),
            "article_emotion": list(item.get("article_emotion", []) or []),
            "reader_emotion": list(item.get("reader_emotion", []) or []),
            "key_events": list(item.get("key_events", []) or []),
            "key_characters": list(item.get("key_characters", []) or []),
            "scene_list": list(item.get("scene_list", []) or []),
            "evidence_list": list(item.get("evidence_list", []) or []),
            "hook_strength": str(item.get("hook_strength", "") or ""),
        })
    return result


# ═══════════════════════════════════════════
#  场景卡
# ═══════════════════════════════════════════
def build_scene_card(outline: str, blueprint: dict, ch: dict,
                     prev_summary: dict, model: str,
                     fewshot_examples: str = "",
                     extra_requirement: str = "",
                     humanized: bool = False) -> dict:
    sys_p  = c("scene_card_system_prompt", "") or ""
    fmt    = c("scene_card_format", "{}") or "{}"
    hook   = ch.get("hook", "")
    framework_guidance = build_framework_guidance(extra_requirement, humanized)
    blueprint_execution = prompt_block("blueprint_execution_prompt")
    prompt_parts = [
        framework_guidance,
        blueprint_execution,
        f"梗概：{outline[:800]}",
        f"蓝图：{json.dumps(blueprint, ensure_ascii=False)}",
        f"本章：第{ch['chapter']}章 剧情={ch['plot']} 情绪={ch['emotion']} 钩子={hook}\n"
        f"阶段={ch.get('stage','')} 节奏={ch.get('pacing','')} 章节功能={ch.get('chapter_function','') or ch.get('function','')}\n"
        f"情绪弧={ch.get('emotion_arc','')} 拍数={ch.get('beat_count', 3)}\n"
        f"冲突={json.dumps(ch.get('conflict_type', []), ensure_ascii=False)}\n"
        f"关键事件={json.dumps(ch.get('key_events', []), ensure_ascii=False)}\n"
        f"关键人物={json.dumps(ch.get('key_characters', []), ensure_ascii=False)}\n"
        f"场景={json.dumps(ch.get('scene_list', []), ensure_ascii=False)} 证据={json.dumps(ch.get('evidence_list', []), ensure_ascii=False)}",
        f"上章摘要：{json.dumps(prev_summary, ensure_ascii=False)}",
        prompt_block("scene_card_quality_boost"),
        f"【导语 Few-Shot（只借开头抓手、冲突推进和钩子组织，不借剧情）】\n{fewshot_examples}" if fewshot_examples.strip() else "",
        f"输出格式：{fmt}",
    ]
    prompt = "\n\n".join(part for part in prompt_parts if str(part or "").strip())
    raw    = llm(sys_p, prompt, model=model, max_tokens=800,
                 temperature=TEMPS.get("scene_card", 0.35))
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict) or not parsed.get("beats"):
        repaired = fix_json_llm(raw, fmt, model=model, expect="object")
        parsed   = parse_json(repaired, {})
    return parsed if isinstance(parsed, dict) else {
        "opening": ch["plot"][:30],
        "beats":   [{
            "beat": ch["plot"],
            "dialogue_trigger": "冲突",
            "hook": ch.get("hook", ""),
            "beat_budget": "280",
            "beat_function": ch.get("function", "") or ch.get("chapter_function", ""),
        }],
        "chapter_end_hook": ch.get("hook", ""),
    }


# ═══════════════════════════════════════════
#  正文生成
# ═══════════════════════════════════════════
def build_style_rules() -> str:
    rules = c("style_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_format_rules() -> str:
    rules = cfgv("bestseller_format_profile.prompt_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_context_rules() -> str:
    rules = cfgv("context_format_rules.prompt_rules", []) or []
    if rules:
        return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))
    # 无显式提示词时，根据配置生成简版规则文本
    lines = []
    if cfgv("context_format_rules.contexts.chat.enabled", True):
        lines.append("聊天/短信文本用【...】；电话通话对白保持“...”。")
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(lines))


def _compact_scene_card_for_generation(scene_card: dict, ch: dict) -> dict:
    beats = []
    max_beats = max(2, min(4, int((ch or {}).get("beat_count", 3) or 3)))
    for item in (scene_card or {}).get("beats", []) or []:
        if not isinstance(item, dict):
            continue
        beat = {
            "beat": str(item.get("beat", "") or "").strip(),
            "dialogue_trigger": str(item.get("dialogue_trigger", "") or "").strip(),
            "hook": str(item.get("hook", "") or "").strip(),
            "beat_budget": str(item.get("beat_budget", "") or "").strip(),
            "beat_function": str(item.get("beat_function", "") or "").strip(),
        }
        if any(beat.values()):
            beats.append(beat)
        if len(beats) >= max_beats:
            break
    return {
        "opening": str((scene_card or {}).get("opening", "") or "").strip(),
        "beats": beats,
        "chapter_end_hook": str((scene_card or {}).get("chapter_end_hook", "") or "").strip(),
    }


def _remove_placeholder_fragments(text: str) -> str:
    lines = []
    for line in str(text or "").splitlines():
        s = line.strip()
        if re.fullmatch(r"微博热搜[:：]\s*#?\.\.\.#?", s):
            continue
        if re.fullmatch(r"热搜话题[:：]\s*#?\.\.\.#?", s):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def generate_chapter(outline: str, blueprint: dict, ch: dict,
                     scene_card: dict, prev_summary: dict,
                     budget: int, model: str,
                     outline_sources: list = None,
                     is_ch4: bool = False,
                     fewshot_examples: str = "",
                     extra_requirement: str = "",
                     humanized: bool = False) -> str:
    # 上章最后两句
    last_lines = prev_summary.get("last_lines", "")
    last_block = f"（必须自然衔接这两句后继续）：{last_lines}" if last_lines else "（第一章，直接从开头写起）"

    # 第4章付费卡点提示
    paywall = c("chapter4_paywall_prompt", "") if is_ch4 else ""

    sys_p = "\n\n".join(part for part in [
        c("generate_system_prompt", "") or "",
        build_framework_guidance(extra_requirement, humanized),
        prompt_block("blueprint_execution_prompt"),
        prompt_block("novel_quality_boost"),
        "写作时模仿参考片段和 few-shot 示例的冲突推进、节奏密度、情绪卡点与章尾钩子组织方式，但内容必须完全原创，不得照抄任何片段。",
    ] if str(part or "").strip())
    tmpl   = c("generate_prompt", "") or ""
    rag_context = get_rag_bundle(
        outline, blueprint, ch, scene_card, prev_summary,
        sources=outline_sources or [],
        is_ch4=is_ch4,
    )
    if not rag_context:
        rag_context = "（无）"
    scene_card_payload = _compact_scene_card_for_generation(scene_card, ch)
    prompt = (tmpl
              .replace("{outline}",      outline[:1200])
              .replace("{blueprint}",    json.dumps(blueprint, ensure_ascii=False))
              .replace("{plot}",         ch["plot"])
              .replace("{emotion}",      ch["emotion"])
              .replace("{chapter_function}", str(ch.get("chapter_function", "") or ch.get("function", "") or ""))
              .replace("{emotion_arc}",  str(ch.get("emotion_arc", "") or ""))
              .replace("{beat_count}",   str(ch.get("beat_count", 3) or 3))
              .replace("{scene_card}",   json.dumps(scene_card_payload, ensure_ascii=False))
              .replace("{prev_summary}", json.dumps(prev_summary, ensure_ascii=False))
              .replace("{rag_context}",  rag_context)
              .replace("{fewshot_examples}", fewshot_examples.strip() or "（无）")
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


def polish_light(text: str, model: str) -> str:
    sys_p = c("polish_system_prompt", "") or ""
    prompt = (c("polish_light_prompt", "") or "").replace("{text}", text)
    return llm(sys_p, prompt, model=model,
               max_tokens=min(int(len(text) * 2.0), 2600),
               temperature=min(TEMPS.get("polish", 0.40), 0.40))


# ═══════════════════════════════════════════
#  章节摘要（用于连贯性）
# ═══════════════════════════════════════════
def gen_summary(text: str, model: str) -> dict:
    sys_p  = c("summary_system_prompt", "") or ""
    prompt = (c("summary_prompt", "") or "").replace("{text}", text[:2000])
    raw    = llm(sys_p, prompt, model=model, max_tokens=500,
                 temperature=TEMPS.get("summary", 0.3))
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict):
        parsed = {}
    parsed.setdefault("what", "")
    parsed.setdefault("who_won", "")
    parsed.setdefault("revealed_info", "")
    parsed.setdefault("char_state", "")
    parsed.setdefault("open_threads", [])
    parsed.setdefault("hook", "")
    parsed.setdefault("last_lines", "")
    if not isinstance(parsed.get("open_threads"), list):
        parsed["open_threads"] = _split_tag_text(parsed.get("open_threads"))
    parsed["open_threads"] = [str(item).strip() for item in parsed.get("open_threads", []) if str(item).strip()][:2]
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
                  .replace("{plot}", str((plan[idx] or {}).get("plot", "") or ""))
                  .replace("{chapter_function}", str((plan[idx] or {}).get("chapter_function", "") or (plan[idx] or {}).get("function", "") or ""))
                  .replace("{emotion_arc}", str((plan[idx] or {}).get("emotion_arc", "") or ""))
                  .replace("{hook}", str((plan[idx] or {}).get("hook", "") or ""))
                  .replace("{tail}", tail))
        try:
            extra = llm(sys_p, prompt, model=model,
                        max_tokens=int(add * 2.5),
                        temperature=TEMPS.get("global_pad", 0.82))
            extra = _remove_placeholder_fragments(extra)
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


def _copy_jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def _chapter_reference_payload(ch: dict, scene_card: dict, rag_payload: dict) -> dict:
    payload = rag_payload if isinstance(rag_payload, dict) else {}
    query_labels = payload.get("query_labels") if isinstance(payload.get("query_labels"), list) else []
    group_items = payload.get("group_items") if isinstance(payload.get("group_items"), dict) else {}
    groups = payload.get("groups") if isinstance(payload.get("groups"), dict) else {}
    per_source = payload.get("per_source") if isinstance(payload.get("per_source"), dict) else {}
    distances_by_label = payload.get("distances_by_label") if isinstance(payload.get("distances_by_label"), dict) else {}
    return {
        "chapter": int(ch.get("chapter", 0) or 0),
        "plot": str(ch.get("plot", "") or ""),
        "emotion": str(ch.get("emotion", "") or ""),
        "hook": str(ch.get("hook", "") or ""),
        "emotion_arc": str(ch.get("emotion_arc", "") or ""),
        "beat_count": int(ch.get("beat_count", 0) or 0),
        "function": str(ch.get("function", "") or ch.get("chapter_function", "") or ""),
        "scene_card": _copy_jsonable(scene_card or {}),
        "query_labels": list(query_labels),
        "groups": _copy_jsonable(groups),
        "group_items": _copy_jsonable(group_items),
        "per_source": _copy_jsonable(per_source),
        "distances_by_label": _copy_jsonable(distances_by_label),
    }


def _format_reference_markdown(title: str, model: str, outline_sources: list, chapter_refs: list[dict],
                               fewshot_sources: list[str] | None = None,
                               fewshot_examples: list[dict] | None = None) -> str:
    lines: list[str] = []
    lines.append(f"# 参考片段清单：{title}")
    lines.append("")
    lines.append(f"- 模型：`{model}`")
    if outline_sources:
        lines.append("- 梗概检索命中：")
        for hit in outline_sources[:8]:
            if isinstance(hit, dict):
                src = str(hit.get("source", "") or "")
                score = float(hit.get("score", 0) or 0)
                lines.append(f"  - `{src}`  分数 `{score:.3f}`")
            else:
                lines.append(f"  - `{hit}`")
    if fewshot_sources:
        lines.append("- 导语 Few-Shot 来源：")
        for src in fewshot_sources:
            lines.append(f"  - `{src}`")
    if fewshot_examples:
        lines.append("- 导语 Few-Shot 摘录：")
        for item in fewshot_examples:
            src = str((item or {}).get("source", "") or "")
            excerpt = str((item or {}).get("excerpt", "") or "").strip()
            if not excerpt:
                continue
            lines.append(f"  - `{src}`")
            lines.append(f"    - {excerpt[:220].replace(chr(10), ' / ')}")
    lines.append("")

    for chapter_ref in chapter_refs:
        chapter_no = int(chapter_ref.get("chapter", 0) or 0)
        lines.append(f"## 第{chapter_no}章")
        lines.append("")
        lines.append(f"- 剧情：{chapter_ref.get('plot', '')}")
        lines.append(f"- 情绪：{chapter_ref.get('emotion', '')}")
        if chapter_ref.get("hook"):
            lines.append(f"- 钩子：{chapter_ref.get('hook', '')}")
        per_source = chapter_ref.get("per_source") or {}
        if per_source:
            top_sources = sorted(per_source.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
            lines.append("- 章节来源分布：")
            for src, cnt in top_sources:
                lines.append(f"  - `{src}` × {cnt}")
        lines.append("")

        group_items = chapter_ref.get("group_items") or {}
        query_labels = chapter_ref.get("query_labels") or []
        for label in query_labels:
            items = group_items.get(label) or []
            if not items:
                continue
            lines.append(f"### {label}")
            lines.append("")
            for idx, item in enumerate(items[:6], 1):
                text = str(item.get("text", "") or "").strip()
                source = str(item.get("source", "") or "")
                chunk_id = str(item.get("chunk_id", "") or "")
                beat = str(item.get("matched_chapter_beat", "") or "")
                semantic = str(item.get("semantic_tag", "") or item.get("style_tag", "") or "")
                role = str(item.get("content_role", "") or "")
                lines.append(f"{idx}. 来源：`{source}`")
                meta_parts = []
                if chunk_id:
                    meta_parts.append(f"标号 `{chunk_id}`")
                if semantic:
                    meta_parts.append(f"语义 `{semantic}`")
                if role:
                    meta_parts.append(f"角色 `{role}`")
                if beat:
                    meta_parts.append(f"拍点 `{beat}`")
                if meta_parts:
                    lines.append(f"   - {'；'.join(meta_parts)}")
                if text:
                    lines.append(f"   - 片段：{text}")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def save_reference_files(title: str, model: str, base_name: str, ts: str,
                         outline_sources: list, chapter_refs: list[dict],
                         fewshot_sources: list[str] | None = None,
                         fewshot_examples: list[dict] | None = None) -> tuple[str, str]:
    ref_dir = OUT_DIR / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    json_path = ref_dir / f"{base_name}_{ts}_references.json"
    md_path = ref_dir / f"{base_name}_{ts}_references.md"
    payload = {
        "title": title,
        "model": model,
        "outline_sources": _copy_jsonable(outline_sources or []),
        "fewshot_sources": _copy_jsonable(fewshot_sources or []),
        "fewshot_examples": _copy_jsonable(fewshot_examples or []),
        "chapters": _copy_jsonable(chapter_refs or []),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(
        _format_reference_markdown(
            title,
            model,
            outline_sources or [],
            chapter_refs or [],
            fewshot_sources or [],
            fewshot_examples or [],
        ),
        encoding="utf-8",
    )
    return str(json_path), str(md_path)


def save_blueprint_bundle(title: str, base_name: str, ts: str,
                          blueprint: dict, chapters: list[dict]) -> str:
    BLUEPRINT_DIR.mkdir(parents=True, exist_ok=True)
    path = BLUEPRINT_DIR / f"{base_name}_{ts}_blueprint.json"
    payload = {
        "title": title,
        "blueprint": _copy_jsonable(blueprint or {}),
        "chapters": _copy_jsonable(chapters or []),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


# ═══════════════════════════════════════════
#  主流程
# ═══════════════════════════════════════════
def generate_novel(outline: str, title: str,
                   model: str, input_filename: str = None,
                   enable_polish: bool = True,
                   extra_requirement: str = "",
                   humanized: bool = False,
                   save_blueprint: bool = False) -> str:

    print(f"\n{'='*55}")
    print(f"【小说】{title}")
    print(f"【模型】{model}  【目标】{W_MIN}~{W_MAX}字  【润色】{'开' if enable_polish else '关'}")
    if humanized:
        print("【生活气】开启")
    if extra_requirement.strip():
        print(f"【额外要求】{extra_requirement[:80]}")
    print(f"【配置】{CFG_PATH}")
    print(f"{'='*55}\n")

    # ── 阶段1：蓝图 ──
    print("【1/3】提炼故事蓝图...")
    blueprint = extract_blueprint(
        outline, model,
        extra_requirement=extra_requirement,
        humanized=humanized,
    )
    print(f"  类型={blueprint.get('genre','')}  引擎={blueprint.get('emotional_engine','')}")
    outline_sources = get_top_sources_from_outline(outline, blueprint)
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
    fewshot_examples, fewshot_items = build_bestseller_fewshot_examples(outline_sources)
    fewshot_sources = [
        str(item.get("source", "") or "")
        for item in fewshot_items
        if str(item.get("source", "") or "").strip()
    ]
    if fewshot_sources:
        print(f"  【导语 Few-Shot】来源: {', '.join(fewshot_sources)}")
    else:
        print("  【导语 Few-Shot】未命中导语示例")

    # ── 阶段2：章节规划 ──
    print("\n【2/3】构建10章节奏表...")
    plan = plan_chapters(outline, blueprint, model)
    for ch in plan:
        print(f"  第{ch['chapter']}章 [{ch['emotion']}] {ch['plot'][:28]}")

    # ── 阶段3：逐章写作 ──
    chapters_text: list = []
    chapter_refs: list = []
    prev_summary:  dict = {}
    total_done          = 0

    print(f"\n【3/3】逐章写作...\n")

    for i, ch in enumerate(plan):
        num    = ch["chapter"]
        budget = calc_budget(i, total_done, N_CH - i)
        print(f"【第{num}章】{ch['plot'][:28]}")

        # 场景卡
        print(f"  场景卡...", end=" ", flush=True)
        try:
            sc = build_scene_card(
                outline, blueprint, ch, prev_summary, model,
                fewshot_examples=fewshot_examples,
                extra_requirement=extra_requirement,
                humanized=humanized,
            )
            print("完成")
        except Exception as e:
            sc = {"opening": ch["plot"][:20], "beats": [], "chapter_end_hook": ch.get("hook", "")}
            print(f"兜底({e})")

        # 正文生成
        print(f"  写作({budget}字)...", end=" ", flush=True)
        try:
            raw = generate_chapter(outline, blueprint, ch, sc, prev_summary,
                                   budget, model,
                                   outline_sources=outline_sources,
                                   is_ch4=(num == 4),
                                   fewshot_examples=fewshot_examples,
                                   extra_requirement=extra_requirement,
                                   humanized=humanized)
            chapter_refs.append(_chapter_reference_payload(ch, sc, _LAST_RAG_TRACE))
        except Exception as e:
            print(f"\n  【错误】{e}")
            raw = f"（第{num}章生成失败）"
            chapter_refs.append(_chapter_reference_payload(ch, sc, {}))

        # 超字裁剪
        if count_chars(raw) > int(budget * 1.35):
            raw = hard_trim(raw, int(budget * 1.35))

        # 去标题 + 标点/语境格式 + 排版
        if cfgv("preprocess_rules.clean_text_whitespace", True):
            raw = FMT.clean_text_whitespace(raw) if FMT else clean_text_whitespace(raw)
        if cfgv("preprocess_rules.remove_ch_heading", True):
            raw = FMT.remove_ch_heading(raw) if FMT else remove_ch_heading(raw)
        raw = _remove_placeholder_fragments(raw)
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
                polished = _remove_placeholder_fragments(polished)
                polished = FMT.postprocess_text(polished, cfgv) if FMT else postprocess_text(polished)
                delta_ratio = abs(count_chars(polished) - count_chars(raw)) / max(count_chars(raw), 1)
                if delta_ratio <= 0.25:
                    raw = polished
                    print("完成", end=" ", flush=True)
                else:
                    light = polish_light(raw, model)
                    if cfgv("preprocess_rules.clean_text_whitespace", True):
                        light = FMT.clean_text_whitespace(light) if FMT else clean_text_whitespace(light)
                    if cfgv("preprocess_rules.remove_ch_heading", True):
                        light = FMT.remove_ch_heading(light) if FMT else remove_ch_heading(light)
                    light = _remove_placeholder_fragments(light)
                    light = FMT.postprocess_text(light, cfgv) if FMT else postprocess_text(light)
                    light_delta = abs(count_chars(light) - count_chars(raw)) / max(count_chars(raw), 1)
                    if light and light_delta <= 0.25:
                        raw = light
                        print("轻量完成", end=" ", flush=True)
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
                prev_summary = gen_summary(raw, model)
                print(f"✓  钩={prev_summary.get('hook','')[:20]}")
            except Exception as e:
                # 降级：直接从文本末尾取
                sents = re.split(r"(?<=[。！？])", raw.strip())
                sents = [s for s in sents if s.strip()]
                prev_summary = {
                    "what": "",
                    "who_won": "",
                    "revealed_info": "",
                    "char_state": "",
                    "open_threads": [],
                    "hook": "",
                    "last_lines": "".join(sents[-2:]) if len(sents) >= 2 else raw[-100:],
                }
                print(f"降级({e})")

        # 断点保存
        cp = save_ckpt(title, chapters_text)
        print(f"  断点: {cp}")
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
    sep    = "\n\n" + "─" * 20 + "\n\n"
    blocks = [f"第{i+1}章\n\n{chapters_text[i]}" for i in range(len(chapters_text))]
    novel  = f"{title}\n\n" + sep.join(blocks)

    final      = sum(count_chars(t) for t in chapters_text)
    ts         = datetime.now().strftime("%Y%m%d_%H%M%S")
    base       = input_filename or re.sub(r'[\\/:" *?<>|]', "_", title).strip("_") or "novel"
    blueprint_path = ""
    if save_blueprint:
        blueprint_path = save_blueprint_bundle(title, base, ts, blueprint, plan)
    result_dir = OUT_DIR / "result"
    result_dir.mkdir(parents=True, exist_ok=True)
    out = result_dir / f"{base}_{ts}.txt"
    out.write_text(novel, encoding="utf-8")
    ref_json, ref_md = save_reference_files(
        title=title,
        model=model,
        base_name=base,
        ts=ts,
        outline_sources=outline_sources,
        chapter_refs=chapter_refs,
        fewshot_sources=fewshot_sources,
        fewshot_examples=fewshot_items,
    )

    ok = W_MIN <= final <= W_MAX
    print(f"\n{'='*55}")
    print(f"{'【完成】' if ok else '【完成，字数略偏】'}")
    if blueprint_path:
        print(f"【蓝图】{blueprint_path}")
    print(f"【输出】{out}")
    print(f"【参考JSON】{ref_json}")
    print(f"【参考Markdown】{ref_md}")
    print(f"【字数】{final}字（目标{W_MIN}~{W_MAX}）")
    print(f"{'='*55}\n")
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
        if c("outlines_dir") else INPUT_DIR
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
    if len(MODELS) <= 1:
        model = MODELS[0] if MODELS else DEF_MOD
        print(f"\n【模型】固定使用：{labels.get(model, model)}")
        return model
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
    model = DEF_MOD
    print(f"\n【模型】固定使用：{(c('model_display_labels', {}) or {}).get(model, model)}")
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
    parser.add_argument("--target",       type=int, default=W_TARGET)
    parser.add_argument("--no-polish",    action="store_true")
    parser.add_argument("--config", "-c", default="",             help="配置文件路径")
    parser.add_argument("--format-config", default="",             help="格式控制配置路径")
    parser.add_argument("--outline-dir",  default="",             help="梗概目录路径")
    parser.add_argument("--humanized",    action="store_true",    help="强化生活气与人味要求")
    parser.add_argument("--extra-requirement", default="",        help="追加本次写作要求")
    parser.add_argument("--save-blueprint", action="store_true",  help="额外导出本次蓝图与10章规划")
    args = parser.parse_args()
    args.model = DEF_MOD

    if args.config and os.path.isfile(args.config):
        CFG_PATH = Path(args.config)
        C = _load(CFG_PATH)
        _refresh_runtime_paths()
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
        extra_requirement=args.extra_requirement,
        humanized=args.humanized,
        save_blueprint=args.save_blueprint,
    )

if __name__ == "__main__":
    main()
