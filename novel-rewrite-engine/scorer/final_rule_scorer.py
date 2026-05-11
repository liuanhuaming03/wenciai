#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]           # wenciai_v3/
NRE_ROOT = Path(__file__).resolve().parents[1]       # novel-rewrite-engine/
for p in [str(ROOT), str(NRE_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from system.pipeline.phase1_build_reference import extract_features
except ImportError:
    from scorer.local_extract_features import extract_features  # noqa: E402


VERSION_TAG = "final_rule_scorer_v1.0"

FEATURE_META: Dict[str, Dict[str, str]] = {
    "P04_monologue_ratio": {
        "name": "独白句占比",
        "desc": "统计内心独白、主观判断、心理推进句在全文中的占比。",
    },
    "P08_top10_repeat_ratio": {
        "name": "高频词重复率",
        "desc": "统计全文前 10 高频字/词的占比，反映表达是否过度重复。",
    },
    "P01_sentence_avg_len": {
        "name": "句均字数",
        "desc": "总净字数除以句子数，反映单句信息承载量。",
    },
    "I4_plot_progress_density": {
        "name": "剧情推进速度",
        "desc": "统计推进动词、场景跳转和揭露+强情绪组合的密度。",
    },
    "P05_redup_density": {
        "name": "叠词密度",
        "desc": "统计 AA/ABB 等口语化叠词使用密度。",
    },
    "P02_paragraph_len_std": {
        "name": "段落字数标准差",
        "desc": "统计不同段落字数的波动幅度，反映段落节奏起伏。",
    },
    "P12_question_ratio": {
        "name": "疑问句占比",
        "desc": "统计以问号结尾的句子占比，反映追问和吊读感。",
    },
    "P06_pos_emotion_density": {
        "name": "正向情绪词密度",
        "desc": "统计开心、痛快、扬眉吐气等正向情绪词密度。",
    },
    "P07_neg_emotion_density": {
        "name": "负向情绪词密度",
        "desc": "统计愤怒、崩溃、绝望等负向情绪词密度。",
    },
    "P03_para_sentence_std": {
        "name": "段落句数标准差",
        "desc": "统计不同段落句数的波动幅度，反映短段/长段切换。",
    },
    "S02_ending_hook_strength": {
        "name": "章尾悬念强度",
        "desc": "统计章节尾部的悬念信号并扣除总结性收束表达。",
    },
    "I1_fact_anchor_density": {
        "name": "事实锚点密度",
        "desc": "统计数字/身份/证据类事实锚点与揭露句的组合密度。",
    },
    "I3_narrative_turn_density": {
        "name": "叙事转折密度",
        "desc": "统计含转折信号章节占比，反映全文反转推进频率。",
    },
    "P09_first_person_density": {
        "name": "第一人称密度",
        "desc": "统计去除对白后的第一人称使用密度。",
    },
    "P11_exclaim_ratio": {
        "name": "感叹句占比",
        "desc": "统计以感叹号结尾的句子占比，反映冲击和爆点外显程度。",
    },
}


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_reference_profile(path: Path) -> Dict[str, Dict[str, float]]:
    rows = read_csv_rows(path)
    profile: Dict[str, Dict[str, float]] = {}
    for row in rows:
        feat = row["feature"]
        profile[feat] = {
            "p10": float(row["p10"]),
            "p25": float(row["p25"]),
            "p50": float(row["p50"]),
            "p75": float(row["p75"]),
            "p90": float(row["p90"]),
            "scale": float(row["scale"]),
            "weight": float(row["weight"]),
        }
    return profile


def load_weights(path: Path) -> Dict[str, float]:
    rows = read_csv_rows(path)
    return {row["feature"]: float(row["weight"]) for row in rows}


def load_calibration(path: Path) -> Dict[str, float]:
    rows = read_csv_rows(path)
    if not rows:
        raise RuntimeError(f"校准文件为空: {path}")
    row = rows[0]
    return {"a": float(row["a"]), "b": float(row["b"])}


def closeness_score(x: float, center: float, scale: float) -> float:
    z = (x - center) / max(scale, 1e-6)
    return float(math.exp(-0.5 * (z ** 2)))


def grade_from_score(score: float) -> str:
    if score >= 85:
        return "A"
    if score >= 70:
        return "B"
    if score >= 55:
        return "C"
    if score >= 40:
        return "D"
    return "F"


def score_one_article(
    article_path: Path,
    reference_profile_path: Path,
    weight_path: Path,
    calibration_path: Path,
) -> Dict[str, object]:
    profile = load_reference_profile(reference_profile_path)
    weights = load_weights(weight_path)
    calibration = load_calibration(calibration_path)
    selected_features = list(weights.keys())

    text = article_path.read_text(encoding="utf-8", errors="ignore")
    feature_values = extract_features(text, characters=[])

    per_feature: List[Dict[str, object]] = []
    raw_closeness = 0.0
    closeness_map: Dict[str, float] = {}
    for feat in selected_features:
        x = float(feature_values[feat])
        center = profile[feat]["p50"]
        scale = profile[feat]["scale"]
        close = closeness_score(x, center, scale)
        contribution = close * weights[feat]
        raw_closeness += contribution
        closeness_map[feat] = close
        meta = FEATURE_META.get(feat, {"name": feat, "desc": ""})
        per_feature.append(
            {
                "feature": feat,
                "name": meta["name"],
                "desc": meta["desc"],
                "value": x,
                "center_p50": center,
                "scale": scale,
                "weight": weights[feat],
                "closeness": close,
                "weighted_contribution": contribution,
                "p10": profile[feat]["p10"],
                "p25": profile[feat]["p25"],
                "p75": profile[feat]["p75"],
                "p90": profile[feat]["p90"],
            }
        )

    score = max(0.0, min(100.0, raw_closeness * calibration["a"] + calibration["b"]))
    grade = grade_from_score(score)
    weak_dims = [row["feature"] for row in sorted(per_feature, key=lambda r: float(r["closeness"]))[:3]]
    strong_dims = [row["feature"] for row in sorted(per_feature, key=lambda r: float(r["closeness"]), reverse=True)[:3]]

    return {
        "version_tag": VERSION_TAG,
        "file_name": article_path.name,
        "file_path": str(article_path.resolve()),
        "raw_closeness": raw_closeness,
        "rule_score": raw_closeness * 100.0,
        "phase3_score": score,
        "grade": grade,
        "weak_dims": weak_dims,
        "strong_dims": strong_dims,
        "calibration": calibration,
        "features": per_feature,
    }


def write_json(report: Dict[str, object], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(report: Dict[str, object], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    lines.append("# 单篇文章最终评分报告")
    lines.append("")
    lines.append(f"- 文件名：`{report['file_name']}`")
    lines.append(f"- 版本：`{report['version_tag']}`")
    lines.append(f"- 最终得分：`{report['phase3_score']:.2f}`")
    lines.append(f"- 等级：`{report['grade']}`")
    lines.append(f"- 原始接近度：`{report['raw_closeness']:.6f}`")
    lines.append(f"- 规则层原始分：`{report['rule_score']:.2f}`")
    lines.append("")
    lines.append("## 结论")
    lines.append("")
    lines.append(f"- 最弱三维：`{', '.join(report['weak_dims'])}`")
    lines.append(f"- 最强三维：`{', '.join(report['strong_dims'])}`")
    lines.append("")
    lines.append("## 逐项评分")
    lines.append("")
    lines.append("| 特征 | 中文名 | 实测值 | 爆款中心P50 | 接近度 | 权重 | 加权贡献 |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
    for row in sorted(report["features"], key=lambda r: float(r["weight"]), reverse=True):
        lines.append(
            f"| `{row['feature']}` | {row['name']} | {float(row['value']):.6f} | {float(row['center_p50']):.6f} | "
            f"{float(row['closeness']):.6f} | {float(row['weight']):.6f} | {float(row['weighted_contribution']):.6f} |"
        )
    lines.append("")
    lines.append("## 公式")
    lines.append("")
    lines.append("```text")
    lines.append("single_feature_closeness = exp(-0.5 * ((x - p50) / scale)^2)")
    lines.append("raw_closeness = Σ(weight_i * closeness_i)")
    lines.append("final_score = clip(a * raw_closeness + b, 0, 100)")
    lines.append("```")
    lines.append("")
    lines.append(f"本次校准参数：`a = {report['calibration']['a']:.6f}`，`b = {report['calibration']['b']:.6f}`。")
    lines.append("")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Final pure rule scorer for one article")
    parser.add_argument("input", help="待评分文章路径")
    parser.add_argument("--reference-profile", default="outputs/phase3/phase3.v6/phase3_reference_profile.csv")
    parser.add_argument("--weights", default="outputs/phase3/phase3.v6/phase3_feature_weights.csv")
    parser.add_argument("--calibration", default="outputs/phase3/phase3.v6/phase3_calibration.csv")
    parser.add_argument("--output-dir", default="outputs/scorer_reports")
    args = parser.parse_args()

    article_path = Path(args.input).resolve()
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    report = score_one_article(
        article_path=article_path,
        reference_profile_path=Path(args.reference_profile).resolve(),
        weight_path=Path(args.weights).resolve(),
        calibration_path=Path(args.calibration).resolve(),
    )

    stem = article_path.stem
    json_path = out_dir / f"{stem}_score_report.json"
    md_path = out_dir / f"{stem}_score_report.md"
    write_json(report, json_path)
    write_markdown(report, md_path)

    print(json.dumps(
        {
            "file_name": report["file_name"],
            "phase3_score": round(float(report["phase3_score"]), 4),
            "grade": report["grade"],
            "weak_dims": report["weak_dims"],
            "json_report": str(json_path),
            "md_report": str(md_path),
        },
        ensure_ascii=False,
    ))


if __name__ == "__main__":
    main()
