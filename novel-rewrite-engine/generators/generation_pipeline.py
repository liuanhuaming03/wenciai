"""Public orchestration entry points for the third-stage novel writer.

This module owns the end-to-end generation flow:
outline parse -> source recall -> per-chapter scene card -> RAG -> writing ->
format postprocess -> continuity summary -> persistence.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from typing import Callable

from generators import runtime_adapter as runtime
from generators.io.generation_trace import GenerationTraceRecorder, safe_base_name
from generators.planning.source_progress import build_source_progress_contexts, split_source_chapters
from generators.writing.postprocess import fallback_summary_from_text
from generators.writing.story_memory import (
    build_chapter_contract,
    compact_recent_handoff,
    empty_story_memory,
    memory_path_for_run,
    merge_story_memory,
    save_story_memory,
)

__all__ = ["generate_novel", "regenerate_chapter"]


def _emit_progress(progress_callback: Callable[[dict], None] | None, payload: dict) -> None:
    if progress_callback:
        progress_callback(payload)


def _count_delta(before: str, after: str) -> dict:
    before_count = runtime.count_chars(before)
    after_count = runtime.count_chars(after)
    return {
        "before_chars": before_count,
        "after_chars": after_count,
        "delta_chars": after_count - before_count,
        "delta_ratio": round(abs(after_count - before_count) / max(before_count, 1), 4),
    }


def _looks_incomplete_text(text: str) -> bool:
    tail = str(text or "").rstrip()
    if not tail:
        return True
    if tail.endswith(("；", ";", "，", ",", "、", "：", ":", "——")):
        return True
    balanced_tail = tail
    if tail.endswith(("”", "’", "」", "』", "】")):
        tail = tail[:-1].rstrip()
    if not tail.endswith(("。", "！", "？", "!", "?")):
        return True
    for left, right in (("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("【", "】")):
        if balanced_tail.count(left) != balanced_tail.count(right):
            return True
    return False


def _chapter_retry_times() -> int:
    try:
        return max(1, int(runtime.c("generation_defaults.chapter_retry_times", 2) or 2))
    except Exception:
        return 2


def _raise_if_chapter_too_short(*, chapter_no: int, actual_chars: int, chapter_min: int) -> None:
    if actual_chars < chapter_min:
        raise RuntimeError(f"第{chapter_no}章正文仅{actual_chars}字，低于最小要求{chapter_min}字")


def _normalize_plan_item(ch: dict) -> dict:
    return {
        "chapter": ch.get("chapter", 0),
        "stage": ch.get("stage", ""),
        "stage_label": ch.get("stage_label", ""),
        "plot": ch.get("plot", ""),
        "article_emotion": ch.get("article_emotion", []),
        "reader_emotion": ch.get("reader_emotion", []),
        "pacing": ch.get("pacing", ""),
    }


def _normalize_intro_text(text: str) -> str:
    intro = str(text or "").strip()
    if not intro:
        return ""
    intro = re.sub(r"^\s*[#*]*\s*导语\s*[:：]?\s*", "", intro).strip()
    return intro


def _prepend_intro_to_first_chapter(chapters: list[str], intro_text: str) -> list[str]:
    intro = _normalize_intro_text(intro_text)
    if not intro or not chapters:
        return chapters
    first = str(chapters[0] or "").strip()
    if not first:
        chapters[0] = intro
        return chapters
    if first.startswith(intro):
        return chapters
    chapters[0] = f"{intro}\n\n{first}"
    return chapters


def _trim_chapters_for_reserved_chars(chapters: list[str], reserved_chars: int, total_max: int) -> list[str]:
    """Trim chapter text to leave room for non-chapter blocks such as intro."""
    res = list(chapters)
    for i in range(len(res) - 2, -1, -1):
        over = sum(runtime.count_chars(t) for t in res) + reserved_chars - total_max
        if over <= 0:
            break
        cc = runtime.count_chars(res[i])
        res[i] = runtime.hard_trim(res[i], max(cc - min(over, int(cc * 0.35)), 500))
    return res


def _intro_generation_enabled() -> bool:
    raw = os.getenv("NOVEL_INTRO_ENABLED", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _generate_intro_after_full_text(novel_text: str) -> dict:
    if not _intro_generation_enabled():
        return {"intro_text": "", "disabled": True}
    try:
        from novel_introduction.generate_intro import generate_novel_intro_with_trace
    except Exception as exc:
        print(f"  【导语】跳过（导语模块不可用: {exc}）")
        return {"intro_text": "", "error": f"导语模块不可用: {exc}"}

    print("  【导语】根据完整正文生成...", end=" ", flush=True)
    try:
        payload = generate_novel_intro_with_trace(novel_text, force_rebuild_corpus=False)
        intro = _normalize_intro_text(payload.get("intro_text", ""))
        payload["intro_text"] = intro
        if intro:
            print(f"完成（{runtime.count_chars(intro)}字）")
        else:
            print("跳过（空结果）")
        return payload
    except Exception as exc:
        print(f"跳过（{exc}）")
        return {"intro_text": "", "error": str(exc)}


def _first_source_chapter_text(source_text: str) -> str:
    raw_text = str(source_text or "").strip()
    chapters = split_source_chapters(raw_text)
    if not chapters:
        return raw_text
    first = chapters[0]
    title = str(first.get("title", "") or "").strip()
    body = str(first.get("content", "") or "").strip()
    return "\n\n".join(part for part in [title, body] if part).strip()


def _source_reference_context_count(source_text: str, target_chapter_count: int) -> int:
    chapters = split_source_chapters(str(source_text or ""))
    if len(chapters) <= 1:
        return 1
    configured_chapters = int(getattr(runtime, "N_CH", 10) or 10)
    return max(1, min(len(chapters), configured_chapters, max(int(target_chapter_count or 1), configured_chapters)))


def _generate_single_chapter(
    *,
    title: str,
    outline: str,
    plan: list[dict],
    index: int,
    prev_summary: dict,
    model: str,
    outline_sources: list,
    fewshot_examples: str,
    fewshot_items: list[dict] | None,
    extra_requirement: str,
    humanized: bool,
    completed_texts: list[str],
    story_memory: dict | None = None,
    memory_path: str | None = None,
    progress_callback: Callable[[dict], None] | None = None,
    trace_recorder: GenerationTraceRecorder | None = None,
) -> dict:
    ch = plan[index]
    num = int(ch["chapter"])
    done_chars = sum(runtime.count_chars(text) for text in completed_texts)
    budget = runtime.calc_budget(index, done_chars, len(plan) - index)

    _emit_progress(
        progress_callback,
        {
            "event": "chapter_started",
            "chapter": num,
            "plot": ch.get("plot", ""),
            "stage": ch.get("stage", ""),
            "stage_label": ch.get("stage_label", ""),
            "article_emotion": ch.get("article_emotion", []),
            "reader_emotion": ch.get("reader_emotion", []),
            "pacing": ch.get("pacing", ""),
            "budget": budget,
        },
    )
    if trace_recorder:
        trace_recorder.update_chapter(
            num,
            status="generating",
            plan_item=_normalize_plan_item(ch),
            budget=budget,
            previous_summary=prev_summary,
            completed_prefix_chars=done_chars,
        )
        trace_recorder.add_stage(
            "chapter_started",
            label="章节开始",
            chapter=num,
            inputs={
                "current_chapter": _normalize_plan_item(ch),
                "previous_summary": prev_summary,
                "completed_prefix_chars": done_chars,
            },
            outputs={"budget": budget},
        )

    chapter_contract = build_chapter_contract(
        story_memory=story_memory or {},
        previous_summary=prev_summary,
        chapter=ch,
        paywall_chapter=runtime.paywall_chapter(),
        paywall_next_chapter=int(runtime.c("commercial_structure.paywall_next_chapter", runtime.paywall_chapter() + 1) or (runtime.paywall_chapter() + 1)),
    )
    recent_handoff = compact_recent_handoff(prev_summary)
    if trace_recorder:
        trace_recorder.update_chapter(
            num,
            story_memory_before=story_memory or {},
            chapter_contract=chapter_contract,
            recent_handoff=recent_handoff,
        )
        trace_recorder.add_stage(
            "story_memory_contract",
            label="章节记忆合约",
            chapter=num,
            inputs={
                "story_memory_before": story_memory or {},
                "previous_summary": prev_summary,
                "current_chapter": _normalize_plan_item(ch),
            },
            outputs={
                "chapter_contract": chapter_contract,
                "recent_handoff": recent_handoff,
            },
            metadata={"memory_path": memory_path or ""},
        )

    print(f"【第{num}章】{ch['plot'][:28]}")
    print("  场景卡...", end=" ", flush=True)
    _emit_progress(
        progress_callback,
        {
            "event": "chapter_stage",
            "chapter": num,
            "stage": "scene_card",
            "message": f"第 {num} 章：正在生成场景卡",
        },
    )
    scene_started = time.perf_counter()
    scene_trace: dict = {}
    try:
        sc = runtime.build_scene_card(
            outline,
            ch,
            prev_summary,
            model,
            extra_requirement=extra_requirement,
            humanized=humanized,
            source_progress_context=ch.get("source_progress_context") if isinstance(ch, dict) else None,
            fewshot_examples="",
            target_words=budget,
            trace_callback=lambda data: scene_trace.update(data or {}),
        )
        print("完成")
        if trace_recorder:
            quality = (sc or {}).get("_scene_card_quality", {}) if isinstance(sc, dict) else {}
            trace_recorder.update_chapter(num, scene_card=sc, scene_card_quality=quality)
            trace_recorder.add_stage(
                "scene_card",
                label="场景卡",
                chapter=num,
                status="completed",
                started_at=scene_started,
                inputs={
                    "outline": outline,
                    "current_chapter": _normalize_plan_item(ch),
                    "previous_summary": prev_summary,
                    "source_progress_context": ch.get("source_progress_context") if isinstance(ch, dict) else None,
                    "system_prompt": scene_trace.get("system_prompt", ""),
                    "user_prompt": scene_trace.get("user_prompt", ""),
                },
                outputs={
                    "scene_card": sc,
                    "raw_response": scene_trace.get("raw_response", ""),
                    "parsed": scene_trace.get("parsed", {}),
                    "quality": quality,
                },
                metadata={
                    "mode": scene_trace.get("mode", "llm"),
                    "json_repair_triggered": bool(scene_trace.get("json_repair_triggered")),
                    "field_repair_triggered": bool(scene_trace.get("field_repair_triggered")),
                },
            )
    except Exception as exc:
        sc = runtime.build_fallback_scene_card(ch)
        print(f"兜底({exc})")
        if trace_recorder:
            trace_recorder.update_chapter(num, scene_card=sc, scene_card_quality=(sc or {}).get("_scene_card_quality", {}))
            trace_recorder.add_stage(
                "scene_card",
                label="场景卡",
                chapter=num,
                status="fallback",
                started_at=scene_started,
                inputs={
                    "outline": outline,
                    "current_chapter": _normalize_plan_item(ch),
                    "previous_summary": prev_summary,
                    "source_progress_context": ch.get("source_progress_context") if isinstance(ch, dict) else None,
                },
                outputs={"scene_card": sc},
                error=str(exc),
                metadata={"mode": "fallback_scene_card"},
            )

    reference_sent = False

    def on_reference_ready(payload: dict) -> None:
        nonlocal reference_sent
        rag_payload = (payload or {}).get("rag_payload") or {}
        reference = runtime.chapter_reference_payload(ch, sc, rag_payload)
        if trace_recorder:
            trace_recorder.update_chapter(
                num,
                reference=reference,
                rag_context=str((payload or {}).get("rag_context") or ""),
                final_context=str(rag_payload.get("final_context", "") or rag_payload.get("rag_context", "") or ""),
                system_prompt=str(rag_payload.get("system_prompt", "") or rag_payload.get("sys_prompt", "") or ""),
                user_prompt=str(rag_payload.get("user_prompt", "") or ""),
            )
            trace_recorder.add_stage(
                "rag_retrieval",
                label="RAG 检索",
                chapter=num,
                inputs={
                    "outline": outline,
                    "current_chapter": _normalize_plan_item(ch),
                    "scene_card": sc,
                    "previous_summary": prev_summary,
                    "outline_sources": outline_sources,
                },
                outputs={
                    "query_labels": rag_payload.get("query_labels", []),
                    "groups": rag_payload.get("groups", {}),
                    "group_items": rag_payload.get("group_items", {}),
                    "diagnostics": rag_payload.get("diagnostics", {}),
                    "per_source": rag_payload.get("per_source", {}),
                    "outline_source_recall": rag_payload.get("outline_source_recall", {}),
                    "field_roles": rag_payload.get("field_roles", {}),
                    "final_context": rag_payload.get("final_context", "") or rag_payload.get("rag_context", ""),
                    "fewshot_examples": rag_payload.get("fewshot_examples", "") or fewshot_examples or "",
                },
            )
            trace_recorder.add_stage(
                "writing_prompt",
                label="写作提示词",
                chapter=num,
                inputs={
                    "system_prompt": rag_payload.get("system_prompt", "") or rag_payload.get("sys_prompt", ""),
                    "user_prompt": rag_payload.get("user_prompt", ""),
                    "budget": budget,
                    "previous_summary": prev_summary,
                    "final_context": rag_payload.get("final_context", "") or rag_payload.get("rag_context", ""),
                    "fewshot_examples": rag_payload.get("fewshot_examples", ""),
                    "fewshot_sources": rag_payload.get("fewshot_sources", []),
                },
                outputs={"prompt_ready": True},
            )
        _emit_progress(
            progress_callback,
            {
                "event": "chapter_reference_ready",
                "chapter": num,
                "scene_card": sc,
                "reference": reference,
                "rag_context": str((payload or {}).get("rag_context") or ""),
            },
        )
        reference_sent = True

    print(f"  写作({budget}字)...", end=" ", flush=True)
    _emit_progress(
        progress_callback,
        {
            "event": "chapter_stage",
            "chapter": num,
            "stage": "writing",
            "message": f"第 {num} 章：正在检索参考并生成正文",
        },
    )
    writing_started = time.perf_counter()
    try:
        raw = runtime.generate_chapter(
            outline,
            ch,
            sc,
            prev_summary,
            budget,
            model,
            outline_sources=outline_sources,
            is_ch4=(num == runtime.paywall_chapter()),
            extra_requirement=extra_requirement,
            humanized=humanized,
            fewshot_examples=fewshot_examples,
            chapter_contract=chapter_contract,
            recent_handoff=recent_handoff,
            reference_callback=on_reference_ready,
        )
        rag_payload = runtime.last_rag_trace()
        reference = runtime.chapter_reference_payload(ch, sc, rag_payload)
        raw_chars = runtime.count_chars(raw)
        chapter_min = int(runtime.c("word_count.chapter_min", 800) or 800)
        chapter_max = int(runtime.c("word_count.chapter_max", 1200) or 1200)
        incomplete_output = _looks_incomplete_text(raw)
        if trace_recorder:
            trace_recorder.add_stage(
                "writing_raw_output",
                label="写作原始输出",
                chapter=num,
                status="completed",
                started_at=writing_started,
                outputs=raw,
                metadata={
                    "chars": raw_chars,
                    "actual_chars": raw_chars,
                    "chapter_min": chapter_min,
                    "chapter_max": chapter_max,
                    "word_count_status": (
                        "under_limit" if raw_chars < chapter_min else
                        "over_limit" if raw_chars > chapter_max else
                        "ok"
                    ),
                    "output_complete": not incomplete_output,
                    "output_status": "incomplete_or_truncated" if incomplete_output else "complete",
                },
            )
    except Exception as exc:
        print(f"\n  【错误】{exc}")
        reference = runtime.chapter_reference_payload(ch, sc, {})
        error_message = f"第{num}章正文生成失败: {exc}"
        _emit_progress(
            progress_callback,
            {
                "event": "chapter_stage",
                "chapter": num,
                "stage": "writing_failed",
                "message": error_message,
            },
        )
        if trace_recorder:
            trace_recorder.add_stage(
                "writing_raw_output",
                label="写作原始输出",
                chapter=num,
                status="error",
                started_at=writing_started,
                outputs="",
                error=str(exc),
                metadata={"chars": 0},
            )
            trace_recorder.update_chapter(
                num,
                status="error",
                reference=reference,
            )
        raise RuntimeError(error_message) from exc

    if not reference_sent:
        _emit_progress(
            progress_callback,
            {
                "event": "chapter_reference_ready",
                "chapter": num,
                "scene_card": sc,
                "reference": reference,
                "rag_context": "",
            },
        )

    before_postprocess = raw
    raw = runtime.postprocess_chapter_text(raw)
    if trace_recorder:
        trace_recorder.add_stage(
            "format_postprocess",
            label="格式处理",
            chapter=num,
            inputs=before_postprocess,
            outputs=raw,
            metadata=_count_delta(before_postprocess, raw),
        )

    reference["model_answer"] = raw
    if trace_recorder:
        trace_recorder.update_chapter(
            num,
            status="generated",
            final_text=raw,
            reference=reference,
        )
        trace_recorder.add_stage(
            "chapter_final_text",
            label="章节最终正文",
            chapter=num,
            inputs={"text_before_final_save": raw},
            outputs=raw,
            metadata={"chars": runtime.count_chars(raw)},
        )

    cc = runtime.count_chars(raw)
    cumulative = done_chars + cc
    chapter_min = int(runtime.c("word_count.chapter_min", 800) or 800)
    chapter_max = int(runtime.c("word_count.chapter_max", 1200) or 1200)
    if cc > chapter_max:
        status_note = "，超字未裁剪"
    elif cc < chapter_min:
        status_note = "，低于目标未补写"
    else:
        status_note = ""
    print(f"→ {cc}字（累计{cumulative}字{status_note}）")
    _raise_if_chapter_too_short(chapter_no=num, actual_chars=cc, chapter_min=chapter_min)

    print("  摘要...", end=" ", flush=True)
    _emit_progress(
        progress_callback,
        {
            "event": "chapter_stage",
            "chapter": num,
            "stage": "summary",
            "message": f"第 {num} 章：正在生成章节摘要",
        },
    )
    next_summary = {}
    summary_trace: dict = {}
    summary_started = time.perf_counter()
    try:
        next_summary = runtime.gen_summary(
            raw,
            model,
            outline=outline,
            chapter=ch,
            trace_callback=lambda data: summary_trace.update(data or {}),
        )
        print(f"✓  交接={str(next_summary.get('ending_style') or next_summary.get('who_won') or '')[:20]}")
        if trace_recorder:
            trace_recorder.add_stage(
                "chapter_summary",
                label="章节总结",
                chapter=num,
                status="completed",
                started_at=summary_started,
                inputs={
                    "text": raw,
                    "outline": outline,
                    "chapter": ch,
                    "system_prompt": summary_trace.get("system_prompt", ""),
                    "user_prompt": summary_trace.get("user_prompt", ""),
                },
                outputs={
                    "raw_response": summary_trace.get("raw_response", ""),
                    "summary": next_summary,
                },
            )
    except Exception as exc:
        next_summary = fallback_summary_from_text(raw)
        print(f"降级({exc})")
        if trace_recorder:
            trace_recorder.add_stage(
                "chapter_summary",
                label="章节总结",
                chapter=num,
                status="fallback",
                started_at=summary_started,
                inputs={
                    "text": raw,
                    "outline": outline,
                    "chapter": ch,
                    "system_prompt": summary_trace.get("system_prompt", ""),
                    "user_prompt": summary_trace.get("user_prompt", ""),
                },
                outputs={"summary": next_summary},
                error=str(exc),
            )

    updated_story_memory = story_memory or {}
    memory_merge_report = {}
    try:
        updated_story_memory, memory_merge_report = merge_story_memory(
            story_memory=story_memory or {},
            chapter_summary=next_summary,
            chapter=ch,
            scene_card=sc,
            paywall_chapter=runtime.paywall_chapter(),
            paywall_next_chapter=int(runtime.c("commercial_structure.paywall_next_chapter", runtime.paywall_chapter() + 1) or (runtime.paywall_chapter() + 1)),
        )
        if memory_path:
            save_story_memory(memory_path, updated_story_memory)
        if trace_recorder:
            trace_recorder.update_chapter(
                num,
                story_memory_after=updated_story_memory,
                memory_merge_report=memory_merge_report,
                story_memory_path=memory_path or "",
            )
            trace_recorder.add_stage(
                "story_memory_merge",
                label="全书记忆合并",
                chapter=num,
                inputs={
                    "story_memory_before": story_memory or {},
                    "chapter_summary": next_summary,
                    "scene_card": sc,
                },
                outputs={
                    "story_memory_after": updated_story_memory,
                    "merge_report": memory_merge_report,
                },
                metadata={"memory_path": memory_path or ""},
            )
    except Exception as exc:
        if trace_recorder:
            trace_recorder.add_stage(
                "story_memory_merge",
                label="全书记忆合并",
                chapter=num,
                status="fallback",
                inputs={
                    "story_memory_before": story_memory or {},
                    "chapter_summary": next_summary,
                },
                outputs={"story_memory_after": updated_story_memory},
                error=str(exc),
                metadata={"memory_path": memory_path or ""},
            )

    checkpoint_path = runtime.save_ckpt(title, completed_texts + [raw])
    print(f"  断点: {checkpoint_path}")
    if trace_recorder:
        trace_recorder.add_stage(
            "checkpoint_saved",
            label="断点保存",
            chapter=num,
            outputs={"checkpoint_path": checkpoint_path},
        )

    payload = {
        "chapter": num,
        "stage": ch.get("stage", ""),
        "stage_label": ch.get("stage_label", ""),
        "plot": ch.get("plot", ""),
        "article_emotion": ch.get("article_emotion", []),
        "reader_emotion": ch.get("reader_emotion", []),
        "pacing": ch.get("pacing", ""),
        "text": raw,
        "word_count": cc,
        "checkpoint_path": checkpoint_path,
        "summary": next_summary,
        "story_memory": updated_story_memory,
        "chapter_contract": chapter_contract,
        "recent_handoff": recent_handoff,
        "memory_merge_report": memory_merge_report,
        "scene_card": sc,
        "reference": reference,
    }
    _emit_progress(progress_callback, {"event": "chapter_completed", **payload})
    if trace_recorder:
        trace_recorder.update_chapter(
            num,
            status="completed",
            word_count=cc,
            checkpoint_path=checkpoint_path,
            summary_for_next_chapter=next_summary,
        )
    return payload


def generate_novel(
    outline: str,
    title: str,
    model: str,
    input_filename: str | None = None,
    progress_callback: Callable[[dict], None] | None = None,
    extra_requirement: str = "",
    humanized: bool = False,
    enable_polish: bool = True,
    intro_text: str = "",
    source_text: str = "",
    max_chapters: int | None = None,
) -> str:
    w_min, w_max = runtime.target_word_range()
    configured_chapters = int(getattr(runtime, "N_CH", 10) or 10)
    target_chapter_count = max(1, int(max_chapters or configured_chapters))
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = input_filename or safe_base_name(title)
    output_root = runtime.result_dir().parent
    trace_recorder = GenerationTraceRecorder(
        title=title,
        model=model,
        base_name=base,
        ts=ts,
        out_dir=output_root,
        config_path=str(runtime.config_path()),
        input_payload={
            "outline": outline,
            "title": title,
            "model": model,
            "input_filename": input_filename,
            "extra_requirement": extra_requirement,
            "humanized": humanized,
            "enable_polish": enable_polish,
            "intro_text": intro_text,
            "source_text": source_text,
            "max_chapters": max_chapters,
        },
    )
    print(f"\n{'='*55}")
    print(f"【小说】{title}")
    print(f"【模型】{model}  【目标】{w_min}~{w_max}字")
    if humanized:
        print("【生活气】开启")
    if extra_requirement.strip():
        print(f"【额外要求】{extra_requirement[:80]}")
    print(f"【配置】{runtime.config_path()}")
    print(f"{'='*55}\n")
    _emit_progress(progress_callback, {"event": "started", "title": title})
    trace_recorder.add_stage(
        "run_input",
        label="运行输入",
        inputs=trace_recorder.payload.get("run", {}).get("input", {}),
        outputs={"trace_path": str(trace_recorder.path)},
    )

    print("【1/3】梗概解析与相似文源...")
    outline_book = runtime.parse_outline_book(outline)
    chapter_inputs = runtime.extract_chapter_inputs(outline_book, total_chapters=target_chapter_count)
    missing_outline_chapters = [
        int(ch.get("chapter", 0) or 0)
        for ch in chapter_inputs
        if ch.get("source") == "missing_outline_chapter"
    ]
    outline_sources = runtime.get_top_sources_from_outline(outline, outline_book=outline_book)
    if outline_sources:
        preview = []
        for hit in outline_sources[:5]:
            if isinstance(hit, dict):
                preview.append(f"{hit.get('source')}({float(hit.get('score', 0) or 0):.3f})")
            else:
                preview.append(str(hit))
        print(f"  【相似文源】{', '.join(preview)}")
    else:
        print("  【相似文源】未命中，场景卡不注入相似原文章节参考。")
    fewshot_examples = ""
    fewshot_items: list[dict] = []
    trace_recorder.add_stage(
        "outline_parse",
        label="梗概解析",
        inputs={
            "outline": outline,
            "title": title,
        },
        outputs={
            "target_chapter_count": target_chapter_count,
            "current_chapters": [_normalize_plan_item(ch) for ch in chapter_inputs],
            "outline_sources": outline_sources,
        },
        metadata={
            "mode": "direct_from_outline",
            "missing_outline_chapters": missing_outline_chapters,
            "chapter_count": len(chapter_inputs),
        },
        status="warning" if missing_outline_chapters else "completed",
    )
    plan = chapter_inputs
    if len(plan) > target_chapter_count:
        plan = plan[:target_chapter_count]
    scene_reference_text = ""
    scene_reference_sources: list[dict] = []
    scene_reference_mode = "none"
    source_context_count = target_chapter_count
    if str(source_text or "").strip():
        source_chapters = split_source_chapters(source_text)
        if len(source_chapters) > 1:
            scene_reference_text = str(source_text or "").strip()
            scene_reference_mode = "input_source_full"
            scene_reference_sources = [{"source": "input_source", "chapters": len(source_chapters)}]
        else:
            scene_reference_text = _first_source_chapter_text(source_text)
            scene_reference_mode = "input_source_first_chapter"
            scene_reference_sources = [{"source": "input_source", "chapter": 1}]
        source_context_count = _source_reference_context_count(source_text, target_chapter_count)
    else:
        scene_reference_text, scene_reference_sources = runtime.load_reference_source_text(outline_sources, max_sources=1)
        if scene_reference_text:
            scene_reference_text = _first_source_chapter_text(scene_reference_text)
            scene_reference_mode = "rag_matched_source_first_chapter"
            source_context_count = 1

    source_progress_contexts = (
        build_source_progress_contexts(
            scene_reference_text,
            source_context_count,
            config=runtime.c("source_progress", {}) or {},
        )
        if scene_reference_text.strip()
        else []
    )
    trace_recorder.add_stage(
        "scene_card_reference",
        label="场景卡参考",
        inputs={
            "has_input_source": bool(str(source_text or "").strip()),
            "outline_sources": outline_sources,
        },
        outputs={
            "mode": scene_reference_mode,
            "sources": scene_reference_sources,
            "source_progress_contexts": source_progress_contexts,
        },
        metadata={"context_count": len(source_progress_contexts)},
        status="completed" if source_progress_contexts else "skipped",
    )
    if source_progress_contexts:
        for ch in plan:
            try:
                chapter_no = int(ch.get("chapter", 0) or 0)
            except Exception:
                chapter_no = 0
            if 1 <= chapter_no <= len(source_progress_contexts):
                context = dict(source_progress_contexts[chapter_no - 1])
                context["reference_mode"] = scene_reference_mode
                context["reference_sources"] = scene_reference_sources
                ch["source_progress_context"] = context
                ch["scene_reference_mode"] = scene_reference_mode
                trace_recorder.update_chapter(chapter_no, source_progress_context=context)
        print(f"  【场景卡参考】{scene_reference_mode}，已建立{len(source_progress_contexts)}个原文进度上下文，按生成章节注入。")
    print(f"\n【2/3】读取{len(plan)}章当前章节字段...")
    for ch in plan:
        article_emotion = ch.get("article_emotion", [])
        if isinstance(article_emotion, list):
            emotion_label = "|".join(str(item).strip() for item in article_emotion if str(item).strip())
        else:
            emotion_label = str(article_emotion or "").strip()
        print(f"  第{ch['chapter']}章 [{emotion_label}] {ch['plot'][:28]}")
        trace_recorder.update_chapter(int(ch.get("chapter", 0) or 0), plan_item=_normalize_plan_item(ch))
    _emit_progress(
        progress_callback,
        {
            "event": "chapter_inputs_ready",
            "chapter_count": len(plan),
            "current_chapters": [_normalize_plan_item(ch) for ch in plan],
            "plan": [_normalize_plan_item(ch) for ch in plan],
        },
    )

    chapters_text: list[str] = []
    chapter_refs: list[dict] = []
    prev_summary: dict = {}
    story_memory = empty_story_memory(title=title, base_name=base, ts=ts)
    story_memory_path = memory_path_for_run(output_root, base, ts, safe_base_name)
    save_story_memory(story_memory_path, story_memory)
    trace_recorder.update_run(story_memory_path=str(story_memory_path))
    trace_recorder.add_stage(
        "story_memory_init",
        label="全书记忆初始化",
        inputs={
            "title": title,
            "base_name": base,
            "timestamp": ts,
        },
        outputs={
            "story_memory": story_memory,
            "story_memory_path": str(story_memory_path),
        },
    )
    total_done = 0

    print("\n【3/3】单章写作...\n")

    chapter_retry_times = _chapter_retry_times()
    for i in range(len(plan)):
        chapter_result = None
        last_error: Exception | None = None
        chapter_no = int(plan[i].get("chapter", i + 1) or (i + 1))
        for attempt in range(1, chapter_retry_times + 1):
            try:
                chapter_result = _generate_single_chapter(
                    title=title,
                    outline=outline,
                    plan=plan,
                    index=i,
                    prev_summary=prev_summary,
                    model=model,
                    outline_sources=outline_sources,
                    fewshot_examples=fewshot_examples,
                    fewshot_items=fewshot_items,
                    extra_requirement=extra_requirement,
                    humanized=humanized,
                    completed_texts=chapters_text,
                    story_memory=story_memory,
                    memory_path=str(story_memory_path),
                    progress_callback=progress_callback,
                    trace_recorder=trace_recorder,
                )
                break
            except Exception as exc:
                last_error = exc
                if attempt >= chapter_retry_times:
                    break
                message = f"第 {chapter_no} 章生成失败，准备重试 {attempt}/{chapter_retry_times - 1}: {exc}"
                print(f"  {message}")
                _emit_progress(
                    progress_callback,
                    {
                        "event": "chapter_stage",
                        "chapter": chapter_no,
                        "stage": "chapter_retry",
                        "message": message,
                    },
                )
                time.sleep(min(8, 2 * attempt))
        if chapter_result is None:
            raise RuntimeError(f"第{chapter_no}章生成失败，已重试{chapter_retry_times}轮仍未成功: {last_error}") from last_error
        total_done += int(chapter_result["word_count"])
        chapters_text.append(chapter_result["text"])
        chapter_refs.append(chapter_result["reference"])
        prev_summary = chapter_result["summary"] or {}
        story_memory = chapter_result.get("story_memory") or story_memory
        time.sleep(1)

    total = sum(runtime.count_chars(t) for t in chapters_text)
    print(f"\n【统计】初稿 {total} 字")
    total_min, total_max = runtime.target_word_range()
    before_adjustment = list(chapters_text)
    adjustment_actions: list[str] = []
    if total > total_max:
        chapters_text = runtime.global_trim(chapters_text)
        adjustment_actions.append("trim_to_total_max")
    adjusted_total = sum(runtime.count_chars(t) for t in chapters_text)
    if adjusted_total < total_min:
        chapters_text = runtime.global_pad(chapters_text, plan, model)
        adjustment_actions.append("pad_to_total_min")
    final_total = sum(runtime.count_chars(t) for t in chapters_text)
    if final_total > total_max:
        chapters_text = runtime.global_trim(chapters_text)
        adjustment_actions.append("trim_after_pad")
        final_total = sum(runtime.count_chars(t) for t in chapters_text)
    for idx, text in enumerate(chapters_text):
        if idx < len(chapter_refs):
            chapter_refs[idx]["model_answer"] = text
        if trace_recorder and idx < len(before_adjustment) and text != before_adjustment[idx]:
            trace_recorder.update_chapter(
                idx + 1,
                final_text=text,
                reference=chapter_refs[idx] if idx < len(chapter_refs) else None,
            )
    trace_recorder.add_stage(
        "global_length_adjustment",
        label="全书字数补裁",
        status="completed" if adjustment_actions else "skipped",
        inputs={"chapters": before_adjustment, "initial_chars": total},
        outputs={"chapters": chapters_text, "final_chars": final_total},
        metadata={
            "decision": "adjusted" if adjustment_actions else "within_limits",
            "actions": adjustment_actions,
            "total_min": total_min,
            "total_max": total_max,
            "initial_chars": total,
            "final_chars": final_total,
            "within_range": total_min <= final_total <= total_max,
        },
    )

    sep = "\n\n" + "─" * 20 + "\n\n"
    blocks = [f"第{i+1}章\n\n{chapters_text[i]}" for i in range(len(chapters_text))]
    body_without_intro = sep.join(blocks)
    novel_without_intro = f"{title}\n\n{body_without_intro}"

    intro_started = time.perf_counter()
    normalized_intro = _normalize_intro_text(intro_text)
    intro_source = "provided" if normalized_intro else "generated"
    intro_trace_payload: dict = {}
    if not normalized_intro:
        intro_trace_payload = _generate_intro_after_full_text(novel_without_intro)
        normalized_intro = _normalize_intro_text(intro_trace_payload.get("intro_text", ""))
    else:
        intro_trace_payload = {"intro_text": normalized_intro}
    intro_chars = runtime.count_chars(normalized_intro)
    if normalized_intro and sum(runtime.count_chars(t) for t in chapters_text) + intro_chars > total_max:
        before_intro_trim = list(chapters_text)
        chapters_text = _trim_chapters_for_reserved_chars(chapters_text, intro_chars, total_max)
        for idx, text in enumerate(chapters_text):
            if idx < len(chapter_refs):
                chapter_refs[idx]["model_answer"] = text
            if trace_recorder and idx < len(before_intro_trim) and text != before_intro_trim[idx]:
                trace_recorder.update_chapter(
                    idx + 1,
                    final_text=text,
                    reference=chapter_refs[idx] if idx < len(chapter_refs) else None,
                )
        blocks = [f"第{i+1}章\n\n{chapters_text[i]}" for i in range(len(chapters_text))]
        body_without_intro = sep.join(blocks)
        novel_without_intro = f"{title}\n\n{body_without_intro}"
    if normalized_intro:
        novel = f"{title}\n\n导语\n\n{normalized_intro}\n\n{sep}{body_without_intro}"
    else:
        novel = novel_without_intro
    intro_adjustment_actions: list[str] = []
    if runtime.count_chars(novel) > total_max:
        reserved_chars = runtime.count_chars(novel) - sum(runtime.count_chars(t) for t in chapters_text)
        before_intro_final_trim = list(chapters_text)
        chapters_text = _trim_chapters_for_reserved_chars(chapters_text, reserved_chars, total_max)
        intro_adjustment_actions.append("trim_chapters_after_intro")
        for idx, text in enumerate(chapters_text):
            if idx < len(chapter_refs):
                chapter_refs[idx]["model_answer"] = text
            if trace_recorder and idx < len(before_intro_final_trim) and text != before_intro_final_trim[idx]:
                trace_recorder.update_chapter(
                    idx + 1,
                    final_text=text,
                    reference=chapter_refs[idx] if idx < len(chapter_refs) else None,
                )
        blocks = [f"第{i+1}章\n\n{chapters_text[i]}" for i in range(len(chapters_text))]
        body_without_intro = sep.join(blocks)
        novel_without_intro = f"{title}\n\n{body_without_intro}"
        if normalized_intro:
            novel = f"{title}\n\n导语\n\n{normalized_intro}\n\n{sep}{body_without_intro}"
        else:
            novel = novel_without_intro
    trace_recorder.add_stage(
        "intro",
        label="导语",
        status="completed" if normalized_intro else "skipped",
        started_at=intro_started,
        inputs={"intro_text": intro_text, "novel_without_intro": novel_without_intro},
        outputs={
            "intro_text": normalized_intro,
            "analysis": intro_trace_payload.get("analysis"),
            "retrieved_examples": intro_trace_payload.get("retrieved_examples"),
            "candidates": intro_trace_payload.get("candidates"),
            "reviewed_candidates": intro_trace_payload.get("reviewed_candidates"),
            "best_candidate": intro_trace_payload.get("best_candidate"),
            "output_files": intro_trace_payload.get("output_files"),
        },
        metadata={
            "decision": "enabled" if normalized_intro else "empty_or_disabled",
            "source": intro_source,
            "intro_chars": intro_chars,
            "final_chars_with_intro": runtime.count_chars(novel),
            "within_range": total_min <= runtime.count_chars(novel) <= total_max,
            "actions": intro_adjustment_actions,
            "error": intro_trace_payload.get("error", ""),
            "disabled": bool(intro_trace_payload.get("disabled", False)),
        },
    )

    final = runtime.count_chars(novel)
    result_dir = runtime.result_dir()
    result_dir.mkdir(parents=True, exist_ok=True)
    out = result_dir / f"{base}_{ts}.txt"
    out.write_text(novel, encoding="utf-8")
    intro_path = ""
    if normalized_intro:
        intro_out = out.parent / f"{out.stem}_intro.txt"
        intro_out.write_text(normalized_intro, encoding="utf-8")
        intro_path = str(intro_out)
    ref_json, ref_md = runtime.save_reference_files(
        title=title,
        model=model,
        base_name=base,
        ts=ts,
        outline_sources=outline_sources,
        fewshot_sources=[item.get("source", "") for item in fewshot_items if isinstance(item, dict)],
        fewshot_examples=fewshot_items,
        chapter_refs=chapter_refs,
        chapter_inputs=[_normalize_plan_item(ch) for ch in plan],
    )
    trace_recorder.add_stage(
        "final_save",
        label="最终保存",
        outputs={
            "output_path": str(out),
            "intro_path": intro_path,
            "reference_json_path": ref_json,
            "reference_md_path": ref_md,
            "trace_path": str(trace_recorder.path),
            "story_memory_path": str(story_memory_path),
            "word_count": final,
        },
        metadata={
            "single_chapter_pipeline": True,
            "word_count_ok": total_min <= final <= total_max,
            "total_min": total_min,
            "total_max": total_max,
        },
    )
    trace_path = trace_recorder.finalize(
        status="completed",
        output_path=str(out),
        intro_path=intro_path,
        reference_json_path=ref_json,
        reference_md_path=ref_md,
        story_memory_path=str(story_memory_path),
        word_count=final,
    )

    print(f"\n{'='*55}")
    print("【完成】")
    print(f"【输出】{out}")
    if intro_path:
        print(f"【导语】{intro_path}")
    print(f"【参考JSON】{ref_json}")
    print(f"【参考Markdown】{ref_md}")
    print(f"【生成Trace】{trace_path}")
    print(f"【字数】{final}字")
    print(f"{'='*55}\n")
    _emit_progress(
        progress_callback,
        {
            "event": "completed",
            "output_path": str(out),
            "novel_text": novel,
            "word_count": final,
            "current_chapters": [_normalize_plan_item(ch) for ch in plan],
            "plan": [_normalize_plan_item(ch) for ch in plan],
            "reference_json_path": ref_json,
            "reference_md_path": ref_md,
            "generation_trace_path": trace_path,
            "story_memory_path": str(story_memory_path),
            "intro_text": normalized_intro,
            "intro_path": intro_path,
            "chapters": [
                {
                    "chapter": idx + 1,
                    "text": chapters_text[idx],
                    "word_count": runtime.count_chars(chapters_text[idx]),
                    "reference": chapter_refs[idx] if idx < len(chapter_refs) else {},
                }
                for idx in range(len(chapters_text))
            ],
        }
    )
    return str(out)


def regenerate_chapter(
    *,
    outline: str,
    title: str,
    model: str,
    plan: list[dict],
    chapter_no: int,
    previous_summary: dict | None = None,
    existing_chapters: list[str] | None = None,
    progress_callback: Callable[[dict], None] | None = None,
    extra_requirement: str = "",
    humanized: bool = False,
) -> dict:
    chapter_index = max(0, int(chapter_no) - 1)
    if not plan:
        outline_book = runtime.parse_outline_book(outline)
        total_chapters = max(
            int(chapter_no or 0),
            len(existing_chapters or []) + 1,
            int(runtime.total_chapters() or 10),
        )
        plan = runtime.extract_chapter_inputs(outline_book, total_chapters=total_chapters)

    if not plan:
        raise ValueError("新版框架文本中缺少章节输入，无法单章重生成")
    if chapter_index >= len(plan):
        raise ValueError(f"章节 {chapter_no} 不存在")

    outline_sources = runtime.get_top_sources_from_outline(outline)
    fewshot_examples, fewshot_items = runtime.build_bestseller_fewshot_examples(outline_sources)
    completed_texts = list(existing_chapters or [])[:chapter_index]
    chapter_retry_times = _chapter_retry_times()
    result = None
    last_error: Exception | None = None
    for attempt in range(1, chapter_retry_times + 1):
        try:
            result = _generate_single_chapter(
                title=title,
                outline=outline,
                plan=plan,
                index=chapter_index,
                prev_summary=previous_summary or {},
                model=model,
                outline_sources=outline_sources,
                fewshot_examples=fewshot_examples,
                fewshot_items=fewshot_items,
                extra_requirement=extra_requirement,
                humanized=humanized,
                completed_texts=completed_texts,
                progress_callback=progress_callback,
            )
            break
        except Exception as exc:
            last_error = exc
            if attempt >= chapter_retry_times:
                break
            message = f"第 {chapter_no} 章重生成失败，准备重试 {attempt}/{chapter_retry_times - 1}: {exc}"
            print(f"  {message}")
            _emit_progress(
                progress_callback,
                {
                    "event": "chapter_stage",
                    "chapter": chapter_no,
                    "stage": "chapter_retry",
                    "message": message,
                },
            )
            time.sleep(min(8, 2 * attempt))
    if result is None:
        raise RuntimeError(f"第{chapter_no}章重生成失败，已重试{chapter_retry_times}轮仍未成功: {last_error}") from last_error
    return {
        "chapter": result["chapter"],
        "stage": result.get("stage", ""),
        "stage_label": result.get("stage_label", ""),
        "plot": result["plot"],
        "article_emotion": result.get("article_emotion", []),
        "reader_emotion": result.get("reader_emotion", []),
        "pacing": result.get("pacing", ""),
        "text": result["text"],
        "word_count": result["word_count"],
        "checkpoint_path": result["checkpoint_path"],
        "summary": result["summary"],
        "story_memory": result.get("story_memory", {}),
        "chapter_contract": result.get("chapter_contract", {}),
        "memory_merge_report": result.get("memory_merge_report", {}),
        "scene_card": result["scene_card"],
        "reference": result["reference"],
    }
