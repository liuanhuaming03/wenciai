"""Source-name utilities."""

from __future__ import annotations

import re


def normalize_source_name(source: str) -> str:
    s = str(source or "").strip()
    if not s:
        return ""
    s = s.replace("\\", "/").split("/")[-1]
    s = re.sub(r"\.txt$", "", s, flags=re.I)
    s = re.sub(r"_拆解结果$", "", s)
    s = re.sub(r"^0*(\d+)_", lambda m: f"{int(m.group(1))}_", s)
    return s


def source_aliases(source: str) -> list:
    s = str(source or "").strip()
    if not s:
        return []
    aliases = []

    def add(val: str):
        if val and val not in aliases:
            aliases.append(val)

    add(s)
    normalized = normalize_source_name(s)
    add(normalized)
    add(f"{normalized}.txt")
    add(f"{normalized}_拆解结果")
    add(f"{normalized}_拆解结果.txt")

    match = re.match(r"^(\d+)_(.+)$", normalized)
    if match:
        number = int(match.group(1))
        suffix = match.group(2)
        for width in (2, 3):
            add(f"{number:0{width}d}_{suffix}")
            add(f"{number:0{width}d}_{suffix}.txt")
            add(f"{number:0{width}d}_{suffix}_拆解结果")
            add(f"{number:0{width}d}_{suffix}_拆解结果.txt")
    return aliases


def expand_source_names(sources: list) -> list:
    expanded = []
    for source in sources or []:
        for alias in source_aliases(source):
            if alias not in expanded:
                expanded.append(alias)
    return expanded


def source_names(source_hits: list) -> list:
    names = []
    for item in source_hits or []:
        src = item.get("source") if isinstance(item, dict) else item
        normalized = normalize_source_name(src)
        if normalized and normalized not in names:
            names.append(normalized)
    return names


def build_source_limits(source_hits: list, base_limit: int) -> dict:
    if not source_hits:
        return {}
    hits = [h for h in source_hits if isinstance(h, dict) and h.get("source")]
    if not hits:
        return {src: base_limit for src in source_names(source_hits)}
    scores = [float(h.get("score", 0.0) or 0.0) for h in hits]
    lo, hi = min(scores), max(scores)
    span = hi - lo
    limits = {}
    for rank, hit in enumerate(hits, 1):
        src = normalize_source_name(hit["source"])
        score = float(hit.get("score", 0.0) or 0.0)
        norm = 1.0 if span <= 1e-9 else (score - lo) / span
        if rank == 1 or norm >= 0.80:
            limit = max(base_limit + 2, 5)
        elif rank <= 2 or norm >= 0.55:
            limit = max(base_limit + 1, 4)
        elif norm <= 0.20:
            limit = 1
        else:
            limit = base_limit
        limits[src] = limit
    return limits


def build_source_prior_map(source_hits: list) -> dict:
    hits = [h for h in (source_hits or []) if isinstance(h, dict) and h.get("source")]
    if not hits:
        return {}
    scores = [max(float(h.get("score", 0.0) or 0.0), 0.0) for h in hits]
    lo, hi = min(scores), max(scores)
    span = hi - lo
    priors = {}
    for rank, hit in enumerate(hits, 1):
        src = normalize_source_name(hit.get("source", ""))
        score = max(float(hit.get("score", 0.0) or 0.0), 0.0)
        norm = 1.0 if span <= 1e-9 else (score - lo) / span
        priors[src] = {
            "score": score,
            "norm": norm,
            "rank": rank,
        }
    return priors


__all__ = [
    "build_source_limits",
    "build_source_prior_map",
    "expand_source_names",
    "normalize_source_name",
    "source_aliases",
    "source_names",
]
