"""Chapter continuity memory helpers.

Summarizes only what the finished chapter actually wrote, producing a compact
handoff JSON for the next chapter's scene-card planner.
"""

from __future__ import annotations

import re
import json
from typing import Callable


def summarize_chapter(
    text: str,
    model: str,
    *,
    outline: str = "",
    chapter: dict | None = None,
    get_config: Callable[[str, object], object],
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    split_tag_text: Callable[[object], list[str]],
    temperatures: dict,
    trace_callback: Callable[[dict], None] | None = None,
) -> dict:
    sys_prompt = get_config("summary_system_prompt", "") or ""
    prompt = (
        (get_config("summary_prompt", "") or "")
        .replace("{text}", str(text or "")[:6000])
        .replace("{outline}", str(outline or "")[:6000])
        .replace("{chapter}", json.dumps(chapter or {}, ensure_ascii=False))
    )
    max_tokens = int(get_config("summary_max_tokens", 1600) or 1600)
    temperature = temperatures.get("summary", 0.3)
    if trace_callback:
        trace_callback({
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
        })
    raw = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if trace_callback:
        trace_callback({"raw_response": raw})
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict):
        parsed = {}
    parsed.setdefault("what", "")
    parsed.setdefault("end_state", {})
    if not isinstance(parsed.get("end_state"), dict):
        parsed["end_state"] = {}
    parsed["end_state"].setdefault("reality_layer", "")
    parsed["end_state"].setdefault("time_anchor", "")
    parsed["end_state"].setdefault("space", "")
    parsed["end_state"].setdefault("medium", "")
    parsed["end_state"].setdefault("present", [])
    if not isinstance(parsed["end_state"].get("present"), list):
        parsed["end_state"]["present"] = split_tag_text(parsed["end_state"].get("present"))
    parsed["end_state"]["present"] = [str(item).strip() for item in parsed["end_state"].get("present", []) if str(item).strip()]
    parsed.setdefault("ending_style", "")
    parsed.setdefault("who_won", "")
    parsed.setdefault("relations_changed", [])
    parsed.setdefault("entities_locked", [])
    parsed.setdefault("known_by_others", [])
    parsed.setdefault("known_only_by_protagonist", [])
    parsed.setdefault("seeds_planted", [])
    parsed.setdefault("char_state", "")
    parsed.setdefault("open_threads", [])
    parsed.setdefault("style_failures", [])
    parsed.setdefault("last_lines", "")
    for key in (
        "relations_changed",
        "entities_locked",
        "known_by_others",
        "known_only_by_protagonist",
        "seeds_planted",
        "open_threads",
        "style_failures",
    ):
        if not isinstance(parsed.get(key), list):
            parsed[key] = split_tag_text(parsed.get(key))
        limit = 2 if key in {"seeds_planted", "open_threads"} else None
        values = [str(item).strip() for item in parsed.get(key, []) if str(item).strip()]
        parsed[key] = values[:limit] if limit else values
    if not isinstance(parsed.get("open_threads"), list):
        parsed["open_threads"] = split_tag_text(parsed.get("open_threads"))
    parsed["open_threads"] = [str(item).strip() for item in parsed.get("open_threads", []) if str(item).strip()][:2]
    if not parsed["last_lines"]:
        sentences = re.split(r"(?<=[。！？])", str(text or "").strip())
        sentences = [s for s in sentences if s.strip()]
        parsed["last_lines"] = "".join(sentences[-2:]) if len(sentences) >= 2 else str(text or "")[-100:]
    for legacy_key in ("revealed_info", "hook"):
        parsed.pop(legacy_key, None)
    if trace_callback:
        trace_callback({"parsed": parsed})
    return parsed
