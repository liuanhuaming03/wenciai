"""Deterministic language-precision helpers used by format postprocess."""

from __future__ import annotations

import re
from typing import Callable


def fix_language_precision_issues(
    text: str,
    *,
    get_config: Callable[[str, object], object],
) -> str:
    """确定性修正常见格式、搭配和 AI 腔问题。"""
    result = str(text or "")
    rules = ((get_config("text_quality_control", {}) or {}).get("language_precision_rules", {}) or {})
    if not isinstance(rules, dict) or not rules.get("enabled", True):
        return result
    replacement_groups = [
        *(rules.get("regex_replacements", []) or []),
        *(rules.get("legacy_specific_replacements", []) or []),
    ]
    for item in replacement_groups:
        if not isinstance(item, dict):
            continue
        pattern = str(item.get("pattern", "") or "")
        replacement = str(item.get("replacement", "") or "")
        if not pattern:
            continue
        try:
            result = re.sub(pattern, replacement, result)
        except re.error:
            continue
    for item in rules.get("literal_replacements", []) or []:
        if not isinstance(item, dict):
            continue
        old = str(item.get("old", "") or "")
        new = str(item.get("new", "") or "")
        if old:
            result = result.replace(old, new)
    return result


def _low_signal_cfg(get_config: Callable[[str, object], object]) -> dict:
    cfg = ((get_config("text_quality_control", {}) or {}).get("low_signal_control", {}) or {})
    return cfg if isinstance(cfg, dict) else {}


def _low_signal_words(get_config: Callable[[str, object], object], key: str) -> list[str]:
    return [str(word) for word in (_low_signal_cfg(get_config).get(key, []) or []) if str(word).strip()]


def _split_text_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？])", str(text or "").strip())
    return [part.strip() for part in parts if part.strip()]


def _is_low_signal_sentence(sent: str, *, get_config: Callable[[str, object], object]) -> bool:
    cfg = _low_signal_cfg(get_config)
    if not cfg.get("enabled", True):
        return False
    s = str(sent or "").strip()
    if not s:
        return False
    if len(s) > int(cfg.get("max_sentence_chars", 26) or 26):
        return False
    if any(marker in s for marker in (cfg.get("exclude_markers", []) or [])):
        return False
    if any(word in s for word in _low_signal_words(get_config, "info_words")):
        return False
    if any(word in s for word in _low_signal_words(get_config, "conflict_words")):
        return False
    if any(word in s for word in _low_signal_words(get_config, "decision_words")):
        return False
    return any(word in s for word in _low_signal_words(get_config, "action_words"))


def has_low_signal_block(
    text: str,
    *,
    get_config: Callable[[str, object], object],
) -> bool:
    cfg = _low_signal_cfg(get_config)
    sents = _split_text_sentences(text)
    if len(sents) < 3:
        return False
    min_streak = int(cfg.get("min_streak", 3) or 3)
    streak = 0
    for sent in sents:
        if _is_low_signal_sentence(sent, get_config=get_config):
            streak += 1
            if streak >= min_streak:
                return True
        else:
            streak = 0
    return False


def _line_is_dialogue_or_message(line: str, *, get_config: Callable[[str, object], object]) -> bool:
    s = str(line or "").strip()
    if not s:
        return False
    tqc = get_config("text_quality_control", {}) or {}
    patterns = list(tqc.get("dialogue_or_message_patterns") or [])
    suffixes = list(tqc.get("dialogue_or_message_suffixes") or [])
    for pattern in patterns:
        try:
            if re.match(str(pattern), s):
                return True
        except re.error:
            continue
    return any(s.endswith(str(suffix)) for suffix in suffixes)


def _line_has_explicit_actor(line: str, *, get_config: Callable[[str, object], object]) -> bool:
    s = str(line or "").strip()
    if not s:
        return False
    pattern = str((get_config("text_quality_control", {}) or {}).get("explicit_actor_prefix_pattern", "") or "")
    if not pattern:
        return False
    try:
        return bool(re.match(pattern, s))
    except re.error:
        return False


def _starts_with_any(text: str, words: list[str]) -> bool:
    s = str(text or "").strip()
    return any(s.startswith(str(word)) for word in words if str(word).strip())


def _detector_enabled(tqc: dict, key: str) -> bool:
    detectors = tqc.get("quality_issue_detectors", {}) or {}
    cfg = detectors.get(key, {}) if isinstance(detectors, dict) else {}
    return bool(cfg.get("enabled", True)) if isinstance(cfg, dict) else True


def _detector_reason(tqc: dict, key: str, fallback: str) -> str:
    detectors = tqc.get("quality_issue_detectors", {}) or {}
    cfg = detectors.get(key, {}) if isinstance(detectors, dict) else {}
    if isinstance(cfg, dict):
        return str(cfg.get("reason", "") or fallback)
    return fallback


def collect_text_quality_issues(
    text: str,
    *,
    get_config: Callable[[str, object], object],
) -> list[dict]:
    """发现文本质感问题，只记录问题类型和例句，具体改写交给润色器。"""
    tqc = get_config("text_quality_control", {}) or {}
    if not isinstance(tqc, dict) or not tqc.get("enabled", True):
        return []
    action_starts = list(tqc.get("subjectless_action_starts") or [])
    body_starts = list(tqc.get("body_part_starts") or [])
    weak_patterns = list(tqc.get("weak_modifier_patterns") or [])
    max_examples = int(tqc.get("max_examples", 8) or 8)
    issues: list[dict] = []
    seen = set()

    def add(kind: str, line: str, reason: str) -> None:
        sample = str(line or "").strip()
        if not sample:
            return
        key = (kind, sample)
        if key in seen:
            return
        seen.add(key)
        issues.append({"kind": kind, "sample": sample[:120], "reason": reason})

    raw_lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    prev_line = ""
    low_signal_streak: list[str] = []
    subjectless_streak: list[str] = []
    for line in raw_lines:
        if _line_is_dialogue_or_message(line, get_config=get_config):
            prev_line = line
            low_signal_streak = []
            subjectless_streak = []
            continue

        explicit_actor = _line_has_explicit_actor(line, get_config=get_config)
        starts_action = _starts_with_any(line, action_starts)
        starts_body = _starts_with_any(line, body_starts)
        after_dialogue = _line_is_dialogue_or_message(prev_line, get_config=get_config)

        if _detector_enabled(tqc, "subjectless_action") and starts_action and not explicit_actor:
            subjectless_streak.append(line)
            if after_dialogue:
                add("dialogue_after_subject_missing", line, _detector_reason(tqc, "subjectless_action", "对话后动作句缺少明确执行者"))
            elif len(subjectless_streak) >= 2:
                add("serial_subject_missing", " / ".join(subjectless_streak[-2:]), _detector_reason(tqc, "subjectless_action", "连续动作句省略主语，读者需要回头猜是谁在做"))
        else:
            subjectless_streak = []

        if _detector_enabled(tqc, "body_part_as_subject") and starts_body and not explicit_actor and any(word in line for word in weak_patterns):
            add("floating_body_detail", line, _detector_reason(tqc, "body_part_as_subject", "身体部位当主语且带弱副词，容易显得悬浮"))

        if _detector_enabled(tqc, "mechanical_action_chain") and _is_low_signal_sentence(line, get_config=get_config):
            low_signal_streak.append(line)
            if len(low_signal_streak) >= 3:
                add("mechanical_action_chain", " / ".join(low_signal_streak[-3:]), _detector_reason(tqc, "mechanical_action_chain", "连续短动作像流程清单，缺少目的或结果"))
        else:
            low_signal_streak = []

        if _detector_enabled(tqc, "weak_modifier") and any(word in line for word in weak_patterns) and len(line) <= 34:
            add("weak_modifier", line, _detector_reason(tqc, "weak_modifier", "短句里出现弱化副词，语气容易软和模板"))

        prev_line = line
        if len(issues) >= max_examples:
            break
    return issues


def has_text_quality_issues(
    text: str,
    *,
    get_config: Callable[[str, object], object],
) -> bool:
    threshold = int((get_config("text_quality_control", {}) or {}).get("trigger_issue_count", 2) or 2)
    return len(collect_text_quality_issues(text, get_config=get_config)) >= max(1, threshold)


__all__ = [
    "collect_text_quality_issues",
    "fix_language_precision_issues",
    "has_low_signal_block",
    "has_text_quality_issues",
]
