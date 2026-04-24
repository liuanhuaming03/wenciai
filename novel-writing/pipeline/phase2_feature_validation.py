#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from scipy.stats import mannwhitneyu
from statsmodels.stats.multitest import multipletests


RULE_FEATURES = [
    "P01_sentence_avg_len",
    "P02_paragraph_len_std",
    "P03_para_sentence_std",
    "P04_monologue_ratio",
    "P05_redup_density",
    "P06_pos_emotion_density",
    "P07_neg_emotion_density",
    "P08_top10_repeat_ratio",
    "P09_first_person_density",
    "P10_strong_verb_density",
    "P11_exclaim_ratio",
    "P12_question_ratio",
    "P13_chapter_rhythm_std",
    "I1_fact_anchor_density",
    "I2_action_inertia_ratio",
    "I3_narrative_turn_density",
    "I4_plot_progress_density",
    "S01_opening_hook_strength",
    "S02_ending_hook_strength",
    "S03_suppress_counter_density",
    "A01_dialogue_tag_density",
    "A04_uplift_density",
]

LLM_FEATURES = ["L01", "L02", "L03", "L04", "L05"]

MIN_DELTA_BY_FEATURE = {
    "P01_sentence_avg_len": 0.3,
    "P02_paragraph_len_std": 0.3,
    "P03_para_sentence_std": 0.3,
    "P04_monologue_ratio": 0.5,
    "P05_redup_density": 0.3,
    "P06_pos_emotion_density": 0.3,
    "P07_neg_emotion_density": 0.3,
    "P08_top10_repeat_ratio": 0.5,
    "P09_first_person_density": 0.3,
    "P10_strong_verb_density": 0.3,
    "P11_exclaim_ratio": 0.2,
    "P12_question_ratio": 0.2,
    "P13_chapter_rhythm_std": 0.3,
    "I1_fact_anchor_density": 0.3,
    "I2_action_inertia_ratio": 0.3,
    "I3_narrative_turn_density": 0.3,
    "I4_plot_progress_density": 0.4,
    "S01_opening_hook_strength": 0.3,
    "S02_ending_hook_strength": 0.3,
    "S03_suppress_counter_density": 0.3,
    "A01_dialogue_tag_density": 0.3,
    "A04_uplift_density": 0.3,
}


def cliff_delta(x: np.ndarray, y: np.ndarray) -> float:
    # Effect size robust to non-normal distributions.
    gt = 0
    lt = 0
    for xi in x:
        gt += np.sum(xi > y)
        lt += np.sum(xi < y)
    n = len(x) * len(y)
    if n == 0:
        return 0.0
    return (gt - lt) / n


def magnitude_from_delta(delta: float) -> str:
    ad = abs(delta)
    if ad < 0.147:
        return "negligible"
    if ad < 0.33:
        return "small"
    if ad < 0.474:
        return "medium"
    return "large"


def merge_feature_tables(rule_best: Path, rule_ai: Path, llm_agg: Path) -> pd.DataFrame:
    best = pd.read_csv(rule_best)
    ai = pd.read_csv(rule_ai)
    llm = pd.read_csv(llm_agg)

    llm_cols = ["group", "file_name", "file_path"] + [f"{f}_mean" for f in LLM_FEATURES] + [
        f"{f}_std" for f in LLM_FEATURES
    ] + [f"{f}_unreliable" for f in LLM_FEATURES]
    llm = llm[llm_cols].copy()
    rename_map = {f"{f}_mean": f for f in LLM_FEATURES}
    llm = llm.rename(columns=rename_map)

    best = best.merge(llm, on=["group", "file_name", "file_path"], how="left")
    ai = ai.merge(llm, on=["group", "file_name", "file_path"], how="left")
    return pd.concat([best, ai], ignore_index=True)


def validate_features(df: pd.DataFrame) -> pd.DataFrame:
    rows: List[Dict] = []
    bestseller = df[df["group"] == "bestseller"].copy()
    ai = df[df["group"] == "ai_generated"].copy()
    all_features = RULE_FEATURES + LLM_FEATURES

    pvals = []
    tmp_rows = []
    for feat in all_features:
        x = bestseller[feat].dropna().astype(float).values
        y = ai[feat].dropna().astype(float).values
        stat, p = mannwhitneyu(x, y, alternative="two-sided")
        delta = cliff_delta(y, x)  # positive => ai > bestseller
        tmp_rows.append(
            {
                "feature": feat,
                "bestseller_mean": float(np.mean(x)),
                "ai_mean": float(np.mean(y)),
                "mean_diff_ai_minus_bestseller": float(np.mean(y) - np.mean(x)),
                "median_bestseller": float(np.median(x)),
                "median_ai": float(np.median(y)),
                "p25_bestseller": float(np.percentile(x, 25)),
                "p25_ai": float(np.percentile(y, 25)),
                "mw_statistic": float(stat),
                "p_value": float(p),
                "cliffs_delta_ai_minus_bestseller": float(delta),
                "effect_magnitude": magnitude_from_delta(delta),
                "rule_or_llm": "llm" if feat in LLM_FEATURES else "rule",
            }
        )
        pvals.append(p)

    rejected, pvals_adj, _, _ = multipletests(pvals, alpha=0.05, method="fdr_bh")
    for row, p_adj, rej in zip(tmp_rows, pvals_adj, rejected):
        row["p_value_fdr_bh"] = float(p_adj)
        row["significant_fdr_0_05"] = bool(rej)
        rows.append(row)

    out = pd.DataFrame(rows)
    out["abs_cliffs_delta"] = out["cliffs_delta_ai_minus_bestseller"].abs()
    out = out.sort_values(
        by=["significant_fdr_0_05", "abs_cliffs_delta", "p_value_fdr_bh"],
        ascending=[False, False, True],
    )
    return out


def select_candidates(validation_df: pd.DataFrame, merged_df: pd.DataFrame) -> pd.DataFrame:
    candidate = validation_df.copy()
    candidate["min_abs_delta"] = candidate["feature"].map(MIN_DELTA_BY_FEATURE).fillna(0.3)
    candidate["keep_initial"] = candidate["significant_fdr_0_05"] & (candidate["abs_cliffs_delta"] >= candidate["min_abs_delta"])

    candidate["manual_drop_reason"] = ""
    candidate["selected_layer"] = ""

    for feat in [
        "P01_sentence_avg_len",
        "P02_paragraph_len_std",
        "P03_para_sentence_std",
        "P04_monologue_ratio",
        "P05_redup_density",
        "P06_pos_emotion_density",
        "P07_neg_emotion_density",
        "P08_top10_repeat_ratio",
        "P09_first_person_density",
        "P10_strong_verb_density",
        "P11_exclaim_ratio",
        "P12_question_ratio",
        "P13_chapter_rhythm_std",
        "I1_fact_anchor_density",
        "I3_narrative_turn_density",
        "I4_plot_progress_density",
        "S01_opening_hook_strength",
        "S02_ending_hook_strength",
        "S03_suppress_counter_density",
    ]:
        mask = candidate["feature"] == feat
        wrong_dir = candidate["cliffs_delta_ai_minus_bestseller"] >= 0
        candidate.loc[mask & wrong_dir, "manual_drop_reason"] = "wrong_direction_bestseller_should_be_higher"
    for feat in [
        "I2_action_inertia_ratio",
        "A01_dialogue_tag_density",
        "A04_uplift_density",
    ]:
        mask = candidate["feature"] == feat
        candidate.loc[mask & (candidate["cliffs_delta_ai_minus_bestseller"] <= 0), "manual_drop_reason"] = (
            "wrong_direction_ai_should_be_higher"
        )

    for feat in LLM_FEATURES:
        row_mask = candidate["feature"] == feat
        delta_ok = candidate["cliffs_delta_ai_minus_bestseller"] < 0
        power_ok = candidate["abs_cliffs_delta"] >= 0.3
        p25_ok = candidate["p25_bestseller"] <= 8.0
        avg_repeat_std = float(merged_df[f"{feat}_std"].dropna().mean()) if f"{feat}_std" in merged_df else 99.0
        if not bool((row_mask & delta_ok & power_ok & p25_ok).any()) or avg_repeat_std >= 2.0:
            candidate.loc[row_mask, "manual_drop_reason"] = "llm_acceptance_failed"

    keep = candidate[(candidate["keep_initial"]) & (candidate["manual_drop_reason"] == "")]["feature"].tolist()

    # Correlation redundancy pruning on initially kept features.
    if keep:
        corr = merged_df[keep].corr().abs()
        dropped = set()
        ordered = (
            candidate[candidate["feature"].isin(keep)]
            .sort_values(by=["abs_cliffs_delta", "p_value_fdr_bh"], ascending=[False, True])["feature"]
            .tolist()
        )
        selected = []
        for feat in ordered:
            if feat in dropped:
                continue
            selected.append(feat)
            layer = "llm" if feat in LLM_FEATURES else "rule"
            candidate.loc[candidate["feature"] == feat, "selected_layer"] = layer
            for other in ordered:
                if other == feat or other in dropped or other in selected:
                    continue
                if corr.loc[feat, other] >= 0.85:
                    dropped.add(other)
                    candidate.loc[candidate["feature"] == other, "manual_drop_reason"] = f"high_corr_with_{feat}"
        candidate["selected_for_phase3"] = candidate["feature"].isin(selected)
    else:
        candidate["selected_for_phase3"] = False

    return candidate


def save_effect_plot(validation_df: pd.DataFrame, out_png: Path) -> None:
    plot_df = validation_df.copy().sort_values("cliffs_delta_ai_minus_bestseller")
    plt.figure(figsize=(10, 7))
    colors = plot_df["rule_or_llm"].map({"rule": "#2563eb", "llm": "#dc2626"})
    plt.barh(plot_df["feature"], plot_df["cliffs_delta_ai_minus_bestseller"], color=colors)
    plt.axvline(0, color="black", linewidth=1)
    plt.title("Phase2 Feature Effect Size (Cliff's Delta, AI - Bestseller)")
    plt.xlabel("Effect Size")
    plt.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_png, dpi=180)
    plt.close()


def save_pvalue_plot(validation_df: pd.DataFrame, out_png: Path) -> None:
    plot_df = validation_df.copy()
    plot_df["minus_log10_fdr"] = -np.log10(plot_df["p_value_fdr_bh"].clip(lower=1e-300))
    plot_df = plot_df.sort_values("minus_log10_fdr", ascending=True)
    plt.figure(figsize=(10, 7))
    colors = plot_df["significant_fdr_0_05"].map({True: "#16a34a", False: "#9ca3af"})
    plt.barh(plot_df["feature"], plot_df["minus_log10_fdr"], color=colors)
    plt.axvline(-np.log10(0.05), color="red", linestyle="--", linewidth=1)
    plt.title("Phase2 Feature Significance (-log10 FDR)")
    plt.xlabel("-log10(FDR)")
    plt.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_png, dpi=180)
    plt.close()


def build_report(validation_df: pd.DataFrame, candidate_df: pd.DataFrame, out_md: Path) -> None:
    selected = candidate_df[candidate_df["selected_for_phase3"]].copy()
    sig = validation_df[validation_df["significant_fdr_0_05"]].copy()
    top = sig.sort_values(["abs_cliffs_delta", "p_value_fdr_bh"], ascending=[False, True]).head(8)
    selected_rule = selected[selected["selected_layer"] == "rule"]
    selected_llm = selected[selected["selected_layer"] == "llm"]

    lines = []
    lines.append("# Phase 2 分析报告")
    lines.append("")
    lines.append("## 结论")
    lines.append("")
    lines.append("Phase 2 v4.0 已完成特征有效性验证：对 v4 规则特征、v4 信息密度特征，以及当前可用的 LLM 特征进行了显著性检验、效应量计算、FDR 校正，以及基于相关性的冗余筛查。")
    lines.append("")
    lines.append(f"- 显著特征数：{int(sig.shape[0])}")
    lines.append(f"- 推荐进入 Phase 3 的候选特征数：{int(selected.shape[0])}")
    lines.append(f"- 规则层入选特征数：{int(selected_rule.shape[0])}")
    lines.append(f"- LLM 层入选特征数：{int(selected_llm.shape[0])}")
    lines.append("")
    lines.append("## 主要发现")
    lines.append("")
    lines.append("从当前结果看，Phase 2 v4.0 的核心价值在于验证第一层与第二层的新版定义是否真的改善区分力；LLM 层若未重跑 Prompt，则本轮仅作为沿用基线参与筛查。")
    lines.append("")
    if not top.empty:
        lines.append("当前区分度最高的特征：")
        for _, row in top.iterrows():
            direction = "AI更高" if row["mean_diff_ai_minus_bestseller"] > 0 else "爆款更高"
            lines.append(
                f"- `{row['feature']}`：FDR={row['p_value_fdr_bh']:.4g}，Cliff's delta={row['cliffs_delta_ai_minus_bestseller']:.3f}，方向={direction}"
            )
        lines.append("")
    if selected_llm.empty:
        lines.append("本轮没有 LLM 特征通过当前版本的方向/效应量/天花板验收，因此 Phase 3 将退化为纯规则层评分。")
    else:
        lines.append("本轮已有 LLM 特征通过当前版本验收，可进入 Phase 3 的独立 LLM 层评分。")
    lines.append("")
    lines.append("## 推荐进入 Phase 3 的特征")
    lines.append("")
    if selected.empty:
        lines.append("- 当前无满足全部条件的特征，建议先修正规则或 Prompt。")
    else:
        for feat in selected["feature"].tolist():
            layer = selected.loc[selected["feature"] == feat, "selected_layer"].iloc[0]
            lines.append(f"- `{feat}`（{layer}）")
    lines.append("")
    lines.append("## 暂不推荐直接进入 Phase 3 的特征")
    lines.append("")
    dropped = candidate_df[candidate_df["selected_for_phase3"] == False].copy()
    for _, row in dropped.iterrows():
        reason = row["manual_drop_reason"] if row["manual_drop_reason"] else "weak_or_not_significant"
        lines.append(f"- `{row['feature']}`：{reason}")
    lines.append("")
    lines.append("## 下一步")
    lines.append("")
    lines.append("1. 用本轮入选特征进入 Phase 3 v4.0，采用 IQR/1.35 作为尺度参数重建评分器。")
    lines.append("2. 对 `P13` 继续应用权重上限，并检查其是否仍仅反映格式残留信号。")
    lines.append("3. 若 LLM 层本轮仍未通过，则先保留纯规则层评分器，后续继续迭代 Prompt。")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase2 feature validation")
    parser.add_argument("--rule-best", default="outputs/phase1/features_bestseller.csv")
    parser.add_argument("--rule-ai", default="outputs/phase1/features_ai_generated.csv")
    parser.add_argument("--llm-agg", default="outputs/phase1/llm_features/llm_feature_agg.csv")
    parser.add_argument("--output-dir", default="outputs/phase2")
    args = parser.parse_args()

    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    merged = merge_feature_tables(Path(args.rule_best), Path(args.rule_ai), Path(args.llm_agg))
    merged.to_csv(out_dir / "phase2_feature_matrix.csv", index=False, encoding="utf-8-sig")

    validation = validate_features(merged)
    validation.to_csv(out_dir / "phase2_validation_results.csv", index=False, encoding="utf-8-sig")

    candidates = select_candidates(validation, merged)
    candidates.to_csv(out_dir / "phase2_candidate_features.csv", index=False, encoding="utf-8-sig")

    save_effect_plot(validation, out_dir / "phase2_effect_sizes.png")
    save_pvalue_plot(validation, out_dir / "phase2_significance.png")
    build_report(validation, candidates, out_dir / "phase2_analysis_report.md")

    summary = {
        "total_features": int(validation.shape[0]),
        "significant_features": int(validation["significant_fdr_0_05"].sum()),
        "selected_for_phase3": candidates[candidates["selected_for_phase3"]].shape[0],
    }
    (out_dir / "phase2_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("Phase2 done.")
    print(json.dumps(summary, ensure_ascii=False))
    print(f"output={out_dir}")


if __name__ == "__main__":
    main()
