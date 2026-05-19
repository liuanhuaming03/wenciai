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
    blueprint: dict | None = None,
    chapter_plan: list[dict] | None = None,
    fewshot_sources: list[str] | None = None,
    fewshot_examples: list[dict] | None = None,
) -> str:
    lines: list[str] = []
    lines.append(f"# 参考片段清单：{title}")
    lines.append("")
    lines.append(f"- 模型：`{model}`")
    if blueprint:
        lines.append(f"- 蓝图类型：{blueprint.get('genre', '')}")
        lines.append(f"- 情绪引擎：{blueprint.get('emotional_engine', '')}")
    if chapter_plan:
        lines.append(f"- 章节计划：{len(chapter_plan)}章")
    if outline_sources:
        lines.append("- 梗概检索命中：")
        for hit in outline_sources[:8]:
            if isinstance(hit, dict):
                src = str(hit.get("source", "") or "")
                score = float(hit.get("score", 0) or 0)
                lines.append(f"  - `{src}`  分数 `{score:.3f}`")
            else:
                lines.append(f"  - `{hit}`")
    if fewshot_sources:
        lines.append("- 导语 Few-Shot 来源：")
        for src in fewshot_sources:
            lines.append(f"  - `{src}`")
    if fewshot_examples:
        lines.append("- 导语 Few-Shot 摘录：")
        for item in fewshot_examples:
            src = str((item or {}).get("source", "") or "")
            excerpt = str((item or {}).get("excerpt", "") or "").strip()
            if not excerpt:
                continue
            lines.append(f"  - `{src}`")
            lines.append(f"    - {excerpt[:220].replace(chr(10), ' / ')}")
    lines.append("")

    for chapter_ref in chapter_refs:
        chapter_no = int(chapter_ref.get("chapter", 0) or 0)
        lines.append(f"## 第{chapter_no}章")
        lines.append("")
        lines.append(f"- 剧情：{chapter_ref.get('plot', '')}")
        lines.append(f"- 情绪：{chapter_ref.get('emotion', '')}")
        if chapter_ref.get("emotion_arc"):
            lines.append(f"- 情绪弧：{chapter_ref.get('emotion_arc', '')}")
        if chapter_ref.get("chapter_function") or chapter_ref.get("function"):
            lines.append(f"- 章节功能：{chapter_ref.get('chapter_function', '') or chapter_ref.get('function', '')}")
        if chapter_ref.get("beat_count"):
            lines.append(f"- 拍数：{chapter_ref.get('beat_count', '')}")
        if chapter_ref.get("hook"):
            lines.append(f"- 钩子：{chapter_ref.get('hook', '')}")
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
                beat = str(item.get("matched_chapter_beat", "") or "")
                semantic = str(item.get("semantic_tag", "") or item.get("style_tag", "") or "")
                role = str(item.get("content_role", "") or "")
                lines.append(f"{idx}. 来源：`{source}`")
                meta_parts = []
                if chunk_id:
                    meta_parts.append(f"标号 `{chunk_id}`")
                if semantic:
                    meta_parts.append(f"语义 `{semantic}`")
                if role:
                    meta_parts.append(f"角色 `{role}`")
                if beat:
                    meta_parts.append(f"拍点 `{beat}`")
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
    blueprint: dict | None = None,
    chapter_plan: list[dict] | None = None,
    fewshot_sources: list[str] | None = None,
    fewshot_examples: list[dict] | None = None,
) -> tuple[str, str]:
    ref_dir = out_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    json_path = ref_dir / f"{base_name}_{ts}_references.json"
    md_path = ref_dir / f"{base_name}_{ts}_references.md"
    fewshot_preview = []
    for index, item in enumerate(fewshot_examples or [], 1):
        item = item or {}
        excerpt = str(item.get("excerpt", "") or item.get("text", "") or "").strip()
        source = str(item.get("source", "") or "")
        prompt_block_text = str(item.get("prompt_block", "") or "").strip()
        if not prompt_block_text and excerpt:
            prompt_block_text = f"[示例{index} | 来源:{source} | 导语]\n{excerpt}"
        fewshot_preview.append(
            {
                "index": index,
                "source": source,
                "title": str(item.get("title", "") or ""),
                "chunk_id": str(item.get("chunk_id", "") or ""),
                "content_role": str(item.get("content_role", "") or "intro"),
                "excerpt": excerpt,
                "prompt_block": prompt_block_text,
            }
        )
    payload = {
        "title": title,
        "model": model,
        "blueprint": _copy_jsonable(blueprint or {}),
        "chapter_plan": _copy_jsonable(chapter_plan or []),
        "outline_sources": _copy_jsonable(outline_sources or []),
        "fewshot_sources": _copy_jsonable(fewshot_sources or []),
        "fewshot_examples": _copy_jsonable(fewshot_examples or []),
        "fewshot_preview": _copy_jsonable(fewshot_preview),
        "chapters": _copy_jsonable(chapter_refs or []),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(
        _format_reference_markdown(
            title,
            model,
            outline_sources or [],
            chapter_refs or [],
            blueprint or {},
            chapter_plan or [],
            fewshot_sources or [],
            fewshot_examples or [],
        ),
        encoding="utf-8",
    )
    return str(json_path), str(md_path)


def save_blueprint_bundle(
    title: str,
    base_name: str,
    ts: str,
    blueprint: dict,
    chapters: list[dict],
    *,
    blueprint_dir: Path,
) -> str:
    blueprint_dir.mkdir(parents=True, exist_ok=True)
    path = blueprint_dir / f"{base_name}_{ts}_blueprint.json"
    payload = {
        "title": title,
        "blueprint": _copy_jsonable(blueprint or {}),
        "chapters": _copy_jsonable(chapters or []),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


__all__ = ["save_blueprint_bundle", "save_ckpt", "save_reference_files"]
