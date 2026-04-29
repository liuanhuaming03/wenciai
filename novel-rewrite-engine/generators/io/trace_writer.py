"""RAG/reference trace helpers."""

from __future__ import annotations

import json


def _copy_jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def chapter_reference_payload(ch: dict, scene_card: dict, rag_payload: dict) -> dict:
    payload = rag_payload if isinstance(rag_payload, dict) else {}
    query_labels = payload.get("query_labels") if isinstance(payload.get("query_labels"), list) else []
    group_items = payload.get("group_items") if isinstance(payload.get("group_items"), dict) else {}
    groups = payload.get("groups") if isinstance(payload.get("groups"), dict) else {}
    per_source = payload.get("per_source") if isinstance(payload.get("per_source"), dict) else {}
    per_source_by_label = payload.get("per_source_by_label") if isinstance(payload.get("per_source_by_label"), dict) else {}
    distances_by_label = payload.get("distances_by_label") if isinstance(payload.get("distances_by_label"), dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    return {
        "chapter": int(ch.get("chapter", 0) or 0),
        "plot": str(ch.get("plot", "") or ""),
        "emotion": str(ch.get("emotion", "") or ""),
        "hook": str(ch.get("hook", "") or ""),
        "emotion_arc": str(ch.get("emotion_arc", "") or ""),
        "beat_count": int(ch.get("beat_count", 0) or 0),
        "function": str(ch.get("function", "") or ch.get("chapter_function", "") or ""),
        "scene_card": _copy_jsonable(scene_card or {}),
        "query_labels": list(query_labels),
        "groups": _copy_jsonable(groups),
        "group_items": _copy_jsonable(group_items),
        "per_source": _copy_jsonable(per_source),
        "per_source_by_label": _copy_jsonable(per_source_by_label),
        "distances_by_label": _copy_jsonable(distances_by_label),
        "diagnostics": _copy_jsonable(diagnostics),
    }


__all__ = ["chapter_reference_payload"]
