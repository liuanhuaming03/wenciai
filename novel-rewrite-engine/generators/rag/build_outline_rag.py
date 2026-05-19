"""
梗概库构建脚本 v20

根据《小说梗概模板字段设计 + 章节剧情卡 Schema + 正文 Chunk 标签规范》
将梗概拆解结果重建为三类核心记录：
  1. outline_book
  2. outline_character_profile
  3. outline_chapter_card
"""

import argparse
import json
import os
import sys
from pathlib import Path

from tqdm import tqdm
from vector_store import create_vector_store

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.append(str(_PROJECT_ROOT))

from generators.outline_schema import (
    build_character_retrieval_text,
    build_chapter_card_retrieval_text,
    build_outline_book_retrieval_text,
    parse_outline_book,
)
from generators.core.config_paths import resolve_config_path
CONFIG_DIR = _PROJECT_ROOT / "config"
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

DB_DIR = Path(
    os.getenv(
        "OUTLINE_DB_DIR",
        str(_PROJECT_ROOT / "data" / "rag_db" / "qdrant_db"),
    )
).expanduser()
QDRANT_URL = str(os.getenv("QDRANT_URL", "") or VECTOR_STORE_CFG.get("url", "") or "").strip()
QDRANT_API_KEY = str(os.getenv("QDRANT_API_KEY", "") or VECTOR_STORE_CFG.get("api_key", "") or "").strip()
COLLECTION_NAME = str(VECTOR_STORE_CFG.get("collection_name", "splitter_outlines") or "splitter_outlines")
RESET_COLLECTION = bool(VECTOR_STORE_CFG.get("reset_collection", True))
EMBED_MODEL = os.getenv(
    "RAG_EMBED_MODEL",
    str(VECTOR_STORE_CFG.get("embed_model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2") or "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
)
INPUT_DIR = Path(
    os.getenv(
        "RAG_OUTLINE_DIR",
        os.getenv(
            "OUTLINE_INPUT_DIR",
            str(_PROJECT_ROOT / str(INPUT_CFG.get("outline_dir", "data/corpus/outline") or "data/corpus/outline")),
        ),
    )
).expanduser()
INPUT_FILE_SUFFIX = os.getenv(
    "OUTLINE_INPUT_FILE_SUFFIX",
    str(INPUT_CFG.get("file_suffix", "_拆解结果.txt") or "_拆解结果.txt"),
)


def _safe_add_record(
    *,
    documents: list[str],
    metadatas: list[dict],
    ids: list[str],
    document: str,
    metadata: dict,
    record_id: str,
) -> None:
    text = str(document or "").strip()
    if not text:
        return
    documents.append(text)
    metadatas.append(metadata)
    ids.append(record_id)


def build_outline_db() -> None:
    print("=" * 50)
    print("梗概库构建 v20 (outline_book + chapter_card + character_profile)")
    print("=" * 50)

    if not INPUT_DIR.exists():
        print(f"未找到梗概拆解结果目录，请检查：{INPUT_DIR}")
        return

    try:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        print(f"嵌入模型：{EMBED_MODEL}")
        print(f"向量后端：qdrant server ({QDRANT_URL})" if QDRANT_URL else "向量后端：qdrant local")
        print("首次运行可能需要下载模型，请耐心等待…")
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
    except Exception as exc:
        print(f"【错误】嵌入模型加载失败：{exc}")
        sys.exit(1)

    files = sorted(
        f for f in INPUT_DIR.iterdir()
        if f.is_file() and f.suffix == ".txt" and f.name.endswith(INPUT_FILE_SUFFIX)
    )
    if not files:
        print(f"未找到拆解结果文件，请检查目录：{INPUT_DIR}")
        return

    documents: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []
    files_seen = 0
    record_counts = {
        "outline_book": 0,
        "character_profile": 0,
        "chapter_card": 0,
    }

    for path in tqdm(files, desc="读取梗概", unit="本"):
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
        if not text:
            continue

        payload = parse_outline_book(text, path.name)
        files_seen += 1
        book_id = str(payload.get("book_id", "")).strip()
        title = str(payload.get("title", "")).strip()
        source = path.name

        _safe_add_record(
            documents=documents,
            metadatas=metadatas,
            ids=ids,
            document=build_outline_book_retrieval_text(payload),
            metadata={
                "record_type": "outline_book",
                "section_key": "outline_book",
                "book_id": book_id,
                "source": source,
                "title": title,
                "audience_gender": str(payload.get("audience_gender", "") or ""),
                "original_genre": str(payload.get("original_genre", "") or ""),
                "world_setting": str(payload.get("world_setting", "") or ""),
                "core_trope_text": "|".join(payload.get("core_trope", []) or []),
                "core_conflict": str(payload.get("core_conflict", "") or ""),
                "core_conflict_scene": str(payload.get("core_conflict_scene", "") or ""),
                "story_background": str(payload.get("story_background", "") or ""),
                "opening_conflict": str(payload.get("opening_conflict", "") or ""),
                "protagonist_profile": str(payload.get("protagonist_profile", "") or ""),
                "mainline_events_text": "|".join(payload.get("mainline_events", []) or []),
                "ending_summary": str(payload.get("ending_summary", "") or ""),
                "one_line_hook": str(payload.get("one_line_hook", "") or ""),
                "chapter_card_count": len(payload.get("chapter_cards", []) or []),
                "source_chapter_count": int(payload.get("source_chapter_count", 0) or 0),
                "chapter_count_mode": str(payload.get("chapter_count_mode", "") or ""),
                "relationship_summary": str(payload.get("relationship_summary", "") or ""),
                "character_count": len(payload.get("character_list", []) or []),
                "version": str(payload.get("version", "") or ""),
            },
            record_id=f"ob_{book_id}",
        )
        record_counts["outline_book"] += 1

        for profile in payload.get("character_list", []) or []:
            name = str(profile.get("name", "") or "").strip()
            character_id = str(profile.get("character_id", "") or "").strip()
            _safe_add_record(
                documents=documents,
                metadatas=metadatas,
                ids=ids,
                document=build_character_retrieval_text(profile),
                metadata={
                    "record_type": "character_profile",
                    "section_key": "character_profile",
                    "book_id": book_id,
                    "character_id": character_id,
                    "source": source,
                    "title": title,
                    "name": name,
                    "role_position": str(profile.get("role_position", "") or ""),
                    "relationship_position": str(profile.get("relationship_position", "") or ""),
                    "relationship_group": str(profile.get("relationship_group", "") or ""),
                    "tags_text": "|".join(profile.get("tags", []) or []),
                    "relationship_tags_text": "|".join(profile.get("relationship_tags", []) or []),
                    "image_desc": str(profile.get("image_desc", "") or ""),
                    "personality": str(profile.get("personality", "") or ""),
                    "key_experiences_text": "|".join(profile.get("key_experiences", []) or []),
                    "extra_attributes_json": str(profile.get("extra_attributes", {}) or {}),
                },
                record_id=f"cp_{character_id or name}",
            )
            record_counts["character_profile"] += 1

        for card in payload.get("chapter_cards", []) or []:
            chapter_card_id = str(card.get("chapter_card_id", "") or "").strip()
            chapter_no = int(card.get("chapter_no", 0) or 0)
            _safe_add_record(
                documents=documents,
                metadatas=metadatas,
                ids=ids,
                document=build_chapter_card_retrieval_text(card),
                metadata={
                    "record_type": "chapter_card",
                    "section_key": "chapter_card",
                    "book_id": book_id,
                    "chapter_card_id": chapter_card_id,
                    "source": source,
                    "title": title,
                    "chapter_no": chapter_no,
                    "source_chapter_count": int(payload.get("source_chapter_count", 0) or 0),
                    "chapter_count_mode": str(payload.get("chapter_count_mode", "") or ""),
                    "stage": str(card.get("stage", "") or ""),
                    "plot_summary": str(card.get("plot_summary", "") or ""),
                    "pacing": str(card.get("pacing", "") or ""),
                    "article_emotion_text": "|".join(card.get("article_emotion", []) or []),
                    "reader_emotion_text": "|".join(card.get("reader_emotion", []) or []),
                },
                record_id=f"cc_{chapter_card_id}",
            )
            record_counts["chapter_card"] += 1

    if documents:
        collection.add(documents=documents, metadatas=metadatas, ids=ids)

    print("\n" + "=" * 50)
    print(f"构建完成！文件={files_seen}  总条目={len(ids)}")
    print(f"数据库路径：{DB_DIR}")
    print("─" * 50)
    print("记录类型分布：")
    for key in ("outline_book", "character_profile", "chapter_card"):
        print(f"  {key:20s} {record_counts.get(key, 0):>4d}")
    print("=" * 50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="梗概库构建脚本 v20")
    parser.parse_args()
    build_outline_db()
