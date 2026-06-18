#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import datetime as dt
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

# 自动加载项目根目录 .env，确保 VOLCENGINE_API_KEY 等变量在子进程中可用
_PROJECT_ROOT_FOR_ENV = Path(__file__).resolve().parents[2]
for _env_candidate in [_PROJECT_ROOT_FOR_ENV / ".env", _PROJECT_ROOT_FOR_ENV / "backend" / ".env"]:
    if _env_candidate.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(_env_candidate, override=False)
        except ImportError:
            # dotenv 未安装时手动解析 .env
            with open(_env_candidate, encoding="utf-8") as _f:
                for _line in _f:
                    _line = _line.strip()
                    if _line and not _line.startswith("#") and "=" in _line:
                        _k, _, _v = _line.partition("=")
                        _k, _v = _k.strip(), _v.strip()
                        if _k and _k not in os.environ:
                            os.environ[_k] = _v
        break

try:
    from tqdm import tqdm

    HAS_TQDM = True
except ImportError:
    HAS_TQDM = False


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TIANZHI_SCRIPT = PROJECT_ROOT / "scripts" / "tianzhi" / "scripts" / "fetch_tianzhi_daily_top.py"
CHANGDU_SCRIPT = PROJECT_ROOT / "scripts" / "changdu" / "scripts" / "scrapper.py"
SPLITTER_SCRIPT = PROJECT_ROOT / "novel_splitter1.0.py"
DEFAULT_TIANZHI_USERNAME = "18226797849@163.com"
DEFAULT_TIANZHI_PASSWORD = "123456"


@dataclass
class CandidateBook:
    date: dt.date
    rank: int
    book_id: str
    title: str
    rank_count: int = 0
    first_rank_time: str = ""
    publish_time: str = ""


@dataclass
class FetchResult:
    status: str
    source_text: str = ""
    reason: str = ""


@dataclass
class SplitResult:
    status: str
    reason: str = ""


@dataclass
class RunSummary:
    business_day: dt.date
    total_top_rows: int
    rank_once_candidates: int
    fetch_success: int = 0
    fetch_not_found: int = 0
    fetch_error: int = 0
    split_done: int = 0
    split_failed: int = 0
    fetch_not_found_reasons: dict[str, int] | None = None
    fetch_error_reasons: dict[str, int] | None = None
    split_failed_reasons: dict[str, int] | None = None

    def __post_init__(self) -> None:
        self.fetch_not_found_reasons = dict(self.fetch_not_found_reasons or {})
        self.fetch_error_reasons = dict(self.fetch_error_reasons or {})
        self.split_failed_reasons = dict(self.split_failed_reasons or {})

    @property
    def searchable_count(self) -> int:
        return self.fetch_success

    def record(self, status: str, reason: str = "") -> None:
        normalized = (reason or "").strip()
        if status == "already_done":
            self.fetch_success += 1
            self.split_done += 1
            return
        if status == "split_done":
            self.fetch_success += 1
            self.split_done += 1
            return
        if status == "split_failed":
            self.fetch_success += 1
            self.split_failed += 1
            key = normalized or "拆解失败"
            self.split_failed_reasons[key] = self.split_failed_reasons.get(key, 0) + 1
            return
        if status == "not_found":
            self.fetch_not_found += 1
            key = normalized or "changdu 未返回可用内容"
            self.fetch_not_found_reasons[key] = self.fetch_not_found_reasons.get(key, 0) + 1
            return
        if status == "fetch_error":
            self.fetch_error += 1
            key = normalized or "抓取异常"
            self.fetch_error_reasons[key] = self.fetch_error_reasons.get(key, 0) + 1

    def to_human_lines(self) -> list[str]:
        lines = [
            (
                f"Top{self.total_top_rows} 榜单中，上榜次数=1 的目标书籍有 {self.rank_once_candidates} 本；"
                f"其中 {self.searchable_count} 本可在常读后台搜到并进入抓取流程，"
                f"{self.split_done} 本已成功完成拆解。"
            )
        ]
        fragments = [
            *self._reason_fragments(self.fetch_error_reasons),
            *self._reason_fragments(self.fetch_not_found_reasons),
            *self._reason_fragments(self.split_failed_reasons),
        ]
        if fragments:
            lines.append("异常/未完成明细：" + "；".join(fragments) + "。")
        return lines

    def to_dict(self) -> dict:
        return {
            "business_day": self.business_day.isoformat(),
            "total_top_rows": self.total_top_rows,
            "rank_once_candidates": self.rank_once_candidates,
            "searchable_count": self.searchable_count,
            "fetch_success": self.fetch_success,
            "fetch_not_found": self.fetch_not_found,
            "fetch_error": self.fetch_error,
            "split_done": self.split_done,
            "split_failed": self.split_failed,
            "fetch_not_found_reasons": dict(self.fetch_not_found_reasons),
            "fetch_error_reasons": dict(self.fetch_error_reasons),
            "split_failed_reasons": dict(self.split_failed_reasons),
            "human_summary": self.to_human_lines(),
        }

    @staticmethod
    def _reason_fragments(reason_map: dict[str, int]) -> list[str]:
        return [
            f"{count} 本因 {reason}"
            for reason, count in sorted(reason_map.items(), key=lambda item: (-item[1], item[0]))
        ]


class RunLogger:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def info(self, message: str) -> None:
        timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {message}\n")


class ConsoleProgress:
    def __init__(self, total: int):
        self.total = max(0, int(total))
        self.completed = 0
        self.current_status = ""
        self._bar = None

    def start(self) -> None:
        if HAS_TQDM:
            self._bar = tqdm(total=self.total, desc="榜单拆解进度", unit="本", dynamic_ncols=True)
        else:
            print(f"开始处理，共 {self.total} 本")

    def update_status(self, status: str) -> None:
        self.current_status = str(status or "").strip()
        if self._bar is not None:
            self._bar.set_postfix_str(self.current_status[:80], refresh=True)
        elif self.current_status:
            print(f"[进度] {self.completed}/{self.total} {self.current_status}")

    def advance(self, step: int = 1) -> None:
        increment = max(0, int(step))
        self.completed += increment
        if self._bar is not None:
            self._bar.update(increment)
        elif self.current_status:
            print(f"[完成] {self.completed}/{self.total} {self.current_status}")

    def finish(self) -> None:
        if self._bar is not None:
            self._bar.close()
            self._bar = None
        elif self.total:
            print(f"处理完成，共 {self.completed}/{self.total} 本")


def load_module(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def yesterday_from_today(today: Optional[dt.date] = None) -> dt.date:
    current = today or dt.date.today()
    return current - dt.timedelta(days=1)


def safe_name(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", str(text or "").strip())
    return cleaned[:80].strip() or "untitled"


def filter_rank_once_rows(rows: list, business_day: dt.date, top_n: int = 20) -> list[CandidateBook]:
    candidates: list[CandidateBook] = []
    for row in rows:
        if getattr(row, "day", None) != business_day:
            continue
        if int(getattr(row, "rank", 0) or 0) <= 0 or int(getattr(row, "rank", 0) or 0) > top_n:
            continue
        if int(getattr(row, "rank_count", 0) or 0) != 1:
            continue
        candidates.append(
            CandidateBook(
                date=business_day,
                rank=int(row.rank),
                book_id=str(row.book_id).strip(),
                title=str(row.title).strip(),
                rank_count=int(getattr(row, "rank_count", 0) or 0),
                first_rank_time=str(getattr(row, "first_rank_time", "") or "").strip(),
                publish_time=str(getattr(row, "publish_time", "") or "").strip(),
            )
        )
    candidates.sort(key=lambda item: (item.rank, item.book_id))
    return candidates


def write_candidates_csv(path: Path, candidates: list[CandidateBook]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "date",
                "rank",
                "book_id",
                "title",
                "rank_count",
                "first_rank_time",
                "publish_time",
            ],
        )
        writer.writeheader()
        for item in candidates:
            writer.writerow(
                {
                    "date": item.date.isoformat(),
                    "rank": item.rank,
                    "book_id": item.book_id,
                    "title": item.title,
                    "rank_count": item.rank_count,
                    "first_rank_time": item.first_rank_time,
                    "publish_time": item.publish_time,
                }
            )


@contextmanager
def pushd(path: Path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def cleanup_changdu_temp_files(base_dir: Path, book_id: str) -> None:
    for candidate in [base_dir / f"progress_{book_id}.json", base_dir / f"cache_{book_id}"]:
        if candidate.is_file():
            candidate.unlink()
        elif candidate.is_dir():
            for child in sorted(candidate.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()
            candidate.rmdir()


def prune_old_run_dirs(runs_dir: Path, business_day: dt.date, retain_days: int = 7) -> list[Path]:
    retain_window = max(0, int(retain_days))
    if retain_window <= 0:
        return []

    runs_path = Path(runs_dir)
    if not runs_path.exists():
        return []

    min_day = business_day - dt.timedelta(days=retain_window - 1)
    removed: list[Path] = []
    for child in sorted(runs_path.iterdir()):
        if not child.is_dir():
            continue
        try:
            day = dt.datetime.strptime(child.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if day < min_day:
            shutil.rmtree(child)
            removed.append(child)
    return removed


def build_changdu_fetcher(cookie: str, use_browser: bool = True) -> Callable[[CandidateBook], FetchResult]:
    changdu_mod = load_module("changdu_scrapper_runtime", CHANGDU_SCRIPT)
    scraper = changdu_mod.ChangduScraper(cookie=cookie)

    def fetch_source(book: CandidateBook) -> FetchResult:
        try:
            with tempfile.TemporaryDirectory(prefix=f"changdu_{book.book_id}_") as tmpdir:
                tmp_path = Path(tmpdir)
                with pushd(tmp_path):
                    chapters = scraper.get_chapter_list_auto(book.book_id, use_browser=use_browser)
                    if not chapters:
                        cleanup_changdu_temp_files(tmp_path, book.book_id)
                        return FetchResult(status="not_found", reason="changdu 未返回章节列表")

                    output_path = tmp_path / f"novel_{book.book_id}.txt"
                    result = scraper.download_novel(
                        book_id=book.book_id,
                        output_file=str(output_path),
                        use_browser=use_browser,
                    )
                    if not result or not output_path.exists() or output_path.stat().st_size == 0:
                        cleanup_changdu_temp_files(tmp_path, book.book_id)
                        return FetchResult(status="not_found", reason="changdu 未返回正文内容")

                    source_text = output_path.read_text(encoding="utf-8").strip()
                    cleanup_changdu_temp_files(tmp_path, book.book_id)
                    if not source_text:
                        return FetchResult(status="not_found", reason="changdu 正文为空")
                    return FetchResult(status="success", source_text=source_text)
        except Exception as exc:
            return FetchResult(status="fetch_error", reason=str(exc).strip() or "抓取异常")

    return fetch_source


def build_splitter_runner(
    splitter_script: Path,
    python_bin: str,
    fast_history: bool = False,
) -> Callable[[Path, Path], SplitResult]:
    def split_source(source_path: Path, output_path: Path) -> SplitResult:
        command = [python_bin, str(splitter_script), str(source_path), "-o", str(output_path)]
        if fast_history:
            command.append("--fast-history")
        completed = subprocess.run(command, capture_output=True, text=True)
        if completed.returncode != 0:
            message = (completed.stderr or completed.stdout or "拆解脚本执行失败").strip()
            return SplitResult(status="error", reason=message)
        if not output_path.exists() or output_path.stat().st_size == 0:
            return SplitResult(status="error", reason="拆解结果文件未生成")
        return SplitResult(status="success")

    return split_source


class DailyRankOnceOrchestrator:
    def __init__(
        self,
        runs_dir: Path,
        fetch_source: Callable[[CandidateBook], FetchResult],
        split_source: Callable[[Path, Path], SplitResult],
    ):
        self.runs_dir = Path(runs_dir)
        self.fetch_source = fetch_source
        self.split_source = split_source

    def prepare_run_dir(self, business_day: dt.date) -> Path:
        run_dir = self.runs_dir / business_day.isoformat()
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    @staticmethod
    def _write_summary(path: Path, summary: RunSummary) -> None:
        path.write_text(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    def run_from_candidates(
        self,
        candidates: list[CandidateBook],
        business_day: dt.date,
        total_top_rows: Optional[int] = None,
        run_dir: Optional[Path] = None,
        logger: Optional[RunLogger] = None,
    ) -> Path:
        target_dir = Path(run_dir) if run_dir else self.prepare_run_dir(business_day)
        run_logger = logger or RunLogger(target_dir / "run.log")
        progress = ConsoleProgress(total=len(candidates))
        run_summary = RunSummary(
            business_day=business_day,
            total_top_rows=int(total_top_rows if total_top_rows is not None else len(candidates)),
            rank_once_candidates=len(candidates),
        )

        write_candidates_csv(target_dir / "top20_rank_once.csv", candidates)
        run_logger.info(f"业务日期={business_day.isoformat()}，目标书籍数={len(candidates)}")
        run_logger.info("正文抓取阶段开始")
        fetch_success_books: list[tuple[CandidateBook, Path]] = []
        fetch_status_counter: dict[str, int] = {}
        progress.start()
        try:
            for book in candidates:
                progress.update_status(f"book_id={book.book_id} 抓取正文")
                status, reason, source_path = self._fetch_one_book(book, target_dir, run_logger)
                fetch_status_counter[status] = fetch_status_counter.get(status, 0) + 1
                if status == "fetched" and source_path is not None:
                    fetch_success_books.append((book, source_path))
                else:
                    run_summary.record(status, reason)
                progress.advance()
        finally:
            progress.finish()

        fetch_counter_summary = (
            ", ".join(f"{key}={value}" for key, value in sorted(fetch_status_counter.items())) or "no_books=0"
        )
        run_logger.info(f"正文抓取阶段完成：{fetch_counter_summary}")

        split_progress = ConsoleProgress(total=len(fetch_success_books))
        split_status_counter: dict[str, int] = {}
        run_logger.info(f"拆解阶段开始：待拆解书籍数={len(fetch_success_books)}")
        split_progress.start()
        try:
            for book, source_path in fetch_success_books:
                split_progress.update_status(f"book_id={book.book_id} 正在拆解")
                status, reason = self._split_one_book(book, source_path, run_logger)
                split_status_counter[status] = split_status_counter.get(status, 0) + 1
                run_summary.record(status, reason)
                split_progress.advance()
        finally:
            split_progress.finish()

        split_counter_summary = (
            ", ".join(f"{key}={value}" for key, value in sorted(split_status_counter.items())) or "no_split_books=0"
        )
        run_logger.info(f"拆解阶段完成：{split_counter_summary}")
        for line in run_summary.to_human_lines():
            run_logger.info(f"结果汇总：{line}")
        self._write_summary(target_dir / "summary.json", run_summary)
        return target_dir

    def _fetch_one_book(
        self,
        book: CandidateBook,
        run_dir: Path,
        logger: RunLogger,
    ) -> tuple[str, str, Optional[Path]]:
        book_dir = run_dir / f"{book.book_id}_{safe_name(book.title)}"
        book_dir.mkdir(parents=True, exist_ok=True)

        meta = {
            "date": book.date.isoformat(),
            "rank": book.rank,
            "book_id": book.book_id,
            "title": book.title,
            "rank_count": book.rank_count,
            "first_rank_time": book.first_rank_time,
            "publish_time": book.publish_time,
            "status": "pending",
            "fail_reason": "",
        }
        meta_path = book_dir / "meta.json"
        source_path = book_dir / "source.txt"
        split_path = book_dir / "split_result.txt"

        if meta_path.exists():
            try:
                existing_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(existing_meta, dict):
                    meta.update(existing_meta)
            except Exception:
                pass
        self._write_meta(meta_path, meta)

        if split_path.exists() and split_path.stat().st_size > 0:
            meta["status"] = "split_done"
            meta["fail_reason"] = ""
            self._write_meta(meta_path, meta)
            logger.info(f"book_id={book.book_id} 已存在拆解结果，跳过抓取与拆解")
            return "already_done", "", None

        if source_path.exists() and source_path.stat().st_size > 0:
            meta["status"] = "fetched"
            meta["fail_reason"] = ""
            self._write_meta(meta_path, meta)
            logger.info(f"book_id={book.book_id} 已存在 source.txt，跳过正文抓取")
            return "fetched", "", source_path

        logger.info(f"开始抓取正文 book_id={book.book_id} title={book.title} rank={book.rank}")
        fetch_result = self.fetch_source(book)
        if fetch_result.status != "success":
            reason = fetch_result.reason or "changdu 未返回可用内容"
            meta["status"] = "fetch_error" if fetch_result.status == "fetch_error" else "not_found"
            meta["fail_reason"] = reason
            (book_dir / "not_found.txt").write_text(reason, encoding="utf-8")
            self._write_meta(meta_path, meta)
            logger.info(f"book_id={book.book_id} {'抓取异常' if meta['status'] == 'fetch_error' else '抓取失败'}：{reason}")
            return meta["status"], reason, None

        source_path.write_text(fetch_result.source_text, encoding="utf-8")
        not_found_path = book_dir / "not_found.txt"
        if not_found_path.exists():
            not_found_path.unlink()
        meta["status"] = "fetched"
        meta["fail_reason"] = ""
        self._write_meta(meta_path, meta)
        logger.info(f"book_id={book.book_id} 正文抓取成功")
        return "fetched", "", source_path

    def _split_one_book(
        self,
        book: CandidateBook,
        source_path: Path,
        logger: RunLogger,
    ) -> tuple[str, str]:
        book_dir = source_path.parent
        meta_path = book_dir / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {
            "date": book.date.isoformat(),
            "rank": book.rank,
            "book_id": book.book_id,
            "title": book.title,
            "rank_count": book.rank_count,
            "first_rank_time": book.first_rank_time,
            "publish_time": book.publish_time,
            "status": "fetched",
            "fail_reason": "",
        }

        logger.info(f"开始拆解 book_id={book.book_id} title={book.title} rank={book.rank}")
        split_output = book_dir / "split_result.txt"
        split_result = self.split_source(source_path, split_output)
        if split_result.status != "success":
            reason = split_result.reason or "拆解失败"
            meta["status"] = "split_failed"
            meta["fail_reason"] = reason
            self._write_meta(meta_path, meta)
            logger.info(f"book_id={book.book_id} 拆解失败：{reason}")
            return "split_failed", reason

        meta["status"] = "split_done"
        meta["fail_reason"] = ""
        self._write_meta(meta_path, meta)
        logger.info(f"book_id={book.book_id} 处理成功")
        return "split_done", ""

    @staticmethod
    def _write_meta(path: Path, payload: dict) -> None:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="抓取前一日 Tianzhi Top20 中上榜次数=1 的小说并自动拆解")
    parser.add_argument("--target-date", default="", help="业务日期 YYYY-MM-DD；默认取昨日")
    parser.add_argument("--runs-dir", default=str(PROJECT_ROOT / "runs"), help="运行结果输出目录")
    parser.add_argument("--top-n", type=int, default=20, help="榜单名次上限，默认20")
    parser.add_argument("--retain-days", type=int, default=7, help="保留最近多少天的 runs 目录，默认7")
    parser.add_argument("--distributor", default="changdu", help="Tianzhi 渠道标识，默认 changdu")
    parser.add_argument("--tianzhi-username", default=DEFAULT_TIANZHI_USERNAME, help="Tianzhi 用户名")
    parser.add_argument("--tianzhi-password", default=DEFAULT_TIANZHI_PASSWORD, help="Tianzhi 密码")
    parser.add_argument("--changdu-cookie", default="", help="Changdu Cookie 字符串")
    parser.add_argument("--changdu-cookie-file", default="", help="Changdu Cookie 文件路径")
    parser.add_argument("--splitter-script", default=str(SPLITTER_SCRIPT), help="拆解脚本路径")
    parser.add_argument("--python-bin", default=sys.executable, help="Python 解释器路径")
    parser.add_argument("--no-browser", action="store_true", help="禁用 Playwright 兜底抓取")
    parser.add_argument("--high-quality-split", action="store_true", help="对历史任务禁用 fast_history，改走高质量拆解")
    return parser.parse_args()


def resolve_business_day(target_date_text: str) -> dt.date:
    if target_date_text.strip():
        return dt.datetime.strptime(target_date_text.strip(), "%Y-%m-%d").date()
    return yesterday_from_today()


def is_latin1_encodable(text: str) -> bool:
    try:
        str(text).encode("latin-1")
        return True
    except UnicodeEncodeError:
        return False


def cookie_string_from_json_file(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        parts = []
        for key, value in data.items():
            key_text = str(key).strip()
            value_text = str(value).strip()
            if key_text and value_text and is_latin1_encodable(key_text) and is_latin1_encodable(value_text):
                parts.append(f"{key_text}={value_text}")
        return "; ".join(parts)
    if isinstance(data, list):
        parts = []
        for item in data:
            if not isinstance(item, dict):
                continue
            key_text = str(item.get("name", "")).strip()
            value_text = str(item.get("value", "")).strip()
            if key_text and value_text and is_latin1_encodable(key_text) and is_latin1_encodable(value_text):
                parts.append(f"{key_text}={value_text}")
        return "; ".join(parts)
    raise ValueError(f"不支持的 Cookie JSON 结构: {path}")


def extract_cookie_string_from_text(raw_text: str) -> str:
    text = raw_text.strip()
    if not text:
        return ""

    curl_cookie_match = re.search(r"--cookie\s+'([^']+)'", text, re.DOTALL)
    if curl_cookie_match:
        return curl_cookie_match.group(1).strip()

    curl_cookie_match = re.search(r'--cookie\s+"([^"]+)"', text, re.DOTALL)
    if curl_cookie_match:
        return curl_cookie_match.group(1).strip()

    return text


def resolve_changdu_cookie(args: argparse.Namespace) -> str:
    if args.changdu_cookie.strip():
        return args.changdu_cookie.strip()
    if args.changdu_cookie_file.strip():
        cookie_path = Path(args.changdu_cookie_file)
        if cookie_path.suffix.lower() == ".json":
            return cookie_string_from_json_file(cookie_path)
        return extract_cookie_string_from_text(cookie_path.read_text(encoding="utf-8"))
    env_cookie = os.getenv("CHANGDU_COOKIE", "").strip()
    if env_cookie:
        return extract_cookie_string_from_text(env_cookie)
    default_cookie_file = CHANGDU_SCRIPT.parent / "cookie.txt"
    if default_cookie_file.exists():
        return extract_cookie_string_from_text(default_cookie_file.read_text(encoding="utf-8"))
    raise ValueError("缺少 Changdu Cookie，请通过 --changdu-cookie / --changdu-cookie-file / CHANGDU_COOKIE 提供")


def fetch_candidates_from_tianzhi(
    business_day: dt.date,
    username: str,
    password: str,
    distributor: str,
    top_n: int,
) -> tuple[list[CandidateBook], int]:
    tianzhi_mod = load_module("tianzhi_daily_top_runtime", TIANZHI_SCRIPT)
    session = tianzhi_mod.requests.Session()
    tianzhi_mod.login(session, username, password)
    payload = tianzhi_mod.list_one_day(session, day_text=business_day.isoformat(), distributor=distributor)
    rows = tianzhi_mod.parse_top_rows_from_list_payload(day=business_day, payload=payload, top_n=top_n)
    candidates = filter_rank_once_rows(rows, business_day=business_day, top_n=top_n)
    return candidates, len(rows)


def resolve_tianzhi_credentials(args: argparse.Namespace) -> tuple[str, str]:
    username = (args.tianzhi_username or os.getenv("TIANZHI_USERNAME", "") or DEFAULT_TIANZHI_USERNAME).strip()
    password = (args.tianzhi_password or os.getenv("TIANZHI_PASSWORD", "") or DEFAULT_TIANZHI_PASSWORD).strip()
    if not username or not password:
        raise ValueError("缺少 Tianzhi 账号或密码，请通过参数或环境变量 TIANZHI_USERNAME/TIANZHI_PASSWORD 提供")
    return username, password


def main() -> int:
    args = parse_args()
    business_day = resolve_business_day(args.target_date)
    runs_dir = Path(args.runs_dir).resolve()
    placeholder_fetch = lambda book: FetchResult(status="not_found", reason="未初始化")
    placeholder_split = lambda source_path, output_path: SplitResult(status="error", reason="未初始化")
    orchestrator = DailyRankOnceOrchestrator(runs_dir=runs_dir, fetch_source=placeholder_fetch, split_source=placeholder_split)

    run_dir = orchestrator.prepare_run_dir(business_day)
    logger = RunLogger(run_dir / "run.log")
    logger.info("开始执行每日 rank_count=1 自动拆解任务")
    logger.info(f"业务日期={business_day.isoformat()}")
    removed_dirs = prune_old_run_dirs(runs_dir=runs_dir, business_day=business_day, retain_days=args.retain_days)
    if removed_dirs:
        logger.info(
            "已清理超出保留窗口的 runs 目录："
            + "、".join(path.name for path in removed_dirs)
        )
    else:
        logger.info(f"runs 目录保留策略已检查：保留最近 {max(0, int(args.retain_days))} 天")

    try:
        username, password = resolve_tianzhi_credentials(args)
        cookie = resolve_changdu_cookie(args)
        candidates, total_top_rows = fetch_candidates_from_tianzhi(
            business_day=business_day,
            username=username,
            password=password,
            distributor=args.distributor,
            top_n=args.top_n,
        )
        logger.info(
            f"Tianzhi 榜单抓取成功，Top{total_top_rows} 中筛出 rank_count=1 的目标书籍数={len(candidates)}"
        )

        fetch_source = build_changdu_fetcher(cookie=cookie, use_browser=not args.no_browser)
        split_source = build_splitter_runner(
            Path(args.splitter_script).resolve(),
            args.python_bin,
            fast_history=not args.high_quality_split,
        )
        orchestrator.fetch_source = fetch_source
        orchestrator.split_source = split_source
        orchestrator.run_from_candidates(
            candidates,
            business_day,
            total_top_rows=total_top_rows,
            run_dir=run_dir,
            logger=logger,
        )

        # ── 补拆阶段：对 split_failed 的书籍自动重试一次 ──
        summary_path = run_dir / "summary.json"
        retry_needed = False
        if summary_path.exists():
            try:
                summary_data = json.loads(summary_path.read_text(encoding="utf-8"))
                if int(summary_data.get("split_failed", 0)) > 0:
                    retry_needed = True
            except Exception:
                pass

        if retry_needed:
            failed_count = int(summary_data.get("split_failed", 0))
            logger.info(f"检测到 {failed_count} 本拆解失败，启动自动补拆（重试1次）")
            # 重跑会自动跳过已有 split_result.txt 的书，只重试失败的
            orchestrator.run_from_candidates(
                candidates,
                business_day,
                total_top_rows=total_top_rows,
                run_dir=run_dir,
                logger=logger,
            )
            logger.info("自动补拆阶段完成")

        return 0
    except Exception as exc:
        logger.info(f"任务失败：{exc}")
        raise


if __name__ == "__main__":
    raise SystemExit(main())
