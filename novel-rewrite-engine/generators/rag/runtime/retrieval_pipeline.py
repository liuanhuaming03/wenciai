"""Runtime retrieval interface used by the novel generator."""

from __future__ import annotations

from generators.novel_generator_v18 import get_rag_bundle, get_top_sources_from_outline

__all__ = ["get_rag_bundle", "get_top_sources_from_outline"]

