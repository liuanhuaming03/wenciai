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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.splitter import novel_splitter as splitter


DEFAULT_INPUT_DIR = ROOT / "data" / "corpus_100" / "bestseller"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "corpus_100" / "outline"
MANIFEST_NAME = ".split_manifest.json"
MIN_ALTERNATIVE_CHAPTERS = 3
CHINESE_NUMERAL_CHARS = "零〇一二两三四五六七八九十百千"
INTRO_MARKER_LINES = {"导语", "导语：", "导读", "导读：", "简介", "简介：", "前言", "前言："}
SAFE_SUMMARY_REPLACEMENTS = {
    "炸飞机": "制造重大安全事件",
    "炸": "制造危险",
    "爆炸": "安全事故",
    "汽油": "危险物品",
    "毒": "违禁风险",
    "血": "伤情",
    "针": "尖锐物",
}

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
        chapters.append({
            "number": len(chapters) + 1,
            "source_number": chapter_num,
            "source_heading": lines[line_index].strip(),
            "title": chapter_title,
            "content": content,
        })
    return chapters, style


def strip_explicit_leading_intro_block(novel_text: str) -> tuple[str, dict[str, str | int]]:
    """Remove a top-level intro block only when it is explicitly labeled."""
    lines = str(novel_text or "").splitlines()
    first_nonempty_index = next((idx for idx, line in enumerate(lines) if line.strip()), None)
    if first_nonempty_index is None:
        return novel_text, {"removed": 0}

    first_nonempty = lines[first_nonempty_index].strip()
    if first_nonempty not in INTRO_MARKER_LINES:
        return novel_text, {"removed": 0}

    chapter_start = None
    for idx in range(first_nonempty_index + 1, len(lines)):
        if parse_corpus_chapter_heading(lines[idx]):
            chapter_start = idx
            break

    if chapter_start is None:
        return novel_text, {"removed": 0}

    cleaned_lines = lines[:first_nonempty_index] + lines[chapter_start:]
    removed_lines = chapter_start - first_nonempty_index
    return "\n".join(cleaned_lines).strip() + "\n", {
        "removed": 1,
        "marker": first_nonempty,
        "removed_lines": removed_lines,
    }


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


def should_skip(input_path: Path, output_path: Path, manifest: dict, force: bool, resume_existing: bool = False) -> bool:
    if force or not output_path.exists():
        return False
    current_hash = sha256_file(input_path)
    item = manifest.get(input_path.name, {})
    if item.get("sha256") == current_hash and item.get("output") == output_path.name:
        return True
    return resume_existing


def normalize_split_output(text: str) -> str:
    """Normalize common Markdown drift into the plain outline format consumed by RAG builders."""
    normalized_lines: list[str] = []
    section_heading_re = re.compile(r"^([一二三四五六七八]、[^】]+)$")
    chapter_heading_re = re.compile(r"^第\s*([0-9]{1,3}|[零〇一二两三四五六七八九十百千]+)\s*章[:：]?\s*$")

    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            normalized_lines.append("")
            continue
        if line.startswith("#"):
            line = line.lstrip("#").strip()
            if "拆解" in line and "报告" in line:
                continue
        bold_match = re.match(r"^\*\*(.+?)\*\*$", line)
        if bold_match:
            line = bold_match.group(1).strip()
        line = re.sub(r"^\s*[-*]\s*(【[^】]+】[:：])", r"\1", line)
        line = re.sub(r"^\s*[-*]\s*([^：:]{1,16}[:：])", r"\1", line)
        section_match = section_heading_re.match(line)
        if section_match:
            line = f"【{section_match.group(1)}】"
        chapter_match = chapter_heading_re.match(line)
        if chapter_match:
            number = splitter.chinese_numeral_to_int(chapter_match.group(1))
            if number:
                line = f"第{number}章："
        inline_list_match = re.match(r"^【(核心人物|核心关系)】[:：]\s*(.+)$", line)
        if inline_list_match:
            normalized_lines.append(f"【{inline_list_match.group(1)}】")
            normalized_lines.append(inline_list_match.group(2).strip())
            continue
        normalized_lines.append(line)

    normalized = "\n".join(normalized_lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    normalized = normalize_character_profile_separators(normalized)
    return normalized.strip() + "\n"


def normalize_character_profile_separators(text: str) -> str:
    """Ensure character bio blocks stay separable for outline_schema.parse_character_profiles."""
    start = text.find("【七、人物小传】")
    end = text.find("【八、小说大纲】")
    if start < 0 or end <= start:
        return text

    prefix = text[:start]
    section = text[start:end]
    suffix = text[end:]
    lines = section.splitlines()
    fixed: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        next_line = lines[index + 1].strip() if index + 1 < len(lines) else ""
        looks_like_name = (
            index > 0
            and stripped
            and "：" not in stripped
            and ":" not in stripped
            and not stripped.startswith("【")
            and len(stripped) <= 18
            and re.match(r"^定位[:：]", next_line)
        )
        if looks_like_name and fixed and fixed[-1].strip():
            fixed.append("")
        fixed.append(line)
    return prefix + "\n".join(fixed).strip() + "\n" + suffix


def sanitize_summary_text(text: str, limit: int = 180) -> str:
    compact = re.sub(r"\s+", " ", str(text or "")).strip()
    for src, dst in SAFE_SUMMARY_REPLACEMENTS.items():
        compact = compact.replace(src, dst)
    if len(compact) <= limit:
        return compact
    cut = compact[:limit]
    for marker in ("。", "！", "？", "；", "，"):
        index = cut.rfind(marker)
        if index >= max(40, limit // 2):
            return cut[: index + 1].strip()
    return cut.rstrip("，。；：:、 ")


def is_sensitive_output_error(error: Exception) -> bool:
    message = str(error)
    return "OutputTextSensitiveContentDetected" in message or "sensitive" in message.lower()


def build_local_safe_split(source_title: str, novel_text: str, chapters: list[dict[str, str | int]]) -> str:
    title = re.sub(r"^\d+[_-]?", "", source_title).strip() or "语料故事"
    opening = sanitize_summary_text(novel_text, limit=120)
    chapter_lines: list[str] = []
    if chapters:
        total = len(chapters)
        for index, chapter in enumerate(chapters, start=1):
            summary = sanitize_summary_text(str(chapter.get("content", "")), limit=180)
            chapter_lines.extend([
                f"第{index}章：",
                f"- 剧情：{summary}",
                "- 文章情绪：冲突推进、信息递进、反转蓄势。",
                "- 读者情绪：好奇、紧张、期待后续反击与真相揭开。",
                "- 本章节奏：中快，围绕核心矛盾推进关键情节。",
                "",
            ])
    else:
        total = 10
        text = sanitize_summary_text(novel_text, limit=1800)
        segment_len = max(1, len(text) // total)
        for index in range(1, total + 1):
            segment = text[(index - 1) * segment_len : index * segment_len] or text[:160]
            chapter_lines.extend([
                f"第{index}章：",
                f"- 剧情：{sanitize_summary_text(segment, limit=180)}",
                "- 文章情绪：冲突推进、信息递进、反转蓄势。",
                "- 读者情绪：好奇、紧张、期待后续反击与真相揭开。",
                "- 本章节奏：中快，围绕核心矛盾推进关键情节。",
                "",
            ])

    return normalize_split_output(f"""
【一、世界观】
现实都市生活中的情感、家庭或职场冲突场域。
【男/女频】：女频
【题材】：都市爽文

【二、核心梗】
【核心梗】：误解构陷、身份反转、证据反击、关系清算。
【核心冲突】：主角被误解或压迫后，通过事实、证据和行动完成反击。
【核心冲突场景】：围绕“{title}”展开的公开冲突与反转现场。
【套路关键词】：被冤反击、舆论反转、证据打脸、关系清算。

【三、故事背景】
具体时空/场景：当代都市生活场景。
场景核心特质：熟人关系密集、舆论压力强、矛盾爆发快，适合爽文式反转推进。

【四、故事梗概】
【开场冲突】：{opening}
【主角画像】：主角处于被误解或被压迫的位置，前期隐忍克制，后期依靠信息差和证据完成反击。
【主线事件】：故事围绕误解升级、对立方施压、关键证据出现、真相反转和关系清算展开。
【结局】：主角摆脱压迫并完成情绪释放，对立方承担后果，读者获得反击爽感。

【五、一句话卖点】
主角被误解和压迫后没有硬碰硬，而是抓住关键证据完成公开反转，让对立方自食其果，形成强烈打脸爽点。

【六、人物关系】
【关系总述】：主角与对立方围绕误解、利益和真相形成强冲突，盟友或旁观者在反转节点见证真相。
【核心人物】：
主角｜核心受压者与反击者｜主角阵营｜隐忍克制、证据意识强、反击果断、情绪稳定
对立方｜制造误解或施压者｜反派阵营｜强势施压、误导舆论、利益驱动、结局受挫
旁观者｜见证反转者｜中立阵营｜受舆论影响、态度摇摆、最终见证真相
【核心关系】：主角与对立方是误解构陷和反击清算关系；主角与旁观者是从被误解到被重新理解的舆论关系。

【七、人物小传】
主角
定位：核心反击者
标签：隐忍、冷静、证据意识强、行动果断
形象：处于压力中心但保持理智的人。
性格：克制、坚韧、善于抓住关键事实。
关键经历：遭遇误解和施压后，逐步掌握主动权并推动真相反转。
最终结局：完成反击和关系清算，重新夺回主动权。
优点：理性、坚韧、执行力强。
缺点：前期承受压力较多，容易被外界误解。

对立方
定位：主要冲突制造者
标签：强势、误导、施压、结局受挫
形象：在关系或舆论中占据先手的人。
性格：自利、急躁、缺乏边界感。
关键经历：不断推动冲突升级，最终被事实反噬。
最终结局：承担后果，失去舆论或关系优势。
情感变化：得意到慌乱，再到被动受挫。

【八、小说大纲】
第一阶段（起）：冲突爆发。
{chr(10).join(chapter_lines)}
""")


def build_source_chapter_prompt(
    novel_text: str,
    chapters: list[dict[str, str | int]],
    source_title: str,
    retry_feedback: str = "",
) -> list[dict[str, str]]:
    chapter_lines: list[str] = []
    for chapter in chapters:
        anchors = splitter.build_chapter_anchor_snippets(str(chapter.get("content", "")), max_snippets=4)
        source_heading = str(chapter.get("source_heading", "")).strip()
        source_no = chapter.get("source_number", chapter.get("number", ""))
        source_label = source_heading or f"第{source_no}章"
        line = (
            f"建库第{chapter['number']}章（原文标识：{source_label}）"
            f"标题：{str(chapter.get('title', '')).strip() or '无标题'}"
        )
        if anchors:
            line += f"；锚点：{' / '.join(anchors)}"
        chapter_lines.append(line)

    total = len(chapters)
    system = (
        "你是一个严格遵守格式的短篇小说拆解助手。"
        "本次任务用于历史爆款语料建库，必须输出 RAG 构建器可解析的纯文本拆解格式，"
        "但【八、小说大纲】必须按原文实际章节数输出章节总结。"
        "你需要一次性阅读整篇文章，在同一份拆解结果里完成全局拆解和逐章总结。"
        "第X章只能总结章节索引中对应的建库第X章，禁止跨章借用、提前剧透、延后挪用或合并相邻章事件。"
        "只输出最终拆解结果，不要解释过程，不要使用 Markdown 标题或加粗。"
    )
    feedback = f"\n\n上次输出需要修正的问题：\n{retry_feedback.strip()}\n" if retry_feedback.strip() else ""
    user = f"""请对下面这篇小说做历史语料建库专用拆解。

源文件标题：{source_title}

硬性要求：
1. 必须按下面 8 个模块输出，模块名必须一字不差：
【一、世界观】
【二、核心梗】
【三、故事背景】
【四、故事梗概】
【五、一句话卖点】
【六、人物关系】
【七、人物小传】
【八、小说大纲】
2. 不要输出 Markdown 标题、#、**加粗**、表格、代码块、报告标题或解释文字。
3. 【八、小说大纲】必须输出第1章到第{total}章，共{total}章，章节数必须与原文实际章节块数一致。
4. 每章格式固定为：
第X章：
- 剧情：100-200字，按时间顺序概括索引中同一建库编号对应的原文章节块
- 文章情绪：
- 读者情绪：
- 本章节奏：
5. 原文章节索引已经按实际章节块顺序重新编号；输出“第X章”表示索引中的“建库第X章”。如果原文标识跳号或不连续，以建库编号为准，不要补不存在的章节。
6. 阶段标题使用起、承、转、合，按故事进度分配到这些章节中，格式示例：第一阶段（起）：起势铺垫。
7. 每章只能使用索引中同一建库编号对应章节的信息，不能引用前后章节事件。
8. 不要输出“无”“未提及”“不明”等空洞占位词，信息不足时基于原文保守推断。
9. 这是一次整篇文章拆解，不要只输出单章，不要把章节总结拆成多次任务。
10. 涉及违法、暴力、伤害、事故、血腥、隐私或性骚扰等高风险内容时，只能用中性、概括性说法描述冲突和后果，不要展开操作细节、器具细节或刺激性描写。

各模块填写规则：
【一、世界观】
第一行写世界观短语；随后必须写【男/女频】：男频或女频；【题材】：从恋爱婚姻、职场奋斗、悬疑推理、豪门恩怨、女性成长、都市爽文、校园生活、复仇翻案、仙侠玄幻、穿越重生、市井生活、赘婿逆袭、娱乐圈、军旅热血、竞技体育、养生励志中单选一个。
【二、核心梗】
写【核心梗】、【核心冲突】、【核心冲突场景】，核心梗给3-4个具象套路关键词。
【三、故事背景】
按具体时空/场景 + 场景核心特质描述。
【四、故事梗概】
必须写【开场冲突】、【主角画像】、【主线事件】、【结局】。
【五、一句话卖点】
50字左右概括核心人物/处境 + 核心冲突 + 结局结果 + 情绪递进爽点。
【六、人物关系】
必须写【关系总述】、【核心人物】、【核心关系】；核心人物每行格式为：人物名｜人物定位｜所属阵营｜3-4个标签。
【七、人物小传】
按人物分块，每个角色写：定位、标签、形象、性格、关键经历、最终结局；主角补优点/缺点，反派补情感变化。
{feedback}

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


def detect_outline_count_issues(result: str, expected_count: int) -> list[str]:
    blocks = splitter.extract_outline_chapter_blocks(result)
    numbers = sorted(blocks)
    expected = list(range(1, expected_count + 1))
    if numbers == expected:
        return []
    return [f"【八、小说大纲】章节编号应为 {expected}，当前为 {numbers}"]


def generate_source_chapter_split(
    config: splitter.SplitConfig,
    novel_text: str,
    chapters: list[dict[str, str | int]],
    source_title: str,
    *,
    max_retries: int,
) -> str:
    retry_feedback = ""
    result = ""
    expected_count = len(chapters)
    for attempt in range(max_retries + 1):
        try:
            raw_result = splitter.call_model_with_messages(
                config,
                build_source_chapter_prompt(novel_text, chapters, source_title, retry_feedback=retry_feedback),
                use_openai_lib=False,
                progress_desc="建库整篇拆解",
            )
        except RuntimeError as exc:
            if is_sensitive_output_error(exc):
                if attempt >= max_retries:
                    print(f"[split-corpus] 敏感输出拦截已达重试上限，使用本地保守摘要兜底: {source_title}")
                    return build_local_safe_split(source_title, novel_text, chapters)
                retry_feedback = (
                    "上次输出被安全系统拦截。请改用更中性、概括的表达，"
                    "不要出现危险行为、伤害细节、器械细节、血腥描写或可模仿步骤；"
                    "仅保留人物关系、冲突原因、情节后果和情绪变化。"
                )
                print(f"[split-corpus] 敏感输出拦截，准备安全重试 {attempt + 1}/{max_retries}: {source_title}")
                continue
            raise
        result = normalize_split_output(raw_result)
        issues = detect_outline_count_issues(result, expected_count)
        if not issues:
            return result
        retry_feedback = "\n".join(issues) + "\n请重新输出完整八大模块，并修正章节数量。"
    return result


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
    novel_text, intro_meta = strip_explicit_leading_intro_block(novel_text)
    if intro_meta.get("removed"):
        print(
            f"[split-corpus] 移除显式前置导语 marker={intro_meta.get('marker')} "
            f"removed_lines={intro_meta.get('removed_lines')} file={input_path.name}"
        )
    chapters, chapter_style = extract_corpus_chapters(novel_text)
    config = build_config(args)

    if chapters:
        print(f"[split-corpus] 识别章节格式={chapter_style} chapters={len(chapters)} file={input_path.name}")
        result = generate_source_chapter_split(
            config,
            novel_text,
            chapters,
            input_path.stem,
            max_retries=args.max_retries,
        )
    else:
        print(f"[split-corpus] 未识别到明确章节，回退到第一步标准10章拆解: {input_path.name}")
        try:
            result = splitter.generate_split_result(config, novel_text, use_openai_lib=False, fast_history=False)
        except RuntimeError as exc:
            if not is_sensitive_output_error(exc):
                raise
            print(f"[split-corpus] 回退拆解触发敏感输出拦截，使用本地保守摘要兜底: {input_path.name}")
            result = build_local_safe_split(input_path.stem, novel_text, chapters)

    result = normalize_split_output(result)
    result = apply_hook_tags(result)
    result = normalize_split_output(result)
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

        numbers = [int(chapter.get("source_number", chapter["number"])) for chapter in chapters]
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
    parser.add_argument("--resume-existing", action="store_true", help="断点续跑：已有输出即跳过，并补写 manifest")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 篇，0 表示全部")
    parser.add_argument("--api-preset", default=os.getenv("NOVEL_SPLIT_API_PRESET", "deepseek-v4"))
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
        if should_skip(input_path, output_path, manifest, args.force, args.resume_existing):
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

    save_manifest(manifest_path, new_manifest)
    print(f"[split-corpus] done processed={processed} skipped={skipped} total={len(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
