"""Centralized config path resolution.

Runtime code should ask for a logical config key instead of spelling the
directory layout directly. New normalized paths are preferred, while old root
paths remain as fallback so local scripts do not break during migration.
"""

from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_ROOT = PROJECT_ROOT / "config"

_CONFIG_CANDIDATES: dict[str, tuple[str, ...]] = {
    "novel_config": ("generator/novel_config.json", "novel_config.json"),
    "format_control": ("generator/format_control.json", "format_control.json"),
    "model_api_keys": ("secrets/model_api_keys.json", "model_api_keys.json"),
    "system_config_template": ("secrets/system_config.template.json", "system_config.template.json"),
    "outline_schema_taxonomy": ("taxonomy/outline_schema_taxonomy.json", "outline_schema_taxonomy.json"),
    "outline_schema_hints": ("taxonomy/outline_schema_hints.json", "outline_schema_hints.json"),
    "chunk_tag_taxonomy": ("taxonomy/chunk_tag_taxonomy.md", "chunk_tag_taxonomy_v1.md"),
    "rag_chunk_build": ("rag/rag_chunk_build.json", "rag_chunk_build.json"),
    "rag_outline_build": ("rag/rag_outline_build.json", "rag_outline_build.json"),
    "semantic_chunker": ("rag/semantic_chunker.json", "semantic_chunker.json"),
    "chunk_labeler": ("rag/chunk_labeler.json", "chunk_labeler.json"),
    "chunk_label_schema": ("rag/chunk_label_schema.json", "chunk_label_schema_v2.json"),
    "chunk_label_prompt": ("rag/chunk_label_prompt.md", "chunk_label_prompt_v2.md"),
}


def config_path_candidates(key: str) -> tuple[Path, ...]:
    """Return candidate paths for a logical config key."""
    names = _CONFIG_CANDIDATES.get(key)
    if not names:
        raise KeyError(f"未知配置键：{key}")
    return tuple(CONFIG_ROOT / name for name in names)


def resolve_config_path(key: str, *, must_exist: bool = False) -> Path:
    """Return the first existing candidate path, or the preferred new path."""
    candidates = config_path_candidates(key)
    for path in candidates:
        if path.exists():
            return path
    if must_exist:
        names = " / ".join(str(path.relative_to(PROJECT_ROOT)) for path in candidates)
        raise FileNotFoundError(f"缺少配置文件：{names}")
    return candidates[0]
