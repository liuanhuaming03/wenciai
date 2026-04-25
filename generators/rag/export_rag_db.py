#!/usr/bin/env python3
"""
向量库导出工具
将梗概库和片段库的内容导出为 JSON，供 rag_kb_explorer.html 可视化。

用法：
  python export_rag_db.py                           # 导出两个库到默认目录
  python export_rag_db.py --type outlines            # 仅导出梗概库
  python export_rag_db.py --type chunks              # 仅导出片段库
  python export_rag_db.py --output ~/Desktop         # 指定输出目录
"""
import argparse
import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.append(str(_ROOT / "generators" / "rag"))
from vector_store_adapter import create_vector_store

CONFIGS = {
    "outlines": {
        "db_dir": _ROOT / "data" / "rag_db" / "qdrant_db",
        "collection": "splitter_outlines",
        "label": "梗概库",
    },
    "chunks": {
        "db_dir": _ROOT / "data" / "rag_db" / "qdrant_db",
        "collection": "tomato_novels",
        "label": "片段库",
    },
}


def export_collection(db_dir: Path, collection_name: str, output_path: Path):
    if not db_dir.exists():
        print(f"  ⚠ 数据库目录不存在: {db_dir}")
        return False

    try:
        col = create_vector_store(
            db_dir=db_dir,
            collection_name=collection_name,
            model_name=os.getenv("RAG_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
            local_files_only=True,
            reset=False,
        )
    except Exception as e:
        print(f"  ⚠ 无法打开集合 {collection_name}: {e}")
        return False

    count = col.count()
    print(f"  集合 {collection_name}: {count} 条记录")
    if count == 0:
        return False

    # 分批获取（本地 Qdrant scroll 后在导出层分页）
    batch = 5000
    all_docs, all_metas, all_ids = [], [], []
    for offset in range(0, count, batch):
        result = col.get(
            limit=batch,
            offset=offset,
            include=["documents", "metadatas"],
        )
        all_docs.extend(result.get("documents", []))
        all_metas.extend(result.get("metadatas", []))
        all_ids.extend(result.get("ids", []))

    records = []
    style_distribution = {}
    semantic_distribution = {}
    outline_distribution = {}
    record_type_distribution = {}
    chapter_function_distribution = {}
    narrative_function_distribution = {}
    story_phase_distribution = {}
    scene_function_distribution = {}
    conflict_type_distribution = {}
    event_tag_distribution = {}
    level_distribution = {}
    role_distribution = {}
    section_distribution = {}
    section_key_distribution = {}
    label_source_distribution = {}
    beat_distribution = {}
    confidence_sum = 0.0
    confidence_count = 0
    sources = set()
    for idx, (doc, meta, rid) in enumerate(zip(all_docs, all_metas, all_ids)):
        meta = meta or {}
        style = str(meta.get("style_tag", "") or meta.get("semantic_tag", "") or "")
        semantic = str(meta.get("semantic_tag", "") or "")
        outline = str(meta.get("primary_outline_tag", "") or "")
        record_type = str(meta.get("record_type", "") or "")
        chapter_function = str(meta.get("chapter_function", "") or "")
        narrative_function = str(meta.get("narrative_function", "") or "")
        story_phase = str(meta.get("story_phase_tag", "") or "")
        scene_function = str(meta.get("scene_function_tag", "") or "")
        level = str(meta.get("chunk_level", "") or "")
        role = str(meta.get("content_role", "") or "")
        section = str(meta.get("section_type", "") or meta.get("section_key", "") or "")
        section_key = str(meta.get("section_key", "") or "")
        label_source = str(meta.get("label_source", "") or "")
        beat = str(meta.get("matched_chapter_beat", "") or "")
        source = str(meta.get("source", "") or "")
        confidence = meta.get("label_confidence", None)
        if style:
            style_distribution[style] = style_distribution.get(style, 0) + 1
        if semantic:
            semantic_distribution[semantic] = semantic_distribution.get(semantic, 0) + 1
        if outline:
            outline_distribution[outline] = outline_distribution.get(outline, 0) + 1
        if record_type:
            record_type_distribution[record_type] = record_type_distribution.get(record_type, 0) + 1
        if chapter_function:
            chapter_function_distribution[chapter_function] = chapter_function_distribution.get(chapter_function, 0) + 1
        if narrative_function:
            narrative_function_distribution[narrative_function] = narrative_function_distribution.get(narrative_function, 0) + 1
        if story_phase:
            story_phase_distribution[story_phase] = story_phase_distribution.get(story_phase, 0) + 1
        if scene_function:
            scene_function_distribution[scene_function] = scene_function_distribution.get(scene_function, 0) + 1
        if level:
            level_distribution[level] = level_distribution.get(level, 0) + 1
        if role:
            role_distribution[role] = role_distribution.get(role, 0) + 1
        if section:
            section_distribution[section] = section_distribution.get(section, 0) + 1
        if section_key:
            section_key_distribution[section_key] = section_key_distribution.get(section_key, 0) + 1
        if label_source:
            label_source_distribution[label_source] = label_source_distribution.get(label_source, 0) + 1
        if beat:
            beat_distribution[beat] = beat_distribution.get(beat, 0) + 1
        for val in str(meta.get("conflict_type_text", "") or "").split("|"):
            tag = val.strip()
            if tag:
                conflict_type_distribution[tag] = conflict_type_distribution.get(tag, 0) + 1
        for val in str(meta.get("event_tag_text", "") or "").split("|"):
            tag = val.strip()
            if tag:
                event_tag_distribution[tag] = event_tag_distribution.get(tag, 0) + 1
        if source:
            sources.add(source)
        if confidence not in (None, ""):
            try:
                confidence_sum += float(confidence)
                confidence_count += 1
            except (TypeError, ValueError):
                pass
        records.append({
            "id": rid,
            "document": doc,
            "metadata": meta,
            "preview": (doc or "")[:120],
            "index": idx,
        })

    data = {
        "collection": collection_name,
        "count": len(all_docs),
        "db_dir": str(db_dir),
        "label": collection_name,
        "schema_version": 3,
        "summary": {
            "source_count": len(sources),
            "record_type_distribution": dict(sorted(record_type_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "style_distribution": dict(sorted(style_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "semantic_tag_distribution": dict(sorted(semantic_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "primary_outline_tag_distribution": dict(sorted(outline_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "chapter_function_distribution": dict(sorted(chapter_function_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "narrative_function_distribution": dict(sorted(narrative_function_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "story_phase_tag_distribution": dict(sorted(story_phase_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "scene_function_tag_distribution": dict(sorted(scene_function_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "conflict_type_distribution": dict(sorted(conflict_type_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "event_tag_distribution": dict(sorted(event_tag_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "chunk_level_distribution": dict(sorted(level_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "content_role_distribution": dict(sorted(role_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "section_type_distribution": dict(sorted(section_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "section_key_distribution": dict(sorted(section_key_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "label_source_distribution": dict(sorted(label_source_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "matched_chapter_beat_distribution": dict(sorted(beat_distribution.items(), key=lambda kv: (-kv[1], kv[0]))[:50]),
            "avg_label_confidence": round(confidence_sum / confidence_count, 4) if confidence_count else None,
        },
        "records": records,
        "documents": all_docs,
        "metadatas": all_metas,
        "ids": all_ids,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  ✓ 已导出 {len(all_docs)} 条 → {output_path}")
    return True


def main():
    parser = argparse.ArgumentParser(description="导出 Qdrant 向量库为 JSON")
    parser.add_argument("--type", choices=["outlines", "chunks", "both"], default="both")
    parser.add_argument("--output", "-o", default="", help="输出目录")
    args = parser.parse_args()

    out_dir = Path(args.output) if args.output else (_ROOT / "outputs" / "rag_exports")
    out_dir.mkdir(parents=True, exist_ok=True)

    types = ["outlines", "chunks"] if args.type == "both" else [args.type]
    for t in types:
        cfg = CONFIGS[t]
        print(f"\n导出{cfg['label']}...")
        export_collection(
            db_dir=cfg["db_dir"],
            collection_name=cfg["collection"],
            output_path=out_dir / f"{t}_export.json",
        )

    print(f"\n完成！输出目录: {out_dir}")


if __name__ == "__main__":
    main()
