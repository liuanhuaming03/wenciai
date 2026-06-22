from __future__ import annotations

import sys
from pathlib import Path

import pytest


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app as backend_app


SAMPLE_INTRO = """我的男友是真性情，说话从不过脑。
我问这件衣服穿好不好看。
他嗤笑。
"粉色娇嫩，如今你几岁了？"
兄弟问他为什么和老女人在一起，是不是被胁迫。
他搂着我笑得肆意。
"这还看不出来？因为有钱啊！"
直到后来人口普查上门登记，
警察问他为什么户口本，
他一个被我解救的黑户不敢说话，下意识望向我。
我终于以为他懂得该闭嘴时闭嘴。
下一秒，
他却笑得梨涡深陷。
"因为我是她的童养夫啊，我是被她拐卖来的。"
"""


@pytest.fixture()
def client(tmp_path: Path):
    backend_app.app.config["TESTING"] = True
    backend_app.app.config["WORKFLOW_STATE_BACKEND"] = "file"
    backend_app.app.config["WORKFLOW_STATE_DATA_DIR"] = tmp_path / "workflow_state"
    backend_app.app.config["MOCK_USER_ID"] = "demo_user"
    backend_app.app.config["MOCK_USER_NICKNAME"] = "演示用户"
    return backend_app.app.test_client()


class FakeReverseIntroService:
    def analyze_intro(self, intro_text: str, model: str = "volcengine") -> dict:
        return {
            "mode": "reverse_intro",
            "intro_text": intro_text,
            "contract": {
                "facts": ["男友说话从不过脑", "女主有钱", "男友是黑户"],
                "non_negotiables": ["必须保留人口普查与童养夫爆点"],
                "open_questions": ["男友为何成为黑户"],
                "risk_terms": ["童养夫", "拐卖", "黑户"],
            },
            "diagnosis": ["导语爆点强，但前史缺口明显"],
        }

    def generate_plan(self, *, intro_text: str, contract: dict, chapter_count: int, model: str = "volcengine") -> dict:
        return {
            "mode": "reverse_intro",
            "chapter_count": chapter_count,
            "tagged_setting": {
                "女主": {"value": "有钱且是解救者", "source": "intro_explicit"},
                "男主": {"value": "黑户，口无遮拦", "source": "intro_explicit"},
            },
            "creative_fill_options": [
                {"id": "realistic", "title": "现实救赎向", "source": "creative_fill"},
            ],
            "chapter_contract_map": [
                {"chapter": 1, "contract_ids": ["fact_1"], "goal": "建立口无遮拦人设"},
                {"chapter": chapter_count, "contract_ids": ["non_negotiable_1"], "goal": "人口普查爆点引爆"},
            ],
            "framework_text": "第1章：建立口无遮拦人设\n第6章：人口普查爆点引爆",
            "generation_brief": "严格兑现导语契约，不改变人口普查高潮。",
        }


def test_reverse_intro_analyze_returns_contract_without_touching_original_workflow(client, monkeypatch):
    monkeypatch.setattr(backend_app, "get_reverse_intro_service", lambda: FakeReverseIntroService())

    response = client.post(
        "/api/reverse-intro/analyze",
        json={"intro_text": SAMPLE_INTRO, "model": "volcengine"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["mode"] == "reverse_intro"
    assert payload["contract"]["facts"][:2] == ["男友说话从不过脑", "女主有钱"]
    assert "必须保留人口普查与童养夫爆点" in payload["contract"]["non_negotiables"]


def test_reverse_intro_plan_returns_tagged_setting_and_framework(client, monkeypatch):
    monkeypatch.setattr(backend_app, "get_reverse_intro_service", lambda: FakeReverseIntroService())
    contract = {"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]}

    response = client.post(
        "/api/reverse-intro/plan",
        json={
            "intro_text": SAMPLE_INTRO,
            "contract": contract,
            "chapter_count": 6,
            "model": "volcengine",
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["mode"] == "reverse_intro"
    assert payload["chapter_count"] == 6
    assert payload["tagged_setting"]["女主"]["source"] == "intro_explicit"
    assert payload["chapter_contract_map"][-1]["chapter"] == 6
    assert "第6章" in payload["framework_text"]


def test_reverse_intro_plan_accepts_10_chapters_and_doubao_seeding_model(client, monkeypatch):
    captured = {}

    class CapturingReverseIntroService(FakeReverseIntroService):
        def generate_plan(self, *, intro_text: str, contract: dict, chapter_count: int, model: str = "volcengine") -> dict:
            captured["chapter_count"] = chapter_count
            captured["model"] = model
            return super().generate_plan(
                intro_text=intro_text,
                contract=contract,
                chapter_count=chapter_count,
                model=model,
            )

    monkeypatch.setattr(backend_app, "get_reverse_intro_service", lambda: CapturingReverseIntroService())

    response = client.post(
        "/api/reverse-intro/plan",
        json={
            "intro_text": SAMPLE_INTRO,
            "contract": {"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
            "chapter_count": 10,
            "model": "doubao-seeding",
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert captured == {"chapter_count": 10, "model": "doubao-seeding"}
    assert payload["chapter_count"] == 10
    assert payload["chapter_contract_map"][-1]["chapter"] == 10


def test_reverse_intro_rejects_short_intro(client):
    response = client.post("/api/reverse-intro/analyze", json={"intro_text": "太短"})

    assert response.status_code == 400
    assert "导语内容过短" in response.get_json()["error"]


def test_reverse_intro_task_create_uses_parallel_mode_title(client):
    response = client.post("/api/workflow/task/create", json={"entry_step": "reverse_intro"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["task_id"].startswith("task_reverse_intro_")
    assert payload["entry_step"] == "reverse_intro"
    assert payload["title"] == "演示用户 · 导语定制任务"


def test_reverse_intro_reference_retriever_uses_qdrant_url_when_exports_missing(monkeypatch):
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "result": {
                    "points": [
                        {
                            "id": "p1",
                            "payload": {
                                "_record_id": "chunk_1",
                                "_document": "男主嘴上说得刻薄，手却先一步替女主挡住了雨。",
                                "title": "参考书A",
                                "snippet_route": "dialogue",
                            },
                        }
                    ],
                    "next_page_offset": None,
                }
            }

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    monkeypatch.setenv("QDRANT_URL", "http://qdrant.example:6333")
    monkeypatch.setattr(backend_app.http_requests, "post", fake_post)
    monkeypatch.setattr(backend_app, "get_reverse_intro_rag_service", lambda: (_ for _ in ()).throw(FileNotFoundError()))

    refs = backend_app.retrieve_reverse_intro_references(
        intro_text=SAMPLE_INTRO,
        contract={"facts": ["男友说话从不过脑"], "non_negotiables": ["保留童养夫爆点"]},
        limit=3,
    )

    assert calls
    assert "/collections/tomato_novels/points/scroll" in calls[0][0]
    assert refs[0]["id"] == "chunk_1"
    assert "替女主挡住了雨" in refs[0]["text"]
