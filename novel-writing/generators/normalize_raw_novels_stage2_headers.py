#!/usr/bin/env python3
"""
原文统一格式化脚本（阶段2：章节头标准化）

目标：
1. 在阶段1清理后的原文上，识别真实章节头：
   - 1
   - 01
   - 1.
   - 1、
   - 第一章 / 第1章
2. 统一改写成固定格式：
   第01章
   第02章
   ...

说明：
1. 只处理“独占一行的短章标”，不改正文里的数字。
2. 不做章节重排；只把能识别的章标标准化。

用法：
  python normalize_raw_novels_stage2_headers.py
  python normalize_raw_novels_stage2_headers.py --input /path/to/in --output /path/to/out --overwrite
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent

DEFAULT_INPUT = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_normalized")
DEFAULT_OUTPUT = Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels_chapter_normalized")


SHORT_NUMERIC_HEADER_RE = re.compile(r"^\s*(\d{1,2})\s*$")
SHORT_NUMERIC_PUNC_HEADER_RE = re.compile(r"^\s*(\d{1,2})\s*[.．、]\s*$")
CN_CHAPTER_RE = re.compile(r"^\s*第\s*([一二三四五六七八九十百零两\d]+)\s*章\s*$")


def cn_to_int(text: str) -> int | None:
    s = str(text or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)

    mapping = {
        "零": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }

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

    m = SHORT_NUMERIC_PUNC_HEADER_RE.match(s)
    if m:
        return int(m.group(1))

    m = CN_CHAPTER_RE.match(s)
    if m:
        return cn_to_int(m.group(1))

    return None


def format_header(chapter_no: int) -> str:
    return f"第{chapter_no:02d}章"


def normalize_text(text: str) -> tuple[str, int]:
    src = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = src.split("\n")
    out_lines: list[str] = []
    changed = 0

    for line in lines:
        chapter_no = parse_chapter_number(line)
        if chapter_no is None or chapter_no <= 0 or chapter_no > 99:
            out_lines.append(line)
            continue

        normalized = format_header(chapter_no)
        if line.strip() != normalized:
            changed += 1
        leading = re.match(r"^\s*", line).group(0)
        out_lines.append(f"{leading}{normalized}")

    return "\n".join(out_lines), changed


def process_file(src_path: Path, dst_path: Path, overwrite: bool = False) -> tuple[bool, int]:
    if dst_path.exists() and not overwrite:
        return False, 0

    raw = src_path.read_text(encoding="utf-8", errors="ignore")
    normalized, changed = normalize_text(raw)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text(normalized, encoding="utf-8")
    return True, changed


def main() -> None:
    parser = argparse.ArgumentParser(description="原文统一格式化（阶段2：章节头标准化）")
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="输入目录")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出目录")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在输出文件")
    args = parser.parse_args()

    input_dir = Path(args.input).expanduser()
    output_dir = Path(args.output).expanduser()

    if not input_dir.exists():
        raise SystemExit(f"输入目录不存在: {input_dir}")

    files = sorted(p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() == ".txt")
    if not files:
        raise SystemExit(f"输入目录中没有 .txt 文件: {input_dir}")

    total = 0
    written = 0
    changed_files = 0
    changed_headers = 0
    skipped = 0

    for path in files:
        total += 1
        dst_path = output_dir / path.name
        did_write, file_changes = process_file(path, dst_path, overwrite=args.overwrite)
        if not did_write:
            skipped += 1
            continue
        written += 1
        if file_changes > 0:
            changed_files += 1
            changed_headers += file_changes

    print(f"输入目录: {input_dir}")
    print(f"输出目录: {output_dir}")
    print(f"文件总数: {total}")
    print(f"已写出: {written}")
    print(f"命中并标准化文件数: {changed_files}")
    print(f"标准化章节头总数: {changed_headers}")
    print(f"跳过(已存在): {skipped}")


if __name__ == "__main__":
    main()
