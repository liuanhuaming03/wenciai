#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parent
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.splitter import novel_splitter as splitter


DEFAULT_INPUT_DIR = ROOT / "data" / "corpus_100" / "bestseller"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "corpus_100" / "outline"
MANIFEST_NAME = ".split_manifest.json"
MIN_ALTERNATIVE_CHAPTERS = 3
CHINESE_NUMERAL_CHARS = "零〇一二两三四五六七八九十百千"

MARKDOWN_NUMBER_DOT_RE = re.compile(
    r"^\s*(?:[#>-]*\s*)?(?:\*\*|__)?\s*0*([1-9][0-9]{0,2})\s*[\.。]\s*(?:\*\*|__)?\s*$"
)
CJK_QUOTED_NUMBER_RE = re.compile(r"^\s*[「『]\s*0*([1-9][0-9]{0,2})\s*[」』]\s*$")
BRACKETED_CHAPTER_RE = re.compile(
    rf"^\s*[【\[（(]\s*第?\s*([0-9]{{1,3}}|[{CHINESE_NUMERAL_CHARS}]+)\s*章?\s*[】\]）)]\s*$"
)


def parse_corpus_chapter_heading(line: str) -> tuple[str, int, str] | None:
    """Parse chapter headings used by corpus txt files without changing Step 1 parsing."""
    stripped = (line or "").strip()
    if not stripped or len(stripped) > 40:
        return None

    parsed = splitter.parse_chapter_heading(stripped)
    if parsed:
        chapter_num, chapter_title = parsed
        return "standard", chapter_num, chapter_title

    for style, pattern in (
        ("markdown_number_dot", MARKDOWN_NUMBER_DOT_RE),
        ("cjk_quoted_number", CJK_QUOTED_NUMBER_RE),
        ("bracketed_chapter", BRACKETED_CHAPTER_RE),
    ):
        match = pattern.match(stripped)
        if not match:
            continue
        raw_num = match.group(1)
        chapter_num = int(raw_num) if raw_num.isdigit() else splitter.chinese_numeral_to_int(raw_num)
        if chapter_num:
            return style, chapter_num, ""

    return None


def contiguous_prefix_markers(markers: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    expected = 1
    selected: list[tuple[int, int, str]] = []
    for marker in markers:
        _, chapter_num, _ = marker
        if chapter_num == expected:
            selected.append(marker)
            expected += 1
            continue
        if selected and chapter_num <= selected[-1][1]:
            continue
    return selected


def find_corpus_chapter_markers(novel_text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """Find one reliable chapter-marker style for a corpus novel."""
    markers_by_style: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
    for line_index, raw_line in enumerate(novel_text.splitlines()):
        parsed = parse_corpus_chapter_heading(raw_line)
        if not parsed:
            continue
        style, chapter_num, chapter_title = parsed
        markers_by_style[style].append((line_index, chapter_num, chapter_title))

    standard_markers = markers_by_style.get("standard", [])
    if standard_markers:
        return "standard", standard_markers

    best_style = ""
    best_markers: list[tuple[int, int, str]] = []
    best_count = 0
    for style, markers in markers_by_style.items():
        prefix_markers = contiguous_prefix_markers(markers)
        prefix_count = len(prefix_markers)
        if prefix_count > best_count:
            best_style = style
            best_markers = prefix_markers
            best_count = prefix_count

    if best_count < MIN_ALTERNATIVE_CHAPTERS:
        return "", []
    return best_style, best_markers


def extract_corpus_chapters(novel_text: str) -> tuple[list[dict[str, str | int]], str]:
    """Extract chapters for RAG corpus building, including corpus-specific headings."""
    lines = novel_text.splitlines()
    style, markers = find_corpus_chapter_markers(novel_text)
    if not markers:
        return [], ""

    chapters: list[dict[str, str | int]] = []
    for index, (line_index, chapter_num, chapter_title) in enumerate(markers):
        next_line = markers[index + 1][0] if index + 1 < len(markers) else len(lines)
        content = "\n".join(line.rstrip() for line in lines[line_index + 1 : next_line] if line.strip()).strip()
        if not content:
            continue
        chapters.append({"number": chapter_num, "title": chapter_title, "content": content})
    return chapters, style


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_manifest(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_output_path(input_path: Path, output_dir: Path) -> Path:
    return output_dir / f"{input_path.stem}_拆解结果.txt"


def should_skip(input_path: Path, output_path: Path, manifest: dict, force: bool) -> bool:
    if force or not output_path.exists():
        return False
    current_hash = sha256_file(input_path)
    item = manifest.get(input_path.name, {})
    return item.get("sha256") == current_hash and item.get("output") == output_path.name


def stage_starts(total: int) -> dict[int, str]:
    start_2 = min(total, max(2, int(total * 0.3) + 1))
    start_3 = min(total, max(start_2 + 1, int(total * 0.6) + 1))
    start_4 = min(total, max(start_3 + 1, int(total * 0.8) + 1))
    return {
        1: "第一阶段（起）：起势铺垫",
        start_2: "第二阶段（承）：冲突升级",
        start_3: "第三阶段（转）：反转爆发",
        start_4: "第四阶段（合）：结局收束",
    }


def build_source_chapter_prompt(novel_text: str, chapters: list[dict[str, str | int]]) -> list[dict[str, str]]:
    chapter_lines: list[str] = []
    for chapter in chapters:
        anchors = splitter.build_chapter_anchor_snippets(str(chapter.get("content", "")), max_snippets=4)
        line = f"原文第{chapter['number']}章标题：{str(chapter.get('title', '')).strip() or '无标题'}"
        if anchors:
            line += f"；锚点：{' / '.join(anchors)}"
        chapter_lines.append(line)

    total = len(chapters)
    system = (
        "你是一个严格遵守格式的短篇小说拆解助手。"
        "本次任务用于历史爆款语料建库，必须沿用文辞AI第一步拆解的八大模块风格，"
        "但【八、小说大纲】必须按原文实际章节数输出。"
        "第X章只能概括原文第X章，禁止跨章借用、提前剧透、延后挪用或合并相邻章事件。"
        "只输出最终拆解结果，不要解释过程。"
    )
    user = f"""请对下面这篇小说做历史语料建库专用拆解。

硬性要求：
1. 输出仍保留第一步拆解的八大模块结构。
2. 【八、小说大纲】必须输出第1章到第{total}章，共{total}章，章节数必须与原文实际章节数一致。
3. 每章格式固定为：
第X章：
- 剧情：100-200字，按时间顺序概括原文同编号章节
- 文章情绪：
- 读者情绪：
- 本章节奏：
4. 阶段标题使用起、承、转、合，按故事进度分配到这些章节中。
5. 每章只能使用原文同编号章节信息，不能引用前后章节事件。
6. 不要输出“无”“未提及”“不明”等空洞占位词，信息不足时基于原文保守推断。

原文章节索引：
{chr(10).join(chapter_lines)}

【待拆解小说正文】
{novel_text}
"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def build_config(args: argparse.Namespace) -> splitter.SplitConfig:
    model = args.model or os.getenv("NOVEL_SPLIT_MODEL") or splitter.DEFAULT_MODEL
    base_url = args.base_url or os.getenv("NOVEL_SPLIT_BASE_URL") or splitter.DEFAULT_BASE_URL
    api_key = args.api_key or os.getenv("NOVEL_SPLIT_API_KEY") or os.getenv("VOLCENGINE_API_KEY") or splitter.DEFAULT_API_KEY
    temperature = args.temperature if args.temperature is not None else splitter.DEFAULT_TEMPERATURE
    if args.api_preset:
        preset = splitter.API_PRESETS[args.api_preset]
        model = args.model or str(preset["model"])
        base_url = args.base_url or str(preset["url"])
        api_key = api_key or str(preset.get("default_api_key", ""))
        temperature = args.temperature if args.temperature is not None else float(preset.get("temperature", temperature))
    return splitter.SplitConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=temperature,
        max_tokens=args.max_tokens,
    )


def rewrite_source_chapters(
    config: splitter.SplitConfig,
    base_result: str,
    chapters: list[dict[str, str | int]],
    *,
    max_retries: int,
) -> str:
    chapter_map = {
        int(chapter["number"]): {
            "title": str(chapter.get("title", "")).strip(),
            "content": str(chapter.get("content", "")).strip(),
        }
        for chapter in chapters
        if str(chapter.get("content", "")).strip()
    }
    numbers = sorted(chapter_map)
    starts = stage_starts(len(numbers))
    current_stages = list(starts.items())

    def stage_for(chapter_num: int) -> str:
        label = current_stages[0][1]
        for start, name in current_stages:
            if chapter_num >= start:
                label = name
        return label

    blocks: list[str] = []
    for chapter_num in numbers:
        content = chapter_map[chapter_num]["content"]
        title = chapter_map[chapter_num]["title"]
        prev_anchors = splitter.build_chapter_anchor_snippets(chapter_map.get(chapter_num - 1, {}).get("content", ""), max_snippets=3)
        next_anchors = splitter.build_chapter_anchor_snippets(chapter_map.get(chapter_num + 1, {}).get("content", ""), max_snippets=3)
        retry_feedback = ""
        block_text = ""
        for attempt in range(max_retries + 1):
            messages = splitter.build_single_chapter_messages(
                chapter_num=chapter_num,
                chapter_title=title,
                chapter_content=content,
                stage_title=stage_for(chapter_num),
                prev_anchors=prev_anchors,
                next_anchors=next_anchors,
                retry_feedback=retry_feedback,
            )
            raw_block = splitter.call_model_with_messages(
                config,
                messages,
                use_openai_lib=False,
                progress_desc=f"建库拆解第{chapter_num}章",
            )
            block_text = splitter.normalize_single_chapter_block(raw_block, chapter_num)
            issues = splitter.evaluate_outline_chapter_issues(block_text, chapter_num, chapter_map)
            if not issues:
                break
            retry_feedback = "请仅重写本章，并修正以下问题：\n- " + "\n- ".join(issues)
        blocks.append(block_text)

    outline_lines: list[str] = []
    starts_by_no = stage_starts(len(numbers))
    for idx, chapter_num in enumerate(numbers, start=1):
        if idx in starts_by_no:
            outline_lines.append(starts_by_no[idx])
            outline_lines.append("")
        outline_lines.append(blocks[idx - 1])
        if idx != len(numbers):
            outline_lines.append("")

    prefix = base_result.partition("【八、小说大纲】")[0].rstrip()
    return prefix + "\n\n【八、小说大纲】\n" + "\n".join(outline_lines).strip() + "\n"


def apply_hook_tags(result: str) -> str:
    hook_tags = splitter.load_hook_tags()
    if not hook_tags:
        return result
    selected = splitter.retrieve_relevant_hook_tags(result, hook_tags, top_k=splitter.HOOK_TAG_RETRIEVAL_TOP_K)
    calibrated, ai_tags, _ = splitter.calibrate_hook_tags(
        result,
        selected,
        hook_tags,
        top_k=min(6, splitter.HOOK_TAG_RETRIEVAL_TOP_K),
    )
    return splitter.apply_calibrated_core_tags(result, calibrated, ai_tags)


def split_for_rag(input_path: Path, output_path: Path, args: argparse.Namespace) -> None:
    novel_text = splitter.read_input_text(str(input_path))
    chapters, chapter_style = extract_corpus_chapters(novel_text)
    config = build_config(args)

    if chapters:
        print(f"[split-corpus] 识别章节格式={chapter_style} chapters={len(chapters)} file={input_path.name}")
        base_result = splitter.call_model_with_messages(
            config,
            build_source_chapter_prompt(novel_text, chapters),
            use_openai_lib=False,
            progress_desc="建库八大模块拆解",
        )
        result = rewrite_source_chapters(config, base_result, chapters, max_retries=args.max_retries)
    else:
        print(f"[split-corpus] 未识别到明确章节，回退到第一步标准10章拆解: {input_path.name}")
        result = splitter.generate_split_result(config, novel_text, use_openai_lib=False, fast_history=False)

    result = apply_hook_tags(result)
    splitter.save_output(str(output_path), result)
    splitter.save_sidecar_json(str(output_path), splitter.build_sidecar_payload(result))


def audit_corpus(files: list[Path]) -> None:
    count_by_style: dict[str, int] = defaultdict(int)
    zero_files: list[str] = []
    special_files: list[tuple[str, str, int]] = []
    gap_files: list[tuple[str, str, list[int]]] = []

    for input_path in files:
        novel_text = input_path.read_text(encoding="utf-8", errors="ignore")
        chapters, chapter_style = extract_corpus_chapters(novel_text)
        if not chapters:
            count_by_style["none"] += 1
            zero_files.append(input_path.name)
            continue

        count_by_style[chapter_style or "unknown"] += 1
        if chapter_style != "standard":
            special_files.append((input_path.name, chapter_style, len(chapters)))

        numbers = [int(chapter["number"]) for chapter in chapters]
        expected = list(range(numbers[0], numbers[0] + len(numbers))) if numbers else []
        if numbers and numbers != expected:
            gap_files.append((input_path.name, chapter_style, numbers))

    print(f"[audit] files={len(files)}")
    for style, count in sorted(count_by_style.items()):
        print(f"[audit] style={style} files={count}")

    if special_files:
        print("[audit] special heading files:")
        for name, style, count in special_files:
            print(f"  - {name}: {style}, chapters={count}")

    if gap_files:
        print("[audit] non-contiguous chapter numbers:")
        for name, style, numbers in gap_files:
            print(f"  - {name}: {style}, numbers={numbers}")

    if zero_files:
        print("[audit] no explicit chapter headings:")
        for name in zero_files:
            print(f"  - {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch split corpus novels into outline files for RAG building")
    parser.add_argument("--input-dir", default=os.getenv("CORPUS_BESTSELLER_DIR", str(DEFAULT_INPUT_DIR)))
    parser.add_argument("--output-dir", default=os.getenv("CORPUS_OUTLINE_DIR", str(DEFAULT_OUTPUT_DIR)))
    parser.add_argument("--audit-only", action="store_true", help="只扫描章节标识，不调用模型拆解")
    parser.add_argument("--force", action="store_true", help="重新拆解全部语料，不复用已存在结果")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 篇，0 表示全部")
    parser.add_argument("--api-preset", default=os.getenv("NOVEL_SPLIT_API_PRESET", "volcengine"))
    parser.add_argument("--model", default=os.getenv("NOVEL_SPLIT_MODEL", ""))
    parser.add_argument("--base-url", default=os.getenv("NOVEL_SPLIT_BASE_URL", ""))
    parser.add_argument("--api-key", default=os.getenv("NOVEL_SPLIT_API_KEY", ""))
    parser.add_argument("--max-tokens", type=int, default=int(os.getenv("NOVEL_SPLIT_MAX_TOKENS", "6000")))
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-retries", type=int, default=int(os.getenv("CORPUS_SPLIT_MAX_RETRIES", "2")))
    args = parser.parse_args()

    input_dir = Path(args.input_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if not input_dir.exists():
        raise FileNotFoundError(f"语料正文目录不存在: {input_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    files = sorted(path for path in input_dir.iterdir() if path.is_file() and path.suffix.lower() == ".txt")
    if args.limit > 0:
        files = files[: args.limit]
    if not files:
        raise RuntimeError(f"语料正文目录没有 .txt 文件: {input_dir}")

    if args.audit_only:
        audit_corpus(files)
        return 0

    manifest_path = output_dir / MANIFEST_NAME
    manifest = load_manifest(manifest_path)
    new_manifest: dict[str, dict] = {}
    processed = 0
    skipped = 0

    print(f"[split-corpus] input={input_dir}")
    print(f"[split-corpus] output={output_dir}")
    print(f"[split-corpus] files={len(files)} force={args.force}")

    for index, input_path in enumerate(files, start=1):
        output_path = build_output_path(input_path, output_dir)
        current_hash = sha256_file(input_path)
        if should_skip(input_path, output_path, manifest, args.force):
            skipped += 1
            print(f"[split-corpus] skip {index}/{len(files)} {input_path.name}")
        else:
            print(f"[split-corpus] split {index}/{len(files)} {input_path.name}")
            split_for_rag(input_path, output_path, args)
            processed += 1
        new_manifest[input_path.name] = {
            "sha256": current_hash,
            "output": output_path.name,
        }

    save_manifest(manifest_path, new_manifest)
    print(f"[split-corpus] done processed={processed} skipped={skipped} total={len(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
