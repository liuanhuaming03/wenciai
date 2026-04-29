from __future__ import annotations

import argparse
import csv
import io
import json
import os
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

import requests


BASE_URL = "https://manager.tianzhi8888.com/"


@dataclass
class TopRow:
    day: date
    rank: int
    book_id: str
    title: str
    rank_count: int = 0
    first_rank_time: str = ""
    publish_time: str = ""


def _parse_int(value: str) -> int:
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="自动抓取天芷后台书籍每日Top并生成近N日历史榜单CSV")
    parser.add_argument("--target-date", required=True, help="目标日期 YYYY-MM-DD")
    parser.add_argument("--lookback-days", type=int, default=3, help="回看天数，默认3")
    parser.add_argument("--include-target", action="store_true", help="是否包含目标日（默认不包含）")
    parser.add_argument("--distributor", default="changdu", help="渠道标识，默认 changdu（番茄）")
    parser.add_argument("--top-n", type=int, default=20, help="每日日榜保留TopN，默认20")

    parser.add_argument("--username", default="", help="登录用户名（可选，优先级高于环境变量）")
    parser.add_argument("--password", default="", help="登录密码（可选，优先级高于环境变量）")
    parser.add_argument("--username-env", default="TIANZHI_USERNAME", help="用户名环境变量名")
    parser.add_argument("--password-env", default="TIANZHI_PASSWORD", help="密码环境变量名")

    parser.add_argument("--output-dir", required=True, help="输出目录")
    parser.add_argument("--history-csv", required=True, help="合并历史榜单CSV输出路径")
    return parser.parse_args()


def _target_window(target_day: date, lookback_days: int, include_target: bool) -> list[date]:
    lb = max(1, int(lookback_days))
    end_day = target_day if include_target else target_day - timedelta(days=1)
    start_day = end_day - timedelta(days=lb - 1)
    if start_day > end_day:
        return []
    days: list[date] = []
    cur = start_day
    while cur <= end_day:
        days.append(cur)
        cur += timedelta(days=1)
    return days


def _get_credentials(args: argparse.Namespace) -> tuple[str, str]:
    username = (args.username or os.getenv(args.username_env, "")).strip()
    password = (args.password or os.getenv(args.password_env, "")).strip()
    if not username or not password:
        raise ValueError(
            f"缺少账号或密码。请通过 --username/--password 或环境变量 {args.username_env}/{args.password_env} 提供"
        )
    return username, password


def login(session: requests.Session, username: str, password: str) -> None:
    # 先拿会话
    session.get(BASE_URL + "index", timeout=20)
    # 后台接口返回码偶发异常，但会话可生效
    session.post(
        BASE_URL + "login",
        data={"username": username, "password": password, "rememberMe": "true"},
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Referer": BASE_URL + "index",
            "Origin": BASE_URL.rstrip("/"),
        },
        timeout=20,
    )
    # 登录后访问业务页确认会话有效
    check = session.get(BASE_URL + "book/bookDailyTop", timeout=20)
    if check.status_code != 200 or "书籍每日top" not in check.text:
        raise RuntimeError("登录后未能进入书籍每日top页面，请检查账号权限或登录状态")


def export_one_day(session: requests.Session, day_text: str, distributor: str) -> bytes:
    export_resp = session.post(
        BASE_URL + "book/bookDailyTop/export",
        data={
            "startDate": day_text,
            "distributor": distributor,
            "orderByColumn": "rank_number",
            "isAsc": "asc",
        },
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Referer": BASE_URL + "book/bookDailyTop",
        },
        timeout=30,
    )
    export_resp.raise_for_status()

    payload = export_resp.json()
    if int(payload.get("code", -1)) != 0 or not payload.get("msg"):
        raise RuntimeError(f"导出失败: {json.dumps(payload, ensure_ascii=False)}")

    filename = str(payload["msg"])
    download_resp = session.get(
        BASE_URL + "common/download",
        params={"fileName": filename, "delete": "true"},
        timeout=60,
    )
    download_resp.raise_for_status()
    return download_resp.content


def list_one_day(session: requests.Session, day_text: str, distributor: str) -> dict:
    """Fetch the daily top table payload directly from the page list API."""
    list_resp = session.get(
        BASE_URL + "book/bookDailyTop/listByDate",
        params={
            "startDate": day_text,
            "distributor": distributor,
            "pageNum": 1,
            "pageSize": 20,
        },
        headers={
            "X-Requested-With": "XMLHttpRequest",
            "Referer": BASE_URL + "book/bookDailyTop",
        },
        timeout=30,
    )
    list_resp.raise_for_status()
    payload = list_resp.json()
    if int(payload.get("code", -1)) != 0:
        raise RuntimeError(f"列表接口返回失败: {json.dumps(payload, ensure_ascii=False)}")
    return payload


def _sheet_rows_from_xlsx(xlsx_bytes: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        xml_bytes = zf.read("xl/worksheets/sheet1.xml")

    ns = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    root = ET.fromstring(xml_bytes)

    rows: list[list[str]] = []
    for row in root.findall(".//x:sheetData/x:row", ns):
        values: list[str] = []
        for cell in row.findall("x:c", ns):
            is_node = cell.find("x:is", ns)
            if is_node is not None:
                t_node = is_node.find("x:t", ns)
                values.append((t_node.text or "") if t_node is not None else "")
            else:
                v_node = cell.find("x:v", ns)
                values.append((v_node.text or "") if v_node is not None else "")
        rows.append(values)
    return rows


def parse_top_rows(day: date, xlsx_bytes: bytes, top_n: int) -> list[TopRow]:
    rows = _sheet_rows_from_xlsx(xlsx_bytes)
    if not rows:
        return []

    header = rows[0]
    idx_map = {name: i for i, name in enumerate(header)}

    # 当前站点导出列名至少包含：排名, 书id, 书名
    rank_idx = idx_map.get("排名")
    book_id_idx = idx_map.get("书id")
    title_idx = idx_map.get("书名")
    rank_count_idx = idx_map.get("上榜次数")
    first_rank_time_idx = idx_map.get("首次上榜时间（小时榜）") or idx_map.get("首次上榜时间")
    publish_time_idx = idx_map.get("书籍发布时间")
    if rank_idx is None or book_id_idx is None or title_idx is None:
        return []

    result: list[TopRow] = []
    for row in rows[1:]:
        if max(rank_idx, book_id_idx, title_idx) >= len(row):
            continue
        rank_text = str(row[rank_idx]).strip()
        bid = str(row[book_id_idx]).strip()
        title = str(row[title_idx]).strip()
        if not rank_text or not bid:
            continue
        try:
            rank = int(float(rank_text))
        except ValueError:
            continue
        if rank <= 0:
            continue
        rank_count = _parse_int(row[rank_count_idx]) if rank_count_idx is not None and rank_count_idx < len(row) else 0
        first_rank_time = (
            str(row[first_rank_time_idx]).strip()
            if first_rank_time_idx is not None and first_rank_time_idx < len(row)
            else ""
        )
        publish_time = (
            str(row[publish_time_idx]).strip()
            if publish_time_idx is not None and publish_time_idx < len(row)
            else ""
        )
        result.append(
            TopRow(
                day=day,
                rank=rank,
                book_id=bid,
                title=title,
                rank_count=rank_count,
                first_rank_time=first_rank_time,
                publish_time=publish_time,
            )
        )

    result.sort(key=lambda x: x.rank)
    return result[: max(1, int(top_n))]


def parse_top_rows_from_list_payload(day: date, payload: dict, top_n: int) -> list[TopRow]:
    rows = payload.get("rows") or []
    result: list[TopRow] = []
    for row in rows:
        rank_text = str(row.get("rankNumber", "")).strip()
        book_id = str(row.get("bookId", "")).strip()
        title = str(row.get("bookName", "")).strip()
        if not rank_text or not book_id or not title:
            continue
        try:
            rank = int(float(rank_text))
        except ValueError:
            continue
        if rank <= 0:
            continue

        result.append(
            TopRow(
                day=day,
                rank=rank,
                book_id=book_id,
                title=title,
                rank_count=_parse_int(row.get("topCount", 0)),
                first_rank_time=str(row.get("firstTimeOnList", "") or "").strip(),
                publish_time=str(row.get("publishTime", "") or "").strip(),
            )
        )

    result.sort(key=lambda item: item.rank)
    return result[: max(1, int(top_n))]


def write_history_csv(path: Path, rows: list[TopRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["date", "rank", "book_id", "title"])
        writer.writeheader()
        for item in rows:
            writer.writerow(
                {
                    "date": item.day.isoformat(),
                    "rank": item.rank,
                    "book_id": item.book_id,
                    "title": item.title,
                }
            )


def main() -> int:
    args = parse_args()
    username, password = _get_credentials(args)
    target_day = datetime.strptime(args.target_date, "%Y-%m-%d").date()
    days = _target_window(target_day, args.lookback_days, args.include_target)
    if not days:
        raise RuntimeError("目标日期窗口为空，请检查参数")

    output_dir = Path(args.output_dir).resolve()
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    login(session, username, password)

    all_rows: list[TopRow] = []
    for day in days:
        day_text = day.isoformat()
        list_payload = list_one_day(session, day_text=day_text, distributor=args.distributor)
        rows = parse_top_rows_from_list_payload(day=day, payload=list_payload, top_n=args.top_n)

        content = export_one_day(session, day_text=day_text, distributor=args.distributor)
        raw_xlsx = raw_dir / f"book_daily_top_{args.distributor}_{day_text}.xlsx"
        raw_xlsx.write_bytes(content)
        all_rows.extend(rows)
        print(f"[{day_text}] 导出并解析完成，Top行数={len(rows)}，原始文件={raw_xlsx}")

    all_rows.sort(key=lambda x: (x.day.isoformat(), x.rank, x.book_id))
    history_csv = Path(args.history_csv).resolve()
    write_history_csv(history_csv, all_rows)

    print(
        f"历史榜单CSV已生成：{history_csv}；"
        f"日期窗口={days[0]}~{days[-1]}；总行数={len(all_rows)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
