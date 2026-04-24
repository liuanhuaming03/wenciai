from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any

import requests


DIRECT_SWAP_KEYWORDS = [
    "性转",
    "性转版",
    "爆款文改版",
    "男频性转",
    "女频性转",
    "女转男",
    "男转女",
    "女穿男",
    "男穿女",
    "女变男",
    "男变女",
    "她成了他",
    "他成了她",
    "她变成男人",
    "他变成女人",
    "变成男人",
    "变成女人",
    "成了男人",
    "成了女人",
]

FEMALE_TO_MALE_KEYWORDS = [
    "女转男",
    "女穿男",
    "女变男",
    "她成了他",
    "她变成男人",
]

MALE_TO_FEMALE_KEYWORDS = [
    "男转女",
    "男穿女",
    "男变女",
    "他成了她",
    "他变成女人",
]

MALE_SIDE_MARKERS = [
    "男性视角",
    "男主",
    "少爷",
    "真假少爷",
    "兄弟",
    "父子",
    "赘婿",
    "入赘",
    "前妻",
    "老婆",
    "丈母娘",
    "岳母",
    "青梅",
    "哥哥",
    "弟弟",
]

FEMALE_SIDE_MARKERS = [
    "女性视角",
    "女主",
    "千金",
    "真假千金",
    "姐妹",
    "母女",
    "婆媳",
    "前夫",
    "老公",
    "丈夫",
    "婆婆",
    "公爹",
    "婆母",
    "嫂子",
    "闺蜜",
]

BASE_URL = "https://www.changdupingtai.com"
BOOK_DETAIL_API = "/novelsale/distributor/content/book/detail/v1/"
CHAPTER_LIST_API = "/novelsale/distributor/content/chapter/info/v1"
CHAPTER_DETAIL_API = "/novelsale/distributor/content/chapter/detail/v1"
BOOK_DETAIL_PAGE = "/sale/novel/list/detail"

EXTRA_HEADERS = {
    "aduserid": "1755285862233752",
    "agw-js-conv": "str",
    "appid": "40012831",
    "apptype": "8",
    "distributorid": "1834611691561993",
    "x-secsdk-csrf-token": "DOWNGRADE",
}


@dataclass
class HistoryRow:
    date: str
    rank: int
    book_id: str
    title: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="统计天芷历史榜中的性转题材占比与转化情况")
    parser.add_argument("--top20-csv", required=True, help="Top20 历史榜 CSV")
    parser.add_argument("--top100-csv", default="", help="Top100 历史榜 CSV；若为空则仅输出 Top20 官方结果")
    parser.add_argument("--ai-book-root", required=True, help="AI-BOOK 项目根目录")
    parser.add_argument("--output-dir", required=True, help="输出目录")
    parser.add_argument("--cookie-file", default="", help="常读 Cookie 文件路径")
    parser.add_argument("--fetch-missing-detail", action="store_true", help="是否补抓未命中缓存的详情/预览")
    parser.add_argument("--preview-limit", type=int, default=200, help="仅对可疑样本补抓正文预览的数量上限")
    parser.add_argument("--request-sleep", type=float, default=0.15, help="常读请求间隔秒数")
    return parser.parse_args()


def normalize_text(value: Any) -> str:
    text = str(value or "").strip()
    return re.sub(r"\s+", "", text)


def safe_text(value: Any) -> str:
    return str(value or "").strip()


def read_history_csv(path: Path) -> list[HistoryRow]:
    rows: list[HistoryRow] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                rank = int(float(row["rank"]))
            except Exception:
                continue
            rows.append(
                HistoryRow(
                    date=safe_text(row.get("date")),
                    rank=rank,
                    book_id=safe_text(row.get("book_id")),
                    title=safe_text(row.get("title")),
                )
            )
    return rows


def collect_book_ids(rows: list[HistoryRow]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for row in rows:
        bid = row.book_id
        if bid and bid not in seen:
            seen.add(bid)
            result.append(bid)
    return result


def iter_candidate_like_dicts(obj: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        if any(key in obj for key in ("book_id", "free_book_id", "paid_book_id", "sample_book_id")):
            out.append(obj)
        for value in obj.values():
            out.extend(iter_candidate_like_dicts(value))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(iter_candidate_like_dicts(item))
    return out


def split_like_tags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [safe_text(v) for v in value if safe_text(v)]
    text = safe_text(value)
    if not text:
        return []
    parts = re.split(r"[，,、|/；;\n]+", text)
    return [p.strip() for p in parts if p.strip()]


def record_aliases(record: dict[str, Any]) -> list[str]:
    aliases: list[str] = []
    for key in ("book_id", "free_book_id", "paid_book_id", "sample_book_id"):
        value = safe_text(record.get(key))
        if value and value not in aliases:
            aliases.append(value)
    return aliases


def merge_record(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key in (
        "title",
        "author",
        "content_rating",
        "recommend_reason",
        "characters_relation",
        "summary",
        "core_hook",
        "opening_excerpt",
        "intro",
        "publish_date",
    ):
        if not safe_text(target.get(key)) and safe_text(source.get(key)):
            target[key] = safe_text(source.get(key))

    for key in ("market_tags", "recent_market_refs", "feishu_tags", "evidence_files"):
        existing = list(target.get(key) or [])
        incoming = split_like_tags(source.get(key)) if key != "evidence_files" else list(source.get(key) or [])
        for item in incoming:
            if item and item not in existing:
                existing.append(item)
        if existing:
            target[key] = existing

    if source.get("raw"):
        raw_map = dict(target.get("raw") or {})
        for k, v in dict(source["raw"]).items():
            raw_map.setdefault(k, v)
        target["raw"] = raw_map


def build_existing_metadata_cache(ai_book_root: Path) -> dict[str, dict[str, Any]]:
    cache: dict[str, dict[str, Any]] = {}
    candidate_paths: list[Path] = []

    for pattern in (
        "data/daily/**/*.json",
        "data/single_publish_eval/**/*.csv",
        "data/experiment_single_publish_eval/**/*.csv",
        "data/experiments/**/*.csv",
    ):
        candidate_paths.extend(ai_book_root.glob(pattern))

    for path in sorted(set(candidate_paths)):
        suffix = path.suffix.lower()
        try:
            if suffix == ".json":
                payload = json.loads(path.read_text(encoding="utf-8"))
                records = iter_candidate_like_dicts(payload)
            elif suffix == ".csv":
                with path.open("r", encoding="utf-8-sig", newline="") as f:
                    reader = csv.DictReader(f)
                    fieldnames = reader.fieldnames or []
                    if not any(name in fieldnames for name in ("book_id", "free_book_id", "paid_book_id", "sample_book_id")):
                        continue
                    records = list(reader)
            else:
                continue
        except Exception:
            continue

        for record in records:
            aliases = record_aliases(record)
            if not aliases:
                continue
            normalized = {
                "title": safe_text(record.get("title") or record.get("book_title")),
                "author": safe_text(record.get("author")),
                "content_rating": safe_text(record.get("content_rating")),
                "recommend_reason": safe_text(record.get("recommend_reason") or record.get("推荐理由")),
                "characters_relation": safe_text(record.get("characters_relation") or record.get("人物关系")),
                "summary": safe_text(record.get("summary")),
                "core_hook": safe_text(record.get("core_hook")),
                "opening_excerpt": safe_text(record.get("opening_excerpt")),
                "intro": safe_text(record.get("intro")),
                "publish_date": safe_text(record.get("publish_date") or record.get("release_time")),
                "market_tags": split_like_tags(record.get("market_tags") or record.get("热点标签") or record.get("市场标签")),
                "recent_market_refs": split_like_tags(record.get("recent_market_refs")),
                "feishu_tags": split_like_tags(record.get("feishu_tags") or record.get("标签") or record.get("题材")),
                "evidence_files": [str(path)],
                "raw": {},
            }
            for alias in aliases:
                slot = cache.setdefault(alias, {"book_id": alias})
                merge_record(slot, normalized)
    return cache


def load_cookie(cookie_file: Path) -> str:
    return cookie_file.read_text(encoding="utf-8").strip()


class ChangduBookClient:
    def __init__(self, cookie: str, sleep_seconds: float = 0.15) -> None:
        self.sleep_seconds = sleep_seconds
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
                ),
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://www.changdupingtai.com/",
                "Origin": "https://www.changdupingtai.com",
                **EXTRA_HEADERS,
            }
        )
        for part in cookie.split(";"):
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            self.session.cookies.set(name.strip(), value.strip(), domain=".changdupingtai.com")

    def _request_json(self, url: str, params: dict[str, Any]) -> dict[str, Any] | None:
        try:
            resp = self.session.get(url, params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            return None
        time.sleep(self.sleep_seconds)
        if isinstance(data, dict) and data.get("code") == 0:
            return data
        return None

    def _request_text(self, url: str, params: dict[str, Any]) -> str:
        try:
            resp = self.session.get(url, params=params, timeout=20)
            resp.raise_for_status()
            text = resp.text
        except Exception:
            return ""
        time.sleep(self.sleep_seconds)
        return text

    def fetch_book_detail(self, book_id: str) -> dict[str, Any]:
        result = {
            "book_id": book_id,
            "title": "",
            "author": "",
            "intro": "",
            "opening_excerpt": "",
        }
        api_data = self._request_json(
            BASE_URL + BOOK_DETAIL_API,
            params={"book_id": book_id, "aweme_user_new_version": "false"},
        )
        if api_data and isinstance(api_data.get("data"), dict):
            payload = api_data["data"]
            result["title"] = safe_text(payload.get("book_name") or payload.get("title"))
            result["author"] = safe_text(payload.get("author_name") or payload.get("author"))
            result["intro"] = safe_text(payload.get("abstract") or payload.get("introduction") or payload.get("intro"))
            return result

        html = self._request_text(BASE_URL + BOOK_DETAIL_PAGE, params={"id": book_id})
        if html:
            title = extract_json_like_field(html, ["book_name", "title"])
            author = extract_json_like_field(html, ["author_name", "author"])
            intro = extract_json_like_field(html, ["abstract", "introduction", "intro", "desc", "description"])
            result["title"] = safe_text(title)
            result["author"] = safe_text(author)
            result["intro"] = safe_text(intro)
        return result

    def fetch_preview(self, book_id: str, preview_chars: int = 500) -> str:
        chapter_data = self._request_json(
            BASE_URL + CHAPTER_LIST_API,
            params={"book_id": book_id, "page_index": 0, "page_size": 20, "aweme_user_new_version": "false"},
        )
        if not chapter_data:
            return ""
        chapters = chapter_data.get("data") or []
        for chapter in chapters:
            item_id = safe_text(chapter.get("item_id"))
            if not item_id:
                continue
            detail = self._request_json(
                BASE_URL + CHAPTER_DETAIL_API,
                params={"book_id": book_id, "item_id": item_id},
            )
            if not detail or not isinstance(detail.get("data"), dict):
                continue
            content = clean_html(safe_text(detail["data"].get("content")))
            if content:
                return content[:preview_chars]
        return ""


def clean_html(html_content: str) -> str:
    text = unescape(html_content or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<p[^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_json_like_field(html_text: str, keys: list[str]) -> str:
    for key in keys:
        match = re.search(rf'"{key}"\s*:\s*"([^"]+)"', html_text, flags=re.IGNORECASE)
        if match:
            return unescape(match.group(1).replace("\\n", "\n").replace("\\/", "/")).strip()
    return ""


def build_book_profiles(
    top100_rows: list[HistoryRow],
    existing_cache: dict[str, dict[str, Any]],
    client: ChangduBookClient | None,
    preview_limit: int,
) -> dict[str, dict[str, Any]]:
    profiles: dict[str, dict[str, Any]] = {}
    unique_ids = collect_book_ids(top100_rows)

    for book_id in unique_ids:
        base = {
            "book_id": book_id,
            "title": "",
            "author": "",
            "recommend_reason": "",
            "characters_relation": "",
            "summary": "",
            "core_hook": "",
            "opening_excerpt": "",
            "intro": "",
            "content_rating": "",
            "market_tags": [],
            "recent_market_refs": [],
            "feishu_tags": [],
            "evidence_files": [],
            "raw": {},
        }
        if book_id in existing_cache:
            merge_record(base, existing_cache[book_id])
        profiles[book_id] = base

    for row in top100_rows:
        slot = profiles[row.book_id]
        if not slot["title"] and row.title:
            slot["title"] = row.title

    unresolved = [p for p in profiles.values() if not any(p.get(key) for key in ("recommend_reason", "intro", "opening_excerpt"))]
    if client:
        for idx, profile in enumerate(unresolved, 1):
            detail = client.fetch_book_detail(profile["book_id"])
            merge_record(profile, detail)
            if idx % 100 == 0:
                print(f"常读详情补抓进度：{idx}/{len(unresolved)}")

        suspicious = []
        for profile in profiles.values():
            pool = build_text_pool(profile)
            if has_swap_signal(pool):
                suspicious.append(profile)

        preview_targets = [p for p in suspicious if not safe_text(p.get("opening_excerpt"))][: max(0, preview_limit)]
        for idx, profile in enumerate(preview_targets, 1):
            preview = client.fetch_preview(profile["book_id"], preview_chars=500)
            if preview:
                profile["opening_excerpt"] = preview
            if idx % 25 == 0:
                print(f"常读预览补抓进度：{idx}/{len(preview_targets)}")

    return profiles


def build_text_pool(profile: dict[str, Any]) -> dict[str, str]:
    return {
        "title": safe_text(profile.get("title")),
        "recommend_reason": safe_text(profile.get("recommend_reason")),
        "characters_relation": safe_text(profile.get("characters_relation")),
        "summary": safe_text(profile.get("summary")),
        "core_hook": safe_text(profile.get("core_hook")),
        "opening_excerpt": safe_text(profile.get("opening_excerpt")),
        "intro": safe_text(profile.get("intro")),
        "market_tags": " ".join(profile.get("market_tags") or []),
        "recent_market_refs": " ".join(profile.get("recent_market_refs") or []),
        "feishu_tags": " ".join(profile.get("feishu_tags") or []),
    }


def has_swap_signal(pool: dict[str, str]) -> bool:
    flat = normalize_text(" ".join(pool.values()))
    return any(keyword in flat for keyword in DIRECT_SWAP_KEYWORDS)


def direction_from_pool(pool: dict[str, str]) -> tuple[str, str, list[str]]:
    evidence: list[str] = []
    flat = normalize_text(" ".join(pool.values()))
    if not has_swap_signal(pool):
        return "none", "none", evidence

    for keyword in FEMALE_TO_MALE_KEYWORDS:
        if keyword in flat:
            evidence.append(keyword)
            return "female_to_male", "high", evidence
    for keyword in MALE_TO_FEMALE_KEYWORDS:
        if keyword in flat:
            evidence.append(keyword)
            return "male_to_female", "high", evidence

    male_hits = []
    female_hits = []
    inspect_text = " ".join([pool["title"], pool["recommend_reason"], pool["characters_relation"], pool["summary"], pool["core_hook"], pool["intro"]])
    inspect_text = normalize_text(inspect_text)
    for keyword in MALE_SIDE_MARKERS:
        if normalize_text(keyword) in inspect_text:
            male_hits.append(keyword)
    for keyword in FEMALE_SIDE_MARKERS:
        if normalize_text(keyword) in inspect_text:
            female_hits.append(keyword)

    if male_hits and not female_hits:
        evidence.extend(male_hits[:3])
        return "female_to_male", "medium", evidence
    if female_hits and not male_hits:
        evidence.extend(female_hits[:3])
        return "male_to_female", "medium", evidence

    return "combined_unknown_direction", "low", evidence


def classify_profiles(profiles: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for book_id, profile in profiles.items():
        pool = build_text_pool(profile)
        direction, confidence, evidence = direction_from_pool(pool)
        results[book_id] = {
            **profile,
            "is_gender_swap": direction != "none",
            "gender_swap_direction": direction,
            "gender_swap_confidence": confidence,
            "gender_swap_evidence": evidence,
        }
    return results


def summarize_dataset(rows: list[HistoryRow], classifications: dict[str, dict[str, Any]], dataset_name: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    total_slots = len(rows)
    total_titles = len({row.book_id for row in rows})
    daily_counter: dict[str, Counter[str]] = defaultdict(Counter)

    slot_counts = Counter()
    title_sets: dict[str, set[str]] = defaultdict(set)
    identified_rows: list[dict[str, Any]] = []

    for row in rows:
        cls = classifications.get(row.book_id, {})
        direction = cls.get("gender_swap_direction", "none")
        if direction == "none":
            continue
        combined = "combined"
        slot_counts[direction] += 1
        slot_counts[combined] += 1
        title_sets[direction].add(row.book_id)
        title_sets[combined].add(row.book_id)
        daily_counter[row.date][direction] += 1
        daily_counter[row.date][combined] += 1
        identified_rows.append(
            {
                "dataset": dataset_name,
                "date": row.date,
                "rank": row.rank,
                "book_id": row.book_id,
                "title": row.title,
                "gender_swap_direction": direction,
                "gender_swap_confidence": cls.get("gender_swap_confidence", ""),
                "recommend_reason": cls.get("recommend_reason", ""),
                "characters_relation": cls.get("characters_relation", ""),
                "market_tags": " | ".join(cls.get("market_tags") or []),
                "intro": cls.get("intro", ""),
                "opening_excerpt": cls.get("opening_excerpt", ""),
                "evidence": " | ".join(cls.get("gender_swap_evidence") or []),
            }
        )

    summary_rows: list[dict[str, Any]] = []
    for direction in ("female_to_male", "male_to_female", "combined"):
        slots = slot_counts[direction]
        unique_books = len(title_sets[direction])
        summary_rows.append(
            {
                "dataset": dataset_name,
                "direction": direction,
                "slot_hits": slots,
                "slot_share": round(slots / total_slots, 6) if total_slots else 0.0,
                "unique_books": unique_books,
                "unique_book_share": round(unique_books / total_titles, 6) if total_titles else 0.0,
                "total_slots": total_slots,
                "total_unique_books": total_titles,
            }
        )

    daily_rows: list[dict[str, Any]] = []
    for day in sorted(daily_counter):
        for direction in ("female_to_male", "male_to_female", "combined"):
            hits = daily_counter[day][direction]
            denominator = 20 if dataset_name == "top20" else 100
            daily_rows.append(
                {
                    "dataset": dataset_name,
                    "date": day,
                    "direction": direction,
                    "slot_hits": hits,
                    "slot_share": round(hits / denominator, 6),
                }
            )

    return summary_rows + daily_rows, identified_rows


def build_conversion_rows(top20_rows: list[HistoryRow], top100_rows: list[HistoryRow], classifications: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    top20_books = {row.book_id for row in top20_rows}
    top100_books = {row.book_id for row in top100_rows}
    rows: list[dict[str, Any]] = []
    for direction in ("female_to_male", "male_to_female", "combined"):
        in_top100 = set()
        in_top20 = set()
        for book_id in top100_books:
            cls = classifications.get(book_id, {})
            bucket = cls.get("gender_swap_direction", "none")
            if direction == "combined":
                matched = bucket != "none"
            else:
                matched = bucket == direction
            if matched:
                in_top100.add(book_id)
                if book_id in top20_books:
                    in_top20.add(book_id)
        rows.append(
            {
                "metric": "top100_to_top20_conversion",
                "direction": direction,
                "top100_unique_books": len(in_top100),
                "top20_unique_books": len(in_top20),
                "conversion_rate": round(len(in_top20) / len(in_top100), 6) if in_top100 else 0.0,
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_markdown_report(
    output_path: Path,
    top20_summary: list[dict[str, Any]],
    top100_summary: list[dict[str, Any]],
    conversion_rows: list[dict[str, Any]],
    classifications: dict[str, dict[str, Any]],
    window_start: str,
    window_end: str,
    top100_available: bool,
) -> None:
    t20 = {row["direction"]: row for row in top20_summary if "total_slots" in row}
    t100 = {row["direction"]: row for row in top100_summary if "total_slots" in row}
    conv = {row["direction"]: row for row in conversion_rows}
    identified = [v for v in classifications.values() if v.get("gender_swap_direction") != "none"]
    unknown = [v for v in identified if v.get("gender_swap_direction") == "combined_unknown_direction"]

    lines = [
        f"# 天芷历史榜性转题材统计报告",
        "",
        f"- 统计窗口：`{window_start}` 至 `{window_end}`",
        "- 榜单口径：天芷长读历史榜",
        f"- 统计对象：`Top20`{' 与 `Top100`' if top100_available else ''}",
        "- 性转识别：优先使用已有 `recommend_reason / characters_relation / market_tags` 缓存，再补 `title / intro / opening_excerpt`，最后按规则识别 `女转男 / 男转女 / 合并`",
        (
            "- 题材爆款率口径：在同一观察窗内，进入 `Top100` 的性转书中，最终也进入 `Top20` 的唯一书籍占比"
            if top100_available
            else "- 题材爆款率口径：`Top100` 当前未能从天芷官方后台取到，故本版先只输出 `Top20` 榜单占比；Top100 需切换到其他数据源后再补"
        ),
        "",
        "## 核心结论",
        "",
        f"- 识别到的性转书总数：`{len(identified)}` 本",
        f"- 其中方向未完全判清的合并样本：`{len(unknown)}` 本",
        "",
        "## Top20 榜单占比",
        "",
        "| 方向 | 榜位命中 | 榜位占比 | 唯一书数 | 唯一书占比 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for direction, label in (("female_to_male", "女转男"), ("male_to_female", "男转女"), ("combined", "合并")):
        row = t20.get(direction, {})
        lines.append(
            f"| {label} | {row.get('slot_hits', 0)} | {row.get('slot_share', 0):.4%} | {row.get('unique_books', 0)} | {row.get('unique_book_share', 0):.4%} |"
        )
    lines.extend(
        [
            "",
        ]
    )
    if top100_available:
        lines.extend(
            [
                "## Top100 榜单占比",
                "",
                "| 方向 | 榜位命中 | 榜位占比 | 唯一书数 | 唯一书占比 |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for direction, label in (("female_to_male", "女转男"), ("male_to_female", "男转女"), ("combined", "合并")):
            row = t100.get(direction, {})
            lines.append(
                f"| {label} | {row.get('slot_hits', 0)} | {row.get('slot_share', 0):.4%} | {row.get('unique_books', 0)} | {row.get('unique_book_share', 0):.4%} |"
            )
        lines.extend(
            [
                "",
                "## 题材爆款率",
                "",
                "| 方向 | 进入Top100唯一书数 | 进入Top20唯一书数 | 爆款率 |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for direction, label in (("female_to_male", "女转男"), ("male_to_female", "男转女"), ("combined", "合并")):
            row = conv.get(direction, {})
            lines.append(
                f"| {label} | {row.get('top100_unique_books', 0)} | {row.get('top20_unique_books', 0)} | {row.get('conversion_rate', 0):.4%} |"
            )
    else:
        lines.extend(
            [
                "## Top100 说明",
                "",
                "- 已验证天芷 `book/bookDailyTop/listByDate` 接口在 `2026-04-14` 返回 `total=20`。",
                "- 页面表格虽然前端 `pageSize=100`，但后台实际只返回 20 条，`export` 与 `listByDate` 两条接口一致。",
                "- 因此当前官方天芷后台只能稳定回收 `Top20`，不能直接产出官方 `Top100` 历史榜。",
            ]
        )

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    top20_rows = read_history_csv(Path(args.top20_csv))
    top100_rows = read_history_csv(Path(args.top100_csv)) if args.top100_csv else []
    ai_book_root = Path(args.ai_book_root)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    existing_cache = build_existing_metadata_cache(ai_book_root)
    client = None
    if args.fetch_missing_detail:
        if not args.cookie_file:
            raise ValueError("启用 --fetch-missing-detail 时必须提供 --cookie-file")
        client = ChangduBookClient(load_cookie(Path(args.cookie_file)), sleep_seconds=args.request_sleep)

    profile_source_rows = top100_rows or top20_rows
    profiles = build_book_profiles(profile_source_rows, existing_cache, client, preview_limit=args.preview_limit)
    classifications = classify_profiles(profiles)

    top20_summary_rows, top20_identified_rows = summarize_dataset(top20_rows, classifications, "top20")
    top100_summary_rows, top100_identified_rows = (
        summarize_dataset(top100_rows, classifications, "top100") if top100_rows else ([], [])
    )
    conversion_rows = build_conversion_rows(top20_rows, top100_rows, classifications) if top100_rows else []

    identified_books = []
    for book_id, profile in classifications.items():
        if profile["gender_swap_direction"] == "none":
            continue
        identified_books.append(
            {
                "book_id": book_id,
                "title": profile.get("title", ""),
                "author": profile.get("author", ""),
                "gender_swap_direction": profile.get("gender_swap_direction", ""),
                "gender_swap_confidence": profile.get("gender_swap_confidence", ""),
                "recommend_reason": profile.get("recommend_reason", ""),
                "characters_relation": profile.get("characters_relation", ""),
                "market_tags": " | ".join(profile.get("market_tags") or []),
                "intro": profile.get("intro", ""),
                "opening_excerpt": profile.get("opening_excerpt", ""),
                "evidence": " | ".join(profile.get("gender_swap_evidence") or []),
            }
        )

    write_csv(output_dir / "top20_gender_flip_summary.csv", [row for row in top20_summary_rows if "total_slots" in row])
    if top100_rows:
        write_csv(output_dir / "top100_gender_flip_summary.csv", [row for row in top100_summary_rows if "total_slots" in row])
    write_csv(output_dir / "daily_slot_share.csv", [row for row in top20_summary_rows + top100_summary_rows if "date" in row])
    if top100_rows:
        write_csv(output_dir / "top100_to_top20_conversion.csv", conversion_rows)
    write_csv(output_dir / "identified_gender_flip_books.csv", identified_books)
    write_csv(output_dir / "identified_gender_flip_rank_rows.csv", top20_identified_rows + top100_identified_rows)
    write_json(output_dir / "book_profiles.json", classifications)

    all_dates = sorted({row.date for row in (top100_rows or top20_rows)})
    build_markdown_report(
        output_dir / "gender_flip_tianzhi_report.md",
        [row for row in top20_summary_rows if "total_slots" in row],
        [row for row in top100_summary_rows if "total_slots" in row],
        conversion_rows,
        classifications,
        all_dates[0],
        all_dates[-1],
        bool(top100_rows),
    )

    print(f"输出目录：{output_dir}")
    print(f"Top20 行数：{len(top20_rows)}")
    print(f"Top100 行数：{len(top100_rows)}")
    print(f"识别到性转书：{len(identified_books)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
