"""Rerank helpers and route-target builders for runtime RAG selection."""

from __future__ import annotations

import re
from typing import Callable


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


def _route_target_cfg(get_config: Callable[[str, object], object]) -> dict:
    cfg = get_config("rag_settings.route_target_defaults", {}) or {}
    return cfg if isinstance(cfg, dict) else {}


def _route_label_values(
    get_config: Callable[[str, object], object],
    section: str,
    label: str,
    default=None,
) -> list[str]:
    mapping = _route_target_cfg(get_config).get(section, {})
    if not isinstance(mapping, dict):
        return list(default or [])
    raw = mapping.get(label, default or [])
    if isinstance(raw, (list, tuple, set)):
        return [str(item).strip() for item in raw if str(item).strip()]
    return _split_tag_text(raw)


def target_emotion_tags(
    ch: dict,
    label: str,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    values = []
    values.extend(_split_tag_text(str((ch or {}).get("emotion", "") or "")))
    values.extend(_split_tag_text((ch or {}).get("article_emotion", []) or []))
    values.extend(_split_tag_text((ch or {}).get("reader_emotion", []) or []))
    for item in _route_label_values(get_config, "emotion_tags", label):
        if item not in values:
            values.append(item)
    return values[:6]


def target_reader_effect_tags(
    label: str,
    is_ch4: bool,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    values = _route_label_values(get_config, "reader_effect_tags", label)
    ch4_extra = _route_target_cfg(get_config).get("reader_effect_ch4_extra", [])
    if is_ch4:
        for item in _split_tag_text(ch4_extra):
            if item not in values:
                values.append(item)
    return values[:5]


def target_pacing_tags(
    label: str,
    is_ch4: bool,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    values = _route_label_values(get_config, "pacing_tags", label)
    if values:
        return values
    if is_ch4:
        values = _route_label_values(get_config, "pacing_tags", "__ch4__")
        if values:
            return values
    return _route_label_values(get_config, "pacing_tags", "__default__", ["中速", "快速"])


def target_story_phase_tags(
    label: str,
    ch: dict,
    is_ch4: bool,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    chapter_no = _chapter_number(ch)
    values = _route_label_values(get_config, "story_phase_tags", label)
    if values:
        return values
    if chapter_no == 4 or is_ch4:
        ch4_tags = _split_tag_text(_route_target_cfg(get_config).get("story_phase_ch4_tags", []))
        if ch4_tags:
            return ch4_tags
    for item in _route_target_cfg(get_config).get("story_phase_chapter_ranges", []) or []:
        if not isinstance(item, dict):
            continue
        try:
            max_chapter = int(item.get("max_chapter", 0) or 0)
        except Exception:
            continue
        if chapter_no <= max_chapter:
            return _split_tag_text(item.get("tags", []))
    return []


def target_scene_function_tags(
    label: str,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    return _route_label_values(get_config, "scene_function_tags", label)


def target_narrative_functions(
    label: str,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    return _route_label_values(get_config, "narrative_functions", label)


def target_focus_tags(
    label: str,
    *,
    get_config: Callable[[str, object], object],
) -> set[str]:
    return set(_route_label_values(get_config, "focus_tags", label))


def target_body_reaction_tags(
    ch: dict,
    scene_card: dict | None,
    label: str,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    cfg = _route_target_cfg(get_config).get("body_reaction_rules", {}) or {}
    if label not in set(_split_tag_text(cfg.get("enabled_labels", []))):
        return []
    text = "\n".join([
        str((ch or {}).get("plot", "") or ""),
        str((ch or {}).get("emotion", "") or ""),
        str((ch or {}).get("emotion_arc", "") or ""),
        str((scene_card or {}).get("opening", "") or ""),
        "\n".join(_scene_card_beats(scene_card or {})),
    ])
    values = []
    mapping = cfg.get("mapping", {}) if isinstance(cfg, dict) else {}
    for tag, words in mapping.items():
        if any(str(word) in text for word in _split_tag_text(words)):
            values.append(tag)
    if not values:
        values = _split_tag_text(cfg.get("fallback", []))
    return values[: int(cfg.get("limit", 4) or 4)]


def target_action_patterns(
    ch: dict,
    scene_card: dict | None,
    label: str,
    *,
    get_config: Callable[[str, object], object],
) -> list[str]:
    cfg = _route_target_cfg(get_config).get("action_pattern_rules", {}) or {}
    if label not in set(_split_tag_text(cfg.get("enabled_labels", []))):
        return []
    text = "\n".join([
        str((ch or {}).get("plot", "") or ""),
        str((ch or {}).get("emotion_arc", "") or ""),
        str((scene_card or {}).get("opening", "") or ""),
        "\n".join(_scene_card_beats(scene_card or {})),
    ])
    patterns = []
    mapping = cfg.get("mapping", {}) if isinstance(cfg, dict) else {}
    for tag, words in mapping.items():
        if any(str(word) in text for word in _split_tag_text(words)):
            patterns.append(tag)
    if not patterns:
        patterns = _split_tag_text(cfg.get("fallback", []))
    return patterns[: int(cfg.get("limit", 3) or 3)]


def rerank_chunk_candidates(
    label: str,
    rerank_text: str,
    candidates: list[tuple],
    *,
    get_config: Callable[[str, object], object],
    style_route_candidate_ok: Callable[[str, str, dict], bool],
    ngram_overlap_score: Callable[[str, str], float],
    candidate_anchor_text: Callable[[str, dict], str],
    normalize_source_name: Callable[[str], str],
    target_story_phases: list[str] | None = None,
    target_scene_functions: list[str] | None = None,
    target_emotion_tags: list[str] | None = None,
    target_reader_effect_tags: list[str] | None = None,
    target_pacing_tags: list[str] | None = None,
    target_body_reaction_tags: list[str] | None = None,
    target_action_patterns: list[str] | None = None,
    source_priors: dict | None = None,
) -> list[tuple]:
    expected_tags = set(_route_label_values(get_config, "semantic_tag_targets", label))
    expected_focus_tags = target_focus_tags(label, get_config=get_config)
    expected_narrative_functions = set(target_narrative_functions(label, get_config=get_config))
    target_story_phases = target_story_phases or []
    target_scene_functions = target_scene_functions or []
    target_emotion_tags = set(target_emotion_tags or [])
    target_reader_effect_tags = set(target_reader_effect_tags or [])
    target_pacing_tags = set(target_pacing_tags or [])
    target_body_reaction_tags = set(target_body_reaction_tags or [])
    target_action_patterns = set(target_action_patterns or [])
    source_priors = source_priors or {}
    scored = []
    for doc, meta, dist in candidates:
        meta = meta or {}
        if not style_route_candidate_ok(label, doc, meta):
            continue
        query_score = meta.get("_query_score")
        if query_score not in (None, ""):
            base_sim = max(float(query_score), 0.0)
        else:
            base_sim = 0.0 if dist is None else 1.0 / (1.0 + max(float(dist), 0.0))
        overlap = ngram_overlap_score(rerank_text, candidate_anchor_text(doc, meta))
        semantic_tag = str(meta.get("semantic_tag", "") or meta.get("style_tag", "") or "")
        record_type = str(meta.get("record_type", "") or "")
        snippet_type = str(meta.get("snippet_type", "") or "")
        content_role = str(meta.get("content_role", "") or "")
        chunk_level = str(meta.get("chunk_level", "") or "")
        narrative_function = str(meta.get("narrative_function", "") or "")
        story_phase_tag = str(meta.get("story_phase_tag", "") or "")
        scene_function_tag = str(meta.get("scene_function_tag", "") or "")
        action_density = str(meta.get("action_density", "") or "")
        action_pattern_tag = str(meta.get("action_pattern_tag", "") or "")
        body_reaction_tags = set(_split_tag_text(str(meta.get("body_reaction_tags_text", "") or "")))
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
        src = normalize_source_name(str(meta.get("source", "") or ""))
        source_prior = source_priors.get(src) if src else None
        route_bonus = 0.0
        detail_bonus = 0.0
        if semantic_tag in expected_tags:
            detail_bonus += 0.12
        if narrative_function and narrative_function in expected_narrative_functions:
            detail_bonus += 0.14
        if story_phase_tag and story_phase_tag in target_story_phases:
            detail_bonus += 0.16
        if scene_function_tag and scene_function_tag in target_scene_functions:
            detail_bonus += 0.18
        if focus_tags and focus_tags & expected_focus_tags:
            detail_bonus += 0.10
        if target_emotion_tags and emotion_tags & target_emotion_tags:
            detail_bonus += 0.10
        if target_reader_effect_tags and reader_effect_tags & target_reader_effect_tags:
            detail_bonus += 0.08
        if target_pacing_tags and pacing_tags & target_pacing_tags:
            detail_bonus += 0.05
        if label == "对话参考片段" and snippet_type == "dialogue":
            route_bonus += 0.24
        if label == "动作描写参考片段" and snippet_type == "action":
            route_bonus += 0.26
        if label == "情绪参考片段" and snippet_type == "emotion":
            route_bonus += 0.24
        if label == "环境承压参考片段" and snippet_type == "setting":
            route_bonus += 0.24
        if label == "章尾钩子参考片段" and snippet_type == "hook":
            route_bonus += 0.25
        if label == "动作描写参考片段" and target_body_reaction_tags and body_reaction_tags & target_body_reaction_tags:
            detail_bonus += 0.18
        if label == "动作描写参考片段" and target_action_patterns and action_pattern_tag in target_action_patterns:
            detail_bonus += 0.20
        if label == "动作描写参考片段" and action_density in {"高", "中"}:
            detail_bonus += 0.06
        if label == "动作描写参考片段" and action_pattern_tag == "取证操作":
            detail_bonus -= 0.08
        if label == "动作描写参考片段" and story_phase_tag == "ending_release":
            detail_bonus -= 0.10
        if label == "动作描写参考片段" and scene_function_tag in {"ending_release", "payoff_settlement", "truth_reveal"}:
            detail_bonus -= 0.10
        if label == "冲突/反击参考片段" and conflict_text:
            detail_bonus += 0.08
        if label == "情绪参考片段" and emotion_text:
            detail_bonus += 0.08
        if label == "情绪参考片段" and target_emotion_tags and emotion_tags & target_emotion_tags:
            detail_bonus += 0.05
        if label == "环境承压参考片段" and focus_tags & {"setting_support", "emotion_pressure"}:
            detail_bonus += 0.10
        if label == "章尾钩子参考片段" and scene_function_tag == "hook_suspend":
            detail_bonus += 0.14
        if label == "付费卡点参考片段" and target_reader_effect_tags and reader_effect_tags & target_reader_effect_tags:
            detail_bonus += 0.05
        if label in {"叙事推进参考片段", "付费卡点参考片段", "章尾钩子参考片段"} and evidence_text:
            detail_bonus += 0.06
        if label == "动作描写参考片段" and evidence_text:
            detail_bonus -= 0.05
        if label == "动作描写参考片段" and narrative_function in {"调查", "证据形成", "设局", "揭露"}:
            detail_bonus -= 0.10
        if label == "叙事推进参考片段" and action_pattern_tag:
            detail_bonus += 0.03
        if label == "付费卡点参考片段" and content_role == "paywall_candidate":
            route_bonus += 0.20
        if chunk_level == "L1":
            route_bonus += 0.04
        if chunk_level == "snippet":
            route_bonus += 0.04
        if record_type == "style_snippet" and label in {"对话参考片段", "动作描写参考片段", "情绪参考片段", "环境承压参考片段", "章尾钩子参考片段"}:
            route_bonus += 0.06
        if record_type == "body_chunk" and label in {"对话参考片段", "动作描写参考片段", "情绪参考片段", "环境承压参考片段", "章尾钩子参考片段"}:
            route_bonus -= 0.08
        if source_prior:
            if label == "动作描写参考片段":
                detail_bonus += 0.02
                detail_bonus += min(float(source_prior.get("norm", 0.0) or 0.0), 1.0) * 0.03
            else:
                detail_bonus += 0.05
                detail_bonus += min(float(source_prior.get("norm", 0.0) or 0.0), 1.0) * 0.08
                if int(source_prior.get("rank", 99) or 99) <= 2:
                    detail_bonus += 0.03
        if str(meta.get("primary_outline_tag", "") or "") == "chapter_outline":
            detail_bonus += 0.03
        if str(meta.get("matched_chapter_beat", "") or "").strip():
            detail_bonus += 0.02
        route_bonus = max(min(route_bonus, 0.32), -0.20)
        detail_bonus = max(min(detail_bonus, 0.60), -0.25)
        bonus_score = route_bonus * 0.42 + detail_bonus * 0.58
        score = base_sim * 0.60 + overlap * 0.12 + bonus_score * 0.28
        scored.append((score, doc, meta, dist))
    scored.sort(key=lambda item: (-item[0], item[3] if item[3] is not None else float("inf")))
    return [(doc, meta, dist) for _, doc, meta, dist in scored]


__all__ = [
    "rerank_chunk_candidates",
    "target_action_patterns",
    "target_body_reaction_tags",
    "target_emotion_tags",
    "target_focus_tags",
    "target_narrative_functions",
    "target_pacing_tags",
    "target_reader_effect_tags",
    "target_scene_function_tags",
    "target_story_phase_tags",
]
