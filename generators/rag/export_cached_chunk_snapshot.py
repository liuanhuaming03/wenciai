#!/usr/bin/env python3
"""
从 chunk_label_cache 还原临时片段导出 JSON。

用途：
  - 在正式 chunk_db 尚未构建完成时
  - 直接把已缓存标注过的若干小说 scene chunk 整理成可上传到 rag_kb_explorer.html 的 JSON

示例：
  python3 generators/rag/export_cached_chunk_snapshot.py
  python3 generators/rag/export_cached_chunk_snapshot.py --sources 001_xxx.txt 004_xxx.txt
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from build_chunk_rag_v19 import (
    CHUNK_MAX,
    CHUNK_MAX_SENTENCES,
    CHUNK_MIN,
    CHUNK_MIN_SENTENCES,
    INPUT_DIR,
    INTRO_MAX_SENTENCES,
    PAYWALL_CHAPTER,
    PAYWALL_TAIL_CHUNKS,
    _build_chunk_entries,
    _build_retrieval_text,
    _clean_text,
    _collect_sentences,
    _normalize_chapter_no,
    _split_novel_sections,
    _tag_semantic,
    _title_from_filename,
)
from chunk_labeler_v1 import _normalize_matched_beat


ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "small_outputs" / "chunk_label_cache"
DEFAULT_OUT = ROOT / "small_outputs" / "rag_exports" / "chunks_export_partial_8.json"

DEFAULT_SOURCES = [
    "001_前男友说我跟踪她，可我出国了半年刚下飞机.txt",
    "004_怀孕8个月被离婚，孩子生下来和总裁一模一样.txt",
    "005_重生后，闺蜜抢走我有期权的工作，我转身拿N+1走人.txt",
    "006_霸总老妈改造怂包女.txt",
    "007_0.68万年终奖！我携百亿订单跳槽，直接让公司变空壳.txt",
    "009_老公车祸当场死亡，我连夜送他火化.txt",
    "010_女友说把房子借闺蜜住了，可她闺蜜在旅游啊.txt",
    "012_我老公他得了灰姑娘病.txt",
]

LABEL_SOURCE_PRIORITY = {
    "llm_scene_label_v2": 400,
    "fallback_rule": 350,
    "llm_chunk_label_v1": 250,
    "llm_beat_align_v1": 100,
}


def _normalize_source_arg(source: str) -> str:
    val = str(source or "").strip()
    if not val:
        return ""
    return val if val.endswith(".txt") else f"{val}.txt"


def _label_priority(label: dict) -> int:
    return LABEL_SOURCE_PRIORITY.get(str(label.get("label_source", "") or "").strip(), 0)


def _label_completeness(label: dict) -> int:
    score = 0
    if str(label.get("scene_summary", "") or "").strip():
        score += 4
    if str(label.get("story_phase_tag", "") or "").strip():
        score += 8
    if str(label.get("scene_function_tag", "") or "").strip():
        score += 8
    if [str(tag).strip() for tag in (label.get("semantic_focus_tags", []) or []) if str(tag).strip()]:
        score += 4
    if str(label.get("primary_outline_tag", "") or "").strip():
        score += 2
    if [str(tag).strip() for tag in (label.get("secondary_outline_tags", []) or []) if str(tag).strip()]:
        score += 1
    matched_beat = str(label.get("matched_chapter_beat", "") or "").strip()
    if matched_beat and matched_beat != "无法对齐":
        score += 2
    if label.get("matched_chapter_beat_index", None) not in (None, ""):
        score += 1
    return score


def _merge_label_candidates(candidates: list[tuple[float, dict]]) -> dict:
    if not candidates:
        return {}
    ranked = sorted(
        candidates,
        key=lambda item: (_label_priority(item[1]), _label_completeness(item[1]), item[0]),
        reverse=True,
    )
    merged = dict(ranked[0][1])
    if "label_source" not in merged:
        merged["label_source"] = ""

    def _nonempty_text(value: object) -> str:
        return str(value or "").strip()

    def _nonempty_tags(value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(tag).strip() for tag in value if str(tag).strip()]

    for _, label in ranked[1:]:
        if not _nonempty_text(merged.get("scene_summary")) and _nonempty_text(label.get("scene_summary")):
            merged["scene_summary"] = label.get("scene_summary")
        if not _nonempty_text(merged.get("story_phase_tag")) and _nonempty_text(label.get("story_phase_tag")):
            merged["story_phase_tag"] = label.get("story_phase_tag")
        if not _nonempty_text(merged.get("scene_function_tag")) and _nonempty_text(label.get("scene_function_tag")):
            merged["scene_function_tag"] = label.get("scene_function_tag")
        if not _nonempty_tags(merged.get("semantic_focus_tags")) and _nonempty_tags(label.get("semantic_focus_tags")):
            merged["semantic_focus_tags"] = label.get("semantic_focus_tags")
        if not _nonempty_text(merged.get("primary_outline_tag")) and _nonempty_text(label.get("primary_outline_tag")):
            merged["primary_outline_tag"] = label.get("primary_outline_tag")
        if not _nonempty_tags(merged.get("secondary_outline_tags")) and _nonempty_tags(label.get("secondary_outline_tags")):
            merged["secondary_outline_tags"] = label.get("secondary_outline_tags")

        current_beat = _nonempty_text(merged.get("matched_chapter_beat"))
        candidate_beat = _nonempty_text(label.get("matched_chapter_beat"))
        if (not current_beat or current_beat == "无法对齐") and candidate_beat and candidate_beat != "无法对齐":
            merged["matched_chapter_beat"] = label.get("matched_chapter_beat")
            if label.get("matched_chapter_beat_index", None) not in (None, ""):
                merged["matched_chapter_beat_index"] = label.get("matched_chapter_beat_index")

        if merged.get("confidence", None) in (None, "") and label.get("confidence", None) not in (None, ""):
            merged["confidence"] = label.get("confidence")
        if not _nonempty_text(merged.get("evidence")) and _nonempty_text(label.get("evidence")):
            merged["evidence"] = label.get("evidence")

    return merged


def _load_latest_labels(selected_sources: set[str]) -> dict[str, dict]:
    grouped: dict[str, list[tuple[float, dict]]] = {}
    for path in CACHE_DIR.glob("*.json"):
        if path.name.startswith("."):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        mtime = path.stat().st_mtime
        for label in data.get("labels", []) or []:
            chunk_id = str(label.get("chunk_id", "")).strip()
            if not chunk_id:
                continue
            source = chunk_id.split("::", 1)[0]
            if source not in selected_sources:
                continue
            grouped.setdefault(chunk_id, []).append((mtime, dict(label)))
    return {chunk_id: _merge_label_candidates(candidates) for chunk_id, candidates in grouped.items()}


def _scene_entries_for_source(source_name: str) -> list[dict]:
    filepath = INPUT_DIR / source_name
    text = filepath.read_text(encoding="utf-8", errors="ignore")
    title = _title_from_filename(source_name)
    entries: list[dict] = []
    record_index = 0

    for sec_idx, sec in enumerate(_split_novel_sections(text)):
        cleaned = _clean_text("\n".join(sec["lines"]))
        if not cleaned:
            continue
        chapter_no = _normalize_chapter_no(sec["chapter_no"])
        is_intro = sec["section_type"] == "intro"
        sentences = _collect_sentences(cleaned)
        if not sentences:
            continue

        chunk_entries = _build_chunk_entries(
            sentences,
            min_len=CHUNK_MIN,
            max_len=CHUNK_MAX,
            min_sentences=CHUNK_MIN_SENTENCES,
            max_sentences=CHUNK_MAX_SENTENCES,
        )
        if is_intro and not chunk_entries:
            chunk_entries = _build_chunk_entries(
                sentences,
                min_len=0,
                max_len=max(CHUNK_MAX, 320),
                min_sentences=1,
                max_sentences=INTRO_MAX_SENTENCES,
            )

        total_chunks = len(chunk_entries)
        for order_idx, entry in enumerate(chunk_entries):
            chunk_text = entry["text"]
            is_paywall = (
                not is_intro
                and chapter_no == PAYWALL_CHAPTER
                and order_idx >= total_chunks - PAYWALL_TAIL_CHUNKS
            )
            content_role = (
                "intro" if is_intro
                else ("paywall_candidate" if is_paywall else "chapter_scene")
            )
            chunk_id = f"{source_name}::{sec['section_type']}::{chapter_no or 'intro'}::{order_idx}"
            entries.append({
                "id": f"partial_{record_index}",
                "document": chunk_text,
                "preview": chunk_text[:120],
                "metadata": {
                    "source": source_name,
                    "title": title,
                    "chunk_id": chunk_id,
                    "chapter_no": chapter_no,
                    "chapter_title": sec["chapter_title"],
                    "section_type": sec["section_type"],
                    "section_index": sec_idx,
                    "chunk_level": "scene",
                    "content_role": content_role,
                    "semantic_tag": _tag_semantic(chunk_text, sec["section_type"]),
                    "sentence_index": entry["sentence_start"],
                    "sentence_start": entry["sentence_start"],
                    "sentence_end": entry["sentence_end"],
                    "sentence_count": entry["sentence_count"],
                    "char_len": len(chunk_text),
                },
            })
            record_index += 1
    return entries


def _merge_cached_labels(records: list[dict], labels_by_chunk: dict[str, dict]) -> None:
    for item in records:
        meta = item["metadata"]
        chunk_id = str(meta.get("chunk_id", ""))
        label = labels_by_chunk.get(chunk_id, {})
        fallback = {
            "matched_chapter_beat_index": 0 if meta.get("section_type") == "intro" else 0,
            "matched_chapter_beat": "导语" if meta.get("section_type") == "intro" else "无法对齐",
        }
        beat_index, beat_text = _normalize_matched_beat(
            section_type=str(meta.get("section_type", "") or ""),
            matched_beat=str(label.get("matched_chapter_beat", "") or fallback["matched_chapter_beat"]),
            beat_index=int(label.get("matched_chapter_beat_index", fallback["matched_chapter_beat_index"]) or fallback["matched_chapter_beat_index"]),
            chapter_beats=[],
            fallback=fallback,
        )
        meta["primary_outline_tag"] = str(label.get("primary_outline_tag", "")) or "chapter_outline"
        meta["secondary_outline_tags_text"] = "|".join(label.get("secondary_outline_tags", []) or [])
        meta["matched_chapter_beat_index"] = beat_index
        meta["matched_chapter_beat"] = beat_text
        meta["label_confidence"] = float(label.get("confidence", 0.0) or 0.0)
        meta["label_source"] = str(label.get("label_source", "") or "")
        meta["label_evidence"] = str(label.get("evidence", "") or "")[:80]
        scene_summary = str(label.get("scene_summary", "") or "").strip()
        story_phase_tag = str(label.get("story_phase_tag", "") or "").strip()
        scene_function_tag = str(label.get("scene_function_tag", "") or "").strip()
        semantic_focus_tags = [
            str(tag).strip()
            for tag in (label.get("semantic_focus_tags", []) or [])
            if str(tag).strip()
        ]
        meta["scene_summary"] = scene_summary
        meta["story_phase_tag"] = story_phase_tag
        meta["scene_function_tag"] = scene_function_tag
        meta["semantic_focus_tags_text"] = "|".join(semantic_focus_tags)
        meta["retrieval_text"] = _build_retrieval_text(
            chunk_text=str(item.get("document", "") or ""),
            scene_summary=scene_summary,
            story_phase_tag=story_phase_tag,
            scene_function_tag=scene_function_tag,
            semantic_focus_tags=semantic_focus_tags,
            matched_chapter_beat=beat_text,
        )[:400]


def _build_summary(records: list[dict]) -> dict:
    source_count = len({str((r.get("metadata") or {}).get("source", "")) for r in records if (r.get("metadata") or {}).get("source")})
    semantic_dist: dict[str, int] = {}
    outline_dist: dict[str, int] = {}
    story_phase_dist: dict[str, int] = {}
    scene_function_dist: dict[str, int] = {}
    semantic_focus_dist: dict[str, int] = {}
    role_dist: dict[str, int] = {}
    level_dist: dict[str, int] = {}
    source_dist: dict[str, int] = {}
    label_source_dist: dict[str, int] = {}
    beat_dist: dict[str, int] = {}
    conf_sum = 0.0
    conf_cnt = 0

    for item in records:
        meta = item.get("metadata") or {}
        for bucket, key in (
            (semantic_dist, str(meta.get("semantic_tag", "") or "")),
            (outline_dist, str(meta.get("primary_outline_tag", "") or "")),
            (story_phase_dist, str(meta.get("story_phase_tag", "") or "")),
            (scene_function_dist, str(meta.get("scene_function_tag", "") or "")),
            (role_dist, str(meta.get("content_role", "") or "")),
            (level_dist, str(meta.get("chunk_level", "") or "")),
            (source_dist, str(meta.get("source", "") or "")),
            (label_source_dist, str(meta.get("label_source", "") or "")),
            (beat_dist, str(meta.get("matched_chapter_beat", "") or "")),
        ):
            if key:
                bucket[key] = bucket.get(key, 0) + 1
        for focus_tag in str(meta.get("semantic_focus_tags_text", "") or "").split("|"):
            clean_tag = focus_tag.strip()
            if clean_tag:
                semantic_focus_dist[clean_tag] = semantic_focus_dist.get(clean_tag, 0) + 1
        confidence = meta.get("label_confidence", None)
        if confidence not in (None, ""):
            try:
                conf_sum += float(confidence)
                conf_cnt += 1
            except Exception:
                pass

    sorter = lambda data: dict(sorted(data.items(), key=lambda kv: (-kv[1], kv[0])))
    return {
        "source_count": source_count,
        "semantic_tag_distribution": sorter(semantic_dist),
        "primary_outline_tag_distribution": sorter(outline_dist),
        "story_phase_tag_distribution": sorter(story_phase_dist),
        "scene_function_tag_distribution": sorter(scene_function_dist),
        "semantic_focus_tag_distribution": sorter(semantic_focus_dist),
        "content_role_distribution": sorter(role_dist),
        "chunk_level_distribution": sorter(level_dist),
        "source_distribution": sorter(source_dist),
        "label_source_distribution": sorter(label_source_dist),
        "matched_chapter_beat_distribution": dict(list(sorted(beat_dist.items(), key=lambda kv: (-kv[1], kv[0])))[:50]),
        "avg_label_confidence": round(conf_sum / conf_cnt, 4) if conf_cnt else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="从 chunk_label_cache 导出临时 scene 片段 JSON")
    parser.add_argument("--sources", nargs="*", default=DEFAULT_SOURCES, help="要整理的小说源文件名，可省略 .txt")
    parser.add_argument("--output", default=str(DEFAULT_OUT), help="输出 JSON 路径")
    args = parser.parse_args()

    selected_sources = [_normalize_source_arg(item) for item in args.sources if _normalize_source_arg(item)]
    selected_set = set(selected_sources)
    labels_by_chunk = _load_latest_labels(selected_set)

    records: list[dict] = []
    for source_name in selected_sources:
        filepath = INPUT_DIR / source_name
        if not filepath.exists():
            print(f"跳过未找到的小说文件：{source_name}")
            continue
        scene_records = _scene_entries_for_source(source_name)
        _merge_cached_labels(scene_records, labels_by_chunk)
        records.extend(scene_records)

    payload = {
        "collection": "tomato_novels_partial_cache_snapshot",
        "count": len(records),
        "db_dir": "cache_snapshot",
        "label": "片段库缓存快照",
        "schema_version": 4,
        "summary": _build_summary(records),
        "records": records,
    }

    output_path = Path(args.output).expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已导出 {len(records)} 条 → {output_path}")


if __name__ == "__main__":
    main()
