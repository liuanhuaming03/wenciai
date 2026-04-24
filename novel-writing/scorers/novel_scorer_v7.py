#!/usr/bin/env python3
"""
AI味评分器 v7（基于 ai_taste_scorer_spec）

规则评分（零LLM）：
AI味分(0~134) = D1 + D2 + D3 + D4 + D5
爆款接近度(0~100) = max(0, 100 - AI味分)
"""

import argparse
import csv
import random
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Tuple


DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "score_reports_v2"

# D1
HEAVY_LIST = [
    "不禁", "涌上心头", "莫名其妙", "蓦然", "嘴角微扬", "心跳加速",
    "五味杂陈", "思绪万千", "不知所措", "心头一紧", "一时语塞",
    "情不自禁", "难以言喻", "复杂的心情", "说不清道不明",
    "涌现出来", "弥漫开来", "萦绕",
]

# D2
LIGHT_LIST = [
    "慢慢地", "静静地", "轻轻地", "默默地", "渐渐地", "缓缓地", "悄悄地", "淡淡地",
    "慢慢", "静静", "轻轻", "默默", "渐渐", "缓缓",
]

# D3
ENV_DECO = [
    "头顶的灯", "头顶的射灯", "影子拉", "影子很长", "夜色", "窗外的",
    "蓝光映", "暖黄灯光", "暗下来", "静下来", "空荡荡的",
    "光打在", "荧光映", "沉默笼罩",
]

ACTION_VERBS = set("走站坐推拽转抬压扯抓打关拿放翻找按扔塞掀甩拍砸")
INFO_HINTS = ["发现", "知道", "原来", "才", "竟", "显示", "记录", "数字"]
EMO_HINTS = ["疼", "痛", "怕", "恨", "慌", "紧张", "愤", "悲", "颤", "汗", "发抖", "沉"]
DENY_HINTS = ["不是", "只有", "不可能", "从没", "并非", "绝不"]
REVEAL_HINTS = ["发现", "知道", "原来", "显示", "记录", "曝光", "揭开"]
CN_UNITS = ["个", "次", "年", "月", "天", "小时", "分钟", "万", "亿", "元", "块", "斤", "米", "页", "条", "份", "张", "章"]


@dataclass
class ProblemLine:
    line_index: int
    line_text: str
    problem_type: str
    problem_detail: str
    severity: str


@dataclass
class ScoreResult:
    ai_score: int
    human_score: int
    grade: str
    d1_heavy_words: int
    d1_score: int
    d2_light_words: int
    d2_score: int
    d3_env_count: int
    d3_score: int
    d4_action_lines: int
    d4_score: int
    d5_info_gap: float
    d5_score: int
    problem_lines: List[ProblemLine]


def normalize_text(text: str) -> str:
    text = text.replace("\ufeff", "")
    text = text.replace("\u3000", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def count_occurrences(text: str, words: List[str]) -> Tuple[int, List[str]]:
    hits = []
    total = 0
    for w in words:
        c = text.count(w)
        if c > 0:
            total += c
            hits.extend([w] * c)
    return total, hits


def score_d1(text: str) -> Tuple[int, int, List[str]]:
    cnt, hits = count_occurrences(text, HEAVY_LIST)
    return cnt, min(cnt * 8, 40), hits


def score_d2(text: str) -> Tuple[int, int, List[str]]:
    cnt, hits = count_occurrences(text, LIGHT_LIST)
    return cnt, min(cnt * 3, 15), hits


def score_d3(text: str) -> Tuple[int, int, List[str]]:
    cnt, hits = count_occurrences(text, ENV_DECO)
    return cnt, min(cnt * 6, 24), hits


def is_pure_action_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if len(s) >= 16:
        return False
    if any(q in s for q in ['"', "“", "”", "『", "』"]):
        return False
    if not any(ch in ACTION_VERBS for ch in s):
        return False
    if any(h in s for h in INFO_HINTS):
        return False
    if any(h in s for h in EMO_HINTS):
        return False
    return True


def score_d4(lines: List[str]) -> Tuple[int, int, List[int]]:
    idxs = []
    for i, ln in enumerate(lines):
        if is_pure_action_line(ln):
            idxs.append(i)
    cnt = len(idxs)
    return cnt, min(cnt * 5, 30), idxs


def sentence_fact_score(sent: str) -> int:
    s = sent.strip()
    if not s:
        return 0
    score = 0

    # 数字+量词
    if re.search(r"\d+", s):
        if any(u in s for u in CN_UNITS):
            score += 2
        else:
            score += 1

    # 信息揭露词
    if any(w in s for w in REVEAL_HINTS):
        score += 1

    # 否定判断
    if any(w in s for w in DENY_HINTS):
        score += 1

    return score


def score_d5(text: str) -> Tuple[float, int, float, float]:
    pure = re.sub(r"\s+", "", text)
    chars = len(pure)
    expected = (chars / 100.0) * 2.0
    sents = [s.strip() for s in re.split(r"[。！？!?;\n]+", text) if s.strip()]
    actual = float(sum(sentence_fact_score(s) for s in sents))
    gap = max(0.0, expected - actual)
    score = min(int(round(gap * 4)), 25)
    return gap, score, expected, actual


def calc_grade(ai_score: int) -> str:
    if ai_score < 15:
        return "A"
    if ai_score < 35:
        return "B"
    if ai_score < 55:
        return "C"
    if ai_score < 80:
        return "D"
    return "F"


def score_text(text: str) -> ScoreResult:
    text = normalize_text(text)
    lines = [ln for ln in text.split("\n") if ln.strip()]
    p_lines: List[ProblemLine] = []

    d1_cnt, d1_score, d1_hits = score_d1(text)
    d2_cnt, d2_score, d2_hits = score_d2(text)
    d3_cnt, d3_score, d3_hits = score_d3(text)
    d4_cnt, d4_score, d4_idxs = score_d4(lines)
    d5_gap, d5_score, _, _ = score_d5(text)

    # 问题定位（轻量）
    for i, ln in enumerate(lines):
        for w in HEAVY_LIST:
            if w in ln:
                p_lines.append(ProblemLine(i, ln[:120], "heavy_word", f"命中：{w}", "high"))
                break
        for w in LIGHT_LIST:
            if w in ln:
                p_lines.append(ProblemLine(i, ln[:120], "light_word", f"命中：{w}", "medium"))
                break
        for w in ENV_DECO:
            if w in ln:
                p_lines.append(ProblemLine(i, ln[:120], "env_deco", f"命中：{w}", "medium"))
                break

    for i in d4_idxs:
        p_lines.append(ProblemLine(i, lines[i][:120], "pure_action", "疑似纯动作过渡行", "medium"))

    ai_score = int(d1_score + d2_score + d3_score + d4_score + d5_score)
    human_score = max(0, 100 - ai_score)
    grade = calc_grade(ai_score)

    return ScoreResult(
        ai_score=ai_score,
        human_score=human_score,
        grade=grade,
        d1_heavy_words=d1_cnt,
        d1_score=d1_score,
        d2_light_words=d2_cnt,
        d2_score=d2_score,
        d3_env_count=d3_cnt,
        d3_score=d3_score,
        d4_action_lines=d4_cnt,
        d4_score=d4_score,
        d5_info_gap=round(d5_gap, 2),
        d5_score=d5_score,
        problem_lines=p_lines,
    )


def pick_latest(files: List[Path], k: int) -> List[Path]:
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:k]


def pick_random(files: List[Path], k: int, seed: int) -> List[Path]:
    rng = random.Random(seed)
    fs = list(files)
    rng.shuffle(fs)
    return fs[:k]


def score_files(paths: List[Path], group: str) -> List[dict]:
    rows = []
    for p in paths:
        text = p.read_text(encoding="utf-8", errors="ignore")
        s = score_text(text)
        rows.append({
            "group": group,
            "file_name": p.name,
            "file_path": str(p),
            "ai_score": s.ai_score,
            "human_score": s.human_score,
            "grade": s.grade,
            "d1_score": s.d1_score,
            "d2_score": s.d2_score,
            "d3_score": s.d3_score,
            "d4_score": s.d4_score,
            "d5_score": s.d5_score,
            "d1_hits": s.d1_heavy_words,
            "d2_hits": s.d2_light_words,
            "d3_hits": s.d3_env_count,
            "d4_hits": s.d4_action_lines,
            "d5_gap": s.d5_info_gap,
            "problem_count": len(s.problem_lines),
        })
    return rows


def avg(rows: List[dict], key: str) -> float:
    if not rows:
        return 0.0
    return round(sum(float(r[key]) for r in rows) / len(rows), 2)


def write_csv(path: Path, rows: List[dict], fieldnames: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def build_markdown_report(
    out_path: Path,
    generated_rows: List[dict],
    bestseller_rows: List[dict],
    all_rows: List[dict],
    generated_samples: List[Path],
    bestseller_samples: List[Path],
) -> None:
    lines = []
    lines.append("# AI味评分对比报告 v7")
    lines.append("")
    lines.append(f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 生成文样本数：{len(generated_rows)}")
    lines.append(f"- 爆款样本数：{len(bestseller_rows)}")
    lines.append("")
    lines.append("## 样本清单")
    lines.append("")
    lines.append("### 最新生成文（3篇）")
    for p in generated_samples:
        lines.append(f"- {p.name}")
    lines.append("")
    lines.append("### 爆款库随机样本（3篇）")
    for p in bestseller_samples:
        lines.append(f"- {p.name}")
    lines.append("")
    lines.append("## 分组均值")
    lines.append("")
    lines.append("| 组别 | AI味分(越低越好) | 爆款接近度(越高越好) | D1 | D2 | D3 | D4 | D5 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    lines.append(
        f"| 生成文 | {avg(generated_rows,'ai_score')} | {avg(generated_rows,'human_score')} | "
        f"{avg(generated_rows,'d1_score')} | {avg(generated_rows,'d2_score')} | "
        f"{avg(generated_rows,'d3_score')} | {avg(generated_rows,'d4_score')} | {avg(generated_rows,'d5_score')} |"
    )
    lines.append(
        f"| 爆款库 | {avg(bestseller_rows,'ai_score')} | {avg(bestseller_rows,'human_score')} | "
        f"{avg(bestseller_rows,'d1_score')} | {avg(bestseller_rows,'d2_score')} | "
        f"{avg(bestseller_rows,'d3_score')} | {avg(bestseller_rows,'d4_score')} | {avg(bestseller_rows,'d5_score')} |"
    )
    lines.append("")
    lines.append("## 单篇结果")
    lines.append("")
    lines.append("| 组别 | 文件 | AI味分 | 爆款接近度 | 等级 | D1 | D2 | D3 | D4 | D5 |")
    lines.append("|---|---|---:|---:|---|---:|---:|---:|---:|---:|")
    for r in all_rows:
        lines.append(
            f"| {r['group']} | {r['file_name']} | {r['ai_score']} | {r['human_score']} | {r['grade']} | "
            f"{r['d1_score']} | {r['d2_score']} | {r['d3_score']} | {r['d4_score']} | {r['d5_score']} |"
        )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="AI味评分器 v7（spec版，零LLM）")
    parser.add_argument(
        "--generated-dir",
        default="/Users/xiaoruan/Desktop/3.25-26小软/system/outputs/generated_novels/result",
        help="生成小说目录",
    )
    parser.add_argument(
        "--bestseller-dir",
        default="/Users/xiaoruan/Desktop/3.31 小软/爆款小说库（现代言情）（人工筛选）",
        help="爆款小说目录",
    )
    parser.add_argument("--generated-k", type=int, default=3, help="抽取最新生成文数量")
    parser.add_argument("--bestseller-k", type=int, default=3, help="抽取爆款随机数量")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="输出目录")
    args = parser.parse_args()

    generated_dir = Path(args.generated_dir).expanduser().resolve()
    bestseller_dir = Path(args.bestseller_dir).expanduser().resolve()
    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not generated_dir.exists():
        raise SystemExit(f"生成目录不存在: {generated_dir}")
    if not bestseller_dir.exists():
        raise SystemExit(f"爆款目录不存在: {bestseller_dir}")

    g_files = sorted(generated_dir.glob("*.txt"))
    b_files = sorted(bestseller_dir.glob("*.txt"))
    if len(g_files) < args.generated_k:
        raise SystemExit(f"生成目录文件不足: 需要{args.generated_k}，实际{len(g_files)}")
    if len(b_files) < args.bestseller_k:
        raise SystemExit(f"爆款目录文件不足: 需要{args.bestseller_k}，实际{len(b_files)}")

    g_pick = pick_latest(g_files, args.generated_k)
    b_pick = pick_random(b_files, args.bestseller_k, args.seed)

    g_rows = score_files(g_pick, "generated")
    b_rows = score_files(b_pick, "bestseller")
    all_rows = g_rows + b_rows

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    detailed_csv = out_dir / f"ai_taste_scores_detail_{ts}.csv"
    compare_csv = out_dir / f"ai_taste_scores_compare_{ts}.csv"
    report_md = out_dir / f"ai_taste_compare_report_{ts}.md"

    write_csv(
        detailed_csv,
        all_rows,
        [
            "group", "file_name", "file_path", "ai_score", "human_score", "grade",
            "d1_score", "d2_score", "d3_score", "d4_score", "d5_score",
            "d1_hits", "d2_hits", "d3_hits", "d4_hits", "d5_gap", "problem_count",
        ],
    )

    compare_rows = [
        {
            "group": "generated",
            "sample_count": len(g_rows),
            "avg_ai_score": avg(g_rows, "ai_score"),
            "avg_human_score": avg(g_rows, "human_score"),
            "avg_d1": avg(g_rows, "d1_score"),
            "avg_d2": avg(g_rows, "d2_score"),
            "avg_d3": avg(g_rows, "d3_score"),
            "avg_d4": avg(g_rows, "d4_score"),
            "avg_d5": avg(g_rows, "d5_score"),
        },
        {
            "group": "bestseller",
            "sample_count": len(b_rows),
            "avg_ai_score": avg(b_rows, "ai_score"),
            "avg_human_score": avg(b_rows, "human_score"),
            "avg_d1": avg(b_rows, "d1_score"),
            "avg_d2": avg(b_rows, "d2_score"),
            "avg_d3": avg(b_rows, "d3_score"),
            "avg_d4": avg(b_rows, "d4_score"),
            "avg_d5": avg(b_rows, "d5_score"),
        },
    ]
    write_csv(
        compare_csv,
        compare_rows,
        ["group", "sample_count", "avg_ai_score", "avg_human_score", "avg_d1", "avg_d2", "avg_d3", "avg_d4", "avg_d5"],
    )
    build_markdown_report(report_md, g_rows, b_rows, all_rows, g_pick, b_pick)

    print("✅ 评分完成")
    print(f"生成目录: {generated_dir}")
    print(f"爆款目录: {bestseller_dir}")
    print("样本（生成）:")
    for p in g_pick:
        print(f"  - {p.name}")
    print("样本（爆款）:")
    for p in b_pick:
        print(f"  - {p.name}")
    print(f"详细结果: {detailed_csv}")
    print(f"对比汇总: {compare_csv}")
    print(f"报告文件: {report_md}")


if __name__ == "__main__":
    main()

