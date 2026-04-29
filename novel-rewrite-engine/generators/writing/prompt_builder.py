"""Prompt construction helpers."""

from __future__ import annotations

from typing import Callable


def build_style_rules(*, get_config: Callable[[str, object], object]) -> str:
    rules = get_config("style_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_format_rules(*, get_format_value: Callable[[str, object], object]) -> str:
    rules = get_format_value("bestseller_format_profile.prompt_rules", []) or []
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))


def build_context_rules(*, get_format_value: Callable[[str, object], object]) -> str:
    rules = get_format_value("context_format_rules.prompt_rules", []) or []
    if rules:
        return "\n".join(f"{i+1}. {r}" for i, r in enumerate(rules))
    lines = []
    if get_format_value("context_format_rules.contexts.chat.enabled", True):
        lines.append("聊天/短信文本用【...】；电话通话对白保持“...”。")
    return "\n".join(f"{i+1}. {r}" for i, r in enumerate(lines))


__all__ = ["build_context_rules", "build_format_rules", "build_style_rules"]
