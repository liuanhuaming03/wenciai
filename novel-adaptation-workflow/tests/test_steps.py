#!/usr/bin/env python3
"""
工作流步骤独立测试脚本

用法：
  python tests/test_steps.py --step 8              # 单独测试 step8（加载之前的快照）
  python tests/test_steps.py --step hook_match     # 测试核心梗匹配
  python tests/test_steps.py --list                # 列出所有快照
  python tests/test_steps.py --step 1 --input "path/to/input.txt"

前置条件：
  先通过前端跑一遍完整流程，快照会自动保存到 tests/snapshots/ 目录。
  之后就可以用本脚本单独测试任意步骤。
"""

import argparse
import json
import os
import sys
from pathlib import Path

# 确保能 import 项目根目录下的 utils
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from utils.llm_extractor import LLMExtractor

SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"
API_KEY = os.getenv("DEEPSEEK_API_KEY", "sk-8e7e4dc397124f259a6d42578da7dde3")
BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")


def load_snapshot(name: str) -> dict:
    filepath = SNAPSHOT_DIR / f"{name}.json"
    if not filepath.exists():
        print(f"❌ 快照不存在: {filepath}")
        print(f"   请先通过前端跑一遍完整流程，快照会自动保存。")
        sys.exit(1)
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def save_result(name: str, data: dict):
    filepath = SNAPSHOT_DIR / f"{name}_test_result.json"
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"✅ 测试结果已保存: {filepath}")


def list_snapshots():
    if not SNAPSHOT_DIR.exists():
        print("快照目录不存在")
        return
    files = sorted(SNAPSHOT_DIR.glob("*.json"))
    if not files:
        print("没有快照文件。请先通过前端跑一遍完整流程。")
        return
    print(f"\n📁 快照目录: {SNAPSHOT_DIR}\n")
    for f in files:
        size_kb = f.stat().st_size / 1024
        print(f"  📄 {f.name:40s} ({size_kb:.1f} KB)")
    print()


def test_step1(extractor: LLMExtractor, input_file: str = None):
    """测试 Step1: 解析+人物关系抽取"""
    print("\n🔄 测试 Step 1: 解析爆款小说拆解文本 + 人物关系抽取")

    if input_file:
        with open(input_file, "r", encoding="utf-8") as f:
            text = f.read().strip()
    else:
        snap = load_snapshot("step1_parse")
        text = snap.get("input", {}).get("text", "")
        if text.endswith("...(truncated)"):
            print("⚠️  快照中的输入文本被截断，建议用 --input 指定完整输入文件")

    print(f"  输入文本长度: {len(text)} 字符")
    result = extractor.parse_and_extract(text=text)
    save_result("step1_parse", result)

    po = result.get("parsed_outline", {})
    rd = result.get("relationship_data", {})
    print(f"  解析世界观: {po.get('worldview', '')[:50]}...")
    print(f"  核心梗: {po.get('core_hooks_list', [])}")
    print(f"  人物数量: {len(rd.get('characters', []))}")
    print(f"  关系数量: {len(rd.get('relationships', []))}")


def test_step5(extractor: LLMExtractor):
    """测试 Step5: 候选方向生成"""
    print("\n🔄 测试 Step 5: 候选小说方向生成")

    snap1 = load_snapshot("step1_parse")
    snap5 = load_snapshot("step5_environment")

    output1 = snap1.get("output", {})
    input5 = snap5.get("input", {})

    parsed_outline = output1.get("parsed_outline", {})
    relationship_data = output1.get("relationship_data", {})
    raw_text = parsed_outline.get("raw_text", "")

    result = extractor.replace_environment(
        original_outline_text=raw_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        selected_worldview=input5.get("selected_worldview", "现代"),
        selected_genres=input5.get("selected_genres", []),
    )
    save_result("step5_environment", result)

    candidates = result.get("candidates", [])
    print(f"  生成候选方向: {len(candidates)} 个")
    for c in candidates:
        print(f"    - {c.get('target_environment', '?')}: {c.get('environment_concept', '')}")


def test_step6(extractor: LLMExtractor):
    """测试 Step6: 人物替换"""
    print("\n🔄 测试 Step 6: 人物替换")

    snap1 = load_snapshot("step1_parse")
    snap5 = load_snapshot("step5_environment")

    output1 = snap1.get("output", {})
    output5 = snap5.get("output", {})

    result = extractor.replace_characters_with_constraints(
        parsed_outline=output1.get("parsed_outline", {}),
        relationship_data=output1.get("relationship_data", {}),
        environment_result=output5,
    )
    save_result("step6_characters", result)

    chars = result.get("characters", [])
    print(f"  新人物数量: {len(chars)}")
    for c in chars:
        print(f"    - {c.get('name', '?')} ({c.get('new_identity', '')})")


def test_step7(extractor: LLMExtractor):
    """测试 Step7: 新故事主线"""
    print("\n🔄 测试 Step 7: 新故事主线生成")

    snap1 = load_snapshot("step1_parse")
    snap5 = load_snapshot("step5_environment")
    snap6 = load_snapshot("step6_characters")

    result = extractor.generate_new_storyline(
        parsed_outline=snap1.get("output", {}).get("parsed_outline", {}),
        environment_result=snap5.get("output", {}),
        character_result=snap6.get("output", {}),
    )
    save_result("step7_storyline", result)

    print(f"  开场冲突: {str(result.get('opening_conflict', ''))[:80]}...")
    print(f"  主线事件: {str(result.get('main_events', ''))[:80]}...")


def test_step8(extractor: LLMExtractor):
    """测试 Step8: 完整框架生成"""
    print("\n🔄 测试 Step 8: 完整小说框架生成")

    snap1 = load_snapshot("step1_parse")
    snap5 = load_snapshot("step5_environment")
    snap6 = load_snapshot("step6_characters")
    snap7 = load_snapshot("step7_storyline")

    output1 = snap1.get("output", {})
    parsed_outline = output1.get("parsed_outline", {})

    result = extractor.generate_new_framework(
        original_outline_text=parsed_outline.get("raw_text", ""),
        parsed_outline=parsed_outline,
        relationship_data=output1.get("relationship_data", {}),
        environment_result=snap5.get("output", {}),
        character_result=snap6.get("output", {}),
        storyline_result=snap7.get("output", {}),
    )
    save_result("step8_framework", result)

    print(f"  世界观: {str(result.get('worldview', ''))[:60]}...")
    print(f"  核心梗: {result.get('core_hooks_list', [])}")
    print(f"  章节数: {len(result.get('chapter_outline', []))}")
    print(f"  final_text 长度: {len(result.get('final_text', ''))}")

    # 显示核心梗匹配详情
    hook_details = result.get("_hook_match_details")
    if hook_details:
        print(f"\n  📌 核心梗匹配详情:")
        print(f"    LLM 原始输出: {hook_details.get('llm_original', [])}")
        print(f"    最终标准化标签: {hook_details.get('final_tags', [])}")


def test_hook_match(extractor: LLMExtractor):
    """测试核心梗匹配"""
    print("\n🔄 测试核心梗匹配")

    # 尝试从快照加载上下文
    keywords = ["逆袭", "复仇", "打脸", "重生", "豪门"]
    story_summary = None
    worldview = ""
    genre = ""

    snap1 = load_snapshot("step1_parse") if (SNAPSHOT_DIR / "step1_parse.json").exists() else None
    if snap1:
        output1 = snap1.get("output", {})
        parsed = output1.get("parsed_outline", {})
        keywords = parsed.get("core_hooks_list", keywords)
        story_summary = parsed.get("story_summary")
        worldview = parsed.get("worldview", "")

    snap5 = load_snapshot("step5_environment") if (SNAPSHOT_DIR / "step5_environment.json").exists() else None
    if snap5:
        input5 = snap5.get("input", {})
        worldview = input5.get("selected_worldview", worldview)
        genres = input5.get("selected_genres", [])
        genre = "、".join(genres) if genres else ""

    print(f"  候选关键词: {keywords}")
    print(f"  世界观: {worldview}")
    print(f"  题材: {genre}")

    result = extractor.match_hooks_standalone(
        candidate_keywords=keywords,
        story_summary=story_summary,
        worldview=worldview,
        genre=genre,
    )
    save_result("hook_match", result)

    print(f"\n  📌 本地匹配:")
    for m in result.get("local_matches", []):
        print(f"    - {m['tag']} ({m['category']}) ← {m['match_type']} by '{m['matched_by']}'")

    print(f"\n  📌 LLM 语义匹配: {result.get('llm_matches', [])}")
    print(f"\n  📌 最终标签: {result.get('final_tags', [])}")


def main():
    parser = argparse.ArgumentParser(description="工作流步骤独立测试")
    parser.add_argument("--step", type=str, help="要测试的步骤: 1, 5, 6, 7, 8, hook_match")
    parser.add_argument("--input", type=str, help="Step1 输入文件路径")
    parser.add_argument("--list", action="store_true", help="列出所有快照")
    args = parser.parse_args()

    if args.list:
        list_snapshots()
        return

    if not args.step:
        parser.print_help()
        return

    print(f"🚀 初始化 LLM Extractor...")
    ext = LLMExtractor(api_key=API_KEY, base_url=BASE_URL)

    step = args.step.lower().strip()

    if step == "1":
        test_step1(ext, args.input)
    elif step in ("5", "env", "environment"):
        test_step5(ext)
    elif step in ("6", "char", "characters"):
        test_step6(ext)
    elif step in ("7", "storyline"):
        test_step7(ext)
    elif step in ("8", "framework"):
        test_step8(ext)
    elif step in ("hook", "hook_match", "hooks"):
        test_hook_match(ext)
    else:
        print(f"❌ 未知步骤: {step}")
        print("  可用: 1, 5, 6, 7, 8, hook_match")

    print("\n✅ 测试完成")


if __name__ == "__main__":
    main()
