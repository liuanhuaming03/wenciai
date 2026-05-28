from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def load_json_config(path: Path) -> dict:
    """Load a JSON config file and return an empty dict on recoverable errors."""
    path = Path(path)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"【警告】{path.name} 加载失败: {exc}")
    else:
        print(f"【警告】文件未找到: {path}")
    return {}


def get_nested(conf: dict, key: str, default: Any = None) -> Any:
    """Read dotted keys from nested dictionaries."""
    cur: Any = conf
    for part in key.split("."):
        if not isinstance(cur, dict):
            return default
        cur = cur.get(part)
        if cur is None:
            return default
    return cur


def prompt_block(conf: dict, key: str, default: str = "") -> str:
    value = get_nested(conf, f"prompt_blocks.{key}", default)
    return str(value or default).strip()


def project_path_from_config(conf: dict, project_root: Path, key: str, default: str) -> Path:
    raw = str(get_nested(conf, f"paths.{key}", default) or default).strip()
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (Path(project_root) / path).resolve()


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge dictionaries without mutating inputs."""
    merged = dict(base or {})
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _read_md_sections(path: Path) -> dict[str, str]:
    """Parse `## section` Markdown blocks into raw strings."""
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", text, flags=re.MULTILINE))
    sections: dict[str, str] = {}
    for idx, match in enumerate(matches):
        name = match.group(1).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        sections[name] = text[start:end].strip()
    return sections


def _parse_json_section(raw: str, default: Any) -> Any:
    if not str(raw or "").strip():
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _put_prompt_block(conf: dict, key: str, value: str) -> None:
    if str(value or "").strip():
        conf.setdefault("prompt_blocks", {})[key] = str(value).strip()


def _merge_prompt_file(conf: dict, path: Path, mapping: dict[str, str]) -> dict:
    sections = _read_md_sections(path)
    if not sections:
        return conf
    out = dict(conf)
    for section, target in mapping.items():
        value = sections.get(section, "")
        if not str(value or "").strip():
            continue
        if target.startswith("prompt_blocks."):
            _put_prompt_block(out, target.split(".", 1)[1], value)
        elif target in {"style_rules", "format_rules", "context_rules"}:
            out[target] = _parse_json_section(value, out.get(target, []))
        else:
            out[target] = value.strip()
    return out


def load_generator_config(path: Path) -> dict:
    """Load split generator config and return the legacy flat config shape.

    `novel_config.json` remains a migration fallback. Split files override the
    same legacy keys so existing `c("...")` calls keep working unchanged.
    """
    path = Path(path)
    generator_dir = path.parent
    conf = load_json_config(path)

    for name in ("runtime.json",):
        conf = _deep_merge(conf, load_json_config(generator_dir / name))

    for name in ("defaults.json", "source_progress.json", "text_quality.json"):
        conf = _deep_merge(conf, load_json_config(generator_dir / "dictionaries" / name))

    positive_examples = load_json_config(generator_dir / "examples" / "positive_examples.json")
    negative_examples = load_json_config(generator_dir / "examples" / "negative_examples.json")
    if positive_examples:
        conf["positive_examples"] = positive_examples
    if negative_examples:
        conf["negative_examples"] = negative_examples

    prompts_dir = generator_dir / "prompts"
    conf = _merge_prompt_file(
        conf,
        prompts_dir / "scene_card.md",
        {
            "system": "scene_card_system_prompt",
            "user": "scene_card_prompt",
            "format": "scene_card_format",
            "repair_system": "scene_card_repair_system_prompt",
            "repair_user": "scene_card_repair_prompt",
            "blocks.scene_card_quality_boost": "prompt_blocks.scene_card_quality_boost",
        },
    )
    conf = _merge_prompt_file(
        conf,
        prompts_dir / "chapter_writer.md",
        {
            "system": "generate_system_prompt",
            "user": "generate_prompt",
            "style_rules": "style_rules",
            "format_rules": "format_rules",
            "context_rules": "context_rules",
            "chapter4_paywall_prompt": "chapter4_paywall_prompt",
            "blocks.framework_base_prompt": "prompt_blocks.framework_base_prompt",
            "blocks.framework_execution_prompt": "prompt_blocks.framework_execution_prompt",
            "blocks.opening_blast_prompt": "prompt_blocks.opening_blast_prompt",
            "blocks.novel_quality_boost": "prompt_blocks.novel_quality_boost",
            "blocks.human_flavor_prompt": "prompt_blocks.human_flavor_prompt",
        },
    )
    conf = _merge_prompt_file(
        conf,
        prompts_dir / "summary.md",
        {
            "system": "summary_system_prompt",
            "user": "summary_prompt",
        },
    )
    conf = _merge_prompt_file(
        conf,
        prompts_dir / "global_pad.md",
        {
            "user": "global_pad_prompt",
        },
    )
    return conf
