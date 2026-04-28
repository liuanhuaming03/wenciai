"""
最外层部署入口（宝塔/Gunicorn）

启动示例（在项目根目录执行）：
    gunicorn -c gunicorn_conf.py wsgi:app
"""

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BASE_DIR / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import app  # noqa: E402
