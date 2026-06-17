from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path("/tmp/wenciai_cookie_fix/novel-splitter")
GUARD_PATH = PROJECT_ROOT / "scripts" / "headless_guard.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class HeadlessGuardTests(unittest.TestCase):
    def test_is_headless_browser_command_matches_playwright_chromium(self):
        guard = load_module("headless_guard_runtime_match", GUARD_PATH)

        self.assertTrue(
            guard.is_headless_browser_command(
                "/ms-playwright/chromium-114/chrome-linux/chrome --headless=new --disable-gpu"
            )
        )

    def test_is_headless_browser_command_skips_guard_process(self):
        guard = load_module("headless_guard_runtime_skip", GUARD_PATH)

        self.assertFalse(
            guard.is_headless_browser_command(
                "python3 /www/wwwroot/wenciai_v3/novel-splitter/scripts/headless_guard.py --loop"
            )
        )

    def test_evaluate_process_hits_single_rss_threshold(self):
        guard = load_module("headless_guard_runtime_rss", GUARD_PATH)

        process = guard.ProcessInfo(pid=123, rss_kb=950 * 1024, etimes_seconds=600, command="chrome-headless")
        decision = guard.evaluate_process(
            process=process,
            total_rss_kb=950 * 1024,
            available_kb=4096 * 1024,
            max_rss_mb=900,
            max_total_rss_mb=1200,
            min_available_mb=1536,
            min_age_seconds=180,
        )

        self.assertTrue(decision.should_kill)
        self.assertIn("单进程 RSS=950MB >= 900MB", decision.reasons)

    def test_evaluate_process_hits_total_and_mem_pressure_threshold(self):
        guard = load_module("headless_guard_runtime_pressure", GUARD_PATH)

        process = guard.ProcessInfo(pid=124, rss_kb=400 * 1024, etimes_seconds=600, command="chromium --headless")
        decision = guard.evaluate_process(
            process=process,
            total_rss_kb=1500 * 1024,
            available_kb=1024 * 1024,
            max_rss_mb=900,
            max_total_rss_mb=1200,
            min_available_mb=1536,
            min_age_seconds=180,
        )

        self.assertTrue(decision.should_kill)
        self.assertIn("总 RSS=1500MB >= 1200MB", decision.reasons)
        self.assertIn("可用内存=1024MB <= 1536MB", decision.reasons)

    def test_evaluate_process_skips_new_processes(self):
        guard = load_module("headless_guard_runtime_age", GUARD_PATH)

        process = guard.ProcessInfo(pid=125, rss_kb=1500 * 1024, etimes_seconds=30, command="chrome-headless")
        decision = guard.evaluate_process(
            process=process,
            total_rss_kb=1500 * 1024,
            available_kb=512 * 1024,
            max_rss_mb=900,
            max_total_rss_mb=1200,
            min_available_mb=1536,
            min_age_seconds=180,
        )

        self.assertFalse(decision.should_kill)
        self.assertEqual([], decision.reasons)


if __name__ == "__main__":
    unittest.main()
