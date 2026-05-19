"""Runtime retrieval implementation used by the novel generator."""

from __future__ import annotations

import json
import re
from typing import Callable


OUTLINE_QUERY_WEIGHTS = {
    "outline_book": 0.42,
    "chapter_card": 0.40,
    "character_profile": 0.18,
}


def trim_query_text(text: str, max_chars: int) -> str:
    """Trim query text near a readable boundary instead of cutting mid-sentence."""
    s = (text or "").strip()
    if max_chars <= 0 or not s:
        return ""
    if len(s) <= max_chars:
        return s

    window = s[:max_chars]
    min_boundary = max(12, int(max_chars * 0.55))
    boundary_chars = "\n。！？；;，,、：: "
    best_idx = -1
    best_include = 0
    for ch in boundary_chars:
        idx = window.rfind(ch)
        if idx >= min_boundary and idx > best_idx:
            best_idx = idx
            best_include = 0 if ch.isspace() else 1
    if best_idx != -1:
        trimmed = window[: best_idx + best_include].strip()
        if trimmed:
            return trimmed
    return window.strip()


def trim_query_text_complete(text: str, max_chars: int, *, min_chars: int = 24) -> str:
    """Return a prefix that ends at a readable boundary; never return a raw half-clause cut."""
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
        sep_len = 1 if chunks else 0
        if used + sep_len + len(unit) > max_chars:
            break
        chunks.append(unit)
        used += sep_len + len(unit)
    candidate = "".join(chunks).strip()
    if len(candidate) >= min_chars:
        return candidate
    return ""


def _query_field(label: str, value: object, *, max_chars: int | None = None, min_chars: int = 12) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if max_chars is not None:
        text = trim_query_text_complete(text, max_chars, min_chars=min_chars)
    if not text:
        return ""
    return f"{label}:{text}"


def _compact_items(items: list[object], *, limit: int = 3, item_chars: int = 80) -> list[str]:
    out: list[str] = []
    for item in items:
        text = trim_query_text_complete(str(item or "").strip(), item_chars, min_chars=8)
        if text:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def build_priority_query(parts: list[tuple[int, str]], *, max_chars: int, min_field_chars: int = 24) -> str:
    """Build a query by keeping complete high-priority fields and skipping overflow fields."""
    ordered = [
        (priority, idx, (text or "").strip())
        for idx, (priority, text) in enumerate(parts)
        if (text or "").strip()
    ]
    ordered.sort(key=lambda item: (item[0], item[1]))

    chunks: list[str] = []
    used = 0
    for priority, _idx, text in ordered:
        sep_len = 1 if chunks else 0
        available = max_chars - used - sep_len
        if available <= 0:
            break
        if len(text) > available:
            text = trim_query_text_complete(text, available, min_chars=min_field_chars)
        if not text:
            continue
        chunks.append(text)
        used += len(text) + sep_len
        if used >= max_chars:
            break
    return "\n".join(chunks).strip()


def build_chapter_query_brief(ch: dict, scene_card: dict | None, *, max_chars: int = 140) -> str:
    """Build a short complete chapter brief for route queries."""
    key_events = "、".join(str(x).strip() for x in (ch or {}).get("key_events", []) or [] if str(x).strip())
    raw_beats = [
        str(item.get("beat", "")).strip()
        for item in (scene_card or {}).get("beats", []) or []
        if isinstance(item, dict) and str(item.get("beat", "")).strip()
    ]
    beat_texts = _compact_items(raw_beats, limit=2, item_chars=60)
    candidates = []
    for item in [
        str((ch or {}).get("plot", "") or "").strip(),
        str((scene_card or {}).get("opening", "") or "").strip(),
        key_events,
        "；".join(beat_texts),
    ]:
        item = item.rstrip("。").strip()
        if not item:
            continue
        current = "。".join(candidates)
        if current and (item in current or current in item):
            continue
        candidates.append(item)
    text = "。".join(candidates)
    brief = trim_query_text_complete(text, max_chars, min_chars=30)
    if brief and not re.search(r"[。！？；;，,]$", brief) and len(brief) < max_chars:
        brief += "。"
    return brief


def _build_weighted_outline_queries(
    outline: str,
    blueprint: dict,
    *,
    outline_rag_cfg: dict,
    parse_outline_book: Callable[[str, str], dict],
    build_outline_book_retrieval_text: Callable[[dict], str],
) -> list[dict]:
    payload = parse_outline_book(outline, "runtime_outline.txt")
    queries = []
    for key, weight in OUTLINE_QUERY_WEIGHTS.items():
        if key == "outline_book":
            value = build_outline_book_retrieval_text(payload)
        elif key == "chapter_card":
            chapter_lines = []
            for card in (payload.get("chapter_cards", []) or [])[:4]:
                chapter_lines.append(
                    "\n".join([
                        f"第{card.get('chapter_no')}章",
                        f"阶段:{card.get('stage', '')}",
                        f"功能:{card.get('chapter_function', '')}",
                        f"剧情:{card.get('plot_summary', '')}",
                        f"冲突:{'|'.join(card.get('conflict_type', []) or [])}",
                    ])
                )
            value = "\n\n".join(chapter_lines)
        else:
            value = "\n".join([
                f"{item.get('name','')}|{item.get('role_type','')}|{item.get('personality','')}"
                for item in (payload.get("character_profiles", []) or [])[:5]
            ])
        if not value:
            continue
        max_query = int(outline_rag_cfg.get("max_query_chars", 800))
        content_budget = max(220, max_query - 180)
        query = build_priority_query([
            (0, f"section:{key}"),
            (0, _query_field("内容", value, max_chars=content_budget, min_chars=40)),
            (1, _query_field("题材", (blueprint or {}).get("genre", ""), max_chars=50, min_chars=2)),
            (1, _query_field("主角", (blueprint or {}).get("protagonist", ""), max_chars=50, min_chars=2)),
            (1, _query_field("冲突", (blueprint or {}).get("core_conflict", ""), max_chars=100, min_chars=8)),
        ], max_chars=max_query)
        queries.append({
            "section_key": key,
            "query": query,
            "weight": float(weight),
        })
    return queries


def build_outline_query(
    outline: str,
    blueprint: dict,
    *,
    outline_rag_cfg: dict,
    parse_outline_book: Callable[[str, str], dict],
    build_outline_book_retrieval_text: Callable[[dict], str],
) -> str:
    payload = parse_outline_book(outline, "runtime_outline.txt")
    max_chars = int(outline_rag_cfg.get("max_query_chars", 800))
    content_budget = max(220, max_chars - 180)
    return build_priority_query([
        (0, _query_field("梗概", build_outline_book_retrieval_text(payload), max_chars=content_budget, min_chars=80)),
        (1, _query_field("题材", (blueprint or {}).get("genre", ""), max_chars=50, min_chars=2)),
        (1, _query_field("主角", (blueprint or {}).get("protagonist", ""), max_chars=50, min_chars=2)),
        (1, _query_field("冲突", (blueprint or {}).get("core_conflict", ""), max_chars=100, min_chars=8)),
    ], max_chars=max_chars)


def get_top_sources_from_outline(
    outline: str,
    blueprint: dict,
    *,
    outline_rag_cfg: dict,
    outline_rag_enabled: Callable[[], bool],
    get_outline_collection: Callable[[], object],
    outline_query_section_keys: Callable[[], list[str]],
    parse_outline_book: Callable[[str, str], dict],
    build_outline_book_retrieval_text: Callable[[dict], str],
) -> list:
    if not outline_rag_enabled():
        return []
    col = get_outline_collection()
    if not col:
        return []
    top_n = int(outline_rag_cfg.get("top_n_sources", 8))
    query = build_outline_query(
        outline,
        blueprint,
        outline_rag_cfg=outline_rag_cfg,
        parse_outline_book=parse_outline_book,
        build_outline_book_retrieval_text=build_outline_book_retrieval_text,
    )
    weighted_queries = _build_weighted_outline_queries(
        outline,
        blueprint,
        outline_rag_cfg=outline_rag_cfg,
        parse_outline_book=parse_outline_book,
        build_outline_book_retrieval_text=build_outline_book_retrieval_text,
    )
    section_keys = outline_query_section_keys()
    query_limit = max(top_n * max(4, len(section_keys) or 1), top_n)

    def run_query(query_text: str, where_filter=None):
        kwargs = {
            "query_texts": [query_text],
            "n_results": query_limit,
            "include": ["metadatas", "distances", "scores"],
        }
        if where_filter:
            kwargs["where"] = where_filter
        return col.query(**kwargs)

    aggregated = {}

    def absorb_result(res, weight: float):
        metas = (res or {}).get("metadatas", [[]])
        dists = (res or {}).get("distances", [[]])
        scores = (res or {}).get("scores", [[]])
        metas_local = metas[0] if metas and isinstance(metas[0], list) else []
        dists_local = dists[0] if dists and isinstance(dists[0], list) else []
        scores_local = scores[0] if scores and isinstance(scores[0], list) else []
        for idx, m in enumerate(metas_local):
            if not isinstance(m, dict):
                continue
            src = str(m.get("source", "") or "").strip()
            if not src:
                continue
            dist = dists_local[idx] if idx < len(dists_local) else None
            score = scores_local[idx] if idx < len(scores_local) else None
            sim = max(float(score or 0.0), 0.0)
            if sim <= 0.0 and dist is not None:
                sim = 1.0 / (1.0 + max(float(dist), 0.0))
            section_key = str(m.get("section_key", "") or "").strip()
            cur = aggregated.setdefault(src, {
                "source": src,
                "title": str(m.get("title", "") or "").strip(),
                "distance": None,
                "score": 0.0,
                "hit_count": 0,
                "section_keys": set(),
                "weighted_hits": 0.0,
            })
            cur["hit_count"] += 1
            cur["score"] += sim * weight
            cur["weighted_hits"] += weight
            if dist is not None:
                cur["distance"] = float(dist) if cur["distance"] is None else min(cur["distance"], float(dist))
            if section_key:
                cur["section_keys"].add(section_key)

    if weighted_queries:
        for item in weighted_queries:
            section_key = str(item.get("section_key", "")).strip()
            qtext = str(item.get("query", "")).strip()
            weight = float(item.get("weight", 0.0) or 0.0)
            if not qtext or not section_key:
                continue
            try:
                res = run_query(qtext, {"section_key": section_key})
            except Exception:
                try:
                    res = run_query(qtext)
                except Exception as exc:
                    print(f"【梗概RAG】分字段检索失败：{exc}")
                    continue
            absorb_result(res, max(weight, 0.01))
    else:
        where_filter = {"section_key": {"$in": section_keys}} if section_keys else None
        try:
            res = run_query(query, where_filter)
        except Exception as exc:
            if where_filter:
                try:
                    res = run_query(query)
                except Exception as inner_exc:
                    print(f"【梗概RAG】检索失败：{inner_exc}")
                    return []
            else:
                print(f"【梗概RAG】检索失败：{exc}")
                return []
        absorb_result(res, 1.0)

    hits = sorted(
        aggregated.values(),
        key=lambda item: (
            -item["score"],
            -len(item["section_keys"]),
            item["distance"] if item["distance"] is not None else float("inf"),
            item["source"],
        ),
    )[:top_n]
    for hit in hits:
        hit["distance"] = None if hit["distance"] is None else round(float(hit["distance"]), 6)
        hit["score"] = round(float(hit["score"]), 6)
        hit["weighted_hits"] = round(float(hit.get("weighted_hits", 0.0) or 0.0), 3)
        hit["section_keys"] = sorted(hit["section_keys"])
    return hits


def _where_clauses(where_filter: dict | None) -> list[dict]:
    if not where_filter:
        return []
    if "$and" in where_filter and isinstance(where_filter.get("$and"), list):
        return [item for item in where_filter.get("$and", []) if isinstance(item, dict) and item]
    if len(where_filter) <= 1:
        return [where_filter]
    return [{key: value} for key, value in where_filter.items()]


def _and_where(*clauses: dict | None) -> dict:
    flat: list[dict] = []
    for clause in clauses:
        flat.extend(_where_clauses(clause))
    flat = [item for item in flat if item]
    if not flat:
        return {}
    if len(flat) == 1:
        return flat[0]
    return {"$and": flat}


def _source_aliases_for_filter(source: str) -> list[str]:
    s = str(source or "").strip()
    if not s:
        return []
    aliases: list[str] = []

    def add(value: str) -> None:
        value = str(value or "").strip()
        if value and value not in aliases:
            aliases.append(value)

    add(s)
    base = s.replace("\\", "/").split("/")[-1]
    add(base)
    stem = re.sub(r"\.txt$", "", base, flags=re.I)
    add(stem)
    add(f"{stem}.txt")
    plain = re.sub(r"_拆解结果$", "", stem)
    add(plain)
    add(f"{plain}.txt")
    match = re.match(r"^0*(\d+)_(.+)$", plain)
    if match:
        number = int(match.group(1))
        suffix = match.group(2)
        for width in (2, 3):
            add(f"{number:0{width}d}_{suffix}")
            add(f"{number:0{width}d}_{suffix}.txt")
            add(f"{number:0{width}d}_{suffix}_拆解结果")
            add(f"{number:0{width}d}_{suffix}_拆解结果.txt")
    return aliases


def _candidate_source_where(sources: list | None, *, max_sources: int = 20) -> tuple[dict, list[str], list[str]]:
    candidate_ids: list[str] = []
    aliases: list[str] = []
    for item in sources or []:
        src = item.get("source") if isinstance(item, dict) else item
        normalized = str(src or "").strip()
        if not normalized:
            continue
        if normalized not in candidate_ids:
            candidate_ids.append(normalized)
        for alias in _source_aliases_for_filter(normalized):
            if alias not in aliases:
                aliases.append(alias)
        if len(candidate_ids) >= max_sources:
            break
    if not aliases:
        return {}, [], []
    return {"source": {"$in": aliases}}, candidate_ids, aliases


def _rag_level_where(base_where: dict | None, levels: list[str], content_roles: list[str] | None = None) -> dict:
    clauses = _where_clauses(base_where)
    if levels:
        clauses.append({"chunk_level": {"$in": levels}})
    if content_roles:
        clauses.append({"content_role": {"$in": content_roles}})
    return _and_where(*clauses)


def _rag_label_where(
    base_where: dict | None,
    levels: list[str],
    content_roles: list[str] | None = None,
    story_phases: list[str] | None = None,
    scene_functions: list[str] | None = None,
) -> dict:
    clauses = _where_clauses(base_where)
    if levels:
        clauses.append({"chunk_level": {"$in": levels}})
    if content_roles:
        clauses.append({"content_role": {"$in": content_roles}})
    if story_phases:
        clauses.append({"story_phase_tag": {"$in": story_phases}})
    if scene_functions:
        clauses.append({"scene_function_tag": {"$in": scene_functions}})
    return _and_where(*clauses)


def build_query_stage_plan(
    *,
    label: str,
    base_where: dict | None,
    levels: list[str],
    strict_roles: list[str] | None,
    broad_roles: list[str] | None,
    story_phases: list[str] | None,
    scene_functions: list[str] | None,
) -> list[dict]:
    plans = []
    def push(name: str, where_filter: dict):
        if not where_filter:
            return
        signature = json.dumps(where_filter, ensure_ascii=False, sort_keys=True)
        if any(item["signature"] == signature for item in plans):
            return
        plans.append({"name": name, "where": where_filter, "signature": signature})

    roles_strict = strict_roles or broad_roles
    roles_broad = broad_roles or strict_roles

    push("strict_phase_function", _rag_label_where(base_where, levels, roles_strict, story_phases, scene_functions))
    push("phase_only", _rag_label_where(base_where, levels, roles_broad, story_phases, None))
    push("function_only", _rag_label_where(base_where, levels, roles_broad, None, scene_functions))
    push("role_only", _rag_level_where(base_where, levels, roles_broad))
    push("level_only", _rag_level_where(base_where, levels, None))

    if label == "付费卡点参考片段":
        push("paywall_candidate", _rag_level_where(base_where, ["L1"], ["paywall_candidate"]))
        push("chapter_scene_broad", _rag_level_where(base_where, ["L1"], ["chapter_scene"]))

    return plans


def _scene_card_beats(scene_card: dict) -> list[str]:
    beats = []
    for item in (scene_card or {}).get("beats", []) or []:
        if not isinstance(item, dict):
            continue
        for key in ("beat", "dialogue_trigger", "hook"):
            value = str(item.get(key, "")).strip()
            if value and value not in beats:
                beats.append(value)
    opening = str((scene_card or {}).get("opening", "")).strip()
    if opening and opening not in beats:
        beats.insert(0, opening)
    return beats[:8]


def _extract_query_payload(res):
    docs = (res or {}).get("documents", [[]])
    metas = (res or {}).get("metadatas", [[]])
    dists = (res or {}).get("distances", [[]])
    scores = (res or {}).get("scores", [[]])
    docs = docs[0] if docs and isinstance(docs[0], list) else []
    metas = metas[0] if metas and isinstance(metas[0], list) else []
    dists = dists[0] if dists and isinstance(dists[0], list) else []
    scores = scores[0] if scores and isinstance(scores[0], list) else []
    return docs, metas, dists, scores


def _build_trace_item(doc, meta, dist, *, max_each: int, normalize_source_name: Callable[[str], str], trim_to_sentence_boundary: Callable[[str, int], str]):
    s = trim_to_sentence_boundary(doc, max_each)
    return {
        "text": s,
        "source": normalize_source_name((meta or {}).get("source", "unknown")),
        "title": str((meta or {}).get("title", "") or ""),
        "chunk_id": str((meta or {}).get("chunk_id", "") or ""),
        "chapter_no": str((meta or {}).get("chapter_no", "") or ""),
        "chapter_title": str((meta or {}).get("chapter_title", "") or ""),
        "section_type": str((meta or {}).get("section_type", "") or ""),
        "chunk_level": str((meta or {}).get("chunk_level", "") or ""),
        "record_type": str((meta or {}).get("record_type", "") or ""),
        "snippet_type": str((meta or {}).get("snippet_type", "") or ""),
        "content_role": str((meta or {}).get("content_role", "") or ""),
        "style_tag": str((meta or {}).get("style_tag", "") or (meta or {}).get("semantic_tag", "") or ""),
        "style_tag_text": str((meta or {}).get("style_tag_text", "") or ""),
        "semantic_tag": str((meta or {}).get("semantic_tag", "") or ""),
        "primary_outline_tag": str((meta or {}).get("primary_outline_tag", "") or ""),
        "scene_summary": str((meta or {}).get("scene_summary", "") or ""),
        "chunk_summary": str((meta or {}).get("chunk_summary", "") or ""),
        "chapter_function": str((meta or {}).get("chapter_function", "") or ""),
        "narrative_function": str((meta or {}).get("narrative_function", "") or ""),
        "event_tag_text": str((meta or {}).get("event_tag_text", "") or ""),
        "conflict_type_text": str((meta or {}).get("conflict_type_text", "") or ""),
        "emotion_tag_text": str((meta or {}).get("emotion_tag_text", "") or ""),
        "reader_effect_tag_text": str((meta or {}).get("reader_effect_tag_text", "") or ""),
        "pacing_tag": str((meta or {}).get("pacing_tag", "") or ""),
        "action_density": str((meta or {}).get("action_density", "") or ""),
        "body_reaction_tags_text": str((meta or {}).get("body_reaction_tags_text", "") or ""),
        "action_pattern_tag": str((meta or {}).get("action_pattern_tag", "") or ""),
        "action_view_text": str((meta or {}).get("action_view_text", "") or ""),
        "scene_tag_text": str((meta or {}).get("scene_tag_text", "") or ""),
        "evidence_tag_text": str((meta or {}).get("evidence_tag_text", "") or ""),
        "character_tag_text": str((meta or {}).get("character_tag_text", "") or ""),
        "mapped_chapter_card_id": str((meta or {}).get("mapped_chapter_card_id", "") or ""),
        "story_phase_tag": str((meta or {}).get("story_phase_tag", "") or ""),
        "scene_function_tag": str((meta or {}).get("scene_function_tag", "") or ""),
        "semantic_focus_tags_text": str((meta or {}).get("semantic_focus_tags_text", "") or ""),
        "matched_chapter_beat_index": int((meta or {}).get("matched_chapter_beat_index", 0) or 0),
        "matched_chapter_beat": str((meta or {}).get("matched_chapter_beat", "") or ""),
        "label_source": str((meta or {}).get("label_source", "") or ""),
        "label_confidence": (None if (meta or {}).get("label_confidence") in (None, "") else round(float((meta or {}).get("label_confidence")), 4)),
        "sentence_count": int((meta or {}).get("sentence_count", 0) or 0),
        "char_len": int((meta or {}).get("char_len", len(s)) or len(s)),
        "query_score": (None if (meta or {}).get("_query_score") in (None, "") else round(float((meta or {}).get("_query_score")), 6)),
        "distance": None if dist is None else round(float(dist), 6),
    }


def _sample_recall_candidates(
    candidates: list[tuple],
    *,
    max_items: int = 8,
    max_text: int = 260,
    normalize_source_name: Callable[[str], str],
    trim_to_sentence_boundary: Callable[[str, int], str],
) -> list[dict]:
    rows = []
    for doc, meta, dist in (candidates or [])[:max_items]:
        meta = meta or {}
        query_score = meta.get("_query_score")
        if query_score not in (None, ""):
            score = float(query_score)
        else:
            score = 0.0 if dist is None else 1.0 / (1.0 + max(float(dist), 0.0))
        rows.append({
            "text": trim_to_sentence_boundary(str(doc or ""), max_text),
            "source": normalize_source_name(meta.get("source", "unknown")),
            "title": str(meta.get("title", "") or ""),
            "chunk_id": str(meta.get("chunk_id", "") or ""),
            "record_type": str(meta.get("record_type", "") or ""),
            "snippet_type": str(meta.get("snippet_type", "") or ""),
            "content_role": str(meta.get("content_role", "") or ""),
            "semantic_tag": str(meta.get("semantic_tag", "") or meta.get("style_tag", "") or ""),
            "story_phase_tag": str(meta.get("story_phase_tag", "") or ""),
            "scene_function_tag": str(meta.get("scene_function_tag", "") or ""),
            "query_score": None if query_score in (None, "") else round(float(query_score), 6),
            "distance": None if dist is None else round(float(dist), 6),
            "score": round(score, 6),
        })
    return rows


def _query_templates(key: str, fallback: list[str], load_sentence_templates: Callable[[], dict]) -> list[str]:
    data = load_sentence_templates()
    vals = data.get(key, []) if isinstance(data, dict) else []
    vals = [v.strip() for v in vals if isinstance(v, str) and v.strip()]
    return vals or fallback


def get_rag_bundle_with_trace(
    outline: str,
    blueprint: dict,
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
    target_story_phase_tags: Callable[..., list[str]],
    target_scene_function_tags: Callable[..., list[str]],
    rerank_chunk_candidates: Callable[..., list[tuple]],
    style_route_candidate_ok: Callable[[str, str, dict], bool],
    trim_to_sentence_boundary: Callable[[str, int], str],
    get_config: Callable[[str, object], object],
) -> tuple[str, dict]:
    if not rag_enabled():
        return "", {}
    col = get_rag_collection()
    if not col:
        return "", {}

    per_k = int(rag_cfg.get("per_query_top_k", 4))
    max_per_source = int(rag_cfg.get("max_per_source", 3))
    max_per_source_per_label = int(rag_cfg.get("max_per_source_per_label", max_per_source))
    min_items_per_label = int(rag_cfg.get("min_items_per_label", 1))
    query_fetch_multiplier = int(rag_cfg.get("query_fetch_multiplier", 8))
    query_fetch_min = int(rag_cfg.get("query_fetch_min", 24))
    max_chars = int(rag_cfg.get("max_query_chars", 600))
    max_each = int(rag_cfg.get("max_chunk_chars", 600))
    max_candidate_sources = int(rag_cfg.get("max_candidate_sources", 20) or 20)
    source_names(sources or [])
    source_limits = build_source_limits(sources or [], max_per_source)
    source_priors = build_source_prior_map(sources or [])
    source_filter, candidate_book_ids, candidate_source_aliases = _candidate_source_where(
        sources or [],
        max_sources=max_candidate_sources,
    )

    action_body_tags = target_body_reaction_tags(ch or {}, scene_card or {}, "动作描写参考片段", get_config=get_config)
    action_patterns = target_action_patterns(ch or {}, scene_card or {}, "动作描写参考片段", get_config=get_config)

    bp = blueprint or {}
    beat_texts = _scene_card_beats(scene_card or {})
    dialogue_triggers = [
        trim_query_text_complete(str(item.get("dialogue_trigger", "")).strip(), 90, min_chars=8)
        for item in (scene_card or {}).get("beats", []) or []
        if isinstance(item, dict) and str(item.get("dialogue_trigger", "")).strip()
    ][:4]
    dialogue_triggers = [item for item in dialogue_triggers if item]
    chapter_brief = build_chapter_query_brief(ch or {}, scene_card or {}, max_chars=150)
    def route_query(intent: str) -> str:
        return build_priority_query([
            (0, _query_field("本章简述", chapter_brief, max_chars=160, min_chars=30)),
            (0, _query_field("检索目标", intent, max_chars=120, min_chars=8)),
        ], max_chars=min(max_chars, 260))

    action_q = route_query("找近景身体动作、取证动作、对峙动作；动作要带情绪和结果。")
    plot_q = route_query("找冲突升级、事件推进、证据公开、局势反转的叙事写法。")
    emo_q = route_query("找压抑、愤怒、爆发、冷静反击等情绪推进写法。")
    setting_q = route_query("找带压力感的现场环境句；不要空镜头，不要风景抒情。")
    dia_q = route_query("找质问、狡辩、压迫感对白和对峙对白。")
    conflict_q = route_query("找证据、报警、公开对峙、法律介入、反击推进片段。")
    paywall_q = route_query("找第4章付费卡点、强悬念、突发信息和下一章牵引。")
    hook_q = route_query("找章尾停顿、悬念中断、反转前收束句；不要解释结局。")

    scene_levels = ["L1"]
    snippet_levels = ["snippet"]
    action_rerank = "\n".join([
        ch.get("plot", ""),
        ch.get("emotion_arc", ""),
        "|".join(action_patterns),
        "|".join(action_body_tags),
        (scene_card or {}).get("opening", ""),
        *beat_texts[:5],
        (prev_summary or {}).get("char_state", ""),
    ])
    plot_rerank = "\n".join([ch.get("plot", ""), ch.get("chapter_function", "") or ch.get("function", ""), ch.get("emotion_arc", ""), "|".join(ch.get("key_events", []) or []), (scene_card or {}).get("opening", ""), *beat_texts[:5], (prev_summary or {}).get("what", ""), (prev_summary or {}).get("revealed_info", "")])
    emo_rerank = "\n".join([ch.get("emotion", ""), ch.get("emotion_arc", ""), "|".join(ch.get("article_emotion", []) or []), "|".join(ch.get("reader_emotion", []) or []), bp.get("emotional_engine", ""), *beat_texts[:4], ch.get("hook", ""), (prev_summary or {}).get("char_state", "")])
    setting_rerank = "\n".join([ch.get("plot", ""), ch.get("emotion_arc", ""), (scene_card or {}).get("opening", ""), *beat_texts[:4], (prev_summary or {}).get("char_state", "")])
    dia_rerank = "\n".join(dialogue_triggers + beat_texts[:4] + [ch.get("plot", ""), ch.get("chapter_function", "")])
    conflict_rerank = "\n".join([bp.get("core_conflict", ""), ch.get("plot", ""), "|".join(ch.get("conflict_type", []) or []), "|".join(ch.get("evidence_list", []) or []), *beat_texts[:5], ch.get("hook", "")])
    paywall_rerank = "\n".join([ch.get("hook", ""), ch.get("chapter_function", ""), (scene_card or {}).get("chapter_end_hook", ""), *beat_texts[-3:]])
    hook_rerank = "\n".join([ch.get("hook", ""), ch.get("chapter_function", ""), (scene_card or {}).get("chapter_end_hook", ""), *beat_texts[-3:], (prev_summary or {}).get("open_threads", "") if isinstance((prev_summary or {}).get("open_threads", ""), str) else "|".join((prev_summary or {}).get("open_threads", []) or [])])

    query_specs = [
        {"label": "对话参考片段", "query": dia_q, "rerank_text": dia_rerank, "base_where": {"record_type": "style_snippet", "snippet_type": "dialogue"}, "levels": snippet_levels, "strict_roles": ["chapter_scene"], "broad_roles": ["chapter_scene"], "story_phases": target_story_phase_tags("对话参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("对话参考片段", get_config=get_config)},
        {"label": "动作描写参考片段", "query": action_q, "rerank_text": action_rerank, "base_where": {"$and": [{"record_type": "style_snippet"}, {"snippet_type": "action"}, {"action_candidate": True}, {"action_strength_bucket": {"$in": ["mid", "high"]}}]}, "levels": snippet_levels, "strict_roles": ["chapter_scene"], "broad_roles": ["chapter_scene"], "story_phases": target_story_phase_tags("动作描写参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("动作描写参考片段", get_config=get_config), "target_body_reaction_tags": action_body_tags, "target_action_patterns": action_patterns},
        {"label": "叙事推进参考片段", "query": plot_q, "rerank_text": plot_rerank, "base_where": {"record_type": "body_chunk"}, "levels": scene_levels, "strict_roles": ["chapter_scene"], "broad_roles": ["chapter_scene"], "story_phases": target_story_phase_tags("叙事推进参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("叙事推进参考片段", get_config=get_config)},
        {"label": "情绪参考片段", "query": emo_q, "rerank_text": emo_rerank, "base_where": {"record_type": "style_snippet", "snippet_type": "emotion"}, "levels": snippet_levels, "strict_roles": ["chapter_scene"], "broad_roles": ["chapter_scene"], "story_phases": target_story_phase_tags("情绪参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("情绪参考片段", get_config=get_config)},
        {"label": "环境承压参考片段", "query": setting_q, "rerank_text": setting_rerank, "base_where": {"record_type": "style_snippet", "snippet_type": "setting"}, "levels": snippet_levels, "strict_roles": ["chapter_scene"], "broad_roles": ["chapter_scene"], "story_phases": target_story_phase_tags("环境承压参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("环境承压参考片段", get_config=get_config)},
        {"label": "冲突/反击参考片段", "query": conflict_q, "rerank_text": conflict_rerank, "base_where": {"record_type": "body_chunk"}, "levels": scene_levels, "strict_roles": ["chapter_scene"], "broad_roles": ["chapter_scene"], "story_phases": target_story_phase_tags("冲突/反击参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("冲突/反击参考片段", get_config=get_config)},
        {"label": "章尾钩子参考片段", "query": hook_q, "rerank_text": hook_rerank, "base_where": {"record_type": "style_snippet", "snippet_type": "hook"}, "levels": snippet_levels, "strict_roles": ["paywall_candidate"], "broad_roles": ["chapter_scene", "paywall_candidate"], "story_phases": target_story_phase_tags("章尾钩子参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("章尾钩子参考片段", get_config=get_config)},
    ]
    if is_ch4:
        query_specs.append({"label": "付费卡点参考片段", "query": paywall_q, "rerank_text": paywall_rerank, "base_where": {"record_type": "body_chunk"}, "levels": scene_levels, "strict_roles": ["paywall_candidate"], "broad_roles": ["chapter_scene", "paywall_candidate"], "story_phases": target_story_phase_tags("付费卡点参考片段", ch, is_ch4, get_config=get_config), "scene_functions": target_scene_function_tags("付费卡点参考片段", get_config=get_config)})

    def run_queries():
        groups: dict = {}
        group_items: dict = {}
        per_source_total: dict = {}
        per_source_by_label: dict = {}
        distances_by_label: dict = {}
        diagnostics: dict = {}
        query_fetch_k = max(per_k * int(rag_cfg.get("query_fetch_multiplier", 8)), int(rag_cfg.get("query_fetch_min", 24)))

        for spec in query_specs:
            label = spec["label"]
            q = spec["query"]
            rerank_text = spec["rerank_text"]
            target_story_phases = spec["story_phases"]
            target_scene_functions = spec["scene_functions"]
            label_seen = set()
            label_items = []
            per_label_sources = {}
            distances_local = []
            fallback_pool = []
            diagnostics[label] = {
                "requested": per_k,
                "min_required": min_items_per_label,
                "stages": [],
                "selected": 0,
                "query_text": q,
                "original_query": q,
                "query_note": "正文库召回先由梗概库限定相似书来源；召回 query 只保留本章 brief + 当前路由检索目标。",
                "chapter_query_brief": chapter_brief,
                "candidate_book_ids": candidate_book_ids,
                "candidate_source_aliases": candidate_source_aliases,
                "source_filter_enabled": bool(source_filter),
                "rewritten_query": rerank_text,
                "rerank_text": rerank_text,
                "full_context": {
                    "chapter_plan": ch or {},
                    "scene_card": scene_card or {},
                },
                "keyword_recall_enabled": False,
                "keyword_recall_note": "当前生成器未启用独立关键词召回；本轮只记录向量召回 + 质量过滤 + rerank。",
                "keyword_hits": [],
            }

            stage_plan = build_query_stage_plan(
                label=label,
                base_where=spec.get("base_where"),
                levels=spec.get("levels", scene_levels),
                strict_roles=spec.get("strict_roles"),
                broad_roles=spec.get("broad_roles"),
                story_phases=target_story_phases,
                scene_functions=target_scene_functions,
            )
            if source_filter:
                stage_plan = [
                    {
                        **stage,
                        "where": _and_where(stage.get("where"), source_filter),
                        "source_limited": True,
                    }
                    for stage in stage_plan
                ]

            for stage in stage_plan:
                where_filter = stage["where"]
                stage_info = {
                    "stage": stage["name"],
                    "source_limited": bool(stage.get("source_limited")),
                    "raw_hits": 0,
                    "quality_hits": 0,
                    "reranked_hits": 0,
                    "selected_before": len(label_items),
                }
                try:
                    res = col.query(query_texts=[q], n_results=query_fetch_k, where=where_filter)
                except Exception as exc:
                    stage_info["where_error"] = str(exc)[:180]
                    stage_info["selected_after"] = len(label_items)
                    stage_info["selected_delta"] = 0
                    diagnostics[label]["stages"].append(stage_info)
                    continue

                docs, metas, dists, scores = _extract_query_payload(res)
                enriched_candidates = []
                for idx, (doc, meta) in enumerate(zip(docs, metas)):
                    meta_copy = dict(meta or {})
                    meta_copy["_query_score"] = float(scores[idx]) if idx < len(scores) and scores[idx] is not None else None
                    if style_route_candidate_ok(label, doc, meta_copy):
                        enriched_candidates.append((doc, meta_copy, dists[idx] if idx < len(dists) else None))

                stage_info["_vector_recall_sample"] = _sample_recall_candidates(
                    enriched_candidates,
                    normalize_source_name=normalize_source_name,
                    trim_to_sentence_boundary=trim_to_sentence_boundary,
                )
                stage_info["_keyword_recall_sample"] = []
                stage_info["_pre_rerank_sample"] = list(stage_info["_vector_recall_sample"])
                candidates = rerank_chunk_candidates(
                    label,
                    rerank_text,
                    enriched_candidates,
                    target_story_phases=target_story_phases,
                    target_scene_functions=target_scene_functions,
                    target_emotion_tags=target_emotion_tags(ch or {}, label, get_config=get_config),
                    target_reader_effect_tags=target_reader_effect_tags(label, is_ch4, get_config=get_config),
                    target_pacing_tags=target_pacing_tags(label, is_ch4, get_config=get_config),
                    target_body_reaction_tags=spec.get("target_body_reaction_tags"),
                    target_action_patterns=spec.get("target_action_patterns"),
                    source_priors=source_priors,
                )
                fallback_pool.extend(candidates)
                stage_info["raw_hits"] = len(docs)
                stage_info["quality_hits"] = len(enriched_candidates)
                stage_info["reranked_hits"] = len(candidates)
                stage_info["_post_rerank_sample"] = _sample_recall_candidates(
                    candidates,
                    normalize_source_name=normalize_source_name,
                    trim_to_sentence_boundary=trim_to_sentence_boundary,
                )

                for d, m, dist in candidates:
                    if len(label_items) >= per_k:
                        break
                    if not d:
                        continue
                    s_norm = re.sub(r"\s+", " ", d).strip()
                    if not s_norm or s_norm in label_seen:
                        continue
                    src = normalize_source_name((m or {}).get("source", "unknown"))
                    src_limit = source_limits.get(src, max_per_source_per_label)
                    if per_label_sources.get(src, 0) >= src_limit:
                        continue
                    label_seen.add(s_norm)
                    per_label_sources[src] = per_label_sources.get(src, 0) + 1
                    per_source_total[src] = per_source_total.get(src, 0) + 1
                    item = _build_trace_item(d, m, dist, max_each=max_each, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary)
                    if label == "动作描写参考片段":
                        item["text"] = str(m.get("action_view_text", "") or item.get("text", "") or "")
                    label_items.append(item)
                    if dist is not None:
                        distances_local.append(float(dist))

                stage_info["selected_after"] = len(label_items)
                stage_info["selected_delta"] = stage_info["selected_after"] - stage_info["selected_before"]
                diagnostics[label]["stages"].append(stage_info)

                if len(label_items) >= max(per_k, min_items_per_label):
                    break

            if not label_items and fallback_pool:
                fallback_candidates = rerank_chunk_candidates(
                    label,
                    rerank_text,
                    fallback_pool,
                    target_story_phases=target_story_phases,
                    target_scene_functions=target_scene_functions,
                    target_emotion_tags=target_emotion_tags(ch or {}, label, get_config=get_config),
                    target_reader_effect_tags=target_reader_effect_tags(label, is_ch4, get_config=get_config),
                    target_pacing_tags=target_pacing_tags(label, is_ch4, get_config=get_config),
                    target_body_reaction_tags=spec.get("target_body_reaction_tags"),
                    target_action_patterns=spec.get("target_action_patterns"),
                    source_priors=source_priors,
                )
                for d, m, dist in fallback_candidates:
                    if not d:
                        continue
                    item = _build_trace_item(d, m, dist, max_each=max_each, normalize_source_name=normalize_source_name, trim_to_sentence_boundary=trim_to_sentence_boundary)
                    if label == "动作描写参考片段":
                        item["text"] = str(m.get("action_view_text", "") or item.get("text", "") or "")
                    label_items.append(item)
                    if dist is not None:
                        distances_local.append(float(dist))
                    diagnostics[label]["forced_fallback"] = True
                    break

            if label_items:
                groups[label] = [item["text"] for item in label_items]
                group_items[label] = label_items
                if distances_local:
                    distances_by_label[label] = distances_local
            per_source_by_label[label] = per_label_sources
            diagnostics[label]["selected"] = len(label_items)
            diagnostics[label]["per_source"] = per_label_sources

        return groups, group_items, per_source_total, per_source_by_label, distances_by_label, diagnostics

    try:
        groups, group_items, per_source, per_source_by_label, distances_by_label, diagnostics = run_queries()
    except Exception as exc:
        print(f"【RAG】检索失败：{exc}")
        return "", {}

    trace = {
        "query_labels": [spec["label"] for spec in query_specs],
        "groups": groups,
        "group_items": group_items,
        "per_source": per_source,
        "per_source_by_label": per_source_by_label,
        "distances_by_label": distances_by_label,
        "diagnostics": diagnostics,
    }
    if not groups:
        return "", trace

    max_total = int(rag_cfg.get("max_total_chars", 2500))
    label_order = [
        "对话参考片段", "动作描写参考片段", "情绪参考片段", "环境承压参考片段",
        "章尾钩子参考片段", "冲突/反击参考片段", "叙事推进参考片段", "付费卡点参考片段",
    ]
    sections, total = [], 0
    seen_ctx = set()
    for label in label_order:
        chunks = groups.get(label, [])
        if not chunks:
            continue
        block_lines = []
        for s in chunks:
            if s in seen_ctx:
                continue
            if total + len(s) > max_total:
                break
            block_lines.append(s)
            seen_ctx.add(s)
            total += len(s)
        if block_lines:
            sections.append(f"[{label}]\n" + "\n".join(block_lines))
        if total >= max_total:
            break

    return "\n\n".join(sections), trace


def get_rag_bundle(*args, **kwargs) -> str:
    ctx, _ = get_rag_bundle_with_trace(*args, **kwargs)
    return ctx


__all__ = [
    "build_outline_query",
    "build_query_stage_plan",
    "get_rag_bundle",
    "get_rag_bundle_with_trace",
    "get_top_sources_from_outline",
]
