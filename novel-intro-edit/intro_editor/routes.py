"""Flask routes for Step 4 intro editing."""

from flask import jsonify, request

from . import editor as intro_editor


def _extract_metadata(data: dict) -> dict:
    metadata = {}
    if data.get("genre"):
        metadata["type"] = data.get("genre")
    if data.get("style"):
        metadata["style"] = data.get("style")
    return metadata


def init_intro_edit_routes(
    app,
    *,
    get_current_user_payload,
    get_step4_draft_service,
    bad_request,
):
    """Register Step 4 intro edit APIs on the Flask app."""

    @app.route("/api/workflow/step4/save", methods=["POST"])
    def workflow_step4_save():
        data = request.get_json()
        if not data:
            return bad_request("请提供第四阶段保存数据")
        user = get_current_user_payload()
        try:
            result = get_step4_draft_service().save(user["user_id"], data)
        except ValueError as e:
            return bad_request(str(e))
        return jsonify(result)

    @app.route("/api/workflow/step4/load", methods=["GET"])
    def workflow_step4_load():
        task_id = str(request.args.get("task_id") or "").strip()
        if not task_id:
            return bad_request("请提供 task_id")
        user = get_current_user_payload()
        try:
            result = get_step4_draft_service().load(user["user_id"], task_id)
        except FileNotFoundError as e:
            return jsonify({"error": str(e)}), 404
        return jsonify(result)

    @app.route("/api/workflow/step4/intro/generate_first", methods=["POST"])
    def workflow_step4_intro_generate_first():
        """Step 4.1: Generate three candidate first sentences."""
        data = request.get_json()
        if not data:
            return bad_request("请提供请求数据")
        original_text = (data.get("original_intro_text") or "").strip()
        if not original_text:
            return bad_request("请提供原始导语文本")
        try:
            candidates = intro_editor.generate_first_sentences(original_text, _extract_metadata(data))
            return jsonify({"candidates": candidates})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/workflow/step4/intro/restructure", methods=["POST"])
    def workflow_step4_intro_restructure():
        """Step 4.2: Restructure the intro around the selected first sentence."""
        data = request.get_json()
        if not data:
            return bad_request("请提供请求数据")
        original_text = (data.get("original_intro_text") or "").strip()
        first_sentence = (data.get("first_sentence") or "").strip()
        if not original_text or not first_sentence:
            return bad_request("请提供原始导语和选定的第一句话")
        try:
            result = intro_editor.restructure_intro(original_text, first_sentence, _extract_metadata(data))
            return jsonify(result)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/workflow/step4/intro/polish", methods=["POST"])
    def workflow_step4_intro_polish():
        """Step 4.3: Polish the intro sentence by sentence."""
        data = request.get_json()
        if not data:
            return bad_request("请提供请求数据")
        draft_text = (data.get("draft_text") or "").strip()
        original_text = (data.get("original_intro_text") or "").strip()
        if not draft_text:
            return bad_request("请提供待润色的导语文本")
        selected_skills = data.get("selected_skills") or None
        try:
            result = intro_editor.polish_sentences(draft_text, original_text, selected_skills)
            return jsonify(result)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/workflow/step4/intro/run_all", methods=["POST"])
    def workflow_step4_intro_run_all():
        """Run the whole Step 4 intro editing pipeline in one request."""
        data = request.get_json()
        if not data:
            return bad_request("请提供请求数据")

        original_text = (data.get("original_intro_text") or "").strip()
        if not original_text:
            return bad_request("请提供原始导语文本")

        selected_first_sentence = (data.get("selected_first_sentence") or "").strip() or None
        selected_skills = data.get("selected_skills") or None

        try:
            candidate_index_raw = data.get("candidate_index", 0)
            candidate_index = int(candidate_index_raw)
        except (TypeError, ValueError):
            return bad_request("candidate_index 必须是整数")

        try:
            result = intro_editor.run_full_intro_edit(
                original_text,
                metadata=_extract_metadata(data),
                selected_first_sentence=selected_first_sentence,
                selected_skills=selected_skills,
                candidate_index=candidate_index,
            )
            return jsonify(result)
        except Exception as e:
            return jsonify({"error": str(e)}), 500
