#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import concurrent.futures
import json
import os
import random
import re
import time
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import requests


DIMENSIONS = {
    "PW01": "爽感节奏：哪段的情绪波峰更清晰、由更具体的事件触发、节奏有明显张弛？",
    "PW02": "人物真实感：哪段的角色行为更符合处境逻辑和情绪逻辑，而不是为推进剧情而行动？",
    "PW03": "对话质感：哪段的对话更有身份感和张力，而不是两个人说标准书面语？",
    "PW04": "叙事视角代入感：哪段的第一人称叙事更让人感觉跟着主角在场，而不像摄像机在旁观？",
    "PW05": "细节有效性：哪段的细节更服务于情节或情绪推进，而不是纯粹的背景铺排？",
}


def load_model_conf(model: str) -> Dict[str, str]:
    p = Path("system/config/model_api_keys.json")
    d = json.loads(p.read_text(encoding="utf-8"))
    conf = d.get(model, {})
    api_key = os.getenv(f"{model.upper()}_API_KEY", conf.get("api_key", ""))
    base_url = os.getenv(f"{model.upper()}_BASE_URL", conf.get("base_url", ""))
    model_id = os.getenv(f"{model.upper()}_MODEL_ID", conf.get("model_id", ""))
    return {"api_key": api_key, "base_url": base_url, "model_id": model_id}


def sample_text_for_eval(text: str, max_chars: int = 8000) -> str:
    t = re.sub(r"\r\n?", "\n", text).strip()
    if len(t) <= max_chars:
        return t
    k = max_chars // 3
    head = t[:k]
    mid_start = max(0, len(t) // 2 - k // 2)
    mid = t[mid_start : mid_start + k]
    tail = t[-k:]
    return head + "\n\n【中段】\n" + mid + "\n\n【尾段】\n" + tail


def build_prompt(text_a: str, text_b: str) -> Tuple[str, str]:
    system = (
        "你是一名专门研究中文番茄小说平台现代言情爆款的编辑。"
        "你的任务不是打分，而是在两个节选之间做比较判断。"
        "请只输出 JSON，不要解释，不要输出多余文字。"
    )
    dim_lines = [f"{name}: {desc}" for name, desc in DIMENSIONS.items()]
    user = (
        "下面是两段小说节选。请分别在以下 5 个维度上判断哪一段更像番茄平台的爆款现代言情小说。\n\n"
        "评判维度：\n"
        + "\n".join(dim_lines)
        + "\n\n输出要求：\n"
        + '严格输出 JSON，格式如下：{"PW01":"A或B","PW02":"A或B","PW03":"A或B","PW04":"A或B","PW05":"A或B"}\n'
        + "每个维度只能输出 A 或 B。\n\n"
        + "[A段]\n"
        + text_a
        + "\n\n[B段]\n"
        + text_b
    )
    return system, user


def parse_choices(text: str) -> Dict[str, str]:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    raw = m.group(0) if m else text.strip()
    obj = json.loads(raw)
    out: Dict[str, str] = {}
    for dim in DIMENSIONS:
        val = str(obj.get(dim, "")).strip().upper()
        if val not in {"A", "B"}:
            raise ValueError(f"invalid choice for {dim}: {val}")
        out[dim] = val
    return out


def call_llm(model: str, system: str, user: str, timeout: int = 180, retry: int = 3) -> Dict[str, str]:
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
            text = d["output"][0]["content"][0]["text"] if is_volc else d["choices"][0]["message"]["content"]
            return parse_choices(text)
        except Exception as e:
            last_err = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"LLM调用失败: {last_err}")


def list_targets(bestseller_dir: Path, ai_dirs: List[Path]) -> List[Tuple[str, Path]]:
    rows = [("bestseller", p) for p in sorted(bestseller_dir.glob("*.txt"))]
    for d in ai_dirs:
        rows.extend([("ai_generated", p) for p in sorted(d.glob("*.txt"))])
    return rows


def append_rows(path: Path, rows: List[Dict], fieldnames: List[str]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists()
    with path.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            w.writeheader()
        w.writerows(rows)


def load_completed_keys(path: Path) -> set[Tuple[str, str, str]]:
    if not path.exists():
        return set()
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return {
            (row["file_name"], row["ref_file_name"], row["compare_id"])
            for row in reader
            if row.get("status") == "success"
        }


def aggregate_raw(raw_path: Path, out_agg: Path, out_summary: Path) -> None:
    rows: List[Dict[str, str]] = []
    with raw_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)

    groups: Dict[Tuple[str, str, str], List[Dict[str, str]]] = {}
    for row in rows:
        key = (row["group"], row["file_name"], row["file_path"])
        groups.setdefault(key, []).append(row)

    agg_rows: List[Dict[str, object]] = []
    for (group, file_name, file_path), items in groups.items():
        success = [r for r in items if r["status"] == "success"]
        agg: Dict[str, object] = {"group": group, "file_name": file_name, "file_path": file_path}
        for dim in DIMENSIONS:
            vals = [float(r[f"{dim}_win"]) for r in success if r.get(f"{dim}_win", "") != ""]
            agg[f"{dim}_mean"] = float(np.mean(vals)) if vals else np.nan
            agg[f"{dim}_std"] = float(np.std(vals)) if vals else np.nan
            agg[f"{dim}_count"] = len(vals)
        dim_means = [agg[f"{dim}_mean"] for dim in DIMENSIONS if not np.isnan(agg[f"{dim}_mean"])]
        agg["pairwise_score_mean"] = float(np.mean(dim_means) * 100.0) if dim_means else np.nan
        agg_rows.append(agg)

    fieldnames = ["group", "file_name", "file_path"]
    for dim in DIMENSIONS:
        fieldnames.extend([f"{dim}_mean", f"{dim}_std", f"{dim}_count"])
    fieldnames.append("pairwise_score_mean")
    out_agg.parent.mkdir(parents=True, exist_ok=True)
    with out_agg.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(agg_rows)

    summary: Dict[str, object] = {
        "rows": len(rows),
        "items": len(agg_rows),
        "dimensions": {},
    }
    for dim in DIMENSIONS:
        best_vals = [r[f"{dim}_mean"] for r in agg_rows if r["group"] == "bestseller" and not np.isnan(r[f"{dim}_mean"])]
        ai_vals = [r[f"{dim}_mean"] for r in agg_rows if r["group"] == "ai_generated" and not np.isnan(r[f"{dim}_mean"])]
        best_med = float(np.median(best_vals)) if best_vals else np.nan
        ai_med = float(np.median(ai_vals)) if ai_vals else np.nan
        per_item_std = [r[f"{dim}_std"] for r in agg_rows if not np.isnan(r[f"{dim}_std"])]
        summary["dimensions"][dim] = {
            "bestseller_median_win_rate": best_med,
            "ai_median_win_rate": ai_med,
            "avg_item_std": float(np.mean(per_item_std)) if per_item_std else np.nan,
            "passed": bool(best_med > 0.5 and ai_med < 0.3 and (float(np.mean(per_item_std)) if per_item_std else 99.0) < 0.2),
        }
    out_summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase1 pairwise LLM features")
    parser.add_argument("--bestseller-dir", default="data/novels/model_romantic_novels_best_sellers")
    parser.add_argument("--ai-part1-dir", default="outputs/phase0_5/generated_novels/part1")
    parser.add_argument("--ai-part2-dir", default="outputs/phase0_5/generated_novels/part2")
    parser.add_argument("--output-dir", default="outputs/phase1/v6/pairwise_k3")
    parser.add_argument("--model", default="deepseek")
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20260420)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    best_dir = Path(args.bestseller_dir).resolve()
    ai_dirs = [Path(args.ai_part1_dir).resolve(), Path(args.ai_part2_dir).resolve()]
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    bestseller_files = sorted(best_dir.glob("*.txt"))
    targets = list_targets(best_dir, ai_dirs)
    if args.limit > 0:
        targets = targets[: args.limit]

    raw_path = out_dir / "pairwise_raw.csv"
    completed = load_completed_keys(raw_path)
    rng = random.Random(args.seed)

    fieldnames = [
        "group",
        "file_name",
        "file_path",
        "ref_file_name",
        "ref_file_path",
        "compare_id",
        "target_side",
        "status",
        "error",
    ] + [f"{dim}_choice" for dim in DIMENSIONS] + [f"{dim}_win" for dim in DIMENSIONS]

    text_cache: Dict[str, str] = {}
    tasks: List[Tuple[str, Path, Path, str, str, int, int]] = []
    for idx, (group, path) in enumerate(targets, start=1):
        ref_pool = [p for p in bestseller_files if not (group == "bestseller" and p.name == path.name)]
        if len(ref_pool) < args.k:
            raise RuntimeError("爆款参照样本不足")
        refs = rng.sample(ref_pool, args.k)
        for ref_idx, ref_path in enumerate(refs, start=1):
            compare_id = f"k{args.k}_r{ref_idx}"
            key = (path.name, ref_path.name, compare_id)
            if key in completed:
                continue
            target_side = "A" if ((idx + ref_idx) % 2 == 0) else "B"
            tasks.append((group, path, ref_path, compare_id, target_side, idx, ref_idx))

    def get_text(path: Path) -> str:
        key = str(path)
        if key not in text_cache:
            text_cache[key] = sample_text_for_eval(path.read_text(encoding="utf-8", errors="ignore"))
        return text_cache[key]

    def run_task(task: Tuple[str, Path, Path, str, str, int, int]) -> Dict:
        group, path, ref_path, compare_id, target_side, idx, ref_idx = task
        text = get_text(path)
        ref_text = get_text(ref_path)
        text_a = text if target_side == "A" else ref_text
        text_b = ref_text if target_side == "A" else text
        row = {
            "group": group,
            "file_name": path.name,
            "file_path": str(path),
            "ref_file_name": ref_path.name,
            "ref_file_path": str(ref_path),
            "compare_id": compare_id,
            "target_side": target_side,
            "status": "success",
            "error": "",
        }
        try:
            system, user = build_prompt(text_a, text_b)
            choices = call_llm(args.model, system, user)
            for dim, choice in choices.items():
                row[f"{dim}_choice"] = choice
                row[f"{dim}_win"] = int(choice == target_side)
        except Exception as e:
            row["status"] = "error"
            row["error"] = str(e)
            for dim in DIMENSIONS:
                row[f"{dim}_choice"] = ""
                row[f"{dim}_win"] = ""
        return row

    batch_rows: List[Dict] = []
    total = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        future_map = {executor.submit(run_task, task): task for task in tasks}
        for future in concurrent.futures.as_completed(future_map):
            row = future.result()
            batch_rows.append(row)
            total += 1
            if len(batch_rows) >= 20:
                append_rows(raw_path, batch_rows, fieldnames)
                batch_rows = []
            if total % 50 == 0:
                print(f"progress={total}/{len(tasks)}")
    append_rows(raw_path, batch_rows, fieldnames)

    aggregate_raw(raw_path, out_dir / "pairwise_agg.csv", out_dir / "pairwise_summary.json")
    print(f"output={out_dir}")


if __name__ == "__main__":
    main()
