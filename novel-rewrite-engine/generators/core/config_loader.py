from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_json_config(path: Path) -> dict:
    """Load a JSON config file and return an empty dict on recoverable errors."""
    path = Path(path)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"【警告】{path.name} 加载失败: {exc}")
    else:
        print(f"【警告】文件未找到: {path}")
    return {}


def get_nested(conf: dict, key: str, default: Any = None) -> Any:
    """Read dotted keys from nested dictionaries."""
    cur: Any = conf
    for part in key.split("."):
        if not isinstance(cur, dict):
            return default
        cur = cur.get(part)
        if cur is None:
            return default
    return cur


def prompt_block(conf: dict, key: str, default: str = "") -> str:
    value = get_nested(conf, f"prompt_blocks.{key}", default)
    return str(value or default).strip()


def project_path_from_config(conf: dict, project_root: Path, key: str, default: str) -> Path:
    raw = str(get_nested(conf, f"paths.{key}", default) or default).strip()
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (Path(project_root) / path).resolve()

