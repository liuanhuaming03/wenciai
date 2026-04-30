"""Chapter summary helpers used for chapter-to-chapter continuity."""

from __future__ import annotations

import re
from typing import Callable


def summarize_chapter(
    text: str,
    model: str,
    *,
    get_config: Callable[[str, object], object],
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    split_tag_text: Callable[[object], list[str]],
    temperatures: dict,
) -> dict:
    sys_prompt = get_config("summary_system_prompt", "") or ""
    prompt = (get_config("summary_prompt", "") or "").replace("{text}", str(text or "")[:2000])
    raw = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=500,
        temperature=temperatures.get("summary", 0.3),
    )
    parsed = parse_json(raw, {})
    if not isinstance(parsed, dict):
        parsed = {}
    parsed.setdefault("what", "")
    parsed.setdefault("who_won", "")
    parsed.setdefault("revealed_info", "")
    parsed.setdefault("char_state", "")
    parsed.setdefault("open_threads", [])
    parsed.setdefault("hook", "")
    parsed.setdefault("last_lines", "")
    if not isinstance(parsed.get("open_threads"), list):
        parsed["open_threads"] = split_tag_text(parsed.get("open_threads"))
    parsed["open_threads"] = [str(item).strip() for item in parsed.get("open_threads", []) if str(item).strip()][:2]
    if not parsed["last_lines"]:
        sentences = re.split(r"(?<=[。！？])", str(text or "").strip())
        sentences = [s for s in sentences if s.strip()]
        parsed["last_lines"] = "".join(sentences[-2:]) if len(sentences) >= 2 else str(text or "")[-100:]
    return parsed
