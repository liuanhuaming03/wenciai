"""Scene card generation helpers."""

from __future__ import annotations

import json
from typing import Callable


def _generation_default(get_config: Callable[[str, object], object], key: str) -> str:
    defaults = get_config("generation_defaults", {}) or {}
    return str(defaults.get(key, "") or "")


def _configured_chapter(get_config: Callable[[str, object], object], key: str) -> int:
    try:
        return int(get_config(f"commercial_structure.{key}", 0) or 0)
    except Exception:
        return 0


def build_scene_card(
    outline: str,
    blueprint: dict,
    ch: dict,
    prev_summary: dict,
    model: str,
    *,
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    fix_json_llm: Callable[[str, str, str, str], str],
    get_config: Callable[[str, object], object],
    prompt_block: Callable[[str, str], str],
    build_framework_guidance: Callable[[str, bool], str],
    temperatures: dict,
    fewshot_examples: str = "",
    extra_requirement: str = "",
    humanized: bool = False,
) -> dict:
    sys_prompt = get_config("scene_card_system_prompt", "") or ""
    fmt = get_config("scene_card_format", "{}") or "{}"
    hook = ch.get("hook", "")
    framework_guidance = build_framework_guidance(extra_requirement, humanized)
    blueprint_execution = prompt_block("blueprint_execution_prompt", "")
    opening_blast_chapter = _configured_chapter(get_config, "opening_blast_chapter")
    prompt_parts = [
        framework_guidance,
        blueprint_execution,
        prompt_block("opening_blast_prompt", "") if int((ch or {}).get("chapter", 0) or 0) == opening_blast_chapter else "",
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
        prompt_block("scene_card_quality_boost", ""),
        f"【导语 Few-Shot（只借开头抓手、冲突推进和钩子组织，不借剧情）】\n{fewshot_examples}" if fewshot_examples.strip() else "",
        f"输出格式：{fmt}",
    ]
    prompt = "\n\n".join(part for part in prompt_parts if str(part or "").strip())
    raw = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=800,
        temperature=temperatures.get("scene_card", 0.35),
    )
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict) or not parsed.get("beats"):
        repaired = fix_json_llm(raw, fmt, model, "object")
        parsed = parse_json(repaired, {})
    return parsed if isinstance(parsed, dict) else {
        "opening": _generation_default(get_config, "fallback_scene_opening") or ch["plot"][:30],
        "beats": [
            {
                "beat": ch["plot"],
                "dialogue_trigger": "冲突",
                "physical_detail": "",
                "consequence": "",
                "hook": ch.get("hook", ""),
                "beat_budget": "280",
                "beat_function": ch.get("function", "") or ch.get("chapter_function", "") or _generation_default(get_config, "fallback_beat_function"),
            }
        ],
        "chapter_end_hook": ch.get("hook", ""),
    }


__all__ = ["build_scene_card"]
