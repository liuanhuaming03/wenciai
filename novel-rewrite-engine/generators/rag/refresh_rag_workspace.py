#!/usr/bin/env python3
"""
RAG 工作台一键刷新脚本

默认行为：
1. 重建梗概库
2. 重建正文库（fallback + semantic）
3. 导出 chunks / outlines / workspace bundle

用法：
  python3 generators/rag/refresh_rag_workspace.py
  python3 generators/rag/refresh_rag_workspace.py --skip-build
  python3 generators/rag/refresh_rag_workspace.py --chunk-model deepseek
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable or "python3"


def run_step(title: str, cmd: list[str]) -> None:
    print(f"\n{'=' * 62}")
    print(f"【{title}】")
    print(" ".join(cmd))
    print(f"{'=' * 62}")
    env = os.environ.copy()
    env.setdefault("PYTHONPYCACHEPREFIX", "/tmp")
    proc = subprocess.run(cmd, cwd=ROOT, env=env)
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)


def main() -> None:
    parser = argparse.ArgumentParser(description="一键刷新 RAG 工作台数据")
    parser.add_argument("--skip-build", action="store_true", help="跳过建库，只重新导出工作台 bundle")
    parser.add_argument("--skip-outline", action="store_true", help="跳过梗概库重建")
    parser.add_argument("--skip-chunks", action="store_true", help="跳过正文库重建")
    parser.add_argument("--chunk-model", default="deepseek", help="正文库标注模型：deepseek / doubao / kimi")
    parser.add_argument("--split-mode", choices=["semantic", "rule"], default="semantic", help="正文切块模式")
    parser.add_argument("--limit", type=int, default=0, help="正文库仅处理前 N 篇小说，0 为全部")
    args = parser.parse_args()

    if not args.skip_build:
        if not args.skip_outline:
            run_step(
                "刷新梗概库",
                [PYTHON, "generators/rag/build_outline_rag.py"],
            )
        if not args.skip_chunks:
            cmd = [
                PYTHON,
                "generators/rag/build_chunk_rag.py",
                "--model",
                args.chunk_model,
                "--split-mode",
                args.split_mode,
            ]
            if args.limit:
                cmd.extend(["--limit", str(args.limit)])
            run_step("刷新正文库", cmd)

    run_step(
        "导出工作台数据",
        [PYTHON, "generators/rag/export_rag_db.py", "--type", "both"],
    )

    print(f"\n✓ 刷新完成")
    print(f"  工作台页面: {ROOT / 'generators' / 'rag' / 'rag_workspace.html'}")
    print(f"  工作台 bundle: {ROOT / 'outputs' / 'rag_exports' / 'rag_workspace_bundle.json'}")


if __name__ == "__main__":
    main()
