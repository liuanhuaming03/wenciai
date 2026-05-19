"""Command line entry point for the novel generator."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import generators.novel_generator as runtime
from generators.generation_pipeline import generate_novel
from generators.planning.source_progress import read_source_text_file

__all__ = ["main"]


def main() -> int:
    parser = argparse.ArgumentParser(description="番茄热榜短篇小说生成器")
    parser.add_argument("input", nargs="?", default="", help="梗概文件路径")
    parser.add_argument("--title", "-t", default="", help="小说标题")
    parser.add_argument("--model", default="", help="模型别名：deepseek / doubao / kimi / deepseek-v4 / gemini / claude / gpt5.4")
    parser.add_argument("--target", type=int, default=runtime.W_TARGET)
    parser.add_argument("--no-polish", action="store_true")
    parser.add_argument("--config", "-c", default="", help="配置文件路径")
    parser.add_argument("--format-config", default="", help="格式控制配置路径")
    parser.add_argument("--outline-dir", default="", help="梗概目录路径")
    parser.add_argument("--humanized", action="store_true", help="强化生活气与人味要求")
    parser.add_argument("--extra-requirement", default="", help="追加本次写作要求")
    parser.add_argument("--save-blueprint", action="store_true", help="额外导出本次蓝图与10章规划")
    parser.add_argument("--intro-text", default="", help="要并入第一章前面的导语文本")
    parser.add_argument("--intro-file", default="", help="要并入第一章前面的导语文本文件")
    parser.add_argument("--source-file", default="", help="原文文件路径，用于构建每章原文情节发展参考")
    parser.add_argument("--max-chapters", type=int, default=0, help="实验模式：只生成前 N 章")
    args = parser.parse_args()
    args.model = str(args.model or runtime.DEF_MOD).strip() or runtime.DEF_MOD

    if args.config and os.path.isfile(args.config):
        runtime.CFG_PATH = Path(args.config)
        runtime.C = runtime.load_json_config(runtime.CFG_PATH)
        runtime._refresh_runtime_paths()
        runtime.MODEL_CFG = runtime.build_volc_model_cfg(runtime.KC)
        print(f"【配置】{runtime.CFG_PATH}")

    if args.format_config and os.path.isfile(args.format_config):
        runtime.FORMAT_CFG_PATH = Path(args.format_config)
        runtime.FC = runtime.load_json_config(runtime.FORMAT_CFG_PATH)
        print(f"【格式配置】{runtime.FORMAT_CFG_PATH}")

    runtime.W_TARGET = args.target

    outline_dir = None
    if args.outline_dir:
        p = Path(args.outline_dir).expanduser()
        outline_dir = p if p.is_dir() else None

    try:
        content, filepath, detected_model = runtime.get_input(args.input, outline_dir, default_model=args.model)
        if detected_model and not str(args.model or "").strip():
            args.model = detected_model
    except Exception as exc:
        print(f"【错误】{exc}")
        return 1

    if not content.strip():
        print("【错误】梗概为空")
        return 1

    input_filename = None
    src = filepath or (args.input if args.input and os.path.isfile(args.input) else None)
    if src:
        raw_name = os.path.splitext(os.path.basename(src))[0]
        input_filename = re.sub(r"^\d+_", "", raw_name)
        input_filename = re.sub(r"[\U0001F300-\U0001F9FF\u2600-\u26FF]", "", input_filename).strip("_ ")

    title = args.title or input_filename or ""
    if not title:
        for pat in [r"故事名[称：:]\s*([^\n，。]{2,20})",
                    r"小说标题[：:]\s*([^\n，。]{2,20})",
                    r"标题[：:]\s*([^\n，。]{2,20})"]:
            match = re.search(pat, content)
            if match:
                title = match.group(1).strip()
                break
    if not title:
        line = content.strip().split("\n")[0].strip()
        line = re.sub(r"[\U0001F300-\U0001F9FF\u2600-\u26FF\d\uFE0F]", "", line)
        title = line[:20].strip() or "novel"

    intro_text = str(args.intro_text or "").strip()
    if args.intro_file:
        intro_path = Path(args.intro_file).expanduser()
        if not intro_path.is_file():
            print(f"【错误】导语文件不存在：{intro_path}")
            return 1
        intro_text = intro_path.read_text(encoding="utf-8").strip()

    source_text = ""
    if args.source_file:
        try:
            source_text = read_source_text_file(args.source_file)
        except Exception as exc:
            print(f"【错误】原文文件读取失败：{exc}")
            return 1

    generate_novel(
        outline=content,
        title=title,
        model=args.model,
        input_filename=input_filename,
        enable_polish=not args.no_polish,
        extra_requirement=args.extra_requirement,
        humanized=args.humanized,
        save_blueprint=args.save_blueprint,
        intro_text=intro_text,
        source_text=source_text,
        max_chapters=args.max_chapters if args.max_chapters > 0 else None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
