#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple
from openpyxl import Workbook


def clean_text(value: str) -> str:
    return re.sub(r"\s+", "", value or "")


def is_placeholder(value: str) -> bool:
    v = clean_text(value)
    return v in {"", "无", "暂无", "N/A", "NA", "null", "None"}


def text_len(value: str) -> int:
    return len(clean_text(value))


def extract_field(text: str, field_name: str) -> str:
    # Prefer bracket style fields like 【核心冲突】：...
    patterns = [
        rf"【{re.escape(field_name)}】\s*[:：]\s*(.+)",
        rf"^\s*{re.escape(field_name)}\s*[:：]\s*(.+)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, flags=re.MULTILINE)
        if m:
            return m.group(1).strip()
    # Fallback for section style:
    # 【五、一句话卖点】
    # xxxxx
    section_match = re.search(
        rf"【[^】]*{re.escape(field_name)}[^】]*】\s*\n(.+)",
        text,
        flags=re.MULTILINE,
    )
    if section_match:
        return section_match.group(1).strip()
    return ""


def extract_section(text: str, start: str, end: str) -> str:
    pattern = rf"{re.escape(start)}(.*?){re.escape(end)}"
    m = re.search(pattern, text, flags=re.DOTALL)
    if m:
        return m.group(1)
    return ""


def parse_chapter_plots(text: str) -> Dict[int, str]:
    # Match "第X章： ... - 剧情：..."
    pattern = re.compile(
        r"第\s*(\d+)\s*章\s*[:：](.*?)-\s*剧情\s*[:：]\s*(.+?)(?=\n\s*-\s*文章情绪|\n\s*第\s*\d+\s*章\s*[:：]|\Z)",
        flags=re.DOTALL,
    )
    chapters: Dict[int, str] = {}
    for m in pattern.finditer(text):
        idx = int(m.group(1))
        plot = m.group(3).strip()
        chapters[idx] = plot
    return chapters


def has_valid_character_bio(text: str) -> bool:
    section = extract_section(text, "【六、人物小传】", "【七、小说大纲】")
    if not section:
        return False

    tags = re.findall(r"标签\s*[:：]\s*(.+)", section)
    traits = re.findall(r"性格\s*[:：]\s*(.+)", section)
    experiences = re.findall(r"关键经历\s*[:：]\s*(.+)", section)

    valid_tags = any(not is_placeholder(v) for v in tags)
    valid_traits = any(not is_placeholder(v) for v in traits)
    valid_exps = any(not is_placeholder(v) for v in experiences)
    return valid_tags and valid_traits and valid_exps


@dataclass
class QCResult:
    filename: str
    status: str
    reasons: List[str]
    review_flag: bool = False


def qc_part1(
    text: str,
    filename: str,
    min_qualified_chapters: int = 8,
    review_invalid_threshold: int = 2,
    reject_invalid_threshold: int = 5,
) -> QCResult:
    reasons: List[str] = []
    review_flag = False

    chapters = parse_chapter_plots(text)
    qualified_chapters = 0
    invalid_chapters = 0
    plot_none_count = 0

    for i in range(1, 11):
        plot = chapters.get(i, "")
        if is_placeholder(plot):
            plot_none_count += 1
            invalid_chapters += 1
            continue
        if text_len(plot) > 20:
            qualified_chapters += 1
        else:
            invalid_chapters += 1

    if plot_none_count == 10:
        reasons.append("10章剧情均为无（兜底失败）")

    if qualified_chapters < min_qualified_chapters:
        reasons.append(
            f"有效剧情章节不足（{qualified_chapters}/10，<{min_qualified_chapters}）"
        )

    if invalid_chapters > reject_invalid_threshold:
        reasons.append(f"剧情不合格章节过多（{invalid_chapters}/10，>{reject_invalid_threshold}）")
    elif invalid_chapters > review_invalid_threshold:
        review_flag = True
        reasons.append(f"剧情不合格章节需人工复核（{invalid_chapters}/10，>{review_invalid_threshold}）")

    core_conflict = extract_field(text, "核心冲突")
    if is_placeholder(core_conflict) or text_len(core_conflict) <= 15:
        reasons.append("核心冲突缺失或长度不足（<=15字）")

    one_liner = extract_field(text, "一句话卖点")
    if is_placeholder(one_liner) or text_len(one_liner) <= 10:
        reasons.append("一句话卖点缺失或长度不足（<=10字）")

    if not has_valid_character_bio(text):
        reasons.append("人物小传缺失有效标签/性格/关键经历")

    hard_fail = any(
        r
        for r in reasons
        if "人工复核" not in r
    )
    status = "rejected" if hard_fail else "kept"
    return QCResult(filename=filename, status=status, reasons=reasons, review_flag=review_flag)


def qc_part2(text: str, filename: str) -> QCResult:
    reasons: List[str] = []

    worldview = re.search(r"【一、世界观】\s*\n(.+)", text)
    worldview_text = worldview.group(1).strip() if worldview else ""
    if is_placeholder(worldview_text):
        reasons.append("世界观为无")

    core_conflict = extract_field(text, "核心冲突")
    if is_placeholder(core_conflict):
        reasons.append("核心冲突为无（快速过滤）")
    elif text_len(core_conflict) <= 10:
        reasons.append("核心冲突长度不足（<=10字）")

    mainline = extract_field(text, "主线事件")
    if is_placeholder(mainline):
        reasons.append("主线事件为无")
    elif mainline.count("->") < 2:
        reasons.append("主线事件转折节点不足（'->' < 2）")

    chapters = parse_chapter_plots(text)
    non_none_chapters = 0
    for i in range(1, 11):
        plot = chapters.get(i, "")
        if not is_placeholder(plot):
            non_none_chapters += 1
    if non_none_chapters < 6:
        reasons.append(f"章节剧情非无数量不足（{non_none_chapters}/10，<6）")

    status = "rejected" if reasons else "kept"
    return QCResult(filename=filename, status=status, reasons=reasons, review_flag=False)


def ensure_clean_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for p in path.glob("*.txt"):
        p.unlink()


def copy_result_files(
    source_dir: Path,
    results: List[QCResult],
    passed_dir: Path,
    rejected_dir: Path,
) -> None:
    ensure_clean_dir(passed_dir)
    ensure_clean_dir(rejected_dir)
    for item in results:
        src = source_dir / item.filename
        dst = (passed_dir if item.status == "kept" else rejected_dir) / item.filename
        if src.exists():
            shutil.copy2(src, dst)


def write_log(path: Path, results: List[QCResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "status", "review_flag", "reasons"])
        for r in sorted(results, key=lambda x: x.filename):
            writer.writerow(
                [
                    r.filename,
                    r.status,
                    "yes" if r.review_flag else "no",
                    " | ".join(r.reasons) if r.reasons else "",
                ]
            )


def summarize(results: List[QCResult]) -> Dict[str, int]:
    total = len(results)
    kept = sum(1 for r in results if r.status == "kept")
    rejected = total - kept
    review = sum(1 for r in results if r.review_flag and r.status == "kept")
    return {"total": total, "kept": kept, "rejected": rejected, "review": review}


def run_part(source_dir: Path, qc_fn) -> Tuple[List[QCResult], Dict[str, int]]:
    files = sorted(p for p in source_dir.glob("*.txt") if p.is_file())
    results: List[QCResult] = []
    for p in files:
        text = p.read_text(encoding="utf-8", errors="ignore")
        results.append(qc_fn(text, p.name))
    return results, summarize(results)


def write_summary(
    path: Path,
    part1_summary: Dict[str, int],
    part2_summary: Dict[str, int],
    part1_path: Path,
    part2_path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        f.write("Phase 0 质检汇总\n")
        f.write("================\n\n")
        f.write("Part1（爆款梗概拆解）\n")
        f.write(f"- 总文件数: {part1_summary['total']}\n")
        f.write(f"- 保留: {part1_summary['kept']}\n")
        f.write(f"- 剔除: {part1_summary['rejected']}\n")
        f.write(f"- 待人工复核: {part1_summary['review']}\n")
        f.write(
            f"- 保留率: {part1_summary['kept'] / part1_summary['total'] * 100:.2f}%\n"
            if part1_summary["total"] else "- 保留率: 0.00%\n"
        )
        f.write(f"- 输入目录: {part1_path}\n\n")
        f.write("Part2（世界观迁移梗概）\n")
        f.write(f"- 总文件数: {part2_summary['total']}\n")
        f.write(f"- 保留: {part2_summary['kept']}\n")
        f.write(f"- 剔除: {part2_summary['rejected']}\n")
        f.write(f"- 保留率: {part2_summary['kept'] / part2_summary['total'] * 100:.2f}%\n" if part2_summary["total"] else "- 保留率: 0.00%\n")
        f.write(f"- 输入目录: {part2_path}\n")


def write_excel_report(
    path: Path,
    part1_results: List[QCResult],
    part2_results: List[QCResult],
    part1_summary: Dict[str, int],
    part2_summary: Dict[str, int],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    ws_summary = wb.active
    ws_summary.title = "summary"
    ws_summary.append(["part", "total", "kept", "rejected", "review", "keep_rate"])
    ws_summary.append(
        [
            "part1",
            part1_summary["total"],
            part1_summary["kept"],
            part1_summary["rejected"],
            part1_summary["review"],
            round(part1_summary["kept"] / part1_summary["total"] if part1_summary["total"] else 0, 4),
        ]
    )
    ws_summary.append(
        [
            "part2",
            part2_summary["total"],
            part2_summary["kept"],
            part2_summary["rejected"],
            0,
            round(part2_summary["kept"] / part2_summary["total"] if part2_summary["total"] else 0, 4),
        ]
    )

    def write_detail_sheet(name: str, rows: List[QCResult]) -> None:
        ws = wb.create_sheet(name)
        ws.append(["filename", "status", "review_flag", "reasons"])
        for r in sorted(rows, key=lambda x: x.filename):
            ws.append(
                [
                    r.filename,
                    r.status,
                    "yes" if r.review_flag else "no",
                    " | ".join(r.reasons) if r.reasons else "",
                ]
            )

    write_detail_sheet("part1_detail", part1_results)
    write_detail_sheet("part2_detail", part2_results)
    wb.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 0 outline QC for part1/part2")
    parser.add_argument("--root", default="data/outline", help="Outline root directory")
    parser.add_argument("--report-dir", default="system/outputs/phase0_qc", help="Report output directory")
    parser.add_argument(
        "--part1-min-qualified-chapters",
        type=int,
        default=8,
        help="Part1 minimum number of valid chapter plots (non-placeholder and >20 chars).",
    )
    parser.add_argument(
        "--part1-review-invalid-threshold",
        type=int,
        default=2,
        help="Part1 invalid chapter count above this threshold is flagged for manual review.",
    )
    parser.add_argument(
        "--part1-reject-invalid-threshold",
        type=int,
        default=5,
        help="Part1 invalid chapter count above this threshold is directly rejected.",
    )
    args = parser.parse_args()

    outline_root = Path(args.root)
    report_dir = Path(args.report_dir)

    part1_source = outline_root / "part1_output_outlines"
    part2_source = outline_root / "part2_output_outlines"

    part1_passed = outline_root / "part1_qc_passed"
    part1_rejected = outline_root / "part1_rejected"
    part2_passed = outline_root / "part2_qc_passed"
    part2_rejected = outline_root / "part2_rejected"

    def qc_part1_bound(text: str, filename: str) -> QCResult:
        return qc_part1(
            text=text,
            filename=filename,
            min_qualified_chapters=args.part1_min_qualified_chapters,
            review_invalid_threshold=args.part1_review_invalid_threshold,
            reject_invalid_threshold=args.part1_reject_invalid_threshold,
        )

    part1_results, part1_summary = run_part(part1_source, qc_part1_bound)
    part2_results, part2_summary = run_part(part2_source, qc_part2)

    copy_result_files(part1_source, part1_results, part1_passed, part1_rejected)
    copy_result_files(part2_source, part2_results, part2_passed, part2_rejected)

    write_log(report_dir / "part1_qc_log.csv", part1_results)
    write_log(report_dir / "part2_qc_log.csv", part2_results)
    write_summary(
        report_dir / "phase0_summary.txt",
        part1_summary,
        part2_summary,
        part1_source,
        part2_source,
    )
    write_excel_report(
        report_dir / "phase0_qc_report.xlsx",
        part1_results,
        part2_results,
        part1_summary,
        part2_summary,
    )

    print("Phase0 QC done.")
    print(f"Part1: total={part1_summary['total']} kept={part1_summary['kept']} rejected={part1_summary['rejected']} review={part1_summary['review']}")
    print(f"Part2: total={part2_summary['total']} kept={part2_summary['kept']} rejected={part2_summary['rejected']}")
    print(f"Reports: {report_dir}")


if __name__ == "__main__":
    main()
