#!/usr/bin/env python3
"""
小说评分前格式统一工具 v1

用途：
1) 去除作者/平台/元信息行
2) 统一章节标题格式（默认重编号为 第1章 / 第2章 ...）
3) 去除第一章前导语（可关闭）
4) 批量输出清洗文本，方便 AI 味评分前做统一输入
"""

import argparse
import csv
import re
from pathlib import Path


DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "score_reports" / "normalized_texts"

TXT_SUFFIXES = {".txt", ".md"}

META_LINE_PATTERNS = [
    r"^\s*(作者|author|书名|作品简介|简介|文案|导语|标签|关键词|来源|连载状态|更新时间|字数|分类|版权|原创)\s*[：:]\s*.+$",
    r"^\s*(番茄小说|番茄小说网|七猫小说|起点中文网|晋江文学城).*$",
    r"^\s*(本书由.*?整理|仅供学习交流|禁止转载|侵权必删).*$",
]

NOISE_LINE_PATTERNS = [
    r"^\s*[=*_#\-]{4,}\s*$",
    r"^\s*\*+\s*\d+\.?\s*$",
    r"^\s*第?\s*\d+\s*页\s*$",
]

# 识别章节标题（尽量覆盖常见写法）
CHAPTER_PATTERNS = [
    re.compile(r"^\s*【?\s*第([一二三四五六七八九十百千零两\d]+)\s*章(?:[：:\s\-—_·.。].*)?】?\s*$"),
    re.compile(r"^\s*chapter\s*([0-9]+)\s*(?:[：:\s\-—_·.。].*)?$", re.IGNORECASE),
]


def normalize_text(text: str) -> str:
    text = text.replace("\ufeff", "")
    text = text.replace("\u3000", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
    return text.strip()


def is_meta_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    for pat in META_LINE_PATTERNS:
        if re.match(pat, s, flags=re.IGNORECASE):
            return True
    return False


def is_noise_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    return any(re.match(p, s, flags=re.IGNORECASE) for p in NOISE_LINE_PATTERNS)


def detect_chapter_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    return any(p.match(s) for p in CHAPTER_PATTERNS)


def normalize_chapter_line(index: int) -> str:
    return f"第{index}章"


def compact_blank_lines(lines: list[str]) -> list[str]:
    out = []
    prev_blank = False
    for ln in lines:
        if ln.strip():
            out.append(ln.strip())
            prev_blank = False
        else:
            if not prev_blank:
                out.append("")
            prev_blank = True
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def process_text(
    raw: str,
    remove_preface: bool = True,
    max_preface_chars: int = 2000,
    renumber_chapters: bool = True,
) -> tuple[str, dict]:
    text = normalize_text(raw)
    lines = text.split("\n")

    cleaned = []
    removed_meta = 0
    removed_noise = 0
    chapter_positions = []

    # 第一轮：去元信息 / 噪音，保留章节位置
    for line in lines:
        if is_meta_line(line):
            removed_meta += 1
            continue
        if is_noise_line(line):
            removed_noise += 1
            continue
        cleaned.append(line.rstrip())

    # 第二轮：章节标准化
    chapter_count = 0
    standardized = []
    for ln in cleaned:
        if detect_chapter_line(ln):
            chapter_count += 1
            chapter_positions.append(len(standardized))
            if renumber_chapters:
                standardized.append(normalize_chapter_line(chapter_count))
            else:
                standardized.append(ln.strip())
            continue
        standardized.append(ln)

    # 第三轮：去第一章前导语（可选）
    removed_preface_chars = 0
    if remove_preface and chapter_positions:
        first_ch = chapter_positions[0]
        if first_ch > 0:
            preface = "\n".join(standardized[:first_ch]).strip()
            preface_chars = len(preface.replace("\n", ""))
            # 仅移除“有限导语”，避免误删正文
            if preface and preface_chars <= max_preface_chars:
                removed_preface_chars = preface_chars
                standardized = standardized[first_ch:]

    # 第四轮：压缩空行并统一章节周围空行
    standardized = compact_blank_lines(standardized)
    final_lines = []
    for ln in standardized:
        if detect_chapter_line(ln):
            if final_lines and final_lines[-1] != "":
                final_lines.append("")
            final_lines.append(ln.strip())
            final_lines.append("")
        else:
            final_lines.append(ln.strip())
    final_lines = compact_blank_lines(final_lines)

    final_text = "\n".join(final_lines).strip()
    stats = {
        "removed_meta_lines": removed_meta,
        "removed_noise_lines": removed_noise,
        "removed_preface_chars": removed_preface_chars,
        "chapter_count": chapter_count,
        "output_chars": len(final_text.replace("\n", "")),
    }
    return final_text, stats


def read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def collect_files(input_path: Path, recursive: bool) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    if recursive:
        files = [p for p in input_path.rglob("*") if p.is_file() and p.suffix.lower() in TXT_SUFFIXES]
    else:
        files = [p for p in input_path.glob("*") if p.is_file() and p.suffix.lower() in TXT_SUFFIXES]
    return sorted(files)


def build_output_path(src: Path, input_root: Path, output_root: Path, suffix: str) -> Path:
    rel = src.relative_to(input_root) if input_root.is_dir() else Path(src.name)
    name = rel.stem + suffix + ".txt"
    return output_root / rel.parent / name


def main():
    parser = argparse.ArgumentParser(description="小说评分前格式统一工具 v1")
    parser.add_argument("input", help="输入文件或目录")
    parser.add_argument("--output", "-o", default=str(DEFAULT_OUTPUT_DIR), help="输出目录")
    parser.add_argument("--suffix", default="_normalized", help="输出文件名后缀")
    parser.add_argument("--no-recursive", action="store_true", help="目录模式下不递归")
    parser.add_argument("--keep-preface", action="store_true", help="保留第一章前导语")
    parser.add_argument("--max-preface-chars", type=int, default=2000, help="导语最大可移除字数")
    parser.add_argument("--no-renumber", action="store_true", help="不重编号章节标题")
    parser.add_argument("--report", default="", help="CSV报告路径（默认输出目录/normalize_report.csv）")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    output_root = Path(args.output).expanduser().resolve()
    recursive = not args.no_recursive
    remove_preface = not args.keep_preface
    renumber = not args.no_renumber

    if not input_path.exists():
        raise SystemExit(f"输入不存在: {input_path}")

    files = collect_files(input_path, recursive=recursive)
    if not files:
        raise SystemExit(f"未找到可处理文件: {input_path}")

    output_root.mkdir(parents=True, exist_ok=True)
    report_path = Path(args.report).expanduser().resolve() if args.report else (output_root / "normalize_report.csv")
    report_path.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    for src in files:
        raw = read_text_file(src)
        cleaned, stats = process_text(
            raw,
            remove_preface=remove_preface,
            max_preface_chars=args.max_preface_chars,
            renumber_chapters=renumber,
        )
        out_path = build_output_path(src, input_path, output_root, args.suffix)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(cleaned + "\n", encoding="utf-8")

        rows.append({
            "source_path": str(src),
            "output_path": str(out_path),
            "removed_meta_lines": stats["removed_meta_lines"],
            "removed_noise_lines": stats["removed_noise_lines"],
            "removed_preface_chars": stats["removed_preface_chars"],
            "chapter_count": stats["chapter_count"],
            "output_chars": stats["output_chars"],
        })

    with report_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "source_path",
                "output_path",
                "removed_meta_lines",
                "removed_noise_lines",
                "removed_preface_chars",
                "chapter_count",
                "output_chars",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"✅ 处理完成：{len(rows)} 篇")
    print(f"📁 输出目录：{output_root}")
    print(f"📄 报告文件：{report_path}")


if __name__ == "__main__":
    main()

