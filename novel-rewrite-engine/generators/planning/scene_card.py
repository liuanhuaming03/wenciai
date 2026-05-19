"""Scene card generation helpers."""

from __future__ import annotations

import json
import re
from typing import Callable

from generators.planning.source_progress import format_source_progress_for_prompt


_BEAT_FIELDS = (
    "beat",
    "dialogue_trigger",
    "physical_detail",
    "consequence",
    "hook",
    "beat_budget",
    "beat_function",
)


def _generation_default(get_config: Callable[[str, object], object], key: str) -> str:
    defaults = get_config("generation_defaults", {}) or {}
    return str(defaults.get(key, "") or "")


def _configured_chapter(get_config: Callable[[str, object], object], key: str) -> int:
    try:
        return int(get_config(f"commercial_structure.{key}", 0) or 0)
    except Exception:
        return 0


def _is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, (list, tuple, dict, set)):
        return not value
    text = str(value).strip()
    return text == "" or text == "0"


def _clean_text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _chapter_function(ch: dict, get_config: Callable[[str, object], object]) -> str:
    return (
        _clean_text((ch or {}).get("chapter_function"))
        or _clean_text((ch or {}).get("function"))
        or _generation_default(get_config, "fallback_beat_function")
        or "剧情推进"
    )


def _chapter_hook(ch: dict) -> str:
    return _clean_text((ch or {}).get("hook"))


def _chapter_plot(ch: dict) -> str:
    return _clean_text((ch or {}).get("plot"))


def _split_plot_units(text: str) -> list[str]:
    parts = [item.strip(" ，。！？；;、") for item in re.split(r"[。！？；;]\s*", text or "") if item.strip()]
    if len(parts) <= 1:
        parts = [item.strip(" ，。！？；;、") for item in re.split(r"[，,]\s*", text or "") if item.strip()]
    return [item for item in parts if item]


def _chapter_units(ch: dict) -> list[str]:
    units: list[str] = []
    for key in ("key_events", "scene_list", "evidence_list"):
        for item in (ch or {}).get(key, []) or []:
            text = _clean_text(item)
            if text and text not in units:
                units.append(text)
    for item in _split_plot_units(_chapter_plot(ch)):
        if item and item not in units:
            units.append(item)
    plot = _chapter_plot(ch)
    if plot and plot not in units:
        units.append(plot)
    return units


def _target_beat_count(ch: dict) -> int:
    try:
        count = int((ch or {}).get("beat_count", 3) or 3)
    except Exception:
        count = 3
    return max(2, min(4, count))


def _fallback_opening(ch: dict, get_config: Callable[[str, object], object]) -> str:
    plot = _chapter_plot(ch)
    configured = _generation_default(get_config, "fallback_scene_opening")
    if plot:
        return plot[:90]
    return configured or "我意识到事情不对，冲突已经推到眼前。"


def _fallback_dialogue_trigger(
    unit: str,
    ch: dict,
    get_config: Callable[[str, object], object] | None = None,
) -> str:
    subject = unit or _chapter_plot(ch) or "这件事"
    template = ""
    if get_config:
        defaults = get_config("generation_defaults", {}) or {}
        template = _clean_text(defaults.get("fallback_dialogue_template"))
    template = template or "我追问：'{subject}？'"
    return template.replace("{subject}", subject)


def _fallback_physical_detail(index: int, get_config: Callable[[str, object], object] | None = None) -> str:
    details = []
    if get_config:
        defaults = get_config("generation_defaults", {}) or {}
        raw_details = defaults.get("fallback_physical_details", [])
        if isinstance(raw_details, list):
            details = [_clean_text(item) for item in raw_details if _clean_text(item)]
    if not details:
        details = [
            "我停住动作，等对方给出解释。",
            "我把当前证据摆到明处。",
            "我没有接话，让现场安静下来。",
            "我确认下一步决定，不再顺着对方的话走。",
        ]
    return details[index % len(details)]


def _fallback_consequence(ch: dict, get_config: Callable[[str, object], object]) -> str:
    function = _chapter_function(ch, get_config)
    if any(word in function for word in ("证据", "调查", "取证")):
        return "证据线索被推进，局势不再只停留在争吵。"
    if any(word in function for word in ("反击", "对峙", "冲突")):
        return "双方矛盾当场升级，我不再被动忍让。"
    if any(word in function for word in ("收束", "结局", "清算", "追责")):
        return "旧关系被切断，后果开始落到对方身上。"
    return "本章冲突继续推进，我做出下一步决定。"


def _fallback_hook(
    ch: dict,
    index: int,
    total: int,
    get_config: Callable[[str, object], object] | None = None,
) -> str:
    hook = _chapter_hook(ch)
    if hook:
        return hook
    defaults = get_config("generation_defaults", {}) if get_config else {}
    if index >= total - 1:
        return _clean_text(defaults.get("fallback_hook_final")) or "新的结果很快就会出现。"
    return _clean_text(defaults.get("fallback_hook_continue")) or "这件事还会继续往前推。"


def _source_scene_blocks(ch: dict, source_progress_context: dict | None = None) -> list[dict]:
    context = source_progress_context if isinstance(source_progress_context, dict) else (ch or {}).get("source_progress_context")
    if not isinstance(context, dict):
        return []
    blocks = context.get("source_scene_blocks") or []
    return [item for item in blocks if isinstance(item, dict) and _clean_text(item.get("plot_window"))]


def _source_block_to_beat(block: dict, ch: dict, get_config: Callable[[str, object], object], index: int, total: int) -> dict:
    dialogue = [
        _clean_text(item)
        for item in (block.get("dialogue_excerpts") or [])
        if _clean_text(item)
    ]
    actions = [
        _clean_text(item)
        for item in (block.get("action_excerpts") or [])
        if _clean_text(item)
    ]
    results = [
        _clean_text(item)
        for item in (block.get("result_excerpts") or [])
        if _clean_text(item)
    ]
    function = (
        _clean_text(block.get("beat_function"))
        or _clean_text(block.get("scene_function"))
        or _chapter_function(ch, get_config)
    )
    plot_window = _clean_text(block.get("beat")) or _clean_text(block.get("plot_window"))
    return {
        "beat": plot_window,
        "dialogue_trigger": dialogue[0] if dialogue else _fallback_dialogue_trigger(plot_window, ch, get_config),
        "physical_detail": actions[0] if actions else _fallback_physical_detail(index, get_config),
        "consequence": results[0] if results else _fallback_consequence(ch, get_config),
        "hook": results[-1] if results else _fallback_hook(ch, index, total, get_config),
        "beat_budget": "260",
        "beat_function": function,
    }


def _source_block_to_scene(
    block: dict,
    ch: dict,
    get_config: Callable[[str, object], object],
    *,
    scene_index: int,
    beat_start_index: int,
    total_beats: int,
) -> tuple[dict, list[dict]]:
    raw_beats = [item for item in (block.get("beats") or []) if isinstance(item, dict)]
    if not raw_beats:
        raw_beats = [block]
    beats = [
        _source_block_to_beat(item, ch, get_config, beat_start_index + idx, total_beats)
        for idx, item in enumerate(raw_beats)
    ]
    scene_title = _clean_text(block.get("scene_title")) or f"场面{scene_index}"
    scene_window = _clean_text(block.get("plot_window")) or (beats[0]["beat"] if beats else "")
    scene = {
        "scene": scene_title,
        "scene_function": _clean_text(block.get("scene_function")) or _chapter_function(ch, get_config),
        "scene_goal": _clean_text(block.get("scene_goal")) or _fallback_consequence(ch, get_config),
        "scene_window": scene_window,
        "anchors": [
            _clean_text(item)
            for item in (block.get("anchors") or [])
            if _clean_text(item)
        ][:4],
        "beats": beats,
        "scene_hook": (beats[-1]["hook"] if beats else "") or _chapter_hook(ch),
    }
    return scene, beats


def build_source_scene_card(ch: dict, get_config: Callable[[str, object], object], source_progress_context: dict | None = None) -> dict:
    """Build a scene card directly from source scene blocks when source progression is available."""
    blocks = _source_scene_blocks(ch, source_progress_context)
    if not blocks:
        return {}
    total_beats = sum(
        len([item for item in (block.get("beats") or []) if isinstance(item, dict)]) or 1
        for block in blocks
    )
    scenes: list[dict] = []
    beats: list[dict] = []
    beat_index = 0
    for scene_index, block in enumerate(blocks, 1):
        scene, scene_beats = _source_block_to_scene(
            block,
            ch,
            get_config,
            scene_index=scene_index,
            beat_start_index=beat_index,
            total_beats=max(1, total_beats),
        )
        scenes.append(scene)
        beats.extend(scene_beats)
        beat_index += len(scene_beats)
    return {
        "opening": scenes[0]["scene_window"] or beats[0]["beat"],
        "scenes": scenes,
        "beats": beats,
        "chapter_end_hook": beats[-1]["hook"] or _chapter_hook(ch),
        "_scene_card_quality": {
            "valid": True,
            "issues": [],
            "blank_fields_after_normalize": [],
            "fallback_filled_fields": ["source_scene_blocks"],
            "initial_valid": True,
            "initial_issues": [],
            "initial_blank_fields": [],
            "repaired_by_llm": False,
            "issue_count": 0,
            "source_scene_block_count": len(blocks),
            "source_scene_count": len(scenes),
            "source_scene_beat_count": len(beats),
        },
    }


def build_fallback_scene_card(ch: dict, get_config: Callable[[str, object], object]) -> dict:
    """Build a complete local scene card when the model returns unusable content."""
    units = _chapter_units(ch)
    count = _target_beat_count(ch)
    if not units:
        units = [_fallback_opening(ch, get_config)]
    while len(units) < count:
        units.append(units[-1])

    beats = []
    for idx, unit in enumerate(units[:count]):
        beats.append({
            "beat": unit,
            "dialogue_trigger": _fallback_dialogue_trigger(unit, ch, get_config),
            "physical_detail": _fallback_physical_detail(idx, get_config),
            "consequence": _fallback_consequence(ch, get_config),
            "hook": _fallback_hook(ch, idx, count, get_config),
            "beat_budget": "280",
            "beat_function": _chapter_function(ch, get_config),
        })
    return {
        "opening": _fallback_opening(ch, get_config),
        "beats": beats,
        "chapter_end_hook": _chapter_hook(ch) or beats[-1]["hook"],
        "_scene_card_quality": {
            "valid": True,
            "issues": [],
            "blank_fields_after_normalize": [],
            "fallback_filled_fields": ["full_scene_card"],
            "initial_valid": False,
            "initial_issues": ["fallback_scene_card"],
            "initial_blank_fields": [],
            "repaired_by_llm": False,
            "issue_count": 1,
        },
    }


def _validate_scene_card(card: dict, ch: dict) -> dict:
    issues = []
    if not isinstance(card, dict):
        return {"valid": False, "issues": ["scene_card_not_object"], "blank_fields": []}
    blank_fields = []
    if _is_blank(card.get("opening")):
        blank_fields.append("opening")
    beats = card.get("beats")
    if not isinstance(beats, list) or not beats:
        issues.append("beats_missing")
    elif len([item for item in beats if isinstance(item, dict) and not _is_blank(item.get("beat"))]) < min(2, _target_beat_count(ch)):
        issues.append("beats_too_few")
    for idx, item in enumerate(beats or []):
        if not isinstance(item, dict):
            issues.append(f"beats[{idx}]_not_object")
            continue
        for field in _BEAT_FIELDS:
            if _is_blank(item.get(field)):
                blank_fields.append(f"beats[{idx}].{field}")
    if _is_blank(card.get("chapter_end_hook")) and _is_blank(_chapter_hook(ch)):
        blank_fields.append("chapter_end_hook")
    valid = not issues and not blank_fields
    return {"valid": valid, "issues": issues, "blank_fields": blank_fields}


def _normalize_scene_card(card: dict, ch: dict, get_config: Callable[[str, object], object]) -> dict:
    fallback = build_fallback_scene_card(ch, get_config)
    source = card if isinstance(card, dict) else {}
    normalized = {
        "opening": _clean_text(source.get("opening")) or fallback["opening"],
        "beats": [],
        "chapter_end_hook": _clean_text(source.get("chapter_end_hook")),
    }

    source_beats = [item for item in (source.get("beats") or []) if isinstance(item, dict)]
    target_count = max(_target_beat_count(ch), min(len(source_beats), 4), 2)
    fallback_beats = fallback["beats"]
    while len(source_beats) < target_count:
        source_beats.append({})

    filled_fields = []
    for idx, item in enumerate(source_beats[:target_count]):
        fb = fallback_beats[idx % len(fallback_beats)]
        beat = {}
        for field in _BEAT_FIELDS:
            value = item.get(field)
            if _is_blank(value):
                value = fb.get(field, "")
                filled_fields.append(f"beats[{idx}].{field}")
            beat[field] = _clean_text(value)
        normalized["beats"].append(beat)

    if not normalized["chapter_end_hook"]:
        normalized["chapter_end_hook"] = _chapter_hook(ch) or normalized["beats"][-1]["hook"]
        filled_fields.append("chapter_end_hook")

    if not _clean_text(source.get("opening")):
        filled_fields.append("opening")

    quality = _validate_scene_card(normalized, ch)
    normalized["_scene_card_quality"] = {
        "valid": bool(quality.get("valid")),
        "issues": quality.get("issues", []),
        "blank_fields_after_normalize": quality.get("blank_fields", []),
        "fallback_filled_fields": sorted(set(filled_fields)),
    }
    return normalized


def _repair_incomplete_scene_card(
    card: dict,
    ch: dict,
    model: str,
    *,
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    fmt: str,
    temperatures: dict,
) -> dict:
    repair_prompt = "\n".join([
        "下面的场景卡 JSON 格式基本正确，但字段不完整。",
        "请只补齐空字段，不改变本章剧情，不提前写后文章节信息。",
        "必须输出合法 JSON，结构严格符合输出格式。",
        f"本章剧情：{_chapter_plot(ch)}",
        f"本章情绪：{_clean_text((ch or {}).get('emotion'))}",
        f"本章钩子：{_chapter_hook(ch)}",
        f"本章功能：{_clean_text((ch or {}).get('chapter_function') or (ch or {}).get('function'))}",
        f"当前场景卡：{json.dumps(card, ensure_ascii=False)}",
        f"输出格式：{fmt}",
    ])
    raw = llm(
        "你是短篇爽文场景卡修复器。只输出合法 JSON。",
        repair_prompt,
        model=model,
        max_tokens=900,
        temperature=min(float(temperatures.get("json_repair", 0.1) or 0.1), 0.2),
    )
    parsed = parse_json(raw, {})
    return parsed if isinstance(parsed, dict) else card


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
    source_progress_context: dict | None = None,
) -> dict:
    source_card = build_source_scene_card(ch, get_config, source_progress_context)
    if source_card:
        return source_card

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
        format_source_progress_for_prompt(source_progress_context or (ch or {}).get("source_progress_context")),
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
    if not isinstance(parsed, dict):
        parsed = build_fallback_scene_card(ch, get_config)

    initial_quality = _validate_scene_card(parsed, ch)
    repaired_by_llm = False
    if not initial_quality["valid"]:
        try:
            repaired = _repair_incomplete_scene_card(
                parsed,
                ch,
                model,
                llm=llm,
                parse_json=parse_json,
                fmt=fmt,
                temperatures=temperatures,
            )
            if isinstance(repaired, dict):
                parsed = repaired
                repaired_by_llm = True
        except Exception:
            repaired_by_llm = False

    normalized = _normalize_scene_card(parsed, ch, get_config)
    quality = normalized.get("_scene_card_quality", {})
    quality["initial_valid"] = bool(initial_quality.get("valid"))
    quality["initial_issues"] = initial_quality.get("issues", [])
    quality["initial_blank_fields"] = initial_quality.get("blank_fields", [])
    quality["repaired_by_llm"] = repaired_by_llm
    quality["issue_count"] = len(quality.get("initial_issues", [])) + len(quality.get("initial_blank_fields", []))
    normalized["_scene_card_quality"] = quality
    return normalized


__all__ = ["build_fallback_scene_card", "build_scene_card"]
