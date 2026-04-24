#!/usr/bin/env python3
"""
把缓存快照 JSON 导入当前 chunk_db，供生成器临时检索。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JSON = ROOT / "small_outputs" / "rag_exports" / "chunks_export_partial_8.json"
DB_DIR = Path(
    os.getenv(
        "CHUNK_DB_DIR",
        str(ROOT / "small_data" / "rag_db" / "chunk_db"),
    )
).expanduser()
COLLECTION_NAME = "tomato_novels"
EMBED_MODEL = os.getenv(
    "RAG_EMBED_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


def main() -> None:
    parser = argparse.ArgumentParser(description="导入缓存快照到 chunk_db")
    parser.add_argument("--input", default=str(DEFAULT_JSON), help="快照 JSON 路径")
    parser.add_argument("--reset", action="store_true", help="导入前重建集合")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser()
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    records = payload.get("records", []) or []
    if not records:
        raise RuntimeError(f"快照为空：{input_path}")

    DB_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(DB_DIR))
    embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=EMBED_MODEL,
        local_files_only=True,
    )
    _ = embed_fn(["warmup"])

    if args.reset:
        try:
            client.delete_collection(name=COLLECTION_NAME)
        except Exception:
            pass

    col = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embed_fn,
    )

    documents = [str((item or {}).get("document", "") or "") for item in records]
    metadatas = [dict((item or {}).get("metadata", {}) or {}) for item in records]
    ids = []
    for idx, item in enumerate(records):
        meta = dict((item or {}).get("metadata", {}) or {})
        source = str(meta.get("source", "") or "snapshot")
        chunk_id = str(meta.get("chunk_id", "") or "")
        raw_id = str((item or {}).get("id", "") or "")
        unique_id = chunk_id or raw_id or f"snapshot_{idx}"
        ids.append(f"{source}::{unique_id}")

    batch_size = 200
    for start in range(0, len(records), batch_size):
        end = start + batch_size
        col.add(
            documents=documents[start:end],
            metadatas=metadatas[start:end],
            ids=ids[start:end],
        )
        print(f"已写入 {min(end, len(records))}/{len(records)}")

    print(f"导入完成：{len(records)} 条 → {DB_DIR}/{COLLECTION_NAME}")


if __name__ == "__main__":
    main()
