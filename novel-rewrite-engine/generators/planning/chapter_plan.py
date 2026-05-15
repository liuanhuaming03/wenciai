"""Chapter planning helpers."""

from __future__ import annotations

import json
from typing import Callable

from generators.outline_schema import parse_outline_book


def _generation_default(get_config: Callable[[str, object], object], key: str) -> str:
    defaults = get_config("generation_defaults", {}) or {}
    return str(defaults.get(key, "") or "")


def pick_emotion_label(text: str, *, get_config: Callable[[str, object], object]) -> str:
    s = (text or "").strip()
    return s if s else _generation_default(get_config, "fallback_emotion")


def parse_outline_chapters(
    outline: str,
    *,
    total_chapters: int,
    get_config: Callable[[str, object], object],
) -> list:
    payload = parse_outline_book(outline, "runtime_outline.txt")
    cards = payload.get("chapter_cards", []) or []
    chapters = []
    for card in cards:
        article_emotion = "|".join(card.get("article_emotion", []) or [])
        scene_count = max(
            3,
            min(5, len(card.get("scene_list", []) or []) or len(card.get("key_events", []) or []) or 3),
        )
        emotions = list(card.get("article_emotion", []) or [])
        if len(emotions) >= 2:
            emotion_arc = "->".join(emotions[:3])
        elif emotions:
            emotion_arc = f"{emotions[0]}->升级"
        else:
            emotion_arc = str(card.get("pacing", "") or _generation_default(get_config, "fallback_emotion_arc"))
        chapters.append(
            {
                "chapter": int(card.get("chapter_no", 0) or 0),
                "plot": str(card.get("plot_summary", "") or _generation_default(get_config, "fallback_plot")),
                "emotion": pick_emotion_label(article_emotion, get_config=get_config),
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
            }
        )
    return chapters[:total_chapters] if len(chapters) >= total_chapters else []


def plan_chapters(
    outline: str,
    blueprint: dict,
    model: str,
    *,
    total_chapters: int,
    get_config: Callable[[str, object], object],
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    fix_json_llm: Callable[[str, str, str, str], str],
    temperatures: dict,
) -> list:
    fallback_plot = _generation_default(get_config, "fallback_plot")
    fallback_emotion = _generation_default(get_config, "fallback_emotion")
    local = parse_outline_chapters(outline, total_chapters=total_chapters, get_config=get_config)
    if local:
        print(f"  【确认】从梗概直接提取{total_chapters}章结构。")
        return local

    prompt_tmpl = get_config("chapter_plan_prompt", "") or ""
    prompt = (
        prompt_tmpl.replace("{blueprint}", json.dumps(blueprint, ensure_ascii=False)).replace("{outline}", outline)
    )
    raw = llm(
        get_config("chapter_plan_system_prompt", "") or "",
        prompt,
        model=model,
        max_tokens=1800,
        temperature=temperatures.get("chapter_plan", 0.2),
    )
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    start, end = raw.find("["), raw.rfind("]")
    if start != -1 and end != -1:
        raw = raw[start : end + 1]
    chapters = parse_json(raw, [])

    if not isinstance(chapters, list) or len(chapters) < 5:
        print("  【警告】章节规划解析失败，重试...")
        chapters = parse_json(
            fix_json_llm(raw, "[{chapter,plot,emotion,hook}]", model, "array"),
            [],
        )

    result = []
    for i in range(total_chapters):
        item = chapters[i] if i < len(chapters) and isinstance(chapters[i], dict) else {}
        try:
            beat_count = int(item.get("beat_count", 3) or 3)
        except Exception:
            beat_count = 3
        result.append(
            {
                "chapter": i + 1,
                "plot": item.get("plot", fallback_plot).strip() or fallback_plot,
                "emotion": item.get("emotion", fallback_emotion).strip() or fallback_emotion,
                "hook": item.get("hook", "").strip(),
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
            }
        )
    return result


__all__ = ["plan_chapters"]
