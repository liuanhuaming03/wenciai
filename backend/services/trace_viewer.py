"""Read-only helpers for generation trace and legacy reference files."""

from __future__ import annotations

import json
from pathlib import Path


class TraceViewerService:
    def __init__(self, generation_trace_dir: Path, reference_dir: Path):
        self.generation_trace_dir = Path(generation_trace_dir)
        self.reference_dir = Path(reference_dir)

    @staticmethod
    def _json_path(root: Path, name: str) -> Path:
        path = (root / name).resolve()
        root = root.resolve()
        if root not in path.parents or not path.exists() or path.suffix != ".json":
            raise FileNotFoundError(name)
        return path

    def list_references(self) -> list[dict]:
        files = []
        if self.reference_dir.exists():
            paths = sorted(
                self.reference_dir.glob("*_references.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for path in paths:
                stat = path.stat()
                files.append({
                    "name": path.name,
                    "path": str(path),
                    "mtime": stat.st_mtime,
                    "size": stat.st_size,
                })
        return files

    def load_reference(self, name: str) -> dict:
        path = self._json_path(self.reference_dir, name)
        return json.loads(path.read_text(encoding="utf-8"))

    def list_runs(self) -> list[dict]:
        files = []
        trace_stems = set()
        if self.generation_trace_dir.exists():
            for path in self.generation_trace_dir.glob("*_generation_trace.json"):
                stat = path.stat()
                files.append({
                    "name": path.name,
                    "kind": "generation_trace",
                    "path": str(path),
                    "mtime": stat.st_mtime,
                    "size": stat.st_size,
                })
                trace_stems.add(path.name.replace("_generation_trace.json", ""))
        if self.reference_dir.exists():
            for path in self.reference_dir.glob("*_references.json"):
                stem = path.name.replace("_references.json", "")
                if stem in trace_stems:
                    continue
                stat = path.stat()
                files.append({
                    "name": path.name,
                    "kind": "legacy_reference",
                    "path": str(path),
                    "mtime": stat.st_mtime,
                    "size": stat.st_size,
                })
        return sorted(files, key=lambda item: item["mtime"], reverse=True)

    def load_run(self, name: str) -> dict:
        if name.endswith("_generation_trace.json"):
            path = self._json_path(self.generation_trace_dir, name)
            return json.loads(path.read_text(encoding="utf-8"))
        if name.endswith("_references.json"):
            path = self._json_path(self.reference_dir, name)
            return {
                "trace_version": 0,
                "legacy_reference": True,
                "source_file": name,
                "reference": json.loads(path.read_text(encoding="utf-8")),
            }
        raise ValueError("不支持的 trace 文件名")
