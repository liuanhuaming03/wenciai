#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_step(args: list[str]) -> None:
    print(f"[RUN] {' '.join(args)}")
    subprocess.run(args, cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild local RAG indexes and export workspace bundle")
    parser.add_argument("--skip-chunks", action="store_true", help="跳过正文 chunk RAG 重建")
    parser.add_argument("--skip-outlines", action="store_true", help="跳过梗概 RAG 重建")
    parser.add_argument("--skip-export", action="store_true", help="跳过 RAG workspace 导出")
    args = parser.parse_args()

    py = sys.executable
    if not args.skip_chunks:
        run_step([py, "generators/rag/build/build_chunk_rag.py"])
    if not args.skip_outlines:
        run_step([py, "generators/rag/build/build_outline_rag.py"])
    if not args.skip_export:
        run_step([py, "generators/rag/export/export_rag_db.py"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
