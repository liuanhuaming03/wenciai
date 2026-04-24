#!/usr/bin/env python3
"""
导出标准化原文库的章节统计表。

输入：
  标准化后的原文目录（默认 model_romantic_novels_chapter_normalized）

输出：
  CSV 统计表，便于筛选异常文件。
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path


DEFAULT_INPUT = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_chapter_normalized")
DEFAULT_OUTPUT = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/chapter_stats_table.csv")

HEADER_RE = re.compile(r"^\s*第(\d{2})章\s*$")


def analyze_file(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    headers: list[tuple[int, int, str]] = []
    nonempty_before_first = 0
    before_first_started = True

    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        match = HEADER_RE.match(stripped)
        if match:
            headers.append((int(match.group(1)), lineno, stripped))
            before_first_started = False
            continue
        if before_first_started and stripped:
            nonempty_before_first += 1

    chapter_numbers = [num for num, _, _ in headers]
    unique_numbers = list(dict.fromkeys(chapter_numbers))
    duplicates = len(chapter_numbers) - len(set(chapter_numbers))

    is_strictly_increasing = all(
        chapter_numbers[i] < chapter_numbers[i + 1]
        for i in range(len(chapter_numbers) - 1)
    )
    is_contiguous = False
    missing_numbers: list[int] = []
    if unique_numbers:
        expected = list(range(unique_numbers[0], unique_numbers[-1] + 1))
        missing_numbers = [num for num in expected if num not in set(unique_numbers)]
        is_contiguous = not missing_numbers and unique_numbers == expected

    anomaly_flags = []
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
        "file_name": path.name,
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


def main() -> None:
    parser = argparse.ArgumentParser(description="导出章节统计表")
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="输入目录")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出 CSV 路径")
    args = parser.parse_args()

    input_dir = Path(args.input).expanduser()
    output_path = Path(args.output).expanduser()

    if not input_dir.exists():
        raise SystemExit(f"输入目录不存在: {input_dir}")

    rows = [analyze_file(path) for path in sorted(input_dir.glob("*.txt"))]
    if not rows:
        raise SystemExit(f"输入目录中没有 txt 文件: {input_dir}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    flagged = sum(1 for row in rows if row["anomaly_flags"])
    print(f"输入目录: {input_dir}")
    print(f"输出文件: {output_path}")
    print(f"文件总数: {len(rows)}")
    print(f"存在异常标记: {flagged}")


if __name__ == "__main__":
    main()
