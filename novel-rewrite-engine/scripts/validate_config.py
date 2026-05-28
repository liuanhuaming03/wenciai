#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generators.core.config_paths import resolve_config_path
from generators.core.config_loader import load_generator_config

CONFIG_FILE_KEYS = [
    "novel_config",
    "format_control",
    "chunk_label_schema",
    "outline_schema_taxonomy",
    "outline_schema_hints",
    "rag_chunk_build",
    "rag_outline_build",
    "semantic_chunker",
    "chunk_labeler",
    "system_config_template",
]

REQUIRED_NOVEL_KEYS = [
    "word_count",
    "llm_settings",
    "paths",
    "generation_defaults",
    "commercial_structure",
    "rag_settings",
    "outline_rag",
    "prompt_blocks",
    "generate_prompt",
]

REQUIRED_GENERATION_DEFAULTS = [
    "fallback_plot",
    "fallback_emotion",
    "fallback_scene_opening",
    "fallback_beat_function",
]

REQUIRED_COMMERCIAL_STRUCTURE = [
    "paywall_chapter",
    "paywall_next_chapter",
    "opening_blast_chapter",
]

GENERATOR_SPLIT_FILES = [
    "runtime.json",
    "prompts/scene_card.md",
    "prompts/chapter_writer.md",
    "prompts/summary.md",
    "prompts/global_pad.md",
    "examples/positive_examples.json",
    "examples/negative_examples.json",
    "dictionaries/defaults.json",
    "dictionaries/source_progress.json",
    "dictionaries/text_quality.json",
]

PROMPT_REQUIRED_SECTIONS = {
    "prompts/scene_card.md": [
        "system",
        "user",
        "format",
        "blocks.scene_card_quality_boost",
        "repair_system",
        "repair_user",
    ],
    "prompts/chapter_writer.md": [
        "system",
        "user",
        "style_rules",
        "format_rules",
        "context_rules",
        "chapter4_paywall_prompt",
        "blocks.novel_quality_boost",
    ],
    "prompts/summary.md": ["system", "user"],
    "prompts/global_pad.md": ["user"],
}

OPTIONAL_RULE_SECTIONS = {
    "outline_schema_hints": [
        "chapter_function_hints",
        "hook_type_hints",
        "hook_strength_rules",
        "style_tag_hints",
    ],
    "chunk_labeler": [
        "route_hints",
    ],
}

OPTIONAL_SCENE_INFERENCE_KEYS: list[str] = []


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"{path} 不是合法 JSON：{exc}") from exc


def read_md_sections(path: Path) -> set[str]:
    sections: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            sections.add(line[3:].strip())
    return sections


def main() -> int:
    ok = True
    for config_key in CONFIG_FILE_KEYS:
        path = resolve_config_path(config_key)
        if not path.exists():
            print(f"[缺失] {path.relative_to(ROOT)}")
            ok = False
            continue
        try:
            data = load_json(path)
            print(f"[OK] {path.relative_to(ROOT)}")
        except RuntimeError as exc:
            print(f"[错误] {exc}")
            ok = False
            continue
        if config_key == "novel_config":
            generator_dir = path.parent
            for rel in GENERATOR_SPLIT_FILES:
                split_path = generator_dir / rel
                if not split_path.exists():
                    print(f"[缺失] {split_path.relative_to(ROOT)}")
                    ok = False
                    continue
                if split_path.suffix == ".json":
                    try:
                        load_json(split_path)
                    except RuntimeError as exc:
                        print(f"[错误] {exc}")
                        ok = False
            for rel, sections in PROMPT_REQUIRED_SECTIONS.items():
                prompt_path = generator_dir / rel
                if not prompt_path.exists():
                    continue
                found = read_md_sections(prompt_path)
                for section in sections:
                    if section not in found:
                        print(f"[缺段落] {prompt_path.relative_to(ROOT)} -> ## {section}")
                        ok = False
            data = load_generator_config(path)
            for key in REQUIRED_NOVEL_KEYS:
                if key not in data:
                    print(f"[缺字段] generator split merge -> {key}")
                    ok = False
            for key in REQUIRED_GENERATION_DEFAULTS:
                if key not in (data.get("generation_defaults") or {}):
                    print(f"[缺字段] generator split merge -> generation_defaults.{key}")
                    ok = False
            for key in REQUIRED_COMMERCIAL_STRUCTURE:
                if key not in (data.get("commercial_structure") or {}):
                    print(f"[缺字段] generator split merge -> commercial_structure.{key}")
                    ok = False
            route_specs = data.get("rag_settings", {}).get("route_specs", []) if isinstance(data.get("rag_settings"), dict) else []
            if not isinstance(route_specs, list) or not route_specs:
                print("[缺字段] generator split merge -> rag_settings.route_specs")
                ok = False
            source_templates = data.get("source_progress", {}).get("prompt_templates", {}) if isinstance(data.get("source_progress"), dict) else {}
            if not all(key in source_templates for key in ("input_source", "rag_matched_source_first_chapter")):
                print("[缺字段] generator split merge -> source_progress.prompt_templates.input_source/rag_matched_source_first_chapter")
                ok = False
        for key in OPTIONAL_RULE_SECTIONS.get(config_key, []):
            if key not in data:
                print(f"[提示] {path.relative_to(ROOT)} 可补充规则段 -> {key}")
        if config_key == "rag_chunk_build":
            scene_inference = data.get("scene_inference") or {}
            if isinstance(scene_inference, dict):
                for key in OPTIONAL_SCENE_INFERENCE_KEYS:
                    if key not in scene_inference:
                        print(f"[提示] {path.relative_to(ROOT)} 可补充规则段 -> scene_inference.{key}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
