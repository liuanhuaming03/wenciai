"""Few-shot example helpers."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Callable

from .source_utils import normalize_source_name


def extract_fewshot_excerpt(raw_text: str, max_chars: int) -> str:
    lines = [line.strip() for line in str(raw_text or "").replace("\r", "\n").split("\n") if line.strip()]
    picked: list[str] = []
    total = 0
    for line in lines:
        if re.match(r"^第[\d一二三四五六七八九十百零]+章", line):
            if picked:
                break
            continue
        if len(line) <= 24 and "，" not in line and "。" not in line and not picked:
            continue
        picked.append(line)
        total += len(line)
        if total >= max_chars:
            break
    text = "\n".join(picked).strip()
    text = re.sub(r"\n{2,}", "\n", text)
    return text[:max_chars].strip()


def build_intro_chunk_index(get_rag_collection: Callable[[], object]):
    @lru_cache(maxsize=1)
    def _load() -> dict[str, dict]:
        col = get_rag_collection()
        if not col:
            return {}
        try:
            result = col.get(include=["documents", "metadatas"])
        except Exception:
            return {}
        docs = result.get("documents", []) or []
        metas = result.get("metadatas", []) or []
        intro_index: dict[str, dict] = {}
        for doc, meta in zip(docs, metas):
            meta = meta or {}
            if str(meta.get("record_type", "") or "") != "body_chunk":
                continue
            if str(meta.get("content_role", "") or "") != "intro":
                continue
            source = normalize_source_name(str(meta.get("source", "") or ""))
            if not source or source in intro_index:
                continue
            intro_index[source] = {
                "source": str(meta.get("source", "") or ""),
                "title": str(meta.get("title", "") or ""),
                "chunk_id": str(meta.get("chunk_id", "") or ""),
                "text": str(doc or ""),
            }
        return intro_index

    return _load


def build_bestseller_fewshot_examples(
    source_hits: list,
    *,
    get_intro_chunk_index: Callable[[], dict[str, dict]],
    max_sources: int,
    max_chars: int,
    per_example_chars: int,
) -> tuple[str, list[dict]]:
    examples: list[str] = []
    used_examples: list[dict] = []
    intro_index = get_intro_chunk_index()
    used_sources: set[str] = set()
    for item in source_hits or []:
        src = item.get("source") if isinstance(item, dict) else item
        normalized = normalize_source_name(str(src or ""))
        intro_item = intro_index.get(normalized)
        if not intro_item or normalized in used_sources:
            continue
        excerpt = extract_fewshot_excerpt(intro_item.get("text", ""), per_example_chars)
        if not excerpt:
            continue
        used_sources.add(normalized)
        source_label = str(intro_item.get("source", "") or normalized)
        used_examples.append(
            {
                "source": intro_item.get("source", ""),
                "title": intro_item.get("title", ""),
                "chunk_id": intro_item.get("chunk_id", ""),
                "content_role": "intro",
                "excerpt": excerpt,
                "prompt_block": f"[示例{len(examples)+1} | 来源:{source_label} | 导语]\n{excerpt}",
            }
        )
        examples.append(f"[示例{len(examples)+1} | 来源:{source_label} | 导语]\n{excerpt}")
        if len(examples) >= max_sources:
            break
    text = "\n\n".join(examples).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rstrip("，,。.!！?？") + "。"
    return text, used_examples


def build_rag_fewshot_examples_from_trace(
    trace: dict,
    *,
    max_items: int,
    max_chars: int,
    per_example_chars: int,
) -> tuple[str, list[dict]]:
    """Turn retrieved chapter snippets into few-shot blocks for the current write."""
    group_items = (trace or {}).get("group_items", {}) or {}
    if not isinstance(group_items, dict):
        return "", []

    label_order = [
        "对话参考片段",
        "动作描写参考片段",
        "情绪参考片段",
        "冲突/反击参考片段",
        "叙事推进参考片段",
        "章尾钩子参考片段",
    ]
    examples: list[str] = []
    used_examples: list[dict] = []
    seen: set[str] = set()

    for label in label_order:
        items = group_items.get(label, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_text = str(item.get("text", "") or "").strip()
            excerpt = extract_fewshot_excerpt(raw_text, per_example_chars)
            if not excerpt:
                continue
            signature = str(item.get("chunk_id", "") or "") or re.sub(r"\s+", "", excerpt)[:80]
            if signature in seen:
                continue
            seen.add(signature)
            source_label = str(item.get("source", "") or "unknown")
            prompt_block = f"[示例{len(examples)+1} | {label} | 来源:{source_label}]\n{excerpt}"
            used_examples.append({
                "source": item.get("source", ""),
                "title": item.get("title", ""),
                "chunk_id": item.get("chunk_id", ""),
                "label": label,
                "excerpt": excerpt,
                "prompt_block": prompt_block,
            })
            examples.append(prompt_block)
            if len(examples) >= max_items:
                text = "\n\n".join(examples).strip()
                return text[:max_chars].rstrip("，,。.!！?？") + ("。" if len(text) > max_chars else ""), used_examples

    text = "\n\n".join(examples).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rstrip("，,。.!！?？") + "。"
    return text, used_examples


__all__ = [
    "build_bestseller_fewshot_examples",
    "build_intro_chunk_index",
    "build_rag_fewshot_examples_from_trace",
]
