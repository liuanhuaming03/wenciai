#!/usr/bin/env python3
"""
番茄热榜短篇小说生成器

功能：
  - 根据梗概生成10章短篇小说（8k-12k字）
  - 番茄热榜风格：对话密、节奏快、第一人称、强钩子
  - 第4章内置付费卡点提示词
  - 章节间内容连贯（摘要接续）
  - 取消AI词库替换（保留原词输出）
  - 单模型接口：火山引擎 ARK
  - 中文小说排版：顶格/缩进可配置，段间格式可配置
  - 爆款格式后处理：短句切分、噪音行清理、对话段落化
  - 兼容当前梗概库与 scene 片段库，
    检索时优先按梗概结构、legacy 语义标签和章节拍点重排

依赖：
  novel_config.json   — 提示词和参数
  model_api_keys.json     — API密钥
"""

import argparse, json, os, re, sys, time
from datetime import datetime
from pathlib import Path
from functools import lru_cache

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))
RAG_DIR = PROJECT_ROOT / "generators" / "rag"
if str(RAG_DIR) not in sys.path:
    sys.path.append(str(RAG_DIR))

from generators.outline_schema import (
    build_outline_book_retrieval_text,
    chapter_card_map,
    parse_outline_book,
    split_outline_sections,
)
from generators.core.config_loader import (
    get_nested,
    load_json_config,
    project_path_from_config,
    prompt_block as read_prompt_block,
)
from generators.core.config_paths import resolve_config_path
from generators.core.budgeting import (
    calc_budget as core_calc_budget,
    global_pad as core_global_pad,
    global_trim as core_global_trim,
)
from generators.core.json_utils import parse_json_block
from generators.core.llm_client import build_volc_model_cfg, call_responses_api
from generators.core.text_utils import count_chars, hard_trim
from generators.io.input_reader import (
    browse_outlines as io_browse_outlines,
    get_input as io_get_input,
    read_file as io_read_file,
)
from generators.io.output_writer import (
    save_blueprint_bundle as io_save_blueprint_bundle,
    save_ckpt as io_save_ckpt,
    save_reference_files as io_save_reference_files,
)
from generators.io.trace_writer import chapter_reference_payload as io_chapter_reference_payload
from generators.planning.blueprint import extract_blueprint as planning_extract_blueprint
from generators.planning.chapter_plan import plan_chapters as planning_plan_chapters
from generators.planning.scene_card import build_scene_card as planning_build_scene_card
from generators.rag.runtime.fewshot_builder import (
    build_bestseller_fewshot_examples as rag_build_bestseller_fewshot_examples,
    build_intro_chunk_index as rag_build_intro_chunk_index_loader,
)
from generators.rag.runtime.retrieval_pipeline import (
    get_rag_bundle_with_trace as rag_get_rag_bundle_with_trace,
    get_top_sources_from_outline as rag_get_top_sources_from_outline,
)
from generators.rag.runtime.reranker import (
    rerank_chunk_candidates as rag_rerank_chunk_candidates,
    target_action_patterns as rag_target_action_patterns,
    target_body_reaction_tags as rag_target_body_reaction_tags,
    target_emotion_tags as rag_target_emotion_tags,
    target_focus_tags as rag_target_focus_tags,
    target_narrative_functions as rag_target_narrative_functions,
    target_pacing_tags as rag_target_pacing_tags,
    target_reader_effect_tags as rag_target_reader_effect_tags,
    target_scene_function_tags as rag_target_scene_function_tags,
    target_story_phase_tags as rag_target_story_phase_tags,
)
from generators.rag.runtime.source_utils import (
    build_source_limits as rag_build_source_limits,
    build_source_prior_map as rag_build_source_prior_map,
    expand_source_names as rag_expand_source_names,
    normalize_source_name as rag_normalize_source_name,
    source_aliases as rag_source_aliases,
    source_names as rag_source_names,
)
from vector_store import create_vector_store

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# ═══════════════════════════════════════════
#  路径
# ═══════════════════════════════════════════
ROOT       = Path(__file__).resolve().parent
CFG_PATH   = resolve_config_path("novel_config")
FORMAT_CFG_PATH = resolve_config_path("format_control")
FORMAT_LIB_PATH = ROOT / "format_control.py"
KEYS_PATH  = resolve_config_path("model_api_keys")
OUT_DIR    = ROOT.parent / "outputs" / "generated_novels"
BLUEPRINT_DIR = ROOT.parent / "outputs" / "chapter_blueprints"
INPUT_DIR  = ROOT.parent / "data" / "input"
OL_DIR     = ROOT.parent / "data" / "outline"
BESTSELLER_DIR = ROOT.parent / "data" / "bestseller"


# ═══════════════════════════════════════════
#  配置加载
# ═══════════════════════════════════════════
C  = load_json_config(CFG_PATH)          # 主配置
FC = load_json_config(FORMAT_CFG_PATH)   # 格式控制配置
KC = load_json_config(KEYS_PATH)         # 模型密钥

def c(key: str, default=None):
    return get_nested(C, key, default)

def f(key: str, default=None):
    v = get_nested(FC, key, None)
    return default if v is None else v

def cfgv(key: str, default=None):
    """格式相关读取：优先格式配置，其次主配置。"""
    v = f(key, None)
    if v is not None:
        return v
    return c(key, default)


def _project_path_from_cfg(key: str, default: str) -> Path:
    return project_path_from_config(C, ROOT.parent, key, default)


def _refresh_runtime_paths() -> None:
    global OUT_DIR, BLUEPRINT_DIR, INPUT_DIR, OL_DIR, BESTSELLER_DIR
    OUT_DIR = _project_path_from_cfg("generated_output_dir", "outputs/generated_novels")
    BLUEPRINT_DIR = _project_path_from_cfg("chapter_blueprint_output_dir", "outputs/chapter_blueprints")
    INPUT_DIR = _project_path_from_cfg("input_dir", "data/input")
    OL_DIR = _project_path_from_cfg("outline_dir", "data/outline")
    BESTSELLER_DIR = _project_path_from_cfg("bestseller_dir", "data/bestseller")


def prompt_block(key: str, default: str = "") -> str:
    return read_prompt_block(C, key, default)

def _load_formatter():
    if not FORMAT_LIB_PATH.exists():
        return None
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("format_control", FORMAT_LIB_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        print(f"【警告】格式控制脚本加载失败: {e}")
        return None

FMT = _load_formatter()
clean_text_whitespace = FMT.clean_text_whitespace if FMT is not None else (lambda t: t)
remove_ch_heading = FMT.remove_ch_heading if FMT is not None else (lambda t: t)
postprocess_text = FMT.postprocess_text if FMT is not None else (lambda t, cfgv: t)
_refresh_runtime_paths()

# 字数参数
W_MIN    = c("word_count.total_min",    8000)
W_TARGET = c("word_count.total_target", 9000)
W_MAX    = c("word_count.total_max",    12000)
N_CH     = c("word_count.total_chapters", 10)

# 模型列表
MODELS   = c("llm_settings.supported_models", ["deepseek"])
DEF_MOD  = c("llm_settings.default_model", "deepseek")
TEMPS    = c("llm_settings.temperatures", {})
RAG_CFG  = c("rag_settings", {}) or {}
OUTLINE_RAG = c("outline_rag", {}) or {}
_lsc = (get_nested(C, "text_quality_control", {}) or {}).get("low_signal_control") or {}
LOW_SIGNAL_EXTRA_TASK = str(_lsc.get("polish_extra_task", "") or "").strip()

BESTSELLER_FEWSHOT_MAX_SOURCES = 3
BESTSELLER_FEWSHOT_MAX_CHARS = 900
BESTSELLER_FEWSHOT_PER_EXAMPLE = 320


# ═══════════════════════════════════════════
#  模型配置
# ═══════════════════════════════════════════
MODEL_CFG = build_volc_model_cfg(KC)


# ═══════════════════════════════════════════
#  LLM调用
# ═══════════════════════════════════════════
def llm(system: str, user: str, model: str = DEF_MOD,
        max_tokens: int = 1600, temperature: float = 0.85) -> str:
    return call_responses_api(
        model_config=MODEL_CFG,
        model_name=model,
        default_model=DEF_MOD,
        retry_times=c("llm_settings.retry_times", 3),
        retry_sleep=c("llm_settings.retry_sleep", 2),
        system=system,
        user=user,
        max_tokens=max_tokens,
        temperature=temperature,
    )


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
def _get_rag_collection_cached(db_dir: str, collection_name: str, embed_model: str):
    return create_vector_store(
        db_dir=Path(db_dir),
        collection_name=collection_name,
        model_name=embed_model,
        local_files_only=True,
        reset=False,
        url=str(os.getenv("QDRANT_URL", "") or RAG_CFG.get("url", "") or "").strip(),
        api_key=str(os.getenv("QDRANT_API_KEY", "") or RAG_CFG.get("api_key", "") or "").strip(),
    )


def _get_rag_collection():
    if not _rag_enabled():
        return None
    qdrant_url = str(os.getenv("QDRANT_URL", "") or RAG_CFG.get("url", "") or "").strip()
    # 支持相对路径（相对于项目根目录）和绝对路径
    db_dir = Path(RAG_CFG.get("db_dir", ""))
    if not db_dir.is_absolute():
        db_dir = _resolve_project_path(str(db_dir))
    if not qdrant_url and not db_dir.exists():
        print(f"【RAG】数据库路径不存在：{db_dir}")
        return None
    try:
        _embed_model = os.getenv(
            "RAG_EMBED_MODEL",
            str(RAG_CFG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        )
        name = str(RAG_CFG.get("collection_name", "tomato_novels") or "tomato_novels")
        return _get_rag_collection_cached(str(db_dir), name, _embed_model)
    except Exception as e:
        print(f"【RAG】向量库初始化失败：{e}")
        _get_rag_collection_cached.cache_clear()
        return None


@lru_cache(maxsize=1)
def _get_outline_collection_cached(db_dir: str, collection_name: str, embed_model: str):
    return create_vector_store(
        db_dir=Path(db_dir),
        collection_name=collection_name,
        model_name=embed_model,
        local_files_only=True,
        reset=False,
        url=str(os.getenv("QDRANT_URL", "") or OUTLINE_RAG.get("url", "") or "").strip(),
        api_key=str(os.getenv("QDRANT_API_KEY", "") or OUTLINE_RAG.get("api_key", "") or "").strip(),
    )


def _get_outline_collection():
    if not _outline_rag_enabled():
        return None
    qdrant_url = str(os.getenv("QDRANT_URL", "") or OUTLINE_RAG.get("url", "") or "").strip()
    db_dir = Path(OUTLINE_RAG.get("db_dir", "")).expanduser()
    if not db_dir.is_absolute():
        db_dir = _resolve_project_path(str(db_dir))
    if not qdrant_url and not db_dir.exists():
        print(f"【梗概RAG】数据库路径不存在：{db_dir}")
        return None
    try:
        _embed_model = os.getenv(
            "RAG_EMBED_MODEL",
            str(OUTLINE_RAG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        )
        name = str(OUTLINE_RAG.get("collection_name", "splitter_outlines") or "splitter_outlines")
        return _get_outline_collection_cached(str(db_dir), name, _embed_model)
    except Exception as e:
        print(f"【梗概RAG】向量库初始化失败：{e}")
        _get_outline_collection_cached.cache_clear()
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

def get_top_sources_from_outline(outline: str, blueprint: dict) -> list:
    return rag_get_top_sources_from_outline(
        outline,
        blueprint,
        outline_rag_cfg=OUTLINE_RAG,
        outline_rag_enabled=_outline_rag_enabled,
        get_outline_collection=_get_outline_collection,
        outline_query_section_keys=_outline_query_section_keys,
        parse_outline_book=parse_outline_book,
        build_outline_book_retrieval_text=build_outline_book_retrieval_text,
    )

def _normalize_source_name(source: str) -> str:
    return rag_normalize_source_name(source)


def _source_aliases(source: str) -> list:
    return rag_source_aliases(source)


def _expand_source_names(sources: list) -> list:
    return rag_expand_source_names(sources)


def _source_names(source_hits: list) -> list:
    return rag_source_names(source_hits)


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


_load_intro_chunk_index = rag_build_intro_chunk_index_loader(_get_rag_collection)


def build_bestseller_fewshot_examples(source_hits: list, max_sources: int = BESTSELLER_FEWSHOT_MAX_SOURCES) -> tuple[str, list[dict]]:
    return rag_build_bestseller_fewshot_examples(
        source_hits,
        get_intro_chunk_index=_load_intro_chunk_index,
        max_sources=max_sources,
        max_chars=BESTSELLER_FEWSHOT_MAX_CHARS,
        per_example_chars=BESTSELLER_FEWSHOT_PER_EXAMPLE,
    )


def build_framework_guidance(extra_requirement: str = "", humanized: bool = False) -> str:
    parts = [prompt_block("framework_base_prompt")]
    if extra_requirement.strip():
        parts.append(f"【额外要求】\n{extra_requirement.strip()}")
    if humanized:
        parts.append(prompt_block("human_flavor_prompt"))
    return "\n\n".join(part for part in parts if part.strip())


def _build_source_limits(source_hits: list, base_limit: int) -> dict:
    return rag_build_source_limits(source_hits, base_limit)


def _build_source_prior_map(source_hits: list) -> dict:
    return rag_build_source_prior_map(source_hits)

def _extract_rag_constraints(text: str) -> str:
    if not text:
        return "（无）"
    metrics_cfg = c("rag_settings.style_profile_metrics", {}) or {}
    sample_max = int(metrics_cfg.get("constraint_sample_chars", RAG_CFG.get("constraint_sample_chars", 1200)) or 1200)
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
    short_max = int(metrics_cfg.get("short_sentence_max_chars", 8) or 8)
    short_ratio = int(sum(1 for x in sent_lens if x < short_max) * 100 / max(len(sent_lens), 1))

    # 4) 感叹+反问密度
    rhetorical_words = _split_tag_text(metrics_cfg.get("rhetorical_words", []))
    exclaim_q = sum(t.count(mark) for mark in _split_tag_text(metrics_cfg.get("exclamation_question_marks", [])))
    rhetoric_hit = sum(t.count(w) for w in rhetorical_words)
    exq_density = int((exclaim_q + rhetoric_hit) * 100 / max(len(sents), 1))

    # 5) 口语字密度
    oral_particles = _split_tag_text(metrics_cfg.get("oral_particles", []))
    oral_cnt = sum(t.count(w) for w in oral_particles)
    oral_density = round(oral_cnt * 100 / max(len(t), 1), 2)

    # 6) 动作字密度
    action_verbs = _split_tag_text(metrics_cfg.get("action_verbs", []))
    action_cnt = sum(t.count(v) for v in action_verbs)
    action_density = round(action_cnt * 100 / max(len(t), 1), 2)

    # 7) 段首词型分布（人称/动词起首）
    pronouns = set(str(metrics_cfg.get("paragraph_start_pronouns", "") or ""))
    verb_heads = set(str(metrics_cfg.get("paragraph_start_verb_heads", "") or ""))
    pv_head = 0
    for p in paras:
        c0 = p[0]
        if c0 in pronouns or c0 in verb_heads:
            pv_head += 1
    para_start_ratio = int(pv_head * 100 / max(len(paras), 1))

    # 8) 连续短段数（连续>=3个单句段）
    short_para_sentence_max = int(metrics_cfg.get("short_paragraph_sentence_max", 2) or 2)
    short_para_char_max = int(metrics_cfg.get("short_paragraph_max_chars", 40) or 40)
    short_para_streak_min = int(metrics_cfg.get("short_paragraph_streak_min", 3) or 3)
    short_para_flags = [
        len(re.split(r"[。！？!?]", p)) <= short_para_sentence_max and len(p) <= short_para_char_max
        for p in paras
    ]
    streak = 0
    runs_ge3 = 0
    for flag in short_para_flags:
        if flag:
            streak += 1
        else:
            if streak >= short_para_streak_min:
                runs_ge3 += 1
            streak = 0
    if streak >= short_para_streak_min:
        runs_ge3 += 1

    # 9) 叠词频率
    redup_cnt = len(re.findall(r"([\u4e00-\u9fff])\1", t))
    redup_density = round(redup_cnt * 100 / max(len(t), 1), 2)

    # 10) 对话均长 + 对话占比（沿用）
    dialogue_markers = _split_tag_text(metrics_cfg.get("dialogue_markers", []))
    dialog_sents = [s for s in sents if any(marker in s for marker in dialogue_markers)]
    dialog_ratio = int(len(dialog_sents) * 100 / max(len(sents), 1))
    dialog_avg_len = int(sum(len(s) for s in dialog_sents) / max(len(dialog_sents), 1)) if dialog_sents else 0

    # 11) 身体感受/直接心理比值
    direct_psy = _split_tag_text(metrics_cfg.get("direct_psy_words", []))
    body_feel = _split_tag_text(metrics_cfg.get("body_feel_words", []))
    direct_cnt = sum(t.count(w) for w in direct_psy)
    body_cnt = sum(t.count(w) for w in body_feel)
    body_ratio = round(body_cnt / max(direct_cnt, 1), 2)

    # 12) 否定强化密度
    negation_strong = _split_tag_text(metrics_cfg.get("negation_strong_words", []))
    neg_cnt = sum(t.count(w) for w in negation_strong)
    neg_density = round(neg_cnt * 1000 / max(len(t), 1), 2)

    # 13) 纯动作行比例
    action_units = [p.strip() for p in re.split(r"[\n。！？!?]+", t) if p.strip()]
    pure_action_verbs = set(str(metrics_cfg.get("pure_action_verbs", "") or ""))
    info_words = _split_tag_text(metrics_cfg.get("pure_action_info_words", []))
    emo_words = _split_tag_text(metrics_cfg.get("pure_action_emotion_words", []))
    pure_dialogue_markers = _split_tag_text(metrics_cfg.get("pure_action_dialogue_markers", []))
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
        if any(w in unit for w in pure_dialogue_markers):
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
    top_verbs = "/".join([v for _, v in freq[:5]]) if freq else str(metrics_cfg.get("top_action_verbs_fallback", "") or "")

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


def _trim_to_sentence_boundary(text: str, max_chars: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= max_chars:
        return s
    cut_area = s[:max_chars]
    best = -1
    for idx, ch in enumerate(cut_area):
        if ch in "。！？；…!?":
            best = idx + 1
            while best < len(cut_area) and cut_area[best] in "”’」』】）》〕）)]":
                best += 1
    if best >= max(24, int(max_chars * 0.45)):
        return cut_area[:best].strip()
    return cut_area.rstrip("，,、：:；;").strip() + "。"


def _candidate_anchor_text(doc: str, meta: dict) -> str:
    parts = [
        str((meta or {}).get("scene_summary", "") or ""),
        str((meta or {}).get("chunk_summary", "") or ""),
        str((meta or {}).get("chapter_function", "") or ""),
        str((meta or {}).get("narrative_function", "") or ""),
        str((meta or {}).get("action_density", "") or ""),
        str((meta or {}).get("body_reaction_tags_text", "") or ""),
        str((meta or {}).get("action_pattern_tag", "") or ""),
        str((meta or {}).get("action_view_text", "") or ""),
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


def _style_snippet_quality_cfg() -> dict:
    cfg = c("rag_settings.style_snippet_quality", {}) or {}
    return cfg if isinstance(cfg, dict) else {}


def _dialogue_snippet_quality(text: str) -> bool:
    t = str(text or "").strip()
    cfg = _style_snippet_quality_cfg()
    if len(t) < int(cfg.get("min_snippet_chars", 6) or 6):
        return False
    quote_pairs = min(t.count("“"), t.count("”")) + t.count('"') // 2
    if quote_pairs >= 1:
        return True
    markers = _split_tag_text(cfg.get("dialogue_markers", []))
    required = _split_tag_text(cfg.get("dialogue_required_markers", []))
    return any(marker in t for marker in markers) and any(p in t for p in required)


def _action_snippet_quality(text: str, meta: dict) -> bool:
    t = str(text or "").strip()
    cfg = _style_snippet_quality_cfg()
    if len(t) < int(cfg.get("min_snippet_chars", 6) or 6):
        return False
    rejected_candidates = set(_split_tag_text(cfg.get("rejected_action_candidate_values", [])))
    if str((meta or {}).get("action_candidate", "")).lower() in rejected_candidates:
        return False
    strength = str((meta or {}).get("action_strength_bucket", "") or "")
    allowed_strength = set(_split_tag_text(cfg.get("allowed_action_strength_buckets", [])))
    if strength and allowed_strength and strength not in allowed_strength:
        return False
    concrete_verbs = _split_tag_text(cfg.get("concrete_action_verbs", []))
    verb_hits = sum(t.count(verb) for verb in concrete_verbs)
    body_tags = str((meta or {}).get("body_reaction_tags_text", "") or "").strip()
    pattern = str((meta or {}).get("action_pattern_tag", "") or "").strip()
    has_concrete_signal = verb_hits >= 1 or bool(body_tags) or bool(pattern)
    if not has_concrete_signal:
        return False
    abstract_noise = _split_tag_text(cfg.get("abstract_action_noise", []))
    min_hits = int(cfg.get("abstract_noise_min_verb_hits", 2) or 2)
    if any(word in t for word in abstract_noise) and verb_hits < min_hits and not body_tags:
        return False
    return True


def _style_route_candidate_ok(label: str, doc: str, meta: dict) -> bool:
    route_types = _style_snippet_quality_cfg().get("route_snippet_types", {}) or {}
    expected = route_types.get(label) if isinstance(route_types, dict) else None
    if not expected:
        return True
    meta = meta or {}
    if str(meta.get("record_type", "") or "") != "style_snippet":
        return False
    if str(meta.get("chunk_level", "") or "") != "snippet":
        return False
    if str(meta.get("snippet_type", "") or "") != expected:
        return False
    text = str(doc or "").strip()
    if expected == "dialogue":
        return _dialogue_snippet_quality(text)
    if expected == "action":
        action_text = str(meta.get("action_view_text", "") or text)
        return _action_snippet_quality(action_text, meta)
    return True

def _split_tag_text(value) -> list[str]:
    parts = []
    for item in (value if isinstance(value, list) else [value]):
        for part in re.split(r"[|｜,，、/；;\s]+", str(item or "")):
            part = part.strip()
            if part and part not in parts:
                parts.append(part)
    return parts

split_tag_text = _split_tag_text

def _target_emotion_tags(ch: dict, label: str) -> list[str]:
    return rag_target_emotion_tags(ch, label, get_config=c)


def _target_reader_effect_tags(label: str, is_ch4: bool) -> list[str]:
    return rag_target_reader_effect_tags(label, is_ch4, get_config=c)


def _target_pacing_tags(label: str, is_ch4: bool) -> list[str]:
    return rag_target_pacing_tags(label, is_ch4, get_config=c)


def _target_story_phase_tags(label: str, ch: dict, is_ch4: bool) -> list[str]:
    return rag_target_story_phase_tags(label, ch, is_ch4, get_config=c)


def _target_scene_function_tags(label: str) -> list[str]:
    return rag_target_scene_function_tags(label, get_config=c)


def _target_narrative_functions(label: str) -> list[str]:
    return rag_target_narrative_functions(label, get_config=c)


def _target_focus_tags(label: str) -> set[str]:
    return rag_target_focus_tags(label, get_config=c)


def _target_body_reaction_tags(ch: dict, scene_card: dict | None, label: str) -> list[str]:
    return rag_target_body_reaction_tags(ch, scene_card, label, get_config=c)


def _target_action_patterns(ch: dict, scene_card: dict | None, label: str) -> list[str]:
    return rag_target_action_patterns(ch, scene_card, label, get_config=c)


def _rerank_chunk_candidates(
    label: str,
    rerank_text: str,
    candidates: list[tuple],
    target_story_phases: list[str] | None = None,
    target_scene_functions: list[str] | None = None,
    target_emotion_tags: list[str] | None = None,
    target_reader_effect_tags: list[str] | None = None,
    target_pacing_tags: list[str] | None = None,
    target_body_reaction_tags: list[str] | None = None,
    target_action_patterns: list[str] | None = None,
    source_priors: dict | None = None,
) -> list[tuple]:
    return rag_rerank_chunk_candidates(
        label,
        rerank_text,
        candidates,
        get_config=c,
        style_route_candidate_ok=_style_route_candidate_ok,
        ngram_overlap_score=_ngram_overlap_score,
        candidate_anchor_text=_candidate_anchor_text,
        normalize_source_name=_normalize_source_name,
        target_story_phases=target_story_phases,
        target_scene_functions=target_scene_functions,
        target_emotion_tags=target_emotion_tags,
        target_reader_effect_tags=target_reader_effect_tags,
        target_pacing_tags=target_pacing_tags,
        target_body_reaction_tags=target_body_reaction_tags,
        target_action_patterns=target_action_patterns,
        source_priors=source_priors,
    )


_LAST_RAG_TRACE = {}


def get_rag_bundle(outline: str, blueprint: dict, ch: dict,
                   scene_card: dict, prev_summary: dict,
                   sources: list = None,
                   is_ch4: bool = False) -> str:
    global _LAST_RAG_TRACE
    ctx, trace = rag_get_rag_bundle_with_trace(
        outline,
        blueprint,
        ch,
        scene_card,
        prev_summary,
        sources=sources,
        is_ch4=is_ch4,
        rag_cfg=RAG_CFG,
        rag_enabled=_rag_enabled,
        get_rag_collection=_get_rag_collection,
        source_names=_source_names,
        build_source_limits=_build_source_limits,
        build_source_prior_map=_build_source_prior_map,
        normalize_source_name=_normalize_source_name,
        load_sentence_templates=_load_sentence_templates,
        target_emotion_tags=rag_target_emotion_tags,
        target_reader_effect_tags=rag_target_reader_effect_tags,
        target_pacing_tags=rag_target_pacing_tags,
        target_body_reaction_tags=rag_target_body_reaction_tags,
        target_action_patterns=rag_target_action_patterns,
        target_story_phase_tags=rag_target_story_phase_tags,
        target_scene_function_tags=rag_target_scene_function_tags,
        rerank_chunk_candidates=_rerank_chunk_candidates,
        style_route_candidate_ok=_style_route_candidate_ok,
        trim_to_sentence_boundary=_trim_to_sentence_boundary,
        get_config=c,
    )
    _LAST_RAG_TRACE = trace or {}
    # 保存 trace 到磁盘供 HTML 可视化
    try:
        import json as _json, time as _time
        _trace_dir = Path(__file__).resolve().parents[1] / "outputs" / "rag_traces"
        _trace_dir.mkdir(parents=True, exist_ok=True)
        _ts = _time.strftime("%Y%m%d_%H%M%S")
        _ch = ch.get("chapter", ch.get("chapter_no", "unknown")) if isinstance(ch, dict) else "unknown"
        _trace_path = _trace_dir / f"trace_ch{_ch}_{_ts}.json"
        _serializable = _json.loads(_json.dumps(_LAST_RAG_TRACE, default=str, ensure_ascii=False))
        _trace_path.write_text(_json.dumps(_serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return ctx


def _update_last_rag_trace(extra: dict, ch: dict = None) -> None:
    """由 generation_pipeline 调用来追加 few-shot / prompt 等额外信息，并覆写 trace 文件"""
    global _LAST_RAG_TRACE
    if isinstance(_LAST_RAG_TRACE, dict) and isinstance(extra, dict):
        _LAST_RAG_TRACE.update(extra)
    # 覆写已存在的 trace 文件，补入 fewshot/prompt 等额外字段
    try:
        import json as _json
        _trace_dir = Path(__file__).resolve().parents[1] / "outputs" / "rag_traces"
        if _trace_dir.is_dir():
            _files = [str(_trace_dir / f) for f in os.listdir(str(_trace_dir)) if f.startswith("trace_ch") and f.endswith(".json")]
            if _files:
                _latest = max(_files, key=os.path.getmtime)
                _serializable = _json.loads(_json.dumps(_LAST_RAG_TRACE, default=str, ensure_ascii=False))
                Path(_latest).write_text(_json.dumps(_serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


# ═══════════════════════════════════════════
#  JSON解析（含裸引号修复）
# ═══════════════════════════════════════════
def parse_json(raw: str, default):
    return parse_json_block(raw, default)


def fix_json_llm(raw: str, schema: str, model: str, expect: str = "object") -> str:
    t = "JSON object" if expect == "object" else "JSON array"
    try:
        return llm("You are a JSON fixer. Output only valid JSON.",
                   f"Fix into a valid {t}. No markdown.\nSchema: {schema}\nContent: {raw}",
                   model=model, max_tokens=1800,
                   temperature=TEMPS.get("json_repair", 0.1))
    except Exception:
        return raw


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


def get_input(source: str, outline_dir: Path = None, default_model: str | None = None):
    return io_get_input(
        source,
        outline_dir,
        default_model=default_model or DEF_MOD,
        model_display_labels=c("model_display_labels", {}) or {},
        input_dir=INPUT_DIR,
        get_config=c,
    )


# ═══════════════════════════════════════════
#  入口
# ═══════════════════════════════════════════
def main():
    global W_TARGET, CFG_PATH, FORMAT_CFG_PATH, C, FC, KC, MODEL_CFG

    parser = argparse.ArgumentParser(description="番茄热榜短篇小说生成器")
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
        C = load_json_config(CFG_PATH)
        _refresh_runtime_paths()
        MODEL_CFG = build_volc_model_cfg(KC)
        print(f"【配置】{CFG_PATH}")

    if args.format_config and os.path.isfile(args.format_config):
        FORMAT_CFG_PATH = Path(args.format_config)
        FC = load_json_config(FORMAT_CFG_PATH)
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

    from generators.generation_pipeline import generate_novel as pipeline_generate_novel
    pipeline_generate_novel(
        outline=content, title=title, model=args.model,
        input_filename=input_filename,
        enable_polish=not args.no_polish,
        extra_requirement=args.extra_requirement,
        humanized=args.humanized,
        save_blueprint=args.save_blueprint,
    )

if __name__ == "__main__":
    main()
