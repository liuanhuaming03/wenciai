#!/usr/bin/env python3
"""Backend bridge entrypoint for the rewrite engine.

Reads a JSON payload from stdin, runs the rewrite engine, and writes
progress/result events to stdout as newline-delimited JSON.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generators.core.text_utils import count_chars
from generators.generation_pipeline import generate_novel, regenerate_chapter
from generators.planning.source_progress import read_source_text_file


def emit(event_type: str, payload: dict) -> None:
    data = {"type": event_type, "payload": payload}
    sys.stdout.write(json.dumps(data, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        emit("error", {"message": "缺少输入参数"})
        return 1

    try:
        payload = json.loads(raw)
    except Exception as e:
        emit("error", {"message": f"输入 JSON 解析失败: {e}"})
        return 1

    outline = str(payload.get("outline") or "").strip()
    title = str(payload.get("title") or "").strip() or "改编新小说"
    model = str(payload.get("model") or "volc").strip() or "volc"
    enable_polish = bool(payload.get("enable_polish", True))
    extra_requirement = str(payload.get("extra_requirement") or "").strip()
    humanized = bool(payload.get("humanized", False))
    save_blueprint = bool(payload.get("save_blueprint", True))
    intro_text = str(payload.get("intro_text") or "").strip()
    source_text = str(payload.get("source_text") or "").strip()
    source_file = str(payload.get("source_file") or "").strip()
    max_chapters_raw = payload.get("max_chapters")
    mode = str(payload.get("mode") or "generate_novel").strip() or "generate_novel"

    if not outline:
        emit("error", {"message": "缺少 outline"})
        return 1

    if not source_text and source_file:
        try:
            source_text = read_source_text_file(source_file)
        except Exception as e:
            emit("error", {"message": f"原文文件读取失败: {e}"})
            return 1

    max_chapters = None
    if max_chapters_raw not in (None, "", 0, "0"):
        try:
            max_chapters = max(1, int(max_chapters_raw))
        except Exception:
            emit("error", {"message": f"max_chapters 不是有效整数: {max_chapters_raw}"})
            return 1

    def on_progress(event: dict) -> None:
        emit("progress", event or {})

    try:
        if mode == "regenerate_chapter":
            result = regenerate_chapter(
                outline=outline,
                title=title,
                model=model,
                blueprint=payload.get("blueprint") or {},
                plan=payload.get("plan") or [],
                chapter_no=int(payload.get("chapter_no") or 0),
                previous_summary=payload.get("previous_summary") or {},
                existing_chapters=payload.get("existing_chapters") or [],
                enable_polish=enable_polish,
                extra_requirement=extra_requirement,
                humanized=humanized,
                progress_callback=on_progress,
            )
            emit("result", result)
            return 0

        output_path = generate_novel(
            outline=outline,
            title=title,
            model=model,
            input_filename=title,
            enable_polish=enable_polish,
            extra_requirement=extra_requirement,
            humanized=humanized,
            save_blueprint=save_blueprint,
            intro_text=intro_text,
            source_text=source_text,
            max_chapters=max_chapters,
            progress_callback=on_progress,
        )
        output_file = Path(output_path)
        novel_text = output_file.read_text(encoding="utf-8") if output_file.exists() else ""
        emit(
            "result",
            {
                "output_path": str(output_file),
                "novel_text": novel_text,
                "word_count": int(count_chars(novel_text) if novel_text else 0),
            },
        )
        return 0
    except Exception as e:
        emit("error", {"message": str(e)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
