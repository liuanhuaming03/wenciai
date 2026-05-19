#!/usr/bin/env python3
"""
LLM-assisted scene retrival labeler.
为 scene chunk 生成：
1. scene_summary
2. 三层检索标签
3. 章节拍点对齐结果
4. 置信度与证据
outline_tag 继续由规则生成，不交给 LLM。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

from generators.core.config_paths import resolve_config_path

CONFIG_DIR = PROJECT_ROOT / "config"
MODEL_KEYS_PATH = resolve_config_path("model_api_keys")
SCHEMA_PATH = resolve_config_path("chunk_label_schema")
PROMPT_PATH = resolve_config_path("chunk_label_prompt")
RAG_BUILD_CONFIG_PATH = resolve_config_path("rag_chunk_build")
if not SCHEMA_PATH.exists():
    raise FileNotFoundError(f"缺少 chunk 标注 schema：{SCHEMA_PATH}")
if not PROMPT_PATH.exists():
    raise FileNotFoundError(f"缺少 chunk 标注 prompt：{PROMPT_PATH}")
CACHE_DIR = PROJECT_ROOT / "outputs" / "chunk_label_cache"
LABELER_CONFIG_PATH = resolve_config_path("chunk_labeler")

OUTLINE_SECTION_RE = re.compile(r"^【([一二三四五六七八九十\d]+)、([^】]+)】\s*$")
CHAPTER_HEADER_RE = re.compile(r"^第([一二三四五六七八九十\d]+)章[:：]?\s*$")
PLOT_LINE_RE = re.compile(r"^-+\s*剧情[:：]\s*(.+)$")
_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _normalize_chapter_label(raw: str) -> int:
    text = str(raw or "").strip()
    if text.isdigit():
        return int(text)
    if text in _CN_NUM:
        return _CN_NUM[text]
    if len(text) == 2 and text[0] == "十" and text[1] in _CN_NUM:
        return 10 + _CN_NUM[text[1]]
    if len(text) == 2 and text[1] == "十" and text[0] in _CN_NUM:
        return _CN_NUM[text[0]] * 10
    if len(text) == 3 and text[1] == "十" and text[0] in _CN_NUM and text[2] in _CN_NUM:
        return _CN_NUM[text[0]] * 10 + _CN_NUM[text[2]]
    return 0


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


MODEL_CFG = _load_json(MODEL_KEYS_PATH)
LABELER_CFG = _load_json(LABELER_CONFIG_PATH)
RAG_BUILD_CFG = _load_json(RAG_BUILD_CONFIG_PATH)
RAG_INPUT_CFG = RAG_BUILD_CFG.get("input", {}) if isinstance(RAG_BUILD_CFG, dict) else {}
OUTLINE_DIR = Path(
    os.getenv(
        "CHUNK_OUTLINE_DIR",
        str(PROJECT_ROOT / str(RAG_INPUT_CFG.get("outline_dir", "data/corpus/outline") or "data/corpus/outline")),
    )
).expanduser()
RUNTIME_CFG = LABELER_CFG.get("runtime", {}) if isinstance(LABELER_CFG, dict) else {}
OUTLINE_MAPPING_CFG = LABELER_CFG.get("outline_mapping", {}) if isinstance(LABELER_CFG, dict) else {}
TAG_SETS_CFG = LABELER_CFG.get("tag_sets", {}) if isinstance(LABELER_CFG, dict) else {}
HINT_WORDS_CFG = LABELER_CFG.get("hint_words", {}) if isinstance(LABELER_CFG, dict) else {}
FALLBACK_SCENE_FUNCTION_RULES = LABELER_CFG.get("fallback_scene_function_rules", []) if isinstance(LABELER_CFG, dict) else []
SCHEMA_TEXT = json.dumps(_load_json(SCHEMA_PATH), ensure_ascii=False, indent=2)
PROMPT_TEMPLATE = PROMPT_PATH.read_text(encoding="utf-8").strip() if PROMPT_PATH.exists() else ""
SCHEMA_SIGNATURE = hashlib.sha1((SCHEMA_TEXT + "\n" + PROMPT_TEMPLATE).encode("utf-8")).hexdigest()[:16]
LABEL_BATCH_SIZE = max(1, int(os.getenv("CHUNK_LABEL_BATCH_SIZE", str(RUNTIME_CFG.get("label_batch_size", 8) or 8)) or "8"))
SECTION_TEXT_MAX = max(600, int(os.getenv("CHUNK_LABEL_SECTION_MAX", str(RUNTIME_CFG.get("section_text_max", 1600) or 1600)) or "1600"))
CHAPTER_CONTEXT_MAX = max(400, int(os.getenv("CHUNK_LABEL_CHAPTER_MAX", str(RUNTIME_CFG.get("chapter_context_max", 1000) or 1000)) or "1000"))
PRIMARY_OUTLINE_TAGS = {
    str(key): str(value)
    for key, value in (OUTLINE_MAPPING_CFG.get("primary_outline_tags", {}) or {}).items()
    if str(key).strip() and str(value).strip()
}
VALID_PRIMARY_OUTLINE_TAGS = {
    str(item)
    for item in (OUTLINE_MAPPING_CFG.get("valid_primary_outline_tags", []) or [])
    if str(item).strip()
}
LEGACY_SEMANTIC_MAP = {
    str(key): str(value)
    for key, value in (OUTLINE_MAPPING_CFG.get("legacy_semantic_map", {}) or {}).items()
    if str(key).strip() and str(value).strip()
}
SECTION_OUTLINE_RULE_MAP = {
    str(key): (
        str(value[0]),
        [str(item) for item in (value[1] or []) if str(item).strip()],
    )
    for key, value in (OUTLINE_MAPPING_CFG.get("section_outline_rule_map", {}) or {}).items()
    if isinstance(value, list) and len(value) >= 2
}
STORY_PHASE_TAGS = {
    str(item) for item in (TAG_SETS_CFG.get("story_phase_tags", []) or []) if str(item).strip()
}
SCENE_FUNCTION_TAGS = {
    str(item) for item in (TAG_SETS_CFG.get("scene_function_tags", []) or []) if str(item).strip()
}
SEMANTIC_FOCUS_TAGS = {
    str(item) for item in (TAG_SETS_CFG.get("semantic_focus_tags", []) or []) if str(item).strip()
}
_QUESTION_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("question_hints", []) or []) if str(item).strip())
_LIE_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("lie_hints", []) or []) if str(item).strip())
_EVIDENCE_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("evidence_hints", []) or []) if str(item).strip())
_TRUTH_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("truth_hints", []) or []) if str(item).strip())
_DECISION_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("decision_hints", []) or []) if str(item).strip())
_EXECUTE_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("execute_hints", []) or []) if str(item).strip())
_PUBLIC_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("public_hints", []) or []) if str(item).strip())
_RELATIONSHIP_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("relationship_hints", []) or []) if str(item).strip())
_HOOK_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("hook_hints", []) or []) if str(item).strip())
_PAYOFF_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("payoff_hints", []) or []) if str(item).strip())
_ENDING_HINTS = tuple(str(item) for item in (HINT_WORDS_CFG.get("ending_hints", []) or []) if str(item).strip())
_HINT_GROUPS = {
    "question_hints": _QUESTION_HINTS,
    "lie_hints": _LIE_HINTS,
    "evidence_hints": _EVIDENCE_HINTS,
    "truth_hints": _TRUTH_HINTS,
    "decision_hints": _DECISION_HINTS,
    "execute_hints": _EXECUTE_HINTS,
    "public_hints": _PUBLIC_HINTS,
    "relationship_hints": _RELATIONSHIP_HINTS,
    "hook_hints": _HOOK_HINTS,
    "payoff_hints": _PAYOFF_HINTS,
    "ending_hints": _ENDING_HINTS,
}


def _pick_model_config(model_name: str = "volc") -> dict[str, str]:
    alias = str(model_name or "deepseek").strip().lower() or "deepseek"
    if alias == "volc":
        alias = "deepseek"
    raw = MODEL_CFG.get(alias, {}) if isinstance(MODEL_CFG, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    env_prefix = alias.upper()
    api_key = (
        os.getenv(f"{env_prefix}_API_KEY", "").strip()
        or os.getenv("VOLC_API_KEY", "").strip()
        or os.getenv("ARK_API_KEY", "").strip()
        or str(raw.get("api_key", "")).strip()
    )
    base_url = (
        os.getenv(f"{env_prefix}_BASE_URL", "").strip()
        or os.getenv("VOLC_BASE_URL", "").strip()
        or os.getenv("ARK_BASE_URL", "").strip()
        or str(raw.get("base_url", "")).strip()
    )
    model_id = (
        os.getenv(f"{env_prefix}_MODEL_ID", "").strip()
        or (os.getenv("VOLC_MODEL_ID", "").strip() if alias == "deepseek" else "")
        or (os.getenv("ARK_MODEL_ID", "").strip() if alias == "deepseek" else "")
        or str(raw.get("model_id", "")).strip()
    )
    return {
        "api_key": api_key,
        "base_url": base_url or "https://ark.cn-beijing.volces.com/api/v3",
        "model_id": model_id,
    }


def _llm_call(system_prompt: str, user_prompt: str, model_name: str = "volc", max_tokens: int = 2600, temperature: float = 0.2) -> str:
    conf = _pick_model_config(model_name)
    api_key = conf.get("api_key", "")
    base_url = conf.get("base_url", "")
    model_id = conf.get("model_id", "")
    if not api_key or not base_url or not model_id:
        raise RuntimeError(f"火山引擎 ARK 模型配置不完整：{model_name}")

    is_responses = "volces.com" in base_url
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if is_responses:
        url = base_url.rstrip("/") + "/responses"
        payload: dict[str, Any] = {
            "model": model_id,
            "temperature": temperature,
            "max_output_tokens": int(max_tokens),
            "stream": False,
            "input": [{
                "role": "user",
                "content": [{"type": "input_text", "text": f"{system_prompt}\n\n{user_prompt}"}],
            }],
        }
    else:
        url = base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": model_id,
            "temperature": temperature,
            "max_tokens": int(max_tokens),
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=180)
            response.raise_for_status()
            data = response.json()
            if is_responses:
                return str(data["output"][0]["content"][0]["text"]).strip()
            return str(data["choices"][0]["message"]["content"]).strip()
        except Exception as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(attempt)
    raise RuntimeError(f"LLM 标注请求失败：{last_error}") from last_error


def _parse_json_block(raw_text: str) -> dict:
    text = str(raw_text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start:end + 1]
    try:
        return json.loads(text)
    except Exception:
        pass
    cleaned = text.replace("\u201c", "\"").replace("\u201d", "\"")
    cleaned = cleaned.replace("\uff0c", ",").replace("\uff1a", ":")
    return json.loads(cleaned)


def _stable_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _outline_path_for_source(source_name: str) -> Path:
    stem = Path(source_name).stem
    return OUTLINE_DIR / f"{stem}_拆解结果.txt"


def _parse_outline_context(outline_text: str) -> dict[str, Any]:
    sections: dict[str, str] = {}
    current_label = ""
    current_lines: list[str] = []

    for raw_line in str(outline_text or "").splitlines():
        line = raw_line.rstrip("\n")
        sec_match = OUTLINE_SECTION_RE.match(line.strip())
        if sec_match:
            if current_label:
                sections[current_label] = "\n".join(current_lines).strip()
            current_label = sec_match.group(2).strip()
            current_lines = []
            continue
        if current_label:
            current_lines.append(line)
    if current_label:
        sections[current_label] = "\n".join(current_lines).strip()

    outline_section = sections.get("小说大纲", "")
    chapter_map: dict[str, str] = {}
    current_chapter = ""
    chapter_lines: list[str] = []
    for raw_line in outline_section.splitlines():
        line = raw_line.rstrip()
        ch_match = CHAPTER_HEADER_RE.match(line.strip())
        if ch_match:
            if current_chapter:
                chapter_map[current_chapter] = "\n".join(chapter_lines).strip()
            current_chapter = str(_normalize_chapter_label(ch_match.group(1)) or ch_match.group(1))
            chapter_lines = [line]
            continue
        if current_chapter:
            chapter_lines.append(line)
    if current_chapter:
        chapter_map[current_chapter] = "\n".join(chapter_lines).strip()

    mapped_sections = {}
    for cn_label, key in PRIMARY_OUTLINE_TAGS.items():
        text = sections.get(cn_label, "")
        if text:
            mapped_sections[key] = text
    return {
        "sections": mapped_sections,
        "chapter_map": chapter_map,
    }


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _chapter_no_as_int(chapter_no: str) -> int:
    try:
        return int(str(chapter_no or "").strip() or "0")
    except Exception:
        return 0


def _first_sentence(text: str, max_chars: int = 38) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    match = re.split(r"[。！？；\n]+", raw, maxsplit=1)
    first = (match[0] if match else raw).strip(" ，。！？；")
    if not first:
        first = raw[:max_chars]
    return first[:max_chars].strip(" ，。！？；")


def _fallback_scene_summary(chunk_text: str, section_type: str, scene_function_tag: str) -> str:
    seed = _first_sentence(chunk_text, max_chars=34)
    if not seed:
        return "该段主要推动当前剧情。"
    suffix_map = {
        "evidence_drop": "并抛出关键证据。",
        "truth_reveal": "并揭开关键真相。",
        "decision_commit": "并明确下一步行动。",
        "counterattack_execute": "并开始执行反击。",
        "public_face_slap": "并在众人面前完成反杀。",
        "hook_suspend": "并把悬念停在最紧处。",
        "payoff_settlement": "并完成阶段性清算。",
    }
    suffix = suffix_map.get(scene_function_tag, "。")
    seed = seed.rstrip(" ，。！？；")
    if not seed:
        return "该段主要推动当前剧情。"
    return f"{seed}{suffix}"[:48]


def _match_hint_group(text: str, group_name: str) -> bool:
    hints = _HINT_GROUPS.get(str(group_name or "").strip(), ())
    return any(hint in text for hint in hints)


def _pick_scene_function_by_rules(text: str, *, is_paywall_candidate: bool) -> str:
    if not isinstance(FALLBACK_SCENE_FUNCTION_RULES, list):
        return ""
    for rule in FALLBACK_SCENE_FUNCTION_RULES:
        if not isinstance(rule, dict):
            continue
        tag = str(rule.get("tag", "") or "").strip()
        if not tag:
            continue
        if bool(rule.get("requires_paywall_candidate", False)) and not is_paywall_candidate:
            continue

        all_groups = rule.get("all_hint_groups", [])
        if isinstance(all_groups, list) and all_groups:
            if all(_match_hint_group(text, str(group)) for group in all_groups):
                return tag
            continue

        group = str(rule.get("hint_group", "") or "").strip()
        if group and _match_hint_group(text, group):
            return tag
    return ""


def _pick_scene_function_tag(
    *,
    section_type: str,
    chunk_text: str,
    legacy_semantic_tag: str,
    is_paywall_candidate: bool,
) -> str:
    text = str(chunk_text or "")
    compact = _compact_text(text)
    if not compact:
        return "status_confirmation"
    if section_type == "intro":
        if any(h in text for h in _HOOK_HINTS) or legacy_semantic_tag in {"Conflict", "Plot"}:
            return "trigger_abnormal"
        return "status_confirmation"
    configured_tag = _pick_scene_function_by_rules(text, is_paywall_candidate=is_paywall_candidate)
    if configured_tag:
        return configured_tag
    if any(h in text for h in _PUBLIC_HINTS) and legacy_semantic_tag == "Conflict":
        return "public_face_slap"
    if legacy_semantic_tag == "Conflict":
        return "pressure_escalation"
    if legacy_semantic_tag == "Plot":
        return "trigger_abnormal"
    return "status_confirmation"


def _pick_story_phase_tag(
    *,
    section_type: str,
    chapter_no: str,
    scene_function_tag: str,
    is_paywall_candidate: bool,
) -> str:
    if section_type == "intro":
        return "opening_hook"
    if is_paywall_candidate or scene_function_tag == "hook_suspend":
        return "paywall_turn"
    if scene_function_tag == "public_face_slap":
        return "public_reversal"
    if scene_function_tag in {"payoff_settlement"}:
        return "harvest_payoff"
    if scene_function_tag == "ending_release":
        return "ending_release"

    chapter_num = _chapter_no_as_int(chapter_no)
    if chapter_num <= 1:
        if scene_function_tag in {"trigger_abnormal", "status_confirmation"}:
            return "opening_hook"
        return "status_lock"
    if chapter_num <= 3:
        if scene_function_tag in {"evidence_drop", "truth_reveal"}:
            return "truth_assembly"
        return "pressure_build"
    if chapter_num == 4:
        if scene_function_tag in {"decision_commit", "counterattack_execute"}:
            return "first_counter"
        if scene_function_tag in {"evidence_drop", "truth_reveal"}:
            return "truth_assembly"
        return "paywall_turn"
    if chapter_num <= 7:
        if scene_function_tag in {"evidence_drop", "truth_reveal"}:
            return "truth_assembly"
        if scene_function_tag in {"decision_commit", "counterattack_execute"}:
            return "first_counter"
        return "pressure_build"
    if chapter_num <= 9:
        if scene_function_tag in {"payoff_settlement"}:
            return "harvest_payoff"
        return "public_reversal"
    if scene_function_tag in {"payoff_settlement"}:
        return "harvest_payoff"
    return "ending_release"


def _pick_semantic_focus_tags(
    *,
    chunk_text: str,
    legacy_semantic_tag: str,
    scene_function_tag: str,
    is_paywall_candidate: bool,
) -> list[str]:
    text = str(chunk_text or "")
    tags: list[str] = []

    def add(tag: str) -> None:
        if tag in SEMANTIC_FOCUS_TAGS and tag not in tags:
            tags.append(tag)

    if "“" in text or "\"" in text:
        add("dialogue_conflict")
    if any(h in text for h in _EVIDENCE_HINTS) or scene_function_tag in {"evidence_drop", "truth_reveal"}:
        add("evidence_logic")
    if legacy_semantic_tag == "Emotion":
        add("emotion_pressure")
    if any(h in text for h in _RELATIONSHIP_HINTS):
        add("relationship_tension")
    if legacy_semantic_tag == "Character":
        add("identity_status")
    if legacy_semantic_tag == "Setting":
        add("setting_support")
    if scene_function_tag in {"trigger_abnormal", "pressure_escalation", "counterattack_execute", "public_face_slap"}:
        add("action_reaction")
    if scene_function_tag == "hook_suspend" or is_paywall_candidate:
        add("hook_signal")
    if scene_function_tag in {"payoff_settlement", "ending_release"}:
        add("payoff_emotion")
    if scene_function_tag in {"status_confirmation", "decision_commit"}:
        add("transition_bridge")

    if not tags:
        default_map = {
            "Conflict": "dialogue_conflict",
            "Plot": "action_reaction",
            "Character": "relationship_tension",
            "Emotion": "emotion_pressure",
            "Setting": "setting_support",
        }
        add(default_map.get(legacy_semantic_tag, "action_reaction"))
    return tags[:2]


def _extract_plot_line(chapter_context: str) -> str:
    lines = str(chapter_context or "").splitlines()
    for raw in lines:
        line = raw.strip()
        match = PLOT_LINE_RE.match(line)
        if match:
            return match.group(1).strip()
    return ""


def _split_plot_into_beats(plot_text: str) -> list[str]:
    raw = str(plot_text or "").strip()
    if not raw:
        return []
    major_parts = [seg.strip() for seg in re.split(r"[。！？；\n]+", raw) if seg.strip()]
    clauses: list[str] = []
    for part in major_parts:
        if len(part) <= 34:
            clauses.append(part)
            continue
        sub_parts = [seg.strip(" ，、") for seg in re.split(r"[，、]+", part) if seg.strip(" ，、")]
        if len(sub_parts) <= 1:
            clauses.append(part)
            continue
        cur = ""
        for sub in sub_parts:
            if not cur:
                cur = sub
            elif len(cur) + len(sub) <= 34:
                cur += "，" + sub
            else:
                clauses.append(cur)
                cur = sub
        if cur:
            clauses.append(cur)

    beats: list[str] = []
    cur = ""
    for clause in clauses:
        if not cur:
            cur = clause
        elif len(cur) < 16:
            cur += "，" + clause
        else:
            beats.append(cur)
            cur = clause
    if cur:
        beats.append(cur)

    normalized: list[str] = []
    for beat in beats[:8]:
        val = beat.strip(" ，。；")
        if val and val not in normalized:
            normalized.append(val[:48])
    return normalized


def _fallback_beat_text(chapter_plot: str, chapter_context: str) -> str:
    raw_plot = str(chapter_plot or "").strip()
    if raw_plot:
        return raw_plot.strip(" ，。；")[:48]

    for raw in str(chapter_context or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if CHAPTER_HEADER_RE.match(line):
            continue
        plot_match = PLOT_LINE_RE.match(line)
        if plot_match:
            val = plot_match.group(1).strip(" ，。；")
            if val:
                return val[:48]
        meta_match = re.match(r"^-+\s*[^:：]{1,12}[:：]\s*(.+)$", line)
        if meta_match:
            val = meta_match.group(1).strip(" ，。；")
            if val:
                return val[:48]
        cleaned = line.strip(" -：:")
        if cleaned:
            return cleaned[:48]
    return ""


def _ensure_chapter_beats(section_type: str, chapter_plot: str, chapter_context: str) -> list[str]:
    beats = _split_plot_into_beats(chapter_plot)
    if section_type == "intro":
        return beats
    if beats:
        return beats
    fallback = _fallback_beat_text(chapter_plot, chapter_context)
    return [fallback or "本章推进"]


def _fallback_scene_fields(
    *,
    section_type: str,
    chunk_text: str,
    chapter_plot: str,
    chapter_beats: list[str],
) -> dict[str, Any]:
    if section_type == "intro":
        beat_index = 0
        matched_beat = "导语"
    elif chapter_beats:
        beat_index = 1
        matched_beat = chapter_beats[0]
    else:
        beat_index = 1
        matched_beat = chapter_plot[:40] or "本章推进"
    return {
        "matched_chapter_beat_index": beat_index,
        "matched_chapter_beat": matched_beat,
    }


def _normalize_matched_beat(section_type: str, matched_beat: str, beat_index: int, chapter_beats: list[str], fallback: dict[str, Any]) -> tuple[int, str]:
    text = str(matched_beat or "").strip()
    if section_type == "intro":
        return 0, "导语"

    if chapter_beats:
        if text in chapter_beats:
            idx = beat_index if 1 <= beat_index <= len(chapter_beats) else chapter_beats.index(text) + 1
            return idx, chapter_beats[idx - 1][:64]

        if 1 <= beat_index <= len(chapter_beats):
            return beat_index, chapter_beats[beat_index - 1][:64]

        compact = re.sub(r"\s+", "", text)
        if compact:
            for idx, beat in enumerate(chapter_beats, 1):
                beat_compact = re.sub(r"\s+", "", beat)
                if compact == beat_compact or compact in beat_compact or beat_compact in compact:
                    return idx, beat[:64]

        try:
            fallback_index = int(fallback.get("matched_chapter_beat_index", 1) or 1)
        except Exception:
            fallback_index = 1
        if 1 <= fallback_index <= len(chapter_beats):
            return fallback_index, chapter_beats[fallback_index - 1][:64]
        return 1, chapter_beats[0][:64]

    fallback_text = str(fallback.get("matched_chapter_beat", "") or text or "本章推进").strip()[:64]
    try:
        fallback_index = int(fallback.get("matched_chapter_beat_index", 1) or 1)
    except Exception:
        fallback_index = 1
    return max(fallback_index, 1), fallback_text or "本章推进"


def _rule_outline_tags(section_type: str, chunk_text: str, legacy_semantic_tag: str) -> tuple[str, list[str]]:
    normalized = str(section_type or "").strip()
    if normalized in SECTION_OUTLINE_RULE_MAP:
        primary, secondary = SECTION_OUTLINE_RULE_MAP[normalized]
        return primary, list(secondary)
    if normalized == "intro":
        # 导语默认映射到梗概的 hook / background。偏场景说明时给 background，其余给 core_hook。
        compact = _compact_text(chunk_text)
        if legacy_semantic_tag == "Setting" and len(compact) >= 40:
            return "background", []
        return "core_hook", ["selling_point"]
    return "chapter_outline", ["synopsis"]


def _fallback_scene_label(
    section_type: str,
    chapter_no: str,
    chunk_text: str,
    legacy_semantic_tag: str,
    is_paywall_candidate: bool,
    chapter_plot: str,
    chapter_beats: list[str],
) -> dict[str, Any]:
    primary_outline, secondary_outline = _rule_outline_tags(section_type, chunk_text, legacy_semantic_tag)
    scene_function_tag = _pick_scene_function_tag(
        section_type=section_type,
        chunk_text=chunk_text,
        legacy_semantic_tag=legacy_semantic_tag,
        is_paywall_candidate=is_paywall_candidate,
    )
    story_phase_tag = _pick_story_phase_tag(
        section_type=section_type,
        chapter_no=chapter_no,
        scene_function_tag=scene_function_tag,
        is_paywall_candidate=is_paywall_candidate,
    )
    semantic_focus_tags = _pick_semantic_focus_tags(
        chunk_text=chunk_text,
        legacy_semantic_tag=legacy_semantic_tag,
        scene_function_tag=scene_function_tag,
        is_paywall_candidate=is_paywall_candidate,
    )
    scene_fields = _fallback_scene_fields(
        section_type=section_type,
        chunk_text=chunk_text,
        chapter_plot=chapter_plot,
        chapter_beats=chapter_beats,
    )
    return {
        **scene_fields,
        "primary_outline_tag": primary_outline,
        "secondary_outline_tags": secondary_outline,
        "scene_summary": _fallback_scene_summary(chunk_text, section_type, scene_function_tag),
        "story_phase_tag": story_phase_tag,
        "scene_function_tag": scene_function_tag,
        "semantic_focus_tags": semantic_focus_tags,
        "confidence": 0.35,
        "evidence": chunk_text[:48],
        "label_source": "fallback_rule",
    }


def _sanitize_label_item(item: dict[str, Any], fallback: dict[str, Any], section_type: str, chapter_beats: list[str]) -> dict[str, Any]:
    matched_beat = str(item.get("matched_chapter_beat", "")).strip()
    try:
        matched_beat_index = int(item.get("matched_chapter_beat_index", fallback["matched_chapter_beat_index"]))
    except Exception:
        matched_beat_index = int(fallback["matched_chapter_beat_index"])
    if matched_beat_index < 0:
        matched_beat_index = int(fallback["matched_chapter_beat_index"])
    matched_beat_index, matched_beat = _normalize_matched_beat(
        section_type=section_type,
        matched_beat=matched_beat,
        beat_index=matched_beat_index,
        chapter_beats=chapter_beats,
        fallback=fallback,
    )

    primary_outline = fallback["primary_outline_tag"]
    secondary_outline = [
        tag for tag in fallback.get("secondary_outline_tags", []) or []
        if isinstance(tag, str) and tag in VALID_PRIMARY_OUTLINE_TAGS and tag != primary_outline
    ][:2]
    evidence = str(item.get("evidence", "")).strip() or fallback["evidence"]
    try:
        confidence = round(float(item.get("confidence", fallback["confidence"])), 2)
    except Exception:
        confidence = fallback["confidence"]
    confidence = min(0.99, max(0.0, confidence))
    scene_summary = str(item.get("scene_summary", "")).strip() or str(fallback.get("scene_summary", "")).strip()
    if not scene_summary:
        scene_summary = fallback["evidence"]
    scene_summary = scene_summary[:48]

    story_phase_tag = str(item.get("story_phase_tag", "")).strip()
    if story_phase_tag not in STORY_PHASE_TAGS:
        story_phase_tag = str(fallback.get("story_phase_tag", "status_lock"))

    scene_function_tag = str(item.get("scene_function_tag", "")).strip()
    if scene_function_tag not in SCENE_FUNCTION_TAGS:
        scene_function_tag = str(fallback.get("scene_function_tag", "status_confirmation"))

    raw_focus = item.get("semantic_focus_tags", fallback.get("semantic_focus_tags", []))
    semantic_focus_tags: list[str] = []
    if isinstance(raw_focus, list):
        for tag in raw_focus:
            val = str(tag).strip()
            if val in SEMANTIC_FOCUS_TAGS and val not in semantic_focus_tags:
                semantic_focus_tags.append(val)
    if not semantic_focus_tags:
        semantic_focus_tags = [
            tag for tag in fallback.get("semantic_focus_tags", []) or []
            if isinstance(tag, str) and tag in SEMANTIC_FOCUS_TAGS
        ]
    if not semantic_focus_tags:
        semantic_focus_tags = ["action_reaction"]

    return {
        "matched_chapter_beat_index": matched_beat_index,
        "matched_chapter_beat": matched_beat[:64],
        "primary_outline_tag": primary_outline,
        "secondary_outline_tags": secondary_outline,
        "scene_summary": scene_summary,
        "story_phase_tag": story_phase_tag,
        "scene_function_tag": scene_function_tag,
        "semantic_focus_tags": semantic_focus_tags[:2],
        "confidence": confidence,
        "evidence": evidence[:48],
        "label_source": "llm_scene_label_v2",
    }


def label_scene_chunks(
    *,
    source_name: str,
    title: str,
    section_type: str,
    chapter_no: str,
    section_text: str,
    scene_chunks: list[dict[str, Any]],
    model_name: str = "volc",
) -> dict[str, dict[str, Any]]:
    if not scene_chunks:
        return {}

    outline_path = _outline_path_for_source(source_name)
    outline_context = _parse_outline_context(outline_path.read_text(encoding="utf-8", errors="ignore")) if outline_path.exists() else {"sections": {}, "chapter_map": {}}
    chapter_context = outline_context.get("chapter_map", {}).get(chapter_no, "") if chapter_no else ""
    chapter_plot = _extract_plot_line(chapter_context)
    chapter_beats = _ensure_chapter_beats(section_type, chapter_plot, chapter_context)
    global_outline_context = {
        "worldview": outline_context.get("sections", {}).get("worldview", ""),
        "background": outline_context.get("sections", {}).get("background", ""),
        "characters": outline_context.get("sections", {}).get("characters", ""),
        "core_hook": outline_context.get("sections", {}).get("core_hook", ""),
        "synopsis": outline_context.get("sections", {}).get("synopsis", ""),
        "selling_point": outline_context.get("sections", {}).get("selling_point", ""),
    }

    fallback_map = {}
    for chunk in scene_chunks:
        chunk_id = str(chunk["chunk_id"])
        text = str(chunk["text"])
        fallback = _fallback_scene_label(
            section_type=section_type,
            chapter_no=chapter_no,
            chunk_text=text,
            legacy_semantic_tag=str(chunk.get("legacy_semantic_tag", "Setting")),
            is_paywall_candidate=bool(chunk.get("is_paywall_candidate", False)),
            chapter_plot=chapter_plot,
            chapter_beats=chapter_beats,
        )
        fallback_map[chunk_id] = fallback
    if str(model_name or "").strip().lower() in {"fallback", "rule", "rules", "none"}:
        return fallback_map
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    system_prompt = PROMPT_TEMPLATE + "\n\n输出 schema：\n" + SCHEMA_TEXT
    section_excerpt = section_text[:SECTION_TEXT_MAX]
    chapter_excerpt = chapter_context[:CHAPTER_CONTEXT_MAX] if chapter_context else ""
    result: dict[str, dict[str, Any]] = {}

    for batch_start in range(0, len(scene_chunks), LABEL_BATCH_SIZE):
        batch_chunks = scene_chunks[batch_start: batch_start + LABEL_BATCH_SIZE]
        chunk_payload = [{
            "chunk_id": str(chunk["chunk_id"]),
            "sentence_range": f"{chunk['sentence_start']}-{chunk['sentence_end']}",
            "is_paywall_candidate": bool(chunk.get("is_paywall_candidate", False)),
            "legacy_semantic_tag": str(chunk.get("legacy_semantic_tag", "Setting")),
            "content_role": str(chunk.get("content_role", "")),
            "text": str(chunk["text"]),
        } for chunk in batch_chunks]

        cache_payload = {
            "source_name": source_name,
            "section_type": section_type,
            "chapter_no": chapter_no,
            "model_name": model_name,
            "schema_signature": SCHEMA_SIGNATURE,
            "chunk_payload": chunk_payload,
            "chapter_context": chapter_excerpt,
            "chapter_plot": chapter_plot,
            "chapter_beats": chapter_beats,
            "global_outline_context": global_outline_context,
        }
        cache_key = _stable_hash(cache_payload)
        cache_path = CACHE_DIR / f"{Path(source_name).stem}_{section_type}_{chapter_no or 'intro'}_{batch_start}_{cache_key}.json"

        if cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                for item in cached.get("labels", []):
                    chunk_id = str(item.get("chunk_id", "")).strip()
                    if chunk_id in fallback_map:
                        result[chunk_id] = _sanitize_label_item(item, fallback_map[chunk_id], section_type, chapter_beats)
                continue
            except Exception:
                pass

        user_prompt = "\n".join([
            f"小说标题：{title}",
            f"section_type：{section_type}",
            f"chapter_no：{chapter_no or 'intro'}",
            f"当前批次：{batch_start + 1}-{batch_start + len(batch_chunks)} / {len(scene_chunks)}",
            "全局梗概上下文：",
            json.dumps(global_outline_context, ensure_ascii=False, indent=2),
            "当前章节大纲上下文：",
            chapter_excerpt or "无（导语或未找到对应章节大纲）",
            "当前章节候选拍点：",
            json.dumps([
                {"beat_index": idx + 1, "beat": beat}
                for idx, beat in enumerate(chapter_beats)
            ], ensure_ascii=False, indent=2) if chapter_beats else "[]",
            "当前 section 摘要上下文：",
            section_excerpt,
            "待标注 chunk 列表：",
            json.dumps(chunk_payload, ensure_ascii=False, indent=2),
        ])

        try:
            response_text = _llm_call(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model_name=model_name,
                max_tokens=2600,
                temperature=0.2,
            )
            parsed = _parse_json_block(response_text)
            labels = parsed.get("labels", []) if isinstance(parsed, dict) else []
        except Exception:
            labels = []

        batch_result: dict[str, dict[str, Any]] = {}
        for item in labels:
            chunk_id = str(item.get("chunk_id", "")).strip()
            if chunk_id in fallback_map:
                batch_result[chunk_id] = _sanitize_label_item(item, fallback_map[chunk_id], section_type, chapter_beats)
        for chunk in batch_chunks:
            chunk_id = str(chunk["chunk_id"])
            batch_result.setdefault(chunk_id, fallback_map[chunk_id])
            result.setdefault(chunk_id, batch_result[chunk_id])

        cache_path.write_text(
            json.dumps({"labels": [{"chunk_id": cid, **label} for cid, label in batch_result.items()]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    for chunk_id, fallback in fallback_map.items():
        result.setdefault(chunk_id, fallback)
    return result
