"""Scene card generation helpers."""

from __future__ import annotations

import json
import re
from typing import Callable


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


def _fallback_dialogue_trigger(unit: str, ch: dict) -> str:
    subject = unit or _chapter_plot(ch) or "这件事"
    return f"我盯着对方问：'{subject}，你打算怎么解释？'"


def _fallback_physical_detail(index: int) -> str:
    details = [
        "我把手机攥紧，屏幕边缘硌着掌心。",
        "我往前一步，把证据推到对方面前。",
        "我停在原地，没有再替对方找借口。",
        "我按亮屏幕，指尖停在报警电话上。",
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


def _fallback_hook(ch: dict, index: int, total: int) -> str:
    hook = _chapter_hook(ch)
    if hook:
        return hook
    if index >= total - 1:
        return "事情还没完，我等的就是这一刻。"
    return "我知道，真正的冲突才刚开始。"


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
            "dialogue_trigger": _fallback_dialogue_trigger(unit, ch),
            "physical_detail": _fallback_physical_detail(idx),
            "consequence": _fallback_consequence(ch, get_config),
            "hook": _fallback_hook(ch, idx, count),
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
