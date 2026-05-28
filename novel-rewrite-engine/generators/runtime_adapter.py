"""Thin adapter between the orchestration pipeline and generator modules.

Keep this file as a compatibility boundary: it exposes stable helper functions
for `generation_pipeline.py`, while real implementation details live in
planning, writing, RAG, IO, and core modules.
"""

from __future__ import annotations

from pathlib import Path

import generators.novel_generator as runtime
from generators.core.budgeting import calc_budget as core_calc_budget
from generators.core.budgeting import global_pad as core_global_pad
from generators.core.budgeting import global_trim as core_global_trim
from generators.io.output_writer import save_ckpt as io_save_ckpt
from generators.io.output_writer import save_reference_files as io_save_reference_files
from generators.io.trace_writer import chapter_reference_payload as io_chapter_reference_payload
from generators.planning.chapter_inputs import extract_chapter_inputs as planning_extract_chapter_inputs
from generators.planning.scene_card import build_fallback_scene_card as planning_build_fallback_scene_card
from generators.planning.scene_card import build_scene_card as planning_build_scene_card
from generators.rag.runtime.fewshot_builder import build_bestseller_fewshot_examples as rag_build_bestseller_fewshot_examples
from generators.rag.runtime.fewshot_builder import build_intro_chunk_index as rag_build_intro_chunk_index
from generators.rag.runtime.fewshot_builder import build_rag_fewshot_examples_from_trace as rag_build_rag_fewshot_examples_from_trace
from generators.rag.runtime.retrieval_pipeline import get_top_sources_from_outline as rag_get_top_sources_from_outline
from generators.writing.chapter_writer import generate_chapter as writing_generate_chapter
from generators.writing.chapter_writer import build_style_rules as writing_build_style_rules
from generators.writing.chapter_writer import build_format_rules as writing_build_format_rules
from generators.writing.chapter_writer import build_context_rules as writing_build_context_rules
from generators.writing.postprocess import postprocess_generated_text
from generators.writing.postprocess import remove_placeholder_fragments as writing_remove_placeholder_fragments
from generators.writing.quality_checks import fix_language_precision_issues as writing_fix_language_precision_issues
from generators.writing.summary import summarize_chapter as writing_summarize_chapter


_INTRO_CHUNK_INDEX = rag_build_intro_chunk_index(runtime._get_rag_collection)


def target_word_range() -> tuple[int, int]:
    return runtime.W_MIN, runtime.W_MAX


def config_path():
    return runtime.CFG_PATH


def total_chapters() -> int:
    return runtime.N_CH


def paywall_chapter() -> int:
    try:
        return int(runtime.c("commercial_structure.paywall_chapter", runtime.N_CH) or runtime.N_CH)
    except Exception:
        return runtime.N_CH


def result_dir():
    return runtime.OUT_DIR / "result"


def get_config(key: str, default=None):
    return runtime.c(key, default)


def c(key: str, default=None):
    return runtime.c(key, default)


def count_chars(text: str) -> int:
    return runtime.count_chars(text)


def hard_trim(text: str, limit: int) -> str:
    return runtime.hard_trim(text, limit)


def parse_outline_book(outline: str) -> dict:
    return runtime.parse_outline_book(outline, "runtime_outline.txt")


def get_top_sources_from_outline(outline: str, *, outline_book: dict | None = None) -> list:
    return rag_get_top_sources_from_outline(
        outline,
        outline_book=outline_book,
        outline_rag_cfg=runtime.OUTLINE_RAG,
        outline_rag_enabled=runtime._outline_rag_enabled,
        get_outline_collection=runtime._get_outline_collection,
        outline_query_section_keys=runtime._outline_query_section_keys,
        parse_outline_book=runtime.parse_outline_book,
        build_outline_book_retrieval_text=runtime.build_outline_book_retrieval_text,
    )


def extract_chapter_inputs(outline_book: dict, *, total_chapters: int | None = None) -> list:
    return planning_extract_chapter_inputs(
        outline_book or {},
        total_chapters=int(total_chapters or runtime.N_CH),
        get_config=runtime.c,
    )


def load_reference_source_text(source_hits: list, *, max_sources: int = 1) -> tuple[str, list[dict]]:
    """Load original chapter text from matched source novels for scene-card reference."""
    loaded: list[dict] = []
    texts: list[str] = []
    search_roots = [
        runtime.BESTSELLER_DIR,
        runtime.ROOT.parent / "data" / "corpus_100" / "bestseller",
        runtime.ROOT.parent / "data" / "corpus" / "bestseller",
    ]

    def candidates_for(source: str) -> list[str]:
        names = []
        for alias in runtime._source_aliases(source):
            alias = str(alias or "").strip()
            if not alias:
                continue
            names.append(alias)
            if not alias.lower().endswith(".txt"):
                names.append(f"{alias}.txt")
        return list(dict.fromkeys(names))

    for hit in source_hits or []:
        src = str(hit.get("source", "") if isinstance(hit, dict) else hit).strip()
        if not src:
            continue
        found: Path | None = None
        for root in search_roots:
            root = Path(root)
            if not root.exists():
                continue
            for name in candidates_for(src):
                direct = root / name
                if direct.is_file():
                    found = direct
                    break
                stem = Path(name).stem
                matches = sorted(root.glob(f"*{stem}*.txt"))
                if matches:
                    found = matches[0]
                    break
            if found:
                break
        if not found:
            continue
        text = found.read_text(encoding="utf-8", errors="ignore").strip()
        if not text:
            continue
        texts.append(text)
        loaded.append({
            "source": src,
            "path": str(found),
            "score": hit.get("score") if isinstance(hit, dict) else None,
        })
        if len(texts) >= max_sources:
            break
    return "\n\n".join(texts), loaded


def build_bestseller_fewshot_examples(outline_sources: list) -> tuple[str, list[dict]]:
    return rag_build_bestseller_fewshot_examples(
        outline_sources,
        get_intro_chunk_index=_INTRO_CHUNK_INDEX,
        max_sources=int(runtime.c("bestseller_fewshot.max_sources", 3) or 3),
        max_chars=int(runtime.c("bestseller_fewshot.max_chars", 1500) or 1500),
        per_example_chars=int(runtime.c("bestseller_fewshot.per_example_chars", 520) or 520),
    )


def build_rag_fewshot_examples() -> tuple[str, list[dict]]:
    cfg = runtime.c("rag_fewshot", {}) or {}
    return rag_build_rag_fewshot_examples_from_trace(
        runtime._LAST_RAG_TRACE,
        max_items=int(cfg.get("max_items", 5) or 5),
        max_chars=int(cfg.get("max_chars", 1800) or 1800),
        per_example_chars=int(cfg.get("per_example_chars", 420) or 420),
    )


def calc_budget(idx: int, done: int, remaining: int) -> int:
    return core_calc_budget(
        idx,
        done,
        remaining,
        get_config=runtime.c,
        target_total=runtime.W_TARGET,
    )


def build_scene_card(
    outline: str,
    chapter: dict,
    prev_summary: dict,
    model: str,
    *,
    extra_requirement: str = "",
    humanized: bool = False,
    source_progress_context: dict | None = None,
    fewshot_examples: str = "",
    target_words: int | None = None,
    trace_callback=None,
) -> dict:
    return planning_build_scene_card(
        outline,
        chapter,
        prev_summary,
        model,
        llm=runtime.llm,
        parse_json=runtime.parse_json,
        fix_json_llm=runtime.fix_json_llm,
        get_config=runtime.c,
        prompt_block=runtime.prompt_block,
        build_framework_guidance=runtime.build_framework_guidance,
        temperatures=runtime.TEMPS,
        extra_requirement=extra_requirement,
        humanized=humanized,
        source_progress_context=source_progress_context,
        fewshot_examples=fewshot_examples,
        target_words=target_words,
        trace_callback=trace_callback,
    )


def build_fallback_scene_card(chapter: dict) -> dict:
    return planning_build_fallback_scene_card(chapter, runtime.c)


def generate_chapter(
    outline: str,
    chapter: dict,
    scene_card: dict,
    prev_summary: dict,
    budget: int,
    model: str,
    *,
    outline_sources: list,
    is_ch4: bool,
    extra_requirement: str,
    humanized: bool,
    fewshot_examples: str = "",
    chapter_contract: dict | None = None,
    recent_handoff: dict | None = None,
    reference_callback=None,
) -> str:
    def on_reference(payload: dict) -> None:
        if not reference_callback:
            return
        enriched = dict(payload or {})
        rag_payload = dict(runtime._LAST_RAG_TRACE or {})
        for key in ("rag_context", "final_context", "sys_prompt", "system_prompt", "user_prompt", "fewshot_examples", "fewshot_sources"):
            if enriched.get(key):
                rag_payload[key] = enriched.get(key)
        runtime._LAST_RAG_TRACE = rag_payload
        enriched["rag_payload"] = rag_payload
        reference_callback(enriched)

    return writing_generate_chapter(
        outline,
        chapter,
        scene_card,
        prev_summary,
        budget,
        model,
        llm=runtime.llm,
        get_config=runtime.c,
        prompt_block=runtime.prompt_block,
        build_framework_guidance=runtime.build_framework_guidance,
        build_style_rules=lambda: writing_build_style_rules(get_config=runtime.c),
        build_format_rules=lambda: writing_build_format_rules(get_config=runtime.c, get_format_value=runtime.cfgv),
        build_context_rules=lambda: writing_build_context_rules(get_config=runtime.c, get_format_value=runtime.cfgv),
        get_rag_bundle=runtime.get_rag_bundle,
        temperatures=runtime.TEMPS,
        outline_sources=outline_sources,
        is_ch4=is_ch4,
        extra_requirement=extra_requirement,
        humanized=humanized,
        fewshot_examples=fewshot_examples,
        build_fewshot_examples=build_rag_fewshot_examples,
        chapter_contract=chapter_contract,
        recent_handoff=recent_handoff,
        reference_callback=on_reference if reference_callback else None,
    )


def chapter_reference_payload(chapter: dict, scene_card: dict, rag_payload: dict) -> dict:
    return io_chapter_reference_payload(chapter, scene_card, rag_payload)


def last_rag_trace() -> dict:
    return runtime._LAST_RAG_TRACE


def update_last_rag_trace(extra: dict) -> None:
    current = dict(runtime._LAST_RAG_TRACE or {})
    current.update(extra or {})
    runtime._LAST_RAG_TRACE = current


def postprocess_chapter_text(text: str) -> str:
    return postprocess_generated_text(
        text,
        cfgv=runtime.cfgv,
        formatter=runtime.FMT,
        clean_text_whitespace=runtime.clean_text_whitespace,
        remove_ch_heading=runtime.remove_ch_heading,
        postprocess_text=lambda raw: runtime.postprocess_text(raw, runtime.cfgv),
        fix_language_precision_issues=lambda raw: writing_fix_language_precision_issues(raw, get_config=runtime.c),
    )


def gen_summary(text: str, model: str, *, outline: str = "", chapter: dict | None = None, trace_callback=None) -> dict:
    return writing_summarize_chapter(
        text,
        model,
        outline=outline,
        chapter=chapter,
        get_config=runtime.c,
        llm=runtime.llm,
        parse_json=runtime.parse_json,
        split_tag_text=runtime.split_tag_text,
        temperatures=runtime.TEMPS,
        trace_callback=trace_callback,
    )


def save_ckpt(title: str, chapters: list[str]) -> str:
    return io_save_ckpt(title, chapters, out_dir=runtime.OUT_DIR)


def global_trim(chapters: list[str]) -> list[str]:
    return core_global_trim(
        chapters,
        total_max=runtime.W_MAX,
        count_chars=runtime.count_chars,
        hard_trim=runtime.hard_trim,
    )


def global_pad(chapters: list[str], plan: list[dict], model: str) -> list[str]:
    return core_global_pad(
        chapters,
        plan,
        model,
        min_total=runtime.W_MIN,
        get_config=runtime.c,
        llm=runtime.llm,
        count_chars=runtime.count_chars,
        postprocess_text=postprocess_chapter_text,
        remove_placeholder_fragments=writing_remove_placeholder_fragments,
        temperatures=runtime.TEMPS,
    )


def save_reference_files(
    *,
    title: str,
    model: str,
    base_name: str,
    ts: str,
    outline_sources: list,
    chapter_refs: list[dict],
    chapter_inputs: list[dict] | None = None,
    fewshot_sources: list[str] | None = None,
    fewshot_examples: list[dict] | None = None,
) -> tuple[str, str]:
    return io_save_reference_files(
        title,
        model,
        base_name,
        ts,
        outline_sources,
        chapter_refs,
        out_dir=runtime.OUT_DIR,
        chapter_inputs=chapter_inputs,
        fewshot_sources=fewshot_sources,
        fewshot_examples=fewshot_examples,
    )
