from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app as backend_app


@pytest.fixture()
def client(tmp_path: Path):
    backend_app.app.config["TESTING"] = True
    backend_app.app.config["WORKFLOW_STATE_BACKEND"] = "file"
    backend_app.app.config["WORKFLOW_STATE_DATA_DIR"] = tmp_path / "workflow_state"
    backend_app.app.config["MOCK_USER_ID"] = "demo_user"
    backend_app.app.config["MOCK_USER_NICKNAME"] = "演示用户"
    backend_app.app.config["STEP1_SPLITTER_LOG_PATH"] = tmp_path / "logs" / "step1-splitter.log"
    return backend_app.app.test_client()


def test_me_returns_mock_user(client):
    response = client.get("/api/me")

    assert response.status_code == 200
    assert response.get_json()["user_id"] == "demo_user"
    assert response.get_json()["nickname"] == "演示用户"


def test_me_prefers_header_user_over_mock(client):
    response = client.get(
        "/api/me",
        headers={
            "X-User-Id": "board_user_1",
            "X-User-Nickname": "看板用户",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["user_id"] == "board_user_1"
    assert response.get_json()["nickname"] == "看板用户"
    assert response.get_json()["source"] == "header"


def test_me_supports_query_user_when_iframe_passes_params(client):
    response = client.get("/api/me", query_string={"user_id": "query_user_1", "nickname": "参数用户"})

    assert response.status_code == 200
    assert response.get_json()["user_id"] == "query_user_1"
    assert response.get_json()["nickname"] == "参数用户"
    assert response.get_json()["source"] == "query"


def test_workflow_task_create_appears_in_task_list(client):
    create_response = client.post(
        "/api/workflow/task/create",
        json={"entry_step": "split", "title": "新建任务测试"},
    )

    assert create_response.status_code == 200
    created = create_response.get_json()
    assert created["task_id"].startswith("task_split_")
    assert created["title"] == "新建任务测试"

    list_response = client.get("/api/tasks")
    assert list_response.status_code == 200
    items = list_response.get_json()["items"]
    assert [item["task_id"] for item in items] == [created["task_id"]]


def test_workflow_task_create_uses_nickname_default_title(client):
    create_response = client.post(
        "/api/workflow/task/create",
        json={"entry_step": "split"},
    )

    assert create_response.status_code == 200
    created = create_response.get_json()
    assert created["task_id"].startswith("task_split_demouser_")
    assert created["title"] == "演示用户 · AI拆解任务"

    list_response = client.get("/api/tasks")
    assert list_response.status_code == 200
    items = list_response.get_json()["items"]
    assert items[0]["title"] == "演示用户 · AI拆解任务"


def test_demo_text_reads_from_demo_directory(client):
    response = client.get("/api/demo_text")

    assert response.status_code == 200
    payload = response.get_json()
    assert "结婚五年" in payload["text"]
    assert "妈妈！" in payload["text"]


def test_demo_split_result_returns_prebuilt_payload(client):
    response = client.get("/api/demo_split_result")

    assert response.status_code == 200
    payload = response.get_json()
    assert "【一、世界观】" in payload["split_result"]
    assert payload["target_audience"] == "女频"
    assert payload["genre"] == "豪门恩怨"
    assert "relationship_summary" in payload["relationship_data"]


def test_infer_outline_analysis_prefers_explicit_splitter_fields():
    split_text = """
【一、世界观】
现代都市
【男/女频】：女频
【题材】：豪门恩怨

【二、核心梗】
【核心梗】：追妻火葬场、豪门误会
【核心冲突】：陆沉误会许薇背叛，在离婚后疯狂挽回
【核心冲突场景】：陆家老宅宴会厅

【三、故事背景】
现代城市 + 豪门家族权力场
""".strip()

    result = backend_app.infer_outline_analysis_from_text(split_text, parsed_outline={})

    assert result["original_audience"] == "女频"
    assert result["original_genre"] == "豪门恩怨"
    assert result["original_core_scene"] == "陆家老宅宴会厅"


def test_oauth_callback_creates_session_user(client, monkeypatch: pytest.MonkeyPatch):
    backend_app.app.config["OAUTH_TOKEN_URL"] = "https://oauth.example.com/token"
    backend_app.app.config["OAUTH_USERINFO_URL"] = "https://oauth.example.com/userinfo"
    backend_app.app.config["OAUTH_CLIENT_ID"] = "cid"
    backend_app.app.config["OAUTH_CLIENT_SECRET"] = "secret"
    backend_app.app.config["OAUTH_REDIRECT_URI"] = "http://127.0.0.1:5002/callback"

    class _MockResponse:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def fake_post(url, data=None, timeout=None):
        assert url == "https://oauth.example.com/token"
        assert data["code"] == "oauth_code_123"
        return _MockResponse({"access_token": "token_abc"})

    def fake_get(url, headers=None, timeout=None):
        assert url == "https://oauth.example.com/userinfo"
        assert headers["Authorization"] == "Bearer token_abc"
        return _MockResponse({"user_id": "oauth_user_1", "nickname": "OAuth用户"})

    monkeypatch.setattr("services.auth_bridge.requests.post", fake_post)
    monkeypatch.setattr("services.auth_bridge.requests.get", fake_get)

    callback_response = client.get("/callback", query_string={"code": "oauth_code_123"})
    assert callback_response.status_code == 302

    me_response = client.get("/api/me")
    assert me_response.status_code == 200
    assert me_response.get_json()["user_id"] == "oauth_user_1"
    assert me_response.get_json()["nickname"] == "OAuth用户"
    assert me_response.get_json()["source"] == "session"


def test_step1_save_then_load_roundtrip(client):
    payload = {
        "task_id": "task_demo_1",
        "title": "测试任务",
        "current_step": "step1_parse_done",
        "input_mode": "raw_text",
        "raw_source_text": "原文",
        "outline_source_text": "拆解稿",
        "split_result_text": "拆解结果",
        "parsed_outline_json": {"title": "结构化"},
        "relationship_data_json": {"characters": []},
        "outline_analysis_json": {"original_worldview": "现代"},
        "reference_date": "2026-04-29",
        "reference_book_id": "1001",
        "reference_title": "测试书A",
        "reference_meta_json": {"source": "history"},
    }

    save_response = client.post("/api/workflow/step1/save", json=payload)
    assert save_response.status_code == 200
    assert save_response.get_json()["task_id"] == "task_demo_1"

    load_response = client.get("/api/workflow/step1/load", query_string={"task_id": "task_demo_1"})
    assert load_response.status_code == 200
    loaded = load_response.get_json()
    assert loaded["title"] == "测试任务"
    assert loaded["raw_source_text"] == "原文"
    assert loaded["outline_analysis_json"]["original_worldview"] == "现代"
    assert loaded["reference_title"] == "测试书A"


def test_tasks_returns_saved_task_summary(client):
    response = client.post(
        "/api/workflow/step1/save",
        json={
            "task_id": "task_demo_2",
            "title": "摘要任务",
            "current_step": "step1_split_done",
            "outline_source_text": "已有拆解稿",
        },
    )
    assert response.status_code == 200

    task_response = client.get("/api/tasks")

    assert task_response.status_code == 200
    item = task_response.get_json()["items"][0]
    assert item["task_id"] == "task_demo_2"
    assert item["title"] == "摘要任务"
    assert item["current_step"] == "step1_split_done"
    assert item["last_summary"] == "已完成拆解，待解析"


def test_task_delete_removes_task_from_sidebar_list(client):
    save_response = client.post(
        "/api/workflow/step1/save",
        json={
            "task_id": "task_delete_demo",
            "title": "待删除任务",
            "current_step": "step1_split_done",
            "outline_source_text": "已有拆解稿",
        },
    )
    assert save_response.status_code == 200

    delete_response = client.post("/api/workflow/task/delete", json={"task_id": "task_delete_demo"})
    assert delete_response.status_code == 200
    assert delete_response.get_json()["success"] is True

    task_response = client.get("/api/tasks")
    assert task_response.status_code == 200
    assert task_response.get_json()["items"] == []

    load_response = client.get("/api/workflow/step1/load", query_string={"task_id": "task_delete_demo"})
    assert load_response.status_code == 404


def test_step1_load_preserves_reference_and_parse_payload(client):
    save_response = client.post(
        "/api/workflow/step1/save",
        json={
            "task_id": "task_demo_5",
            "title": "完整第一页任务",
            "current_step": "step1_parse_done",
            "reference_title": "历史爆款",
            "parsed_outline_json": {"genre": "恋爱婚姻"},
            "relationship_data_json": {"characters": [{"name": "韩桃"}]},
        },
    )
    assert save_response.status_code == 200

    load_response = client.get("/api/workflow/step1/load", query_string={"task_id": "task_demo_5"})

    assert load_response.status_code == 200
    payload = load_response.get_json()
    assert payload["reference_title"] == "历史爆款"
    assert payload["parsed_outline_json"]["genre"] == "恋爱婚姻"
    assert payload["relationship_data_json"]["characters"][0]["name"] == "韩桃"


def test_step2_save_then_load_roundtrip(client):
    payload = {
        "task_id": "task_demo_step2",
        "title": "第二阶段任务",
        "current_step": "step2_characters",
        "selected_worldview": "现代",
        "selected_genre": "豪门恩怨",
        "selected_core_scene": "总裁办公室",
        "target_audience": "女频",
        "adaptation_requirement": "切入高考热点，把喵喵语改成文具心声",
        "core_hook_requirement": "把喵喵语改成文具心声",
        "hot_topic_requirement": "切入高考热点",
        "kept_original_worldview": False,
        "kept_original_genre": True,
        "kept_original_scene": False,
        "kept_original_characters": True,
        "input_outline_text": "拆解输入文本",
        "parsed_outline_json": {"title": "原书标题"},
        "relationship_data_json": {"characters": [{"name": "韩桃"}]},
        "outline_analysis_json": {"original_worldview": "现代"},
        "matched_scenes_json": {"items": ["总裁办公室"]},
        "original_characters_text": "原始人物",
        "ai_generated_characters_text": "候选人物",
        "new_outline_draft_text": "新大纲草稿",
        "output_outline_text": "",
    }

    save_response = client.post("/api/workflow/step2/save", json=payload)
    assert save_response.status_code == 200
    assert save_response.get_json()["task_id"] == "task_demo_step2"

    load_response = client.get("/api/workflow/step2/load", query_string={"task_id": "task_demo_step2"})
    assert load_response.status_code == 200
    loaded = load_response.get_json()
    assert loaded["title"] == "第二阶段任务"
    assert loaded["selected_worldview"] == "现代"
    assert loaded["selected_genre"] == "豪门恩怨"
    assert loaded["selected_core_scene"] == "总裁办公室"
    assert loaded["target_audience"] == "女频"
    assert loaded["adaptation_requirement"] == "切入高考热点，把喵喵语改成文具心声"
    assert loaded["core_hook_requirement"] == "把喵喵语改成文具心声"
    assert loaded["hot_topic_requirement"] == "切入高考热点"
    assert loaded["ai_generated_characters_text"] == "候选人物"


def test_generate_characters_splits_adaptation_requirement_into_prompt(client, monkeypatch: pytest.MonkeyPatch):
    captured = {}

    def fake_chat(*, model, system_prompt, user_prompt, **kwargs):
        captured["model"] = model
        captured["system_prompt"] = system_prompt
        captured["user_prompt"] = user_prompt
        return "候选人物文本"

    monkeypatch.setattr(backend_app.get_extractor(), "_chat", fake_chat)

    response = client.post(
        "/api/workflow/generate_characters",
        json={
            "original_characters": "林晚，女主，律师。",
            "worldview": "现代",
            "genre": "都市情感",
            "audience": "女频",
            "core_scene": "高考考场",
            "adaptation_requirement": "切入高考热点，把喵喵语改成文具心声",
            "original_outline": "原始大纲参考",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["character_bios"] == "候选人物文本"
    assert "【核心梗改写要求】" in captured["user_prompt"]
    assert "把喵喵语改成文具心声" in captured["user_prompt"]
    assert "【热点融合要求】" in captured["user_prompt"]
    assert "切入高考热点" in captured["user_prompt"]
    assert "输出格式必须尽量对齐原始人物小传的纯文本版式" in captured["user_prompt"]
    assert "禁止输出 `#`、`*`、`-`、`**`" in captured["user_prompt"]


def test_generate_new_outline_passes_split_requirements(client, monkeypatch: pytest.MonkeyPatch):
    captured = {}

    def fake_generate_new_outline(**kwargs):
        captured.update(kwargs)
        return {
            "final_text": "新大纲",
            "storyline_summary": "一句话主线",
            "worldview": kwargs.get("selected_worldview", ""),
            "genre": kwargs.get("selected_genre", ""),
            "audience": kwargs.get("target_audience", ""),
        }

    monkeypatch.setattr(backend_app.get_extractor(), "generate_new_outline", fake_generate_new_outline)

    response = client.post(
        "/api/workflow/generate_new_outline",
        json={
            "original_outline": "原始拆解文本" * 20,
            "parsed_outline": {"title": "原书"},
            "relationship_data": {"characters": []},
            "worldview": "现代",
            "genre": "都市情感",
            "audience": "女频",
            "core_scene": "高考考场",
            "adaptation_requirement": "切入高考热点，把喵喵语改成文具心声",
            "character_bios": "新人物小传",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["final_text"] == "新大纲"
    assert captured["adaptation_requirement"] == "切入高考热点，把喵喵语改成文具心声"
    assert captured["core_hook_requirement"] == "把喵喵语改成文具心声"
    assert captured["hot_topic_requirement"] == "切入高考热点"


def test_ai_replace_character_names_route(client, monkeypatch: pytest.MonkeyPatch):
    def fake_smart_replace_character_names(**kwargs):
        assert kwargs["target_type"] == "generated"
        assert "穆长宁" in kwargs["target_text"]
        assert "林清风" in kwargs["generated_characters"]
        return {
            "replaced_text": "（林清风）\n定位：核心主角",
            "name_mappings": [
                {"old_name": "穆长宁", "new_name": "林清风", "reason": "主角功能位一致"}
            ],
            "summary": "已将旧主角名替换为当前改编后的新名字",
        }

    monkeypatch.setattr(backend_app.get_extractor(), "smart_replace_character_names", fake_smart_replace_character_names)

    response = client.post(
        "/api/workflow/ai_replace_character_names",
        json={
            "target_type": "generated",
            "target_text": "（穆长宁）\n定位：核心主角",
            "original_characters": "（穆长宁）\n定位：核心主角",
            "generated_characters": "（林清风）\n定位：核心主角",
            "worldview": "现代",
            "genre": "恋爱婚姻",
            "audience": "女频",
            "core_scene": "小区广场",
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["replaced_text"].startswith("（林清风）")
    assert payload["name_mappings"][0]["old_name"] == "穆长宁"


def test_ai_replace_character_names_route_can_return_renamed_candidate_set(client, monkeypatch: pytest.MonkeyPatch):
    def fake_smart_replace_character_names(**kwargs):
        assert kwargs["target_type"] == "generated"
        assert "沈清蘅" in kwargs["target_text"]
        return {
            "replaced_text": "（林清蘅）\n定位：核心主角\n\n（林知柔）\n定位：核心反派/对立角色",
            "name_mappings": [
                {"old_name": "沈清蘅", "new_name": "林清蘅", "reason": "现代职场女主命名更贴合身份"},
                {"old_name": "沈知柔", "new_name": "林知柔", "reason": "与主角保持姐妹姓氏对应"},
            ],
            "summary": "已根据人物关系与现代职场设定，智能替换候选人物姓名",
        }

    monkeypatch.setattr(backend_app.get_extractor(), "smart_replace_character_names", fake_smart_replace_character_names)

    response = client.post(
        "/api/workflow/ai_replace_character_names",
        json={
            "target_type": "generated",
            "target_text": "（沈清蘅）\n定位：核心主角\n\n（沈知柔）\n定位：核心反派/对立角色",
            "original_characters": "（沈清蘅）\n定位：核心主角\n\n（沈知柔）\n定位：核心反派/对立角色",
            "generated_characters": "（沈清蘅）\n定位：核心主角\n\n（沈知柔）\n定位：核心反派/对立角色",
            "worldview": "现代",
            "genre": "职场奋斗",
            "audience": "女频",
            "core_scene": "会议室",
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert "林清蘅" in payload["replaced_text"]
    assert "林知柔" in payload["replaced_text"]
    assert len(payload["name_mappings"]) == 2


def test_smart_replace_character_names_retries_when_protagonist_name_does_not_change(monkeypatch: pytest.MonkeyPatch):
    extractor = backend_app.get_extractor()
    chat_calls = []
    parsed_payloads = iter(
        [
            {
                "replaced_text": "（林清蘅）\n定位：核心主角\n\n（林知柔）\n定位：核心反派/对立角色",
                "name_mappings": [
                    {"old_name": "谢临序", "new_name": "陆承宇", "reason": "男配现代化重命名"}
                ],
                "summary": "只替换了部分角色",
            },
            {
                "replaced_text": "（苏晚蘅）\n定位：核心主角\n\n（苏知柔）\n定位：核心反派/对立角色",
                "name_mappings": [
                    {"old_name": "林清蘅", "new_name": "苏晚蘅", "reason": "主角需生成新的完整姓名"},
                    {"old_name": "林知柔", "new_name": "苏知柔", "reason": "姐妹关系保持同姓体系"},
                ],
                "summary": "已完成主角及关联角色的完整换名",
            },
        ]
    )

    def fake_chat(**kwargs):
        chat_calls.append(kwargs["user_prompt"])
        return "stubbed-json"

    def fake_extract_json(_text):
        return next(parsed_payloads)

    monkeypatch.setattr(extractor, "_chat", fake_chat)
    monkeypatch.setattr(extractor, "_extract_json", fake_extract_json)

    result = extractor.smart_replace_character_names(
        target_type="generated",
        target_text="（林清蘅）\n定位：核心主角\n\n（林知柔）\n定位：核心反派/对立角色",
        original_characters="（沈清蘅）\n定位：核心主角\n\n（沈知柔）\n定位：核心反派/对立角色",
        generated_characters="（林清蘅）\n定位：核心主角\n\n（林知柔）\n定位：核心反派/对立角色",
        worldview="现代",
        genre="职场奋斗",
        audience="女频",
        core_scene="会议室",
        model="volcengine",
    )

    assert result["replaced_text"].startswith("（苏晚蘅）")
    assert len(chat_calls) == 2
    assert "主角姓名必须完成替换" in chat_calls[0]
    assert "当前候选稿主角名“林清蘅”必须替换成新的完整姓名" in chat_calls[1]


def test_pipeline_write_start_reuses_canonical_job_id_for_task(client, monkeypatch: pytest.MonkeyPatch):
    class _DummyThread:
        def __init__(self, target=None, args=None, daemon=None):
            self.target = target
            self.args = args or ()
            self.daemon = daemon

        def start(self):
            return None

    monkeypatch.setattr(backend_app.threading, "Thread", _DummyThread)
    monkeypatch.setattr(backend_app, "persist_write_job_state", lambda _record: None)
    monkeypatch.setattr(backend_app, "persist_write_job_snapshot", lambda _record: None)
    backend_app.WRITE_JOBS.clear()

    response = client.post(
        "/api/pipeline/write/start",
        json={
            "task_id": "task_demo_step3_start",
            "title": "第三阶段启动任务",
            "enable_polish": True,
            "model": "doubao",
            "framework_text": ("这是一段足够长的最终框架文本。" * 12),
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["job_id"] == "job_task_demo_step3_start"
    assert payload["task_id"] == "task_demo_step3_start"
    assert payload["model"] == "doubao"
    assert "job_task_demo_step3_start" in backend_app.WRITE_JOBS
    assert backend_app.WRITE_JOBS["job_task_demo_step3_start"]["model"] == "doubao"


def test_pipeline_write_status_hides_intro_until_job_completed(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(backend_app, "persist_write_job_state", lambda _record: None)
    backend_app.WRITE_JOBS.clear()
    backend_app.WRITE_JOBS["job_running_intro"] = {
        "job_id": "job_running_intro",
        "status": "running",
        "title": "运行中任务",
        "current_stage": "正在生成第 3 章",
        "chapter_count": 10,
        "completed_chapters": 2,
        "chapters": [{"chapter": 1, "status": "completed"}],
        "intro_text": "不应提前暴露的导语",
    }

    response = client.get("/api/pipeline/write/status/job_running_intro")

    assert response.status_code == 200
    assert response.get_json()["intro_text"] == ""


def test_pipeline_write_status_exposes_intro_after_job_completed(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(backend_app, "persist_write_job_state", lambda _record: None)
    backend_app.WRITE_JOBS.clear()
    backend_app.WRITE_JOBS["job_completed_intro"] = {
        "job_id": "job_completed_intro",
        "status": "completed",
        "title": "已完成任务",
        "current_stage": "整本正文生成完成",
        "chapter_count": 10,
        "completed_chapters": 10,
        "chapters": [{"chapter": 1, "status": "completed"}],
        "intro_text": "完成后可以展示的导语",
    }

    response = client.get("/api/pipeline/write/status/job_completed_intro")

    assert response.status_code == 200
    assert response.get_json()["intro_text"] == "完成后可以展示的导语"


def test_regenerate_chapter_continues_remaining_chapters(client, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    class _FakeWriter:
        calls = []

        @staticmethod
        def count_chars(text):
            return len("".join(str(text or "").split()))

        @classmethod
        def regenerate_chapter(cls, **kwargs):
            chapter_no = int(kwargs["chapter_no"])
            cls.calls.append(chapter_no)
            progress_callback = kwargs.get("progress_callback")
            if progress_callback:
                progress_callback({"event": "chapter_started", "chapter": chapter_no, "plot": f"第{chapter_no}章剧情"})
            text = f"第{chapter_no}章正文" * 200
            return {
                "text": text,
                "word_count": cls.count_chars(text),
                "checkpoint_path": "",
                "summary": {"chapter": chapter_no},
                "scene_card": {},
                "reference": {},
            }

    monkeypatch.setattr(backend_app, "get_writer_module", lambda: _FakeWriter)
    monkeypatch.setattr(backend_app, "WRITE_JOB_OUTPUT_DIR", tmp_path / "write_jobs")
    monkeypatch.setattr(backend_app, "persist_write_job_snapshot", lambda _record: None)
    backend_app.WRITE_JOBS.clear()

    job = backend_app.create_write_job_record(
        "job_continue_after_regenerate",
        "续写测试",
        "volc",
        True,
        task_id="task_continue_after_regenerate",
        user_id="demo_user",
        nickname="演示用户",
    )
    job["status"] = "running"
    job["framework_text"] = "这是一段用于测试的完整框架文本。" * 8
    job["chapter_count"] = 3
    job["chapter_plan"] = [
        {"chapter": 1, "plot": "第一章"},
        {"chapter": 2, "plot": "第二章"},
        {"chapter": 3, "plot": "第三章"},
    ]
    job["chapters"] = [
        {"chapter": 1, "status": "completed", "text": "第1章正文", "generated_text": "第1章正文", "summary": {"chapter": 1}},
        {"chapter": 2, "status": "completed", "text": "旧第2章", "generated_text": "旧第2章", "summary": {"chapter": 2}},
        {"chapter": 3, "status": "completed", "text": "旧第3章", "generated_text": "旧第3章", "summary": {"chapter": 3}},
    ]
    backend_app.WRITE_JOBS[job["job_id"]] = job

    backend_app.run_regenerate_chapter_job(job["job_id"], 2, continue_after=True)

    assert _FakeWriter.calls == [2, 3]
    updated = backend_app.WRITE_JOBS[job["job_id"]]
    assert updated["status"] == "completed"
    assert updated["completed_chapters"] == 3
    assert updated["chapters"][1]["text"].startswith("第2章正文")
    assert updated["chapters"][2]["text"].startswith("第3章正文")
    assert "第3章正文" in updated["novel_text"]
    assert Path(updated["output_path"]).exists()


def test_pipeline_split_writes_step1_splitter_log(client, monkeypatch: pytest.MonkeyPatch):
    class _DummySplitter:
        API_PRESETS = {
            "volcengine": {
                "url": "https://example.com/v1",
                "model": "demo-model",
                "api_key_env": "DEMO_SPLIT_API_KEY",
                "default_api_key": "demo-key",
                "temperature": 0.2,
            }
        }
        HOOK_TAG_RETRIEVAL_TOP_K = 12

        class SplitConfig:
            def __init__(self, api_key, base_url, model, temperature, max_tokens):
                self.api_key = api_key
                self.base_url = base_url
                self.model = model
                self.temperature = temperature
                self.max_tokens = max_tokens

        @staticmethod
        def generate_split_result(config, novel_text, use_openai_lib=False):
            return "【七、小说大纲】\n第1章：\n- 剧情：测试剧情"

        @staticmethod
        def get_last_split_stats_snapshot():
            return {
                "total_api_calls": 3,
                "chapter_rewrite_calls": 1,
                "rewritten_chapters": [2],
                "alignment_retries": 0,
                "fill_triggered": False,
                "elapsed_seconds": 1.2,
            }

        @staticmethod
        def load_hook_tags():
            return []

    monkeypatch.setattr(backend_app, "get_splitter_module", lambda: _DummySplitter)
    monkeypatch.setattr(backend_app, "save_snapshot", lambda *_args, **_kwargs: None)

    response = client.post(
        "/api/pipeline/split",
        headers={"X-User-Id": "board_user_1", "X-User-Nickname": "看板用户"},
        json={
            "task_id": "task_split_log_1",
            "text": "这是一段用于测试拆解日志写入的原始小说正文。" * 20,
        },
    )

    assert response.status_code == 200
    response_payload = response.get_json()
    assert response_payload["split_result"] == "【七、小说大纲】\n第1章：\n- 剧情：测试剧情"
    assert response_payload["structure_check"] == {
        "is_valid": False,
        "missing_sections": [
            "【一、世界观】",
            "【二、核心梗】",
            "【三、故事背景】",
            "【四、故事梗概】",
            "【五、一句话卖点】",
            "【六、人物关系】",
            "【七、人物小传】",
            "【八、小说大纲】",
        ],
        "chapter_count": 1,
    }
    log_path = Path(backend_app.app.config["STEP1_SPLITTER_LOG_PATH"])
    assert log_path.exists()

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert lines
    payload = json.loads(lines[-1])
    assert payload["task_id"] == "task_split_log_1"
    assert payload["user_id"] == "board_user_1"
    assert payload["nickname"] == "看板用户"
    assert payload["success"] is True
    assert payload["api_preset"] == "volcengine"
    assert payload["model"] == "demo-model"
    assert payload["chapter_count"] == 1
    assert payload["input_chars"] > 200
    assert payload["total_api_calls"] == 3
    assert payload["chapter_rewrite_calls"] == 1
    assert payload["rewritten_chapters"] == [2]


def test_step3_save_then_load_roundtrip(client):
    payload = {
        "task_id": "task_demo_step3",
        "title": "第三阶段任务",
        "current_step": "step3_writing",
        "framework_text": "最终框架内容",
        "novel_title": "改编新小说",
        "enable_polish": True,
        "write_job_id": "job_demo_1",
        "write_job_status": "running",
        "current_stage": "正在生成第 2 章",
        "current_chapter": 2,
        "chapter_count": 10,
        "completed_chapters": 10,
        "selected_draft_chapter": 2,
        "auto_follow_draft_chapter": False,
        "chapter_plan": [{"chapter": 1, "plot": "开场"}],
        "blueprint": {"summary": "蓝图摘要"},
        "generated_novel": {"title": "改编新小说"},
        "chapter_drafts": [
            {"chapter": 1, "text": "第一章正文", "generated_text": "第一章正文", "status": "completed", "word_count": 1000},
            {"chapter": 2, "text": "第二章草稿", "generated_text": "", "status": "editing", "word_count": 800},
        ],
        "novel_text": "改编新小说\n\n导语\n\n这是完成后的导语\n\n────────────────────\n\n第1章\n\n第一章正文",
        "intro_text": "这是完成后的导语",
        "output_path": "/tmp/demo.txt",
    }

    save_response = client.post("/api/workflow/step3/save", json=payload)
    assert save_response.status_code == 200
    assert save_response.get_json()["task_id"] == "task_demo_step3"

    load_response = client.get("/api/workflow/step3/load", query_string={"task_id": "task_demo_step3"})
    assert load_response.status_code == 200
    loaded = load_response.get_json()
    assert loaded["title"] == "第三阶段任务"
    assert loaded["write_job_id"] == "job_demo_1"
    assert loaded["current_chapter"] == 2
    assert loaded["selected_draft_chapter"] == 2
    assert loaded["auto_follow_draft_chapter"] is False
    assert loaded["intro_text"] == "这是完成后的导语"
    assert loaded["chapter_drafts"][1]["text"] == "第二章草稿"
