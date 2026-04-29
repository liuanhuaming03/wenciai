"""Text quality check interfaces."""

from __future__ import annotations

from generators.novel_generator_v18 import (
    _collect_text_quality_issues as collect_text_quality_issues,
    _fix_language_precision_issues as fix_language_precision_issues,
    _has_low_signal_block as has_low_signal_block,
    _has_text_quality_issues as has_text_quality_issues,
)

__all__ = [
    "collect_text_quality_issues",
    "fix_language_precision_issues",
    "has_low_signal_block",
    "has_text_quality_issues",
]

