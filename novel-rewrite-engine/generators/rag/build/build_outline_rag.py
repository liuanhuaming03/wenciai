#!/usr/bin/env python3
"""Build the simplified outline RAG collection with hybrid-ready metadata."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from tqdm import tqdm

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

from generators.core.config_paths import resolve_config_path
from generators.outline_schema import parse_outline_book
from generators.rag.workspace.vector_store import create_vector_store

OUTLINE_BUILD_CONFIG_PATH = resolve_config_path("rag_outline_build")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


OUTLINE_BUILD_CONFIG = _load_json(OUTLINE_BUILD_CONFIG_PATH)
VECTOR_STORE_CFG = OUTLINE_BUILD_CONFIG.get("vector_store", {}) if isinstance(OUTLINE_BUILD_CONFIG, dict) else {}
INPUT_CFG = OUTLINE_BUILD_CONFIG.get("input", {}) if isinstance(OUTLINE_BUILD_CONFIG, dict) else {}

DB_DIR = Path(os.getenv("OUTLINE_DB_DIR", str(PROJECT_ROOT / "data" / "rag_db" / "qdrant_db"))).expanduser()
QDRANT_URL = str(os.getenv("QDRANT_URL", "") or VECTOR_STORE_CFG.get("url", "") or "").strip()
QDRANT_API_KEY = str(os.getenv("QDRANT_API_KEY", "") or VECTOR_STORE_CFG.get("api_key", "") or "").strip()
COLLECTION_NAME = str(VECTOR_STORE_CFG.get("collection_name", "splitter_outlines") or "splitter_outlines")
RESET_COLLECTION = bool(VECTOR_STORE_CFG.get("reset_collection", True))
EMBED_MODEL = os.getenv(
    "RAG_EMBED_MODEL",
    str(VECTOR_STORE_CFG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")),
)
INPUT_DIR = Path(os.getenv("OUTLINE_INPUT_DIR", str(PROJECT_ROOT / str(INPUT_CFG.get("outline_dir", "data/corpus/outline"))))).expanduser()
INPUT_FILE_SUFFIX = os.getenv("OUTLINE_INPUT_FILE_SUFFIX", str(INPUT_CFG.get("file_suffix", "_拆解结果.txt") or "_拆解结果.txt"))


def _join(values) -> str:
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


def _keyword_text(*values) -> str:
    return "\n".join(str(value or "").strip() for value in values if str(value or "").strip())


def _safe_add(documents: list[str], metadatas: list[dict], ids: list[str], document: str, metadata: dict, record_id: str) -> None:
    text = str(document or "").strip()
    if not text:
        return
    documents.append(text)
    metadatas.append(metadata)
    ids.append(record_id)


def _book_vector_text(payload: dict) -> str:
    return _keyword_text(
        f"核心冲突:{payload.get('core_conflict', '')}",
        f"故事背景:{payload.get('story_background', '')}",
        f"关系概述:{payload.get('relationship_summary', '')}",
        f"主角画像:{payload.get('protagonist_profile', '')}",
        f"结局:{payload.get('ending_summary', '')}",
    )


def _book_keyword_text(payload: dict) -> str:
    return _keyword_text(
        payload.get("world_setting", ""),
        payload.get("original_genre", ""),
        _join(payload.get("genre_tags", []) or []),
        _join(payload.get("core_trope", []) or []),
    )


def _character_vector_text(profile: dict) -> str:
    return _keyword_text(
        profile.get("name", ""),
        profile.get("relationship_position", ""),
        profile.get("image_desc", ""),
        profile.get("personality", ""),
        _join(profile.get("key_experiences", []) or []),
    )


def _character_keyword_text(profile: dict) -> str:
    return _keyword_text(
        profile.get("name", ""),
        profile.get("role_position", ""),
        _join(profile.get("tags", []) or []),
        _join(profile.get("relationship_tags", []) or []),
    )


def _chapter_vector_text(card: dict) -> str:
    return _keyword_text(f"剧情:{card.get('plot_summary', '')}")


def _chapter_keyword_text(card: dict) -> str:
    return _keyword_text(
        _stage_label(card),
        _join(card.get("article_emotion", []) or []),
        _join(card.get("reader_emotion", []) or []),
        card.get("pacing", ""),
    )


def build_outline_db() -> None:
    print("=" * 50)
    print("梗概库构建 simplified_v1 (keyword + vector fields)")
    print("=" * 50)
    if not INPUT_DIR.exists():
        print(f"未找到梗概拆解结果目录：{INPUT_DIR}")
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
    _ = collection.embedder(["warmup"])

    files = sorted(path for path in INPUT_DIR.iterdir() if path.is_file() and path.suffix == ".txt" and path.name.endswith(INPUT_FILE_SUFFIX))
    documents: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []
    counts = {"outline_book": 0, "character_profile": 0, "chapter_card": 0}

    for path in tqdm(files, desc="读取梗概", unit="本"):
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
        if not text:
            continue
        payload = parse_outline_book(text, path.name)
        book_id = str(payload.get("book_id", "") or "").strip()
        title = str(payload.get("title", "") or "").strip()
        source = path.name
        keyword_text = _book_keyword_text(payload)
        vector_text = _book_vector_text(payload)
        _safe_add(
            documents,
            metadatas,
            ids,
            vector_text,
            {
                "record_type": "outline_book",
                "section_key": "outline_book",
                "book_id": book_id,
                "source": source,
                "title": title,
                "world_setting": str(payload.get("world_setting", "") or ""),
                "genre": str(payload.get("original_genre", "") or _join(payload.get("genre_tags", []) or [])),
                "core_trope": _join(payload.get("core_trope", []) or []),
                "character_tags": "",
                "core_conflict": str(payload.get("core_conflict", "") or ""),
                "story_background": str(payload.get("story_background", "") or ""),
                "relationship_summary": str(payload.get("relationship_summary", "") or ""),
                "protagonist_profile": str(payload.get("protagonist_profile", "") or ""),
                "ending_summary": str(payload.get("ending_summary", "") or ""),
                "keyword_text": keyword_text,
                "vector_text": vector_text,
                "retrieval_text": vector_text,
                "chapter_card_count": len(payload.get("chapter_cards", []) or []),
                "character_count": len(payload.get("character_list", []) or []),
            },
            f"ob_{book_id}",
        )
        counts["outline_book"] += 1

        for profile in payload.get("character_list", []) or []:
            name = str(profile.get("name", "") or "").strip()
            character_id = str(profile.get("character_id", "") or name).strip()
            keyword_text = _character_keyword_text(profile)
            vector_text = _character_vector_text(profile)
            _safe_add(
                documents,
                metadatas,
                ids,
                vector_text,
                {
                    "record_type": "character_profile",
                    "section_key": "character_profile",
                    "book_id": book_id,
                    "source": source,
                    "title": title,
                    "name": name,
                    "character_tags": _join(profile.get("tags", []) or []),
                    "role_position": str(profile.get("role_position", "") or ""),
                    "relationship_position": str(profile.get("relationship_position", "") or ""),
                    "keyword_text": keyword_text,
                    "vector_text": vector_text,
                    "retrieval_text": vector_text,
                },
                f"cp_{character_id}",
            )
            counts["character_profile"] += 1

        for card in payload.get("chapter_cards", []) or []:
            chapter_card_id = str(card.get("chapter_card_id", "") or "").strip()
            chapter_no = int(card.get("chapter_no", 0) or 0)
            keyword_text = _chapter_keyword_text(card)
            vector_text = _chapter_vector_text(card)
            _safe_add(
                documents,
                metadatas,
                ids,
                vector_text,
                {
                    "record_type": "chapter_card",
                    "section_key": "chapter_card",
                    "book_id": book_id,
                    "chapter_card_id": chapter_card_id,
                    "source": source,
                    "title": title,
                    "chapter_no": chapter_no,
                    "stage_label": _stage_label(card),
                    "plot": str(card.get("plot_summary", "") or ""),
                    "article_emotion": _join(card.get("article_emotion", []) or []),
                    "reader_emotion": _join(card.get("reader_emotion", []) or []),
                    "pacing": str(card.get("pacing", "") or ""),
                    "keyword_text": keyword_text,
                    "vector_text": vector_text,
                    "retrieval_text": vector_text,
                },
                f"cc_{chapter_card_id}",
            )
            counts["chapter_card"] += 1

    if documents:
        collection.add(documents=documents, metadatas=metadatas, ids=ids)

    print("\n" + "=" * 50)
    print(f"构建完成！总条目={len(ids)}")
    for key in ("outline_book", "character_profile", "chapter_card"):
        print(f"  {key:20s} {counts.get(key, 0):>4d}")
    print("=" * 50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="梗概库构建脚本 simplified_v1")
    parser.parse_args()
    build_outline_db()
