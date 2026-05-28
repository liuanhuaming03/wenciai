"""Current-chapter input extraction.

This module does not plan or generate chapter structure. It only copies the
current chapter fields that already exist in the parsed outline so downstream
scene-card, RAG, and writing steps all read the same source-of-truth object.
"""

from __future__ import annotations

from typing import Any, Callable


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
) -> list[dict]:
    cards = (outline_book or {}).get("chapter_cards", []) or []
    by_no = {
        int(card.get("chapter_no", 0) or 0): _normalize_chapter_card(card, get_config=get_config)
        for card in cards
        if int(card.get("chapter_no", 0) or 0) > 0
    }
    chapters: list[dict] = []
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


__all__ = ["extract_chapter_inputs"]
