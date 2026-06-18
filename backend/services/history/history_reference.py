from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path


def _parse_date(date_value: str | dt.date) -> dt.date:
    if isinstance(date_value, dt.date):
        return date_value
    return dt.datetime.strptime(str(date_value).strip(), "%Y-%m-%d").date()


def _safe_name(text: str) -> str:
    return str(text or "").strip().replace("/", "_")


def _book_dir_for(day_dir: Path, book_id: str, title: str) -> Path:
    return day_dir / f"{book_id}_{_safe_name(title)}"


def _read_top_csv(day_dir: Path) -> list[dict]:
    csv_path = day_dir / "top20_rank_once.csv"
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _has_split_result(day_dir: Path, row: dict) -> bool:
    book_dir = _book_dir_for(day_dir, row.get("book_id", ""), row.get("title", ""))
    return (book_dir / "split_result.txt").exists()


def get_available_dates(runs_dir: Path | str, today: str | dt.date | None = None, max_days: int = 7) -> list[dict]:
    runs_path = Path(runs_dir)
    current_day = _parse_date(today) if today else dt.date.today()
    priority_day = current_day - dt.timedelta(days=1)
    retain_days = max(1, int(max_days))
    min_day = priority_day - dt.timedelta(days=retain_days - 1)

    items: list[dict] = []
    for child in runs_path.iterdir() if runs_path.exists() else []:
        if not child.is_dir():
            continue
        try:
            day = _parse_date(child.name)
        except ValueError:
            continue
        if day < min_day or day > priority_day:
            continue

        rows = _read_top_csv(child)
        available_count = sum(1 for row in rows if _has_split_result(child, row))
        if available_count <= 0:
            continue

        items.append(
            {
                "date": day.isoformat(),
                "label": f"{day.isoformat()}（{available_count} 本）",
                "available_count": available_count,
                "is_priority": day == priority_day,
            }
        )

    items.sort(key=lambda item: (0 if item["is_priority"] else 1, item["date"]), reverse=False)
    if len(items) > 1:
        priority_items = [item for item in items if item["is_priority"]]
        other_items = sorted([item for item in items if not item["is_priority"]], key=lambda item: item["date"], reverse=True)
        items = priority_items + other_items
    return items


def get_books_for_date(runs_dir: Path | str, date_text: str) -> list[dict]:
    day_dir = Path(runs_dir) / date_text
    rows = _read_top_csv(day_dir)
    books: list[dict] = []
    for row in rows:
        if not _has_split_result(day_dir, row):
            continue
        books.append(
            {
                "date": row.get("date", date_text),
                "rank": int(float(row.get("rank", 0) or 0)),
                "book_id": str(row.get("book_id", "")).strip(),
                "title": str(row.get("title", "")).strip(),
            }
        )
    books.sort(key=lambda item: (item["rank"], item["book_id"]))
    return books


def get_reference_detail(runs_dir: Path | str, date_text: str, book_id: str) -> dict:
    day_dir = Path(runs_dir) / date_text
    for row in _read_top_csv(day_dir):
        current_book_id = str(row.get("book_id", "")).strip()
        if current_book_id != str(book_id).strip():
            continue
        title = str(row.get("title", "")).strip()
        book_dir = _book_dir_for(day_dir, current_book_id, title)
        split_path = book_dir / "split_result.txt"
        if not split_path.exists():
            raise FileNotFoundError(f"拆解结果不存在: {date_text}/{book_id}")
        meta_path = book_dir / "meta.json"
        meta = {}
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return {
            "date": date_text,
            "book_id": current_book_id,
            "title": title,
            "rank": int(float(row.get("rank", 0) or 0)),
            "split_result": split_path.read_text(encoding="utf-8"),
            "meta": meta,
        }
    raise FileNotFoundError(f"未找到历史爆款参考: {date_text}/{book_id}")
