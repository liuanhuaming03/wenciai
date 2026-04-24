#!/usr/bin/env python3
"""
批量生成器（modern_romantic_batch_results -> v18）

功能：
1) 批量读取梗概目录并调用 novel_generator_v18.py
2) 将生成结果统一复制到 outputs/generated_novels/result/modern_romantic_results
3) 生成批量台账（CSV + Excel），标注“通过爆款小说梗概生成”
"""

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional

try:
    from openpyxl import Workbook
except Exception:
    Workbook = None


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTLINE_DIR = ROOT.parent / "故事梗概" / "modern_romantic_batch_results"
DEFAULT_GENERATOR = ROOT / "generators" / "novel_generator_v18.py"
DEFAULT_CONFIG = ROOT / "config" / "novel_config_v18.json"
DEFAULT_RESULT_DIR = ROOT / "outputs" / "generated_novels" / "result"
DEFAULT_TARGET_DIR = DEFAULT_RESULT_DIR / "modern_romantic_results"
DEFAULT_REPORT_DIR = ROOT / "outputs" / "generated_novels" / "batch_reports"


def list_outlines(outline_dir: Path) -> List[Path]:
    files = sorted([p for p in outline_dir.glob("*.txt") if p.is_file()])
    return files


def parse_output_path(log_text: str) -> str:
    m = re.search(r"【输出】(.+)", log_text)
    if m:
        return m.group(1).strip()
    return ""


def find_latest_existing_result(base_result_dir: Path, outline_title: str) -> Optional[Path]:
    """
    在历史结果目录中查找同标题最新生成文件，用于断点续跑时复用。
    匹配规则：优先 {title}_*.txt（排除 *_拆解结果_*.txt）；
    若无，则降级允许 *_拆解结果_*.txt
    """
    pattern = f"{outline_title}_*.txt"
    primary = []
    secondary = []
    for p in base_result_dir.glob(pattern):
        if not p.is_file():
            continue
        if "_拆解结果_" in p.name:
            secondary.append(p)
        else:
            primary.append(p)
    if primary:
        primary.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        return primary[0]
    if secondary:
        secondary.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        return secondary[0]
    return None


def run_one(
    python_bin: str,
    generator: Path,
    config: Path,
    model: str,
    outline_path: Path,
    timeout_sec: int = 3600,
) -> Dict:
    cmd = [
        python_bin,
        str(generator),
        "-c",
        str(config),
        "-m",
        model,
        str(outline_path),
    ]
    start = datetime.now()
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_sec,
            encoding="utf-8",
            errors="ignore",
        )
        elapsed = (datetime.now() - start).total_seconds()
        out = proc.stdout or ""
        out_path = parse_output_path(out)
        status = "success" if proc.returncode == 0 and out_path else "failed"
        return {
            "status": status,
            "return_code": proc.returncode,
            "elapsed_sec": round(elapsed, 2),
            "log": out,
            "result_path": out_path,
        }
    except subprocess.TimeoutExpired as e:
        return {
            "status": "timeout",
            "return_code": -1,
            "elapsed_sec": timeout_sec,
            "log": (e.stdout or "") + "\n[TIMEOUT]",
            "result_path": "",
        }
    except Exception as e:
        return {
            "status": "error",
            "return_code": -2,
            "elapsed_sec": 0,
            "log": f"[ERROR] {e}",
            "result_path": "",
        }


def classify_error(log_text: str) -> str:
    s = (log_text or "").lower()
    if "too many requests" in s or "429" in s:
        return "rate_limit"
    if "failed to resolve" in s or "name resolution" in s or "nodename nor servname" in s:
        return "dns"
    if "api key 未配置" in s or "api key" in s:
        return "key"
    if "timeout" in s:
        return "timeout"
    return "other"


def write_csv(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "index",
        "outline_file",
        "outline_title",
        "source_tag",
        "status",
        "elapsed_sec",
        "return_code",
        "generated_file",
        "generated_path",
        "copied_path",
        "note",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def write_excel(path: Path, rows: List[Dict]) -> None:
    if Workbook is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "modern_romantic_results"
    headers = [
        "序号",
        "梗概文件",
        "梗概标题",
        "来源标注",
        "生成状态",
        "耗时(秒)",
        "生成文件",
        "生成路径",
        "归档路径",
        "备注",
    ]
    ws.append(headers)
    for r in rows:
        ws.append([
            r.get("index", ""),
            r.get("outline_file", ""),
            r.get("outline_title", ""),
            r.get("source_tag", ""),
            r.get("status", ""),
            r.get("elapsed_sec", ""),
            r.get("generated_file", ""),
            r.get("generated_path", ""),
            r.get("copied_path", ""),
            r.get("note", ""),
        ])
    wb.save(path)


def main():
    parser = argparse.ArgumentParser(description="批量生成 modern_romantic_batch_results（v18）")
    parser.add_argument("--outline-dir", default=str(DEFAULT_OUTLINE_DIR))
    parser.add_argument("--generator", default=str(DEFAULT_GENERATOR))
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--model", default="deepseek", choices=["deepseek", "kimi", "qwen"])
    parser.add_argument("--models", default="", help="模型降级链，如 deepseek,kimi,qwen")
    parser.add_argument("--python-bin", default=sys.executable)
    parser.add_argument("--target-dir", default=str(DEFAULT_TARGET_DIR))
    parser.add_argument("--base-result-dir", default=str(DEFAULT_RESULT_DIR), help="历史结果目录（用于复用）")
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    parser.add_argument("--limit", type=int, default=0, help="仅跑前N篇，0表示全部")
    parser.add_argument("--start-index", type=int, default=1, help="起始序号（1-based）")
    parser.add_argument("--timeout-sec", type=int, default=3600)
    parser.add_argument("--retry-per-model", type=int, default=1, help="每个模型最大重试次数")
    parser.add_argument("--retry-sleep-sec", type=int, default=20, help="重试间隔秒数")
    parser.add_argument("--reuse-existing", action="store_true", help="先复用历史结果（同标题）")
    parser.add_argument("--reuse-only", action="store_true", help="仅复用历史结果，不调用模型生成")
    parser.add_argument("--continue-on-error", action="store_true", default=True)
    args = parser.parse_args()

    outline_dir = Path(args.outline_dir).expanduser().resolve()
    generator = Path(args.generator).expanduser().resolve()
    config = Path(args.config).expanduser().resolve()
    target_dir = Path(args.target_dir).expanduser().resolve()
    base_result_dir = Path(args.base_result_dir).expanduser().resolve()
    report_dir = Path(args.report_dir).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    if not outline_dir.exists():
        raise SystemExit(f"梗概目录不存在: {outline_dir}")
    if not generator.exists():
        raise SystemExit(f"生成器不存在: {generator}")
    if not config.exists():
        raise SystemExit(f"配置不存在: {config}")
    if not base_result_dir.exists():
        raise SystemExit(f"历史结果目录不存在: {base_result_dir}")

    model_chain = [m.strip() for m in args.models.split(",") if m.strip()] if args.models else [args.model]
    model_chain = [m for m in model_chain if m in {"deepseek", "kimi", "qwen"}]
    if not model_chain:
        model_chain = [args.model]

    files = list_outlines(outline_dir)
    if not files:
        raise SystemExit(f"未找到梗概文件: {outline_dir}")

    sidx = max(1, args.start_index)
    files = files[sidx - 1 :]
    if args.limit and args.limit > 0:
        files = files[: args.limit]

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = report_dir / f"modern_romantic_batch_report_{ts}.csv"
    xlsx_path = report_dir / f"modern_romantic_batch_report_{ts}.xlsx"
    log_dir = report_dir / f"logs_{ts}"
    log_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict] = []
    total = len(files)
    print(f"待生成总数: {total}")
    print(f"目标结果目录: {target_dir}")
    print(f"报告目录: {report_dir}")
    print(f"模型链路: {model_chain}")

    for i, f in enumerate(files, 1):
        title = re.sub(r"^\d+_", "", f.stem).strip()
        print(f"\n[{i}/{total}] 生成: {f.name}")
        # 0) 优先复用历史结果
        if args.reuse_existing:
            existing = find_latest_existing_result(base_result_dir, title)
            if existing and existing.exists():
                dst = target_dir / existing.name
                shutil.copy2(existing, dst)
                row = {
                    "index": i,
                    "outline_file": f.name,
                    "outline_title": title,
                    "source_tag": "通过爆款小说梗概生成",
                    "status": "reused",
                    "elapsed_sec": 0,
                    "return_code": 0,
                    "generated_file": existing.name,
                    "generated_path": str(existing),
                    "copied_path": str(dst),
                    "note": "复用历史生成结果",
                }
                rows.append(row)
                write_csv(csv_path, rows)
                write_excel(xlsx_path, rows)
                print(f"  ♻️ 复用: {existing.name}")
                continue

        # 1) 多模型 + 重试
        if args.reuse_only:
            res = {
                "status": "skipped",
                "return_code": 0,
                "elapsed_sec": 0,
                "log": "",
                "result_path": "",
            }
            used_model = ""
        else:
            res = None
            used_model = ""
            for m in model_chain:
                used_model = m
                for attempt in range(1, max(1, args.retry_per_model) + 1):
                    res = run_one(
                        python_bin=args.python_bin,
                        generator=generator,
                        config=config,
                        model=m,
                        outline_path=f,
                        timeout_sec=args.timeout_sec,
                    )
                    if res["status"] == "success":
                        break
                    err_type = classify_error(res.get("log", ""))
                    if attempt < args.retry_per_model:
                        print(f"  ⚠️ {m} 第{attempt}次失败({err_type})，{args.retry_sleep_sec}s后重试...")
                        time.sleep(max(0, args.retry_sleep_sec))
                if res and res["status"] == "success":
                    break
                print(f"  ❌ 模型{m}失败，切换下一个模型。")

        generated_path = Path(res["result_path"]).expanduser() if res["result_path"] else None
        copied_path = ""
        note = ""
        generated_file = generated_path.name if generated_path else ""

        if res["status"] == "success" and generated_path and generated_path.exists():
            # 统一归档到 modern_romantic_results
            dst = target_dir / generated_path.name
            shutil.copy2(generated_path, dst)
            copied_path = str(dst)
        else:
            note = "生成失败或未解析到输出路径"
            if args.reuse_only:
                note = "未找到可复用历史结果"

        # 写日志
        log_file = log_dir / f"{i:03d}_{f.stem}.log"
        log_file.write_text(res["log"] or "", encoding="utf-8")

        row = {
            "index": i,
            "outline_file": f.name,
            "outline_title": title,
            "source_tag": "通过爆款小说梗概生成",
            "status": res["status"],
            "elapsed_sec": res["elapsed_sec"],
            "return_code": res["return_code"],
            "generated_file": generated_file,
            "generated_path": str(generated_path) if generated_path else "",
            "copied_path": copied_path,
            "note": (f"model={used_model}; " + note).strip(),
        }
        rows.append(row)

        # 进度中间产物（防中断）
        write_csv(csv_path, rows)
        write_excel(xlsx_path, rows)

        if res["status"] != "success" and not args.continue_on_error:
            print("遇到错误，停止。")
            break

    write_csv(csv_path, rows)
    write_excel(xlsx_path, rows)

    success = sum(1 for r in rows if r["status"] == "success")
    print("\n===== 批量完成 =====")
    print(f"成功: {success}/{len(rows)}")
    print(f"CSV:  {csv_path}")
    print(f"XLSX: {xlsx_path}")
    print(f"Logs: {log_dir}")


if __name__ == "__main__":
    main()
