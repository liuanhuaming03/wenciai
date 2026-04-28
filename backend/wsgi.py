"""
WSGI 入口 — 供 Gunicorn / uWSGI 使用
用法: gunicorn -c gunicorn_conf.py backend.wsgi:application
"""

import sys
from pathlib import Path

# 确保 backend/ 在 sys.path 中，以便 from services.xxx import xxx 正常工作
_backend_dir = str(Path(__file__).resolve().parent)
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from app import app as application  # noqa: E402
