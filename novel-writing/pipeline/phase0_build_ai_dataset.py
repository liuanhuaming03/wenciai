#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import random
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from openpyxl import Workbook


@dataclass
class Task:
    batch: str
    source: str  # part1 / part2
    outline_path: Path
    generated_filename: str


@dataclass
class TaskResult:
    batch: str
    source: str
    outline_filename: str
    novel_title: str
    generated_filename: str
    generator_version: str
    generate_date: str
    status: str
    file_size: int
    output_path: str
    note: str


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def clean_dir_txt(path: Path) -> None:
    ensure_dir(path)
    for p in path.glob("*.txt"):
        p.unlink()


def extract_novel_title(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"^\d+_", "", stem)
    stem = re.sub(r"_拆解结果$", "", stem)
    return stem


def list_txt(dir_path: Path) -> List[Path]:
    return sorted([p for p in dir_path.glob("*.txt") if p.is_file()])


def copy_selected(files: List[Path], target_dir: Path) -> None:
    clean_dir_txt(target_dir)
    for p in files:
        shutil.copy2(p, target_dir / p.name)


def parse_output_path(stdout: str) -> Optional[Path]:
    m = re.search(r"【输出】(.+)", stdout or "")
    if not m:
        return None
    return Path(m.group(1).strip())


def find_latest_existing_result(base_result_dir: Path, novel_title: str) -> Optional[Path]:
    pattern = f"{novel_title}_*.txt"
    candidates = [p for p in base_result_dir.glob(pattern) if p.is_file()]
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def upsert_metadata_header(path: Path, source: str, date_yyyymmdd: str) -> None:
    text = path.read_text(encoding="utf-8", errors="ignore")
    header = f"# generated_by: v18 | source: {source} | date: {date_yyyymmdd}"
    lines = text.splitlines()
    if lines and lines[0].startswith("# generated_by:"):
        lines[0] = header
        new_text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    else:
        new_text = f"{header}\n{text}"
    path.write_text(new_text, encoding="utf-8")


def run_generator(
    python_bin: str,
    generator: Path,
    config: Path,
    model: str,
    outline_file: Path,
    timeout_sec: int,
    no_polish: bool,
) -> Tuple[bool, str, Optional[Path]]:
    cmd = [
        python_bin,
        str(generator),
        "-c",
        str(config),
        "-m",
        model,
    ]
    if no_polish:
        cmd.append("--no-polish")
    cmd.append(str(outline_file))
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=timeout_sec,
    )
    out = proc.stdout or ""
    out_path = parse_output_path(out)
    ok = proc.returncode == 0 and out_path is not None and out_path.exists()
    return ok, out, out_path


def write_generation_index_xlsx(path: Path, rows: List[TaskResult]) -> None:
    ensure_dir(path.parent)
    wb = Workbook()
    ws = wb.active
    ws.title = "generation_index"
    ws.append(
        [
            "batch",
            "outline_filename",
            "novel_title",
            "generated_filename",
            "generator_version",
            "generate_date",
            "status",
            "source",
            "file_size",
            "output_path",
            "note",
        ]
    )
    for r in rows:
        ws.append(
            [
                r.batch,
                r.outline_filename,
                r.novel_title,
                r.generated_filename,
                r.generator_version,
                r.generate_date,
                r.status,
                r.source,
                r.file_size,
                r.output_path,
                r.note,
            ]
        )
    wb.save(path)


def write_generation_index_csv(path: Path, rows: List[TaskResult]) -> None:
    ensure_dir(path.parent)
    fields = [
        "batch",
        "outline_filename",
        "novel_title",
        "generated_filename",
        "generator_version",
        "generate_date",
        "status",
        "source",
        "file_size",
        "output_path",
        "note",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {
                    "batch": r.batch,
                    "outline_filename": r.outline_filename,
                    "novel_title": r.novel_title,
                    "generated_filename": r.generated_filename,
                    "generator_version": r.generator_version,
                    "generate_date": r.generate_date,
                    "status": r.status,
                    "source": r.source,
                    "file_size": r.file_size,
                    "output_path": r.output_path,
                    "note": r.note,
                }
            )


def write_batch_log(path: Path, rows: List[TaskResult]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        f.write("batch\toutline_filename\tgenerated_filename\tstatus\tfile_size\n")
        for r in rows:
            f.write(
                f"{r.batch}\t{r.outline_filename}\t{r.generated_filename}\t{r.status}\t{r.file_size}\n"
            )


def quick_check_novel(path: Path) -> Dict[str, str]:
    txt = path.read_text(encoding="utf-8", errors="ignore")
    chapters = len(re.findall(r"第\s*\d+\s*章", txt))
    has_error_text = bool(re.search(r"Traceback|API Key|ERROR|Exception", txt, flags=re.IGNORECASE))
    return {
        "chapters": str(chapters),
        "size": str(path.stat().st_size),
        "error_flag": "yes" if has_error_text else "no",
    }


def write_spot_check_report(path: Path, selected_paths: List[Path]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        f.write("Phase0.5 抽检报告（自动抽检5篇）\n")
        f.write("=================================\n\n")
        for p in selected_paths:
            ck = quick_check_novel(p)
            f.write(f"- 文件: {p.name}\n")
            f.write(f"  章节数命中: {ck['chapters']}\n")
            f.write(f"  文件大小: {ck['size']} bytes\n")
            f.write(f"  错误文本标记: {ck['error_flag']}\n\n")


def maybe_link_data_generated(data_generated: Path, target_generated_root: Path) -> None:
    if data_generated.exists() and not data_generated.is_symlink():
        return
    if data_generated.is_symlink() or data_generated.exists():
        data_generated.unlink()
    data_generated.symlink_to(target_generated_root)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Phase0.4/0.5 AI generated dataset")
    parser.add_argument("--part1-dir", default="data/outline/part1_qc_passed")
    parser.add_argument("--part2-dir", default="data/outline/part2_qc_passed")
    parser.add_argument("--part1-count", type=int, default=100)
    parser.add_argument("--part2-count", type=int, default=65)
    parser.add_argument("--seed", type=int, default=20260410)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--python-bin", default=sys.executable)
    parser.add_argument("--generator", default="system/generators/novel_generator_v18.py")
    parser.add_argument("--config", default="system/config/novel_config_v18.json")
    parser.add_argument("--model", default="deepseek")
    parser.add_argument("--timeout-sec", type=int, default=3600)
    parser.add_argument("--no-polish", action="store_true", default=True)
    parser.add_argument("--result-root", default="outputs/phase0_5")
    parser.add_argument("--existing-result-dir", default="system/outputs/generated_novels/result")
    parser.add_argument("--reuse-existing", action="store_true", default=True)
    args = parser.parse_args()

    part1_dir = Path(args.part1_dir).resolve()
    part2_dir = Path(args.part2_dir).resolve()
    generator = Path(args.generator).resolve()
    config = Path(args.config).resolve()
    result_root = Path(args.result_root).resolve()
    existing_result_dir = Path(args.existing_result_dir).resolve()
    today = datetime.now().strftime("%Y%m%d")

    p04_root = result_root / "phase0_4_dataset"
    selected_p1_dir = p04_root / "selected_outlines" / "part1"
    selected_p2_dir = p04_root / "selected_outlines" / "part2"

    p05_root = result_root / "generated_novels"
    out_p1_dir = p05_root / "part1"
    out_p2_dir = p05_root / "part2"
    clean_dir_txt(out_p1_dir)
    clean_dir_txt(out_p2_dir)

    rng = random.Random(args.seed)

    part1_files = list_txt(part1_dir)
    part2_files = list_txt(part2_dir)
    if len(part1_files) < args.part1_count:
        raise RuntimeError(f"part1数量不足：{len(part1_files)} < {args.part1_count}")
    if len(part2_files) < args.part2_count:
        raise RuntimeError(f"part2数量不足：{len(part2_files)} < {args.part2_count}")

    part1_selected = sorted(rng.sample(part1_files, args.part1_count), key=lambda p: p.name)
    part2_selected = sorted(rng.sample(part2_files, args.part2_count), key=lambda p: p.name)

    copy_selected(part1_selected, selected_p1_dir)
    copy_selected(part2_selected, selected_p2_dir)

    tasks: List[Task] = []
    for i, p in enumerate(part1_selected, start=1):
        tasks.append(Task(batch="A", source="part1", outline_path=p, generated_filename=f"gen_p1_{i:03d}.txt"))
    for i, p in enumerate(part2_selected, start=1):
        tasks.append(Task(batch="B", source="part2", outline_path=p, generated_filename=f"gen_p2_{i:03d}.txt"))

    def run_task(task: Task) -> TaskResult:
        novel_title = extract_novel_title(task.outline_path.name)
        target_dir = out_p1_dir if task.source == "part1" else out_p2_dir
        target_path = target_dir / task.generated_filename

        source_path: Optional[Path] = None
        note = ""
        status = "failed"

        if args.reuse_existing and existing_result_dir.exists():
            hit = find_latest_existing_result(existing_result_dir, novel_title)
            if hit and hit.exists():
                source_path = hit
                status = "success"
                note = "reused_existing_result"

        if source_path is None:
            try:
                ok, out_log, out_path = run_generator(
                    python_bin=args.python_bin,
                    generator=generator,
                    config=config,
                    model=args.model,
                    outline_file=task.outline_path,
                    timeout_sec=args.timeout_sec,
                    no_polish=args.no_polish,
                )
                if ok and out_path and out_path.exists():
                    source_path = out_path
                    status = "success"
                else:
                    status = "failed"
                    note = (out_log or "")[-800:]
            except Exception as e:
                status = "failed"
                note = str(e)

        if source_path and source_path.exists():
            shutil.copy2(source_path, target_path)
            upsert_metadata_header(target_path, source=task.source, date_yyyymmdd=today)
            file_size = target_path.stat().st_size

            # 生成质检：小于3KB判定失败并尝试重跑1次
            if file_size < 3 * 1024:
                try:
                    ok2, out_log2, out_path2 = run_generator(
                        python_bin=args.python_bin,
                        generator=generator,
                        config=config,
                        model=args.model,
                        outline_file=task.outline_path,
                        timeout_sec=args.timeout_sec,
                        no_polish=args.no_polish,
                    )
                    if ok2 and out_path2 and out_path2.exists():
                        shutil.copy2(out_path2, target_path)
                        upsert_metadata_header(target_path, source=task.source, date_yyyymmdd=today)
                        file_size = target_path.stat().st_size
                        if file_size >= 3 * 1024:
                            status = "rerun_success"
                            note = (note + " | rerun_success").strip(" |")
                        else:
                            status = "failed_short"
                            note = (note + " | rerun_still_short").strip(" |")
                    else:
                        status = "failed_short"
                        note = (note + " | rerun_failed").strip(" |") + " " + (out_log2 or "")[-200:]
                except Exception as e:
                    status = "failed_short"
                    note = (note + " | rerun_exception:" + str(e)).strip(" |")

            return TaskResult(
                batch=task.batch,
                source=task.source,
                outline_filename=task.outline_path.name,
                novel_title=novel_title,
                generated_filename=task.generated_filename,
                generator_version="v18",
                generate_date=today,
                status=status,
                file_size=file_size,
                output_path=str(target_path),
                note=note,
            )

        return TaskResult(
            batch=task.batch,
            source=task.source,
            outline_filename=task.outline_path.name,
            novel_title=novel_title,
            generated_filename=task.generated_filename,
            generator_version="v18",
            generate_date=today,
            status=status,
            file_size=0,
            output_path=str(target_path),
            note=note,
        )

    results: List[TaskResult] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        fut_map = {ex.submit(run_task, t): t for t in tasks}
        done = 0
        total = len(tasks)
        for fut in as_completed(fut_map):
            r = fut.result()
            results.append(r)
            done += 1
            print(
                f"[{done}/{total}] {r.batch} {r.generated_filename} {r.status} size={r.file_size}",
                flush=True,
            )

    results.sort(key=lambda r: (r.batch, r.generated_filename))

    index_csv = result_root / "generation_index.csv"
    index_xlsx = result_root / "generation_index.xlsx"
    data_index_xlsx = Path("data/generation_index.xlsx").resolve()
    batch_log = result_root / "batch_log.txt"
    summary_txt = result_root / "phase0_4_0_5_summary.txt"
    sample_report = result_root / "spot_check_report.txt"

    write_generation_index_csv(index_csv, results)
    write_generation_index_xlsx(index_xlsx, results)
    shutil.copy2(index_xlsx, data_index_xlsx)
    write_batch_log(batch_log, results)

    success_paths = [Path(r.output_path) for r in results if r.status in {"success", "rerun_success"} and Path(r.output_path).exists()]
    sample_size = min(5, len(success_paths))
    sample_paths = sorted(random.Random(args.seed + 99).sample(success_paths, sample_size), key=lambda p: p.name) if sample_size else []
    write_spot_check_report(sample_report, sample_paths)

    # 兼容实验方案路径：data/generated_novels -> outputs/phase0_5/generated_novels
    maybe_link_data_generated(Path("data/generated_novels").resolve(), p05_root)

    a_ok = sum(1 for r in results if r.batch == "A" and r.status in {"success", "rerun_success"})
    b_ok = sum(1 for r in results if r.batch == "B" and r.status in {"success", "rerun_success"})
    with summary_txt.open("w", encoding="utf-8") as f:
        f.write("Phase0.4 + Phase0.5 执行汇总\n")
        f.write("================================\n\n")
        f.write("Phase0.4 数据集构成\n")
        f.write(f"- Batch A（Part1抽样）: {len(part1_selected)}\n")
        f.write(f"- Batch B（Part2抽样）: {len(part2_selected)}\n")
        f.write("- 历史数据库梗概集: 当前工作区未发现独立目录，本次未纳入\n\n")
        f.write("Phase0.5 生成结果\n")
        f.write(f"- Batch A 成功: {a_ok}/{len(part1_selected)}\n")
        f.write(f"- Batch B 成功: {b_ok}/{len(part2_selected)}\n")
        f.write(f"- 总成功: {a_ok + b_ok}/{len(results)}\n")
        f.write(f"- generation_index.xlsx: {index_xlsx}\n")
        f.write(f"- data/generation_index.xlsx: {data_index_xlsx}\n")
        f.write(f"- batch_log.txt: {batch_log}\n")
        f.write(f"- 抽检报告: {sample_report}\n")
        f.write(f"- 输出小说目录: {p05_root}\n")
        f.write(f"- 方案路径映射(data/generated_novels): {Path('data/generated_novels').resolve()}\n")

    print("Phase0.4/0.5 pipeline done.")
    print(f"BatchA success {a_ok}/{len(part1_selected)}")
    print(f"BatchB success {b_ok}/{len(part2_selected)}")
    print(f"Index: {index_xlsx}")
    print(f"Summary: {summary_txt}")


if __name__ == "__main__":
    main()
