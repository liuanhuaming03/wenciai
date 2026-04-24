#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Dict, List

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns


def robust_center_scale(series: pd.Series) -> Dict[str, float]:
    arr = series.dropna().astype(float).values
    p10, p25, p50, p75, p90 = np.percentile(arr, [10, 25, 50, 75, 90])
    iqr = p75 - p25
    mad = np.median(np.abs(arr - p50))
    sigma_iqr = iqr / 1.35 if iqr > 0 else 0.0
    sigma_mad = mad * 1.4826 if mad > 0 else 0.0
    sigma_std = float(np.std(arr))
    scale = sigma_iqr or sigma_mad or sigma_std or 1e-6
    return {
        "p10": float(p10),
        "p25": float(p25),
        "p50": float(p50),
        "p75": float(p75),
        "p90": float(p90),
        "scale": float(scale),
    }


def closeness_score(x: float, center: float, scale: float) -> float:
    z = (x - center) / max(scale, 1e-6)
    return float(math.exp(-0.5 * (z ** 2)))


def build_weights(validation_df: pd.DataFrame, selected_features: List[str]) -> pd.DataFrame:
    wdf = validation_df[validation_df["feature"].isin(selected_features)].copy()
    wdf["raw_weight"] = wdf["cliffs_delta_ai_minus_bestseller"].abs()
    if "P13_chapter_rhythm_std" in wdf["feature"].values:
        total_raw = float(wdf["raw_weight"].sum()) or 1.0
        cap = 0.08 * total_raw
        wdf.loc[wdf["feature"] == "P13_chapter_rhythm_std", "raw_weight"] = np.minimum(
            wdf.loc[wdf["feature"] == "P13_chapter_rhythm_std", "raw_weight"],
            cap,
        )
    total = float(wdf["raw_weight"].sum()) or 1.0
    wdf["weight"] = wdf["raw_weight"] / total
    return wdf[["feature", "raw_weight", "weight", "cliffs_delta_ai_minus_bestseller", "p_value_fdr_bh"]].sort_values(
        "weight", ascending=False
    )


def apply_low_contribution_penalty(
    weights_df: pd.DataFrame,
    closeness_df: pd.DataFrame,
    selected_features: List[str],
) -> pd.DataFrame:
    if not selected_features:
        return weights_df
    best = closeness_df[closeness_df["group"] == "bestseller"]
    ai = closeness_df[closeness_df["group"] == "ai_generated"]
    for feat in selected_features:
        contribution = float(best[f"{feat}_closeness"].mean() - ai[f"{feat}_closeness"].mean())
        if contribution < 0.05:
            weights_df.loc[weights_df["feature"] == feat, "raw_weight"] *= 0.4
    total = float(weights_df["raw_weight"].sum()) or 1.0
    weights_df["weight"] = weights_df["raw_weight"] / total
    return weights_df.sort_values("weight", ascending=False)


def fit_linear_calibration(best_median: float, ai_median: float, best_target: float = 75.0, ai_target: float = 30.0) -> Dict[str, float]:
    gap = best_median - ai_median
    if abs(gap) < 1e-6:
        return {"a": 100.0, "b": 0.0}
    a = (best_target - ai_target) / gap
    b = best_target - a * best_median
    return {"a": float(a), "b": float(b)}


def score_dataset(
    matrix_df: pd.DataFrame,
    validation_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    version_tag: str,
) -> Dict[str, pd.DataFrame]:
    selected = candidate_df[candidate_df["selected_for_phase3"] == True].copy()
    if selected.empty:
        raise RuntimeError("没有入选的 Phase 3 特征")

    bestseller = matrix_df[matrix_df["group"] == "bestseller"].copy()
    rule_features = selected[selected["selected_layer"] == "rule"]["feature"].tolist()
    llm_features = selected[selected["selected_layer"] == "llm"]["feature"].tolist()

    ref_rows = []
    ref_map = {}
    for feat in rule_features + llm_features:
        stats = robust_center_scale(bestseller[feat])
        stats["feature"] = feat
        ref_rows.append(stats)
        ref_map[feat] = stats
    ref_df = pd.DataFrame(ref_rows)

    closeness_rows = []
    for _, row in matrix_df.iterrows():
        out = {"group": row["group"], "file_name": row["file_name"], "file_path": row["file_path"]}
        for feat in rule_features + llm_features:
            info = ref_map[feat]
            out[f"{feat}_closeness"] = closeness_score(float(row[feat]), info["p50"], info["scale"])
        closeness_rows.append(out)
    closeness_df = pd.DataFrame(closeness_rows)

    rule_weights_df = build_weights(validation_df, rule_features) if rule_features else pd.DataFrame(
        columns=["feature", "raw_weight", "weight", "cliffs_delta_ai_minus_bestseller", "p_value_fdr_bh"]
    )
    llm_weights_df = build_weights(validation_df, llm_features) if llm_features else pd.DataFrame(
        columns=["feature", "raw_weight", "weight", "cliffs_delta_ai_minus_bestseller", "p_value_fdr_bh"]
    )
    if rule_features:
        rule_weights_df = apply_low_contribution_penalty(rule_weights_df, closeness_df, rule_features)
    if llm_features:
        llm_weights_df = apply_low_contribution_penalty(llm_weights_df, closeness_df, llm_features)
    layer_map = {feat: "rule" for feat in rule_features}
    layer_map.update({feat: "llm" for feat in llm_features})
    weights_df = pd.concat([rule_weights_df, llm_weights_df], ignore_index=True)
    if not weights_df.empty:
        weights_df["layer"] = weights_df["feature"].map(layer_map)
    ref_df["layer"] = ref_df["feature"].map(layer_map)
    for feat, weight in dict(zip(rule_weights_df["feature"], rule_weights_df["weight"])).items():
        ref_df.loc[ref_df["feature"] == feat, "weight"] = float(weight)
    for feat, weight in dict(zip(llm_weights_df["feature"], llm_weights_df["weight"])).items():
        ref_df.loc[ref_df["feature"] == feat, "weight"] = float(weight)

    out_rows = []
    rule_weight_map = dict(zip(rule_weights_df["feature"], rule_weights_df["weight"]))
    llm_weight_map = dict(zip(llm_weights_df["feature"], llm_weights_df["weight"]))
    for _, row in closeness_df.iterrows():
        contrib = {}
        rule_raw = 0.0
        llm_raw = 0.0
        for feat in rule_features:
            c = float(row[f"{feat}_closeness"])
            contrib[feat] = c
            rule_raw += c * rule_weight_map[feat]
        for feat in llm_features:
            c = float(row[f"{feat}_closeness"])
            contrib[feat] = c
            llm_raw += c * llm_weight_map[feat]
        total_raw = rule_raw if not llm_features else (rule_raw * 0.65 + llm_raw * 0.35)
        weakest = sorted(contrib.items(), key=lambda kv: kv[1])[:3]
        out = {
            "group": row["group"],
            "file_name": row["file_name"],
            "file_path": row["file_path"],
            "raw_closeness": total_raw,
            "rule_raw": rule_raw,
            "llm_raw": llm_raw,
            "rule_score": rule_raw * 100.0,
            "llm_score": llm_raw * 100.0 if llm_features else np.nan,
            "weak_dims": json.dumps([feat for feat, _ in weakest], ensure_ascii=False),
            "version_tag": version_tag,
        }
        out_rows.append(out)
    scores_df = pd.DataFrame(out_rows)

    calib = fit_linear_calibration(
        float(scores_df[scores_df["group"] == "bestseller"]["raw_closeness"].median()),
        float(scores_df[scores_df["group"] == "ai_generated"]["raw_closeness"].median()),
    )
    scores_df["phase3_score"] = (scores_df["raw_closeness"] * calib["a"] + calib["b"]).clip(0, 100)
    scores_df["total_score"] = scores_df["phase3_score"]
    scores_df["grade"] = scores_df["phase3_score"].apply(
        lambda score: "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "F"
    )
    for feat in rule_features + llm_features:
        scores_df[f"{feat}_closeness"] = closeness_df[f"{feat}_closeness"].values
        scores_df[f"dim_{feat}"] = scores_df[f"{feat}_closeness"]
    return {
        "scores": scores_df,
        "weights": weights_df,
        "reference": ref_df,
        "calibration": pd.DataFrame([calib]),
    }


def save_distribution_plot(scores_df: pd.DataFrame, out_png: Path) -> None:
    sns.set_theme(style="whitegrid")
    plt.figure(figsize=(9, 6))
    sns.histplot(data=scores_df, x="phase3_score", hue="group", kde=True, bins=25, alpha=0.45)
    plt.title("Phase3 Score Distribution")
    plt.xlabel("0-100 score")
    plt.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_png, dpi=180)
    plt.close()


def save_boxplot(scores_df: pd.DataFrame, out_png: Path) -> None:
    plt.figure(figsize=(7, 5))
    sns.boxplot(data=scores_df, x="group", y="phase3_score")
    plt.title("Phase3 Score Boxplot")
    plt.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_png, dpi=180)
    plt.close()


def build_report(
    out_md: Path,
    scores_df: pd.DataFrame,
    weights_df: pd.DataFrame,
    ref_df: pd.DataFrame,
    version_tag: str,
) -> None:
    best = scores_df[scores_df["group"] == "bestseller"]
    ai = scores_df[scores_df["group"] == "ai_generated"]
    rule_weights = weights_df[weights_df["layer"] == "rule"] if "layer" in weights_df else weights_df.iloc[0:0]
    llm_weights = weights_df[weights_df["layer"] == "llm"] if "layer" in weights_df else weights_df.iloc[0:0]
    lines = []
    lines.append("# Phase 3 分析报告")
    lines.append("")
    lines.append("## 结论")
    lines.append("")
    lines.append(f"{version_tag} 已基于当前 Phase 2 的入选特征，构建出一个带规则层/LLM 层分离结构的“爆款参照系接近度”评分器。")
    lines.append("")
    lines.append(f"- 爆款样本均分：{best['phase3_score'].mean():.2f}")
    lines.append(f"- AI 样本均分：{ai['phase3_score'].mean():.2f}")
    lines.append(f"- 爆款样本中位数：{best['phase3_score'].median():.2f}")
    lines.append(f"- AI 样本中位数：{ai['phase3_score'].median():.2f}")
    lines.append("")
    lines.append("## 评分公式说明")
    lines.append("")
    lines.append("每个特征都以爆款样本的中位数作为中心点，以 `IQR / 1.35` 作为稳健尺度，先计算单特征接近度，再分别在规则层和 LLM 层内部按效应量绝对值做加权。")
    lines.append("")
    lines.append("总体形式：")
    lines.append("")
    lines.append("```text")
    lines.append("single_feature_closeness = exp(-0.5 * ((x - center) / scale)^2)")
    lines.append("rule_score_raw = Σ(rule_weight_i * closeness_i)")
    lines.append("llm_score_raw = Σ(llm_weight_i * closeness_i)")
    lines.append("total_raw = rule_score_raw * 0.65 + llm_score_raw * 0.35  # 若无LLM层则直接用rule_score_raw")
    lines.append("final_score = clip(a * total_raw + b, 0, 100)")
    lines.append("```")
    lines.append("")
    lines.append("其中 `a/b` 为本轮重新拟合的线性校准参数，目标是让爆款 P50 约为 75 分、AI P50 约为 30 分。")
    lines.append("")
    lines.append("## 当前权重最高的规则特征")
    lines.append("")
    for _, row in rule_weights.head(8).iterrows():
        lines.append(f"- `{row['feature']}`：权重 {row['weight']:.3f}")
    if not llm_weights.empty:
        lines.append("")
        lines.append("## 当前权重最高的 LLM 特征")
        lines.append("")
        for _, row in llm_weights.head(5).iterrows():
            lines.append(f"- `{row['feature']}`：权重 {row['weight']:.3f}")
    lines.append("")
    lines.append("## 当前可用性判断")
    lines.append("")
    lines.append("这个评分器已经可以作为 v2 版参照系评分器使用，尤其适合：")
    lines.append("")
    lines.append("- 比较生成器不同版本之间是否更接近爆款")
    lines.append("- 给单篇 AI 文做结构层面的偏差诊断")
    lines.append("- 作为 Phase 4 持续评估的基础")
    lines.append("")
    lines.append("当前仍然保留的限制：")
    lines.append("")
    lines.append("- `P13` 即使修复后也仍带有格式残留风险，因此本轮权重已设硬上限")
    lines.append("- 若 LLM 层未重跑 Prompt 或入选特征较少，综合分仍会主要由规则层主导")
    lines.append("- 第二层新指标若仍不稳定，后续还需要继续迭代词表和判定条件")
    lines.append("")
    lines.append("## 下一步")
    lines.append("")
    lines.append("1. 用这个评分器批量比较现有 AI 文结果，确认高分样本是否与人工直觉一致。")
    lines.append("2. 重点检查 `P13 / I1 / I2 / I4 / L01 / L05` 这几类特征是否真正对应到人工感知到的问题。")
    lines.append("3. 进入 Phase 4，对不同版本生成器做横向打分比较。")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase3 scorer calibration")
    parser.add_argument("--matrix", default="outputs/phase2/phase2_feature_matrix.csv")
    parser.add_argument("--validation", default="outputs/phase2/phase2_validation_results.csv")
    parser.add_argument("--candidates", default="outputs/phase2/phase2_candidate_features.csv")
    parser.add_argument("--output-dir", default="outputs/phase3")
    parser.add_argument("--version-tag", default="phase3_v6.0")
    args = parser.parse_args()

    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    matrix_df = pd.read_csv(args.matrix)
    validation_df = pd.read_csv(args.validation)
    candidate_df = pd.read_csv(args.candidates)

    result = score_dataset(matrix_df, validation_df, candidate_df, version_tag=args.version_tag)
    scores_df = result["scores"]
    weights_df = result["weights"]
    ref_df = result["reference"]
    calibration_df = result["calibration"]

    scores_df.to_csv(out_dir / "phase3_scores.csv", index=False, encoding="utf-8-sig")
    weights_df.to_csv(out_dir / "phase3_feature_weights.csv", index=False, encoding="utf-8-sig")
    ref_df.to_csv(out_dir / "phase3_reference_profile.csv", index=False, encoding="utf-8-sig")
    calibration_df.to_csv(out_dir / "phase3_calibration.csv", index=False, encoding="utf-8-sig")

    summary = {
        "selected_feature_count": int(len(weights_df)),
        "selected_rule_feature_count": int((weights_df["layer"] == "rule").sum()) if "layer" in weights_df else int(len(weights_df)),
        "selected_llm_feature_count": int((weights_df["layer"] == "llm").sum()) if "layer" in weights_df else 0,
        "bestseller_mean_score": float(scores_df[scores_df["group"] == "bestseller"]["phase3_score"].mean()),
        "ai_mean_score": float(scores_df[scores_df["group"] == "ai_generated"]["phase3_score"].mean()),
        "bestseller_median_score": float(scores_df[scores_df["group"] == "bestseller"]["phase3_score"].median()),
        "ai_median_score": float(scores_df[scores_df["group"] == "ai_generated"]["phase3_score"].median()),
        "version_tag": args.version_tag,
    }
    (out_dir / "phase3_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    save_distribution_plot(scores_df, out_dir / "phase3_score_distribution.png")
    save_boxplot(scores_df, out_dir / "phase3_score_boxplot.png")
    build_report(out_dir / "phase3_analysis_report.md", scores_df, weights_df, ref_df, args.version_tag)

    print("Phase3 done.")
    print(json.dumps(summary, ensure_ascii=False))
    print(f"output={out_dir}")


if __name__ == "__main__":
    main()
