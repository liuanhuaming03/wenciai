#!/usr/bin/env python3
"""
ChromaDB 向量库导出工具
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

try:
    import chromadb
except ImportError:
    print("需要安装 chromadb: pip install chromadb")
    sys.exit(1)

_ROOT = Path(__file__).resolve().parent.parent.parent

CONFIGS = {
    "outlines": {
        "db_dir": _ROOT / "system/data/rag_db/modern_romantic_outlines",
        "collection": "splitter_outlines",
        "label": "梗概库",
    },
    "chunks": {
        "db_dir": _ROOT / "system/data/rag_db/modern_romantic_novel",
        "collection": "tomato_novels",
        "label": "片段库",
    },
}


def export_collection(db_dir: Path, collection_name: str, output_path: Path):
    if not db_dir.exists():
        print(f"  ⚠ 数据库目录不存在: {db_dir}")
        return False

    client = chromadb.PersistentClient(path=str(db_dir))
    try:
        col = client.get_collection(name=collection_name)
    except Exception as e:
        print(f"  ⚠ 无法打开集合 {collection_name}: {e}")
        return False

    count = col.count()
    print(f"  集合 {collection_name}: {count} 条记录")
    if count == 0:
        return False

    # 分批获取（ChromaDB 单次 get 有限制）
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
    level_distribution = {}
    role_distribution = {}
    section_distribution = {}
    sources = set()
    for idx, (doc, meta, rid) in enumerate(zip(all_docs, all_metas, all_ids)):
        meta = meta or {}
        style = str(meta.get("style_tag", "") or "")
        level = str(meta.get("chunk_level", "") or "")
        role = str(meta.get("content_role", "") or "")
        section = str(meta.get("section_type", "") or "")
        source = str(meta.get("source", "") or "")
        if style:
            style_distribution[style] = style_distribution.get(style, 0) + 1
        if level:
            level_distribution[level] = level_distribution.get(level, 0) + 1
        if role:
            role_distribution[role] = role_distribution.get(role, 0) + 1
        if section:
            section_distribution[section] = section_distribution.get(section, 0) + 1
        if source:
            sources.add(source)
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
        "schema_version": 2,
        "summary": {
            "source_count": len(sources),
            "style_distribution": dict(sorted(style_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "chunk_level_distribution": dict(sorted(level_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "content_role_distribution": dict(sorted(role_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
            "section_type_distribution": dict(sorted(section_distribution.items(), key=lambda kv: (-kv[1], kv[0]))),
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
    parser = argparse.ArgumentParser(description="导出 ChromaDB 向量库为 JSON")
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
