#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS_ROOT = ROOT / "data" / "corpus_all"


def load_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def list_running_splitter_processes(corpus_root: Path) -> list[str]:
    bestseller_dir = str((corpus_root / "bestseller").resolve())
    outline_dir = str((corpus_root / "outline").resolve())
    try:
        result = subprocess.run(
            ["ps", "-Ao", "pid=,etime=,state=,command="],
            capture_output=True,
            text=True,
            check=True,
        )
    except Exception:
        return []

    lines: list[str] = []
    for raw in result.stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        if "split_corpus_outlines.py" not in line:
            continue
        if bestseller_dir not in line or outline_dir not in line:
            continue
        lines.append(line)
    return lines


def format_eta(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "-"
    delta = dt.timedelta(seconds=int(seconds))
    return str(delta)


def estimate_rate(files: list[Path]) -> tuple[float | None, float | None]:
    if len(files) < 2:
        return None, None
    ordered = sorted(files, key=lambda path: path.stat().st_mtime)
    span_seconds = ordered[-1].stat().st_mtime - ordered[0].stat().st_mtime
    if span_seconds <= 0:
        return None, None
    per_file_seconds = span_seconds / max(len(ordered) - 1, 1)
    per_hour = 3600.0 / per_file_seconds if per_file_seconds > 0 else None
    return per_file_seconds, per_hour


def main() -> int:
    parser = argparse.ArgumentParser(description="Query corpus outline split progress")
    parser.add_argument("--corpus-root", default=str(DEFAULT_CORPUS_ROOT), help="corpus 根目录，默认 data/corpus_all")
    parser.add_argument("--recent", type=int, default=5, help="展示最近完成的 N 个文件")
    args = parser.parse_args()

    corpus_root = Path(args.corpus_root).expanduser().resolve()
    bestseller_dir = corpus_root / "bestseller"
    outline_dir = corpus_root / "outline"
    manifest_path = outline_dir / ".split_manifest.json"

    bestseller_files = sorted(bestseller_dir.glob("*.txt"))
    outline_files = sorted(outline_dir.glob("*_拆解结果.txt"), key=lambda path: path.stat().st_mtime)
    manifest = load_manifest(manifest_path)

    total = len(bestseller_files)
    completed = len(outline_files)
    percent = (completed / total * 100.0) if total else 0.0
    remaining = max(total - completed, 0)

    seconds_per_file, files_per_hour = estimate_rate(outline_files)
    eta_seconds = seconds_per_file * remaining if seconds_per_file is not None else None
    running = list_running_splitter_processes(corpus_root)

    print(f"corpus_root: {corpus_root}")
    print(f"total: {total}")
    print(f"completed: {completed}")
    print(f"remaining: {remaining}")
    print(f"progress: {percent:.2f}%")
    print(f"manifest_entries: {len(manifest)}")
    print(f"running_processes: {len(running)}")
    if running:
        for line in running:
            print(f"process: {line}")

    if files_per_hour is not None:
        print(f"speed_files_per_hour: {files_per_hour:.2f}")
        print(f"avg_seconds_per_file: {seconds_per_file:.2f}")
        print(f"eta: {format_eta(eta_seconds)}")
    else:
        print("speed_files_per_hour: -")
        print("avg_seconds_per_file: -")
        print("eta: -")

    if outline_files:
        print("recent_completed:")
        for path in outline_files[-max(args.recent, 1):]:
            ts = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat(sep=" ", timespec="seconds")
            print(f"  {ts}  {path.name}")
    else:
        print("recent_completed: -")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
