"""Chapter drafting helpers."""

from __future__ import annotations

import json
from typing import Callable

from generators.planning.source_progress import format_source_progress_for_prompt


def build_style_rules(*, get_config: Callable[[str, object], object]) -> str:
    rules = get_config("style_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_format_rules(*, get_format_value: Callable[[str, object], object]) -> str:
    rules = get_format_value("bestseller_format_profile.prompt_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_context_rules(*, get_format_value: Callable[[str, object], object]) -> str:
    rules = get_format_value("context_format_rules.prompt_rules", []) or []
    if rules:
        return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))
    lines = []
    if get_format_value("context_format_rules.contexts.chat.enabled", True):
        lines.append('聊天/短信文本用【...】；电话通话对白保持"..."。')
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(lines))


def compact_scene_card_for_generation(scene_card: dict, ch: dict) -> dict:
    beats = []
    scenes = []
    source_blocks = (
        ((ch or {}).get("source_progress_context") or {}).get("source_scene_blocks", [])
        if isinstance((ch or {}).get("source_progress_context"), dict)
        else []
    )
    source_beat_count = sum(
        len([beat for beat in (block.get("beats") or []) if isinstance(beat, dict)]) or 1
        for block in source_blocks
        if isinstance(block, dict)
    )
    if source_blocks:
        max_beats = max(3, min(6, source_beat_count or len(source_blocks)))
    else:
        max_beats = max(2, min(4, int((ch or {}).get("beat_count", 3) or 3)))
    for scene in (scene_card or {}).get("scenes", []) or []:
        if not isinstance(scene, dict):
            continue
        scene_beats = []
        for item in scene.get("beats", []) or []:
            if not isinstance(item, dict):
                continue
            beat = {
                "beat": str(item.get("beat", "") or "").strip(),
                "dialogue_trigger": str(item.get("dialogue_trigger", "") or "").strip(),
                "physical_detail": str(item.get("physical_detail", "") or "").strip(),
                "consequence": str(item.get("consequence", "") or "").strip(),
                "hook": str(item.get("hook", "") or "").strip(),
                "beat_function": str(item.get("beat_function", "") or "").strip(),
            }
            if any(beat.values()):
                scene_beats.append(beat)
        scenes.append({
            "scene": str(scene.get("scene", "") or "").strip(),
            "scene_function": str(scene.get("scene_function", "") or "").strip(),
            "scene_goal": str(scene.get("scene_goal", "") or "").strip(),
            "scene_window": str(scene.get("scene_window", "") or "").strip(),
            "beats": scene_beats[:4],
            "scene_hook": str(scene.get("scene_hook", "") or "").strip(),
        })
    for item in (scene_card or {}).get("beats", []) or []:
        if not isinstance(item, dict):
            continue
        beat = {
            "beat": str(item.get("beat", "") or "").strip(),
            "dialogue_trigger": str(item.get("dialogue_trigger", "") or "").strip(),
            "physical_detail": str(item.get("physical_detail", "") or "").strip(),
            "consequence": str(item.get("consequence", "") or "").strip(),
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
        "scenes": scenes,
        "beats": beats,
        "chapter_end_hook": str((scene_card or {}).get("chapter_end_hook", "") or "").strip(),
    }


def compact_blueprint_for_generation(blueprint: dict) -> dict:
    allowed_keys = (
        "genre",
        "protagonist",
        "antagonist",
        "opening_hook",
        "core_conflict",
        "emotional_engine",
        "taboo_phrases",
    )
    return {
        key: blueprint.get(key)
        for key in allowed_keys
        if isinstance(blueprint, dict) and blueprint.get(key) not in (None, "", [])
    }


def _configured_chapter(get_config: Callable[[str, object], object], key: str) -> int:
    try:
        return int(get_config(f"commercial_structure.{key}", 0) or 0)
    except Exception:
        return 0


def generate_chapter(
    outline: str,
    blueprint: dict,
    ch: dict,
    scene_card: dict,
    prev_summary: dict,
    budget: int,
    model: str,
    *,
    llm: Callable[..., str],
    get_config: Callable[[str, object], object],
    prompt_block: Callable[[str, str], str],
    build_framework_guidance: Callable[[str, bool], str],
    build_style_rules: Callable[[], str],
    build_format_rules: Callable[[], str],
    build_context_rules: Callable[[], str],
    get_rag_bundle: Callable[..., str],
    temperatures: dict,
    outline_sources: list | None = None,
    is_ch4: bool = False,
    fewshot_examples: str = "",
    extra_requirement: str = "",
    humanized: bool = False,
    reference_callback: Callable[[dict], None] | None = None,
) -> str:
    last_lines = prev_summary.get("last_lines", "")
    last_block = f"（必须自然衔接这两句后继续）：{last_lines}" if last_lines else "（第一章，直接从开头写起）"
    paywall = get_config("chapter4_paywall_prompt", "") if is_ch4 else ""
    opening_blast_chapter = _configured_chapter(get_config, "opening_blast_chapter")

    sys_prompt = "\n\n".join(
        part
        for part in [
            get_config("generate_system_prompt", "") or "",
            build_framework_guidance(extra_requirement, humanized),
            prompt_block("blueprint_execution_prompt", ""),
            prompt_block("novel_quality_boost", ""),
            prompt_block("opening_blast_prompt", "") if int((ch or {}).get("chapter", 0) or 0) == opening_blast_chapter else "",
            "写作时模仿参考片段和 few-shot 示例的冲突推进、节奏密度、情绪卡点与章尾钩子组织方式，但内容必须完全原创，不得照抄任何片段。",
        ]
        if str(part or "").strip()
    )
    template = get_config("generate_prompt", "") or ""
    rag_context = get_rag_bundle(
        outline,
        blueprint,
        ch,
        scene_card,
        prev_summary,
        sources=outline_sources or [],
        is_ch4=is_ch4,
    )
    if not rag_context:
        rag_context = "（无）"
    scene_card_payload = compact_scene_card_for_generation(scene_card, ch)
    blueprint_payload = compact_blueprint_for_generation(blueprint)
    source_progress_prompt = format_source_progress_for_prompt((ch or {}).get("source_progress_context"))
    prompt = (
        template.replace("{outline}", outline[:1200])
        .replace("{blueprint}", json.dumps(blueprint_payload, ensure_ascii=False))
        .replace("{plot}", ch["plot"])
        .replace("{emotion}", ch["emotion"])
        .replace("{chapter_function}", str(ch.get("chapter_function", "") or ch.get("function", "") or ""))
        .replace("{emotion_arc}", str(ch.get("emotion_arc", "") or ""))
        .replace("{beat_count}", str(ch.get("beat_count", 3) or 3))
        .replace("{scene_card}", json.dumps(scene_card_payload, ensure_ascii=False))
        .replace("{prev_summary}", json.dumps(prev_summary, ensure_ascii=False))
        .replace("{rag_context}", rag_context)
        .replace("{fewshot_examples}", fewshot_examples.strip() or "（无）")
        .replace("{source_progress_context}", source_progress_prompt or "（无）")
        .replace("{style_rules}", build_style_rules())
        .replace("{format_rules}", build_format_rules())
        .replace("{context_rules}", build_context_rules())
        .replace("{budget}", str(budget))
        .replace("{paywall_note}", paywall)
        .replace("{last_lines}", last_block)
    )
    if source_progress_prompt and "{source_progress_context}" not in template:
        prompt = "\n\n".join([
            prompt,
            source_progress_prompt,
            "写作约束：本章只能吸收以上原文进度里的事件顺序和冲突递进，不得提前写后续原文情节，不得照抄原文句子。",
        ])
    if reference_callback:
        reference_callback({
            "rag_context": rag_context,
            "final_context": rag_context,
            "sys_prompt": sys_prompt,
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
        })

    max_tokens = min(int(budget * 2.5), 2800)
    return llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperatures.get("generate", 0.92),
    )


__all__ = ["build_context_rules", "build_format_rules", "build_style_rules", "generate_chapter"]
