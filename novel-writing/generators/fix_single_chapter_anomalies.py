#!/usr/bin/env python3
"""
修正“实际只有一章”的异常章头文件。

策略：
1. 基于 chapter_stats_table.csv 自动找出 chapter_count in [1, 3] 的 17 篇候选文件
2. 对这些文件：
   - 保留全文正文
   - 第一个章头改写为 第01章
   - 后续所有章头删除
3. 其他文件原样复制

输出到新的目录，避免覆盖已有结果。
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
from pathlib import Path


DEFAULT_INPUT = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/model_romantic_novels_chapter_normalized")
DEFAULT_STATS = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/chapter_stats_table.csv")
DEFAULT_OUTPUT = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_all/model_romantic_novels_single_chapter_fixed")

HEADER_RE = re.compile(r"^\s*第(\d{2})章\s*$")


def load_target_files(stats_path: Path) -> set[str]:
    with stats_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    targets = set()
    for row in rows:
        chapter_count = int(row.get("chapter_count", 0) or 0)
        if 0 < chapter_count <= 3:
            targets.add(row["file_name"])
    return targets


def fix_single_chapter_text(text: str) -> tuple[str, bool]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out_lines: list[str] = []
    first_header_kept = False
    changed = False

    for line in lines:
        if HEADER_RE.match(line.strip()):
            if not first_header_kept:
                leading = re.match(r"^\s*", line).group(0)
                out_lines.append(f"{leading}第01章")
                first_header_kept = True
                if line.strip() != "第01章":
                    changed = True
            else:
                changed = True
            continue
        out_lines.append(line)

    return "\n".join(out_lines), changed


def main() -> None:
    parser = argparse.ArgumentParser(description="修正实际单章文件的异常章头")
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="输入目录")
    parser.add_argument("--stats", default=str(DEFAULT_STATS), help="章节统计表 CSV")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出目录")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在输出目录中的文件")
    args = parser.parse_args()

    input_dir = Path(args.input).expanduser()
    stats_path = Path(args.stats).expanduser()
    output_dir = Path(args.output).expanduser()

    if not input_dir.exists():
        raise SystemExit(f"输入目录不存在: {input_dir}")
    if not stats_path.exists():
        raise SystemExit(f"统计表不存在: {stats_path}")

    targets = load_target_files(stats_path)
    files = sorted(p for p in input_dir.glob("*.txt"))
    if not files:
        raise SystemExit(f"输入目录中没有 txt 文件: {input_dir}")

    copied = 0
    fixed_files = 0
    changed_headers = 0
    skipped = 0

    output_dir.mkdir(parents=True, exist_ok=True)
    for path in files:
        dst = output_dir / path.name
        if dst.exists() and not args.overwrite:
            skipped += 1
            continue

        raw = path.read_text(encoding="utf-8", errors="ignore")
        if path.name in targets:
            fixed, changed = fix_single_chapter_text(raw)
            header_count_before = len(HEADER_RE.findall(raw))
            header_count_after = len(HEADER_RE.findall(fixed))
            changed_headers += max(header_count_before - header_count_after, 0) + (1 if changed and header_count_before else 0)
            dst.write_text(fixed, encoding="utf-8")
            fixed_files += 1
        else:
            shutil.copyfile(path, dst)
        copied += 1

    print(f"输入目录: {input_dir}")
    print(f"统计表: {stats_path}")
    print(f"输出目录: {output_dir}")
    print(f"候选单章文件数: {len(targets)}")
    print(f"总写出文件数: {copied}")
    print(f"修正文件数: {fixed_files}")
    print(f"跳过(已存在): {skipped}")


if __name__ == "__main__":
    main()
