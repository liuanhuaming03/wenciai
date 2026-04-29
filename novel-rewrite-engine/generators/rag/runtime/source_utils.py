"""Source-name utility interfaces."""

from __future__ import annotations

from generators.novel_generator_v18 import (
    _build_source_limits as build_source_limits,
    _build_source_prior_map as build_source_prior_map,
    _expand_source_names as expand_source_names,
    _normalize_source_name as normalize_source_name,
    _source_aliases as source_aliases,
    _source_names as source_names,
)

__all__ = [
    "build_source_limits",
    "build_source_prior_map",
    "expand_source_names",
    "normalize_source_name",
    "source_aliases",
    "source_names",
]

