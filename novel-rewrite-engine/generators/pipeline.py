"""Public pipeline entry points.

The current stable implementation still lives in `novel_generator_v18.py`.
This module gives the project a clean import surface while preserving the
existing command and runtime behavior.
"""

from __future__ import annotations

from generators.novel_generator_v18 import generate_novel

__all__ = ["generate_novel"]

