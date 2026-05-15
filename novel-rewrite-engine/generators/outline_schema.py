from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from generators.planning.outline_schema_config import CHAPTER_FUNCTION_ENUM
from generators.planning.outline_schema_config import CHAPTER_FUNCTION_HINTS as _CHAPTER_FUNCTION_HINTS
from generators.planning.outline_schema_config import CONFLICT_HINTS as _CONFLICT_HINTS
from generators.planning.outline_schema_config import CONFLICT_TYPE_ENUM
from generators.planning.outline_schema_config import EVIDENCE_HINTS as _EVIDENCE_HINTS
from generators.planning.outline_schema_config import EVIDENCE_TAG_ENUM
from generators.planning.outline_schema_config import GENRE_TAG_HINTS as _GENRE_TAG_HINTS
from generators.planning.outline_schema_config import HOOK_STRENGTH_RULES as _HOOK_STRENGTH_RULES
from generators.planning.outline_schema_config import HOOK_TYPE_HINTS as _HOOK_TYPE_HINTS
from generators.planning.outline_schema_config import HOOK_TYPE_ENUM
from generators.planning.outline_schema_config import HOOK_TYPE_PACING_RULES as _HOOK_TYPE_PACING_RULES
from generators.planning.outline_schema_config import PACING_ENUM
from generators.planning.outline_schema_config import ROLE_TYPE_ENUM
from generators.planning.outline_schema_config import SCENE_HINTS as _SCENE_HINTS
from generators.planning.outline_schema_config import SCENE_TAG_ENUM
from generators.planning.outline_schema_config import STYLE_TAG_HINTS as _STYLE_TAG_HINTS


OUTLINE_SECTION_RE = re.compile(r"^【([一二三四五六七]+)、([^】]+)】\s*$")
CHAPTER_HEADER_RE = re.compile(r"^第([一二三四五六七八九十\d]+)章[:：]?\s*$")
STAGE_HEADER_RE = re.compile(r"^第([一二三四五六七八九十\d]+)阶段（([起承转合])）[:：]?\s*(.*)$")
FIELD_LINE_RE = re.compile(r"^[-•·]?\s*([^：:]{1,16})[:：]\s*(.+)$")

_CN = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_CORE_FIELD_RE = re.compile(r"^【([^】]+)】[:：]\s*(.+)$")
_SPLIT_RE = re.compile(r"[、,，/·|]+")


def _normalize_chapter_no(raw: str) -> int:
    s = str(raw or "").strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    if s in _CN:
        return _CN[s]
    if len(s) == 2 and s[0] == "十" and s[1] in _CN:
        return 10 + _CN[s[1]]
    if len(s) == 2 and s[1] == "十" and s[0] in _CN:
        return _CN[s[0]] * 10
    if len(s) == 3 and s[1] == "十" and s[0] in _CN and s[2] in _CN:
        return _CN[s[0]] * 10 + _CN[s[2]]
    return 0


def split_tag_values(text: str) -> list[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = [part.strip(" -·•，。；;") for part in _SPLIT_RE.split(raw) if part.strip(" -·•，。；;")]
    result: list[str] = []
    for part in parts:
        if part and part not in result:
            result.append(part)
    return result


def source_name_to_book_id(source_name: str) -> str:
    stem = Path(str(source_name or "")).stem
    match = re.match(r"^(\d+)", stem)
    if match:
        return f"novel_{int(match.group(1)):03d}"
    safe = re.sub(r"[^0-9A-Za-z]+", "_", stem).strip("_").lower() or "unknown"
    return f"novel_{safe}"


def title_from_source_name(source_name: str) -> str:
    base = os.path.splitext(str(source_name or ""))[0]
    base = re.sub(r"^\d+[_-]?", "", base)
    base = re.sub(r"_拆解结果$", "", base)
    return base.strip()


def split_outline_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_label = ""
    current_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.rstrip("\n")
        match = OUTLINE_SECTION_RE.match(line.strip())
        if match:
            if current_label:
                sections[current_label] = "\n".join(current_lines).strip()
            current_label = match.group(2).strip()
            current_lines = []
            continue
        if current_label:
            current_lines.append(line)
    if current_label:
        sections[current_label] = "\n".join(current_lines).strip()
    return sections


def _extract_prefixed_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        match = _CORE_FIELD_RE.match(line)
        if match:
            fields[match.group(1).strip()] = match.group(2).strip()
    return fields


def _first_clause(text: str, limit: int = 24) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    val = re.split(r"[。！？；\n]+", raw, maxsplit=1)[0].strip(" ，。！？；")
    return val[:limit]


def _split_event_clauses(text: str, limit: int = 6) -> list[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = [seg.strip(" ，。；") for seg in re.split(r"(?:->|→|[。；])", raw) if seg.strip(" ，。；")]
    if len(parts) <= 1:
        parts = [seg.strip(" ，。；") for seg in re.split(r"[，、]", raw) if seg.strip(" ，。；")]
    result: list[str] = []
    for part in parts:
        if len(part) < 2:
            continue
        if part not in result:
            result.append(part[:36])
        if len(result) >= limit:
            break
    return result


def _detect_tags(text: str, mapping: dict[str, tuple[str, ...]], limit: int = 4) -> list[str]:
    hay = str(text or "")
    tags: list[str] = []
    for tag, hints in mapping.items():
        if any(hint in hay for hint in hints):
            tags.append(tag)
        if len(tags) >= limit:
            break
    return tags


def _pick_label_by_hints(text: str, rules: list[tuple[str, tuple[str, ...]]], default: str = "") -> str:
    hay = str(text or "")
    for label, hints in rules:
        if any(hint in hay for hint in hints):
            return label
    return default


def _pick_label_by_pacing(pacing: str, rules: list[dict[str, Any]], default: str = "") -> str:
    current = str(pacing or "").strip()
    for rule in rules:
        label = str(rule.get("label", "") or "").strip()
        pacing_values = [str(item).strip() for item in (rule.get("pacing", []) or []) if str(item).strip()]
        if label and current in pacing_values:
            return label
    return default


def _pick_strength_by_rules(text: str, pacing: str, rules: dict[str, dict[str, list[str]]], default: str = "低") -> str:
    hay = str(text or "")
    current = str(pacing or "").strip()
    for label, rule in rules.items():
        pacing_values = [str(item).strip() for item in (rule.get("pacing", []) or []) if str(item).strip()]
        hints = [str(item).strip() for item in (rule.get("hints", []) or []) if str(item).strip()]
        if current in pacing_values or any(hint in hay for hint in hints):
            return str(label)
    return default


def detect_conflict_types(text: str, limit: int = 4) -> list[str]:
    return _detect_tags(text, _CONFLICT_HINTS, limit=limit)


def detect_scene_tags(text: str, limit: int = 4) -> list[str]:
    return _detect_tags(text, _SCENE_HINTS, limit=limit)


def detect_evidence_tags(text: str, limit: int = 4) -> list[str]:
    return _detect_tags(text, _EVIDENCE_HINTS, limit=limit)


def _normalize_pacing(text: str) -> str:
    raw = str(text or "").strip()
    for item in PACING_ENUM:
        if item in raw:
            return item
    if "加快" in raw:
        return "中快"
    if "平稳" in raw:
        return "中速"
    return "中速"


def _pick_hook_type(plot_summary: str, pacing: str) -> str:
    return (
        _pick_label_by_hints(plot_summary, _HOOK_TYPE_HINTS)
        or _pick_label_by_pacing(pacing, _HOOK_TYPE_PACING_RULES)
        or "悬念钩子"
    )


def _pick_hook_strength(plot_summary: str, pacing: str) -> str:
    return _pick_strength_by_rules(plot_summary, pacing, _HOOK_STRENGTH_RULES, default="低")


def _pick_chapter_function(plot_summary: str, stage: str) -> str:
    text = str(plot_summary or "")
    for label, hints in _CHAPTER_FUNCTION_HINTS:
        if any(hint in text for hint in hints):
            return label
    if stage == "起":
        return "初步怀疑"
    if stage == "承":
        return "调查推进"
    if stage == "转":
        return "真相揭露"
    return "结局收束"


def _pick_role_type(name: str, position: str, raw_block: str) -> str:
    text = "\n".join([str(name or ""), str(position or ""), str(raw_block or "")])
    if "主角" in text:
        return "protagonist"
    if "反派" in text or "对立" in text:
        return "antagonist"
    if "男主" in text:
        return "male_lead"
    if "女主" in text:
        return "female_lead"
    if "闺蜜" in text or "助攻" in text:
        return "ally"
    if "守护者" in text or "支持" in text:
        return "guardian"
    if "警官" in text or "警方" in text:
        return "authority"
    if "母" in text or "爸" in text:
        return "parent"
    return "ally"


def parse_character_profiles(text: str, book_id: str) -> list[dict[str, Any]]:
    blocks: list[list[str]] = []
    current: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            if current:
                blocks.append(current)
                current = []
            continue
        current.append(line)
    if current:
        blocks.append(current)

    profiles: list[dict[str, Any]] = []
    for idx, block in enumerate(blocks, 1):
        name = block[0].strip()
        if "：" in name or len(name) > 18:
            continue
        attrs: dict[str, str] = {}
        for line in block[1:]:
            match = re.match(r"^([^：:]{1,10})[:：]\s*(.+)$", line.strip())
            if match:
                attrs[match.group(1).strip()] = match.group(2).strip()
        tags = split_tag_values(attrs.get("标签", ""))
        position = attrs.get("定位", "")
        raw_block = "\n".join(block)
        role_type = _pick_role_type(name, position, raw_block)
        extra_attributes: dict[str, Any] = {}
        for key in ("优点", "缺点", "情感变化", "最终结局", "背景"):
            value = attrs.get(key, "")
            if not value:
                continue
            extra_attributes[key] = _split_event_clauses(value, limit=8) if key == "情感变化" else value
        profile = {
            "character_id": f"{book_id}_char_{idx:02d}",
            "book_id": book_id,
            "name": name,
            "role_type": role_type if role_type in ROLE_TYPE_ENUM else "ally",
            "role_position": position or name,
            "tags": tags,
            "image_desc": attrs.get("形象", ""),
            "personality": attrs.get("性格", "") or attrs.get("标签", ""),
            "key_experiences": _split_event_clauses(attrs.get("关键经历", "")),
            "extra_attributes": extra_attributes,
        }
        profiles.append(profile)
    return profiles


def parse_chapter_cards(text: str, book_id: str, character_profiles: list[dict[str, Any]] | None = None, core_conflict: str = "") -> list[dict[str, Any]]:
    character_profiles = character_profiles or []
    character_names = [str(item.get("name", "")).strip() for item in character_profiles if str(item.get("name", "")).strip()]
    cards: list[dict[str, Any]] = []
    used_card_ids: dict[str, int] = {}
    stage = "起"
    stage_index = 1
    stage_label = ""
    current_no = 0
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_no, current_lines, stage, stage_index, stage_label
        if not current_no or not current_lines:
            return
        attrs: dict[str, str] = {}
        for line in current_lines:
            match = FIELD_LINE_RE.match(line.strip())
            if match:
                attrs[match.group(1).strip()] = match.group(2).strip()
        plot_summary = attrs.get("剧情", "")
        article_emotion = split_tag_values(attrs.get("文章情绪", ""))
        reader_emotion = split_tag_values(attrs.get("读者情绪", ""))
        pacing = _normalize_pacing(attrs.get("本章节奏", ""))
        chapter_function = _pick_chapter_function(plot_summary, stage)
        conflict_type = _detect_tags("\n".join([plot_summary, core_conflict]), _CONFLICT_HINTS, limit=4)
        key_events = _split_event_clauses(plot_summary, limit=6)
        key_characters = [name for name in character_names if name in plot_summary][:4]
        scene_list = _detect_tags(plot_summary, _SCENE_HINTS, limit=4)
        evidence_list = _detect_tags(plot_summary, _EVIDENCE_HINTS, limit=4)
        hook_type = _pick_hook_type(plot_summary, pacing)
        hook_strength = _pick_hook_strength(plot_summary, pacing)
        last_clause = key_events[-1] if key_events else _first_clause(plot_summary, 28)
        base_card_id = f"{book_id}_ch{current_no:02d}"
        used_card_ids[base_card_id] = used_card_ids.get(base_card_id, 0) + 1
        chapter_card_id = base_card_id if used_card_ids[base_card_id] == 1 else f"{base_card_id}_dup{used_card_ids[base_card_id]:02d}"
        cards.append({
            "chapter_card_id": chapter_card_id,
            "book_id": book_id,
            "chapter_no": current_no,
            "stage": stage,
            "stage_index": stage_index,
            "title_hint": _first_clause(plot_summary, 14) or f"第{current_no}章",
            "plot_summary": plot_summary,
            "article_emotion": article_emotion,
            "reader_emotion": reader_emotion,
            "pacing": pacing,
            "chapter_function": chapter_function,
            "conflict_type": conflict_type,
            "key_events": key_events,
            "key_characters": key_characters,
            "scene_list": scene_list,
            "evidence_list": evidence_list,
            "hook_type": hook_type,
            "hook_strength": hook_strength,
            "input_status": "unmapped",
            "mapped_chunk_ids": [],
            "next_chapter_expectation": last_clause,
            "notes": stage_label,
        })
        current_no = 0
        current_lines = []

    for raw_line in str(text or "").splitlines():
        line = raw_line.rstrip()
        stage_match = STAGE_HEADER_RE.match(line.strip())
        if stage_match:
            flush()
            stage_index = max(_normalize_chapter_no(stage_match.group(1)), len(cards) + 1)
            stage = stage_match.group(2).strip() or "起"
            stage_label = stage_match.group(3).strip()
            continue
        chapter_match = CHAPTER_HEADER_RE.match(line.strip())
        if chapter_match:
            flush()
            current_no = _normalize_chapter_no(chapter_match.group(1))
            current_lines = []
            continue
        if current_no:
            current_lines.append(line)
    flush()
    return cards


def build_stage_outline(chapter_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for card in chapter_cards:
        key = (str(card.get("stage", "")), int(card.get("stage_index", 0) or 0))
        grouped.setdefault(key, []).append(card)
    items: list[dict[str, Any]] = []
    for (stage, idx), cards in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][0])):
        chapter_numbers = [int(card.get("chapter_no", 0) or 0) for card in cards]
        chapter_numbers = [num for num in chapter_numbers if num > 0]
        items.append({
            "stage": stage,
            "stage_index": idx,
            "chapter_range": "" if not chapter_numbers else f"{min(chapter_numbers)}-{max(chapter_numbers)}",
            "summary": "；".join([str(card.get("chapter_function", "")).strip() for card in cards[:4] if str(card.get("chapter_function", "")).strip()]),
        })
    return items


def parse_outline_book(text: str, source_name: str) -> dict[str, Any]:
    sections = split_outline_sections(text)
    book_id = source_name_to_book_id(source_name)
    title = title_from_source_name(source_name)

    world_setting = str(sections.get("世界观", "")).strip() or "现实世界"
    core_hook_text = str(sections.get("核心梗", "")).strip()
    core_fields = _extract_prefixed_fields(core_hook_text)
    synopsis_text = str(sections.get("故事梗概", "")).strip()
    synopsis_fields = _extract_prefixed_fields(synopsis_text)

    trope_lines = []
    for raw_line in core_hook_text.splitlines():
        line = raw_line.strip()
        if line.startswith(("·", "-", "•")):
            trope_lines.append(line.lstrip("·-• ").strip())
    trope_list = trope_lines or split_tag_values(core_hook_text[:80])
    core_conflict = core_fields.get("核心冲突", "") or synopsis_fields.get("核心冲突", "")
    story_background = str(sections.get("故事背景", "")).strip()
    opening_conflict = synopsis_fields.get("开场冲突", "")
    protagonist_profile = synopsis_fields.get("主角画像", "")
    mainline_events = _split_event_clauses(synopsis_fields.get("主线事件", ""), limit=8)
    ending_summary = synopsis_fields.get("结局", "")
    one_line_hook = str(sections.get("一句话卖点", "")).strip()
    character_profiles = parse_character_profiles(sections.get("人物小传", ""), book_id)
    chapter_cards = parse_chapter_cards(sections.get("小说大纲", ""), book_id, character_profiles, core_conflict)
    stage_outline = build_stage_outline(chapter_cards)

    genre_tags: list[str] = []
    style_tags: list[str] = []
    joined = "\n".join([title, " ".join(trope_list), core_conflict, one_line_hook])
    genre_tags = _detect_tags(joined, _GENRE_TAG_HINTS, limit=4)
    style_tags = _detect_tags(joined, _STYLE_TAG_HINTS, limit=4)

    return {
        "book_id": book_id,
        "title": title,
        "world_setting": world_setting,
        "core_trope": trope_list,
        "trope_list": trope_list,
        "core_conflict": core_conflict,
        "story_background": story_background,
        "opening_conflict": opening_conflict,
        "protagonist_profile": protagonist_profile,
        "mainline_events": mainline_events,
        "ending_summary": ending_summary,
        "one_line_hook": one_line_hook,
        "character_list": character_profiles,
        "character_profiles": character_profiles,
        "stage_outline": stage_outline,
        "chapter_cards": chapter_cards,
        "genre_tags": genre_tags,
        "style_tags": style_tags,
        "source_file": source_name,
        "version": "outline_schema",
        "created_at": "",
        "raw_sections": sections,
    }


def chapter_card_map(book_payload: dict[str, Any]) -> dict[int, dict[str, Any]]:
    mapping: dict[int, dict[str, Any]] = {}
    for card in book_payload.get("chapter_cards", []) or []:
        try:
            chapter_no = int(card.get("chapter_no", 0) or 0)
        except Exception:
            chapter_no = 0
        if chapter_no > 0:
            mapping[chapter_no] = card
    return mapping


def build_outline_book_retrieval_text(book_payload: dict[str, Any]) -> str:
    core_trope = book_payload.get("core_trope", []) or book_payload.get("trope_list", []) or []
    parts = [
        f"书名:{book_payload.get('title', '')}",
        f"世界观:{book_payload.get('world_setting', '')}",
        f"核心梗:{'|'.join(core_trope)}",
        f"核心冲突:{book_payload.get('core_conflict', '')}",
        f"开场冲突:{book_payload.get('opening_conflict', '')}",
        f"主角画像:{book_payload.get('protagonist_profile', '')}",
        f"主线事件:{'|'.join(book_payload.get('mainline_events', []) or [])}",
        f"结局:{book_payload.get('ending_summary', '')}",
        f"卖点:{book_payload.get('one_line_hook', '')}",
        f"类型:{'|'.join(book_payload.get('genre_tags', []) or [])}",
        f"风格:{'|'.join(book_payload.get('style_tags', []) or [])}",
    ]
    return "\n".join([part for part in parts if str(part).strip()])


def build_character_retrieval_text(profile: dict[str, Any]) -> str:
    extra_attributes = profile.get("extra_attributes", {}) or {}
    parts = [
        f"人物:{profile.get('name', '')}",
        f"定位:{profile.get('role_position', '')}",
        f"标签:{'|'.join(profile.get('tags', []) or [])}",
        f"性格:{profile.get('personality', '')}",
        f"经历:{'|'.join(profile.get('key_experiences', []) or [])}",
        f"扩展:{str(extra_attributes)}" if extra_attributes else "",
    ]
    return "\n".join([part for part in parts if str(part).strip()])


def build_chapter_card_retrieval_text(card: dict[str, Any]) -> str:
    parts = [
        f"章节:{card.get('chapter_no', '')}",
        f"阶段:{card.get('stage', '')}",
        f"阶段序号:{card.get('stage_index', '')}",
        f"章节功能:{card.get('chapter_function', '')}",
        f"剧情:{card.get('plot_summary', '')}",
        f"文章情绪:{'|'.join(card.get('article_emotion', []) or [])}",
        f"读者情绪:{'|'.join(card.get('reader_emotion', []) or [])}",
        f"节奏:{card.get('pacing', '')}",
        f"冲突:{'|'.join(card.get('conflict_type', []) or [])}",
        f"关键事件:{'|'.join(card.get('key_events', []) or [])}",
        f"关键人物:{'|'.join(card.get('key_characters', []) or [])}",
        f"场景:{'|'.join(card.get('scene_list', []) or [])}",
        f"证据:{'|'.join(card.get('evidence_list', []) or [])}",
        f"钩子:{card.get('hook_type', '')}/{card.get('hook_strength', '')}",
        f"下章预期:{card.get('next_chapter_expectation', '')}",
    ]
    return "\n".join([part for part in parts if str(part).strip()])
