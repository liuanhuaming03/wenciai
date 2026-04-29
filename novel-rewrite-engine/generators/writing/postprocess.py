"""Post-processing helpers for generated chapter text."""

from __future__ import annotations

import re
from typing import Callable


def remove_placeholder_fragments(text: str) -> str:
    lines = []
    for line in str(text or "").splitlines():
        s = line.strip()
        if re.fullmatch(r"微博热搜[:：]\s*#?\.\.\.#?", s):
            continue
        if re.fullmatch(r"热搜话题[:：]\s*#?\.\.\.#?", s):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def postprocess_generated_text(
    text: str,
    *,
    cfgv: Callable[[str, object], object],
    formatter,
    clean_text_whitespace: Callable[[str], str],
    remove_ch_heading: Callable[[str], str],
    postprocess_text: Callable[[str], str],
    fix_language_precision_issues: Callable[[str], str],
) -> str:
    if cfgv("preprocess_rules.clean_text_whitespace", True):
        text = formatter.clean_text_whitespace(text) if formatter else clean_text_whitespace(text)
    if cfgv("preprocess_rules.remove_ch_heading", True):
        text = formatter.remove_ch_heading(text) if formatter else remove_ch_heading(text)
    text = remove_placeholder_fragments(text)
    text = fix_language_precision_issues(text)
    text = formatter.postprocess_text(text, cfgv) if formatter else postprocess_text(text)
    text = fix_language_precision_issues(text)
    return text


def fallback_summary_from_text(raw: str) -> dict:
    sents = re.split(r"(?<=[。！？])", str(raw or "").strip())
    sents = [s for s in sents if s.strip()]
    return {
        "what": "",
        "who_won": "",
        "revealed_info": "",
        "char_state": "",
        "open_threads": [],
        "hook": "",
        "last_lines": "".join(sents[-2:]) if len(sents) >= 2 else str(raw or "")[-100:],
    }
