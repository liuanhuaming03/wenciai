#!/usr/bin/env python3
"""Archived: not used by current generation chain."""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path


DEFAULT_STORAGE = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库")
DEFAULT_INPUT = DEFAULT_STORAGE / "tomato_all"
DEFAULT_OUTPUT = DEFAULT_STORAGE / "tomato_all_formatted_all"

SEP_RE = r"[=＝\-—_─]{8,}"
FAKE_HEADER_RE = re.compile(
    rf"^\s*(?:{SEP_RE})\s*\n\s*第\s*1\s*章\s*\n\s*(?:{SEP_RE})\s*\n*",
    re.MULTILINE,
)
SHORT_NUMERIC_HEADER_RE = re.compile(r"^\s*(?:\*\*\s*)?(\d{1,2})\s*(?:[.．、])?\s*(?:\*\*)?\s*$")
CN_CHAPTER_RE = re.compile(r"^\s*第\s*([一二三四五六七八九十百零两\d]+)\s*章\s*$")
STD_HEADER_RE = re.compile(r"^\s*第(\d{2})章\s*$")


def cn_to_int(text: str) -> int | None:
    s = str(text or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    mapping = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if s in mapping:
        return mapping[s]
    if len(s) == 2 and s[0] == "十" and s[1] in mapping:
        return 10 + mapping[s[1]]
    if len(s) == 2 and s[1] == "十" and s[0] in mapping:
        return mapping[s[0]] * 10
    if len(s) == 3 and s[1] == "十" and s[0] in mapping and s[2] in mapping:
        return mapping[s[0]] * 10 + mapping[s[2]]
    return None


def parse_chapter_number(line: str) -> int | None:
    s = str(line or "").strip()
    if not s:
        return None
    m = SHORT_NUMERIC_HEADER_RE.match(s)
    if m:
        return int(m.group(1))
    m = CN_CHAPTER_RE.match(s)
    if m:
        return cn_to_int(m.group(1))
    return None


def normalize_stage1(text: str) -> tuple[str, bool]:
    src = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized, count = FAKE_HEADER_RE.subn("", src, count=1)
    return normalized.lstrip("\n"), count > 0


def normalize_stage2(text: str) -> tuple[str, int]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    changed = 0
    for line in lines:
        chapter_no = parse_chapter_number(line)
        if chapter_no is None or chapter_no <= 0 or chapter_no > 99:
            out.append(line)
            continue
        normalized = f"第{chapter_no:02d}章"
        if line.strip() != normalized:
            changed += 1
        leading = re.match(r"^\s*", line).group(0)
        out.append(f"{leading}{normalized}")
    return "\n".join(out), changed


def analyze_text(file_name: str, text: str) -> dict[str, object]:
    lines = text.splitlines()
    headers: list[tuple[int, int, str]] = []
    nonempty_before_first = 0
    before_first = True
    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        match = STD_HEADER_RE.match(stripped)
        if match:
            headers.append((int(match.group(1)), lineno, stripped))
            before_first = False
            continue
        if before_first and stripped:
            nonempty_before_first += 1

    chapter_numbers = [num for num, _, _ in headers]
    unique_numbers = list(dict.fromkeys(chapter_numbers))
    duplicates = len(chapter_numbers) - len(set(chapter_numbers))
    is_strictly_increasing = all(chapter_numbers[i] < chapter_numbers[i + 1] for i in range(len(chapter_numbers) - 1))
    missing_numbers: list[int] = []
    is_contiguous = False
    if unique_numbers:
        expected = list(range(unique_numbers[0], unique_numbers[-1] + 1))
        missing_numbers = [num for num in expected if num not in set(unique_numbers)]
        is_contiguous = not missing_numbers and unique_numbers == expected

    anomaly_flags: list[str] = []
    if not headers:
        anomaly_flags.append("no_headers")
    if headers and nonempty_before_first > 8:
        anomaly_flags.append("long_intro")
    if duplicates > 0:
        anomaly_flags.append("duplicate_headers")
    if headers and not is_strictly_increasing:
        anomaly_flags.append("non_increasing")
    if headers and not is_contiguous:
        anomaly_flags.append("non_contiguous")
    if headers and unique_numbers[0] != 1:
        anomaly_flags.append("starts_not_1")

    return {
        "file_name": file_name,
        "chapter_count": len(headers),
        "unique_chapter_count": len(unique_numbers),
        "first_chapter": unique_numbers[0] if unique_numbers else "",
        "last_chapter": unique_numbers[-1] if unique_numbers else "",
        "is_contiguous": is_contiguous,
        "is_strictly_increasing": is_strictly_increasing,
        "duplicate_headers": duplicates,
        "missing_numbers": ",".join(str(num) for num in missing_numbers),
        "nonempty_lines_before_first_header": nonempty_before_first,
        "first_header_line_no": headers[0][1] if headers else "",
        "last_header_line_no": headers[-1][1] if headers else "",
        "header_preview": " | ".join(header for _, _, header in headers[:8]),
        "anomaly_flags": ";".join(anomaly_flags),
    }


def fix_single_chapter_text(text: str) -> tuple[str, bool]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    first_header_kept = False
    changed = False
    for line in lines:
        if STD_HEADER_RE.match(line.strip()):
            if not first_header_kept:
                leading = re.match(r"^\s*", line).group(0)
                out.append(f"{leading}第01章")
                first_header_kept = True
                if line.strip() != "第01章":
                    changed = True
            else:
                changed = True
            continue
        out.append(line)
    return "\n".join(out), changed


def write_report(output_dir: Path, summary: dict[str, object], stats_rows: list[dict[str, object]]) -> None:
    lines = [
        "# tomato_all 格式统一处理报告",
        "",
        f"- 输入目录：`{summary['input_dir']}`",
        f"- 输出目录：`{summary['output_dir']}`",
        f"- 文件总数：`{summary['total_files']}`",
        f"- 阶段1清理伪头文件数：`{summary['stage1_changed_files']}`",
        f"- 阶段2标准化章节头文件数：`{summary['stage2_changed_files']}`",
        f"- 阶段2标准化章节头总数：`{summary['stage2_changed_headers']}`",
        f"- 单章候选修正文件数：`{summary['single_chapter_fixed_files']}`",
        f"- 统计表异常标记文件数：`{summary['flagged_files']}`",
        "",
        "## 输出结构",
        "",
        "- `tomato_all/`：原始文件副本。",
        "- `tomato_all_single_chapter_fixed/`：最终格式统一后的可用文本。",
        "",
        "## 处理过程",
        "",
        "1. 复制原始 `tomato_all`，作为未改动备份。",
        "2. 在内存中删除每篇开头的伪统一章节壳，例如 `======================================== / 第1章 / ========================================`。",
        "3. 在内存中识别独占一行的章节标记，例如 `1`、`01`、`1.`、`1、`、`** 1.`、`第一章`、`第1章`。",
        "4. 将识别到的章节标记统一改成 `第01章`、`第02章` 这种格式。",
        "5. 对统计中只有 1-3 个章头的疑似单章文本，保留第一个章头为 `第01章`，删除后续误识别章头。",
        "6. 只写出最终文本，不保留中间态目录。",
        "",
        "## 异常样例",
        "",
    ]
    flagged = [row for row in stats_rows if row.get("anomaly_flags")]
    for row in flagged[:30]:
        lines.append(f"- `{row['file_name']}`：chapter_count={row['chapter_count']}，flags={row['anomaly_flags']}")
    (output_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Format tomato_all like model_romantic_novels_all.")
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="原始 tomato_all 目录")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出总目录")
    parser.add_argument("--overwrite", action="store_true", help="覆盖输出目录")
    args = parser.parse_args()

    input_dir = Path(args.input).expanduser()
    output_dir = Path(args.output).expanduser()
    if not input_dir.exists():
        raise SystemExit(f"输入目录不存在: {input_dir}")
    files = sorted(path for path in input_dir.glob("*.txt") if path.is_file())
    if not files:
        raise SystemExit(f"输入目录没有 txt 文件: {input_dir}")

    if output_dir.exists() and args.overwrite:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    raw_out = output_dir / "tomato_all"
    final_out = output_dir / "tomato_all_single_chapter_fixed"
    for directory in (raw_out, final_out):
        directory.mkdir(parents=True, exist_ok=True)

    stage1_changed = 0
    stage2_changed_files = 0
    stage2_changed_headers = 0
    staged_texts: dict[str, str] = {}
    stats_rows: list[dict[str, object]] = []
    for path in files:
        raw_text = path.read_text(encoding="utf-8", errors="ignore")
        shutil.copyfile(path, raw_out / path.name)
        stage1_text, changed1 = normalize_stage1(raw_text)
        if changed1:
            stage1_changed += 1
        stage2_text, changed_headers = normalize_stage2(stage1_text)
        if changed_headers:
            stage2_changed_files += 1
            stage2_changed_headers += changed_headers
        staged_texts[path.name] = stage2_text
        stats_rows.append(analyze_text(path.name, stage2_text))

    single_chapter_targets = {str(row["file_name"]) for row in stats_rows if 0 < int(row.get("chapter_count") or 0) <= 3}
    fixed_count = 0
    for file_name, text in staged_texts.items():
        if file_name in single_chapter_targets:
            fixed, changed = fix_single_chapter_text(text)
            (final_out / file_name).write_text(fixed, encoding="utf-8")
            fixed_count += 1
        else:
            (final_out / file_name).write_text(text, encoding="utf-8")

    summary = {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "total_files": len(files),
        "stage1_changed_files": stage1_changed,
        "stage2_changed_files": stage2_changed_files,
        "stage2_changed_headers": stage2_changed_headers,
        "single_chapter_fixed_files": fixed_count,
        "flagged_files": sum(1 for row in stats_rows if row.get("anomaly_flags")),
    }
    write_report(output_dir, summary, stats_rows)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
