"""Public pipeline entry points."""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from typing import Callable

from generators import runtime_adapter as runtime
from generators.planning.source_progress import build_source_progress_contexts
from generators.writing.postprocess import fallback_summary_from_text

__all__ = ["generate_novel", "regenerate_chapter"]


def _emit_progress(progress_callback: Callable[[dict], None] | None, payload: dict) -> None:
    if progress_callback:
        progress_callback(payload)


def _normalize_plan_item(ch: dict) -> dict:
    item = {
        "chapter": ch.get("chapter", 0),
        "plot": ch.get("plot", ""),
        "emotion": ch.get("emotion", ""),
        "hook": ch.get("hook", ""),
        "chapter_function": ch.get("chapter_function", "") or ch.get("function", ""),
        "emotion_arc": ch.get("emotion_arc", ""),
        "beat_count": ch.get("beat_count", 0),
    }
    source_progress = ch.get("source_progress_context") if isinstance(ch, dict) else None
    if isinstance(source_progress, dict) and source_progress:
        item["source_progress_context"] = source_progress
    return item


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


def _intro_generation_enabled() -> bool:
    raw = os.getenv("NOVEL_INTRO_ENABLED", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _generate_intro_after_full_text(novel_text: str) -> str:
    if not _intro_generation_enabled():
        return ""
    try:
        from novel_introduction.generate_intro import generate_novel_intro
    except Exception as exc:
        print(f"  【导语】跳过（导语模块不可用: {exc}）")
        return ""

    print("  【导语】根据完整正文生成...", end=" ", flush=True)
    try:
        intro = _normalize_intro_text(generate_novel_intro(novel_text, force_rebuild_corpus=False))
        if intro:
            print(f"完成（{runtime.count_chars(intro)}字）")
        else:
            print("跳过（空结果）")
        return intro
    except Exception as exc:
        print(f"跳过（{exc}）")
        return ""


def _generate_single_chapter(
    *,
    title: str,
    outline: str,
    blueprint: dict,
    plan: list[dict],
    index: int,
    prev_summary: dict,
    model: str,
    enable_polish: bool,
    outline_sources: list,
    fewshot_examples: str,
    fewshot_items: list[dict] | None,
    extra_requirement: str,
    humanized: bool,
    completed_texts: list[str],
    progress_callback: Callable[[dict], None] | None = None,
) -> dict:
    ch = plan[index]
    num = int(ch["chapter"])
    done_chars = sum(runtime.count_chars(text) for text in completed_texts)
    budget = runtime.calc_budget(index, done_chars, runtime.total_chapters() - index)

    _emit_progress(
        progress_callback,
        {
            "event": "chapter_started",
            "chapter": num,
            "plot": ch.get("plot", ""),
            "emotion": ch.get("emotion", ""),
            "hook": ch.get("hook", ""),
            "budget": budget,
        },
    )

    print(f"【第{num}章】{ch['plot'][:28]}")
    print("  场景卡...", end=" ", flush=True)
    try:
        sc = runtime.build_scene_card(
            outline,
            blueprint,
            ch,
            prev_summary,
            model,
            fewshot_examples=fewshot_examples,
            extra_requirement=extra_requirement,
            humanized=humanized,
            source_progress_context=ch.get("source_progress_context") if isinstance(ch, dict) else None,
        )
        print("完成")
    except Exception as exc:
        sc = runtime.build_fallback_scene_card(ch)
        print(f"兜底({exc})")

    reference_sent = False

    def on_reference_ready(payload: dict) -> None:
        nonlocal reference_sent
        rag_payload = runtime.last_rag_trace() or {}
        reference = runtime.chapter_reference_payload(ch, sc, rag_payload)
        # 保存 few-shot + prompt 信息到 trace
        _extra = {
            "fewshot_examples": str((payload or {}).get("fewshot_examples") or ""),
            "sys_prompt": str((payload or {}).get("sys_prompt") or ""),
            "user_prompt": str((payload or {}).get("user_prompt") or ""),
        }
        try:
            runtime.update_last_rag_trace(_extra)
        except Exception:
            pass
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
    try:
        raw = runtime.generate_chapter(
            outline,
            blueprint,
            ch,
            sc,
            prev_summary,
            budget,
            model,
            outline_sources=outline_sources,
            is_ch4=(num == runtime.paywall_chapter()),
            fewshot_examples=fewshot_examples,
            extra_requirement=extra_requirement,
            humanized=humanized,
            reference_callback=on_reference_ready,
        )
        rag_payload = runtime.last_rag_trace()
        reference = runtime.chapter_reference_payload(ch, sc, rag_payload)
    except Exception as exc:
        print(f"\n  【错误】{exc}")
        raw = f"（第{num}章生成失败）"
        reference = runtime.chapter_reference_payload(ch, sc, {})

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

    if runtime.count_chars(raw) > int(budget * 1.35):
        raw = runtime.hard_trim(raw, int(budget * 1.35))

    raw = runtime.postprocess_chapter_text(raw)

    if runtime.has_low_signal_block(raw):
        print("  去空转...", end=" ", flush=True)
        try:
            tightened = runtime.polish_low_signal(raw, model)
            tightened = runtime.postprocess_chapter_text(tightened)
            tightened_delta = abs(runtime.count_chars(tightened) - runtime.count_chars(raw)) / max(runtime.count_chars(raw), 1)
            if tightened and tightened_delta <= 0.25:
                raw = tightened
                print("完成", end=" ", flush=True)
            else:
                print("跳过", end=" ", flush=True)
        except Exception as exc:
            print(f"失败({exc})", end=" ", flush=True)

    if enable_polish:
        print("  润色...", end=" ", flush=True)
        try:
            polished = runtime.polish(raw, model)
            polished = runtime.postprocess_chapter_text(polished)
            delta_ratio = abs(runtime.count_chars(polished) - runtime.count_chars(raw)) / max(runtime.count_chars(raw), 1)
            if delta_ratio <= 0.25:
                raw = polished
                print("完成", end=" ", flush=True)
            else:
                light = runtime.polish_light(raw, model)
                light = runtime.postprocess_chapter_text(light)
                light_delta = abs(runtime.count_chars(light) - runtime.count_chars(raw)) / max(runtime.count_chars(raw), 1)
                if light and light_delta <= 0.25:
                    raw = light
                    print("轻量完成", end=" ", flush=True)
                else:
                    print("跳过(偏移)", end=" ", flush=True)
        except Exception as exc:
            print(f"失败({exc})", end=" ", flush=True)

    quality_issues = runtime.collect_text_quality_issues(raw)
    reference["quality_issues"] = quality_issues
    quality_threshold = runtime.text_quality_threshold()
    if len(quality_issues) >= max(1, quality_threshold):
        print("  文本质检...", end=" ", flush=True)
        try:
            repaired = runtime.polish_text_quality(raw, model, quality_issues)
            repaired = runtime.postprocess_chapter_text(repaired)
            max_delta = runtime.text_quality_max_delta()
            repaired_delta = abs(runtime.count_chars(repaired) - runtime.count_chars(raw)) / max(runtime.count_chars(raw), 1)
            if repaired and repaired_delta <= max_delta:
                raw = repaired
                print("完成", end=" ", flush=True)
            else:
                print("跳过(偏移)", end=" ", flush=True)
        except Exception as exc:
            print(f"失败({exc})", end=" ", flush=True)

    reference["model_answer"] = raw

    cc = runtime.count_chars(raw)
    cumulative = done_chars + cc
    print(f"→ {cc}字（累计{cumulative}字）")

    next_summary = {}
    if index < len(plan) - 1:
        print("  摘要...", end=" ", flush=True)
        try:
            next_summary = runtime.gen_summary(raw, model)
            print(f"✓  钩={next_summary.get('hook','')[:20]}")
        except Exception as exc:
            next_summary = fallback_summary_from_text(raw)
            print(f"降级({exc})")

    checkpoint_path = runtime.save_ckpt(title, completed_texts + [raw])
    print(f"  断点: {checkpoint_path}")

    payload = {
        "chapter": num,
        "plot": ch.get("plot", ""),
        "emotion": ch.get("emotion", ""),
        "hook": ch.get("hook", ""),
        "text": raw,
        "word_count": cc,
        "checkpoint_path": checkpoint_path,
        "summary": next_summary if index < len(plan) - 1 else {},
        "scene_card": sc,
        "reference": reference,
    }
    _emit_progress(progress_callback, {"event": "chapter_completed", **payload})
    return payload


def generate_novel(
    outline: str,
    title: str,
    model: str,
    input_filename: str | None = None,
    enable_polish: bool = True,
    progress_callback: Callable[[dict], None] | None = None,
    extra_requirement: str = "",
    humanized: bool = False,
    save_blueprint: bool = False,
    intro_text: str = "",
    source_text: str = "",
    max_chapters: int | None = None,
) -> str:
    w_min, w_max = runtime.target_word_range()
    print(f"\n{'='*55}")
    print(f"【小说】{title}")
    print(f"【模型】{model}  【目标】{w_min}~{w_max}字  【润色】{'开' if enable_polish else '关'}")
    if humanized:
        print("【生活气】开启")
    if extra_requirement.strip():
        print(f"【额外要求】{extra_requirement[:80]}")
    print(f"【配置】{runtime.config_path()}")
    print(f"{'='*55}\n")
    _emit_progress(progress_callback, {"event": "started", "title": title})

    print("【1/3】提炼故事蓝图...")
    blueprint = runtime.extract_blueprint(
        outline,
        model,
        extra_requirement=extra_requirement,
        humanized=humanized,
    )
    print(f"  类型={blueprint.get('genre','')}  引擎={blueprint.get('emotional_engine','')}")
    outline_sources = runtime.get_top_sources_from_outline(outline, blueprint)
    if outline_sources:
        preview = []
        for hit in outline_sources[:5]:
            if isinstance(hit, dict):
                preview.append(f"{hit.get('source')}({hit.get('score', 0):.3f})")
            else:
                preview.append(str(hit))
        print(f"  【梗概检索】Top来源: {', '.join(preview)}")
    else:
        print("  【梗概检索】未命中，使用全库检索")
    fewshot_examples, fewshot_items = runtime.build_bestseller_fewshot_examples(outline_sources)
    fewshot_sources = [
        str(item.get("source", "") or "")
        for item in fewshot_items
        if str(item.get("source", "") or "").strip()
    ]
    if fewshot_sources:
        print(f"  【导语 Few-Shot】来源: {', '.join(fewshot_sources)}")
    else:
        print("  【导语 Few-Shot】未命中导语示例")
    _emit_progress(
        progress_callback,
        {
            "event": "blueprint_ready",
            "blueprint": blueprint,
            "outline_sources": outline_sources,
            "fewshot_sources": fewshot_sources,
            "fewshot_examples": fewshot_items,
        },
    )

    print(f"\n【2/3】构建{runtime.total_chapters()}章节奏表...")
    plan = runtime.plan_chapters(outline, blueprint, model)
    source_progress_contexts = (
        build_source_progress_contexts(
            source_text,
            runtime.total_chapters(),
            config=runtime.c("source_progress", {}) or {},
        )
        if str(source_text or "").strip()
        else []
    )
    if source_progress_contexts:
        for ch in plan:
            try:
                chapter_no = int(ch.get("chapter", 0) or 0)
            except Exception:
                chapter_no = 0
            if 1 <= chapter_no <= len(source_progress_contexts):
                ch["source_progress_context"] = source_progress_contexts[chapter_no - 1]
        print(f"  【原文进度】已注入{len(source_progress_contexts)}章情节发展参考。")
    if max_chapters is not None:
        try:
            limit = max(1, min(len(plan), int(max_chapters)))
        except Exception:
            limit = len(plan)
        if limit < len(plan):
            print(f"  【实验模式】只生成前{limit}章。")
            plan = plan[:limit]
    for ch in plan:
        print(f"  第{ch['chapter']}章 [{ch['emotion']}] {ch['plot'][:28]}")
    _emit_progress(
        progress_callback,
        {
            "event": "plan_ready",
            "chapter_count": len(plan),
            "plan": [_normalize_plan_item(ch) for ch in plan],
        },
    )

    chapters_text: list[str] = []
    chapter_refs: list[dict] = []
    prev_summary: dict = {}
    total_done = 0

    print("\n【3/3】逐章写作...\n")

    for i in range(len(plan)):
        chapter_result = _generate_single_chapter(
            title=title,
            outline=outline,
            blueprint=blueprint,
            plan=plan,
            index=i,
            prev_summary=prev_summary,
            model=model,
            enable_polish=enable_polish,
            outline_sources=outline_sources,
            fewshot_examples=fewshot_examples,
            fewshot_items=fewshot_items,
            extra_requirement=extra_requirement,
            humanized=humanized,
            completed_texts=chapters_text,
            progress_callback=progress_callback,
        )
        total_done += int(chapter_result["word_count"])
        chapters_text.append(chapter_result["text"])
        chapter_refs.append(chapter_result["reference"])
        prev_summary = chapter_result["summary"] or {}
        time.sleep(1)

    total = sum(runtime.count_chars(t) for t in chapters_text)
    print(f"\n【统计】初稿 {total} 字")
    limited_run = max_chapters is not None and len(plan) < runtime.total_chapters()
    if limited_run:
        print("  【实验模式】跳过全书字数补裁。")
    elif total > w_max:
        print(f"  裁剪（>{w_max}）...")
        chapters_text = runtime.global_trim(chapters_text)
    elif total < w_min:
        print(f"  补写（<{w_min}）...")
        chapters_text = runtime.global_pad(chapters_text, plan, model)

    sep = "\n\n" + "─" * 20 + "\n\n"
    blocks = [f"第{i+1}章\n\n{chapters_text[i]}" for i in range(len(chapters_text))]
    body_without_intro = sep.join(blocks)
    novel_without_intro = f"{title}\n\n{body_without_intro}"

    normalized_intro = _normalize_intro_text(intro_text)
    if normalized_intro:
        print(f"  【导语】使用外部传入导语（{runtime.count_chars(normalized_intro)}字）")
    elif limited_run:
        normalized_intro = ""
        print("  【实验模式】跳过完整正文导语生成。")
    else:
        normalized_intro = _generate_intro_after_full_text(novel_without_intro)

    if normalized_intro:
        novel = f"{title}\n\n{normalized_intro}\n\n{body_without_intro}"
    else:
        novel = novel_without_intro

    final = sum(runtime.count_chars(t) for t in chapters_text) + runtime.count_chars(normalized_intro)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = input_filename or re.sub(r'[\\/:" *?<>|]', "_", title).strip("_") or "novel"
    blueprint_path = ""
    if save_blueprint:
        blueprint_path = runtime.save_blueprint_bundle(title, base, ts, blueprint, plan)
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
        chapter_refs=chapter_refs,
        blueprint=blueprint,
        chapter_plan=[_normalize_plan_item(ch) for ch in plan],
        fewshot_sources=fewshot_sources,
        fewshot_examples=fewshot_items,
    )

    ok = w_min <= final <= w_max
    print(f"\n{'='*55}")
    print(f"{'【完成】' if ok else '【完成，字数略偏】'}")
    if blueprint_path:
        print(f"【蓝图】{blueprint_path}")
    print(f"【输出】{out}")
    if intro_path:
        print(f"【导语】{intro_path}")
    print(f"【参考JSON】{ref_json}")
    print(f"【参考Markdown】{ref_md}")
    print(f"【字数】{final}字（目标{w_min}~{w_max}）")
    # —— 导语生成 ——
    intro_text = ""
    try:
        from novel_introduction.generate_intro import generate_novel_intro
        print("【导语生成】 开始...", end=" ", flush=True)
        intro_text = generate_novel_intro(novel, force_rebuild_corpus=False)
        # 保存导语到输出目录
        intro_path = out.parent / f"{out.stem}_intro.txt"
        intro_path.write_text(intro_text, encoding="utf-8")
        print(f"完成 → {intro_path}")
    except Exception as exc:
        print(f"跳过 ({exc})")

    print(f"{'='*55}\n")
    _emit_progress(
        progress_callback,
        {
            "event": "completed",
            "output_path": str(out),
            "novel_text": novel,
            "word_count": final,
            "intro_text": intro_text,
            "blueprint": blueprint,
            "plan": [_normalize_plan_item(ch) for ch in plan],
            "blueprint_path": blueprint_path,
            "reference_json_path": ref_json,
            "reference_md_path": ref_md,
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
    blueprint: dict,
    plan: list[dict],
    chapter_no: int,
    previous_summary: dict | None = None,
    existing_chapters: list[str] | None = None,
    enable_polish: bool = True,
    progress_callback: Callable[[dict], None] | None = None,
    extra_requirement: str = "",
    humanized: bool = False,
) -> dict:
    if not plan:
        raise ValueError("缺少章节规划，无法单章重生成")

    chapter_index = max(0, int(chapter_no) - 1)
    if chapter_index >= len(plan):
        raise ValueError(f"章节 {chapter_no} 不存在")

    outline_sources = runtime.get_top_sources_from_outline(outline, blueprint)
    fewshot_examples, fewshot_items = runtime.build_bestseller_fewshot_examples(outline_sources)
    completed_texts = list(existing_chapters or [])[:chapter_index]
    result = _generate_single_chapter(
        title=title,
        outline=outline,
        blueprint=blueprint,
        plan=plan,
        index=chapter_index,
        prev_summary=previous_summary or {},
        model=model,
        enable_polish=enable_polish,
        outline_sources=outline_sources,
        fewshot_examples=fewshot_examples,
        fewshot_items=fewshot_items,
        extra_requirement=extra_requirement,
        humanized=humanized,
        completed_texts=completed_texts,
        progress_callback=progress_callback,
    )
    return {
        "chapter": result["chapter"],
        "plot": result["plot"],
        "emotion": result["emotion"],
        "hook": result["hook"],
        "text": result["text"],
        "word_count": result["word_count"],
        "checkpoint_path": result["checkpoint_path"],
        "summary": result["summary"],
        "scene_card": result["scene_card"],
        "reference": result["reference"],
    }
