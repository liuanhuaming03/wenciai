from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from flask import Flask


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from routes.history_reference import init_history_reference_routes


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["date", "rank", "book_id", "title"])
        writer.writeheader()
        writer.writerows(rows)


def _seed_history_runs(tmp_path: Path) -> Path:
    runs_dir = tmp_path / "runs"
    day_dir = runs_dir / "2026-04-27"
    _write_csv(
        day_dir / "top20_rank_once.csv",
        [
            {"date": "2026-04-27", "rank": "3", "book_id": "1001", "title": "测试书A"},
            {"date": "2026-04-27", "rank": "4", "book_id": "1002", "title": "测试书B"},
        ],
    )

    book_dir = day_dir / "1001_测试书A"
    book_dir.mkdir(parents=True, exist_ok=True)
    (book_dir / "split_result.txt").write_text("【一、世界观】\n现实世界", encoding="utf-8")
    (book_dir / "meta.json").write_text(json.dumps({"status": "split_done"}, ensure_ascii=False), encoding="utf-8")
    return runs_dir


def _build_app(runs_dir: Path) -> Flask:
    app = Flask(__name__)
    init_history_reference_routes(app, runs_dir=runs_dir)
    return app


def test_history_reference_dates_returns_available_day(tmp_path: Path):
    app = _build_app(_seed_history_runs(tmp_path))
    client = app.test_client()

    response = client.get("/api/history_reference/dates?max_days=7")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["dates"][0]["date"] == "2026-04-27"
    assert payload["dates"][0]["available_count"] == 1


def test_history_reference_books_only_returns_finished_books(tmp_path: Path):
    app = _build_app(_seed_history_runs(tmp_path))
    client = app.test_client()

    response = client.get("/api/history_reference/books?date=2026-04-27")

    assert response.status_code == 200
    payload = response.get_json()
    assert len(payload["books"]) == 1
    assert payload["books"][0]["book_id"] == "1001"


def test_history_reference_detail_returns_split_result(tmp_path: Path):
    app = _build_app(_seed_history_runs(tmp_path))
    client = app.test_client()

    response = client.get("/api/history_reference/detail?date=2026-04-27&book_id=1001")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["title"] == "测试书A"
    assert "【一、世界观】" in payload["split_result"]
