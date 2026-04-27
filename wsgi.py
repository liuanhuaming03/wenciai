"""
最外层部署入口（宝塔/Gunicorn）
不会改动 novel-adaptation-workflow 内的业务代码。

启动示例（在当前最外层目录执行）：
    gunicorn -w 2 -b 0.0.0.0:5001 wsgi:app
"""

import importlib.util
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
APP_DIR = BASE_DIR / "novel-adaptation-workflow"
APP_FILE = APP_DIR / "app.py"

if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

if not APP_FILE.exists():
    raise FileNotFoundError(f"未找到 Flask 入口文件: {APP_FILE}")

spec = importlib.util.spec_from_file_location("novel_adaptation_app", APP_FILE)
if not spec or not spec.loader:
    raise ImportError(f"无法加载模块: {APP_FILE}")

module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

app = module.app
