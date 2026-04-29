"""Input reading helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable


def read_file(path: str) -> tuple[str, str]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        try:
            from docx import Document

            doc = Document(path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip()), path
        except ImportError as exc:
            raise RuntimeError("pip install python-docx") from exc
    return Path(path).read_text(encoding="utf-8", errors="ignore"), path


def browse_outlines(
    override: Path | None = None,
    *,
    input_dir: Path,
    get_config: Callable[[str, object], object] | None = None,
) -> str | None:
    config_value = None
    if get_config is not None:
        config_value = get_config("outlines_dir", None)
    target = override or (Path(str(config_value)).expanduser() if config_value else input_dir)
    if not target.exists():
        print(f"【错误】梗概目录不存在: {target}")
        return None
    files = sorted(
        [f for f in target.rglob("*") if f.is_file() and not f.name.startswith(".")],
        key=lambda f: (f.parent, f.name),
    )
    if not files:
        print(f"【错误】目录中没有文件: {target}")
        return None
    print(f"\n{'='*50}\n梗概目录：{target}\n{'='*50}")
    for i, file_path in enumerate(files, 1):
        size = file_path.stat().st_size
        label = f"{size//1024:.1f}KB" if size >= 1024 else f"{size}B"
        print(f"  {i}. {file_path.relative_to(target)}  ({label})")
    print("=" * 50)
    while True:
        try:
            idx = int(input("请输入序号: ").strip()) - 1
            if 0 <= idx < len(files):
                return str(files[idx])
            print("序号超出范围")
        except ValueError:
            print("请输入数字")


def get_input(
    source: str,
    outline_dir: Path | None = None,
    *,
    default_model: str,
    model_display_labels: dict[str, str] | None = None,
    input_dir: Path,
    get_config: Callable[[str, object], object] | None = None,
) -> tuple[str, str | None, str | None]:
    labels = model_display_labels or {}
    if source and os.path.isfile(source):
        content, filepath = read_file(source)
        return content, filepath, None
    if source:
        print(f"【警告】文件未找到: {source}")
    model = default_model
    print(f"\n【模型】固定使用：{labels.get(model, model)}")
    print(f"\n{'='*40}\n梗概输入方式\n{'='*40}")
    print("  1. 从梗概目录加载\n  2. 粘贴梗概")
    print("=" * 40)
    while True:
        choice = input("请选择(1/2): ").strip()
        if choice == "1":
            path = browse_outlines(
                outline_dir,
                input_dir=input_dir,
                get_config=get_config,
            )
            if path:
                content, filepath = read_file(path)
                return content, filepath, model
        elif choice == "2":
            print("\n请粘贴梗概（Ctrl+D结束）:\n")
            lines = []
            try:
                while True:
                    lines.append(input())
            except EOFError:
                pass
            return "\n".join(lines), None, model
        else:
            print("请输入1或2")


__all__ = ["browse_outlines", "get_input", "read_file"]
