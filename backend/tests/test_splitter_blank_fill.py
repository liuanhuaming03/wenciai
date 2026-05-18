from __future__ import annotations

import json
import urllib.error
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.splitter import novel_splitter


def test_scan_blank_fields_only_tracks_high_risk_fields():
    parsed_result = """
【一、世界观】
无

【三、故事背景】
无信息

【六、人物小传】
（刘素芬）
【最终结局】：无
【开场冲突】：不明
【性格】：无信息
【标签】：无
【人物关系】：未提及
""".strip()

    blanks = novel_splitter.scan_blank_fields(parsed_result)

    assert blanks == [
        {"field": "世界观", "raw_line": "【一、世界观】 -> 无"},
        {"field": "故事背景", "raw_line": "【三、故事背景】 -> 无信息"},
        {"field": "最终结局", "raw_line": "【最终结局】：无"},
        {"field": "开场冲突", "raw_line": "【开场冲突】：不明"},
        {"field": "性格", "raw_line": "【性格】：无信息"},
        {"field": "人物关系", "raw_line": "【人物关系】：未提及"},
    ]


def test_prompt_rules_require_final_outcome_for_all_core_characters():
    assert "所有核心人物都要填写【最终结局】" in novel_splitter.PROMPT_RULES


def test_call_model_with_messages_retries_timeout_errors(monkeypatch):
    attempts = {"count": 0}

    class _DummyResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"content": "【一、世界观】\n现实世界"}}]},
                ensure_ascii=False,
            ).encode("utf-8")

    def fake_urlopen(request, timeout=0, context=None):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise urllib.error.URLError(TimeoutError("The read operation timed out"))
        return _DummyResponse()

    monkeypatch.setattr(novel_splitter.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(novel_splitter, "HAS_TQDM", False)
    monkeypatch.setattr(novel_splitter.time, "sleep", lambda _seconds: None)

    result = novel_splitter.call_model_with_messages(
        config=novel_splitter.SplitConfig(
            api_key="demo",
            base_url="https://example.com/v1",
            model="demo-model",
            temperature=0.2,
            max_tokens=4000,
        ),
        messages=[{"role": "user", "content": "测试"}],
    )

    assert attempts["count"] == 3
    assert "现实世界" in result


def test_prompt_rules_keep_audience_genre_and_core_scene_fields():
    assert "【男/女频】" in novel_splitter.PROMPT_RULES
    assert "【题材】" in novel_splitter.PROMPT_RULES
    assert "【核心冲突场景】" in novel_splitter.PROMPT_RULES


def test_post_process_remove_blanks_replaces_placeholder_values(monkeypatch):
    parsed_result = """
【六、人物小传】
（刘素芬）
【最终结局】：无
【性格】：无信息
""".strip()

    def fake_fill(config, original_text, current_result, blank_fields, use_openai_lib=False):
        assert original_text == "原文正文"
        assert [item["field"] for item in blank_fields] == ["最终结局", "性格"]
        return "\n".join(
            [
                "【最终结局】：在离婚官司结束后继续作为周敏的支持者存在。",
                "【性格】：专业冷静，愿意在关键时刻替朋友出头。",
            ]
        )

    monkeypatch.setattr(novel_splitter, "fill_missing_fields", fake_fill)

    cleaned = novel_splitter.post_process_remove_blanks(
        config=novel_splitter.SplitConfig(
            api_key="demo",
            base_url="https://example.com/v1",
            model="demo-model",
            temperature=0.2,
            max_tokens=4000,
        ),
        original_text="原文正文",
        parsed_result=parsed_result,
    )

    assert "【最终结局】：无" not in cleaned
    assert "【性格】：无信息" not in cleaned
    assert "【最终结局】：在离婚官司结束后继续作为周敏的支持者存在。" in cleaned
    assert "【性格】：专业冷静，愿意在关键时刻替朋友出头。" in cleaned


def test_generate_split_result_runs_blank_fill_after_outline_checks(monkeypatch):
    raw_result = "【六、人物小传】\n【最终结局】：无"

    monkeypatch.setattr(novel_splitter, "call_openai_compatible_api", lambda config, novel_text, retry_feedback="", corpus_mode=False: raw_result)
    monkeypatch.setattr(novel_splitter, "extract_original_chapters", lambda novel_text: [])
    monkeypatch.setattr(novel_splitter, "detect_chapter_alignment_issues", lambda result, chapters: [])
    monkeypatch.setattr(novel_splitter, "detect_plot_detail_issues", lambda result: [])

    def fake_post_process(config, original_text, parsed_result, use_openai_lib=False):
        assert parsed_result == raw_result
        return "【六、人物小传】\n【最终结局】：全文未交代明确归宿，于故事尾声淡出。"

    monkeypatch.setattr(novel_splitter, "post_process_remove_blanks", fake_post_process)

    result = novel_splitter.generate_split_result(
        novel_splitter.SplitConfig(
            api_key="demo",
            base_url="https://example.com/v1",
            model="demo-model",
            temperature=0.2,
            max_tokens=4000,
        ),
        "测试小说正文",
    )

    assert result == "【六、人物小传】\n【最终结局】：全文未交代明确归宿，于故事尾声淡出。"


def test_corpus_mode_prompt_preserves_source_chapter_count(monkeypatch):
    monkeypatch.setattr(
        novel_splitter,
        "extract_original_chapters",
        lambda novel_text: [
            {"number": 1, "title": "第一章", "content": "第一章内容"},
            {"number": 2, "title": "第二章", "content": "第二章内容"},
            {"number": 3, "title": "第三章", "content": "第三章内容"},
        ],
    )
    monkeypatch.setattr(novel_splitter, "build_chapter_anchor_snippets", lambda text: [text])

    messages = novel_splitter.build_messages("测试正文", corpus_mode=True)
    joined = "\n".join(item["content"] for item in messages)

    assert "必须输出 3 章" in joined
    assert "不得补齐为10章" in joined
    assert "章节数必须等于原文实际章节数" in joined


def test_rewrite_outline_chapters_individually_only_rewrites_problem_chapters(monkeypatch):
    base_result = (
        "【八、小说大纲】\n"
        "第一阶段：铺垫\n\n"
        "第1章：\n- 剧情：第一章原始摘要。\n- 文章情绪：压抑\n- 读者情绪：好奇\n- 本章节奏：快\n\n"
        "第2章：\n- 剧情：第二章原始摘要。\n- 文章情绪：压抑\n- 读者情绪：愤怒\n- 本章节奏：快\n\n"
        "第3章：\n- 剧情：第三章原始摘要。\n- 文章情绪：紧绷\n- 读者情绪：期待\n- 本章节奏：快\n\n"
        "第二阶段：升级\n\n"
        "第4章：\n- 剧情：第四章原始摘要。\n- 文章情绪：紧张\n- 读者情绪：期待\n- 本章节奏：快\n\n"
        "第5章：\n- 剧情：第五章原始摘要。\n- 文章情绪：紧张\n- 读者情绪：期待\n- 本章节奏：快\n\n"
        "第6章：\n- 剧情：第六章原始摘要。\n- 文章情绪：紧张\n- 读者情绪：期待\n- 本章节奏：快\n\n"
        "第三阶段：反转\n\n"
        "第7章：\n- 剧情：第七章原始摘要。\n- 文章情绪：爆发\n- 读者情绪：期待\n- 本章节奏：快\n\n"
        "第8章：\n- 剧情：第八章原始摘要。\n- 文章情绪：爆发\n- 读者情绪：期待\n- 本章节奏：快\n\n"
        "第四阶段：收束\n\n"
        "第9章：\n- 剧情：第九章原始摘要。\n- 文章情绪：回落\n- 读者情绪：满足\n- 本章节奏：中\n\n"
        "第10章：\n- 剧情：第十章原始摘要。\n- 文章情绪：释然\n- 读者情绪：满足\n- 本章节奏：慢\n"
    )
    original_chapters = [
        {"number": chapter_num, "title": f"第{chapter_num}章", "content": f"原文第{chapter_num}章正文"}
        for chapter_num in range(1, 11)
    ]
    rewrite_calls: list[int] = []

    monkeypatch.setattr(
        novel_splitter,
        "find_problematic_outline_chapters",
        lambda result_text, chapter_map: {2: ["剧情过短"], 7: ["剧情与原文第7章不对齐"]},
        raising=False,
    )
    monkeypatch.setattr(
        novel_splitter,
        "evaluate_outline_chapter_issues",
        lambda block_text, chapter_num, chapter_map: [] if "修正版剧情" in block_text else ["未修正"],
    )

    def fake_build_single_chapter_messages(**kwargs):
        return [{"role": "user", "content": f"rewrite:{kwargs['chapter_num']}"}]

    def fake_call_model_with_messages(config, messages, use_openai_lib=False, progress_desc=""):
        chapter_num = int(messages[0]["content"].split(":")[1])
        rewrite_calls.append(chapter_num)
        return (
            f"第{chapter_num}章：\n"
            f"- 剧情：这是第{chapter_num}章的修正版剧情，先交代人物所处场景和当下处境，再写清楚冲突如何被触发、人物怎样应对、局面发生了什么变化，最后落到本章的结果与尾钩，整体只围绕这一章推进，不借用其他章节事件。\n"
            "- 文章情绪：紧张\n"
            "- 读者情绪：期待\n"
            "- 本章节奏：快"
        )

    monkeypatch.setattr(novel_splitter, "build_single_chapter_messages", fake_build_single_chapter_messages)
    monkeypatch.setattr(novel_splitter, "call_model_with_messages", fake_call_model_with_messages)

    rebuilt = novel_splitter.rewrite_outline_chapters_individually(
        config=novel_splitter.SplitConfig(
            api_key="demo",
            base_url="https://example.com/v1",
            model="demo-model",
            temperature=0.2,
            max_tokens=4000,
        ),
        base_result=base_result,
        original_chapters=original_chapters,
    )

    assert rewrite_calls == [2, 7]
    assert "第1章：\n- 剧情：第一章原始摘要。" in rebuilt
    assert "第2章：\n- 剧情：这是第2章的修正版剧情" in rebuilt
    assert "第7章：\n- 剧情：这是第7章的修正版剧情" in rebuilt
    assert "第10章：\n- 剧情：第十章原始摘要。" in rebuilt


def test_generate_split_result_prints_stats_summary(monkeypatch, capsys):
    monkeypatch.setattr(novel_splitter, "call_openai_compatible_api", lambda config, novel_text, retry_feedback="", corpus_mode=False: "【七、小说大纲】\nok")
    monkeypatch.setattr(novel_splitter, "extract_original_chapters", lambda novel_text: [])
    monkeypatch.setattr(novel_splitter, "detect_chapter_alignment_issues", lambda result, chapters: [])
    monkeypatch.setattr(novel_splitter, "detect_plot_detail_issues", lambda result: [])
    monkeypatch.setattr(novel_splitter, "post_process_remove_blanks", lambda config, original_text, parsed_result, use_openai_lib=False: parsed_result)

    result = novel_splitter.generate_split_result(
        novel_splitter.SplitConfig(
            api_key="demo",
            base_url="https://example.com/v1",
            model="demo-model",
            temperature=0.2,
            max_tokens=4000,
        ),
        "测试小说正文",
    )

    out = capsys.readouterr().out
    assert result == "【七、小说大纲】\nok"
    assert "[拆解统计]" in out
    assert "总API调用" in out
