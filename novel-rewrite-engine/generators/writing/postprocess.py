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


def remove_redundant_micro_actions(text: str) -> str:
    """Drop low-information action echoes that commonly survive prompting."""
    result: list[str] = []
    recent_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        compact_recent = "".join(recent_lines[-4:])
        if re.fullmatch(r"(?:我)?手指在屏幕上(?:快速)?(?:敲击|滑动|划过|点了几下)。?", line):
            continue
        put_back = re.fullmatch(r"我把(.{1,12}?)(?:放回|搁回|推回|放到|放在).{0,12}。?", line)
        if put_back:
            obj = re.escape(put_back.group(1))
            if re.search(rf"(?:拿起|翻到|看完|扫过|接过).{{0,18}}{obj}|{obj}.{{0,18}}(?:拿起|翻到|看完|扫过|接过)", compact_recent):
                continue
        result.append(raw_line)
        if line:
            recent_lines.append(line)
    return "\n".join(result).strip()


def format_phone_message_blocks(text: str) -> str:
    """Normalize obvious phone text-message drafts into 【...】 blocks."""
    lines = str(text or "").splitlines()
    result: list[str] = []
    in_message_draft = False
    start_cue = re.compile(r"(通讯录里找到|聊天框|对话框|输入框|编辑好.{0,8}消息|消息框)")
    stop_cue = re.compile(r"^(我反复|我按|我点|屏幕显示|消息发送|电话|那边|对方|很快|下一秒)")
    for raw_line in lines:
        line = raw_line.strip()
        if start_cue.search(line):
            in_message_draft = True
            result.append(raw_line)
            continue
        if in_message_draft and line:
            if stop_cue.search(line):
                in_message_draft = False
                result.append(raw_line)
                continue
            if not (line.startswith("【") or line.startswith("“")) and line.endswith(("。", "！", "？")):
                result.append(f"【{line}】")
                continue
        result.append(raw_line)
    return "\n".join(result).strip()


def normalize_dialogue_markup(text: str) -> str:
    """Remove obvious markup artifacts without changing prose content."""
    text = str(text or "")
    text = re.sub(r"【\s*【", "【", text)
    text = re.sub(r"】\s*】", "】", text)
    lines = []
    for raw_line in text.splitlines():
        line = re.sub(r"^\s*#+\s*(?=[“\"'【\u4e00-\u9fff])", "", raw_line)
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
    text = remove_redundant_micro_actions(text)
    text = format_phone_message_blocks(text)
    text = normalize_dialogue_markup(text)
    text = fix_language_precision_issues(text)
    text = formatter.postprocess_text(text, cfgv) if formatter else postprocess_text(text)
    text = fix_language_precision_issues(text)
    text = remove_redundant_micro_actions(text)
    text = format_phone_message_blocks(text)
    text = normalize_dialogue_markup(text)
    return text


def fallback_summary_from_text(raw: str) -> dict:
    sents = re.split(r"(?<=[。！？])", str(raw or "").strip())
    sents = [s for s in sents if s.strip()]
    return {
        "what": "",
        "end_state": {
            "reality_layer": "",
            "time_anchor": "",
            "space": "",
            "medium": "",
            "present": [],
        },
        "ending_style": "",
        "who_won": "",
        "relations_changed": [],
        "entities_locked": [],
        "known_by_others": [],
        "known_only_by_protagonist": [],
        "seeds_planted": [],
        "char_state": "",
        "open_threads": [],
        "last_lines": "".join(sents[-2:]) if len(sents) >= 2 else str(raw or "")[-100:],
    }
