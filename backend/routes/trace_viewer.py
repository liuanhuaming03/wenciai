"""Routes for local generation trace and RAG inspection pages."""

from __future__ import annotations

from pathlib import Path

from flask import jsonify, request, send_from_directory

from services.rag_library import RagLibraryService
from services.trace_viewer import TraceViewerService


def init_trace_viewer_routes(
    app,
    *,
    frontend_dir: Path,
    project_root: Path,
    trace_service: TraceViewerService,
    rag_library_service: RagLibraryService,
):
    @app.route("/rag-debug", methods=["GET"])
    def rag_debug_page():
        return send_from_directory(project_root / "frontend", "rag_debug.html")

    @app.route("/rag-library", methods=["GET"])
    def rag_library_page():
        return send_from_directory(project_root / "frontend", "rag_library.html")

    @app.route("/process-trace", methods=["GET"])
    def process_trace_page():
        return send_from_directory(project_root / "frontend", "process_trace.html")

    @app.route("/generation-trace", methods=["GET"])
    def generation_trace_page():
        return send_from_directory(frontend_dir, "generation_trace.html")

    @app.route("/api/rag_debug/references", methods=["GET"])
    def rag_debug_references():
        return jsonify({"references": trace_service.list_references()})

    @app.route("/api/rag_debug/reference", methods=["GET"])
    def rag_debug_reference():
        name = (request.args.get("name") or "").strip()
        if not name:
            return jsonify({"error": "缺少参考文件名"}), 400
        try:
            return jsonify(trace_service.load_reference(name))
        except FileNotFoundError:
            return jsonify({"error": "参考文件不存在"}), 404
        except Exception as exc:
            return jsonify({"error": f"参考文件读取失败: {exc}"}), 500

    @app.route("/api/generation_trace/runs", methods=["GET"])
    def generation_trace_runs():
        return jsonify({"runs": trace_service.list_runs()})

    @app.route("/api/generation_trace/run", methods=["GET"])
    def generation_trace_run():
        name = (request.args.get("name") or "").strip()
        if not name:
            return jsonify({"error": "缺少 trace 文件名"}), 400
        try:
            return jsonify(trace_service.load_run(name))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except FileNotFoundError:
            return jsonify({"error": "trace 文件不存在"}), 404
        except Exception as exc:
            return jsonify({"error": f"trace 文件读取失败: {exc}"}), 500

    @app.route("/api/rag_library/manifest", methods=["GET"])
    def rag_library_manifest():
        try:
            return jsonify(rag_library_service.manifest_payload())
        except FileNotFoundError as exc:
            return jsonify({"error": f"RAG 导出文件不存在: {exc}"}), 404
        except Exception as exc:
            return jsonify({"error": f"RAG 库读取失败: {exc}"}), 500

    @app.route("/api/rag_library/books", methods=["GET"])
    def rag_library_books():
        try:
            return jsonify(rag_library_service.books_payload(request.args.get("q") or ""))
        except Exception as exc:
            return jsonify({"error": f"小说列表读取失败: {exc}"}), 500

    @app.route("/api/rag_library/book", methods=["GET"])
    def rag_library_book():
        book_id = (request.args.get("book_id") or "").strip()
        if not book_id:
            return jsonify({"error": "缺少 book_id"}), 400
        try:
            return jsonify(rag_library_service.book_payload(book_id))
        except FileNotFoundError:
            return jsonify({"error": "未找到对应小说"}), 404
        except Exception as exc:
            return jsonify({"error": f"小说详情读取失败: {exc}"}), 500

    @app.route("/api/rag_library/search", methods=["GET"])
    def rag_library_search():
        try:
            return jsonify(rag_library_service.search_payload(request.args))
        except Exception as exc:
            return jsonify({"error": f"搜索失败: {exc}"}), 500
