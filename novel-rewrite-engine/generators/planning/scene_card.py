"""Four-axis scene-card planning helpers.

The scene card is a structural plan, not prose. It asks the LLM to split
the current chapter by reality layer, time anchor, physical space, and medium,
then nests beats under each scene for the chapter writer.
"""

from __future__ import annotations

import json
import re
from typing import Callable

from generators.outline_schema import parse_outline_book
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

_SCENE_FIELDS = (
    "scene_id",
    "reality_layer",
    "time_anchor",
    "space",
    "medium",
    "split_reason",
    "scene_purpose",
    "entry",
    "exit",
    "scene_budget",
)

_OPTIONAL_BEAT_FIELDS = {"physical_detail"}

_ATMOSPHERE_FORBIDDEN_RE = re.compile(
    r"(窗外|窗边|车窗外|夜色|天色|灯光|水晶灯|指示灯|城市的灯|"
    r"地板|地毯|茶几|客厅里|玄关|沙发|月光|风声|雨声|"
    r"沉沉|昏暗|幽幽|晃得人眼晕|冰冷的碎片|碎片|巨石|缝隙|命运|这一刻|从此|"
    r"终于被|压了我|像[^。！？；]{0,14}(?:碎片|冰|夜色|灯光|地板|巨石|缝隙))"
)

_GENERIC_SCENE_RE = re.compile(
    r"^(关系钩子|悬念钩子|情绪钩子|现场钩子|关系升级|冲突推进|剧情推进|"
    r"本章冲突继续推进|初步怀疑|真相揭露)$"
)

_GENERIC_ACTION_RE = re.compile(
    r"(我停住动作|我把当前证据摆到明处|我没有接话，让现场安静下来|"
    r"我确认下一步决定|等对方给出解释|让现场安静下来)"
)

_GENERIC_SPLIT_REASON_RE = re.compile(r"^(场景变化|自然过渡|推动情节|剧情需要|切换场景|承接上文)$")
_SPLIT_REASON_AXIS_RE = re.compile(r"(首场|现实层级轴?|时间轴?|空间轴?|媒介轴?)")

_REALITY_LAYER_VALUES = {"当下现实", "回忆", "想象·假设"}
_MEDIUM_HINTS = {
    "电话": ("电话", "来电", "拨通", "接通", "挂断", "通话"),
    "短信·聊天": ("短信", "微信", "聊天", "消息", "群聊"),
    "社交平台·帖子": ("朋友圈", "微博", "帖子", "社交平台", "动态", "评论区"),
    "文件·合同": ("协议", "合同", "报告", "文件", "病历", "账单"),
    "监控·录音": ("监控", "录音", "录像"),
}

def _normalize_reality_layer(value: object) -> str:
    text = _clean_text(value)
    aliases = {
        "现实": "当下现实",
        "当前现实": "当下现实",
        "现实层": "当下现实",
        "内心补充": "当下现实",
        "虚拟回忆": "回忆",
        "假设": "想象·假设",
        "想象": "想象·假设",
    }
    text = aliases.get(text, text)
    return text if text in _REALITY_LAYER_VALUES else "当下现实"


def _infer_medium(text: object, fallback: str = "面对面") -> str:
    raw = _clean_text(text)
    for medium, hints in _MEDIUM_HINTS.items():
        if any(hint in raw for hint in hints):
            return medium
    return fallback


def _scene_axis_tuple(scene: dict) -> tuple[str, str, str, str]:
    return (
        _normalize_reality_layer(scene.get("reality_layer")),
        _clean_text(scene.get("time_anchor")),
        _clean_text(scene.get("space")),
        _clean_text(scene.get("medium")),
    )


def _is_continuity_time_anchor(value: object) -> bool:
    text = _clean_text(value)
    if not text:
        return True
    return bool(re.search(r"(紧接|继续|同一|当前|当下|接着|随后|随即|马上|立刻|刚才|上一场|s\d+)", text, re.I))


def _axis_diff(prev_scene: dict | None, scene: dict) -> list[str]:
    if not prev_scene:
        return ["首场"]
    prev = _scene_axis_tuple(prev_scene)
    cur = _scene_axis_tuple(scene)
    labels = ["现实层级轴", "时间轴", "空间轴", "媒介轴"]
    diffs: list[str] = []
    for label, old, new in zip(labels, prev, cur):
        if not old or not new or old == new:
            continue
        if label == "时间轴" and (_is_continuity_time_anchor(old) or _is_continuity_time_anchor(new)):
            continue
        diffs.append(label)
    return diffs


def _split_reason_fallback(scene_idx: int, scene: dict, ch: dict, prev_scene: dict | None = None) -> str:
    if scene_idx == 0:
        return "首场，承担开场冲突切入。"
    diffs = _axis_diff(prev_scene, scene)
    if diffs:
        return f"命中{'＋'.join(diffs)}：四轴取值相对上一场发生变化，形成必要切分。"
    text = _chapter_plot(ch)
    if any(word in text for word in ("回忆", "上一世", "前世", "想起")):
        return "命中现实层级轴：由当下现实切入回忆或想象信息，形成必要切分。"
    if any(word in text for word in ("电话", "消息", "帖子", "协议", "录音", "监控")):
        return "命中媒介轴：信息载体相对上一场发生变化，形成必要切分。"
    return "命中时间轴：叙事时间锚点相对上一场发生变化，形成必要切分。"


def _generation_default(get_config: Callable[[str, object], object], key: str) -> str:
    defaults = get_config("generation_defaults", {}) or {}
    return str(defaults.get(key, "") or "")


def _configured_chapter(get_config: Callable[[str, object], object], key: str) -> int:
    try:
        return int(get_config(f"commercial_structure.{key}", 0) or 0)
    except Exception:
        return 0


def _json_list(value: object) -> str:
    items = []
    if isinstance(value, list):
        items = value
    elif isinstance(value, tuple):
        items = list(value)
    elif value not in (None, "", {}):
        items = [value]
    return json.dumps(items, ensure_ascii=False)


def _field_text(value: object) -> str:
    if isinstance(value, list):
        return "、".join(str(item).strip() for item in value if str(item).strip())
    return _clean_text(value)


def _format_scene_card_template_prompt(
    outline: str,
    ch: dict,
    prev_summary: dict,
    *,
    template: str | None = None,
    source_progress: str,
    target: str,
    chapter_no: int,
    paywall_chapter: int,
    fmt: str,
) -> str:
    replacements = {
        "__OUTLINE__": str(outline or "").strip(),
        "__CHAPTER_NO__": str(chapter_no),
        "__IS_FIRST_CHAPTER__": str(chapter_no == 1).lower(),
        "__IS_PAYWALL_CHAPTER__": str(chapter_no == paywall_chapter).lower(),
        "__STAGE__": _clean_text((ch or {}).get("stage", "")),
        "__STAGE_LABEL__": _clean_text((ch or {}).get("stage_label", "")),
        "__PLOT__": _chapter_plot(ch),
        "__ARTICLE_EMOTION__": _field_text((ch or {}).get("article_emotion", "")),
        "__READER_EMOTION__": _field_text((ch or {}).get("reader_emotion", "")),
        "__PACING__": _clean_text((ch or {}).get("pacing", "")),
        "__TARGET_WORDS__": target,
        "__SOURCE_PROGRESS__": source_progress or "（无）",
        "__PREV_SUMMARY__": json.dumps(prev_summary, ensure_ascii=False),
        "__FORMAT__": fmt,
    }
    prompt = str(template or "").strip()
    if not prompt:
        raise ValueError("scene_card_prompt is missing from generator config")
    for token, value in replacements.items():
        prompt = prompt.replace(token, value)
    return prompt


def _format_scene_card_prompt(
    outline: str,
    ch: dict,
    prev_summary: dict,
    *,
    get_config: Callable[[str, object], object],
    source_progress_context: dict | None,
    target_words: int | None,
    fmt: str,
) -> str:
    chapter_no = int((ch or {}).get("chapter", 0) or 0)
    paywall_chapter = _configured_chapter(get_config, "paywall_chapter")
    source_progress = format_source_progress_for_prompt(
        source_progress_context or (ch or {}).get("source_progress_context"),
        get_config=get_config,
    )
    target = str(target_words or "").strip() or "本章预算"
    template = get_config("scene_card_prompt", "") or ""
    return _format_scene_card_template_prompt(
        outline,
        ch,
        prev_summary,
        template=str(template),
        source_progress=source_progress,
        target=target,
        chapter_no=chapter_no,
        paywall_chapter=paywall_chapter,
        fmt=fmt,
    )


def _is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, (list, tuple, dict, set)):
        return not value
    text = str(value).strip()
    return text == "" or text == "0"


def _clean_text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _parse_budget_chars(value: object) -> int:
    text = _clean_text(value)
    match = re.search(r"(\d{2,5})", text)
    return int(match.group(1)) if match else 0


def _format_budget_chars(value: int) -> str:
    return f"约{max(0, int(value))}字"


def _target_scene_card_words(target_words: int | None, get_config: Callable[[str, object], object]) -> int:
    try:
        target = int(target_words or 0)
    except Exception:
        target = 0
    try:
        chapter_min = int(get_config("word_count.chapter_min", 800) or 800)
    except Exception:
        chapter_min = 800
    try:
        chapter_max = int(get_config("word_count.chapter_max", 1200) or 1200)
    except Exception:
        chapter_max = 1200
    if chapter_max < chapter_min:
        chapter_min, chapter_max = chapter_max, chapter_min
    if target <= 0:
        target = (chapter_min + chapter_max) // 2
    return max(chapter_min, min(chapter_max, target))


def _distribute_total(total: int, count: int, *, min_each: int = 0) -> list[int]:
    count = max(0, int(count))
    total = max(0, int(total))
    if count <= 0:
        return []
    if total <= 0:
        return [0] * count
    if min_each * count > total:
        min_each = max(0, total // count)
    values = [min_each] * count
    remaining = total - min_each * count
    base, extra = divmod(remaining, count)
    for idx in range(count):
        values[idx] += base + (1 if idx < extra else 0)
    return values


def _apply_word_budget_plan(card: dict, target_words: int | None, get_config: Callable[[str, object], object]) -> dict:
    """Attach a deterministic scene/beat word plan so writing can follow it."""
    if not isinstance(card, dict):
        return card
    scenes = [scene for scene in (card.get("scenes") or []) if isinstance(scene, dict)]
    if not scenes:
        return card
    total_target = _target_scene_card_words(target_words, get_config)

    existing_scene = [_parse_budget_chars(scene.get("scene_budget")) for scene in scenes]
    if sum(existing_scene) > 0:
        weights = [value if value > 0 else 1 for value in existing_scene]
        weight_sum = max(1, sum(weights))
        scene_budgets = [max(0, round(total_target * value / weight_sum)) for value in weights]
        delta = total_target - sum(scene_budgets)
        if scene_budgets:
            scene_budgets[-1] += delta
    else:
        scene_budgets = _distribute_total(total_target, len(scenes), min_each=120)

    for scene_idx, scene in enumerate(scenes):
        scene_budget = max(0, scene_budgets[scene_idx] if scene_idx < len(scene_budgets) else 0)
        scene["scene_budget"] = _format_budget_chars(scene_budget)
        beats = [beat for beat in (scene.get("beats") or []) if isinstance(beat, dict)]
        if not beats:
            continue
        existing_beat = [_parse_budget_chars(beat.get("beat_budget")) for beat in beats]
        if sum(existing_beat) > 0:
            weights = [value if value > 0 else 1 for value in existing_beat]
            weight_sum = max(1, sum(weights))
            beat_budgets = [max(0, round(scene_budget * value / weight_sum)) for value in weights]
            delta = scene_budget - sum(beat_budgets)
            if beat_budgets:
                beat_budgets[-1] += delta
        else:
            beat_budgets = _distribute_total(scene_budget, len(beats), min_each=80)
        for beat_idx, beat in enumerate(beats):
            beat["beat_budget"] = _format_budget_chars(beat_budgets[beat_idx] if beat_idx < len(beat_budgets) else 0)
    card["word_budget_plan"] = {
        "target": _format_budget_chars(total_target),
        "chapter_min": int(get_config("word_count.chapter_min", 800) or 800),
        "chapter_max": int(get_config("word_count.chapter_max", 1200) or 1200),
        "scene_count": len(scenes),
    }
    return card


def _has_atmosphere_or_literary_closure(value: object) -> bool:
    return bool(_ATMOSPHERE_FORBIDDEN_RE.search(_clean_text(value)))


def _is_generic_scene_text(value: object) -> bool:
    text = _clean_text(value)
    return not text or bool(_GENERIC_SCENE_RE.search(text))


def _is_generic_action(value: object) -> bool:
    return bool(_GENERIC_ACTION_RE.search(_clean_text(value)))


def _event_hook_fallback(ch: dict, beats: list[dict] | None = None) -> str:
    """Return an action/info hook when the model gives atmosphere-only closure."""
    plot = _chapter_plot(ch)
    if any(word in plot for word in ("电话", "联系", "拨通", "打给", "致电")):
        return "我没有再等裴文灯回头，直接拨通了那个能改变局面的电话。"
    if any(word in plot for word in ("协议", "离婚", "签字")):
        return "我把协议收进包里，决定让下一步结果直接落到他面前。"
    if any(word in plot for word in ("证据", "截图", "录音", "监控", "转账", "报告")):
        return "我把证据保存好，按下了发送键。"
    if beats:
        for beat in reversed(beats):
            hook = _clean_text((beat or {}).get("hook"))
            if hook and not _has_atmosphere_or_literary_closure(hook):
                return hook
    return "我把下一步决定落下去，等着对方亲口给出解释。"


def _chapter_purpose(ch: dict, get_config: Callable[[str, object], object]) -> str:
    stage_label = _clean_text((ch or {}).get("stage_label"))
    if stage_label:
        return stage_label
    units = _chapter_units(ch)
    if units:
        return units[0]
    return _generation_default(get_config, "fallback_beat_function") or "本章冲突推进"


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
    for item in _split_plot_units(_chapter_plot(ch)):
        if item and item not in units:
            units.append(item)
    plot = _chapter_plot(ch)
    if plot and plot not in units:
        units.append(plot)
    return units


def _outline_guardrails(outline: str, *, max_chars: int = 420) -> str:
    """Build a concise global guardrail without passing the full chapter outline."""
    try:
        payload = parse_outline_book(outline or "", "runtime_outline.txt")
    except Exception:
        payload = {}
    lines = []
    for label, key in [
        ("题材", "original_genre"),
        ("核心冲突", "core_conflict"),
        ("主角", "protagonist_profile"),
        ("结局边界", "ending"),
    ]:
        value = _clean_text(payload.get(key, "") if isinstance(payload, dict) else "")
        if value:
            lines.append(f"{label}：{value}")
    relations = []
    for item in (payload.get("core_relationships", []) if isinstance(payload, dict) else []) or []:
        if not isinstance(item, dict):
            continue
        text = " × ".join(_clean_text(item.get(key, "")) for key in ("source", "target") if _clean_text(item.get(key, "")))
        relation = _clean_text(item.get("relation", ""))
        if text and relation:
            relations.append(f"{text}：{relation}")
        elif text:
            relations.append(text)
        if len(relations) >= 3:
            break
    if relations:
        lines.append("人物关系：" + "；".join(relations))
    text = "\n".join(lines).strip()
    if not text:
        text = _clean_text(outline)[:max_chars]
    return text[:max_chars] or "（无）"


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
    function = _chapter_purpose(ch, get_config)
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
        or _chapter_purpose(ch, get_config)
    )
    plot_window = _clean_text(block.get("beat")) or _clean_text(block.get("plot_window"))
    return {
        "beat": plot_window,
        "dialogue_trigger": dialogue[0] if dialogue else _fallback_dialogue_trigger(plot_window, ch, get_config),
        "physical_detail": actions[0] if actions else _fallback_physical_detail(index, get_config),
        "consequence": results[0] if results else _fallback_consequence(ch, get_config),
        "hook": results[-1] if results else _fallback_hook(ch, index, total, get_config),
        "beat_budget": "120字",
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
    medium = _clean_text(block.get("medium")) or _infer_medium(scene_window)
    reality_layer = _normalize_reality_layer(block.get("reality_layer") or ("回忆" if any(word in scene_window for word in ("上一世", "前世", "想起")) else "当下现实"))
    time_anchor = _clean_text(block.get("time_anchor")) or ("过去前史" if reality_layer == "回忆" else "当下")
    space = _clean_text(block.get("space")) or "同地点"
    scene = {
        "scene_id": _clean_text(block.get("scene_id")) or f"s{scene_index}",
        "scene": scene_title,
        "reality_layer": reality_layer,
        "time_anchor": time_anchor,
        "space": space,
        "medium": medium,
        "split_reason": _clean_text(block.get("split_reason")) or _split_reason_fallback(
            scene_index - 1,
            {"reality_layer": reality_layer, "time_anchor": time_anchor, "space": space, "medium": medium},
            ch,
        ),
        "scene_purpose": _clean_text(block.get("scene_purpose")) or _clean_text(block.get("scene_function")) or _chapter_purpose(ch, get_config),
        "scene_budget": _clean_text(block.get("scene_budget")),
        "scene_window": scene_window,
        "entry": _clean_text(block.get("entry")) or scene_window,
        "exit": _clean_text(block.get("exit")) or (beats[-1]["beat"] if beats else scene_window),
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
        scene["reality_layer"] = _normalize_reality_layer(scene.get("reality_layer"))
        if _is_blank(scene.get("split_reason")) or _GENERIC_SPLIT_REASON_RE.search(_clean_text(scene.get("split_reason"))):
            scene["split_reason"] = _split_reason_fallback(scene_index - 1, scene, ch, scenes[-1] if scenes else None)
        scenes.append(scene)
        beats.extend(scene_beats)
        beat_index += len(scene_beats)
    card = {
        "opening": scenes[0]["scene_window"] or beats[0]["beat"],
        "scenes": scenes,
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
    return _apply_word_budget_plan(card, None, get_config)


def build_fallback_scene_card(ch: dict, get_config: Callable[[str, object], object]) -> dict:
    """Build a complete local scene card when the model returns unusable content."""
    units = _chapter_units(ch)
    if not units:
        units = [_fallback_opening(ch, get_config)]
    count = max(1, min(5, len(units)))
    while len(units) < count:
        units.append(units[-1])

    beats = []
    scenes = []
    for idx, unit in enumerate(units[:count]):
        beat = {
            "beat": unit,
            "dialogue_trigger": _fallback_dialogue_trigger(unit, ch, get_config),
            "physical_detail": _fallback_physical_detail(idx, get_config),
            "consequence": _fallback_consequence(ch, get_config),
            "hook": _fallback_hook(ch, idx, count, get_config),
            "beat_budget": "120字",
            "beat_function": _chapter_purpose(ch, get_config),
        }
        beats.append(beat)
        scenes.append({
            "scene_id": f"s{idx + 1}",
            "scene": f"场景{idx + 1}",
            "reality_layer": "当下现实",
            "time_anchor": "当下",
            "space": "同地点",
            "medium": _infer_medium(unit),
            "split_reason": _split_reason_fallback(idx, {"reality_layer": "当下现实", "time_anchor": "当下", "space": "同地点", "medium": _infer_medium(unit)}, ch, scenes[-1] if scenes else None),
            "scene_purpose": _chapter_purpose(ch, get_config),
            "scene_budget": "",
            "scene_window": unit,
            "entry": unit,
            "exit": beat["hook"],
            "anchors": [unit],
            "beats": [beat],
            "scene_hook": beat["hook"],
        })
    card = {
        "opening": _fallback_opening(ch, get_config),
        "scenes": scenes,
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
    return _apply_word_budget_plan(card, None, get_config)


def _validate_scene_card(card: dict, ch: dict) -> dict:
    issues = []
    if not isinstance(card, dict):
        return {"valid": False, "issues": ["scene_card_not_object"], "blank_fields": []}
    blank_fields = []
    if _is_blank(card.get("opening")):
        blank_fields.append("opening")
    scenes = card.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        issues.append("scenes_missing")
    for scene_idx, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            issues.append(f"scenes[{scene_idx}]_not_object")
            continue
        for field in _SCENE_FIELDS:
            if _is_blank(scene.get(field)):
                blank_fields.append(f"scenes[{scene_idx}].{field}")
        if _clean_text(scene.get("reality_layer")) != _normalize_reality_layer(scene.get("reality_layer")):
            issues.append(f"scenes[{scene_idx}].reality_layer_invalid")
        if scene_idx > 0 and isinstance(scenes[scene_idx - 1], dict) and not _axis_diff(scenes[scene_idx - 1], scene):
            issues.append(f"scenes[{scene_idx}].four_axes_unchanged_from_previous")
        split_reason = _clean_text(scene.get("split_reason"))
        if split_reason and (_GENERIC_SPLIT_REASON_RE.search(split_reason) or not _SPLIT_REASON_AXIS_RE.search(split_reason)):
            issues.append(f"scenes[{scene_idx}].split_reason_generic")
        if _is_generic_scene_text(scene.get("entry")):
            issues.append(f"scenes[{scene_idx}].entry_generic")
        if _is_generic_scene_text(scene.get("exit")):
            issues.append(f"scenes[{scene_idx}].exit_generic")
        if _has_atmosphere_or_literary_closure(scene.get("entry")):
            issues.append(f"scenes[{scene_idx}].entry_atmosphere_or_literary")
        if _has_atmosphere_or_literary_closure(scene.get("exit")):
            issues.append(f"scenes[{scene_idx}].exit_atmosphere_or_literary")
        scene_beats = scene.get("beats")
        if not isinstance(scene_beats, list) or not scene_beats:
            issues.append(f"scenes[{scene_idx}].beats_missing")
        for beat_idx, item in enumerate(scene_beats or []):
            if not isinstance(item, dict):
                issues.append(f"scenes[{scene_idx}].beats[{beat_idx}]_not_object")
                continue
            for field in _BEAT_FIELDS:
                if field in _OPTIONAL_BEAT_FIELDS:
                    continue
                if _is_blank(item.get(field)):
                    blank_fields.append(f"scenes[{scene_idx}].beats[{beat_idx}].{field}")
            if _is_generic_action(item.get("physical_detail")):
                issues.append(f"scenes[{scene_idx}].beats[{beat_idx}].physical_detail_generic")
            if _is_generic_scene_text(item.get("hook")):
                issues.append(f"scenes[{scene_idx}].beats[{beat_idx}].hook_generic")
            if _is_generic_scene_text(item.get("consequence")):
                issues.append(f"scenes[{scene_idx}].beats[{beat_idx}].consequence_generic")

    if isinstance(scenes, list) and len(scenes) >= 2:
        axis_tuples = {_scene_axis_tuple(scene) for scene in scenes if isinstance(scene, dict)}
        if len(axis_tuples) == 1:
            issues.append("scene_axes_not_differentiated")

    if _is_blank(card.get("chapter_end_hook")) and _is_blank(_chapter_hook(ch)):
        blank_fields.append("chapter_end_hook")
    if not _is_blank(card.get("opening")) and _has_atmosphere_or_literary_closure(card.get("opening")):
        issues.append("opening_atmosphere_or_literary")
    if not _is_blank(card.get("chapter_end_hook")) and _has_atmosphere_or_literary_closure(card.get("chapter_end_hook")):
        issues.append("chapter_end_hook_atmosphere_or_literary")
    if not _is_blank(card.get("chapter_end_hook")) and _is_generic_scene_text(card.get("chapter_end_hook")):
        issues.append("chapter_end_hook_generic")
    for scene_idx, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        for beat_idx, item in enumerate(scene.get("beats") or []):
            if not isinstance(item, dict):
                continue
            if not _is_blank(item.get("hook")) and _has_atmosphere_or_literary_closure(item.get("hook")):
                issues.append(f"scenes[{scene_idx}].beats[{beat_idx}].hook_atmosphere_or_literary")
    valid = not issues and not blank_fields
    return {"valid": valid, "issues": issues, "blank_fields": blank_fields}


def _apply_source_scene_count_check(quality: dict, card: dict, source_scene_count: int) -> dict:
    if not source_scene_count:
        return quality
    scenes = card.get("scenes") if isinstance(card, dict) else []
    scene_count = len(scenes) if isinstance(scenes, list) else 0
    if scene_count and abs(scene_count - source_scene_count) > 1:
        quality = dict(quality)
        issues = list(quality.get("issues", []) or [])
        issues.append(f"scene_count_far_from_source_blocks:{scene_count}!={source_scene_count}")
        quality["issues"] = issues
        quality["valid"] = False
    return quality


def _merge_same_axis_scenes(card: dict) -> tuple[dict, list[str]]:
    """Merge adjacent scenes that do not change any of the four scene axes."""
    source_scenes = card.get("scenes") if isinstance(card, dict) else []
    if not isinstance(source_scenes, list) or not source_scenes:
        return card, []
    merged: list[dict] = []
    merged_notes: list[str] = []
    for idx, scene in enumerate(source_scenes):
        if not isinstance(scene, dict):
            continue
        if merged and not _axis_diff(merged[-1], scene):
            prev = merged[-1]
            prev_beats = prev.setdefault("beats", [])
            cur_beats = [item for item in scene.get("beats", []) or [] if isinstance(item, dict)]
            if isinstance(prev_beats, list):
                prev_beats.extend(cur_beats)
            if _clean_text(scene.get("exit")):
                prev["exit"] = _clean_text(scene.get("exit"))
            if _clean_text(scene.get("scene_hook")):
                prev["scene_hook"] = _clean_text(scene.get("scene_hook"))
            purpose = _clean_text(scene.get("scene_purpose"))
            prev_purpose = _clean_text(prev.get("scene_purpose"))
            if purpose and purpose not in prev_purpose:
                prev["scene_purpose"] = "；".join(item for item in (prev_purpose, purpose) if item)
            merged_notes.append(f"scenes[{idx}].merged_same_four_axes")
            continue
        merged.append(scene)
    result = dict(card)
    result["scenes"] = merged
    return result, merged_notes


def _normalize_scene_card(
    card: dict,
    ch: dict,
    get_config: Callable[[str, object], object],
    target_words: int | None = None,
) -> dict:
    fallback = build_fallback_scene_card(ch, get_config)
    source = card if isinstance(card, dict) else {}
    normalized = {
        "opening": _clean_text(source.get("opening")) or fallback["opening"],
        "scenes": [],
        "chapter_end_hook": _clean_text(source.get("chapter_end_hook")),
    }
    flat_beats: list[dict] = []
    if _has_atmosphere_or_literary_closure(normalized["opening"]):
        normalized["opening"] = _fallback_opening(ch, get_config)

    source_scenes = [item for item in (source.get("scenes") or []) if isinstance(item, dict)]
    if not source_scenes:
        source_scenes = [item for item in (fallback.get("scenes") or []) if isinstance(item, dict)]
    fallback_scenes = [item for item in (fallback.get("scenes") or []) if isinstance(item, dict)]
    fallback_beats = [
        beat
        for scene in fallback_scenes
        if isinstance(scene, dict)
        for beat in (scene.get("beats") or [])
        if isinstance(beat, dict)
    ]
    filled_fields: list[str] = []

    for scene_idx, raw_scene in enumerate(source_scenes):
        fb_scene = fallback_scenes[scene_idx % len(fallback_scenes)] if fallback_scenes else {}
        raw_text_for_infer = " ".join(
            _clean_text(raw_scene.get(key))
            for key in ("scene", "scene_window", "scene_purpose", "entry", "exit", "plot_window")
            if _clean_text(raw_scene.get(key))
        )
        scene: dict[str, object] = {}
        scene["scene_id"] = _clean_text(raw_scene.get("scene_id")) or _clean_text(fb_scene.get("scene_id")) or f"s{scene_idx + 1}"
        if _is_blank(raw_scene.get("scene_id")):
            filled_fields.append(f"scenes[{scene_idx}].scene_id")

        reality_raw = raw_scene.get("reality_layer") or fb_scene.get("reality_layer")
        reality_layer = _normalize_reality_layer(
            reality_raw or ("回忆" if any(word in raw_text_for_infer for word in ("上一世", "前世", "想起", "记起")) else "当下现实")
        )
        if _clean_text(reality_raw) != reality_layer:
            filled_fields.append(f"scenes[{scene_idx}].reality_layer_normalized")
        scene["reality_layer"] = reality_layer

        time_anchor = _clean_text(raw_scene.get("time_anchor")) or _clean_text(fb_scene.get("time_anchor"))
        if not time_anchor:
            time_anchor = "过去前史" if reality_layer == "回忆" else "当下"
            filled_fields.append(f"scenes[{scene_idx}].time_anchor")
        scene["time_anchor"] = time_anchor

        space = _clean_text(raw_scene.get("space")) or _clean_text(fb_scene.get("space")) or _clean_text(raw_scene.get("space_time"))
        if not space:
            space = "同地点"
            filled_fields.append(f"scenes[{scene_idx}].space")
        scene["space"] = space

        medium = _clean_text(raw_scene.get("medium")) or _clean_text(fb_scene.get("medium"))
        if not medium:
            medium = _infer_medium(raw_text_for_infer)
            filled_fields.append(f"scenes[{scene_idx}].medium")
        scene["medium"] = medium

        split_reason = _clean_text(raw_scene.get("split_reason")) or _clean_text(fb_scene.get("split_reason"))
        if not split_reason or _GENERIC_SPLIT_REASON_RE.search(split_reason) or not _SPLIT_REASON_AXIS_RE.search(split_reason):
            split_reason = _split_reason_fallback(scene_idx, scene, ch, normalized["scenes"][-1] if normalized["scenes"] else None)
            filled_fields.append(f"scenes[{scene_idx}].split_reason_replaced")
        scene["split_reason"] = split_reason

        scene_purpose = (
            _clean_text(raw_scene.get("scene_purpose"))
            or _clean_text(fb_scene.get("scene_purpose"))
            or _clean_text(raw_scene.get("scene_goal"))
            or _clean_text(raw_scene.get("scene_function"))
            or _chapter_purpose(ch, get_config)
        )
        if not _clean_text(raw_scene.get("scene_purpose")):
            filled_fields.append(f"scenes[{scene_idx}].scene_purpose")
        scene["scene_purpose"] = scene_purpose

        scene_budget = _clean_text(raw_scene.get("scene_budget")) or _clean_text(fb_scene.get("scene_budget"))
        if not scene_budget:
            filled_fields.append(f"scenes[{scene_idx}].scene_budget")
        scene["scene_budget"] = scene_budget

        scene["scene"] = _clean_text(raw_scene.get("scene")) or _clean_text(fb_scene.get("scene")) or f"场景{scene_idx + 1}"
        scene_window = _clean_text(raw_scene.get("scene_window")) or _clean_text(raw_scene.get("plot_window")) or _clean_text(fb_scene.get("scene_window"))
        if not scene_window:
            scene_window = _clean_text(raw_scene.get("entry")) or _chapter_plot(ch)
            filled_fields.append(f"scenes[{scene_idx}].scene_window")
        scene["scene_window"] = scene_window

        entry = _clean_text(raw_scene.get("entry")) or _clean_text(fb_scene.get("entry")) or scene_window
        if not _clean_text(raw_scene.get("entry")):
            filled_fields.append(f"scenes[{scene_idx}].entry")
        scene["entry"] = entry

        exit_value = _clean_text(raw_scene.get("exit")) or _clean_text(fb_scene.get("exit"))
        if not exit_value:
            exit_value = _chapter_hook(ch) or scene_window
            filled_fields.append(f"scenes[{scene_idx}].exit")
        scene["exit"] = exit_value

        scene["scene_hook"] = _clean_text(raw_scene.get("scene_hook")) or _clean_text(fb_scene.get("scene_hook")) or exit_value
        anchors = raw_scene.get("anchors") if isinstance(raw_scene.get("anchors"), list) else fb_scene.get("anchors", [])
        scene["anchors"] = [_clean_text(item) for item in (anchors or []) if _clean_text(item)][:4]

        raw_scene_beats = [item for item in (raw_scene.get("beats") or []) if isinstance(item, dict)]
        fb_scene_beats = [item for item in (fb_scene.get("beats") or []) if isinstance(item, dict)] or fallback_beats
        if not raw_scene_beats:
            raw_scene_beats = [{}]
        scene_beats = []
        for beat_idx, item in enumerate(raw_scene_beats):
            fb = fb_scene_beats[beat_idx % len(fb_scene_beats)] if fb_scene_beats else (fallback_beats[0] if fallback_beats else {})
            beat = {}
            for field in _BEAT_FIELDS:
                value = item.get(field)
                if field in _OPTIONAL_BEAT_FIELDS and _is_blank(value):
                    beat[field] = ""
                    continue
                if _is_blank(value):
                    value = fb.get(field, "")
                    filled_fields.append(f"scenes[{scene_idx}].beats[{beat_idx}].{field}")
                beat[field] = _clean_text(value)
            if _has_atmosphere_or_literary_closure(beat.get("hook")):
                beat["hook"] = _event_hook_fallback(ch, flat_beats + [beat])
                filled_fields.append(f"scenes[{scene_idx}].beats[{beat_idx}].hook_atmosphere_replaced")
            scene_beats.append(beat)
            flat_beats.append(beat)
        scene["beats"] = scene_beats
        if _has_atmosphere_or_literary_closure(scene.get("exit")) and scene_beats:
            scene["exit"] = scene_beats[-1]["hook"]
            filled_fields.append(f"scenes[{scene_idx}].exit_atmosphere_replaced")
        normalized["scenes"].append(scene)

    normalized, merge_notes = _merge_same_axis_scenes(normalized)
    filled_fields.extend(merge_notes)
    for idx, scene in enumerate(normalized.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        scene["scene_id"] = f"s{idx + 1}"
        if idx == 0:
            scene["split_reason"] = "首场，承担开场冲突切入。"
        elif not _axis_diff(normalized["scenes"][idx - 1], scene):
            scene["split_reason"] = _split_reason_fallback(idx, scene, ch, normalized["scenes"][idx - 1])

    if not normalized["chapter_end_hook"]:
        normalized["chapter_end_hook"] = _chapter_hook(ch) or (flat_beats[-1]["hook"] if flat_beats else fallback["chapter_end_hook"])
        filled_fields.append("chapter_end_hook")
    if _has_atmosphere_or_literary_closure(normalized["chapter_end_hook"]):
        normalized["chapter_end_hook"] = _event_hook_fallback(ch, flat_beats)
        filled_fields.append("chapter_end_hook_atmosphere_replaced")

    if not _clean_text(source.get("opening")):
        filled_fields.append("opening")

    normalized = _apply_word_budget_plan(normalized, target_words, get_config)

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
    get_config: Callable[[str, object], object],
    fmt: str,
    temperatures: dict,
) -> dict:
    repair_prompt = str(get_config("scene_card_repair_prompt", "") or "").strip()
    if not repair_prompt:
        raise ValueError("scene_card_repair_prompt is missing from generator config")
    replacements = {
        "__STAGE__": _clean_text((ch or {}).get("stage")),
        "__STAGE_LABEL__": _clean_text((ch or {}).get("stage_label")),
        "__PLOT__": _chapter_plot(ch),
        "__ARTICLE_EMOTION__": _field_text((ch or {}).get("article_emotion", "")),
        "__READER_EMOTION__": _field_text((ch or {}).get("reader_emotion", "")),
        "__PACING__": _clean_text((ch or {}).get("pacing")),
        "__SCENE_CARD__": json.dumps(card, ensure_ascii=False),
        "__FORMAT__": fmt,
    }
    for token, value in replacements.items():
        repair_prompt = repair_prompt.replace(token, value)
    repair_system = str(get_config("scene_card_repair_system_prompt", "") or "").strip()
    if not repair_system:
        raise ValueError("scene_card_repair_system_prompt is missing from generator config")
    raw = llm(
        repair_system,
        repair_prompt,
        model=model,
        max_tokens=2400,
        temperature=min(float(temperatures.get("json_repair", 0.1) or 0.1), 0.2),
    )
    parsed = parse_json(raw, {})
    return parsed if isinstance(parsed, dict) else card


def build_scene_card(
    outline: str,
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
    extra_requirement: str = "",
    humanized: bool = False,
    source_progress_context: dict | None = None,
    fewshot_examples: str = "",
    target_words: int | None = None,
    trace_callback: Callable[[dict], None] | None = None,
) -> dict:
    source_card = build_source_scene_card(ch, get_config, source_progress_context)
    source_quality = source_card.get("_scene_card_quality", {}) if isinstance(source_card, dict) else {}

    sys_prompt = get_config("scene_card_system_prompt", "") or ""
    fmt = get_config("scene_card_format", "{}") or "{}"
    prompt = _format_scene_card_prompt(
        outline,
        ch,
        prev_summary,
        get_config=get_config,
        source_progress_context=source_progress_context,
        target_words=target_words,
        fmt=fmt,
    )
    raw = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=2400,
        temperature=temperatures.get("scene_card", 0.35),
    )
    if trace_callback:
        trace_callback({
            "mode": "llm",
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "raw_response": raw,
            "source_scene_block_quality": source_quality,
        })
    parsed = parse_json(raw, {})
    json_repair_triggered = False
    if not isinstance(parsed, dict) or not parsed.get("scenes"):
        json_repair_triggered = True
        repaired = fix_json_llm(raw, fmt, model, "object")
        parsed = parse_json(repaired, {})
        if trace_callback:
            trace_callback({
                "json_repair_triggered": True,
                "repaired_response": repaired,
                "parsed_after_json_repair": parsed if isinstance(parsed, dict) else {},
            })
    if not isinstance(parsed, dict):
        parsed = build_fallback_scene_card(ch, get_config)

    source_scene_count = int(source_quality.get("source_scene_count") or source_quality.get("source_scene_block_count") or 0)
    initial_quality = _apply_source_scene_count_check(_validate_scene_card(parsed, ch), parsed, source_scene_count)
    repaired_by_llm = False
    if not initial_quality["valid"]:
        try:
            repaired = _repair_incomplete_scene_card(
                parsed,
                ch,
                model,
                llm=llm,
                parse_json=parse_json,
                get_config=get_config,
                fmt=fmt,
                temperatures=temperatures,
            )
            if isinstance(repaired, dict):
                parsed = repaired
                repaired_by_llm = True
        except Exception:
            repaired_by_llm = False

    normalized = _normalize_scene_card(parsed, ch, get_config, target_words=target_words)
    semantic_repair_triggered = False
    quality_after_normalize = normalized.get("_scene_card_quality", {})
    quality_after_normalize = _apply_source_scene_count_check(quality_after_normalize, normalized, source_scene_count)
    normalized["_scene_card_quality"] = quality_after_normalize
    if not quality_after_normalize.get("valid"):
        try:
            semantic_repaired = _repair_incomplete_scene_card(
                normalized,
                ch,
                model,
                llm=llm,
                parse_json=parse_json,
                get_config=get_config,
                fmt=fmt,
                temperatures=temperatures,
            )
            if isinstance(semantic_repaired, dict):
                parsed = semantic_repaired
                normalized = _normalize_scene_card(parsed, ch, get_config, target_words=target_words)
                semantic_repair_triggered = True
        except Exception:
            semantic_repair_triggered = False
    quality = normalized.get("_scene_card_quality", {})
    quality = _apply_source_scene_count_check(quality, normalized, source_scene_count)
    quality["initial_valid"] = bool(initial_quality.get("valid"))
    quality["initial_issues"] = initial_quality.get("issues", [])
    quality["initial_blank_fields"] = initial_quality.get("blank_fields", [])
    quality["repaired_by_llm"] = repaired_by_llm
    quality["semantic_repaired_by_llm"] = semantic_repair_triggered
    quality["issue_count"] = len(quality.get("initial_issues", [])) + len(quality.get("initial_blank_fields", []))
    normalized["_scene_card_quality"] = quality
    if trace_callback:
        trace_callback({
            "json_repair_triggered": json_repair_triggered,
            "field_repair_triggered": repaired_by_llm,
            "parsed": parsed if isinstance(parsed, dict) else {},
            "normalized": normalized,
            "quality": quality,
        })
    return normalized


__all__ = ["build_fallback_scene_card", "build_scene_card"]
