"""Chapter drafting helpers.

Builds the final writing prompt from the outline, current chapter fields,
scene card, RAG context, and continuity summary, then calls the selected LLM.
"""

from __future__ import annotations

import json
import re
from typing import Callable

from generators.outline_schema import parse_outline_book


def build_style_rules(*, get_config: Callable[[str, object], object]) -> str:
    rules = get_config("style_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_format_rules(
    *,
    get_config: Callable[[str, object], object],
    get_format_value: Callable[[str, object], object] | None = None,
) -> str:
    rules = get_config("format_rules", None)
    if rules is None and get_format_value is not None:
        rules = get_format_value("bestseller_format_profile.prompt_rules", [])
    rules = rules or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_context_rules(
    *,
    get_config: Callable[[str, object], object],
    get_format_value: Callable[[str, object], object] | None = None,
) -> str:
    rules = get_config("context_rules", None)
    if rules is None and get_format_value is not None:
        rules = get_format_value("context_format_rules.prompt_rules", [])
    rules = rules or []
    if rules:
        return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))
    return ""


def _clean_text(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _chapter_emotion(ch: dict) -> str:
    explicit = _clean_text((ch or {}).get("emotion"))
    if explicit:
        return explicit
    article_emotion = (ch or {}).get("article_emotion", [])
    if isinstance(article_emotion, list):
        return "|".join(str(item).strip() for item in article_emotion if str(item).strip())
    return _clean_text(article_emotion)


def _looks_incomplete_text(text: str) -> bool:
    tail = str(text or "").rstrip()
    if not tail:
        return True
    if tail.endswith(("，", ",", "、", "：", ":", "；", ";", "——")):
        return True
    balanced_tail = tail
    if tail.endswith(("”", "’", "」", "』", "】")):
        tail = tail[:-1].rstrip()
    if not tail.endswith(("。", "！", "？", "!", "?")):
        return True
    for left, right in (("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("【", "】")):
        if balanced_tail.count(left) != balanced_tail.count(right):
            return True
    return False


def _count_chars(text: str) -> int:
    return len("".join(str(text or "").split()))


def _pad_short_chapter(
    *,
    text: str,
    chapter: dict,
    chapter_min: int,
    model: str,
    sys_prompt: str,
    llm: Callable[..., str],
    get_config: Callable[[str, object], object],
    temperatures: dict,
) -> str:
    pad_prompt = str(get_config("global_pad_prompt", "") or "").strip()
    if not pad_prompt:
        return text

    current = str(text or "").strip()
    chapter_min = int(chapter_min or 0)
    if chapter_min <= 0:
        return current
    soft_target = chapter_min + min(120, max(40, chapter_min // 8))

    for _ in range(4):
        current_chars = _count_chars(current)
        if current_chars >= chapter_min:
            break
        add = min(max(soft_target - current_chars + 160, 260), 900)
        extend_prompt = (
            (
                f"当前正文仅{current_chars}字，低于最低要求{chapter_min}字。"
                "必须优先补足核心冲突、对话博弈和现场推进，禁止空泛总结。\n\n"
            )
            + pad_prompt
            .replace("{add}", str(add))
            .replace("{plot}", str((chapter or {}).get("plot", "") or ""))
            .replace("{emotion}", _chapter_emotion(chapter or {}))
            .replace("{hook}", str((chapter or {}).get("hook", "") or ""))
            .replace("{tail}", current[-1200:])
        )
        try:
            extra = llm(
                sys_prompt,
                extend_prompt,
                model=model,
                max_tokens=max(420, int(add * 2.8)),
                temperature=temperatures.get("global_pad", 0.6),
            )
        except Exception:
            break
        extra = str(extra or "").strip()
        if not extra:
            break
        grown = current.rstrip() + ("\n\n" if not current.endswith("\n") else "") + extra
        if _count_chars(grown) <= current_chars:
            break
        current = grown

    current_chars = _count_chars(current)
    if current_chars < chapter_min:
        add = min(max(chapter_min - current_chars + 240, 320), 1200)
        rewrite_prompt = (
            f"下面这章正文当前只有{current_chars}字，未达到最低要求{chapter_min}字。\n"
            "请只在不改主线事实的前提下，继续把本章核心冲突完整展开，补足到至少最低字数。"
            "优先补：对峙对话、动作反应、证据推进、局势变化；禁止总结、禁止重复前文、禁止另起新章。\n\n"
            f"[本章剧情]\n{str((chapter or {}).get('plot', '') or '').strip()}\n\n"
            f"[当前正文]\n{current[-1800:]}\n\n"
            "直接输出补写内容："
        )
        try:
            extra = llm(
                sys_prompt,
                rewrite_prompt,
                model=model,
                max_tokens=max(520, int(add * 3)),
                temperature=min(temperatures.get("global_pad", 0.6), 0.72),
            )
            extra = str(extra or "").strip()
            if extra:
                grown = current.rstrip() + ("\n\n" if not current.endswith("\n") else "") + extra
                if _count_chars(grown) > current_chars:
                    current = grown
        except Exception:
            pass
    return current


def build_outline_guardrails(outline: str, *, max_chars: int = 700) -> str:
    """Keep only global constraints for drafting; the chapter card owns chapter scope."""
    try:
        payload = parse_outline_book(outline or "", "runtime_outline.txt")
    except Exception:
        payload = {}
    lines = []
    if isinstance(payload, dict):
        for label, key in [
            ("题材", "original_genre"),
            ("核心冲突", "core_conflict"),
            ("主角画像", "protagonist_profile"),
            ("结局方向", "ending"),
        ]:
            value = _clean_text(payload.get(key, ""))
            if value:
                lines.append(f"{label}：{value}")
        relationships = []
        for item in (payload.get("core_relationships", []) or [])[:4]:
            if not isinstance(item, dict):
                continue
            source = _clean_text(item.get("source", ""))
            target = _clean_text(item.get("target", ""))
            relation = _clean_text(item.get("relation", ""))
            if source and target and relation:
                relationships.append(f"{source}×{target}：{relation}")
        if relationships:
            lines.append("核心关系：" + "；".join(relationships))
    text = "\n".join(lines).strip() or _clean_text(outline)
    return text[:max_chars] or "（无）"


def compact_scene_card_for_generation(scene_card: dict, ch: dict) -> dict:
    scenes = []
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
                "beat_budget": str(item.get("beat_budget", "") or "").strip(),
                "beat_function": str(item.get("beat_function", "") or "").strip(),
            }
            if any(beat.values()):
                scene_beats.append(beat)
        scenes.append({
            "scene_id": str(scene.get("scene_id", "") or "").strip(),
            "scene": str(scene.get("scene", "") or "").strip(),
            "reality_layer": str(scene.get("reality_layer", "") or "").strip(),
            "time_anchor": str(scene.get("time_anchor", "") or "").strip(),
            "space": str(scene.get("space", "") or "").strip(),
            "medium": str(scene.get("medium", "") or "").strip(),
            "split_reason": str(scene.get("split_reason", "") or "").strip(),
            "scene_purpose": str(scene.get("scene_purpose", "") or "").strip(),
            "scene_budget": str(scene.get("scene_budget", "") or "").strip(),
            "entry": str(scene.get("entry", "") or "").strip(),
            "exit": str(scene.get("exit", "") or "").strip(),
            "scene_window": str(scene.get("scene_window", "") or "").strip(),
            "beats": scene_beats[:4],
            "scene_hook": str(scene.get("scene_hook", "") or "").strip(),
        })
    return {
        "opening": str((scene_card or {}).get("opening", "") or "").strip(),
        "word_budget_plan": (scene_card or {}).get("word_budget_plan", {}),
        "scenes": scenes,
        "chapter_end_hook": str((scene_card or {}).get("chapter_end_hook", "") or "").strip(),
    }


def _configured_chapter(get_config: Callable[[str, object], object], key: str) -> int:
    try:
        return int(get_config(f"commercial_structure.{key}", 0) or 0)
    except Exception:
        return 0


def generate_chapter(
    outline: str,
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
    extra_requirement: str = "",
    humanized: bool = False,
    fewshot_examples: str = "",
    build_fewshot_examples: Callable[[], tuple[str, list[dict]]] | None = None,
    reference_callback: Callable[[dict], None] | None = None,
    chapter_contract: dict | None = None,
    recent_handoff: dict | None = None,
) -> str:
    last_lines = prev_summary.get("last_lines", "")
    if last_lines:
        last_template = str(get_config("writing_runtime_text.continue_last_lines_template", "{last_lines}") or "{last_lines}")
        last_block = last_template.replace("{last_lines}", last_lines)
    else:
        last_block = str(get_config("writing_runtime_text.first_chapter_last_lines", "") or "")
    paywall = get_config("chapter4_paywall_prompt", "") if is_ch4 else ""
    sys_prompt = str(get_config("generate_system_prompt", "") or "")
    template = get_config("generate_prompt", "") or ""
    rag_context = get_rag_bundle(
        outline,
        ch,
        scene_card,
        prev_summary,
        sources=outline_sources or [],
        is_ch4=is_ch4,
    )
    if not rag_context:
        rag_context = "（无）"
    final_fewshot_examples = fewshot_examples.strip()
    final_fewshot_items: list[dict] = []
    if build_fewshot_examples:
        try:
            built_examples, built_items = build_fewshot_examples()
            if str(built_examples or "").strip():
                final_fewshot_examples = str(built_examples or "").strip()
                final_fewshot_items = list(built_items or [])
        except Exception:
            final_fewshot_items = []
    scene_card_payload = compact_scene_card_for_generation(scene_card, ch)
    chapter_min = get_config("word_count.chapter_min", 800)
    chapter_max = get_config("word_count.chapter_max", 1200)
    recent_handoff_payload = recent_handoff if isinstance(recent_handoff, dict) else prev_summary
    chapter_contract_payload = chapter_contract if isinstance(chapter_contract, dict) else {}
    extra_requirement = str(extra_requirement or "").strip()
    extra_requirement_block = f"\n\n[额外要求]\n{extra_requirement}" if extra_requirement else ""
    prompt = (
        template.replace("{outline}", str(outline or "").strip())
        .replace("{plot}", ch["plot"])
        .replace("{emotion}", _chapter_emotion(ch))
        .replace("{scene_card}", json.dumps(scene_card_payload, ensure_ascii=False))
        .replace("{prev_summary}", json.dumps(prev_summary, ensure_ascii=False))
        .replace("{recent_handoff}", json.dumps(recent_handoff_payload, ensure_ascii=False))
        .replace("{chapter_contract}", json.dumps(chapter_contract_payload, ensure_ascii=False))
        .replace("{rag_context}", rag_context)
        .replace("{fewshot_examples}", final_fewshot_examples or "（无）")
        .replace("{style_rules}", build_style_rules())
        .replace("{format_rules}", build_format_rules())
        .replace("{context_rules}", build_context_rules())
        .replace("{budget}", str(budget))
        .replace("{chapter_min}", str(chapter_min))
        .replace("{chapter_max}", str(chapter_max))
        .replace("{paywall_note}", paywall)
        .replace("{last_lines}", last_block)
    )
    if extra_requirement_block:
        prompt += extra_requirement_block
    if reference_callback:
        reference_callback({
            "rag_context": rag_context,
            "final_context": rag_context,
            "sys_prompt": sys_prompt,
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "fewshot_examples": final_fewshot_examples,
            "fewshot_sources": final_fewshot_items,
            "chapter_contract": chapter_contract_payload,
            "recent_handoff": recent_handoff_payload,
        })

    max_tokens = int(get_config("writing_runtime.max_tokens", 0) or 0)
    if max_tokens <= 0:
        max_tokens = min(max(int(budget * 1.8), 1200), 1800)
    text = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperatures.get("generate", 0.92),
    )
    if _looks_incomplete_text(text):
        continuation_prompt = (
            "下面是一章小说正文，末尾可能被输出上限截断。\n"
            "请只续写被截断的最后一句，并补一个很短的完整收束；不要重复前文，不要重写整章，不要输出标题。\n"
            "续写必须从断点后直接接上，最多120字，最后必须以。！？之一结尾。\n\n"
            f"【当前正文末尾】\n{text[-900:]}\n\n"
            "直接输出续写："
        )
        try:
            extra = llm(
                sys_prompt,
                continuation_prompt,
                model=model,
                max_tokens=260,
                temperature=min(temperatures.get("generate", 0.92), 0.75),
            )
            extra = str(extra or "").strip()
            if extra:
                text = text.rstrip() + extra
        except Exception:
            pass
    if _count_chars(text) < int(chapter_min or 0):
        text = _pad_short_chapter(
            text=text,
            chapter=ch,
            chapter_min=int(chapter_min or 0),
            model=model,
            sys_prompt=sys_prompt,
            llm=llm,
            get_config=get_config,
            temperatures=temperatures,
        )
    return text


__all__ = ["build_context_rules", "build_format_rules", "build_outline_guardrails", "build_style_rules", "generate_chapter"]
