#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = PROJECT_ROOT / "runs"
PIPELINE_SCRIPT = PROJECT_ROOT / "scripts" / "daily_rank_once_pipeline.py"
SPLITTER_SCRIPT = PROJECT_ROOT / "novel_splitter1.0.py"
DEFAULT_LOCK_FILE = PROJECT_ROOT / "runs" / ".history_watchdog.lock"
DEFAULT_COOKIE_FILE = PROJECT_ROOT / "scripts" / "changdu" / "cookies" / "changdu_cookie_final.json"


@dataclass
class DateState:
    date_str: str
    date_dir: Path
    summary_exists: bool
    rank_once_candidates: int
    source_count: int
    split_count: int


@dataclass
class RecoveryPlan:
    date_str: str
    needs_pipeline: bool
    needs_rerun: bool
    reason: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="巡检并自动补跑历史爆款拆解任务")
    parser.add_argument("--days", type=int, default=7, help="巡检最近多少天，默认 7")
    parser.add_argument("--today", default="", help="指定今天日期 YYYY-MM-DD，用于调试")
    parser.add_argument("--runs-dir", default=str(RUNS_DIR), help="runs 目录")
    parser.add_argument("--python-bin", default=sys.executable, help="Python 解释器")
    parser.add_argument("--cookie-file", default=str(DEFAULT_COOKIE_FILE), help="Changdu cookie 文件")
    parser.add_argument("--lock-file", default=str(DEFAULT_LOCK_FILE), help="锁文件路径")
    parser.add_argument("--concurrency", type=int, default=1, help="补拆并发数，默认 1")
    return parser.parse_args()


def resolve_today(today_text: str) -> dt.date:
    if today_text.strip():
        return dt.datetime.strptime(today_text.strip(), "%Y-%m-%d").date()
    return dt.date.today()


def target_dates(today: dt.date, days: int) -> list[str]:
    days = max(1, days)
    return [
        (today - dt.timedelta(days=offset)).isoformat()
        for offset in range(1, days + 1)
    ][::-1]


def inspect_date_dir(date_str: str, date_dir: Path) -> DateState:
    summary_path = date_dir / "summary.json"
    rank_once_candidates = 0
    if summary_path.exists():
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            rank_once_candidates = int(summary.get("rank_once_candidates") or 0)
        except Exception:
            rank_once_candidates = 0

    source_count = 0
    split_count = 0
    if date_dir.exists():
        for book_dir in sorted(date_dir.iterdir()):
            if not book_dir.is_dir() or not book_dir.name[:1].isdigit():
                continue
            if (book_dir / "source.txt").exists():
                source_count += 1
            if (book_dir / "split_result.txt").exists():
                split_count += 1

    return DateState(
        date_str=date_str,
        date_dir=date_dir,
        summary_exists=summary_path.exists(),
        rank_once_candidates=rank_once_candidates,
        source_count=source_count,
        split_count=split_count,
    )


def build_recovery_plan(state: DateState) -> RecoveryPlan:
    if not state.summary_exists:
        return RecoveryPlan(state.date_str, True, False, "缺少 summary.json")

    if state.rank_once_candidates <= 0:
        return RecoveryPlan(state.date_str, False, False, "无候选书籍")

    if state.split_count >= state.rank_once_candidates:
        return RecoveryPlan(state.date_str, False, False, "已全部完成")

    if state.source_count == 0 or state.source_count < state.rank_once_candidates:
        return RecoveryPlan(state.date_str, True, False, "缺少正文源文件，需要补抓")

    if state.split_count < state.source_count:
        return RecoveryPlan(state.date_str, False, True, "已有正文但拆解不完整")

    return RecoveryPlan(state.date_str, True, False, "状态异常，回退到整天补跑")


def run_command(command: list[str]) -> int:
    print(f"$ {' '.join(command)}")
    completed = subprocess.run(command)
    return completed.returncode


def run_pipeline_for_date(date_str: str, args: argparse.Namespace) -> int:
    return run_command(
        [
            args.python_bin,
            str(PIPELINE_SCRIPT),
            "--target-date",
            date_str,
            "--changdu-cookie-file",
            args.cookie_file,
        ]
    )


def iter_pending_books(date_dir: Path):
    for book_dir in sorted(date_dir.iterdir()):
        if not book_dir.is_dir() or not book_dir.name[:1].isdigit():
            continue
        source_file = book_dir / "source.txt"
        result_file = book_dir / "split_result.txt"
        if source_file.exists() and not result_file.exists():
            yield book_dir


def run_rerun_for_date(date_str: str, args: argparse.Namespace) -> int:
    date_dir = Path(args.runs_dir) / date_str
    failures = 0
    for book_dir in iter_pending_books(date_dir):
        source_file = book_dir / "source.txt"
        result_file = book_dir / "split_result.txt"
        exit_code = run_command(
            [
                args.python_bin,
                str(SPLITTER_SCRIPT),
                str(source_file),
                "-o",
                str(result_file),
            ]
        )
        if exit_code != 0 or not result_file.exists():
            failures += 1
    return 0 if failures == 0 else 1


@contextlib.contextmanager
def file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"已有 watchdog 在运行: {lock_path}") from exc
        lock_file.write(str(os.getpid()))
        lock_file.flush()
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def main() -> int:
    args = parse_args()
    today = resolve_today(args.today)
    runs_dir = Path(args.runs_dir)
    lock_file = Path(args.lock_file)

    failures: list[str] = []

    with file_lock(lock_file):
        for date_str in target_dates(today=today, days=args.days):
            state = inspect_date_dir(date_str, runs_dir / date_str)
            plan = build_recovery_plan(state)
            print(
                f"[{date_str}] candidates={state.rank_once_candidates} "
                f"source={state.source_count} split={state.split_count} -> {plan.reason}"
            )

            if plan.needs_pipeline:
                if run_pipeline_for_date(date_str, args) != 0:
                    failures.append(f"{date_str}: pipeline failed")
                    continue
                state = inspect_date_dir(date_str, runs_dir / date_str)
                plan = build_recovery_plan(state)
                print(
                    f"[{date_str}] pipeline 后状态: "
                    f"candidates={state.rank_once_candidates} source={state.source_count} split={state.split_count} -> {plan.reason}"
                )

            if plan.needs_rerun:
                if run_rerun_for_date(date_str, args) != 0:
                    failures.append(f"{date_str}: rerun failed")

    if failures:
        for item in failures:
            print(item)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
