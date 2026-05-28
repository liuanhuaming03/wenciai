"""Archived: not used by current generation chain.

Chapter input helpers.

The chapter "blueprint" is no longer a generation stage. It is the current
chapter's fields copied from the parsed outline.
"""

from __future__ import annotations

from typing import Callable, Any

from generators.outline_schema import parse_outline_book


def _generation_default(get_config: Callable[[str, object], object], key: str) -> str:
    defaults = get_config("generation_defaults", {}) or {}
    return str(defaults.get(key, "") or "")


def _normalize_chapter_card(card: dict[str, Any], *, get_config: Callable[[str, object], object]) -> dict:
    return {
        "chapter": int(card.get("chapter_no", 0) or 0),
        "stage": str(card.get("stage", "") or ""),
        "stage_label": str(card.get("stage_label", "") or card.get("notes", "") or ""),
        "plot": str(card.get("plot_summary", "") or _generation_default(get_config, "fallback_plot")),
        "article_emotion": str(card.get("article_emotion", "") or ""),
        "reader_emotion": str(card.get("reader_emotion", "") or ""),
        "pacing": str(card.get("pacing", "") or ""),
        "source": "direct_from_outline",
    }


def extract_chapter_inputs(
    outline_book: dict[str, Any],
    *,
    total_chapters: int,
    get_config: Callable[[str, object], object],
) -> list:
    cards = (outline_book or {}).get("chapter_cards", []) or []
    by_no = {
        int(card.get("chapter_no", 0) or 0): _normalize_chapter_card(card, get_config=get_config)
        for card in cards
        if int(card.get("chapter_no", 0) or 0) > 0
    }
    chapters = []
    fallback_plot = _generation_default(get_config, "fallback_plot")
    for chapter_no in range(1, int(total_chapters or 0) + 1):
        chapter = by_no.get(chapter_no)
        if chapter:
            chapters.append(chapter)
        else:
            chapters.append(
                {
                    "chapter": chapter_no,
                    "stage": "",
                    "stage_label": "",
                    "plot": fallback_plot,
                    "article_emotion": "",
                    "reader_emotion": "",
                    "pacing": "",
                    "source": "missing_outline_chapter",
                }
            )
    return chapters


def parse_outline_chapters(
    outline: str,
    *,
    total_chapters: int,
    get_config: Callable[[str, object], object],
) -> list:
    outline_book = parse_outline_book(outline, "runtime_outline.txt")
    return extract_chapter_inputs(outline_book, total_chapters=total_chapters, get_config=get_config)


def plan_chapters(
    outline: str,
    model: str,
    *,
    total_chapters: int,
    get_config: Callable[[str, object], object],
    llm: Callable[..., str],
    parse_json: Callable[[str, object], object],
    fix_json_llm: Callable[[str, str, str, str], str],
    temperatures: dict,
    trace_callback: Callable[[dict], None] | None = None,
) -> list:
    del model, llm, parse_json, fix_json_llm, temperatures
    result = parse_outline_chapters(outline, total_chapters=total_chapters, get_config=get_config)
    missing = [item["chapter"] for item in result if item.get("source") == "missing_outline_chapter"]
    print(f"  【章节输入】已从梗概解析{len(result)}章。")
    if trace_callback:
        trace_callback({
            "mode": "direct_from_outline",
            "system_prompt": "",
            "user_prompt": "",
            "raw_response": "",
            "repair_triggered": False,
            "missing_outline_chapters": missing,
            "parsed": result,
            "normalized_plan": result,
        })
    return result


__all__ = ["extract_chapter_inputs", "parse_outline_chapters", "plan_chapters"]
