#!/usr/bin/env python3
"""Archived: not used by current generation chain."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RESULT_DIR = ROOT / "outputs" / "generated_novels" / "result"
FINAL_DIR = ROOT / "outputs" / "final_versions"


def latest_result() -> Path:
    files = sorted(RESULT_DIR.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise RuntimeError(f"没有找到生成结果：{RESULT_DIR}")
    return files[0]


def main() -> int:
    parser = argparse.ArgumentParser(description="保存一篇已确认满意的最终小说版本")
    parser.add_argument("file", nargs="?", default="", help="要保存的 txt 文件；默认取最新生成结果")
    args = parser.parse_args()

    src = Path(args.file).expanduser() if args.file else latest_result()
    if not src.is_absolute():
        src = (ROOT / src).resolve()
    if not src.exists():
        raise FileNotFoundError(src)

    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    dst = FINAL_DIR / src.name
    shutil.copy2(src, dst)
    print(f"[OK] 已保存最终版本：{dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
