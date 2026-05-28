"""Output artifact writer helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path

from generators.core.json_utils import copy_jsonable as _copy_jsonable


def save_ckpt(title: str, chapters: list[str], *, out_dir: Path) -> str:
    checkpoint_dir = out_dir / "checkpoint"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    base = re.sub(r'[\\/:" *?<>|]', "_", title).strip("_") or "novel"
    sep = "\n\n" + "─" * 20 + "\n\n"
    blocks = [f"第{i+1}章\n\n{chapters[i]}" for i in range(len(chapters))]
    path = checkpoint_dir / f"{base}_checkpoint.txt"
    path.write_text(f"{title}\n\n" + sep.join(blocks), encoding="utf-8")
    return str(path)


def _format_reference_markdown(
    title: str,
    model: str,
    outline_sources: list,
    chapter_refs: list[dict],
    chapter_inputs: list[dict] | None = None,
    fewshot_sources: list[str] | None = None,
    fewshot_examples: list[dict] | None = None,
) -> str:
    lines: list[str] = []
    lines.append(f"# 参考片段清单：{title}")
    lines.append("")
    lines.append(f"- 模型：`{model}`")
    if chapter_inputs:
        lines.append(f"- 章节输入字段：{len(chapter_inputs)}章")
    if outline_sources:
        lines.append("- 梗概检索命中：")
        for hit in outline_sources[:8]:
            if isinstance(hit, dict):
                src = str(hit.get("source", "") or "")
                score = float(hit.get("score", 0) or 0)
                lines.append(f"  - `{src}`  分数 `{score:.3f}`")
            else:
                lines.append(f"  - `{hit}`")
    if fewshot_examples:
        lines.append("- Few-Shot 示例：")
        for item in fewshot_examples[:6]:
            if isinstance(item, dict):
                source = str(item.get("source", "") or item.get("title", "") or "")
                chunk_id = str(item.get("chunk_id", "") or "")
                lines.append(f"  - `{source}`" + (f" / `{chunk_id}`" if chunk_id else ""))
    elif fewshot_sources:
        lines.append("- Few-Shot 来源：")
        for source in fewshot_sources[:6]:
            lines.append(f"  - `{source}`")
    lines.append("")

    for chapter_ref in chapter_refs:
        chapter_no = int(chapter_ref.get("chapter", 0) or 0)
        lines.append(f"## 第{chapter_no}章")
        lines.append("")
        if chapter_ref.get("stage"):
            lines.append(f"- 阶段：{chapter_ref.get('stage', '')}")
        if chapter_ref.get("stage_label"):
            lines.append(f"- 阶段说明：{chapter_ref.get('stage_label', '')}")
        lines.append(f"- 剧情：{chapter_ref.get('plot', '')}")
        article_emotion = chapter_ref.get("article_emotion") or []
        if article_emotion:
            if isinstance(article_emotion, list):
                lines.append(f"- 文章情绪：{'、'.join(str(item) for item in article_emotion if str(item).strip())}")
            else:
                lines.append(f"- 文章情绪：{article_emotion}")
        reader_emotion = chapter_ref.get("reader_emotion") or []
        if reader_emotion:
            if isinstance(reader_emotion, list):
                lines.append(f"- 读者情绪：{'、'.join(str(item) for item in reader_emotion if str(item).strip())}")
            else:
                lines.append(f"- 读者情绪：{reader_emotion}")
        if chapter_ref.get("pacing"):
            lines.append(f"- 本章节奏：{chapter_ref.get('pacing', '')}")
        source_progress = chapter_ref.get("source_progress_context") or {}
        if isinstance(source_progress, dict) and source_progress:
            anchors = [
                str(item).strip()
                for item in (source_progress.get("anchors") or [])
                if str(item).strip()
            ]
            brief = " / ".join(anchors[:3])
            lines.append(f"- 原文进度：原文章节 {source_progress.get('source_chapter_range', '')}")
            if brief:
                lines.append(f"- 原文锚点：{brief}")
        quality_issues = chapter_ref.get("quality_issues") or []
        if quality_issues:
            lines.append("- 文本质检问题：")
            for item in quality_issues[:5]:
                if isinstance(item, dict):
                    lines.append(f"  - `{item.get('kind', '')}`：{item.get('sample', '')}")
        per_source = chapter_ref.get("per_source") or {}
        if per_source:
            top_sources = sorted(per_source.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
            lines.append("- 章节来源分布：")
            for src, cnt in top_sources:
                lines.append(f"  - `{src}` × {cnt}")
        rag_fewshot_sources = chapter_ref.get("fewshot_sources") or []
        if rag_fewshot_sources:
            lines.append("- 本章 RAG Few-Shot：")
            for item in rag_fewshot_sources[:6]:
                if isinstance(item, dict):
                    source = str(item.get("source", "") or "")
                    label = str(item.get("label", "") or "")
                    chunk_id = str(item.get("chunk_id", "") or "")
                    lines.append(f"  - `{label}` / `{source}`" + (f" / `{chunk_id}`" if chunk_id else ""))
        lines.append("")

        group_items = chapter_ref.get("group_items") or {}
        query_labels = chapter_ref.get("query_labels") or []
        for label in query_labels:
            items = group_items.get(label) or []
            if not items:
                continue
            lines.append(f"### {label}")
            lines.append("")
            for idx, item in enumerate(items[:6], 1):
                text = str(item.get("text", "") or "").strip()
                source = str(item.get("source", "") or "")
                chunk_id = str(item.get("chunk_id", "") or "")
                route = str(item.get("snippet_route", "") or "")
                stage = str(item.get("stage_label", "") or "")
                role = str(item.get("content_role", "") or "")
                lines.append(f"{idx}. 来源：`{source}`")
                meta_parts = []
                if chunk_id:
                    meta_parts.append(f"标号 `{chunk_id}`")
                if route:
                    meta_parts.append(f"路由 `{route}`")
                if stage:
                    meta_parts.append(f"阶段 `{stage}`")
                if role:
                    meta_parts.append(f"角色 `{role}`")
                if meta_parts:
                    lines.append(f"   - {'；'.join(meta_parts)}")
                if text:
                    lines.append(f"   - 片段：{text}")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def save_reference_files(
    title: str,
    model: str,
    base_name: str,
    ts: str,
    outline_sources: list,
    chapter_refs: list[dict],
    *,
    out_dir: Path,
    chapter_inputs: list[dict] | None = None,
    fewshot_sources: list[str] | None = None,
    fewshot_examples: list[dict] | None = None,
) -> tuple[str, str]:
    ref_dir = out_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    json_path = ref_dir / f"{base_name}_{ts}_references.json"
    md_path = ref_dir / f"{base_name}_{ts}_references.md"
    payload = {
        "title": title,
        "model": model,
        "chapter_inputs": _copy_jsonable(chapter_inputs or []),
        "outline_sources": _copy_jsonable(outline_sources or []),
        "fewshot_sources": _copy_jsonable(fewshot_sources or []),
        "fewshot_examples": _copy_jsonable(fewshot_examples or []),
        "chapters": _copy_jsonable(chapter_refs or []),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(
        _format_reference_markdown(
            title,
            model,
            outline_sources or [],
            chapter_refs or [],
            chapter_inputs or [],
            fewshot_sources or [],
            fewshot_examples or [],
        ),
        encoding="utf-8",
    )
    return str(json_path), str(md_path)

__all__ = ["save_ckpt", "save_reference_files"]
