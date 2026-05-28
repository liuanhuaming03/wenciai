"""Runtime retrieval implementation used by the novel generator."""

from __future__ import annotations

import json
import re
from typing import Callable

DEFAULT_ROUTE_SPECS = [
    ("对话参考片段", "dialogue", ""),
    ("动作描写参考片段", "action", ""),
    ("情绪参考片段", "emotion", ""),
    ("冲突/反击参考片段", "conflict", ""),
    ("叙事推进参考片段", "progression", ""),
    ("章尾钩子参考片段", "hook", ""),
]


def _route_specs_from_config(get_config: Callable[[str, object], object]) -> list[tuple[str, str, str]]:
    specs = get_config("rag_settings.route_specs", []) or []
    out: list[tuple[str, str, str]] = []
    for item in specs:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "") or "").strip()
        route = str(item.get("route", "") or "").strip()
        intent = str(item.get("intent", "") or "").strip()
        if label and route:
            out.append((label, route, intent))
    return out or DEFAULT_ROUTE_SPECS


def trim_query_text_complete(text: str, max_chars: int, *, min_chars: int = 24) -> str:
    s = (text or "").strip()
    if max_chars <= 0 or not s:
        return ""
    if len(s) <= max_chars:
        return s
    units = re.findall(r"[^。！？；;，,\n]+[。！？；;，,]?", s)
    chunks: list[str] = []
    used = 0
    for unit in units:
        unit = unit.strip()
        if not unit:
            continue
        if used + len(unit) > max_chars:
            break
        chunks.append(unit)
        used += len(unit)
    candidate = "".join(chunks).strip()
    return candidate if len(candidate) >= min_chars else s[:max_chars].strip()


def _query_field(label: str, value: object, *, max_chars: int | None = None, min_chars: int = 12) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if max_chars is not None:
        text = trim_query_text_complete(text, max_chars, min_chars=min_chars)
    return f"{label}:{text}" if text else ""


def build_priority_query(parts: list[tuple[int, str]], *, max_chars: int, min_field_chars: int = 24) -> str:
    ordered = [(priority, idx, str(text or "").strip()) for idx, (priority, text) in enumerate(parts) if str(text or "").strip()]
    ordered.sort(key=lambda item: (item[0], item[1]))
    chunks: list[str] = []
    used = 0
    for _priority, _idx, text in ordered:
        available = max_chars - used - (1 if chunks else 0)
        if available <= 0:
            break
        if len(text) > available:
            text = trim_query_text_complete(text, available, min_chars=min_field_chars)
        if not text:
            continue
        chunks.append(text)
        used += len(text) + (1 if chunks else 0)
    return "\n".join(chunks).strip()


def _split_words(text: str) -> list[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = re.split(r"[|｜,，、/；;\s\n]+", raw)
    return [part.strip() for part in parts if part.strip()]


def _keyword_score(meta: dict, words: list[str]) -> tuple[float, list[str]]:
    if not words:
        return 0.0, []
    hay = "\n".join(str(meta.get(key, "") or "") for key in (
        "keyword_text", "world_setting", "genre", "core_trope", "character_tags",
        "stage_label", "article_emotion", "reader_emotion", "pacing", "snippet_route",
    ))
    hits = [word for word in words if word and word in hay]
    return len(hits) / max(len(words), 1), hits


def _extract_query_payload(res):
    docs = (res or {}).get("documents", [[]])
    metas = (res or {}).get("metadatas", [[]])
    dists = (res or {}).get("distances", [[]])
    scores = (res or {}).get("scores", [[]])
    return (
        docs[0] if docs and isinstance(docs[0], list) else [],
        metas[0] if metas and isinstance(metas[0], list) else [],
        dists[0] if dists and isinstance(dists[0], list) else [],
        scores[0] if scores and isinstance(scores[0], list) else [],
    )


def _collection_records(col, limit: int = 20000) -> list[tuple[str, dict]]:
    try:
        result = col.get(limit=limit, offset=0, include=["documents", "metadatas"])
    except Exception:
        return []
    docs = result.get("documents", []) or []
    metas = result.get("metadatas", []) or []
    return [(str(doc or ""), meta or {}) for doc, meta in zip(docs, metas)]


def _outline_keyword_words(payload: dict) -> list[str]:
    words: list[str] = []
    for key in ("world_setting", "original_genre"):
        words.extend(_split_words(payload.get(key, "")))
    words.extend(_split_words(payload.get("genre_tags", [])))
    words.extend(_split_words(payload.get("core_trope", [])))
    for card in (payload.get("chapter_cards", []) or [])[:4]:
        words.extend(_split_words(card.get("stage", "")))
        words.extend(_split_words(card.get("article_emotion", [])))
        words.extend(_split_words(card.get("reader_emotion", [])))
        words.extend(_split_words(card.get("pacing", "")))
    return list(dict.fromkeys(words))[:40]


def _outline_vector_queries(payload: dict, build_outline_book_retrieval_text: Callable[[dict], str]) -> list[dict]:
    return [
        {
            "section_key": "outline_book",
            "query": build_priority_query([
                (0, _query_field("核心冲突", payload.get("core_conflict", ""), max_chars=180)),
                (1, _query_field("故事背景", payload.get("story_background", ""), max_chars=180)),
                (1, _query_field("关系概述", payload.get("relationship_summary", ""), max_chars=160)),
                (1, _query_field("主角画像", payload.get("protagonist_profile", ""), max_chars=160)),
                (2, _query_field("结局", payload.get("ending_summary", ""), max_chars=140)),
            ], max_chars=700),
        },
        {
            "section_key": "chapter_card",
            "query": "\n".join(f"剧情:{card.get('plot_summary', '')}" for card in (payload.get("chapter_cards", []) or [])[:4])[:700],
        },
        {
            "section_key": "character_profile",
            "query": "\n".join(
                f"{item.get('name','')} {item.get('relationship_position','')} {item.get('personality','')}"
                for item in (payload.get("character_list", []) or [])[:6]
            )[:700],
        },
    ]


def get_top_sources_from_outline(
    outline: str,
    *,
    outline_book: dict | None = None,
    outline_rag_cfg: dict,
    outline_rag_enabled: Callable[[], bool],
    get_outline_collection: Callable[[], object],
    outline_query_section_keys: Callable[[], list[str]],
    parse_outline_book: Callable[[str, str], dict],
    build_outline_book_retrieval_text: Callable[[dict], str],
) -> list:
    del outline_query_section_keys
    if not outline_rag_enabled():
        return []
    col = get_outline_collection()
    if not col:
        return []
    payload = outline_book if isinstance(outline_book, dict) else parse_outline_book(outline, "runtime_outline.txt")
    top_n = int(outline_rag_cfg.get("top_n_sources", 8))
    keyword_words = _outline_keyword_words(payload)
    keyword_hits: list[dict] = []
    vector_hits: list[dict] = []
    aggregated: dict[str, dict] = {}

    for _doc, meta in _collection_records(col):
        source = str(meta.get("source", "") or "").strip()
        if not source:
            continue
        score, hits = _keyword_score(meta, keyword_words)
        if score <= 0:
            continue
        item = aggregated.setdefault(source, {"source": source, "title": str(meta.get("title", "") or ""), "keyword_score": 0.0, "vector_score": 0.0, "keyword_hits": [], "vector_hits": [], "section_keys": set()})
        item["keyword_score"] += score
        item["keyword_hits"].extend(h for h in hits if h not in item["keyword_hits"])
        if meta.get("section_key"):
            item["section_keys"].add(str(meta.get("section_key")))
        keyword_hits.append({"source": source, "title": item["title"], "section_key": str(meta.get("section_key", "")), "score": round(score, 4), "hits": hits[:8]})

    for query_item in _outline_vector_queries(payload, build_outline_book_retrieval_text):
        query = str(query_item.get("query", "") or "").strip()
        section_key = str(query_item.get("section_key", "") or "")
        if not query:
            continue
        try:
            res = col.query(query_texts=[query], n_results=max(top_n * 4, 16), where={"section_key": section_key})
        except Exception:
            res = col.query(query_texts=[query], n_results=max(top_n * 4, 16))
        _docs, metas, dists, scores = _extract_query_payload(res)
        for idx, meta in enumerate(metas):
            source = str((meta or {}).get("source", "") or "").strip()
            if not source:
                continue
            score = scores[idx] if idx < len(scores) and scores[idx] is not None else (1.0 / (1.0 + float(dists[idx])) if idx < len(dists) and dists[idx] is not None else 0.0)
            item = aggregated.setdefault(source, {"source": source, "title": str(meta.get("title", "") or ""), "keyword_score": 0.0, "vector_score": 0.0, "keyword_hits": [], "vector_hits": [], "section_keys": set()})
            item["vector_score"] += float(score)
            item["vector_hits"].append({"section_key": section_key, "score": round(float(score), 6)})
            if meta.get("section_key"):
                item["section_keys"].add(str(meta.get("section_key")))
            vector_hits.append({"source": source, "title": item["title"], "section_key": section_key, "score": round(float(score), 6)})

    merged = []
    for item in aggregated.values():
        source_diversity = min(len(item["section_keys"]) * 0.04, 0.12)
        merged_score = item["keyword_score"] * 0.35 + item["vector_score"] * 0.65 + source_diversity
        merged.append({
            "source": item["source"],
            "title": item["title"],
            "score": round(merged_score, 6),
            "keyword_score": round(item["keyword_score"], 6),
            "vector_score": round(item["vector_score"], 6),
            "section_keys": sorted(item["section_keys"]),
            "keyword_hits": item["keyword_hits"][:10],
            "vector_hits": item["vector_hits"][:10],
        })
    merged.sort(key=lambda item: (-item["score"], item["source"]))
    hits = merged[:top_n]
    merged_source_scores = [{key: value for key, value in item.items() if key != "outline_recall_trace"} for item in hits]
    trace = {
        "keyword_hits": sorted(keyword_hits, key=lambda item: -item["score"])[:30],
        "vector_hits": sorted(vector_hits, key=lambda item: -item["score"])[:30],
        "merged_source_scores": merged_source_scores,
    }
    for hit in hits:
        hit["outline_recall_trace"] = trace
    return hits


def _and_where(*clauses: dict | None) -> dict:
    flat: list[dict] = []
    for clause in clauses:
        if not clause:
            continue
        if "$and" in clause and isinstance(clause["$and"], list):
            flat.extend(item for item in clause["$and"] if item)
        else:
            flat.append(clause)
    if not flat:
        return {}
    return flat[0] if len(flat) == 1 else {"$and": flat}


def _source_aliases_for_filter(source: str) -> list[str]:
    s = str(source or "").strip()
    if not s:
        return []
    base = s.replace("\\", "/").split("/")[-1]
    stem = re.sub(r"\.txt$", "", base, flags=re.I)
    plain = re.sub(r"_拆解结果$", "", stem)
    aliases = [s, base, stem, f"{stem}.txt", plain, f"{plain}.txt"]
    return list(dict.fromkeys(alias for alias in aliases if alias))


def _candidate_source_where(sources: list | None, *, max_sources: int = 20) -> tuple[dict, list[str], list[str]]:
    ids: list[str] = []
    aliases: list[str] = []
    for item in sources or []:
        src = item.get("source") if isinstance(item, dict) else item
        if not str(src or "").strip():
            continue
        ids.append(str(src).strip())
        aliases.extend(_source_aliases_for_filter(str(src)))
        if len(ids) >= max_sources:
            break
    aliases = list(dict.fromkeys(aliases))
    return ({"source": {"$in": aliases}} if aliases else {}), ids, aliases


def _scene_card_text(scene_card: dict) -> str:
    parts = [str((scene_card or {}).get("opening", "") or ""), str((scene_card or {}).get("chapter_end_hook", "") or "")]
    for scene in (scene_card or {}).get("scenes", []) or []:
        if not isinstance(scene, dict):
            continue
        parts.extend([str(scene.get("entry", "") or ""), str(scene.get("exit", "") or ""), str(scene.get("scene_purpose", "") or "")])
        for beat in scene.get("beats", []) or []:
            if isinstance(beat, dict):
                parts.append(str(beat.get("beat", "") or ""))
    return "\n".join(part for part in parts if part.strip())


def _chapter_keywords(ch: dict, route: str) -> list[str]:
    words = [route]
    for key in ("stage_label", "pacing", "emotion"):
        words.extend(_split_words((ch or {}).get(key, "")))
    words.extend(_split_words((ch or {}).get("article_emotion", [])))
    words.extend(_split_words((ch or {}).get("reader_emotion", [])))
    return list(dict.fromkeys(words))[:20]


def _trace_item(doc, meta, dist, *, max_each: int, normalize_source_name: Callable[[str], str], trim_to_sentence_boundary: Callable[[str, int], str]) -> dict:
    s = trim_to_sentence_boundary(str(doc or ""), max_each)
    return {
        "text": s,
        "source": normalize_source_name(str((meta or {}).get("source", "") or "unknown")),
        "title": str((meta or {}).get("title", "") or ""),
        "chunk_id": str((meta or {}).get("chunk_id", "") or ""),
        "chapter_no": str((meta or {}).get("chapter_no", "") or ""),
        "record_type": str((meta or {}).get("record_type", "") or ""),
        "snippet_route": str((meta or {}).get("snippet_route", "") or ""),
        "chunk_level": str((meta or {}).get("chunk_level", "") or ""),
        "content_role": str((meta or {}).get("content_role", "") or ""),
        "stage_label": str((meta or {}).get("stage_label", "") or ""),
        "plot": str((meta or {}).get("plot", "") or ""),
        "article_emotion": str((meta or {}).get("article_emotion", "") or ""),
        "reader_emotion": str((meta or {}).get("reader_emotion", "") or ""),
        "pacing": str((meta or {}).get("pacing", "") or ""),
        "sentence_count": int((meta or {}).get("sentence_count", 0) or 0),
        "char_len": int((meta or {}).get("char_len", len(s)) or len(s)),
        "query_score": None if (meta or {}).get("_query_score") in (None, "") else round(float((meta or {}).get("_query_score")), 6),
        "distance": None if dist is None else round(float(dist), 6),
    }


def _sample(candidates: list[tuple], *, normalize_source_name, trim_to_sentence_boundary, max_items: int = 8) -> list[dict]:
    return [
        _trace_item(doc, meta, dist, max_each=260, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary)
        for doc, meta, dist in (candidates or [])[:max_items]
    ]


def build_chapter_query_brief(ch: dict, scene_card: dict | None, *, max_chars: int = 180) -> str:
    return trim_query_text_complete("\n".join([
        str((ch or {}).get("plot", "") or ""),
        _scene_card_text(scene_card or {}),
        str((ch or {}).get("hook", "") or ""),
    ]), max_chars, min_chars=30)


def get_rag_bundle_with_trace(
    outline: str,
    ch: dict,
    scene_card: dict,
    prev_summary: dict,
    *,
    sources: list | None = None,
    is_ch4: bool = False,
    rag_cfg: dict,
    rag_enabled: Callable[[], bool],
    get_rag_collection: Callable[[], object],
    source_names: Callable[[list], list[str]],
    build_source_limits: Callable[[list, int], dict],
    build_source_prior_map: Callable[[list], dict],
    normalize_source_name: Callable[[str], str],
    load_sentence_templates: Callable[[], dict],
    target_emotion_tags: Callable[..., list[str]],
    target_reader_effect_tags: Callable[..., list[str]],
    target_pacing_tags: Callable[..., list[str]],
    target_body_reaction_tags: Callable[..., list[str]],
    target_action_patterns: Callable[..., list[str]],
    rerank_chunk_candidates: Callable[..., list[tuple]],
    style_route_candidate_ok: Callable[[str, str, dict], bool],
    trim_to_sentence_boundary: Callable[[str, int], str],
    parse_outline_book: Callable[[str, str], dict],
    get_config: Callable[[str, object], object],
) -> tuple[str, dict]:
    del outline, prev_summary, is_ch4, load_sentence_templates, target_emotion_tags, target_reader_effect_tags, target_pacing_tags, target_body_reaction_tags, target_action_patterns, parse_outline_book
    if not rag_enabled():
        return "", {}
    col = get_rag_collection()
    if not col:
        return "", {}

    per_k = int(rag_cfg.get("per_query_top_k", 4))
    max_each = int(rag_cfg.get("max_chunk_chars", 600))
    max_total = int(rag_cfg.get("max_total_chars", 2500))
    max_candidate_sources = int(rag_cfg.get("max_candidate_sources", 20) or 20)
    source_filter, candidate_book_ids, candidate_source_aliases = _candidate_source_where(sources or [], max_sources=max_candidate_sources)
    source_names(sources or [])
    source_limits = build_source_limits(sources or [], int(rag_cfg.get("max_per_source", 3)))
    source_priors = build_source_prior_map(sources or [])
    outline_trace = {}
    if sources:
        for item in sources:
            if isinstance(item, dict) and item.get("outline_recall_trace"):
                outline_trace = item.get("outline_recall_trace") or {}
                break

    chapter_query = build_chapter_query_brief(ch or {}, scene_card or {}, max_chars=220)
    scene_text = _scene_card_text(scene_card or {})
    groups: dict[str, list[str]] = {}
    group_items: dict[str, list[dict]] = {}
    diagnostics: dict[str, dict] = {}
    per_source_by_label: dict[str, dict] = {}
    distances_by_label: dict[str, list[float]] = {}

    route_specs = _route_specs_from_config(get_config)
    for label, route, intent in route_specs:
        vector_query = build_priority_query([
            (0, _query_field("剧情", (ch or {}).get("plot", ""), max_chars=180, min_chars=20)),
            (1, _query_field("场景卡", scene_text, max_chars=260, min_chars=20)),
            (1, _query_field("路由目标", intent, max_chars=80, min_chars=4)),
        ], max_chars=int(rag_cfg.get("max_query_chars", 600)))
        keyword_words = _chapter_keywords(ch or {}, route)
        base_where = {"snippet_route": route}
        if route == "progression":
            base_where = {"record_type": "body_chunk"}
        where_filter = _and_where(base_where, source_filter)
        diagnostics[label] = {
            "requested": per_k,
            "keyword_conditions": {
                "stage_label": (ch or {}).get("stage_label", ""),
                "article_emotion": (ch or {}).get("article_emotion", []),
                "reader_emotion": (ch or {}).get("reader_emotion", []),
                "pacing": (ch or {}).get("pacing", ""),
                "snippet_route": route,
            },
            "vector_query": vector_query,
            "chapter_query_brief": chapter_query,
            "candidate_book_ids": candidate_book_ids,
            "candidate_source_aliases": candidate_source_aliases,
            "source_filter_enabled": bool(source_filter),
            "keyword_hits": [],
            "stages": [],
            "selected": 0,
        }
        query_fetch_k = max(per_k * int(rag_cfg.get("query_fetch_multiplier", 8)), int(rag_cfg.get("query_fetch_min", 24)))
        try:
            res = col.query(query_texts=[vector_query], n_results=query_fetch_k, where=where_filter)
        except Exception as exc:
            diagnostics[label]["stages"].append({"stage": "route_vector", "where_error": str(exc)[:180], "raw_hits": 0, "quality_hits": 0, "reranked_hits": 0})
            continue
        docs, metas, dists, scores = _extract_query_payload(res)
        candidates = []
        for idx, (doc, meta) in enumerate(zip(docs, metas)):
            meta = dict(meta or {})
            meta["_query_score"] = float(scores[idx]) if idx < len(scores) and scores[idx] is not None else None
            score, hits = _keyword_score(meta, keyword_words)
            if hits:
                diagnostics[label]["keyword_hits"].append({"chunk_id": meta.get("chunk_id", ""), "source": meta.get("source", ""), "score": round(score, 4), "hits": hits[:8]})
            candidates.append((doc, meta, dists[idx] if idx < len(dists) else None))
        reranked = rerank_chunk_candidates(
            label,
            "\n".join([chapter_query, scene_text, " ".join(keyword_words)]),
            candidates,
            source_priors=source_priors,
        )
        stage_info = {
            "stage": "route_keyword_vector",
            "raw_hits": len(docs),
            "quality_hits": len(candidates),
            "reranked_hits": len(reranked),
            "_vector_recall_sample": _sample(candidates, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary),
            "_keyword_recall_sample": diagnostics[label]["keyword_hits"][:8],
            "_pre_rerank_sample": _sample(candidates, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary),
            "_post_rerank_sample": _sample(reranked, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary),
        }
        selected: list[dict] = []
        seen_text: set[str] = set()
        per_label_sources: dict[str, int] = {}
        distances: list[float] = []
        for doc, meta, dist in reranked:
            if len(selected) >= per_k:
                break
            text_key = re.sub(r"\s+", "", str(doc or ""))
            if not text_key or text_key in seen_text:
                continue
            src = normalize_source_name(str((meta or {}).get("source", "") or "unknown"))
            if per_label_sources.get(src, 0) >= source_limits.get(src, int(rag_cfg.get("max_per_source_per_label", 3))):
                continue
            seen_text.add(text_key)
            per_label_sources[src] = per_label_sources.get(src, 0) + 1
            item = _trace_item(doc, meta, dist, max_each=max_each, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary)
            selected.append(item)
            if dist is not None:
                distances.append(float(dist))
        stage_info["selected_after"] = len(selected)
        diagnostics[label]["stages"].append(stage_info)
        diagnostics[label]["selected"] = len(selected)
        diagnostics[label]["per_source"] = per_label_sources
        if selected:
            groups[label] = [item["text"] for item in selected]
            group_items[label] = selected
            distances_by_label[label] = distances
        per_source_by_label[label] = per_label_sources

    trace = {
        "outline_source_recall": outline_trace,
        "query_labels": [label for label, _route, _intent in route_specs],
        "groups": groups,
        "group_items": group_items,
        "per_source_by_label": per_source_by_label,
        "distances_by_label": distances_by_label,
        "diagnostics": diagnostics,
        "field_roles": {
            "keyword_fields": ["stage_label", "article_emotion", "reader_emotion", "pacing", "snippet_route"],
            "vector_fields": ["chapter.plot", "scene_card.opening", "scene_card.scenes.entry", "scene_card.scenes.exit", "scene_card.scenes.scene_purpose", "scene_card.scenes.beats.beat", "chapter_end_hook"],
            "route_fields": ["snippet_route"],
            "debug_fields": [],
        },
    }
    if not groups:
        return "", trace

    sections: list[str] = []
    total = 0
    seen_ctx: set[str] = set()
    for label, _route, _intent in route_specs:
        lines: list[str] = []
        for text in groups.get(label, []):
            if text in seen_ctx:
                continue
            if total + len(text) > max_total:
                break
            lines.append(text)
            seen_ctx.add(text)
            total += len(text)
        if lines:
            sections.append(f"[{label}]\n" + "\n".join(lines))
        if total >= max_total:
            break
    return "\n\n".join(sections), trace


def get_rag_bundle(*args, **kwargs) -> str:
    ctx, _ = get_rag_bundle_with_trace(*args, **kwargs)
    return ctx


def build_outline_query(outline: str, *, outline_rag_cfg: dict, parse_outline_book: Callable[[str, str], dict], build_outline_book_retrieval_text: Callable[[dict], str]) -> str:
    del outline_rag_cfg
    return build_outline_book_retrieval_text(parse_outline_book(outline, "runtime_outline.txt"))


def build_query_stage_plan(**kwargs) -> list[dict]:
    return [{"name": "route_keyword_vector", "where": kwargs.get("base_where") or {}, "signature": json.dumps(kwargs.get("base_where") or {}, ensure_ascii=False, sort_keys=True)}]


__all__ = [
    "build_outline_query",
    "build_query_stage_plan",
    "get_rag_bundle",
    "get_rag_bundle_with_trace",
    "get_top_sources_from_outline",
]
