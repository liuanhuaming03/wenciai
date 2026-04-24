#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
from pathlib import Path

import generate_novel_from_framework as GEN


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="根据拆解框架生成章节执行蓝图。",
        allow_abbrev=False,
    )
    parser.add_argument("framework", help="框架文件路径，支持 txt/docx")
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="蓝图输出路径；不传则自动生成到 output/chapter_blueprints/",
    )
    parser.add_argument(
        "--api-preset",
        choices=sorted(GEN.API_PRESETS.keys()),
        default="volcengine",
        help="模型预设，默认：volcengine",
    )
    parser.add_argument("--model", default=None, help="覆盖模型名")
    parser.add_argument("--base-url", default=None, help="覆盖接口地址")
    parser.add_argument("--api-key", default=None, help="覆盖 API Key")
    parser.add_argument("--temperature", type=float, default=None, help="覆盖温度")
    parser.add_argument("--max-tokens", type=int, default=10000, help="最大输出 tokens，默认：10000")
    parser.add_argument("--request-timeout", type=int, default=1200, help="接口读取超时秒数，默认：1200")
    parser.add_argument(
        "--human-flavor-file",
        default=str(GEN.DEFAULT_HUMAN_FLAVOR_PATH),
        help="生活气参考文件路径；默认指向 prompts/human_flavor_fewshot.txt",
    )
    parser.add_argument(
        "--humanized",
        action="store_true",
        help="强化生活气与人味，会注入生活化写作规则和参考片段。",
    )
    parser.add_argument(
        "--extra-requirement",
        default="",
        help="补充蓝图要求，例如：强化付费卡点、强化追妻火葬场。",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    total_steps = 5

    GEN.print_progress(1, total_steps, "解析参数")
    framework_path = Path(args.framework).expanduser().resolve()

    GEN.print_progress(2, total_steps, "读取框架内容")
    GEN.print_info(f"框架文件：{framework_path}")
    framework_text = GEN.read_text(str(framework_path))
    human_flavor_text = GEN.load_fewshot_text(args.human_flavor_file) if args.humanized else ""

    GEN.print_progress(3, total_steps, "加载模型配置")
    preset = GEN.API_PRESETS[args.api_preset]
    base_url = args.base_url or preset["url"]
    model = args.model or preset["model"]
    temperature = args.temperature if args.temperature is not None else float(preset["temperature"])
    api_key = GEN.resolve_api_key(args)
    GEN.print_info(f"框架字符数：{len(framework_text)}")
    GEN.print_info(f"模型预设：{args.api_preset}")
    GEN.print_info(f"模型名称：{model}")
    GEN.print_info(f"读取超时：{args.request_timeout}s")
    GEN.print_info(f"生活气增强：{'开启' if args.humanized else '关闭'}")
    if args.humanized:
        GEN.print_info(f"生活气参考文件：{Path(args.human_flavor_file).expanduser().resolve()}")
        GEN.print_info(f"生活气参考字符数：{len(human_flavor_text)}")

    GEN.print_progress(4, total_steps, "构建蓝图提示词并调用模型")
    prompt = GEN.build_blueprint_prompt(
        framework_text,
        args.extra_requirement,
        humanized=args.humanized,
        human_flavor_text=human_flavor_text,
    )
    messages = GEN.build_messages(prompt)
    GEN.print_info(f"提示词字符数：{len(prompt)}")
    result = GEN.run_with_waiting_message(
        GEN.call_model,
        base_url,
        api_key,
        model,
        temperature,
        args.max_tokens,
        messages,
        args.request_timeout,
    )
    GEN.print_info(f"返回字符数：{len(result)}")

    GEN.print_progress(5, total_steps, "写出蓝图文件")
    output_path = GEN.ensure_blueprint_output_path(framework_path, args.output)
    output_path.write_text(result.strip() + "\n", encoding="utf-8")

    print("蓝图生成完成：")
    print(f"- 输入框架: {framework_path}")
    print(f"- 输出蓝图: {output_path}")
    print(f"- 模型: {model}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
