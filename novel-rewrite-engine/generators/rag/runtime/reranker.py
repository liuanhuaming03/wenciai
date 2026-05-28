"""Simplified runtime RAG rerank helpers."""

from __future__ import annotations

import re
from typing import Callable

ROUTE_TARGETS = {
    "对话参考片段": "dialogue",
    "动作描写参考片段": "action",
    "情绪参考片段": "emotion",
    "冲突/反击参考片段": "conflict",
    "叙事推进参考片段": "progression",
    "章尾钩子参考片段": "hook",
}


def _split_tag_text(value) -> list[str]:
    parts: list[str] = []
    for item in (value if isinstance(value, list) else [value]):
        for part in re.split(r"[|｜,，、/；;\s]+", str(item or "")):
            part = part.strip()
            if part and part not in parts:
                parts.append(part)
    return parts


def target_emotion_tags(ch: dict, label: str, *, get_config: Callable[[str, object], object]) -> list[str]:
    del label, get_config
    values = []
    values.extend(_split_tag_text((ch or {}).get("emotion", "")))
    values.extend(_split_tag_text((ch or {}).get("article_emotion", [])))
    values.extend(_split_tag_text((ch or {}).get("reader_emotion", [])))
    return values[:6]


def target_reader_effect_tags(label: str, is_ch4: bool, *, get_config: Callable[[str, object], object]) -> list[str]:
    del label, is_ch4, get_config
    return []


def target_pacing_tags(label: str, is_ch4: bool, *, get_config: Callable[[str, object], object]) -> list[str]:
    del label, is_ch4, get_config
    return []


def target_focus_tags(label: str, *, get_config: Callable[[str, object], object]) -> set[str]:
    del label, get_config
    return set()


def target_body_reaction_tags(ch: dict, scene_card: dict | None, label: str, *, get_config: Callable[[str, object], object]) -> list[str]:
    del ch, scene_card, label, get_config
    return []


def target_action_patterns(ch: dict, scene_card: dict | None, label: str, *, get_config: Callable[[str, object], object]) -> list[str]:
    del ch, scene_card, label, get_config
    return []


def _text_overlap(left: str, right: str) -> float:
    lchars = set(re.sub(r"\s+", "", str(left or "")))
    rchars = set(re.sub(r"\s+", "", str(right or "")))
    if not lchars or not rchars:
        return 0.0
    return len(lchars & rchars) / max(len(lchars), 1)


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
    target_emotion_tags: list[str] | None = None,
    target_reader_effect_tags: list[str] | None = None,
    target_pacing_tags: list[str] | None = None,
    target_body_reaction_tags: list[str] | None = None,
    target_action_patterns: list[str] | None = None,
    source_priors: dict | None = None,
) -> list[tuple]:
    del get_config, target_story_phases, target_emotion_tags, target_reader_effect_tags, target_pacing_tags, target_body_reaction_tags, target_action_patterns
    source_priors = source_priors or {}
    route = ROUTE_TARGETS.get(label, "")
    scored = []
    for doc, meta, dist in candidates:
        meta = meta or {}
        # The simplified schema validates route matching through `snippet_route`.
        query_score = meta.get("_query_score")
        base = max(float(query_score), 0.0) if query_score not in (None, "") else (0.0 if dist is None else 1.0 / (1.0 + max(float(dist), 0.0)))
        try:
            overlap = ngram_overlap_score(rerank_text, candidate_anchor_text(doc, meta))
        except Exception:
            overlap = _text_overlap(rerank_text, str(doc or "") + str(meta.get("retrieval_text", "") or ""))
        route_bonus = 0.18 if route and str(meta.get("snippet_route", "")) == route else 0.0
        keyword_text = "\n".join([
            str(meta.get("stage_label", "") or ""),
            str(meta.get("article_emotion", "") or ""),
            str(meta.get("reader_emotion", "") or ""),
            str(meta.get("pacing", "") or ""),
        ])
        keyword_bonus = min(_text_overlap(rerank_text, keyword_text), 0.16)
        src = normalize_source_name(str(meta.get("source", "") or ""))
        source_prior = source_priors.get(src, {})
        source_bonus = min(float(source_prior.get("norm", 0.0) or 0.0), 1.0) * 0.08 if source_prior else 0.0
        score = base * 0.68 + overlap * 0.14 + route_bonus + keyword_bonus + source_bonus
        scored.append((score, doc, meta, dist))
    scored.sort(key=lambda item: (-item[0], item[3] if item[3] is not None else float("inf")))
    return [(doc, meta, dist) for _, doc, meta, dist in scored]


__all__ = [
    "rerank_chunk_candidates",
    "target_action_patterns",
    "target_body_reaction_tags",
    "target_emotion_tags",
    "target_focus_tags",
    "target_pacing_tags",
    "target_reader_effect_tags",
]
