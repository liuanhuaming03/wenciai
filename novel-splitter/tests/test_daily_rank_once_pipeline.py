from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path


PROJECT_ROOT = Path("/Users/anan/PycharmProjects/wenciai/novel-splitter")
PIPELINE_PATH = PROJECT_ROOT / "scripts" / "daily_rank_once_pipeline.py"
TIANZHI_PATH = PROJECT_ROOT / "scripts" / "tianzhi" / "scripts" / "fetch_tianzhi_daily_top.py"
SPLITTER_PATH = PROJECT_ROOT / "novel_splitter1.0.py"
SCRAPPER_PATH = PROJECT_ROOT / "scripts" / "changdu" / "scripts" / "scrapper.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class DailyRankOncePipelineTests(unittest.TestCase):
    def test_prune_old_run_dirs_keeps_latest_seven_days(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_prune", PIPELINE_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            runs_dir = Path(tmpdir)
            for date_text in [
                "2026-04-20",
                "2026-04-21",
                "2026-04-22",
                "2026-04-23",
                "2026-04-24",
                "2026-04-25",
                "2026-04-26",
                "2026-04-27",
                "2026-04-28",
            ]:
                (runs_dir / date_text).mkdir()
            (runs_dir / "misc").mkdir()

            removed = pipeline_mod.prune_old_run_dirs(
                runs_dir=runs_dir,
                business_day=dt.date(2026, 4, 28),
                retain_days=7,
            )

            self.assertEqual(["2026-04-20", "2026-04-21"], [item.name for item in removed])
            self.assertFalse((runs_dir / "2026-04-20").exists())
            self.assertFalse((runs_dir / "2026-04-21").exists())
            self.assertTrue((runs_dir / "2026-04-22").exists())
            self.assertTrue((runs_dir / "2026-04-28").exists())
            self.assertTrue((runs_dir / "misc").exists())

    def test_console_progress_tracks_total_and_completed_books(self):
        pipeline_mod = load_module("daily_rank_once_pipeline", PIPELINE_PATH)

        progress = pipeline_mod.ConsoleProgress(total=4)
        progress.start()
        progress.update_status("抓取第1本")
        progress.advance()
        progress.finish()

        self.assertEqual(4, progress.total)
        self.assertEqual(1, progress.completed)
        self.assertEqual("抓取第1本", progress.current_status)

    def test_cookie_string_from_json_file_skips_non_latin_cookie_values(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_cookie", PIPELINE_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_json = Path(tmpdir) / "cookie.json"
            cookie_json.write_text(
                json.dumps(
                    {
                        "sessionid": "abc123",
                        "distributorName": "余梨小说",
                        "appId": "40012831",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            cookie_text = pipeline_mod.cookie_string_from_json_file(cookie_json)

            self.assertIn("sessionid=abc123", cookie_text)
            self.assertIn("appId=40012831", cookie_text)
            self.assertNotIn("distributorName=", cookie_text)

    def test_resolve_changdu_cookie_extracts_cookie_from_curl_context_file(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_cookie_context", PIPELINE_PATH)

        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_file = Path(tmpdir) / "changdu_cookie_full_context.txt"
            cookie_file.write_text(
                "\n".join(
                    [
                        "curl 'https://www.changdupingtai.com/demo' \\",
                        "  -H 'appid: 40012831' \\",
                        "  --cookie 'sessionid=abc123; appId=40012831; distributorId=1788482727022627'",
                    ]
                ),
                encoding="utf-8",
            )
            args = SimpleNamespace(
                changdu_cookie="",
                changdu_cookie_file=str(cookie_file),
            )

            cookie_text = pipeline_mod.resolve_changdu_cookie(args)

            self.assertEqual(
                "sessionid=abc123; appId=40012831; distributorId=1788482727022627",
                cookie_text,
            )

    def test_changdu_scraper_prefers_runtime_context_from_cookie(self):
        scrapper_mod = load_module("changdu_scrapper_runtime_context", SCRAPPER_PATH)

        scraper = scrapper_mod.ChangduScraper(
            (
                "sessionid=abc123; "
                "passport_csrf_token=csrf999; "
                "appId=40012831; "
                "appType=8; "
                "distributorId=1788482727022627; "
                "adUserId=1755285862233752"
            ),
            delay_range=(0, 0),
            max_retries=1,
        )

        cookies = scraper.session.cookies.get_dict(domain=".changdupingtai.com")

        self.assertEqual("40012831", scraper.session.headers["appid"])
        self.assertEqual("8", scraper.session.headers["apptype"])
        self.assertEqual("1788482727022627", scraper.session.headers["distributorid"])
        self.assertEqual("1755285862233752", scraper.session.headers["aduserid"])
        self.assertEqual("csrf999", cookies["passport_csrf_token"])
        self.assertEqual("csrf999", cookies["passport_csrf_token_default"])
        self.assertEqual("1788482727022627", cookies["distributorId"])
        self.assertEqual("40012831", cookies["appId"])
        self.assertEqual("8", cookies["appType"])

    def test_filter_rank_once_rows_keeps_only_target_day_top20_rank_count_1(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_filter", PIPELINE_PATH)
        tianzhi_mod = load_module("tianzhi_fetch_filter", TIANZHI_PATH)

        business_day = dt.date(2026, 4, 27)
        rows = [
            tianzhi_mod.TopRow(day=business_day, rank=1, book_id="1001", title="A", rank_count=1),
            tianzhi_mod.TopRow(day=business_day, rank=20, book_id="1002", title="B", rank_count=1),
            tianzhi_mod.TopRow(day=business_day, rank=21, book_id="1003", title="C", rank_count=1),
            tianzhi_mod.TopRow(day=business_day, rank=3, book_id="1004", title="D", rank_count=2),
            tianzhi_mod.TopRow(day=business_day - dt.timedelta(days=1), rank=2, book_id="1005", title="E", rank_count=1),
        ]

        candidates = pipeline_mod.filter_rank_once_rows(rows, business_day=business_day, top_n=20)

        self.assertEqual(["1001", "1002"], [item.book_id for item in candidates])

    def test_run_from_candidates_fetches_all_books_before_splitting(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_order", PIPELINE_PATH)
        business_day = dt.date(2026, 4, 27)

        first = pipeline_mod.CandidateBook(
            date=business_day,
            rank=1,
            book_id="3001",
            title="第一本",
            rank_count=1,
        )
        second = pipeline_mod.CandidateBook(
            date=business_day,
            rank=2,
            book_id="3002",
            title="第二本",
            rank_count=1,
        )

        call_order: list[str] = []

        def fake_fetch(book):
            call_order.append(f"fetch:{book.book_id}")
            if book.book_id == "3001":
                return pipeline_mod.FetchResult(status="success", source_text="第一本正文")
            return pipeline_mod.FetchResult(status="not_found", reason="changdu 未返回章节列表")

        def fake_split(source_path: Path, output_path: Path):
            call_order.append(f"split:{source_path.parent.name}")
            output_path.write_text("拆解结果", encoding="utf-8")
            return pipeline_mod.SplitResult(status="success")

        with tempfile.TemporaryDirectory() as tmpdir:
            orchestrator = pipeline_mod.DailyRankOnceOrchestrator(
                runs_dir=Path(tmpdir),
                fetch_source=fake_fetch,
                split_source=fake_split,
            )

            orchestrator.run_from_candidates([first, second], business_day)

        self.assertEqual(
            [
                "fetch:3001",
                "fetch:3002",
                "split:3001_第一本",
            ],
            call_order,
        )

    def test_run_from_candidates_writes_split_outputs_and_not_found_artifacts(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_outputs", PIPELINE_PATH)
        business_day = dt.date(2026, 4, 27)

        success = pipeline_mod.CandidateBook(
            date=business_day,
            rank=1,
            book_id="2001",
            title="成功书",
            rank_count=1,
        )
        missing = pipeline_mod.CandidateBook(
            date=business_day,
            rank=2,
            book_id="2002",
            title="缺失书",
            rank_count=1,
        )

        def fake_fetch(book):
            if book.book_id == "2001":
                return pipeline_mod.FetchResult(status="success", source_text="第一章\n正文")
            return pipeline_mod.FetchResult(status="not_found", reason="changdu 未返回章节列表")

        def fake_split(source_path: Path, output_path: Path):
            output_path.write_text("拆解结果", encoding="utf-8")
            return pipeline_mod.SplitResult(status="success")

        with tempfile.TemporaryDirectory() as tmpdir:
            orchestrator = pipeline_mod.DailyRankOnceOrchestrator(
                runs_dir=Path(tmpdir),
                fetch_source=fake_fetch,
                split_source=fake_split,
            )

            run_dir = orchestrator.run_from_candidates([success, missing], business_day)

            success_dir = run_dir / "2001_成功书"
            missing_dir = run_dir / "2002_缺失书"

            self.assertTrue((run_dir / "top20_rank_once.csv").exists())
            self.assertTrue((run_dir / "run.log").exists())
            self.assertTrue((run_dir / "summary.json").exists())
            self.assertEqual("第一章\n正文", (success_dir / "source.txt").read_text(encoding="utf-8"))
            self.assertEqual("拆解结果", (success_dir / "split_result.txt").read_text(encoding="utf-8"))

            success_meta = json.loads((success_dir / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual("split_done", success_meta["status"])

            self.assertTrue((missing_dir / "not_found.txt").exists())
            missing_meta = json.loads((missing_dir / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual("not_found", missing_meta["status"])
            self.assertEqual("changdu 未返回章节列表", missing_meta["fail_reason"])

            log_text = (run_dir / "run.log").read_text(encoding="utf-8")
            self.assertIn("Top2 榜单中，上榜次数=1 的目标书籍有 2 本", log_text)
            self.assertIn("1 本可在常读后台搜到并进入抓取流程，1 本已成功完成拆解", log_text)
            self.assertIn("1 本因 changdu 未返回章节列表", log_text)

            summary_data = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual("2026-04-27", summary_data["business_day"])
            self.assertEqual(2, summary_data["rank_once_candidates"])
            self.assertEqual(1, summary_data["searchable_count"])
            self.assertEqual(1, summary_data["split_done"])
            self.assertEqual(1, summary_data["fetch_not_found"])
            self.assertEqual({"changdu 未返回章节列表": 1}, summary_data["fetch_not_found_reasons"])
            self.assertIn("Top2 榜单中，上榜次数=1 的目标书籍有 2 本", summary_data["human_summary"][0])

    def test_run_from_candidates_reuses_existing_source_without_refetch(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_resume_source", PIPELINE_PATH)
        business_day = dt.date(2026, 4, 28)
        book = pipeline_mod.CandidateBook(
            date=business_day,
            rank=1,
            book_id="4001",
            title="断点书",
            rank_count=1,
        )
        calls: list[str] = []

        def fake_fetch(_book):
            calls.append("fetch")
            return pipeline_mod.FetchResult(status="success", source_text="不该重新抓取")

        def fake_split(source_path: Path, output_path: Path):
            calls.append(f"split:{source_path.read_text(encoding='utf-8')}")
            output_path.write_text("续跑拆解结果", encoding="utf-8")
            return pipeline_mod.SplitResult(status="success")

        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / business_day.isoformat()
            book_dir = run_dir / "4001_断点书"
            book_dir.mkdir(parents=True)
            (book_dir / "source.txt").write_text("已有正文", encoding="utf-8")

            orchestrator = pipeline_mod.DailyRankOnceOrchestrator(
                runs_dir=Path(tmpdir),
                fetch_source=fake_fetch,
                split_source=fake_split,
            )
            orchestrator.run_from_candidates([book], business_day, run_dir=run_dir)

            self.assertEqual(["split:已有正文"], calls)
            self.assertEqual("续跑拆解结果", (book_dir / "split_result.txt").read_text(encoding="utf-8"))

    def test_run_from_candidates_skips_books_with_existing_split_result(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_resume_split", PIPELINE_PATH)
        business_day = dt.date(2026, 4, 28)
        book = pipeline_mod.CandidateBook(
            date=business_day,
            rank=1,
            book_id="4002",
            title="已完成书",
            rank_count=1,
        )
        calls: list[str] = []

        def fake_fetch(_book):
            calls.append("fetch")
            return pipeline_mod.FetchResult(status="success", source_text="不该抓取")

        def fake_split(_source_path: Path, _output_path: Path):
            calls.append("split")
            return pipeline_mod.SplitResult(status="success")

        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / business_day.isoformat()
            book_dir = run_dir / "4002_已完成书"
            book_dir.mkdir(parents=True)
            (book_dir / "source.txt").write_text("已有正文", encoding="utf-8")
            (book_dir / "split_result.txt").write_text("已有拆解", encoding="utf-8")

            orchestrator = pipeline_mod.DailyRankOnceOrchestrator(
                runs_dir=Path(tmpdir),
                fetch_source=fake_fetch,
                split_source=fake_split,
            )
            orchestrator.run_from_candidates([book], business_day, run_dir=run_dir)

            self.assertEqual([], calls)
            summary_data = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(1, summary_data["split_done"])
            self.assertEqual(1, summary_data["searchable_count"])

    def test_run_summary_records_fetch_error_and_split_failure_reasons(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_summary", PIPELINE_PATH)

        summary = pipeline_mod.RunSummary(
            business_day=dt.date(2026, 4, 27),
            total_top_rows=20,
            rank_once_candidates=10,
        )
        summary.record("split_done", "")
        summary.record("split_failed", "拆解结果文件未生成")
        summary.record("fetch_error", "cookie 限流")
        summary.record("not_found", "changdu 未返回章节列表")

        lines = summary.to_human_lines()

        self.assertIn("Top20 榜单中，上榜次数=1 的目标书籍有 10 本", lines[0])
        self.assertIn("2 本可在常读后台搜到并进入抓取流程，1 本已成功完成拆解", lines[0])
        self.assertIn("1 本因 cookie 限流", lines[1])
        self.assertIn("1 本因 changdu 未返回章节列表", lines[1])
        self.assertIn("1 本因 拆解结果文件未生成", lines[1])

        payload = summary.to_dict()
        self.assertEqual("2026-04-27", payload["business_day"])
        self.assertEqual(10, payload["rank_once_candidates"])
        self.assertEqual(2, payload["searchable_count"])
        self.assertEqual(1, payload["fetch_error"])
        self.assertEqual({"cookie 限流": 1}, payload["fetch_error_reasons"])

    def test_extract_relationship_data_from_result_builds_frontend_shape(self):
        splitter_mod = load_module("novel_splitter_runtime_for_relationships", SPLITTER_PATH)

        sample = """【一、世界观】
现代都市
【男/女频】：女频
【题材】：复仇翻案

【六、人物关系】
【关系总述】：围绕叶南星与前任、情敌、事业贵人的对立与协作展开。
【核心人物】
- 叶南星｜女主｜主角阵营｜清醒、隐忍、反击
- 傅淮川｜前任男主/反派｜对立阵营｜自负、背叛、失控
- 秦岚｜事业贵人｜助力阵营｜强势、护短、赏识
【核心关系】
- 叶南星 × 傅淮川：前任 / 对立；七年感情破裂后全面反击
- 叶南星 × 秦岚：上司 / 盟友；彼此赏识并共同推进反击

【七、人物小传】
1. 核心主角
（叶南星）
"""

        relationship_data = splitter_mod.extract_relationship_data_from_result(sample)

        self.assertEqual("围绕叶南星与前任、情敌、事业贵人的对立与协作展开。", relationship_data["relationship_summary"])
        self.assertEqual("叶南星", relationship_data["characters"][0]["name"])
        self.assertEqual("主角阵营", relationship_data["characters"][0]["group"])
        self.assertEqual("前任 / 对立", relationship_data["relationships"][0]["relation"])
        self.assertEqual("叶南星", relationship_data["relationships"][0]["source"])
        self.assertEqual("傅淮川", relationship_data["relationships"][0]["target"])


    def test_splitter_parse_args_supports_fast_history_flag(self):
        splitter_mod = load_module("novel_splitter_runtime_fast_flag", SPLITTER_PATH)

        original_argv = sys.argv[:]
        try:
            sys.argv = ["novel_splitter1.0.py", "input.txt", "--fast-history"]
            args = splitter_mod.parse_args()
        finally:
            sys.argv = original_argv

        self.assertTrue(args.fast_history)

    def test_build_splitter_runner_passes_fast_history_flag(self):
        pipeline_mod = load_module("daily_rank_once_pipeline_fast_runner", PIPELINE_PATH)

        captured = {}

        class FakeCompleted:
            def __init__(self):
                self.returncode = 0
                self.stdout = "ok"
                self.stderr = ""

        def fake_run(command, capture_output, text):
            captured["command"] = command
            output_path = Path(command[command.index("-o") + 1])
            output_path.write_text("拆解结果", encoding="utf-8")
            return FakeCompleted()

        original_run = pipeline_mod.subprocess.run
        pipeline_mod.subprocess.run = fake_run
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                source_path = Path(tmpdir) / "source.txt"
                output_path = Path(tmpdir) / "split_result.txt"
                source_path.write_text("正文", encoding="utf-8")

                runner = pipeline_mod.build_splitter_runner(
                    SPLITTER_PATH,
                    python_bin="python3",
                    fast_history=True,
                )
                result = runner(source_path, output_path)
        finally:
            pipeline_mod.subprocess.run = original_run

        self.assertEqual("success", result.status)
        self.assertIn("--fast-history", captured["command"])


if __name__ == "__main__":
    unittest.main()
