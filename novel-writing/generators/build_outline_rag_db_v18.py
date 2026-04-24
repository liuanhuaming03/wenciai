#!/usr/bin/env python3
"""
梗概向量库构建器（v18）
输入：Splitter 梗概目录（top100_results）
输出：Splitter 梗概向量库（splitter_outlines）
"""
import os
import re
import sys
from pathlib import Path
import chromadb
from chromadb.utils import embedding_functions
from tqdm import tqdm

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUTLINE_DIR = ROOT / "outputs" / "outlines" / "modern_romantic_full_results"
DEFAULT_SPLITTER_RESULT_DIR = ROOT / "outputs" / "outlines" / "modern_romantic_full_splitter_results"
INPUT_DIR = Path(os.getenv("OUTLINE_DIR", str(DEFAULT_OUTLINE_DIR)))
SPLITTER_RESULT_DIR = Path(os.getenv("OUTLINE_SPLITTER_RESULT_DIR", str(DEFAULT_SPLITTER_RESULT_DIR)))
DB_DIR = Path(os.getenv("OUTLINE_DB_DIR", str(ROOT / "system/data/rag_db/modern_romantic_outlines")))
COLLECTION_NAME = "splitter_outlines"
RESET_COLLECTION = True
EMBED_MODEL = os.getenv("RAG_EMBED_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")


def _title_from_filename(name: str) -> str:
    base = os.path.splitext(name)[0]
    base = re.sub(r"^\d+[_-]?", "", base)
    return base.strip()


def _is_splitter_outline_file(path: Path) -> bool:
    name = path.name
    if path.suffix.lower() != ".txt":
        return False
    if name.endswith("_拆解结果.txt"):
        return False
    return True


def _extract_outline_metadata(outline_path: Path) -> dict[str, str | int]:
    splitter_result_path = SPLITTER_RESULT_DIR / f"{outline_path.stem}_拆解结果.txt"
    if not splitter_result_path.exists():
        return {
            "splitter_result_file": f"{outline_path.stem}_拆解结果.txt",
            "outline_chapter_count": 0,
            "chapter_source_type": "unknown",
        }

    text = splitter_result_path.read_text(encoding="utf-8", errors="ignore")
    outline_section = text.partition("【七、小说大纲】")[2]
    chapter_numbers = [
        int(match)
        for match in re.findall(r"(?m)^第(\d+)章[:：]?$", outline_section)
    ]
    chapter_count = len(chapter_numbers)

    chapter_source_type = "explicit"
    if "未识别到可靠原文章节" in text or "兜底章纲" in text:
        chapter_source_type = "fallback"
    elif chapter_count == 0:
        chapter_source_type = "unknown"

    return {
        "splitter_result_file": splitter_result_path.name,
        "outline_chapter_count": chapter_count,
        "chapter_source_type": chapter_source_type,
    }


def main():
    print("正在初始化梗概向量库...")
    client = chromadb.PersistentClient(path=str(DB_DIR))

    try:
        print(f"使用嵌入模型：{EMBED_MODEL}")
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBED_MODEL
        )
        _ = ef(["warmup"])
    except Exception as e:
        print(f"【错误】嵌入模型加载失败：{e}")
        sys.exit(1)

    if RESET_COLLECTION:
        try:
            client.delete_collection(name=COLLECTION_NAME)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=ef
    )

    files = [f for f in INPUT_DIR.iterdir() if f.is_file() and _is_splitter_outline_file(f)]
    files = sorted(files, key=lambda p: p.name)
    skipped = 0
    documents, metadatas, ids = [], [], []
    for i, f in enumerate(tqdm(files, desc="读取梗概", unit="本")):
        text = f.read_text(encoding="utf-8", errors="ignore").strip()
        if not text:
            skipped += 1
            continue
        title = _title_from_filename(f.name)
        outline_meta = _extract_outline_metadata(f)
        documents.append(text)
        metadatas.append({
            "source": f.name,
            "title": title,
            "outline_type": "splitter",
            **outline_meta,
        })
        ids.append(f"outline_{i}")

    if documents:
        print(f"共提取 {len(documents)} 条 Splitter 梗概，入库中...")
        collection.add(documents=documents, metadatas=metadatas, ids=ids)
    if skipped:
        print(f"跳过空梗概 {skipped} 条")
    print("梗概向量库构建完成！")


if __name__ == "__main__":
    main()
