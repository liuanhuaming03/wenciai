#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_DIR = ROOT / "tomato_all_formatted_all" / "tomato_all_single_chapter_fixed"
DEFAULT_CORPUS_ROOT = ROOT / "data" / "corpus_all"


def discover_source_files(source_dir: Path) -> list[Path]:
    files = sorted(path for path in source_dir.iterdir() if path.is_file() and path.suffix.lower() == ".txt")
    if not files:
        raise RuntimeError(f"源目录里没有 .txt 文件: {source_dir}")
    return files


def numbered_name(index: int, width: int, source_name: str) -> str:
    return f"{index:0{width}d}_{source_name}"


def sync_bestseller(source_files: list[Path], bestseller_dir: Path, *, clean: bool) -> list[dict[str, str]]:
    bestseller_dir.mkdir(parents=True, exist_ok=True)
    width = max(3, len(str(len(source_files))))
    rows: list[dict[str, str]] = []
    expected_names: set[str] = set()

    for index, source_path in enumerate(source_files, start=1):
        target_name = numbered_name(index, width, source_path.name)
        target_path = bestseller_dir / target_name
        expected_names.add(target_name)

        if not target_path.exists() or source_path.read_bytes() != target_path.read_bytes():
            shutil.copy2(source_path, target_path)

        rows.append({
            "index": str(index),
            "file_name": target_name,
            "source": "tomato_all_single_chapter_fixed",
            "source_name": source_path.name,
            "source_path": str(source_path.relative_to(ROOT)),
        })

    if clean:
        for existing in bestseller_dir.iterdir():
            if existing.is_file() and existing.suffix.lower() == ".txt" and existing.name not in expected_names:
                existing.unlink()

    return rows


def write_manifest(manifest_path: Path, rows: list[dict[str, str]]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["index", "file_name", "source", "source_name", "source_path"],
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(rows)


def run_splitter(
    *,
    bestseller_dir: Path,
    outline_dir: Path,
    audit_only: bool,
    force: bool,
    resume_existing: bool,
    limit: int,
) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "split_corpus_outlines.py"),
        "--input-dir",
        str(bestseller_dir),
        "--output-dir",
        str(outline_dir),
    ]
    if audit_only:
        cmd.append("--audit-only")
    if force:
        cmd.append("--force")
    if resume_existing:
        cmd.append("--resume-existing")
    if limit > 0:
        cmd.extend(["--limit", str(limit)])

    print(f"[build-corpus-all] run splitter: {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build data/corpus_all from tomato_all_single_chapter_fixed")
    parser.add_argument("--source-dir", default=str(DEFAULT_SOURCE_DIR), help="最全番茄语料目录")
    parser.add_argument("--corpus-root", default=str(DEFAULT_CORPUS_ROOT), help="输出 corpus_all 根目录")
    parser.add_argument("--no-clean", action="store_true", help="不同步删除 bestseller 目录里的陈旧 txt")
    parser.add_argument("--split-outlines", action="store_true", help="同步完正文后继续调用 split_corpus_outlines.py")
    parser.add_argument("--split-audit-only", action="store_true", help="只跑章节识别审计，不调用模型拆解")
    parser.add_argument("--split-force", action="store_true", help="拆解 outline 时强制重跑全部")
    parser.add_argument("--split-resume-existing", action="store_true", help="拆解 outline 时已有结果直接跳过")
    parser.add_argument("--split-limit", type=int, default=0, help="只拆前 N 篇，0 表示全部")
    args = parser.parse_args()

    source_dir = Path(args.source_dir).expanduser().resolve()
    corpus_root = Path(args.corpus_root).expanduser().resolve()
    bestseller_dir = corpus_root / "bestseller"
    outline_dir = corpus_root / "outline"
    manifest_path = corpus_root / "manifest.tsv"

    if not source_dir.exists():
        raise FileNotFoundError(f"源目录不存在: {source_dir}")

    source_files = discover_source_files(source_dir)
    rows = sync_bestseller(source_files, bestseller_dir, clean=not args.no_clean)
    write_manifest(manifest_path, rows)

    print(f"[build-corpus-all] source={source_dir}")
    print(f"[build-corpus-all] corpus_root={corpus_root}")
    print(f"[build-corpus-all] bestseller_files={len(rows)}")
    print(f"[build-corpus-all] manifest={manifest_path}")

    if args.split_outlines or args.split_audit_only:
        run_splitter(
            bestseller_dir=bestseller_dir,
            outline_dir=outline_dir,
            audit_only=args.split_audit_only,
            force=args.split_force,
            resume_existing=args.split_resume_existing,
            limit=args.split_limit,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
