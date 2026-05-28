#!/usr/bin/env python3
"""Run the local generation trace viewer without Flask's debug reloader."""

from __future__ import annotations

import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("OAUTH_ENABLED", "false")

from app import app  # noqa: E402


if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5002, use_reloader=False)
