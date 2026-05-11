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
        query = "\n".join([
            f"section:{key}",
            f"内容:{value[:1200]}",
            f"题材:{(blueprint or {}).get('genre','')}",
            f"主角:{(blueprint or {}).get('protagonist','')}",
            f"冲突:{(blueprint or {}).get('core_conflict','')}",
        ])
        queries.append({
            "section_key": key,
            "query": query[:int(outline_rag_cfg.get("max_query_chars", 800))],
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
    parts = [
        f"梗概:{build_outline_book_retrieval_text(payload)[:800]}",
        f"题材:{(blueprint or {}).get('genre','')}",
        f"主角:{(blueprint or {}).get('protagonist','')}",
        f"冲突:{(blueprint or {}).get('core_conflict','')}",
    ]
    q = "\n".join([p for p in parts if p.strip()])
    max_chars = int(outline_rag_cfg.get("max_query_chars", 800))
    return q[:max_chars]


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
    is_style_route = label in {
        "对话参考片段",
        "动作描写参考片段",
        "情绪参考片段",
        "环境承压参考片段",
        "章尾钩子参考片段",
    }
    if is_style_route:
        story_phases = None
        scene_functions = None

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
    source_names(sources or [])
    source_limits = build_source_limits(sources or [], max_per_source)
    source_priors = build_source_prior_map(sources or [])

    emo_templates = _query_templates("emotion", [
        "手心全是汗。",
        "我盯着他，后槽牙都咬紧了。",
        "空气像一下子绷住了。",
    ], load_sentence_templates)
    setting_templates = _query_templates("setting", [
        "走廊里安静得只剩脚步声。",
        "灯光冷得像一层霜，压得人喘不过气。",
        "门口那点风一灌进来，气氛更僵了。",
    ], load_sentence_templates)
    dia_templates = _query_templates("dialogue", [
        "你凭什么这么做。",
        "现在轮到你解释了。",
        "我一句都不会再忍。",
    ], load_sentence_templates)
    conflict_templates = _query_templates("conflict", [
        "证据拍在桌上那一刻，全场都安静了。",
        "他以为我会退，我偏要当众翻盘。",
        "我把那句话原封不动还给了他。",
    ], load_sentence_templates)
    paywall_templates = _query_templates("paywall", [
        "就在这时，我手机震了。",
        "他递过来的东西，让我当场愣住。",
        "门开的一瞬间，我看见了那张脸。",
    ], load_sentence_templates)
    hook_templates = _query_templates("hook", paywall_templates, load_sentence_templates)

    chapter_emotion_tags = target_emotion_tags(ch or {}, "情绪参考片段", get_config=get_config)
    chapter_reader_tags = target_reader_effect_tags("情绪参考片段", is_ch4, get_config=get_config)
    action_pacing_tags = target_pacing_tags("动作描写参考片段", is_ch4, get_config=get_config)
    narrative_pacing_tags = target_pacing_tags("叙事推进参考片段", is_ch4, get_config=get_config)
    setting_pacing_tags = target_pacing_tags("环境承压参考片段", is_ch4, get_config=get_config)
    action_body_tags = target_body_reaction_tags(ch or {}, scene_card or {}, "动作描写参考片段", get_config=get_config)
    action_patterns = target_action_patterns(ch or {}, scene_card or {}, "动作描写参考片段", get_config=get_config)

    bp = blueprint or {}
    beat_texts = _scene_card_beats(scene_card or {})
    beat_block = "\n".join(f"- {beat}" for beat in beat_texts[:6])
    dialogue_triggers = [
        str(item.get("dialogue_trigger", "")).strip()
        for item in (scene_card or {}).get("beats", []) or []
        if isinstance(item, dict) and str(item.get("dialogue_trigger", "")).strip()
    ][:4]
    base = [
        f"梗概:{outline[:500]}",
        f"题材:{bp.get('genre','')}",
        f"主角:{bp.get('protagonist','')}",
    ]
    action_q = "\n".join(base + [
        "只找带情绪和结果的身体动作、近景动作、离场动作、对峙动作。",
        "不要调查取证解释，不要宏观铺垫，不要大段真相说明。",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"情绪弧:{ch.get('emotion_arc','')}",
        f"目标动作模式:{'|'.join(action_patterns)}",
        f"目标身体反应:{'|'.join(action_body_tags)}",
        f"目标情绪标签:{'|'.join(target_emotion_tags(ch or {}, '动作描写参考片段', get_config=get_config))}",
        f"目标读者反馈:{'|'.join(target_reader_effect_tags('动作描写参考片段', is_ch4, get_config=get_config))}",
        f"目标节奏:{'|'.join(action_pacing_tags)}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        "本章拍点：",
        beat_block,
        f"上章人物状态:{(prev_summary or {}).get('char_state','')}",
    ])[:max_chars]
    plot_q = "\n".join(base + [
        f"冲突:{bp.get('core_conflict','')}",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"冲突类型:{'|'.join(ch.get('conflict_type', []) or [])}",
        f"关键事件:{'|'.join(ch.get('key_events', []) or [])}",
        f"目标情绪标签:{'|'.join(chapter_emotion_tags)}",
        f"目标读者反馈:{'|'.join(chapter_reader_tags)}",
        f"目标节奏:{'|'.join(narrative_pacing_tags)}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        "本章拍点：",
        beat_block,
        f"上章摘要:{(prev_summary or {}).get('what','')}",
        f"上章揭露:{(prev_summary or {}).get('revealed_info','')}",
        f"未解悬念:{'|'.join((prev_summary or {}).get('open_threads', []) or [])}",
    ])[:max_chars]
    emo_q = "\n".join(base + [
        f"情绪:{ch.get('emotion','')}",
        f"文章情绪:{'|'.join(ch.get('article_emotion', []) or [])}",
        f"读者情绪:{'|'.join(ch.get('reader_emotion', []) or [])}",
        f"引擎:{bp.get('emotional_engine','')}",
        f"目标情绪标签:{'|'.join(chapter_emotion_tags)}",
        f"目标读者反馈:{'|'.join(chapter_reader_tags)}",
        "本章拍点：",
        beat_block,
        *emo_templates,
    ])[:max_chars]
    setting_q = "\n".join(base + [
        "只找带压力感的现场环境句，不要空镜头，不要风景抒情。",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"目标情绪标签:{'|'.join(target_emotion_tags(ch or {}, '环境承压参考片段', get_config=get_config))}",
        f"目标读者反馈:{'|'.join(target_reader_effect_tags('环境承压参考片段', is_ch4, get_config=get_config))}",
        f"目标节奏:{'|'.join(setting_pacing_tags)}",
        f"场景开头:{(scene_card or {}).get('opening','')}",
        "本章拍点：",
        beat_block,
        *setting_templates,
    ])[:max_chars]
    dia_q = "\n".join(base + [
        "本章对白触发：",
        "\n".join(dialogue_triggers),
        "本章拍点：",
        beat_block,
        f"目标情绪标签:{'|'.join(target_emotion_tags(ch or {}, '对话参考片段', get_config=get_config))}",
        f"目标读者反馈:{'|'.join(target_reader_effect_tags('对话参考片段', is_ch4, get_config=get_config))}",
        *dia_templates,
        f"本章剧情:{ch.get('plot','')}",
    ])[:max_chars]
    conflict_q = "\n".join(base + [
        *conflict_templates,
        f"冲突:{bp.get('core_conflict','')}",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"冲突类型:{'|'.join(ch.get('conflict_type', []) or [])}",
        f"证据元素:{'|'.join(ch.get('evidence_list', []) or [])}",
        f"目标情绪标签:{'|'.join(target_emotion_tags(ch or {}, '冲突/反击参考片段', get_config=get_config))}",
        f"目标读者反馈:{'|'.join(target_reader_effect_tags('冲突/反击参考片段', is_ch4, get_config=get_config))}",
        f"目标节奏:{'|'.join(target_pacing_tags('冲突/反击参考片段', is_ch4, get_config=get_config))}",
        "本章拍点：",
        beat_block,
    ])[:max_chars]
    paywall_q = "\n".join(base + [
        *paywall_templates,
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"钩子:{ch.get('hook','')}",
        f"目标读者反馈:{'|'.join(target_reader_effect_tags('付费卡点参考片段', is_ch4, get_config=get_config))}",
        f"目标节奏:{'|'.join(target_pacing_tags('付费卡点参考片段', is_ch4, get_config=get_config))}",
        "本章拍点：",
        beat_block,
    ])[:max_chars]
    hook_q = "\n".join(base + [
        "只找章尾停顿、悬念中断、反转前收束句。",
        "不要解释结局，不要完整交代真相。",
        f"本章剧情:{ch.get('plot','')}",
        f"章节功能:{ch.get('chapter_function','')}",
        f"钩子:{ch.get('hook','')}",
        f"目标情绪标签:{'|'.join(target_emotion_tags(ch or {}, '章尾钩子参考片段', get_config=get_config))}",
        f"目标读者反馈:{'|'.join(target_reader_effect_tags('章尾钩子参考片段', is_ch4, get_config=get_config))}",
        "本章拍点：",
        beat_block,
        *hook_templates,
    ])[:max_chars]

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
            diagnostics[label] = {"requested": per_k, "min_required": min_items_per_label, "stages": [], "selected": 0}

            stage_plan = build_query_stage_plan(
                label=label,
                base_where=spec.get("base_where"),
                levels=spec.get("levels", scene_levels),
                strict_roles=spec.get("strict_roles"),
                broad_roles=spec.get("broad_roles"),
                story_phases=target_story_phases,
                scene_functions=target_scene_functions,
            )

            for stage in stage_plan:
                where_filter = stage["where"]
                stage_info = {"stage": stage["name"], "raw_hits": 0, "quality_hits": 0, "reranked_hits": 0, "selected_before": len(label_items)}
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
                # 保留前 5 个 pre-rerank 快照用于可视化
                stage_info["_pre_rerank_sample"] = [
                    {"text": str(d)[:120], "score": float(m.get("_query_score", 0) or 0), "source": str(m.get("source", ""))}
                    for d, m, _ in enriched_candidates[:5]
                ]
                stage_info["_post_rerank_sample"] = [
                    {"text": str(d)[:120], "score": float(dist or 0), "source": str((m or {}).get("source", ""))}
                    for d, m, dist in candidates[:5]
                ]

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

    trace_queries = []
    for spec in query_specs:
        trace_queries.append({
            "label": spec["label"],
            "query_text": spec["query"],
            "rerank_text": spec.get("rerank_text", ""),
            "base_where": {str(k): str(v) for k, v in (spec.get("base_where") or {}).items()},
            "strict_roles": spec.get("strict_roles"),
            "story_phases": spec.get("story_phases", [])[:10],
        })
    # 拼接最终 RAG context（与 get_rag_bundle 逻辑一致）
    final_context = ""
    if groups:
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
        final_context = "\n\n".join(sections)

    trace = {
        "queries": trace_queries,
        "query_labels": [spec["label"] for spec in query_specs],
        "groups": groups,
        "group_items": group_items,
        "per_source": per_source,
        "per_source_by_label": per_source_by_label,
        "distances_by_label": distances_by_label,
        "diagnostics": diagnostics,
        "final_context": final_context,
        "final_context_chars": len(final_context),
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
