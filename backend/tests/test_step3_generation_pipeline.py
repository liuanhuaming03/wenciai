from __future__ import annotations

import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
ENGINE_ROOT = PROJECT_ROOT / "novel-rewrite-engine"
for candidate in (BACKEND_DIR, PROJECT_ROOT, ENGINE_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from generators import generation_pipeline
from generators.writing import chapter_writer


def test_regenerate_chapter_retries_after_short_chapter(monkeypatch):
    calls: list[int] = []

    monkeypatch.setattr(generation_pipeline.runtime, "get_top_sources_from_outline", lambda _outline: [])
    monkeypatch.setattr(generation_pipeline.runtime, "build_bestseller_fewshot_examples", lambda _sources: ("", []))
    monkeypatch.setattr(generation_pipeline, "_chapter_retry_times", lambda: 2)

    def fake_generate_single_chapter(**kwargs):
        calls.append(int(kwargs["index"]))
        if len(calls) == 1:
            raise RuntimeError("第1章正文仅581字，低于最小要求800字")
        return {
            "chapter": 1,
            "stage": "",
            "stage_label": "",
            "plot": "剧情",
            "article_emotion": [],
            "reader_emotion": [],
            "pacing": "",
            "text": "补足后的正文",
            "word_count": 913,
            "checkpoint_path": "",
            "summary": {"last_lines": "尾句"},
            "story_memory": {},
            "chapter_contract": {},
            "memory_merge_report": {},
            "scene_card": {},
            "reference": {},
        }

    monkeypatch.setattr(generation_pipeline, "_generate_single_chapter", fake_generate_single_chapter)

    result = generation_pipeline.regenerate_chapter(
        outline="框架",
        title="测试小说",
        model="demo-model",
        plan=[{"chapter": 1, "plot": "剧情"}],
        chapter_no=1,
        previous_summary={},
        existing_chapters=[],
        extra_requirement="不少于800字",
    )

    assert len(calls) == 2
    assert result["word_count"] == 913
    assert result["text"] == "补足后的正文"


def test_raise_if_chapter_too_short_uses_runtime_minimum():
    try:
        generation_pipeline._raise_if_chapter_too_short(chapter_no=1, actual_chars=581, chapter_min=800)
    except RuntimeError as exc:
        assert "581字" in str(exc)
        assert "800字" in str(exc)
    else:
        raise AssertionError("expected RuntimeError for too-short chapter")


def test_pad_short_chapter_keeps_extending_until_minimum():
    prompts: list[str] = []

    def fake_llm(_sys_prompt, user_prompt, **_kwargs):
        prompts.append(user_prompt)
        return "补写内容" * 80

    result = chapter_writer._pad_short_chapter(
        text="原文" * 120,
        chapter={"plot": "剧情推进", "hook": "钩子", "emotion": "紧张"},
        chapter_min=800,
        model="demo-model",
        sys_prompt="system",
        llm=fake_llm,
        get_config=lambda key, default=None: "请继续补写 {add} 字\n{tail}" if key == "global_pad_prompt" else default,
        temperatures={"global_pad": 0.6},
    )

    assert chapter_writer._count_chars(result) >= 800
    assert prompts
