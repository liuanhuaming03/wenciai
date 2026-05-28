"""Full generation trace persistence for the third-stage novel writer."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from generators.core.json_utils import copy_jsonable


def safe_base_name(value: str, fallback: str = "novel") -> str:
    base = re.sub(r'[\\/:" *?<>|]', "_", str(value or "")).strip("_")
    return base or fallback


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _jsonable(value: Any) -> Any:
    try:
        return copy_jsonable(value)
    except Exception:
        return str(value)


def _char_count(value: object) -> int:
    return len("".join(str(value or "").split()))


class GenerationTraceRecorder:
    """Incrementally writes a replayable JSON trace for one generation run."""

    def __init__(
        self,
        *,
        title: str,
        model: str,
        base_name: str,
        ts: str,
        out_dir: Path,
        config_path: str,
        input_payload: dict | None = None,
    ) -> None:
        self.created_monotonic = time.perf_counter()
        self.stage_seq = 0
        self.trace_dir = Path(out_dir) / "traces"
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.trace_dir / f"{safe_base_name(base_name)}_{ts}_generation_trace.json"
        self.payload: dict[str, Any] = {
            "trace_version": 1,
            "run": {
                "title": title,
                "model": model,
                "base_name": base_name,
                "timestamp": ts,
                "status": "running",
                "started_at": _now_iso(),
                "config_path": str(config_path or ""),
                "trace_path": str(self.path),
                "input": _jsonable(input_payload or {}),
            },
            "stages": [],
            "chapters": [],
        }
        self.save()

    def save(self) -> str:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        return str(self.path)

    def update_run(self, **fields: Any) -> None:
        self.payload.setdefault("run", {}).update(_jsonable(fields))
        self.save()

    def ensure_chapter(self, chapter_no: int) -> dict:
        chapter_no = int(chapter_no or 0)
        chapters = self.payload.setdefault("chapters", [])
        for item in chapters:
            if int(item.get("chapter", 0) or 0) == chapter_no:
                return item
        item = {
            "chapter": chapter_no,
            "status": "pending",
            "stage_ids": [],
        }
        chapters.append(item)
        chapters.sort(key=lambda row: int(row.get("chapter", 0) or 0))
        return item

    def update_chapter(self, chapter_no: int, **fields: Any) -> None:
        chapter = self.ensure_chapter(chapter_no)
        chapter.update(_jsonable(fields))
        self.save()

    def add_stage(
        self,
        name: str,
        *,
        label: str = "",
        chapter: int | None = None,
        status: str = "completed",
        inputs: Any = None,
        outputs: Any = None,
        metadata: dict | None = None,
        error: str = "",
        started_at: float | None = None,
        duration_ms: int | None = None,
    ) -> dict:
        self.stage_seq += 1
        now = time.perf_counter()
        if duration_ms is None and started_at is not None:
            duration_ms = int(max(0, now - started_at) * 1000)
        stage_id = f"s{self.stage_seq:04d}"
        stage: dict[str, Any] = {
            "id": stage_id,
            "stage": name,
            "label": label or name,
            "status": status,
            "chapter": int(chapter) if chapter is not None else None,
            "created_at": _now_iso(),
            "elapsed_ms": int(max(0, now - self.created_monotonic) * 1000),
            "duration_ms": duration_ms,
        }
        if inputs is not None:
            stage["input"] = _jsonable(inputs)
            if isinstance(inputs, str):
                stage["input_chars"] = _char_count(inputs)
        if outputs is not None:
            stage["output"] = _jsonable(outputs)
            if isinstance(outputs, str):
                stage["output_chars"] = _char_count(outputs)
        if metadata:
            stage["metadata"] = _jsonable(metadata)
        if error:
            stage["error"] = str(error)

        self.payload.setdefault("stages", []).append(stage)
        if chapter is not None:
            chapter_payload = self.ensure_chapter(int(chapter))
            chapter_payload.setdefault("stage_ids", []).append(stage_id)
        self.save()
        return stage

    def finalize(self, *, status: str = "completed", **fields: Any) -> str:
        run = self.payload.setdefault("run", {})
        run["status"] = status
        run["finished_at"] = _now_iso()
        run.update(_jsonable(fields))
        return self.save()


__all__ = ["GenerationTraceRecorder", "safe_base_name"]
