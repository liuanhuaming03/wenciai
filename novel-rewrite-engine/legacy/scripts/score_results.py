#!/usr/bin/env python3
"""Archived: not used by current generation chain."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RESULT_DIR = ROOT / "data" / "output" / "generated_novels" / "result"
REPORT_DIR = ROOT / "data" / "output" / "scorer_reports"


def main() -> int:
    parser = argparse.ArgumentParser(description="Score generated novel result files")
    parser.add_argument("files", nargs="*", help="指定要评分的 txt；不传则评分 result 目录全部 txt")
    parser.add_argument("--output-dir", default=str(REPORT_DIR), help="评分报告输出目录")
    parser.add_argument("--reference-profile", default="")
    parser.add_argument("--weights", default="")
    parser.add_argument("--calibration", default="")
    args = parser.parse_args()

    files = [Path(item).expanduser() for item in args.files]
    if not files:
        files = sorted(RESULT_DIR.glob("*.txt"))
    if not files:
        print(f"[WARN] 未找到待评分文件：{RESULT_DIR}")
        return 0

    base_cmd = [sys.executable, "scorer/final_rule_scorer.py"]
    for file_path in files:
        path = file_path if file_path.is_absolute() else (ROOT / file_path)
        cmd = [*base_cmd, str(path), "--output-dir", args.output_dir]
        if args.reference_profile:
            cmd.extend(["--reference-profile", args.reference_profile])
        if args.weights:
            cmd.extend(["--weights", args.weights])
        if args.calibration:
            cmd.extend(["--calibration", args.calibration])
        print(f"[SCORE] {path}")
        subprocess.run(cmd, cwd=ROOT, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
