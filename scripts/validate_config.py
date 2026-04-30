#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

CONFIG_FILES = [
    ROOT / "config" / "novel_config_v18.json",
    ROOT / "config" / "format_control_v18.json",
    ROOT / "config" / "chunk_label_schema_v2.json",
    ROOT / "config" / "system_config.template.json",
]

REQUIRED_NOVEL_KEYS = [
    "word_count",
    "llm_settings",
    "paths",
    "rag_settings",
    "outline_rag",
    "prompt_blocks",
    "generate_prompt",
    "polish_prompt",
]


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"{path} 不是合法 JSON：{exc}") from exc


def main() -> int:
    ok = True
    for path in CONFIG_FILES:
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
        if path.name == "novel_config_v18.json":
            for key in REQUIRED_NOVEL_KEYS:
                if key not in data:
                    print(f"[缺字段] {path.relative_to(ROOT)} -> {key}")
                    ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

