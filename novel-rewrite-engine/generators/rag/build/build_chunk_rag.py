#!/usr/bin/env python3
"""Build the simplified body chunk RAG collection.

The new schema removes legacy five-class tags and all rule-derived labels.
Metadata keeps only source/location fields, chapter-card keyword fields, and
snippet_route.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from tqdm import tqdm

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

from generators.core.config_paths import resolve_config_path
from generators.outline_schema import chapter_card_map, parse_outline_book, source_name_to_book_id
from generators.rag.build.chunk_labeler import label_scene_chunks
from generators.rag.build.semantic_chunker import build_semantic_scene_entries
from generators.rag.workspace.vector_store import create_vector_store

RAG_BUILD_CONFIG_PATH = resolve_config_path("rag_chunk_build")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


RAG_BUILD_CONFIG = _load_json(RAG_BUILD_CONFIG_PATH)
VECTOR_STORE_CFG = RAG_BUILD_CONFIG.get("vector_store", {}) if isinstance(RAG_BUILD_CONFIG, dict) else {}
INPUT_CFG = RAG_BUILD_CONFIG.get("input", {}) if isinstance(RAG_BUILD_CONFIG, dict) else {}
CHUNKING_CFG = RAG_BUILD_CONFIG.get("chunking", {}) if isinstance(RAG_BUILD_CONFIG, dict) else {}
PAYWALL_CFG = RAG_BUILD_CONFIG.get("paywall", {}) if isinstance(RAG_BUILD_CONFIG, dict) else {}

DB_DIR = Path(os.getenv("CHUNK_DB_DIR", str(PROJECT_ROOT / "data" / "rag_db" / "qdrant_db"))).expanduser()
QDRANT_URL = str(os.getenv("QDRANT_URL", "") or VECTOR_STORE_CFG.get("url", "") or "").strip()
QDRANT_API_KEY = str(os.getenv("QDRANT_API_KEY", "") or VECTOR_STORE_CFG.get("api_key", "") or "").strip()
COLLECTION_NAME = str(VECTOR_STORE_CFG.get("collection_name", "tomato_novels") or "tomato_novels")
RESET_COLLECTION = bool(VECTOR_STORE_CFG.get("reset_collection", True))
EMBED_MODEL = os.getenv(
    "RAG_EMBED_MODEL",
    str(VECTOR_STORE_CFG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")),
)
INPUT_DIR = Path(os.getenv("CHUNK_INPUT_DIR", str(PROJECT_ROOT / str(INPUT_CFG.get("bestseller_dir", "data/corpus/bestseller"))))).expanduser()
OUTLINE_INPUT_DIR = Path(os.getenv("CHUNK_OUTLINE_DIR", str(PROJECT_ROOT / str(INPUT_CFG.get("outline_dir", "data/corpus/outline"))))).expanduser()
DEFAULT_LABEL_MODEL = os.getenv("CHUNK_LABEL_MODEL", str(VECTOR_STORE_CFG.get("default_label_model", "volc") or "volc")).strip()

L1_CHUNK_MIN = int(CHUNKING_CFG.get("l1_chunk_min", 320) or 320)
L1_CHUNK_MAX = int(CHUNKING_CFG.get("l1_chunk_max", 1200) or 1200)
L1_CHUNK_MIN_SENTENCES = int(CHUNKING_CFG.get("l1_chunk_min_sentences", 4) or 4)
L1_CHUNK_MAX_SENTENCES = int(CHUNKING_CFG.get("l1_chunk_max_sentences", 12) or 12)
CHUNK_SPLIT_MODE = os.getenv("CHUNK_SPLIT_MODE", str(CHUNKING_CFG.get("split_mode", "semantic") or "semantic")).strip().lower()
SEMANTIC_BREAK_PERCENTILE = float(os.getenv("SEMANTIC_BREAK_PERCENTILE", str(CHUNKING_CFG.get("semantic_break_percentile", 0.78) or 0.78)))
CHUNK_OVERLAP_SENTENCES = int(os.getenv("CHUNK_OVERLAP_SENTENCES", str(CHUNKING_CFG.get("chunk_overlap_sentences", 2) or 2)))
PAYWALL_CHAPTER = str(PAYWALL_CFG.get("chapter", "4") or "4")
PAYWALL_TAIL_CHUNKS = int(PAYWALL_CFG.get("tail_chunks", 2) or 2)

CHAPTER_HEADER_PATTERNS = [
    re.compile(r"^\s*第0*(\d{1,3})章(?:\s*[:：\-—]\s*.*|\s+.*)?\s*$"),
    re.compile(r"^\s*\*+\s*0*(\d{1,3})\s*[\.．、]\s*$"),
]
SENT_END = set("。！？；…!?")
TRAILING_CLOSERS = set('”’」』】）》〕）)]')
VALID_ROUTES = ("dialogue", "action", "emotion", "conflict", "progression", "hook")


def _title_from_filename(name: str) -> str:
    base = os.path.splitext(name)[0]
    base = re.sub(r"^\d+[_-]?", "", base)
    return base.strip()


def _normalize_chapter_no(value: str) -> str:
    s = str(value or "").strip()
    return str(int(s)) if s.isdigit() else s


def _chapter_no_int(value: str | int | None) -> int:
    try:
        return int(str(value or "").strip() or "0")
    except Exception:
        return 0


def _join_tags(values) -> str:
    if isinstance(values, str):
        return values.strip()
    out: list[str] = []
    for item in values or []:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return "|".join(out)


def _stage_label(card: dict) -> str:
    stage = str(card.get("stage", "") or "").strip()
    stage_index = int(card.get("stage_index", 0) or 0)
    note = str(card.get("notes", "") or "").strip()
    if stage_index and stage and note:
        return f"第{stage_index}阶段（{stage}）：{note}"
    if stage_index and stage:
        return f"第{stage_index}阶段（{stage}）"
    return stage or note


def _detect_chapter_header(line: str) -> dict | None:
    s = line.strip()
    for pattern in CHAPTER_HEADER_PATTERNS:
        match = pattern.match(s)
        if not match:
            continue
        tail = s.split("章", 1)[1].strip(" ：:-—") if "章" in s else ""
        return {"chapter_no": match.group(1).strip(), "chapter_title": tail}
    return None


def _split_novel_sections(raw_text: str) -> list[dict]:
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[dict] = []
    current = {"section_type": "intro", "chapter_no": "", "chapter_title": "", "lines": []}
    for line in lines:
        header = _detect_chapter_header(line)
        if header:
            if any(x.strip() for x in current["lines"]):
                sections.append(current)
            current = {"section_type": "chapter", "chapter_no": header["chapter_no"], "chapter_title": header["chapter_title"], "lines": []}
            continue
        current["lines"].append(line)
    if any(x.strip() for x in current["lines"]):
        sections.append(current)
    if sections and not any(sec["section_type"] == "chapter" for sec in sections):
        merged: list[str] = []
        for sec in sections:
            merged.extend(sec["lines"])
        return [{"section_type": "chapter", "chapter_no": "1", "chapter_title": "", "lines": merged}]
    return sections


def _clean_text(text: str) -> str:
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        line = raw.strip()
        if not line or re.match(r"^\s*[=\-_*~─═—━·•]{3,}\s*$", line):
            continue
        if re.match(r"^\s*(作者有话说|本章完|全文完|END)\s*$", line, re.I):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _extend_cut(text: str, cut: int) -> int:
    while cut < len(text) and text[cut] in TRAILING_CLOSERS:
        cut += 1
    return cut


def _split_sentences(text: str) -> list[str]:
    text = re.sub(r"\n+", "\n", str(text or "")).strip()
    if not text:
        return []
    out: list[str] = []
    start = 0
    for idx, char in enumerate(text):
        if char not in SENT_END:
            continue
        cut = _extend_cut(text, idx + 1)
        seg = text[start:cut].strip()
        if seg:
            out.append(seg)
        start = cut
    tail = text[start:].strip()
    if tail:
        out.append(tail if tail[-1] in SENT_END else tail + "。")
    return out


def _build_chunk_entries(sentences: list[str]) -> list[dict]:
    entries: list[dict] = []
    cur: list[str] = []
    start = 0
    cur_len = 0
    for idx, sent in enumerate(sentences):
        if not cur:
            cur, start, cur_len = [sent], idx, len(sent)
            continue
        if len(cur) >= L1_CHUNK_MAX_SENTENCES or (len(cur) >= L1_CHUNK_MIN_SENTENCES and cur_len + len(sent) >= L1_CHUNK_MAX):
            text = "".join(cur).strip()
            if text:
                entries.append({"text": text, "sentence_start": start, "sentence_end": start + len(cur) - 1, "sentence_count": len(cur)})
            cur, start, cur_len = [sent], idx, len(sent)
            continue
        cur.append(sent)
        cur_len += len(sent)
    if cur:
        entries.append({"text": "".join(cur).strip(), "sentence_start": start, "sentence_end": start + len(cur) - 1, "sentence_count": len(cur)})
    return entries


def _route_view_text(route: str, text: str) -> str:
    sentences = _split_sentences(text)
    if route == "dialogue":
        picked = [s for s in sentences if "“" in s or "”" in s or "？" in s or "！" in s]
    elif route == "action":
        picked = [s for s in sentences if any(w in s for w in ("抓", "推", "甩", "按", "拽", "拿出", "签", "拨", "挂", "转身", "离开"))]
    elif route == "emotion":
        picked = [s for s in sentences if any(w in s for w in ("冷笑", "沉默", "发白", "慌", "哽咽", "眼眶", "难堪", "讽刺"))]
    elif route == "conflict":
        picked = [s for s in sentences if any(w in s for w in ("离婚", "退婚", "凭什么", "质问", "背叛", "小三", "羞辱", "反驳", "证据"))]
    elif route == "hook":
        picked = sentences[-2:]
    else:
        picked = sentences[:3]
    picked = picked or sentences[:2]
    return "".join(picked[:3]).strip()[:360]


def _retrieval_text(*, chunk_text: str, route: str, chapter_card: dict) -> str:
    parts = [
        f"路线:{route}",
        f"剧情:{str(chapter_card.get('plot_summary', '') or '')}",
        f"阶段:{_stage_label(chapter_card)}",
        f"文章情绪:{_join_tags(chapter_card.get('article_emotion', []) or [])}",
        f"读者情绪:{_join_tags(chapter_card.get('reader_emotion', []) or [])}",
        f"节奏:{str(chapter_card.get('pacing', '') or '')}",
        f"片段:{chunk_text[:260]}",
    ]
    return "\n".join(part for part in parts if part.split(":", 1)[-1].strip())[:900]


def _base_metadata(
    *,
    source: str,
    title: str,
    book_id: str,
    record_type: str,
    snippet_route: str,
    chunk_id: str,
    parent_chunk_id: str,
    chapter_no: int,
    chapter_title: str,
    section_type: str,
    chunk_level: str,
    content_role: str,
    text: str,
    entry: dict,
    chapter_card: dict,
    label_source: str,
) -> dict:
    return {
        "record_type": record_type,
        "snippet_route": snippet_route,
        "source": source,
        "title": title,
        "book_id": book_id,
        "chapter_no": chapter_no,
        "chapter_title": chapter_title,
        "chunk_id": chunk_id,
        "parent_chunk_id": parent_chunk_id,
        "prev_chunk_id": "",
        "next_chunk_id": "",
        "section_type": section_type,
        "chunk_level": chunk_level,
        "content_role": content_role,
        "sentence_start": int(entry.get("sentence_start", 0) or 0),
        "sentence_end": int(entry.get("sentence_end", 0) or 0),
        "sentence_count": int(entry.get("sentence_count", 0) or 0),
        "char_len": len(text),
        "stage_label": _stage_label(chapter_card),
        "plot": str(chapter_card.get("plot_summary", "") or ""),
        "article_emotion": _join_tags(chapter_card.get("article_emotion", []) or []),
        "reader_emotion": _join_tags(chapter_card.get("reader_emotion", []) or []),
        "pacing": str(chapter_card.get("pacing", "") or ""),
        "label_source": label_source,
    }


def build_vector_db(model_name: str = DEFAULT_LABEL_MODEL, limit: int = 0) -> None:
    print("=" * 50)
    print("片段库构建 simplified_v1 (snippet_route + chapter-card five fields)")
    print("=" * 50)
    if not INPUT_DIR.exists():
        print(f"未找到小说原文目录：{INPUT_DIR}")
        return

    DB_DIR.mkdir(parents=True, exist_ok=True)
    collection = create_vector_store(
        db_dir=DB_DIR,
        collection_name=COLLECTION_NAME,
        model_name=EMBED_MODEL,
        local_files_only=True,
        reset=RESET_COLLECTION,
        url=QDRANT_URL,
        api_key=QDRANT_API_KEY,
    )
    embed_fn = collection.embedder
    _ = embed_fn(["warmup"])

    documents: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []
    route_counts: dict[str, int] = {}
    record_counts: dict[str, int] = {}
    files_seen = 0
    total_records = 0

    def add_record(doc: str, meta: dict, rid: str) -> None:
        nonlocal total_records
        if not str(doc or "").strip():
            return
        documents.append(doc)
        metadatas.append(meta)
        ids.append(rid)
        total_records += 1
        route_counts[meta.get("snippet_route", "")] = route_counts.get(meta.get("snippet_route", ""), 0) + 1
        record_counts[meta.get("record_type", "")] = record_counts.get(meta.get("record_type", ""), 0) + 1

    def flush() -> None:
        nonlocal documents, metadatas, ids
        if not documents:
            return
        collection.add(documents=documents, metadatas=metadatas, ids=ids)
        tqdm.write(f"  已写入 {len(documents)} 条 → 向量库")
        documents, metadatas, ids = [], [], []

    all_files = sorted(f for f in os.listdir(INPUT_DIR) if f.endswith(".txt"))
    if limit > 0:
        all_files = all_files[:limit]

    for file_idx, filename in enumerate(tqdm(all_files, desc="读取小说", unit="篇", dynamic_ncols=True), 1):
        raw = (INPUT_DIR / filename).read_text(encoding="utf-8", errors="ignore")
        title = _title_from_filename(filename)
        book_id = source_name_to_book_id(filename)
        outline_path = OUTLINE_INPUT_DIR / f"{Path(filename).stem}_拆解结果.txt"
        outline_book = parse_outline_book(outline_path.read_text(encoding="utf-8", errors="ignore"), outline_path.name) if outline_path.exists() else {"chapter_cards": []}
        chapter_cards = chapter_card_map(outline_book)
        files_seen += 1

        for sec_idx, sec in enumerate(_split_novel_sections(raw)):
            cleaned = _clean_text("\n".join(sec["lines"]))
            if not cleaned:
                continue
            sentences = _split_sentences(cleaned)
            if not sentences:
                continue
            chapter_no = _normalize_chapter_no(sec["chapter_no"])
            chapter_no_int = _chapter_no_int(chapter_no)
            is_intro = sec["section_type"] == "intro"
            chapter_card = chapter_cards.get(chapter_no_int, {}) if chapter_no_int > 0 else {}

            if is_intro:
                chunk_entries = [{"text": "".join(sentences), "sentence_start": 0, "sentence_end": len(sentences) - 1, "sentence_count": len(sentences)}]
            elif CHUNK_SPLIT_MODE == "semantic":
                try:
                    chunk_entries = build_semantic_scene_entries(
                        sentences,
                        embedder=embed_fn,
                        min_len=L1_CHUNK_MIN,
                        max_len=L1_CHUNK_MAX,
                        min_sentences=L1_CHUNK_MIN_SENTENCES,
                        max_sentences=L1_CHUNK_MAX_SENTENCES,
                        break_percentile=SEMANTIC_BREAK_PERCENTILE,
                        overlap_sentences=CHUNK_OVERLAP_SENTENCES,
                        anchor_texts=[str(chapter_card.get("plot_summary", "") or "")],
                    )
                except Exception as exc:
                    tqdm.write(f"  【语义切块回退】{filename} 第{chapter_no or '?'}章: {exc}")
                    chunk_entries = _build_chunk_entries(sentences)
            else:
                chunk_entries = _build_chunk_entries(sentences)

            scene_chunks = []
            total_chunks = len(chunk_entries)
            for order_idx, entry in enumerate(chunk_entries):
                is_paywall = (not is_intro and chapter_no == PAYWALL_CHAPTER and order_idx >= total_chunks - PAYWALL_TAIL_CHUNKS)
                content_role = "intro" if is_intro else ("paywall_candidate" if is_paywall else "chapter_scene")
                scene_chunks.append({
                    "chunk_id": f"{filename}::{sec['section_type']}::{chapter_no or 'intro'}::{order_idx}",
                    "text": entry["text"],
                    "sentence_start": entry["sentence_start"],
                    "sentence_end": entry["sentence_end"],
                    "sentence_count": entry["sentence_count"],
                    "content_role": content_role,
                    "is_paywall_candidate": is_paywall,
                })

            labels = label_scene_chunks(
                source_name=filename,
                title=title,
                section_type=sec["section_type"],
                chapter_no=chapter_no,
                section_text=cleaned,
                scene_chunks=scene_chunks,
                model_name=model_name,
            ) if scene_chunks else {}

            body_ids: list[str] = []
            section_records: list[tuple[str, dict, str]] = []
            for order_idx, entry in enumerate(scene_chunks, 1):
                label = labels.get(str(entry["chunk_id"]), {})
                text = str(entry.get("text", "") or "")
                label_source = str(label.get("label_source", "") or "fallback_rule")
                routes = [r for r in (label.get("snippet_routes") or ["progression"]) if r in VALID_ROUTES]
                if "progression" not in routes:
                    routes.append("progression")
                body_chunk_id = f"{book_id}_ch{chapter_no_int:02d}_l1_{sec_idx + 1:02d}_{order_idx:02d}" if chapter_no_int else f"{book_id}_intro_l1_{order_idx:02d}"
                body_ids.append(body_chunk_id)
                body_meta = _base_metadata(
                    source=filename,
                    title=title,
                    book_id=book_id,
                    record_type="body_chunk",
                    snippet_route="progression",
                    chunk_id=body_chunk_id,
                    parent_chunk_id="",
                    chapter_no=chapter_no_int,
                    chapter_title=sec["chapter_title"],
                    section_type=sec["section_type"],
                    chunk_level="L1",
                    content_role=str(entry.get("content_role", "")),
                    text=text,
                    entry=entry,
                    chapter_card=chapter_card,
                    label_source=label_source,
                )
                body_meta["retrieval_text"] = _retrieval_text(
                    chunk_text=text,
                    route="progression",
                    chapter_card=chapter_card,
                )
                section_records.append((text, body_meta, f"c_{body_chunk_id}"))

                for route in routes:
                    if route == "progression":
                        continue
                    view_text = _route_view_text(route, text)
                    if not view_text:
                        continue
                    snippet_id = f"{body_chunk_id}_{route}_01"
                    meta = _base_metadata(
                        source=filename,
                        title=title,
                        book_id=book_id,
                        record_type="style_snippet",
                        snippet_route=route,
                        chunk_id=snippet_id,
                        parent_chunk_id=body_chunk_id,
                        chapter_no=chapter_no_int,
                        chapter_title=sec["chapter_title"],
                        section_type=sec["section_type"],
                        chunk_level="snippet",
                        content_role=str(entry.get("content_role", "")),
                        text=view_text,
                        entry=entry,
                        chapter_card=chapter_card,
                        label_source=label_source,
                    )
                    meta["retrieval_text"] = _retrieval_text(
                        chunk_text=view_text,
                        route=route,
                        chapter_card=chapter_card,
                    )
                    section_records.append((view_text, meta, f"s_{snippet_id}"))

            for idx, body_id in enumerate(body_ids):
                for _doc, meta, _rid in section_records:
                    if meta.get("chunk_id") != body_id:
                        continue
                    meta["prev_chunk_id"] = body_ids[idx - 1] if idx > 0 else ""
                    meta["next_chunk_id"] = body_ids[idx + 1] if idx + 1 < len(body_ids) else ""

            for doc, meta, rid in section_records:
                add_record(doc, meta, rid)

        if file_idx % 5 == 0:
            flush()
    flush()

    print("\n" + "=" * 50)
    print(f"构建完成！文件={files_seen}  总条目={total_records}")
    print("记录类型分布：")
    for key, value in sorted(record_counts.items(), key=lambda item: (-item[1], item[0])):
        print(f"  {key:18s} {value:>6d}")
    print("路线分布：")
    for key, value in sorted(route_counts.items(), key=lambda item: (-item[1], item[0])):
        print(f"  {key:18s} {value:>6d}")
    print("=" * 50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="片段库构建脚本 simplified_v1")
    parser.add_argument("--model", default=DEFAULT_LABEL_MODEL)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--split-mode", default=CHUNK_SPLIT_MODE, choices=["semantic", "rule"])
    args = parser.parse_args()
    CHUNK_SPLIT_MODE = str(args.split_mode or CHUNK_SPLIT_MODE).strip().lower() or CHUNK_SPLIT_MODE
    build_vector_db(model_name=args.model, limit=args.limit)
