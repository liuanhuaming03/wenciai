from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path("/tmp/wenciai_cookie_fix/novel-splitter")
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "history_watchdog.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class HistoryWatchdogTests(unittest.TestCase):
    def test_build_recovery_plan_requests_pipeline_when_summary_missing(self):
        watchdog = load_module("history_watchdog_missing_summary", SCRIPT_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            date_dir = Path(tmpdir) / "2026-06-16"
            date_dir.mkdir(parents=True)

            state = watchdog.inspect_date_dir("2026-06-16", date_dir)
            plan = watchdog.build_recovery_plan(state)

            self.assertTrue(plan.needs_pipeline)
            self.assertFalse(plan.needs_rerun)

    def test_build_recovery_plan_requests_rerun_for_existing_sources_without_results(self):
        watchdog = load_module("history_watchdog_rerun", SCRIPT_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            date_dir = Path(tmpdir) / "2026-06-16"
            book_dir = date_dir / "1001_示例书"
            book_dir.mkdir(parents=True)
            (book_dir / "source.txt").write_text("正文", encoding="utf-8")
            (date_dir / "summary.json").write_text(
                json.dumps(
                    {
                        "business_day": "2026-06-16",
                        "rank_once_candidates": 1,
                        "split_done": 0,
                    }
                ),
                encoding="utf-8",
            )

            state = watchdog.inspect_date_dir("2026-06-16", date_dir)
            plan = watchdog.build_recovery_plan(state)

            self.assertFalse(plan.needs_pipeline)
            self.assertTrue(plan.needs_rerun)

    def test_build_recovery_plan_requests_pipeline_when_sources_are_missing(self):
        watchdog = load_module("history_watchdog_pipeline", SCRIPT_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            date_dir = Path(tmpdir) / "2026-06-16"
            date_dir.mkdir(parents=True)
            (date_dir / "summary.json").write_text(
                json.dumps(
                    {
                        "business_day": "2026-06-16",
                        "rank_once_candidates": 5,
                        "split_done": 0,
                    }
                ),
                encoding="utf-8",
            )

            state = watchdog.inspect_date_dir("2026-06-16", date_dir)
            plan = watchdog.build_recovery_plan(state)

            self.assertTrue(plan.needs_pipeline)
            self.assertFalse(plan.needs_rerun)

    def test_build_recovery_plan_skips_completed_date(self):
        watchdog = load_module("history_watchdog_done", SCRIPT_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            date_dir = Path(tmpdir) / "2026-06-16"
            first = date_dir / "1001_第一本"
            second = date_dir / "1002_第二本"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            (first / "source.txt").write_text("正文1", encoding="utf-8")
            (first / "split_result.txt").write_text("拆解1", encoding="utf-8")
            (second / "source.txt").write_text("正文2", encoding="utf-8")
            (second / "split_result.txt").write_text("拆解2", encoding="utf-8")
            (date_dir / "summary.json").write_text(
                json.dumps(
                    {
                        "business_day": "2026-06-16",
                        "rank_once_candidates": 2,
                        "split_done": 2,
                    }
                ),
                encoding="utf-8",
            )

            state = watchdog.inspect_date_dir("2026-06-16", date_dir)
            plan = watchdog.build_recovery_plan(state)

            self.assertFalse(plan.needs_pipeline)
            self.assertFalse(plan.needs_rerun)


if __name__ == "__main__":
    unittest.main()
