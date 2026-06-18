#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


DEFAULT_MAX_RSS_MB = 900
DEFAULT_MAX_TOTAL_RSS_MB = 1200
DEFAULT_MIN_AVAILABLE_MB = 1536
DEFAULT_MIN_AGE_SECONDS = 180
DEFAULT_INTERVAL_SECONDS = 600


@dataclass
class ProcessInfo:
    pid: int
    rss_kb: int
    etimes_seconds: int
    command: str


@dataclass
class GuardDecision:
    should_kill: bool
    reasons: list[str]


class GuardLogger:
    def __init__(self, log_file: Path | None):
        self.log_file = log_file
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def info(self, message: str) -> None:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}"
        print(line)
        if self.log_file:
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="监控并回收异常的 headless Chrome/Chromium 进程")
    parser.add_argument("--kill", action="store_true", help="命中阈值后直接 kill 进程")
    parser.add_argument("--loop", action="store_true", help="循环运行，适合挂后台守护")
    parser.add_argument("--interval-seconds", type=int, default=DEFAULT_INTERVAL_SECONDS, help="循环模式下的巡检间隔秒数")
    parser.add_argument("--max-rss-mb", type=int, default=DEFAULT_MAX_RSS_MB, help="单个进程 RSS 超过该值则回收")
    parser.add_argument("--max-total-rss-mb", type=int, default=DEFAULT_MAX_TOTAL_RSS_MB, help="全部 headless 进程 RSS 总和超过该值则回收")
    parser.add_argument("--min-available-mb", type=int, default=DEFAULT_MIN_AVAILABLE_MB, help="系统可用内存低于该值时触发回收")
    parser.add_argument("--min-age-seconds", type=int, default=DEFAULT_MIN_AGE_SECONDS, help="仅处理存活时间超过该值的进程，避免误杀刚启动任务")
    parser.add_argument("--pid-file", default="", help="守护脚本 pid/lock 文件路径")
    parser.add_argument("--log-file", default="", help="日志文件路径")
    return parser.parse_args()


def is_headless_browser_command(command: str) -> bool:
    text = (command or "").strip().lower()
    if not text:
        return False
    if "headless_guard.py" in text:
        return False

    browser_markers = ("chrome-headless", "headless_shell", "chromium", "chrome", "ms-playwright")
    headless_markers = ("chrome-headless", "headless_shell", "--headless", "headless=new", "headless=old", "headlesschrome")
    return any(marker in text for marker in browser_markers) and any(marker in text for marker in headless_markers)


def parse_ps_rows(raw_text: str) -> list[ProcessInfo]:
    processes: list[ProcessInfo] = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) != 4:
            continue
        pid_text, rss_text, etimes_text, command = parts
        try:
            process = ProcessInfo(
                pid=int(pid_text),
                rss_kb=int(rss_text),
                etimes_seconds=int(etimes_text),
                command=command,
            )
        except ValueError:
            continue
        if is_headless_browser_command(process.command):
            processes.append(process)
    return processes


def list_headless_processes() -> list[ProcessInfo]:
    result = subprocess.run(
        ["ps", "-eo", "pid=,rss=,etimes=,args="],
        capture_output=True,
        text=True,
        check=False,
    )
    return parse_ps_rows(result.stdout)


def read_mem_available_kb() -> int:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])
    except FileNotFoundError:
        return 0
    return 0


def evaluate_process(
    process: ProcessInfo,
    total_rss_kb: int,
    available_kb: int,
    max_rss_mb: int,
    max_total_rss_mb: int,
    min_available_mb: int,
    min_age_seconds: int,
) -> GuardDecision:
    reasons: list[str] = []
    if process.etimes_seconds < max(0, min_age_seconds):
        return GuardDecision(should_kill=False, reasons=reasons)

    if process.rss_kb >= max(0, max_rss_mb) * 1024:
        reasons.append(f"单进程 RSS={process.rss_kb // 1024}MB >= {max_rss_mb}MB")
    if total_rss_kb >= max(0, max_total_rss_mb) * 1024:
        reasons.append(f"总 RSS={total_rss_kb // 1024}MB >= {max_total_rss_mb}MB")
    if available_kb and available_kb <= max(0, min_available_mb) * 1024:
        reasons.append(f"可用内存={available_kb // 1024}MB <= {min_available_mb}MB")
    return GuardDecision(should_kill=bool(reasons), reasons=reasons)


def kill_process(process: ProcessInfo, logger: GuardLogger) -> None:
    logger.info(f"准备回收 pid={process.pid} rss={process.rss_kb // 1024}MB age={process.etimes_seconds}s")
    try:
        os.kill(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        logger.info(f"pid={process.pid} 已退出，无需处理")
        return
    except PermissionError as exc:
        logger.info(f"pid={process.pid} SIGTERM 失败：{exc}")
        return

    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            os.kill(process.pid, 0)
        except ProcessLookupError:
            logger.info(f"pid={process.pid} 已通过 SIGTERM 回收")
            return
        time.sleep(0.5)

    try:
        os.kill(process.pid, signal.SIGKILL)
        logger.info(f"pid={process.pid} 已升级为 SIGKILL 回收")
    except ProcessLookupError:
        logger.info(f"pid={process.pid} 在 SIGKILL 前已退出")
    except PermissionError as exc:
        logger.info(f"pid={process.pid} SIGKILL 失败：{exc}")


def acquire_pid_lock(pid_file: Path, logger: GuardLogger):
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    handle = pid_file.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        logger.info(f"已有守护实例运行中，跳过启动：{pid_file}")
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def run_once(args: argparse.Namespace, logger: GuardLogger) -> int:
    processes = list_headless_processes()
    if not processes:
        logger.info("未发现 headless Chrome/Chromium 进程")
        return 0

    available_kb = read_mem_available_kb()
    total_rss_kb = sum(item.rss_kb for item in processes)
    logger.info(
        f"检测到 {len(processes)} 个 headless 进程，总 RSS={total_rss_kb // 1024}MB，可用内存={available_kb // 1024 if available_kb else 0}MB"
    )

    matched = 0
    for process in processes:
        decision = evaluate_process(
            process=process,
            total_rss_kb=total_rss_kb,
            available_kb=available_kb,
            max_rss_mb=args.max_rss_mb,
            max_total_rss_mb=args.max_total_rss_mb,
            min_available_mb=args.min_available_mb,
            min_age_seconds=args.min_age_seconds,
        )
        if not decision.should_kill:
            continue
        matched += 1
        logger.info(
            f"命中回收条件 pid={process.pid}："
            + "；".join(decision.reasons)
            + f"；cmd={process.command[:240]}"
        )
        if args.kill:
            kill_process(process, logger)

    if matched == 0:
        logger.info("发现 headless 进程，但都未触发回收阈值")
    elif not args.kill:
        logger.info(f"共有 {matched} 个进程命中阈值；当前为只巡检模式，未执行 kill")
    return 0


def main() -> int:
    args = parse_args()
    logger = GuardLogger(Path(args.log_file).resolve() if args.log_file else None)

    lock_handle = None
    if args.pid_file.strip():
        lock_handle = acquire_pid_lock(Path(args.pid_file).resolve(), logger)
        if lock_handle is None:
            return 0

    try:
        while True:
            run_once(args, logger)
            if not args.loop:
                return 0
            time.sleep(max(10, int(args.interval_seconds)))
    finally:
        if lock_handle is not None:
            try:
                lock_handle.close()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
