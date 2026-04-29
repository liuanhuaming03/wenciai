#!/usr/bin/env python3
from __future__ import annotations

import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "venv", "env"}


def iter_project_paths(pattern: str):
    for path in ROOT.rglob(pattern):
        rel_parts = path.relative_to(ROOT).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        yield path


def remove_file(path: Path) -> None:
    if path.exists() and path.is_file():
        path.unlink()
        print(f"[删除文件] {path.relative_to(ROOT)}")


def remove_dir(path: Path) -> None:
    if path.exists() and path.is_dir():
        shutil.rmtree(path)
        print(f"[删除目录] {path.relative_to(ROOT)}")


def main() -> int:
    for path in iter_project_paths(".DS_Store"):
        remove_file(path)
    for path in iter_project_paths("__pycache__"):
        remove_dir(path)
    for path in iter_project_paths("*.pyc"):
        remove_file(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
