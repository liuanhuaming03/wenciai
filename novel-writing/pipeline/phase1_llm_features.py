#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
import seaborn as sns
from matplotlib import pyplot as plt


FEATURES = ["L01", "L02", "L03", "L04", "L05"]
FEATURE_DESCRIPTIONS = {
    "L01": """【爽感节奏病症检测】

起始分10分，检测以下3种病症：

病症一（扣3分）：无事件触发的爽点
全文没有一个由具体事件触发的情绪高点。
"主角心里很愤怒/很委屈/很开心"不算事件触发。
"主角当众用一个具体事实反将对方"才算事件触发。
如果只有情绪描写，没有事件节点，扣3分。

病症二（扣3分）：全程平铺无张弛
整段文字情绪强度几乎相同，没有"紧绷段→收束段"的节奏变化。
典型表现是"她愤怒地/委屈地/心碎地"反复出现，情绪持续高压，读者疲劳。
发现此病症，扣3分。

病症三（扣2分）：情绪直说替代动作
大量使用"她感到绝望""他非常愤怒"等直接命名情绪的写法，
而不是通过动作、物件或停顿来承载情绪。
发现此病症，扣2分。""",
    "L02": """【人物行为一致性病症检测】

起始分10分，检测以下3种病症：

病症一（扣3分）：情绪重置过快
前面发生了一件严重的事，但角色的情绪反应在两三段内就消失了，像什么都没发生。
发现此病症，扣3分。

病症二（扣3分）：违反处境逻辑的行为
角色的行为与其当前处境明显不符。
例如被逼到绝境的人突然冷静说出长篇道理，或占主动权的人突然无铺垫地示弱让步。
发现此病症，扣3分。

病症三（扣2分）：无铺垫的重大决定
角色突然做出重大决定，但前文完全没有情绪积累和逻辑铺垫，像是为了推进剧情而做。
发现此病症，扣2分。""",
    "L03": """【对话病症检测】

起始分10分，检测以下3种病症：

病症一（扣3分）：大道理台词
对话中出现说教式、总结式的完整长句，读起来更像旁白，不像人物在说话。
发现此病症，扣3分。

病症二（扣2分）：对话标签过密
连续出现"她轻声道""他低声说""她微笑着道""他淡淡说"等带情绪修饰的对话标签，
而不是用动作、停顿或简短反应来承接对话。
出现3次及以上，扣2分。

病症三（扣3分）：人物声音无差异
两个及以上角色的说话方式完全相同，都用标准书面语，无身份感、无立场差异。
去掉对话标签后，无法判断是哪个角色在说话。
发现此病症，扣3分。""",
    "L04": """【视角病症检测】

起始分10分，检测以下3种病症：

病症一（扣3分）：上帝视角残留
第一人称叙事中写出了主角不可能知道的他人内心或幕后信息。
发现此病症，扣3分。

病症二（扣3分）：自我旁白感
主角用客观旁观者语气描述自己。
典型例句："我，一个在职场摸爬滚打十年的女强人，此刻站在这里……"
"作为一名有十年经验的律师，我清楚地知道……"
发现此类句式，扣3分。

病症三（扣2分）：摄像机感
大量场景和动作描写，却缺乏第一人称主观感受参与，像把第三人称硬改成"我"。
发现此病症，扣2分。""",
    "L05": """【细节病症检测】

起始分10分，检测以下3种病症：

病症一（扣3分）：可删除的环境铺排
出现一段或多段纯环境或场景描写，删掉后对剧情推进和情绪代入没有任何影响。
发现此病症，扣3分。

病症二（扣2分）：外貌过度描写
花了大量篇幅描述主角容貌或服饰，但这些描写和当前剧情情绪完全无关，删掉不影响后文理解。
发现此病症，扣2分。

病症三（扣3分）：流水账完成感
出现"她洗漱完毕，换好衣服，准备出门"这类零信息量的日常动作序列，
每个动作都发生了，但没有任何情绪或信息推进。
发现此病症，扣3分。""",
}


def load_model_conf(model: str) -> Dict[str, str]:
    p = Path("system/config/model_api_keys.json")
    d = json.loads(p.read_text(encoding="utf-8"))
    conf = d.get(model, {})
    api_key = os.getenv(f"{model.upper()}_API_KEY", conf.get("api_key", ""))
    base_url = os.getenv(f"{model.upper()}_BASE_URL", conf.get("base_url", ""))
    model_id = os.getenv(f"{model.upper()}_MODEL_ID", conf.get("model_id", ""))
    return {"api_key": api_key, "base_url": base_url, "model_id": model_id}


def sample_text_for_eval(text: str, max_chars: int = 12000) -> str:
    t = re.sub(r"\r\n?", "\n", text).strip()
    if len(t) <= max_chars:
        return t
    k = max_chars // 3
    head = t[:k]
    mid_start = max(0, len(t) // 2 - k // 2)
    mid = t[mid_start : mid_start + k]
    tail = t[-k:]
    return head + "\n\n【中段】\n" + mid + "\n\n【尾段】\n" + tail


def build_prompt(text: str) -> Tuple[str, str]:
    system = (
        "你是一名专门研究中文网络爽文的编辑，熟悉番茄小说平台爆款现代言情的风格规律。"
        "你的任务是检测具体的AI写作病症，不是做整体质量评价。"
        "请只输出JSON，不要解释。"
    )
    sections = []
    for feat in FEATURES:
        sections.append(f"{feat}\n{FEATURE_DESCRIPTIONS[feat]}")
    user = (
        "现在给你一段短篇小说节选。你的任务是分别检测这段文字在以下5个维度中是否存在【AI写作病症】。\n\n"
        "重要说明：\n"
        "- 你检测的是具体、可识别的语言病症，不是整体质量评价\n"
        "- 每个维度都从10分起，每发现一种病症扣对应分数\n"
        "- 一种病症在全段出现多次，只扣一次分\n"
        "- 如果某个维度没有任何病症，该维度输出10分\n\n"
        "五个维度如下：\n\n"
        + "\n\n".join(sections)
        + "\n\n请严格输出如下 JSON：\n"
        + '{"L01": 1-10, "L02": 1-10, "L03": 1-10, "L04": 1-10, "L05": 1-10}\n\n'
        "待检测小说节选如下：\n"
        f"{text}"
    )
    return system, user


def call_llm(model: str, system: str, user: str, timeout: int = 180, retry: int = 3) -> Dict[str, int]:
    conf = load_model_conf(model)
    if not conf["api_key"]:
        raise RuntimeError(f"{model} API key 缺失")

    is_volc = "volces.com" in conf["base_url"]
    headers = {"Authorization": f"Bearer {conf['api_key']}", "Content-Type": "application/json"}

    if is_volc:
        url = conf["base_url"].rstrip("/") + "/responses"
        payload = {
            "model": conf["model_id"],
            "stream": False,
            "temperature": 0.2,
            "max_output_tokens": 200,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": f"{system}\n\n{user}"}]}],
        }
    else:
        url = conf["base_url"].rstrip("/") + "/chat/completions"
        payload = {
            "model": conf["model_id"],
            "temperature": 0.2,
            "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": 200,
        }

    last_err = None
    for i in range(retry):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            r.raise_for_status()
            d = r.json()
            text = (
                d["output"][0]["content"][0]["text"]
                if is_volc
                else d["choices"][0]["message"]["content"]
            )
            return parse_scores(text)
        except Exception as e:
            last_err = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"LLM调用失败: {last_err}")


def parse_scores(text: str) -> Dict[str, int]:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    raw = m.group(0) if m else text.strip()
    obj = json.loads(raw)
    out = {}
    for feat in FEATURES:
        val = int(obj.get(feat, 0))
        out[feat] = max(1, min(10, val))
    return out


def list_targets(bestseller_dir: Path, ai_dirs: List[Path]) -> List[Tuple[str, Path]]:
    rows = [("bestseller", p) for p in sorted(bestseller_dir.glob("*.txt"))]
    for d in ai_dirs:
        rows.extend([("ai_generated", p) for p in sorted(d.glob("*.txt"))])
    return rows


def save_csv(path: Path, rows: List[Dict], fieldnames: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def bland_altman_plot(df_raw: pd.DataFrame, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    # use run 1 and run 2 when available
    pvt = df_raw.pivot_table(
        index=["group", "file_name"], columns="repeat", values=FEATURES, aggfunc="mean"
    )
    if 1 not in pvt.columns.get_level_values(1) or 2 not in pvt.columns.get_level_values(1):
        return
    for f in FEATURES:
        x1 = pvt[(f, 1)]
        x2 = pvt[(f, 2)]
        mean = (x1 + x2) / 2.0
        diff = x1 - x2
        md = np.mean(diff)
        sd = np.std(diff)
        loa1 = md - 1.96 * sd
        loa2 = md + 1.96 * sd
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.scatter(mean, diff, alpha=0.5, s=12)
        ax.axhline(md, color="red", linestyle="--", label="mean diff")
        ax.axhline(loa1, color="gray", linestyle=":")
        ax.axhline(loa2, color="gray", linestyle=":")
        ax.set_title(f"Bland-Altman {f} (run1 vs run2)")
        ax.set_xlabel("Mean")
        ax.set_ylabel("Diff")
        ax.legend()
        fig.tight_layout()
        fig.savefig(out_dir / f"bland_altman_{f}.png", dpi=160)
        plt.close(fig)


def dist_plot(df_agg: pd.DataFrame, out_png: Path) -> None:
    sns.set_theme(style="whitegrid")
    fig, axes = plt.subplots(2, 3, figsize=(14, 8))
    axes = axes.flatten()
    for i, f in enumerate(FEATURES):
        series = df_agg[f"{f}_mean"].dropna()
        kde_ok = bool(series.nunique() > 1 and len(series) >= 5)
        sns.histplot(data=df_agg, x=f"{f}_mean", hue="group", kde=kde_ok, ax=axes[i], bins=20, alpha=0.5)
        axes[i].set_title(f"{f} distribution")
    axes[-1].axis("off")
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=180)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase1 L01-L05 batch scoring with repeat")
    parser.add_argument("--bestseller-dir", default="data/novels/model_romantic_novels_best_sellers")
    parser.add_argument("--ai-part1-dir", default="outputs/phase0_5/generated_novels/part1")
    parser.add_argument("--ai-part2-dir", default="outputs/phase0_5/generated_novels/part2")
    parser.add_argument("--output-dir", default="outputs/phase1/llm_features")
    parser.add_argument("--model", default="deepseek", choices=["deepseek", "kimi", "qwen"])
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--resume", action="store_true", default=True)
    args = parser.parse_args()

    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_csv = out_dir / "llm_feature_raw.csv"
    agg_csv = out_dir / "llm_feature_agg.csv"

    targets = list_targets(
        Path(args.bestseller_dir).resolve(),
        [Path(args.ai_part1_dir).resolve(), Path(args.ai_part2_dir).resolve()],
    )
    if args.limit and args.limit > 0:
        rng = random.Random(args.seed)
        targets = rng.sample(targets, min(args.limit, len(targets)))

    done_keys = set()
    raw_rows: List[Dict] = []
    if args.resume and raw_csv.exists():
        old = pd.read_csv(raw_csv)
        raw_rows = old.to_dict(orient="records")
        for r in raw_rows:
            done_keys.add((r["group"], r["file_name"], int(r["repeat"])))

    total_jobs = len(targets) * args.repeat
    done_count = len(done_keys)

    for grp, fp in targets:
        text = fp.read_text(encoding="utf-8", errors="ignore")
        sampled = sample_text_for_eval(text)
        for rep in range(1, args.repeat + 1):
            key = (grp, fp.name, rep)
            if key in done_keys:
                continue
            status = "success"
            scores = {k: None for k in FEATURES}
            err = ""
            system, user = build_prompt(sampled)
            try:
                scores = call_llm(args.model, system, user)
            except Exception as e:
                status = "failed"
                err = str(e)
            row = {
                "group": grp,
                "file_name": fp.name,
                "file_path": str(fp.resolve()),
                "repeat": rep,
                "status": status,
                "error": err,
            }
            row.update(scores)
            raw_rows.append(row)
            done_count += 1
            print(f"[{done_count}/{total_jobs}] {grp} {fp.name} rep{rep} {status}", flush=True)

            if done_count % 20 == 0:
                save_csv(
                    raw_csv,
                    raw_rows,
                    ["group", "file_name", "file_path", "repeat", "status", "error"] + FEATURES,
                )

    save_csv(
        raw_csv,
        raw_rows,
        ["group", "file_name", "file_path", "repeat", "status", "error"] + FEATURES,
    )

    df_raw = pd.DataFrame(raw_rows)
    df_ok = df_raw[df_raw["status"] == "success"].copy()
    if df_ok.empty:
        raise RuntimeError("没有成功评分记录")
    for f in FEATURES:
        df_ok[f] = pd.to_numeric(df_ok[f], errors="coerce")

    agg_rows = []
    for (grp, fn, fp), g in df_ok.groupby(["group", "file_name", "file_path"], as_index=False):
        row = {"group": grp, "file_name": fn, "file_path": fp}
        for f in FEATURES:
            vals = g[f].dropna().values.astype(float)
            if len(vals) == 0:
                row[f"{f}_mean"] = np.nan
                row[f"{f}_std"] = np.nan
                row[f"{f}_unreliable"] = 1
            else:
                std = float(np.std(vals))
                row[f"{f}_mean"] = float(np.mean(vals))
                row[f"{f}_std"] = std
                row[f"{f}_unreliable"] = 1 if std > 1.5 else 0
        agg_rows.append(row)
    df_agg = pd.DataFrame(agg_rows)
    df_agg.to_csv(agg_csv, index=False, encoding="utf-8-sig")

    dist_plot(df_agg, out_dir / "llm_feature_distributions.png")
    bland_altman_plot(df_ok, out_dir / "bland_altman")

    summary = {
        "total_targets": len(targets),
        "repeat": args.repeat,
        "model": args.model,
        "raw_rows": int(len(df_raw)),
        "success_rows": int((df_raw["status"] == "success").sum()),
        "agg_rows": int(len(df_agg)),
    }
    (out_dir / "llm_feature_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("LLM features done.")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
