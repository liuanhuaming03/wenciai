#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generators.core.config_paths import resolve_config_path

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
    "polish_prompt",
]

REQUIRED_GENERATION_DEFAULTS = [
    "fallback_plot",
    "fallback_emotion",
    "fallback_emotion_arc",
    "fallback_scene_opening",
    "fallback_beat_function",
]

REQUIRED_COMMERCIAL_STRUCTURE = [
    "paywall_chapter",
    "paywall_next_chapter",
    "opening_blast_chapter",
]

OPTIONAL_RULE_SECTIONS = {
    "outline_schema_hints": [
        "chapter_function_hints",
        "hook_type_hints",
        "hook_strength_rules",
        "style_tag_hints",
    ],
    "rag_chunk_build": [
        "scene_inference",
    ],
    "chunk_labeler": [
        "hint_words",
        "fallback_scene_function_rules",
    ],
}

OPTIONAL_SCENE_INFERENCE_KEYS = [
    "scene_function_to_narrative",
    "chapter_function_to_narrative",
    "narrative_to_event_tags",
    "semantic_focus_display_names",
    "temporal_mode_hints",
    "dialogue_pressure_hints",
    "conflict_tone_hints",
    "emotion_mode_hints",
]


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"{path} 不是合法 JSON：{exc}") from exc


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
            for key in REQUIRED_NOVEL_KEYS:
                if key not in data:
                    print(f"[缺字段] {path.relative_to(ROOT)} -> {key}")
                    ok = False
            for key in REQUIRED_GENERATION_DEFAULTS:
                if key not in (data.get("generation_defaults") or {}):
                    print(f"[缺字段] {path.relative_to(ROOT)} -> generation_defaults.{key}")
                    ok = False
            for key in REQUIRED_COMMERCIAL_STRUCTURE:
                if key not in (data.get("commercial_structure") or {}):
                    print(f"[缺字段] {path.relative_to(ROOT)} -> commercial_structure.{key}")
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
