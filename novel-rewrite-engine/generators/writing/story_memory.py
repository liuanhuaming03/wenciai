"""Structured long-term story memory for chapter generation.

The memory is intentionally deterministic. LLM calls extract chapter facts, then
this module owns the stable bookkeeping surface used by later chapters.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any


MEMORY_KEYS = (
    "locked_facts",
    "character_states",
    "relationship_states",
    "timeline",
    "knowledge_state",
    "planted_seeds",
    "open_threads",
    "paywall_contracts",
    "ending_patterns",
    "style_failures",
)

CONTRACT_KEYS = (
    "must_continue_from",
    "must_include",
    "must_not_reveal",
    "seeds_to_plant",
    "seeds_to_payoff",
    "opening_requirement",
    "ending_requirement",
    "continuity_checks",
)


def _clean(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _as_list(value: object) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if value in (None, "", {}):
        return []
    return [value]


def _clean_list(value: object, *, limit: int | None = None) -> list[str]:
    items = [_clean(item) for item in _as_list(value)]
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item)
        if limit and len(out) >= limit:
            break
    return out


def _stable_id(prefix: str, text: str) -> str:
    key = re.sub(r"\W+", "_", _clean(text).lower()).strip("_")
    return f"{prefix}_{key[:32] or 'item'}"


def _dedupe_append_strings(target: list, items: object, *, limit: int | None = None) -> list:
    seen = {_clean(item) for item in target if _clean(item)}
    for item in _clean_list(items):
        if item in seen:
            continue
        target.append(item)
        seen.add(item)
        if limit and len(target) >= limit:
            break
    return target


def empty_story_memory(*, title: str = "", base_name: str = "", ts: str = "") -> dict:
    return {
        "version": 1,
        "title": _clean(title),
        "base_name": _clean(base_name),
        "timestamp": _clean(ts),
        "locked_facts": [],
        "character_states": {},
        "relationship_states": {},
        "timeline": [],
        "knowledge_state": {
            "known_by_others": [],
            "known_only_by_protagonist": [],
        },
        "planted_seeds": [],
        "open_threads": [],
        "paywall_contracts": [],
        "ending_patterns": [],
        "style_failures": [],
    }


def normalize_story_memory(memory: dict | None, *, title: str = "", base_name: str = "", ts: str = "") -> dict:
    normalized = empty_story_memory(title=title, base_name=base_name, ts=ts)
    if isinstance(memory, dict):
        for key in MEMORY_KEYS:
            if key in memory:
                normalized[key] = deepcopy(memory[key])
        for key in ("version", "title", "base_name", "timestamp"):
            if memory.get(key):
                normalized[key] = memory[key]
    normalized["title"] = normalized.get("title") or _clean(title)
    normalized["base_name"] = normalized.get("base_name") or _clean(base_name)
    normalized["timestamp"] = normalized.get("timestamp") or _clean(ts)
    if not isinstance(normalized.get("knowledge_state"), dict):
        normalized["knowledge_state"] = {}
    normalized["knowledge_state"].setdefault("known_by_others", [])
    normalized["knowledge_state"].setdefault("known_only_by_protagonist", [])
    return normalized


def memory_path_for_run(out_dir: Path, base_name: str, ts: str, safe_base_name) -> Path:
    memory_dir = Path(out_dir) / "memory"
    memory_dir.mkdir(parents=True, exist_ok=True)
    return memory_dir / f"{safe_base_name(base_name)}_{ts}_story_memory.json"


def save_story_memory(path: str | Path, memory: dict) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    return str(target)


def _latest_open_paywall_contract(memory: dict) -> dict | None:
    contracts = memory.get("paywall_contracts") if isinstance(memory, dict) else []
    for item in reversed(contracts or []):
        if isinstance(item, dict) and item.get("status") == "open":
            return item
    return None


def build_chapter_contract(
    *,
    story_memory: dict,
    previous_summary: dict | None,
    chapter: dict,
    paywall_chapter: int,
    paywall_next_chapter: int | None = None,
) -> dict:
    ch = chapter or {}
    chapter_no = int(ch.get("chapter", 0) or 0)
    paywall_next = int(paywall_next_chapter or (paywall_chapter + 1))
    prev = previous_summary or {}
    memory = normalize_story_memory(story_memory)
    open_contract = _latest_open_paywall_contract(memory)
    endings = memory.get("ending_patterns", []) or []
    recent_endings = [
        _clean(item.get("ending_style") if isinstance(item, dict) else item)
        for item in endings[-3:]
        if _clean(item.get("ending_style") if isinstance(item, dict) else item)
    ]
    open_threads = [
        item.get("text", item) if isinstance(item, dict) else item
        for item in (memory.get("open_threads", []) or [])
        if not isinstance(item, dict) or item.get("status", "open") == "open"
    ]
    planted = [
        item.get("text", item) if isinstance(item, dict) else item
        for item in (memory.get("planted_seeds", []) or [])
        if not isinstance(item, dict) or item.get("status", "planted") in {"planted", "reinforced"}
    ]
    known_only = memory.get("knowledge_state", {}).get("known_only_by_protagonist", [])
    must_include = _clean_list([
        f"本章剧情边界：{ch.get('plot', '')}",
        f"本章阶段：{ch.get('stage', '')} {ch.get('stage_label', '')}",
    ])
    seeds_to_payoff: list[str] = []
    if chapter_no == paywall_next and open_contract:
        seeds_to_payoff.append(_clean(open_contract.get("question") or open_contract.get("hook") or "兑现上一章付费卡点"))
        must_include.append("开头优先兑现上一章付费卡点，不另起无关冲突。")
    contract = {
        "must_continue_from": {
            "last_lines": _clean(prev.get("last_lines", "")),
            "end_state": prev.get("end_state", {}) if isinstance(prev.get("end_state"), dict) else {},
            "previous_chapter_summary": _clean(prev.get("what", "")),
        },
        "must_include": must_include,
        "must_not_reveal": _clean_list(known_only + planted, limit=8),
        "seeds_to_plant": _clean_list(open_threads, limit=3),
        "seeds_to_payoff": _clean_list(seeds_to_payoff, limit=3),
        "opening_requirement": (
            "首章开头 200 字内必须亮出具体伤口、压迫者和反击苗头。"
            if chapter_no == 1 else
            "第五章开头必须兑现第四章卡点吊起的期待。"
            if chapter_no == paywall_next else
            "自然接续上章最后两句与章末四轴落点。"
        ),
        "ending_requirement": (
            "本章是付费卡点章，结尾必须停在新压力、新证据、新电话或未解释的信息炸弹上。"
            if chapter_no == paywall_chapter else
            "避免重复最近三章结尾类型：" + "；".join(recent_endings)
            if recent_endings else
            "章尾落在具体动作、信息或新压力上，不用环境和抽象感悟收束。"
        ),
        "continuity_checks": _clean_list([
            "不得改写 locked_facts 中已锁定的人名、称呼、数字和硬设定。",
            "不得让其他人物说破 known_only_by_protagonist 中仅主角知道的信息。",
            "不得提前坐实 planted_seeds 中仍处于 planted/reinforced 状态的底牌。",
            "RAG 片段只学习风格和节奏，不提供本书事实。",
        ]),
    }
    for key in CONTRACT_KEYS:
        contract.setdefault(key, [] if key.startswith("seeds") or key == "continuity_checks" else "")
    return contract


def _update_mapping_list(mapping: dict, values: object, *, chapter_no: int) -> None:
    for item in _clean_list(values):
        name, sep, state = item.partition("：")
        key = name.strip() if sep else item[:32]
        if not key:
            continue
        mapping[key] = {
            "chapter": chapter_no,
            "state": state.strip() if sep else item,
        }


def merge_story_memory(
    *,
    story_memory: dict,
    chapter_summary: dict,
    chapter: dict,
    scene_card: dict | None = None,
    paywall_chapter: int = 4,
    paywall_next_chapter: int | None = None,
) -> tuple[dict, dict]:
    chapter_no = int((chapter or {}).get("chapter", 0) or 0)
    paywall_next = int(paywall_next_chapter or (paywall_chapter + 1))
    before = normalize_story_memory(story_memory)
    memory = deepcopy(before)
    summary = chapter_summary if isinstance(chapter_summary, dict) else {}
    decisions: list[dict] = []

    before_locked = len(memory["locked_facts"])
    _dedupe_append_strings(memory["locked_facts"], summary.get("entities_locked", []))
    if len(memory["locked_facts"]) != before_locked:
        decisions.append({"type": "locked_facts_added", "count": len(memory["locked_facts"]) - before_locked})

    _update_mapping_list(memory.setdefault("relationship_states", {}), summary.get("relations_changed", []), chapter_no=chapter_no)
    if summary.get("char_state"):
        memory.setdefault("character_states", {})[f"chapter_{chapter_no}"] = _clean(summary.get("char_state"))

    timeline_item = {
        "chapter": chapter_no,
        "what": _clean(summary.get("what", "")),
        "end_state": summary.get("end_state", {}) if isinstance(summary.get("end_state"), dict) else {},
        "who_won": _clean(summary.get("who_won", "")),
    }
    if timeline_item["what"] or timeline_item["end_state"]:
        memory["timeline"] = [item for item in memory.get("timeline", []) if int((item or {}).get("chapter", 0) or 0) != chapter_no]
        memory["timeline"].append(timeline_item)
        memory["timeline"].sort(key=lambda item: int((item or {}).get("chapter", 0) or 0))
        decisions.append({"type": "timeline_upserted", "chapter": chapter_no})

    knowledge = memory.setdefault("knowledge_state", {})
    _dedupe_append_strings(knowledge.setdefault("known_by_others", []), summary.get("known_by_others", []))
    _dedupe_append_strings(knowledge.setdefault("known_only_by_protagonist", []), summary.get("known_only_by_protagonist", []))

    for text in _clean_list(summary.get("seeds_planted", []), limit=4):
        existing = next((item for item in memory["planted_seeds"] if _clean(item.get("text", "")) == text), None)
        if existing:
            existing["status"] = "reinforced"
            existing["last_seen_chapter"] = chapter_no
            decisions.append({"type": "seed_reinforced", "text": text})
        else:
            memory["planted_seeds"].append({
                "id": _stable_id("seed", text),
                "text": text,
                "status": "planted",
                "planted_chapter": chapter_no,
                "last_seen_chapter": chapter_no,
            })
            decisions.append({"type": "seed_planted", "text": text})

    for text in _clean_list(summary.get("open_threads", []), limit=4):
        existing = next((item for item in memory["open_threads"] if _clean(item.get("text", "")) == text), None)
        if existing:
            existing["last_seen_chapter"] = chapter_no
        else:
            memory["open_threads"].append({
                "id": _stable_id("thread", text),
                "text": text,
                "status": "open",
                "first_chapter": chapter_no,
                "last_seen_chapter": chapter_no,
            })
            decisions.append({"type": "open_thread_added", "text": text})

    chapter_hook = _clean((scene_card or {}).get("chapter_end_hook", ""))
    if chapter_no == paywall_chapter:
        question = chapter_hook or _clean(summary.get("last_lines", "")) or "第四章付费卡点"
        memory["paywall_contracts"].append({
            "chapter": chapter_no,
            "status": "open",
            "question": question,
            "expected_payoff_chapter": paywall_next,
            "created_from": "chapter_end_hook",
        })
        decisions.append({"type": "paywall_contract_opened", "chapter": chapter_no, "question": question})
    if chapter_no == paywall_next:
        for item in memory["paywall_contracts"]:
            if isinstance(item, dict) and item.get("status") == "open":
                item["status"] = "paid_off"
                item["payoff_chapter"] = chapter_no
                item["payoff_note"] = _clean(summary.get("what", ""))
                decisions.append({"type": "paywall_contract_paid_off", "chapter": chapter_no})

    if summary.get("ending_style") or summary.get("last_lines"):
        memory["ending_patterns"].append({
            "chapter": chapter_no,
            "ending_style": _clean(summary.get("ending_style", "")),
            "last_lines": _clean(summary.get("last_lines", "")),
        })
        memory["ending_patterns"] = memory["ending_patterns"][-8:]

    _dedupe_append_strings(memory["style_failures"], summary.get("style_failures", []), limit=20)
    merge_report = {
        "chapter": chapter_no,
        "decisions": decisions,
        "counts": {
            "locked_facts": len(memory.get("locked_facts", [])),
            "timeline": len(memory.get("timeline", [])),
            "planted_seeds": len(memory.get("planted_seeds", [])),
            "open_threads": len(memory.get("open_threads", [])),
            "paywall_contracts": len(memory.get("paywall_contracts", [])),
        },
    }
    return memory, merge_report


def compact_recent_handoff(summary: dict | None) -> dict:
    summary = summary if isinstance(summary, dict) else {}
    return {
        "what": summary.get("what", ""),
        "end_state": summary.get("end_state", {}),
        "ending_style": summary.get("ending_style", ""),
        "last_lines": summary.get("last_lines", ""),
        "who_won": summary.get("who_won", ""),
        "relations_changed": summary.get("relations_changed", []),
        "known_only_by_protagonist": summary.get("known_only_by_protagonist", []),
        "open_threads": summary.get("open_threads", []),
    }


__all__ = [
    "CONTRACT_KEYS",
    "MEMORY_KEYS",
    "build_chapter_contract",
    "compact_recent_handoff",
    "empty_story_memory",
    "memory_path_for_run",
    "merge_story_memory",
    "normalize_story_memory",
    "save_story_memory",
]
