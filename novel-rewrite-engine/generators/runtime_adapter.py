"""Runtime adapter that centralizes access to shared generator runtime helpers."""

from __future__ import annotations

import generators.novel_generator as runtime
from generators.core.budgeting import calc_budget as core_calc_budget
from generators.core.budgeting import global_pad as core_global_pad
from generators.core.budgeting import global_trim as core_global_trim
from generators.io.output_writer import save_blueprint_bundle as io_save_blueprint_bundle
from generators.io.output_writer import save_ckpt as io_save_ckpt
from generators.io.output_writer import save_reference_files as io_save_reference_files
from generators.io.trace_writer import chapter_reference_payload as io_chapter_reference_payload
from generators.planning.blueprint import extract_blueprint as planning_extract_blueprint
from generators.planning.chapter_plan import plan_chapters as planning_plan_chapters
from generators.planning.scene_card import build_fallback_scene_card as planning_build_fallback_scene_card
from generators.planning.scene_card import build_scene_card as planning_build_scene_card
from generators.rag.runtime.fewshot_builder import build_bestseller_fewshot_examples as rag_build_bestseller_fewshot_examples
from generators.rag.runtime.fewshot_builder import build_intro_chunk_index as rag_build_intro_chunk_index
from generators.rag.runtime.retrieval_pipeline import get_top_sources_from_outline as rag_get_top_sources_from_outline
from generators.writing.chapter_writer import generate_chapter as writing_generate_chapter
from generators.writing.chapter_writer import build_style_rules as writing_build_style_rules
from generators.writing.chapter_writer import build_format_rules as writing_build_format_rules
from generators.writing.chapter_writer import build_context_rules as writing_build_context_rules
from generators.writing.polisher import polish as writing_polish
from generators.writing.polisher import polish_light as writing_polish_light
from generators.writing.polisher import polish_low_signal as writing_polish_low_signal
from generators.writing.polisher import polish_text_quality as writing_polish_text_quality
from generators.writing.postprocess import postprocess_generated_text
from generators.writing.postprocess import remove_placeholder_fragments as writing_remove_placeholder_fragments
from generators.writing.quality_checks import collect_text_quality_issues as writing_collect_text_quality_issues
from generators.writing.quality_checks import fix_language_precision_issues as writing_fix_language_precision_issues
from generators.writing.quality_checks import has_low_signal_block as writing_has_low_signal_block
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


def count_chars(text: str) -> int:
    return runtime.count_chars(text)


def hard_trim(text: str, limit: int) -> str:
    return runtime.hard_trim(text, limit)


def extract_blueprint(outline: str, model: str, *, extra_requirement: str = "", humanized: bool = False) -> dict:
    return planning_extract_blueprint(
        outline,
        model,
        get_config=runtime.c,
        llm=runtime.llm,
        parse_json=runtime.parse_json,
        fix_json_llm=runtime.fix_json_llm,
        prompt_block=runtime.prompt_block,
        build_framework_guidance=runtime.build_framework_guidance,
        temperatures=runtime.TEMPS,
        extra_requirement=extra_requirement,
        humanized=humanized,
    )


def get_top_sources_from_outline(outline: str, blueprint: dict) -> list:
    return rag_get_top_sources_from_outline(
        outline,
        blueprint,
        outline_rag_cfg=runtime.OUTLINE_RAG,
        outline_rag_enabled=runtime._outline_rag_enabled,
        get_outline_collection=runtime._get_outline_collection,
        outline_query_section_keys=runtime._outline_query_section_keys,
        parse_outline_book=runtime.parse_outline_book,
        build_outline_book_retrieval_text=runtime.build_outline_book_retrieval_text,
    )


def build_bestseller_fewshot_examples(outline_sources: list) -> tuple[str, list[dict]]:
    return rag_build_bestseller_fewshot_examples(
        outline_sources,
        get_intro_chunk_index=_INTRO_CHUNK_INDEX,
        max_sources=int(runtime.c("bestseller_fewshot.max_sources", 3) or 3),
        max_chars=int(runtime.c("bestseller_fewshot.max_chars", 1500) or 1500),
        per_example_chars=int(runtime.c("bestseller_fewshot.per_example_chars", 520) or 520),
    )


def plan_chapters(outline: str, blueprint: dict, model: str) -> list:
    return planning_plan_chapters(
        outline,
        blueprint,
        model,
        total_chapters=runtime.N_CH,
        get_config=runtime.c,
        llm=runtime.llm,
        parse_json=runtime.parse_json,
        fix_json_llm=runtime.fix_json_llm,
        temperatures=runtime.TEMPS,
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
    blueprint: dict,
    chapter: dict,
    prev_summary: dict,
    model: str,
    *,
    fewshot_examples: str = "",
    extra_requirement: str = "",
    humanized: bool = False,
    source_progress_context: dict | None = None,
) -> dict:
    return planning_build_scene_card(
        outline,
        blueprint,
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
        fewshot_examples=fewshot_examples,
        extra_requirement=extra_requirement,
        humanized=humanized,
        source_progress_context=source_progress_context,
    )


def build_fallback_scene_card(chapter: dict) -> dict:
    return planning_build_fallback_scene_card(chapter, runtime.c)


def generate_chapter(
    outline: str,
    blueprint: dict,
    chapter: dict,
    scene_card: dict,
    prev_summary: dict,
    budget: int,
    model: str,
    *,
    outline_sources: list,
    is_ch4: bool,
    fewshot_examples: str,
    extra_requirement: str,
    humanized: bool,
    reference_callback=None,
) -> str:
    def on_reference(payload: dict) -> None:
        if not reference_callback:
            return
        enriched = dict(payload or {})
        rag_payload = dict(runtime._LAST_RAG_TRACE or {})
        for key in ("rag_context", "final_context", "sys_prompt", "system_prompt", "user_prompt"):
            if enriched.get(key):
                rag_payload[key] = enriched.get(key)
        enriched["rag_payload"] = rag_payload
        reference_callback(enriched)

    return writing_generate_chapter(
        outline,
        blueprint,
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
        build_format_rules=lambda: writing_build_format_rules(get_format_value=runtime.cfgv),
        build_context_rules=lambda: writing_build_context_rules(get_format_value=runtime.cfgv),
        get_rag_bundle=runtime.get_rag_bundle,
        temperatures=runtime.TEMPS,
        outline_sources=outline_sources,
        is_ch4=is_ch4,
        fewshot_examples=fewshot_examples,
        extra_requirement=extra_requirement,
        humanized=humanized,
        reference_callback=on_reference if reference_callback else None,
    )


def chapter_reference_payload(chapter: dict, scene_card: dict, rag_payload: dict) -> dict:
    return io_chapter_reference_payload(chapter, scene_card, rag_payload)


def last_rag_trace() -> dict:
    return runtime._LAST_RAG_TRACE


def update_last_rag_trace(extra: dict) -> None:
    runtime._update_last_rag_trace(extra)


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


def has_low_signal_block(text: str) -> bool:
    return writing_has_low_signal_block(text, get_config=runtime.c)


def polish_low_signal(text: str, model: str) -> str:
    return writing_polish_low_signal(
        text,
        model,
        llm=runtime.llm,
        get_config=runtime.c,
        prompt_block=runtime.prompt_block,
        low_signal_extra_task=runtime.LOW_SIGNAL_EXTRA_TASK,
        temperatures=runtime.TEMPS,
    )


def polish(text: str, model: str) -> str:
    return writing_polish(
        text,
        model,
        llm=runtime.llm,
        get_config=runtime.c,
        prompt_block=runtime.prompt_block,
        temperatures=runtime.TEMPS,
    )


def polish_light(text: str, model: str) -> str:
    return writing_polish_light(
        text,
        model,
        llm=runtime.llm,
        get_config=runtime.c,
        prompt_block=runtime.prompt_block,
        temperatures=runtime.TEMPS,
    )


def collect_text_quality_issues(text: str) -> list[str]:
    return writing_collect_text_quality_issues(text, get_config=runtime.c)


def text_quality_threshold() -> int:
    return int((runtime.c("text_quality_control", {}) or {}).get("trigger_issue_count", 2) or 2)


def text_quality_max_delta() -> float:
    return float((runtime.c("text_quality_control", {}) or {}).get("max_delta_ratio", 0.22) or 0.22)


def polish_text_quality(text: str, model: str, issues: list[str]) -> str:
    return writing_polish_text_quality(
        text,
        model,
        llm=runtime.llm,
        get_config=runtime.c,
        temperatures=runtime.TEMPS,
        issues=issues,
    )


def gen_summary(text: str, model: str) -> dict:
    return writing_summarize_chapter(
        text,
        model,
        get_config=runtime.c,
        llm=runtime.llm,
        parse_json=runtime.parse_json,
        split_tag_text=runtime.split_tag_text,
        temperatures=runtime.TEMPS,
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


def save_blueprint_bundle(title: str, base_name: str, ts: str, blueprint: dict, plan: list[dict]) -> str:
    return io_save_blueprint_bundle(
        title,
        base_name,
        ts,
        blueprint,
        plan,
        blueprint_dir=runtime.BLUEPRINT_DIR,
    )


def save_reference_files(
    *,
    title: str,
    model: str,
    base_name: str,
    ts: str,
    outline_sources: list,
    chapter_refs: list[dict],
    blueprint: dict | None = None,
    chapter_plan: list[dict] | None = None,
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
        blueprint=blueprint,
        chapter_plan=chapter_plan,
        fewshot_sources=fewshot_sources,
        fewshot_examples=fewshot_examples,
    )
