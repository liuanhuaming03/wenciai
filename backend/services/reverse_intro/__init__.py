from __future__ import annotations

import sys
from pathlib import Path


INTRO_REVERSE_BACKEND_DIR = Path(__file__).resolve().parents[3] / "intro-reverse" / "backend"
if str(INTRO_REVERSE_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(INTRO_REVERSE_BACKEND_DIR))

from service import ReverseIntroService

__all__ = ["ReverseIntroService"]
