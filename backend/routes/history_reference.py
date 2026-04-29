from __future__ import annotations

from pathlib import Path

from flask import jsonify, request

from services.history.history_reference import (
    get_available_dates,
    get_books_for_date,
    get_reference_detail,
)


def init_history_reference_routes(app, runs_dir: Path | str) -> None:
    runs_path = Path(runs_dir)

    def bad_request(message: str):
        return jsonify({"error": message}), 400

    @app.route("/api/history_reference/dates", methods=["GET"])
    def history_reference_dates():
        max_days = request.args.get("max_days", default=7, type=int)
        items = get_available_dates(runs_path, max_days=max_days)
        return jsonify({"dates": items})

    @app.route("/api/history_reference/books", methods=["GET"])
    def history_reference_books():
        date_text = (request.args.get("date") or "").strip()
        if not date_text:
            return bad_request("请提供日期")
        try:
            books = get_books_for_date(runs_path, date_text)
        except Exception as e:
            return jsonify({"error": f"读取历史爆款书单失败: {str(e)}"}), 500
        return jsonify({"date": date_text, "books": books})

    @app.route("/api/history_reference/detail", methods=["GET"])
    def history_reference_detail():
        date_text = (request.args.get("date") or "").strip()
        book_id = (request.args.get("book_id") or "").strip()
        if not date_text or not book_id:
            return bad_request("请提供日期和书籍ID")
        try:
            detail = get_reference_detail(runs_path, date_text, book_id)
        except FileNotFoundError as e:
            return jsonify({"error": str(e)}), 404
        except Exception as e:
            return jsonify({"error": f"读取历史爆款详情失败: {str(e)}"}), 500
        return jsonify(detail)
