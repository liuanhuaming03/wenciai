#!/usr/bin/env python3
"""Archived: not used by current generation chain."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scorer.local_extract_features import extract_features, normalize_text, split_paragraphs


DEFAULT_INPUTS = [
    ROOT / "data" / "corpus",
    ROOT / "data" / "corpus_100",
    ROOT / "data" / "bestsellers",
]
DEFAULT_OUTPUT = ROOT / "data" / "output" / "analysis" / "bestseller_profile_report.json"

OPENING_HOOK_HINTS = ("离婚", "怀孕", "背叛", "羞辱", "证据", "报警", "白月光", "钱", "孩子", "婆婆", "公公", "公司", "工资", "年终奖", "监控", "截图", "死亡")
ENDING_PAYOFF_HINTS = ("判决", "坐牢", "赔偿", "离婚", "破产", "道歉", "跪", "后悔", "滚", "清算", "真相", "曝光", "新生活")
TITLE_TYPE_HINTS = {
    "婚恋家庭": ("老公", "老婆", "婆婆", "公婆", "前夫", "前妻", "离婚", "结婚", "彩礼", "嫁妆", "孩子"),
    "职场逆袭": ("公司", "老板", "工资", "年终奖", "实习生", "领导", "订单", "跳槽", "离职"),
    "证据反击": ("证据", "监控", "截图", "录音", "病历", "报告", "报警", "判决"),
    "重生爽文": ("重生", "上辈子", "前世", "这一世"),
    "亲情撕裂": ("爸妈", "妈妈", "爸爸", "女儿", "儿子", "姐姐", "妹妹", "哥哥", "嫂子"),
}


def iter_txt_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for base in paths:
        if not base.exists():
            continue
        if base.is_file() and base.suffix.lower() == ".txt":
            files.append(base)
            continue
        scan_root = base / "bestseller" if (base / "bestseller").is_dir() else base
        files.extend(path for path in scan_root.rglob("*.txt") if not path.name.startswith("."))
    return sorted(set(files))


def safe_read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def content_hash(text: str) -> str:
    return hashlib.sha1(normalize_text(text).encode("utf-8")).hexdigest()


def title_type(title: str) -> str:
    for label, hints in TITLE_TYPE_HINTS.items():
        if any(word in title for word in hints):
            return label
    return "其他"


def count_hints(text: str, hints: tuple[str, ...]) -> int:
    return sum(str(text or "").count(word) for word in hints)


def first_paragraph(text: str) -> str:
    paragraphs = split_paragraphs(text)
    return paragraphs[0] if paragraphs else str(text or "")[:160]


def feature_summary(rows: list[dict[str, Any]], feature: str) -> dict[str, float]:
    values = sorted(float(row["features"].get(feature, 0.0)) for row in rows)
    if not values:
        return {"min": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "max": 0.0, "avg": 0.0}
    idx = lambda ratio: values[min(len(values) - 1, max(0, round((len(values) - 1) * ratio)))]
    return {
        "min": values[0],
        "p25": idx(0.25),
        "p50": idx(0.50),
        "p75": idx(0.75),
        "max": values[-1],
        "avg": mean(values),
    }


def analyze_file(path: Path) -> dict[str, Any]:
    text = safe_read(path)
    features = extract_features(text, characters=[])
    title = re.sub(r"_拆解结果$", "", path.stem)
    opening = str(text or "")[:300]
    ending = str(text or "")[-500:]
    return {
        "path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "title": title,
        "title_type": title_type(title),
        "sha1": content_hash(text),
        "char_count": features["char_count"],
        "chapter_count": features["chapter_count"],
        "opening_hook_hits": count_hints(opening, OPENING_HOOK_HINTS),
        "ending_payoff_hits": count_hints(ending, ENDING_PAYOFF_HINTS),
        "first_paragraph": first_paragraph(text)[:160],
        "features": features,
    }


def build_report(paths: list[Path]) -> dict[str, Any]:
    files = iter_txt_files(paths)
    rows = [analyze_file(path) for path in files]
    by_hash: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_hash[str(row["sha1"])].append(row)
    duplicates = [items for items in by_hash.values() if len(items) > 1]
    abnormal_chapters = [
        {
            "path": row["path"],
            "title": row["title"],
            "chapter_count": row["chapter_count"],
            "char_count": row["char_count"],
        }
        for row in rows
        if int(row["chapter_count"]) != 10
    ]
    feature_keys = [
        "P01_sentence_avg_len",
        "P02_paragraph_len_std",
        "P03_para_sentence_std",
        "P08_top10_repeat_ratio",
        "P09_first_person_density",
        "I1_fact_anchor_density",
        "I4_plot_progress_density",
        "S02_ending_hook_strength",
        "dialogue_char_ratio",
    ]
    title_counter = Counter(str(row["title_type"]) for row in rows)
    return {
        "version": "bestseller_profile_report_v1",
        "input_dirs": [str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path) for path in paths],
        "file_count": len(rows),
        "unique_content_count": len(by_hash),
        "duplicate_group_count": len(duplicates),
        "duplicate_groups": [
            [{"path": item["path"], "title": item["title"], "char_count": item["char_count"]} for item in group]
            for group in duplicates[:80]
        ],
        "abnormal_chapter_count": len(abnormal_chapters),
        "abnormal_chapters": abnormal_chapters[:120],
        "title_type_distribution": dict(title_counter.most_common()),
        "opening_hook": {
            "hit_file_count": sum(1 for row in rows if int(row["opening_hook_hits"]) > 0),
            "hit_ratio": (sum(1 for row in rows if int(row["opening_hook_hits"]) > 0) / len(rows)) if rows else 0.0,
            "top_examples": [
                {"path": row["path"], "title": row["title"], "hits": row["opening_hook_hits"], "first_paragraph": row["first_paragraph"]}
                for row in sorted(rows, key=lambda item: int(item["opening_hook_hits"]), reverse=True)[:12]
            ],
        },
        "ending_payoff": {
            "hit_file_count": sum(1 for row in rows if int(row["ending_payoff_hits"]) > 0),
            "hit_ratio": (sum(1 for row in rows if int(row["ending_payoff_hits"]) > 0) / len(rows)) if rows else 0.0,
        },
        "char_count": {
            "min": min((int(row["char_count"]) for row in rows), default=0),
            "p50": median([int(row["char_count"]) for row in rows]) if rows else 0,
            "avg": mean([int(row["char_count"]) for row in rows]) if rows else 0,
            "max": max((int(row["char_count"]) for row in rows), default=0),
        },
        "feature_baseline": {key: feature_summary(rows, key) for key in feature_keys},
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# 爆款语料基线报告",
        "",
        f"- 文件数：`{report['file_count']}`",
        f"- 去重后内容数：`{report['unique_content_count']}`",
        f"- 重复组数：`{report['duplicate_group_count']}`",
        f"- 非10章/章节识别异常：`{report['abnormal_chapter_count']}`",
        f"- 开头强钩子命中率：`{report['opening_hook']['hit_ratio']:.2%}`",
        f"- 结尾爽点命中率：`{report['ending_payoff']['hit_ratio']:.2%}`",
        "",
        "## 标题类型分布",
        "",
        "| 类型 | 数量 |",
        "| --- | ---: |",
    ]
    for label, count in report["title_type_distribution"].items():
        lines.append(f"| {label} | {count} |")
    lines.extend(["", "## 核心特征基线", "", "| 特征 | P25 | P50 | P75 | 平均 |", "| --- | ---: | ---: | ---: | ---: |"])
    for key, stat in report["feature_baseline"].items():
        lines.append(f"| `{key}` | {stat['p25']:.4f} | {stat['p50']:.4f} | {stat['p75']:.4f} | {stat['avg']:.4f} |")
    lines.extend(["", "## 开头强钩子样例", ""])
    for item in report["opening_hook"]["top_examples"][:8]:
        lines.append(f"- `{item['title']}` hits={item['hits']}：{item['first_paragraph']}")
    if report["duplicate_groups"]:
        lines.extend(["", "## 重复样例", ""])
        for group in report["duplicate_groups"][:8]:
            lines.append("- " + " / ".join(f"`{item['path']}`" for item in group))
    if report["abnormal_chapters"]:
        lines.extend(["", "## 章节数异常样例", ""])
        for item in report["abnormal_chapters"][:12]:
            lines.append(f"- `{item['path']}`：chapter_count={item['chapter_count']}，chars={item['char_count']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze bestseller corpus and write a compact baseline report.")
    parser.add_argument("inputs", nargs="*", help="语料目录或 txt 文件；默认扫描 data/corpus、data/corpus_100、data/bestsellers")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="JSON 报告输出路径")
    args = parser.parse_args()

    input_paths = [Path(item).expanduser() for item in args.inputs] if args.inputs else DEFAULT_INPUTS
    input_paths = [path if path.is_absolute() else ROOT / path for path in input_paths]
    out_json = Path(args.output)
    if not out_json.is_absolute():
        out_json = ROOT / out_json
    out_json.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(input_paths)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md = out_json.with_suffix(".md")
    write_markdown(report, out_md)
    print(json.dumps({"json_report": str(out_json), "md_report": str(out_md), "file_count": report["file_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
