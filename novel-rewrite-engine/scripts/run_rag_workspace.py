#!/usr/bin/env python3
"""Stable RAG workspace command wrapper."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generators.rag.run_rag_workspace import main


if __name__ == "__main__":
    raise SystemExit(main())
