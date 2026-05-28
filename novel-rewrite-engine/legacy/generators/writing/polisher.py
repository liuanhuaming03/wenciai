"""Archived: not used by current generation chain.

Former post-generation polishing helpers. The active third-step generator now
writes, formats, and summarizes without a separate polishing pass.
"""

from __future__ import annotations

from typing import Callable


def polish(
    text: str,
    model: str,
    *,
    llm: Callable[..., str],
    get_config: Callable[[str, object], object],
    prompt_block: Callable[[str, str], str],
    temperatures: dict,
    trace_callback: Callable[[dict], None] | None = None,
) -> str:
    sys_prompt = get_config("polish_system_prompt", "") or ""
    prompt = (get_config("polish_prompt", "") or "").replace("{text}", text)
    style_boost = prompt_block("polish_style_boost", "")
    if style_boost:
        prompt = f"{style_boost}\n\n{prompt}"
    max_tokens = min(int(len(text) * 2.2), 3000)
    temperature = temperatures.get("polish", 0.78)
    if trace_callback:
        trace_callback({
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
        })
    result = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if trace_callback:
        trace_callback({"model_answer": result})
    return result


def polish_light(
    text: str,
    model: str,
    *,
    llm: Callable[..., str],
    get_config: Callable[[str, object], object],
    prompt_block: Callable[[str, str], str],
    temperatures: dict,
    trace_callback: Callable[[dict], None] | None = None,
) -> str:
    sys_prompt = get_config("polish_system_prompt", "") or ""
    prompt = (get_config("polish_light_prompt", "") or "").replace("{text}", text)
    style_boost = prompt_block("polish_style_boost", "")
    if style_boost:
        prompt = f"{style_boost}\n\n{prompt}"
    max_tokens = min(int(len(text) * 2.0), 2600)
    temperature = min(temperatures.get("polish", 0.40), 0.40)
    if trace_callback:
        trace_callback({
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
        })
    result = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if trace_callback:
        trace_callback({"model_answer": result})
    return result


def polish_low_signal(
    text: str,
    model: str,
    *,
    llm: Callable[..., str],
    get_config: Callable[[str, object], object],
    prompt_block: Callable[[str, str], str],
    low_signal_extra_task: str,
    temperatures: dict,
    trace_callback: Callable[[dict], None] | None = None,
) -> str:
    sys_prompt = get_config("polish_system_prompt", "") or ""
    base_prompt = (get_config("polish_light_prompt", "") or "").replace("{text}", text)
    style_boost = prompt_block("polish_style_boost", "")
    if style_boost:
        base_prompt = f"{style_boost}\n\n{base_prompt}"
    extra = f"\n\n{low_signal_extra_task}" if low_signal_extra_task else ""
    prompt = base_prompt + extra
    max_tokens = min(int(len(text) * 2.0), 2600)
    temperature = min(temperatures.get("polish", 0.40), 0.40)
    if trace_callback:
        trace_callback({
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
        })
    result = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if trace_callback:
        trace_callback({"model_answer": result})
    return result


def polish_text_quality(
    text: str,
    model: str,
    *,
    llm: Callable[..., str],
    get_config: Callable[[str, object], object],
    temperatures: dict,
    issues: list[dict] | None = None,
    trace_callback: Callable[[dict], None] | None = None,
) -> str:
    tqc = get_config("text_quality_control", {}) or {}
    rules = tqc.get("repair_rules", []) if isinstance(tqc, dict) else []
    issue_lines = "\n".join(
        f"- {item.get('kind')}: {item.get('reason')}｜例句：{item.get('sample')}"
        for item in (issues or [])
    ) or str(tqc.get("default_issue_lines_text", "（无具体例句，按规则通读修正）") or "（无具体例句，按规则通读修正）")
    rule_lines = "\n".join(f"{idx + 1}. {rule}" for idx, rule in enumerate(rules)) or str(
        tqc.get("default_repair_rule_text", "修顺动作主体、动作目的和句子节奏。") or "修顺动作主体、动作目的和句子节奏。"
    )
    sys_prompt = get_config("polish_system_prompt", "") or ""
    template = str(tqc.get("repair_prompt_template", "") or "").strip()
    if not template:
        template = "{issue_lines}\n\n{rule_lines}\n\n{text}"
    prompt = template.replace("{issue_lines}", issue_lines).replace("{rule_lines}", rule_lines).replace("{text}", text)
    max_tokens = min(int(len(text) * 2.0), 2800)
    temperature = min(temperatures.get("polish", 0.40), 0.35)
    if trace_callback:
        trace_callback({
            "system_prompt": sys_prompt,
            "user_prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "issues": issues or [],
        })
    result = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if trace_callback:
        trace_callback({"model_answer": result})
    return result


__all__ = ["polish", "polish_light", "polish_low_signal", "polish_text_quality"]
