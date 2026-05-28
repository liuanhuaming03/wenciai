#!/usr/bin/env python3
"""Archived: not used by current generation chain."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scorer.local_extract_features import extract_features, normalize_text, split_paragraphs, split_sentences


RESULT_DIR = ROOT / "data" / "output" / "generated_novels" / "result"
REFERENCE_DIR = ROOT / "data" / "output" / "generated_novels" / "references"
DEFAULT_BASELINE = ROOT / "data" / "output" / "analysis" / "bestseller_profile_report.json"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "output" / "analysis"

OPENING_SIMILARITY_THRESHOLD = 0.55
BEAT_OVERLAP_THRESHOLD = 0.12
LOW_FEATURE_CLOSE_THRESHOLD = 0.55
SHORT_OPENING_HOOK_HINTS = ("离婚", "怀孕", "背叛", "羞辱", "证据", "报警", "白月光", "钱", "孩子", "婆婆", "工资", "年终奖", "监控", "截图")
FUTURE_LEAK_HINTS = ("结局", "判决", "坐牢", "多年后", "后来", "最终", "彻底完了", "真相全部", "全部证据")
EMPTY_SCENE_HINTS = ("推进", "冲突", "情绪", "反转", "铺垫", "交代", "升级")
ACTION_CHAIN_RE = re.compile(r"(我[起走拿打看开关进出回转][^。！？!?]{0,8}[。！？!?]\s*){3,}")


def safe_read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def latest_file(directory: Path, pattern: str) -> Path | None:
    files = sorted(directory.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def find_reference_for_text(text_path: Path) -> Path | None:
    stem = text_path.stem
    if stem.endswith("_intro"):
        stem = stem[:-6]
    exact = REFERENCE_DIR / f"{stem}_references.json"
    if exact.exists():
        return exact
    candidates = sorted(REFERENCE_DIR.glob(f"{stem}*_references.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    if candidates:
        return candidates[0]
    prefix = re.sub(r"_\d{8}_\d{6}$", "", stem)
    candidates = sorted(REFERENCE_DIR.glob(f"{prefix}*_references.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def text_ngrams(text: str, n: int = 2) -> set[str]:
    clean = normalize_text(text)
    return {clean[idx: idx + n] for idx in range(max(0, len(clean) - n + 1)) if len(clean[idx: idx + n]) == n}


def similarity(left: str, right: str) -> float:
    a = text_ngrams(left)
    b = text_ngrams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / max(min(len(a), len(b)), 1)


def important_terms(text: str) -> set[str]:
    terms = set(re.findall(r"[\u4e00-\u9fff]{2,4}", str(text or "")))
    return {term for term in terms if term not in EMPTY_SCENE_HINTS}


def beat_overlap(beat: str, answer: str) -> float:
    terms = important_terms(beat)
    if not terms:
        return 0.0
    hits = sum(1 for term in terms if term in answer)
    return hits / len(terms)


def first_nonempty_paragraph(text: str) -> str:
    paragraphs = split_paragraphs(text)
    return paragraphs[0] if paragraphs else str(text or "")[:120]


def last_nonempty_paragraph(text: str) -> str:
    paragraphs = split_paragraphs(text)
    return paragraphs[-1] if paragraphs else str(text or "")[-120:]


def chapter_answer(chapter_ref: dict[str, Any]) -> str:
    return str(chapter_ref.get("model_answer") or chapter_ref.get("text") or "")


def extract_rag_sources(chapter_ref: dict[str, Any]) -> list[str]:
    counter: Counter[str] = Counter()
    per_source = chapter_ref.get("per_source") or {}
    if isinstance(per_source, dict):
        for source, value in per_source.items():
            try:
                counter[str(source)] += int(value)
            except Exception:
                counter[str(source)] += 1
    for item in chapter_ref.get("group_items") or []:
        if not isinstance(item, dict):
            continue
        source = item.get("source") or item.get("title")
        if source:
            counter[str(source)] += 1
    return [source for source, _ in counter.most_common(5)]


def compare_to_baseline(features: dict[str, Any], baseline_path: Path | None) -> list[dict[str, Any]]:
    if not baseline_path or not baseline_path.exists():
        return []
    baseline = safe_read_json(baseline_path)
    feature_baseline = baseline.get("feature_baseline") or {}
    rows: list[dict[str, Any]] = []
    for key, stat in feature_baseline.items():
        if key not in features or not isinstance(stat, dict):
            continue
        value = float(features.get(key) or 0.0)
        center = float(stat.get("p50") or 0.0)
        spread = max(float(stat.get("p75") or 0.0) - float(stat.get("p25") or 0.0), 1e-6)
        closeness = max(0.0, min(1.0, 1.0 - abs(value - center) / (spread * 2.0)))
        rows.append({"feature": key, "value": value, "baseline_p50": center, "closeness": closeness})
    return sorted(rows, key=lambda item: float(item["closeness"]))


def diagnose_chapter(chapter_ref: dict[str, Any], previous_opening: str = "") -> dict[str, Any]:
    answer = chapter_answer(chapter_ref)
    scene_card = chapter_ref.get("scene_card") or {}
    opening = str(scene_card.get("opening") or "")
    first_para = first_nonempty_paragraph(answer)
    last_para = last_nonempty_paragraph(answer)
    beats = scene_card.get("beats") or []
    beat_rows = []
    for idx, beat in enumerate(beats, start=1):
        if not isinstance(beat, dict):
            continue
        beat_text = " ".join(str(beat.get(key) or "") for key in ("beat", "dialogue_trigger", "physical_detail", "consequence", "hook"))
        overlap = beat_overlap(beat_text, answer)
        beat_rows.append({"index": idx, "overlap": overlap, "beat": str(beat.get("beat") or "")[:80]})
    issues: list[str] = []
    opening_hook_hits = sum(first_para[:220].count(word) for word in SHORT_OPENING_HOOK_HINTS)
    if previous_opening and similarity(first_para[:120], previous_opening[:120]) >= OPENING_SIMILARITY_THRESHOLD:
        issues.append("开头同质")
    if opening and similarity(opening, first_para[:160]) < 0.10:
        issues.append("正文开头未明显落实场景卡 opening")
    if opening_hook_hits <= 0:
        issues.append("正文开头强刺激不足")
    if any(word in str(chapter_ref.get("plot") or "") for word in FUTURE_LEAK_HINTS) and int(chapter_ref.get("chapter") or 0) <= 6:
        issues.append("章节计划疑似提前写后文结果")
    if beat_rows and sum(1 for row in beat_rows if float(row["overlap"]) < BEAT_OVERLAP_THRESHOLD) >= max(1, len(beat_rows) // 2):
        issues.append("正文对 beats 落实不足")
    if ACTION_CHAIN_RE.search(answer):
        issues.append("疑似动作流水账")
    quality_issues = chapter_ref.get("quality_issues") or []
    if quality_issues:
        issues.append("文本质检有问题")
    if not extract_rag_sources(chapter_ref):
        issues.append("RAG 来源为空或 trace 不完整")
    return {
        "chapter": chapter_ref.get("chapter"),
        "function": chapter_ref.get("function") or chapter_ref.get("chapter_function"),
        "plot": chapter_ref.get("plot"),
        "scene_opening": opening,
        "first_paragraph": first_para[:180],
        "last_paragraph": last_para[:180],
        "opening_similarity_to_previous": similarity(first_para[:120], previous_opening[:120]) if previous_opening else 0.0,
        "opening_hook_hits": opening_hook_hits,
        "beat_execution": beat_rows,
        "rag_sources": extract_rag_sources(chapter_ref),
        "quality_issue_count": len(quality_issues) if isinstance(quality_issues, list) else 0,
        "issues": issues,
    }


def build_report(text_path: Path, reference_path: Path | None, baseline_path: Path | None) -> dict[str, Any]:
    text = text_path.read_text(encoding="utf-8", errors="ignore")
    features = extract_features(text, characters=[])
    chapters: list[dict[str, Any]] = []
    source_reference: dict[str, Any] = {}
    if reference_path and reference_path.exists():
        source_reference = safe_read_json(reference_path)
        previous_opening = ""
        for chapter_ref in source_reference.get("chapters") or []:
            row = diagnose_chapter(chapter_ref, previous_opening=previous_opening)
            chapters.append(row)
            previous_opening = row["first_paragraph"]
    baseline_rows = compare_to_baseline(features, baseline_path)
    weak_features = [row for row in baseline_rows if float(row["closeness"]) < LOW_FEATURE_CLOSE_THRESHOLD][:6]
    issue_counter: Counter[str] = Counter(issue for chapter in chapters for issue in chapter.get("issues", []))
    return {
        "version": "generation_diagnosis_v1",
        "text_path": str(text_path),
        "reference_path": str(reference_path) if reference_path else "",
        "baseline_path": str(baseline_path) if baseline_path else "",
        "title": source_reference.get("title") or text_path.stem,
        "features": features,
        "weak_features_vs_baseline": weak_features,
        "issue_summary": dict(issue_counter.most_common()),
        "chapters": chapters,
        "recommendations": recommend_next_actions(issue_counter, weak_features),
    }


def recommend_next_actions(issue_counter: Counter[str], weak_features: list[dict[str, Any]]) -> list[str]:
    recs: list[str] = []
    if issue_counter.get("章节计划疑似提前写后文结果", 0):
        recs.append("优先检查 chapter_plan：把后文章节才兑现的判决、真相、最终惩罚改回模糊伏笔。")
    if issue_counter.get("开头同质", 0) or issue_counter.get("正文开头强刺激不足", 0):
        recs.append("优先检查 scene_card.opening：每章开头应换不同触发源，如证据、对峙、电话、现场动作。")
    if issue_counter.get("正文对 beats 落实不足", 0):
        recs.append("检查正文生成阶段：场景卡 beats 已有信息，但正文没有落地动作、后果或对话触发。")
    if issue_counter.get("RAG 来源为空或 trace 不完整", 0):
        recs.append("检查 RAG trace：确认 reference JSON 是否包含 group_items/per_source，必要时看 rag-debug。")
    weak_names = {row["feature"] for row in weak_features}
    if "I1_fact_anchor_density" in weak_names:
        recs.append("事实锚点低：后续应增加证据、金额、身份、记录等可验证信息，但不要超出第一人称知情边界。")
    if "S02_ending_hook_strength" in weak_names:
        recs.append("章尾悬念弱：优先改章尾钩子，不要用总结收束代替未解决信息。")
    if "P08_top10_repeat_ratio" in weak_names:
        recs.append("重复率偏离：检查同一动作、同一情绪词、同一开头句式是否反复出现。")
    return recs[:8] or ["当前诊断没有明显单点故障，建议结合人工阅读重点看爽点兑现和人物动机。"]


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# 生成结果诊断报告",
        "",
        f"- 标题：`{report['title']}`",
        f"- 正文：`{report['text_path']}`",
        f"- Reference：`{report['reference_path'] or '未提供'}`",
        "",
        "## 全书弱项",
        "",
    ]
    if report["weak_features_vs_baseline"]:
        lines.extend(["| 特征 | 实测 | 爆款P50 | 接近度 |", "| --- | ---: | ---: | ---: |"])
        for row in report["weak_features_vs_baseline"]:
            lines.append(f"| `{row['feature']}` | {row['value']:.4f} | {row['baseline_p50']:.4f} | {row['closeness']:.4f} |")
    elif report.get("baseline_path"):
        lines.append("- 已读取爆款基线，未发现接近度低于阈值的全书量化弱项。")
    else:
        lines.append("- 未提供爆款基线，跳过特征对比。")
    lines.extend(["", "## 问题汇总", ""])
    if report["issue_summary"]:
        for issue, count in report["issue_summary"].items():
            lines.append(f"- {issue}：{count}")
    else:
        lines.append("- 未发现规则层明显问题。")
    lines.extend(["", "## 每章诊断", "", "| 章 | 功能 | 问题 | RAG来源 | 开头预览 |", "| ---: | --- | --- | --- | --- |"])
    for chapter in report["chapters"]:
        issues = "、".join(chapter["issues"]) if chapter["issues"] else "无"
        sources = " / ".join(chapter["rag_sources"][:3]) if chapter["rag_sources"] else "无"
        opening = str(chapter["first_paragraph"]).replace("|", "｜")
        lines.append(f"| {chapter['chapter']} | {chapter.get('function') or ''} | {issues} | {sources} | {opening} |")
    lines.extend(["", "## 建议下一步", ""])
    for rec in report["recommendations"]:
        lines.append(f"- {rec}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnose why a generated novel is or is not close to bestseller style.")
    parser.add_argument("text", nargs="?", help="生成正文 txt；不传则使用最新 result txt")
    parser.add_argument("--reference", default="", help="对应 reference JSON；不传则按文件名自动匹配")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE), help="爆款基线 JSON，来自 analyze_bestseller_corpus.py")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="诊断报告输出目录")
    args = parser.parse_args()

    text_path = Path(args.text).expanduser() if args.text else latest_file(RESULT_DIR, "*.txt")
    if text_path is None:
        raise SystemExit(f"未找到生成正文：{RESULT_DIR}")
    if not text_path.is_absolute():
        text_path = ROOT / text_path
    reference_path = Path(args.reference).expanduser() if args.reference else find_reference_for_text(text_path)
    if reference_path and not reference_path.is_absolute():
        reference_path = ROOT / reference_path
    baseline_path = Path(args.baseline).expanduser() if args.baseline else None
    if baseline_path and not baseline_path.is_absolute():
        baseline_path = ROOT / baseline_path
    out_dir = Path(args.output_dir).expanduser()
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(text_path, reference_path, baseline_path)
    out_json = out_dir / f"{text_path.stem}_diagnosis.json"
    out_md = out_dir / f"{text_path.stem}_diagnosis.md"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(report, out_md)
    print(json.dumps({"json_report": str(out_json), "md_report": str(out_md), "issue_summary": report["issue_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
