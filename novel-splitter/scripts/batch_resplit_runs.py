#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    from tqdm import tqdm

    HAS_TQDM = True
except ImportError:
    HAS_TQDM = False


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNS_DIR = PROJECT_ROOT / "runs"
DEFAULT_SPLITTER_SCRIPT = PROJECT_ROOT / "novel_splitter1.0.py"


@dataclass(frozen=True)
class ResplitTask:
    date: str
    book_dir: Path
    source_path: Path
    output_path: Path


@dataclass
class ResplitResult:
    task: ResplitTask
    status: str
    reason: str = ""


class ConsoleProgress:
    def __init__(self, total: int):
        self.total = max(0, int(total))
        self.completed = 0
        self._bar = None

    def start(self) -> None:
        if HAS_TQDM:
            self._bar = tqdm(total=self.total, desc="批量重跑拆解", unit="本", dynamic_ncols=True)
        else:
            print(f"开始批量重跑，共 {self.total} 本")

    def advance(self, task: ResplitTask, result: ResplitResult) -> None:
        self.completed += 1
        message = f"{task.date}/{task.book_dir.name} -> {result.status}"
        if self._bar is not None:
            self._bar.update(1)
            self._bar.set_postfix_str(message[:120], refresh=True)
        else:
            print(f"[{self.completed}/{self.total}] {message}")

    def finish(self) -> None:
        if self._bar is not None:
            self._bar.close()
            self._bar = None
        elif self.total:
            print(f"批量重跑完成，共 {self.completed}/{self.total} 本")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量重跑 runs 目录下已有 source.txt 的拆解结果，支持有限并行")
    parser.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR), help="runs 根目录")
    parser.add_argument("--date", default="", help="仅处理某一天，格式 YYYY-MM-DD；默认处理昨天")
    parser.add_argument("--all-dates", action="store_true", help="处理 runs 下所有日期目录")
    parser.add_argument("--workers", type=int, default=2, help="并行数，默认 2")
    parser.add_argument("--python-bin", default=sys.executable, help="Python 解释器路径")
    parser.add_argument("--splitter-script", default=str(DEFAULT_SPLITTER_SCRIPT), help="拆解脚本路径")
    parser.add_argument("--skip-existing", action="store_true", help="若 split_result.txt 已存在则跳过")
    return parser.parse_args()


def yesterday_from_today(today: Optional[dt.date] = None) -> str:
    current = today or dt.date.today()
    return (current - dt.timedelta(days=1)).isoformat()


def discover_tasks(
    runs_dir: Path,
    target_date: str = "",
    all_dates: bool = False,
    skip_existing: bool = False,
    today: Optional[dt.date] = None,
) -> list[ResplitTask]:
    root = Path(runs_dir)
    if not root.exists():
        return []

    if all_dates:
        date_dirs = sorted([item for item in root.iterdir() if item.is_dir()])
    else:
        chosen = target_date.strip() or yesterday_from_today(today=today)
        date_dir = root / chosen
        date_dirs = [date_dir] if date_dir.is_dir() else []

    tasks: list[ResplitTask] = []
    for date_dir in date_dirs:
        for book_dir in sorted([item for item in date_dir.iterdir() if item.is_dir()]):
            source_path = book_dir / "source.txt"
            if not source_path.is_file():
                continue
            output_path = book_dir / "split_result.txt"
            if skip_existing and output_path.is_file() and output_path.stat().st_size > 0:
                continue
            tasks.append(
                ResplitTask(
                    date=date_dir.name,
                    book_dir=book_dir,
                    source_path=source_path,
                    output_path=output_path,
                )
            )
    tasks.sort(key=lambda item: (item.date, item.book_dir.name))
    return tasks


def run_one_task(task: ResplitTask, splitter_script: Path, python_bin: str) -> ResplitResult:
    command = [
        python_bin,
        str(splitter_script),
        str(task.source_path),
        "-o",
        str(task.output_path),
    ]
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        reason = (completed.stderr or completed.stdout or "拆解脚本执行失败").strip()
        return ResplitResult(task=task, status="failed", reason=reason)
    if not task.output_path.exists() or task.output_path.stat().st_size == 0:
        return ResplitResult(task=task, status="failed", reason="拆解结果文件未生成")
    return ResplitResult(task=task, status="success")


def build_summary(results: list[ResplitResult]) -> dict:
    success = sum(1 for item in results if item.status == "success")
    failed = len(results) - success
    reason_counter: dict[str, int] = {}
    for item in results:
        if item.status == "success":
            continue
        reason = item.reason or "未知原因"
        reason_counter[reason] = reason_counter.get(reason, 0) + 1
    return {
        "total": len(results),
        "success": success,
        "failed": failed,
        "failed_reasons": reason_counter,
    }


def print_summary(summary: dict) -> None:
    print("")
    print(
        f"批量重跑完成：共 {summary['total']} 本，成功 {summary['success']} 本，失败 {summary['failed']} 本"
    )
    for reason, count in sorted(summary["failed_reasons"].items(), key=lambda item: (-item[1], item[0])):
        print(f"- {count} 本失败：{reason}")


def main() -> int:
    args = parse_args()
    runs_dir = Path(args.runs_dir).resolve()
    splitter_script = Path(args.splitter_script).resolve()
    tasks = discover_tasks(
        runs_dir=runs_dir,
        target_date=args.date,
        all_dates=args.all_dates,
        skip_existing=args.skip_existing,
    )

    if not tasks:
        print("未找到可重跑的 source.txt 任务")
        return 0

    progress = ConsoleProgress(total=len(tasks))
    progress.start()
    results: list[ResplitResult] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(args.workers))) as executor:
        future_map = {
            executor.submit(run_one_task, task, splitter_script, args.python_bin): task
            for task in tasks
        }
        for future in concurrent.futures.as_completed(future_map):
            task = future_map[future]
            try:
                result = future.result()
            except Exception as exc:
                result = ResplitResult(task=task, status="failed", reason=str(exc).strip() or "执行异常")
            results.append(result)
            progress.advance(task, result)

    progress.finish()
    summary = build_summary(results)
    print_summary(summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
