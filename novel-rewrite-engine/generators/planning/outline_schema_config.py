"""Configuration-backed taxonomy and hint loaders for outline schema parsing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from generators.core.config_loader import load_json_config
from generators.core.config_paths import resolve_config_path

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
TAXONOMY_PATH = resolve_config_path("outline_schema_taxonomy")
HINTS_PATH = resolve_config_path("outline_schema_hints")


def _read_outline_schema_json(path: Path) -> dict[str, Any]:
    payload = load_json_config(path)
    return payload if isinstance(payload, dict) else {}


def _load_list(conf: dict[str, Any], key: str, fallback: list[str] | None = None) -> list[str]:
    raw = conf.get(key, fallback or [])
    if not isinstance(raw, list):
        return list(fallback or [])
    return [str(item).strip() for item in raw if str(item).strip()]


def _load_set(conf: dict[str, Any], key: str, fallback: list[str] | None = None) -> set[str]:
    return set(_load_list(conf, key, fallback=fallback))


def _load_hint_pairs(conf: dict[str, Any], key: str) -> list[tuple[str, tuple[str, ...]]]:
    result: list[tuple[str, tuple[str, ...]]] = []
    raw = conf.get(key, [])
    if not isinstance(raw, list):
        return result
    for item in raw:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip()
        hints_raw = item.get("hints", [])
        if not label or not isinstance(hints_raw, list):
            continue
        hints = tuple(str(value).strip() for value in hints_raw if str(value).strip())
        if hints:
            result.append((label, hints))
    return result


def _load_hint_map(conf: dict[str, Any], key: str) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    raw = conf.get(key, {})
    if not isinstance(raw, dict):
        return result
    for label, hints_raw in raw.items():
        label_text = str(label).strip()
        if not label_text or not isinstance(hints_raw, list):
            continue
        hints = tuple(str(value).strip() for value in hints_raw if str(value).strip())
        if hints:
            result[label_text] = hints
    return result


def _load_rule_list(conf: dict[str, Any], key: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    raw = conf.get(key, [])
    if not isinstance(raw, list):
        return result
    for item in raw:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip()
        hints_raw = item.get("hints", [])
        pacing_raw = item.get("pacing", [])
        rule: dict[str, Any] = {}
        if label:
            rule["label"] = label
        if isinstance(hints_raw, list):
            rule["hints"] = [str(value).strip() for value in hints_raw if str(value).strip()]
        if isinstance(pacing_raw, list):
            rule["pacing"] = [str(value).strip() for value in pacing_raw if str(value).strip()]
        if rule:
            result.append(rule)
    return result


def _load_nested_rule_map(conf: dict[str, Any], key: str) -> dict[str, dict[str, list[str]]]:
    result: dict[str, dict[str, list[str]]] = {}
    raw = conf.get(key, {})
    if not isinstance(raw, dict):
        return result
    for label, item in raw.items():
        label_text = str(label).strip()
        if not label_text or not isinstance(item, dict):
            continue
        hints_raw = item.get("hints", [])
        pacing_raw = item.get("pacing", [])
        result[label_text] = {
            "hints": [str(value).strip() for value in hints_raw if str(value).strip()] if isinstance(hints_raw, list) else [],
            "pacing": [str(value).strip() for value in pacing_raw if str(value).strip()] if isinstance(pacing_raw, list) else [],
        }
    return result


_TAXONOMY_CONF = _read_outline_schema_json(TAXONOMY_PATH)
_HINTS_CONF = _read_outline_schema_json(HINTS_PATH)

ROLE_TYPE_ENUM = _load_set(
    _TAXONOMY_CONF,
    "role_types",
    fallback=["protagonist", "antagonist", "male_lead", "female_lead", "ally", "guardian", "catalyst", "victim", "authority", "parent"],
)
CHAPTER_FUNCTION_ENUM = _load_list(_TAXONOMY_CONF, "chapter_functions")
CONFLICT_TYPE_ENUM = _load_list(_TAXONOMY_CONF, "conflict_types")
PACING_ENUM = _load_list(_TAXONOMY_CONF, "pacing", fallback=["慢", "中慢", "中速", "中快", "快", "爆发"])
HOOK_TYPE_ENUM = _load_list(_TAXONOMY_CONF, "hook_types")
SCENE_TAG_ENUM = _load_list(_TAXONOMY_CONF, "scene_tags")
EVIDENCE_TAG_ENUM = _load_list(_TAXONOMY_CONF, "evidence_tags")

CHAPTER_FUNCTION_HINTS = _load_hint_pairs(_HINTS_CONF, "chapter_function_hints")
CONFLICT_HINTS = _load_hint_map(_HINTS_CONF, "conflict_hints")
SCENE_HINTS = _load_hint_map(_HINTS_CONF, "scene_hints")
EVIDENCE_HINTS = _load_hint_map(_HINTS_CONF, "evidence_hints")
HOOK_TYPE_HINTS = _load_hint_pairs(_HINTS_CONF, "hook_type_hints")
HOOK_TYPE_PACING_RULES = _load_rule_list(_HINTS_CONF, "hook_type_pacing_rules")
HOOK_STRENGTH_RULES = _load_nested_rule_map(_HINTS_CONF, "hook_strength_rules")
GENRE_TAG_HINTS = _load_hint_map(_HINTS_CONF, "genre_tag_hints")
STYLE_TAG_HINTS = _load_hint_map(_HINTS_CONF, "style_tag_hints")
