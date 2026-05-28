"""Read-only RAG export browser service."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path


class RagLibraryService:
    def __init__(self, export_dir: Path):
        self.export_dir = Path(export_dir)
        self._cache: dict[str, dict] = {}
        self._cache_lock = threading.Lock()

    def _export_path(self, name: str) -> Path:
        return self.export_dir / name

    def _read_json(self, name: str):
        path = self._export_path(name)
        if not path.exists():
            raise FileNotFoundError(str(path))
        stat = path.stat()
        cache_key = str(path.resolve())
        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and cached.get("mtime") == stat.st_mtime and cached.get("size") == stat.st_size:
                return cached["data"]
            data = json.loads(path.read_text(encoding="utf-8"))
            self._cache[cache_key] = {"mtime": stat.st_mtime, "size": stat.st_size, "data": data}
            return data

    @staticmethod
    def _safe_text(value, max_chars: int = 0) -> str:
        if value is None:
            text = ""
        elif isinstance(value, str):
            text = value
        else:
            text = str(value)
        return text[:max_chars] if max_chars and len(text) > max_chars else text

    @staticmethod
    def _record_meta(record: dict) -> dict:
        return record.get("metadata") if isinstance(record.get("metadata"), dict) else {}

    def _book_id(self, record: dict) -> str:
        meta = self._record_meta(record)
        return self._safe_text(meta.get("book_id") or meta.get("source") or meta.get("title") or "unknown")

    def _chapter_no(self, record: dict):
        meta = self._record_meta(record)
        value = meta.get("chapter_no")
        try:
            return int(value)
        except (TypeError, ValueError):
            return value if value not in (None, "") else "未分章"

    def _inc(self, counter: dict, key):
        key = self._safe_text(key or "空")
        counter[key] = counter.get(key, 0) + 1

    @staticmethod
    def _top_items(counter: dict, limit: int = 80) -> list[dict]:
        return [{"label": k, "count": v} for k, v in sorted(counter.items(), key=lambda item: item[1], reverse=True)[:limit]]

    def _distribution(self, records: list[dict], meta_key: str, limit: int = 80) -> list[dict]:
        counter = {}
        for record in records:
            self._inc(counter, self._record_meta(record).get(meta_key))
        return self._top_items(counter, limit)

    def _chunk_order_number(self, value) -> int:
        text = self._safe_text(value)
        if not text:
            return 999999
        for pattern in (r"_l1_(\d+)", r"_s(\d+)", r"_ch\d+_(\d+)", r"(\d+)$"):
            match = re.search(pattern, text)
            if match:
                try:
                    return int(match.group(1))
                except ValueError:
                    continue
        return 999999

    def _record_order_key(self, record: dict):
        meta = self._record_meta(record)
        record_type = self._safe_text(meta.get("record_type"))
        record_rank = {
            "outline_book": 0,
            "character_profile": 1,
            "chapter_card": 2,
            "body_chunk": 0,
            "style_snippet": 1,
        }.get(record_type, 9)
        chunk_id = meta.get("chunk_id") or record.get("id")
        parent_id = meta.get("parent_chunk_id") or chunk_id
        section_index = meta.get("section_index")
        try:
            section_order = int(section_index)
        except (TypeError, ValueError):
            section_order = 999999
        try:
            export_index = int(record.get("index"))
        except (TypeError, ValueError):
            export_index = 999999
        return (
            self._chunk_order_number(parent_id),
            record_rank,
            self._chunk_order_number(chunk_id),
            section_order,
            export_index,
        )

    def normalize_record(self, record: dict, *, include_full_text: bool = True) -> dict:
        meta = self._record_meta(record)
        document = self._safe_text(record.get("document") or record.get("preview") or "")
        return {
            "id": record.get("id"),
            "index": record.get("index"),
            "book_id": self._book_id(record),
            "chapter_no": self._chapter_no(record),
            "title": self._safe_text(meta.get("title")),
            "source": self._safe_text(meta.get("source")),
            "preview": self._safe_text(record.get("preview") or document, 360),
            "document": document if include_full_text else self._safe_text(document, 800),
            "retrieval_text": self._safe_text(meta.get("retrieval_text") or ""),
            "search_text": self._safe_text(meta.get("_search_text") or ""),
            "metadata": meta,
        }

    def load(self) -> dict:
        chunks = self._read_json("chunks_export.json")
        outlines = self._read_json("outlines_export.json")
        try:
            manifest = self._read_json("rag_workspace_manifest.json")
        except FileNotFoundError:
            manifest = {}
        return {
            "manifest": manifest,
            "chunks": chunks,
            "outlines": outlines,
            "chunk_records": chunks.get("records") or [],
            "outline_records": outlines.get("records") or [],
        }

    def _book_matches(self, record: dict, book_id: str) -> bool:
        return self._book_id(record) == book_id

    def aggregate_books(self, chunk_records: list[dict], outline_records: list[dict]) -> list[dict]:
        books = {}

        def ensure(record: dict) -> dict:
            meta = self._record_meta(record)
            bid = self._book_id(record)
            item = books.setdefault(bid, {
                "book_id": bid,
                "title": "",
                "source": "",
                "chunk_records": 0,
                "outline_records": 0,
                "body_chunks": 0,
                "style_snippets": 0,
                "chapter_cards": 0,
                "chapters": set(),
                "outline_chapters": set(),
                "snippet_routes": {},
                "stage_labels": {},
                "article_emotions": {},
                "reader_emotions": {},
                "pacings": {},
                "scene_functions": {},
                "label_sources": {},
            })
            if not item["title"] and meta.get("title"):
                item["title"] = self._safe_text(meta.get("title"))
            if not item["source"] and meta.get("source"):
                item["source"] = self._safe_text(meta.get("source"))
            return item

        for record in chunk_records:
            meta = self._record_meta(record)
            item = ensure(record)
            item["chunk_records"] += 1
            chapter_no = self._chapter_no(record)
            if chapter_no != "未分章" and chapter_no != 0:
                item["chapters"].add(chapter_no)
            if meta.get("record_type") == "body_chunk":
                item["body_chunks"] += 1
            if meta.get("record_type") == "style_snippet":
                item["style_snippets"] += 1
            self._inc(item["snippet_routes"], meta.get("snippet_route"))
            self._inc(item["stage_labels"], meta.get("stage_label"))
            for val in str(meta.get("article_emotion", "") or "").split("|"):
                self._inc(item["article_emotions"], val.strip())
            for val in str(meta.get("reader_emotion", "") or "").split("|"):
                self._inc(item["reader_emotions"], val.strip())
            self._inc(item["pacings"], meta.get("pacing"))
            self._inc(item["scene_functions"], meta.get("scene_function_tag"))
            self._inc(item["label_sources"], meta.get("label_source"))

        for record in outline_records:
            meta = self._record_meta(record)
            item = ensure(record)
            item["outline_records"] += 1
            chapter_no = self._chapter_no(record)
            if chapter_no != "未分章":
                item["outline_chapters"].add(chapter_no)
            if meta.get("record_type") == "chapter_card":
                item["chapter_cards"] += 1

        out = []
        for item in books.values():
            chapters = sorted(item["chapters"], key=lambda x: (isinstance(x, str), x))
            outline_chapters = sorted(item["outline_chapters"], key=lambda x: (isinstance(x, str), x))
            out.append({
                **{k: v for k, v in item.items() if k not in {"chapters", "outline_chapters", "snippet_routes", "stage_labels", "article_emotions", "reader_emotions", "pacings", "scene_functions", "label_sources"}},
                "chapters": chapters,
                "outline_chapters": outline_chapters,
                "chapter_count": len(chapters),
                "outline_chapter_count": len(outline_chapters),
                "snippet_routes": self._top_items(item["snippet_routes"], 20),
                "stage_labels": self._top_items(item["stage_labels"], 20),
                "article_emotions": self._top_items(item["article_emotions"], 20),
                "reader_emotions": self._top_items(item["reader_emotions"], 20),
                "pacings": self._top_items(item["pacings"], 20),
                "scene_functions": self._top_items(item["scene_functions"], 20),
                "label_sources": self._top_items(item["label_sources"], 20),
            })
        return sorted(out, key=lambda x: (x["source"] or x["title"] or x["book_id"]))

    def chapter_group(self, records: list[dict]) -> list[dict]:
        groups = {}
        for record in sorted(records, key=self._record_order_key):
            chapter_no = self._chapter_no(record)
            group = groups.setdefault(chapter_no, {"chapter_no": chapter_no, "records": [], "stats": {}})
            group["records"].append(self.normalize_record(record))
        out = []
        for chapter_no, group in groups.items():
            raw = [r for r in records if self._chapter_no(r) == chapter_no]
            group["stats"] = {
                "record_type": self._distribution(raw, "record_type", 20),
                "snippet_route": self._distribution(raw, "snippet_route", 20),
                "stage_label": self._distribution(raw, "stage_label", 20),
                "article_emotion": self._distribution(raw, "article_emotion", 20),
                "reader_emotion": self._distribution(raw, "reader_emotion", 20),
                "pacing": self._distribution(raw, "pacing", 20),
                "scene_function": self._distribution(raw, "scene_function_tag", 20),
            }
            out.append(group)
        return sorted(out, key=lambda x: (isinstance(x["chapter_no"], str), x["chapter_no"]))

    def book_diagnostics(self, chunk_records: list[dict], outline_records: list[dict]) -> dict:
        chunk_chapters = {self._chapter_no(r) for r in chunk_records if self._chapter_no(r) not in ("未分章", 0)}
        outline_chapters = {
            self._chapter_no(r)
            for r in outline_records
            if self._record_meta(r).get("record_type") == "chapter_card" and self._chapter_no(r) != "未分章"
        }
        by_chapter = {}
        empty_scene = 0
        for record in chunk_records:
            meta = self._record_meta(record)
            chapter_no = self._chapter_no(record)
            bucket = by_chapter.setdefault(chapter_no, {"chapter_no": chapter_no, "action": 0, "hook": 0, "emotion": 0, "dialogue": 0, "conflict": 0, "progression": 0, "records": 0})
            bucket["records"] += 1
            route = meta.get("snippet_route") or ""
            if route in bucket:
                bucket[route] += 1
            if not meta.get("scene_function_tag"):
                empty_scene += 1
        low_signal = [
            item for item in by_chapter.values()
            if item["records"] and (item["action"] < 1 or item["hook"] < 1 or item["emotion"] < 1)
        ]
        return {
            "missing_outline_chapters": sorted(chunk_chapters - outline_chapters, key=lambda x: (isinstance(x, str), x)),
            "outline_without_chunks": sorted(outline_chapters - chunk_chapters, key=lambda x: (isinstance(x, str), x)),
            "empty_scene_function_records": empty_scene,
            "low_signal_chapters": sorted(low_signal, key=lambda x: (isinstance(x["chapter_no"], str), x["chapter_no"])),
        }

    def manifest_payload(self) -> dict:
        lib = self.load()
        chunk_records = lib["chunk_records"]
        outline_records = lib["outline_records"]
        books = self.aggregate_books(chunk_records, outline_records)
        return {
            "manifest": lib["manifest"],
            "exports": {
                "chunks": {
                    "collection": lib["chunks"].get("collection"),
                    "count": lib["chunks"].get("count") or len(chunk_records),
                    "schema_version": lib["chunks"].get("schema_version"),
                },
                "outlines": {
                    "collection": lib["outlines"].get("collection"),
                    "count": lib["outlines"].get("count") or len(outline_records),
                    "schema_version": lib["outlines"].get("schema_version"),
                },
            },
            "summary": {
                "book_count": len(books),
                "chunk_records": len(chunk_records),
                "outline_records": len(outline_records),
                "record_type": self._distribution(chunk_records + outline_records, "record_type"),
                "snippet_route": self._distribution(chunk_records, "snippet_route"),
                "stage_label": self._distribution(chunk_records, "stage_label"),
                "article_emotion": self._distribution(chunk_records, "article_emotion"),
                "reader_emotion": self._distribution(chunk_records, "reader_emotion"),
                "pacing": self._distribution(chunk_records, "pacing"),
                "scene_function": self._distribution(chunk_records, "scene_function_tag"),
                "label_source": self._distribution(chunk_records, "label_source"),
            },
        }

    def books_payload(self, q: str = "") -> dict:
        lib = self.load()
        books = self.aggregate_books(lib["chunk_records"], lib["outline_records"])
        needle = (q or "").strip().lower()
        if needle:
            books = [
                item for item in books
                if needle in (item.get("book_id") or "").lower()
                or needle in (item.get("title") or "").lower()
                or needle in (item.get("source") or "").lower()
            ]
        return {"books": books}

    def book_payload(self, book_id: str) -> dict:
        lib = self.load()
        chunks = [record for record in lib["chunk_records"] if self._book_matches(record, book_id)]
        outlines = [record for record in lib["outline_records"] if self._book_matches(record, book_id)]
        if not chunks and not outlines:
            raise FileNotFoundError(book_id)
        books = [item for item in self.aggregate_books(chunks, outlines) if item["book_id"] == book_id]
        outline_by_type = {}
        for record in outlines:
            outline_by_type.setdefault(self._record_meta(record).get("record_type") or "unknown", []).append(self.normalize_record(record))
        return {
            "book": books[0] if books else {"book_id": book_id},
            "chapters": self.chapter_group(chunks),
            "outline_records": outline_by_type,
            "diagnostics": self.book_diagnostics(chunks, outlines),
        }

    def search_payload(self, params: dict) -> dict:
        lib = self.load()
        records = list(lib["chunk_records"]) + list(lib["outline_records"])
        q = (params.get("q") or "").strip().lower()
        book_id = (params.get("book_id") or "").strip()
        chapter_no = (params.get("chapter_no") or "").strip()
        filters = {
            "record_type": (params.get("record_type") or "").strip(),
            "snippet_route": (params.get("snippet_route") or "").strip(),
            "scene_function_tag": (params.get("scene_function_tag") or "").strip(),
            "stage_label": (params.get("stage_label") or "").strip(),
            "article_emotion": (params.get("article_emotion") or "").strip(),
            "reader_emotion": (params.get("reader_emotion") or "").strip(),
            "pacing": (params.get("pacing") or "").strip(),
            "label_source": (params.get("label_source") or "").strip(),
        }
        limit = max(1, min(int(params.get("limit") or 80), 300))
        offset = max(0, int(params.get("offset") or 0))
        matched = []
        for record in records:
            meta = self._record_meta(record)
            if book_id and self._book_id(record) != book_id:
                continue
            if chapter_no and str(self._chapter_no(record)) != chapter_no:
                continue
            if any(value and self._safe_text(meta.get(key)) != value for key, value in filters.items()):
                continue
            haystack = "\n".join([
                self._safe_text(record.get("document")),
                self._safe_text(record.get("preview")),
                self._safe_text(meta.get("retrieval_text")),
                self._safe_text(meta.get("_search_text")),
                self._safe_text(meta.get("plot_summary")),
                self._safe_text(meta.get("title")),
                self._safe_text(meta.get("source")),
                self._safe_text(meta.get("book_id")),
            ]).lower()
            if q and q not in haystack:
                continue
            matched.append(record)
        page = matched[offset:offset + limit]
        return {
            "total": len(matched),
            "offset": offset,
            "limit": limit,
            "records": [self.normalize_record(record, include_full_text=False) for record in page],
        }
