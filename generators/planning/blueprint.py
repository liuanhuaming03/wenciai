"""Blueprint extraction helpers."""

from __future__ import annotations

from typing import Callable


def extract_blueprint(
    outline: str,
    model: str,
    *,
    get_config: Callable[[str, object], object],
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    fix_json_llm: Callable[[str, str, str], str],
    prompt_block: Callable[[str, str], str],
    build_framework_guidance: Callable[[str, bool], str],
    temperatures: dict,
    extra_requirement: str = "",
    humanized: bool = False,
) -> dict:
    schema = get_config("blueprint_schema", "{}") or "{}"
    prefix = get_config("blueprint_prompt_prefix", "") or ""
    sys_prompt = get_config("blueprint_system_prompt", "") or ""
    framework_guidance = build_framework_guidance(extra_requirement, humanized)
    prompt = "\n\n".join(
        part
        for part in [
            framework_guidance,
            prompt_block("blueprint_editor_prompt", ""),
            prefix + schema,
            prompt_block("blueprint_quality_boost", ""),
            "Outline:\n" + outline,
        ]
        if str(part or "").strip()
    )

    raw = llm(
        sys_prompt,
        prompt,
        model=model,
        max_tokens=1200,
        temperature=temperatures.get("blueprint", 0.25),
    )
    clean = raw.strip()
    if clean.startswith("```"):
        import re

        clean = re.sub(r"^```[a-z]*\n?", "", clean)
        clean = re.sub(r"\n?```\s*$", "", clean).strip()

    parsed = parse_json(clean, {})
    if not isinstance(parsed, dict) or not parsed.get("genre"):
        print(f"  【蓝图警告】解析失败，修复中...\n  原始返回: {raw[:300]}")
        repaired = fix_json_llm(raw, schema, model)
        parsed = parse_json(repaired, {})
    return parsed if isinstance(parsed, dict) else {}


__all__ = ["extract_blueprint"]
