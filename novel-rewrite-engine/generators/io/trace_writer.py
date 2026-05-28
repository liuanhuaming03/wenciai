"""RAG/reference trace helpers."""

from __future__ import annotations

from generators.core.json_utils import copy_jsonable as _copy_jsonable


def chapter_reference_payload(ch: dict, scene_card: dict, rag_payload: dict) -> dict:
    payload = rag_payload if isinstance(rag_payload, dict) else {}
    scene_card_payload = _copy_jsonable(scene_card or {})
    scene_card_quality = {}
    if isinstance(scene_card_payload, dict):
        raw_quality = scene_card_payload.pop("_scene_card_quality", {})
        scene_card_quality = raw_quality if isinstance(raw_quality, dict) else {}
    query_labels = payload.get("query_labels") if isinstance(payload.get("query_labels"), list) else []
    group_items = payload.get("group_items") if isinstance(payload.get("group_items"), dict) else {}
    groups = payload.get("groups") if isinstance(payload.get("groups"), dict) else {}
    per_source = payload.get("per_source") if isinstance(payload.get("per_source"), dict) else {}
    per_source_by_label = payload.get("per_source_by_label") if isinstance(payload.get("per_source_by_label"), dict) else {}
    distances_by_label = payload.get("distances_by_label") if isinstance(payload.get("distances_by_label"), dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    outline_source_recall = payload.get("outline_source_recall") if isinstance(payload.get("outline_source_recall"), dict) else {}
    field_roles = payload.get("field_roles") if isinstance(payload.get("field_roles"), dict) else {}
    source_progress = ch.get("source_progress_context") if isinstance(ch, dict) else {}
    return {
        "chapter": int(ch.get("chapter", 0) or 0),
        "stage": str(ch.get("stage", "") or ""),
        "stage_label": str(ch.get("stage_label", "") or ""),
        "plot": str(ch.get("plot", "") or ""),
        "article_emotion": _copy_jsonable(ch.get("article_emotion", "")),
        "reader_emotion": _copy_jsonable(ch.get("reader_emotion", "")),
        "pacing": str(ch.get("pacing", "") or ""),
        "source_progress_context": _copy_jsonable(source_progress if isinstance(source_progress, dict) else {}),
        "scene_card": scene_card_payload,
        "scene_card_quality": _copy_jsonable(scene_card_quality),
        "query_labels": list(query_labels),
        "groups": _copy_jsonable(groups),
        "group_items": _copy_jsonable(group_items),
        "per_source": _copy_jsonable(per_source),
        "per_source_by_label": _copy_jsonable(per_source_by_label),
        "distances_by_label": _copy_jsonable(distances_by_label),
        "diagnostics": _copy_jsonable(diagnostics),
        "outline_source_recall": _copy_jsonable(outline_source_recall),
        "field_roles": _copy_jsonable(field_roles),
        "rag_context": str(payload.get("rag_context", "") or ""),
        "final_context": str(payload.get("final_context", "") or payload.get("rag_context", "") or ""),
        "final_context_chars": len(str(payload.get("final_context", "") or payload.get("rag_context", "") or "")),
        "fewshot_examples": str(payload.get("fewshot_examples", "") or ""),
        "fewshot_sources": _copy_jsonable(payload.get("fewshot_sources", []) if isinstance(payload.get("fewshot_sources", []), list) else []),
        "sys_prompt": str(payload.get("sys_prompt", "") or payload.get("system_prompt", "") or ""),
        "system_prompt": str(payload.get("system_prompt", "") or payload.get("sys_prompt", "") or ""),
        "user_prompt": str(payload.get("user_prompt", "") or payload.get("prompt", "") or ""),
        "model_answer": str(payload.get("model_answer", "") or ""),
        "feedback": _copy_jsonable(payload.get("feedback", {}) if isinstance(payload.get("feedback", {}), dict) else {}),
    }


__all__ = ["chapter_reference_payload"]
