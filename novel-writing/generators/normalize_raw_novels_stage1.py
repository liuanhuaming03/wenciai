#!/usr/bin/env python3
"""
原文统一格式化脚本（阶段1）

目标：
1. 删除原文开头伪统一章节壳：
   ========================================
   第1章
   ========================================
2. 暂不改动真实章节结构，只做安全的头部清理。

用法：
  python normalize_raw_novels_stage1.py
  python normalize_raw_novels_stage1.py --input /path/to/raw_novels --output /path/to/normalized_novels
  python normalize_raw_novels_stage1.py --overwrite
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent


def resolve_default_input_dir() -> Path:
    candidates = [
        ROOT.parent / "下载小说存储库" / "model_romantic_novels",
        Path("/Users/xiaoruan/Desktop/3.31 小软/下载小说存储库/model_romantic_novels"),
        Path("/Users/xiaoruan/Desktop/3.25-26小软/下载小说存储库/model_romantic_novels"),
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


DEFAULT_INPUT = resolve_default_input_dir()
DEFAULT_OUTPUT = ROOT / "system" / "outputs" / "normalized_raw_novels_stage1"


SEP_RE = r"[=＝\-—_─]{8,}"
FAKE_HEADER_RE = re.compile(
    rf"^\s*(?:{SEP_RE})\s*\n\s*第\s*1\s*章\s*\n\s*(?:{SEP_RE})\s*\n*",
    re.MULTILINE,
)


def normalize_text(text: str) -> tuple[str, bool]:
    src = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized, count = FAKE_HEADER_RE.subn("", src, count=1)
    normalized = normalized.lstrip("\n")
    return normalized, count > 0


def process_file(src_path: Path, dst_path: Path, overwrite: bool = False) -> tuple[bool, bool]:
    if dst_path.exists() and not overwrite:
        return False, False

    raw = src_path.read_text(encoding="utf-8", errors="ignore")
    normalized, changed = normalize_text(raw)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text(normalized, encoding="utf-8")
    return True, changed


def main() -> None:
    parser = argparse.ArgumentParser(description="原文统一格式化（阶段1：删除伪第1章头部）")
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="原文输入目录")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="格式化输出目录")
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
    changed = 0
    skipped = 0

    for path in files:
        total += 1
        dst_path = output_dir / path.name
        did_write, did_change = process_file(path, dst_path, overwrite=args.overwrite)
        if not did_write:
            skipped += 1
            continue
        written += 1
        if did_change:
            changed += 1

    print(f"输入目录: {input_dir}")
    print(f"输出目录: {output_dir}")
    print(f"文件总数: {total}")
    print(f"已写出: {written}")
    print(f"命中伪头并清理: {changed}")
    print(f"跳过(已存在): {skipped}")


if __name__ == "__main__":
    main()
