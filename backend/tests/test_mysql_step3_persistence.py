from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy import BigInteger
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.compiler import compiles


BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app as backend_app
from backend.db.base import Base
from backend.models.step1_task_split import Step1TaskSplit
from backend.models.step2_task_adapt import Step2TaskAdapt
from backend.models.step3_task_chapter import Step3TaskChapter
from backend.models.step3_task_chapter_version import Step3TaskChapterVersion
from backend.models.step3_task_write_job import Step3TaskWriteJob
from backend.models.task import Task
from backend.models.user_account import UserAccount
from backend.services.workflow_state.mysql_repository import MysqlWorkflowStateRepository


@compiles(LONGTEXT, "sqlite")
def _compile_longtext_sqlite(_type, _compiler, **_kwargs):
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(_type, _compiler, **_kwargs):
    return "INTEGER"


@pytest.fixture()
def mysql_repo(tmp_path: Path):
    db_path = tmp_path / "workflow.db"
    engine = create_engine(f"sqlite:///{db_path}", future=True)
    Base.metadata.create_all(
        engine,
        tables=[
            UserAccount.__table__,
            Task.__table__,
            Step1TaskSplit.__table__,
            Step2TaskAdapt.__table__,
            Step3TaskWriteJob.__table__,
            Step3TaskChapter.__table__,
            Step3TaskChapterVersion.__table__,
        ],
    )
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    return MysqlWorkflowStateRepository(session_factory=session_factory), session_factory


def test_mysql_step3_save_load_preserves_resume_state(mysql_repo):
    repo, _ = mysql_repo
    payload = {
        "task_id": "task_mysql_step3",
        "title": "数据库第三阶段任务",
        "current_step": "step3_writing",
        "framework_text": "这是最终框架文本",
        "novel_title": "重生之我又写完了",
        "enable_polish": True,
        "write_job_id": "job_mysql_1",
        "write_job_status": "running",
        "current_stage": "正在生成第 10 章",
        "current_chapter": 10,
        "chapter_count": 10,
        "completed_chapters": 10,
        "selected_draft_chapter": 10,
        "auto_follow_draft_chapter": True,
        "chapter_plan": [
            {"chapter": 9, "plot": "第九章剧情", "emotion": "压迫", "hook": "第九章钩子"},
            {"chapter": 10, "plot": "第十章剧情", "emotion": "爆发", "hook": "第十章钩子"},
        ],
        "blueprint": {
            "genre": "家庭伦理",
            "core_conflict": "我必须在母亲和父亲之间选边站",
        },
        "generated_novel": {"title": "重生之我又写完了"},
        "chapter_drafts": [
            {
                "chapter": 9,
                "plot": "第九章剧情",
                "emotion": "压迫",
                "hook": "第九章钩子",
                "text": "第九章正文",
                "generated_text": "第九章正文",
                "status": "completed",
                "summary": {"summary": "第九章摘要"},
                "sceneCard": {"scene": "天台"},
                "word_count": 901,
            },
            {
                "chapter": 10,
                "plot": "第十章剧情",
                "emotion": "爆发",
                "hook": "第十章钩子",
                "text": "",
                "generated_text": "",
                "status": "generating",
                "summary": {},
                "sceneCard": {"scene": "医院"},
                "word_count": 0,
            },
        ],
        "novel_text": "重生之我又写完了\n\n导语\n\n这是 MySQL 保存的导语\n\n────────────────────\n\n第1章\n\n第一章正文",
        "intro_text": "这是 MySQL 保存的导语",
        "output_path": "/tmp/mysql-step3.txt",
    }

    repo.save_step3_draft("mysql_user", "task_mysql_step3", payload)

    loaded = repo.load_step3_draft("mysql_user", "task_mysql_step3")

    assert loaded is not None
    assert loaded["framework_text"] == "这是最终框架文本"
    assert loaded["blueprint"] == {}
    assert loaded["chapter_plan"][1]["chapter"] == 10
    assert loaded["chapter_drafts"][0]["summary"]["summary"] == "第九章摘要"
    assert loaded["intro_text"] == "这是 MySQL 保存的导语"
    assert loaded["generated_novel"]["intro_text"] == "这是 MySQL 保存的导语"


def test_mysql_delete_task_removes_task_and_related_records(mysql_repo):
    repo, session_factory = mysql_repo
    repo.save_task(
        "mysql_user",
        {
            "task_id": "task_mysql_delete",
            "title": "待硬删除任务",
            "current_step": "step1_split_done",
            "current_step_status": "processing",
            "step1_status": "processing",
        },
    )
    repo.save_step1_draft(
        "mysql_user",
        "task_mysql_delete",
        {
            "task_id": "task_mysql_delete",
            "title": "待硬删除任务",
            "raw_source_text": "原文",
            "split_result_text": "拆解",
        },
    )
    repo.save_step2_draft(
        "mysql_user",
        "task_mysql_delete",
        {
            "task_id": "task_mysql_delete",
            "title": "待硬删除任务",
            "selected_worldview": "现代",
            "new_outline_draft_text": "新大纲",
        },
    )
    repo.save_step3_draft(
        "mysql_user",
        "task_mysql_delete",
        {
            "task_id": "task_mysql_delete",
            "title": "待硬删除任务",
            "write_job_id": "job_mysql_delete",
            "write_job_status": "completed",
            "chapter_drafts": [
                {
                    "chapter": 1,
                    "plot": "第一章剧情",
                    "text": "第一章正文",
                    "generated_text": "第一章正文",
                    "status": "completed",
                }
            ],
        },
    )
    with session_factory() as db:
        chapter = db.query(Step3TaskChapter).one()
        db.add(
            Step3TaskChapterVersion(
                step3_task_chapter_id=chapter.id,
                version_type="manual",
                content="第一章版本",
            )
        )
        db.commit()

    assert [item["task_id"] for item in repo.list_tasks("mysql_user")] == ["task_mysql_delete"]

    assert repo.delete_task("mysql_user", "task_mysql_delete") is True
    assert repo.list_tasks("mysql_user") == []
    assert repo.delete_task("mysql_user", "task_mysql_delete") is False
    with session_factory() as db:
        assert db.query(Task).count() == 0
        assert db.query(Step1TaskSplit).count() == 0
        assert db.query(Step2TaskAdapt).count() == 0
        assert db.query(Step3TaskWriteJob).count() == 0
        assert db.query(Step3TaskChapter).count() == 0
        assert db.query(Step3TaskChapterVersion).count() == 0


def test_mysql_step3_save_load_without_write_job_uses_canonical_write_job(mysql_repo):
    repo, session_factory = mysql_repo
    payload = {
        "task_id": "task_step3_draft_only",
        "title": "仅草稿任务",
        "current_step": "step3_writing",
        "framework_text": "这是还没启动正文生成的最终框架",
        "novel_title": "还未开写的小说",
        "enable_polish": True,
        "write_job_id": "",
        "write_job_status": "idle",
        "current_stage": "",
        "current_chapter": None,
        "chapter_count": 12,
        "completed_chapters": 0,
        "selected_draft_chapter": 1,
        "auto_follow_draft_chapter": True,
        "chapter_plan": [
            {"chapter": 1, "plot": "第一章剧情", "emotion": "平静", "hook": "开场"}
        ],
        "blueprint": {"genre": "都市"},
        "generated_novel": {},
        "chapter_drafts": [],
        "novel_text": "",
        "output_path": "",
    }

    repo.save_step3_draft("draft_only_user", "task_step3_draft_only", payload)
    loaded = repo.load_step3_draft("draft_only_user", "task_step3_draft_only")

    assert loaded is not None
    assert loaded["task_id"] == "task_step3_draft_only"
    assert loaded["write_job_id"] == "job_task_step3_draft_only"
    assert loaded["write_job_status"] == "idle"
    assert loaded["framework_text"] == "这是还没启动正文生成的最终框架"
    assert loaded["chapter_plan"][0]["chapter"] == 1

    with session_factory() as db:
        count = db.query(Step3TaskWriteJob).count()
        assert count == 1


def test_restore_write_job_from_mysql_rehydrates_latest_chapter_plan(mysql_repo, monkeypatch: pytest.MonkeyPatch):
    repo, session_factory = mysql_repo
    repo.save_step3_draft(
        "restore_user",
        "task_restore_step3",
        {
            "task_id": "task_restore_step3",
            "title": "恢复任务",
            "current_step": "step3_writing",
            "framework_text": "恢复用框架",
            "novel_title": "恢复中的小说",
            "enable_polish": True,
            "write_job_id": "job_restore_1",
            "write_job_status": "running",
            "current_stage": "正在生成第 10 章",
            "current_chapter": 10,
            "chapter_count": 10,
            "completed_chapters": 9,
            "chapter_plan": [
                {"chapter": 10, "plot": "最终对峙", "emotion": "爆发", "hook": "落幕"}
            ],
            "blueprint": {
                "genre": "都市复仇",
                "core_conflict": "我要把当年的直播真相挖出来",
            },
            "chapter_drafts": [
                {
                    "chapter": 10,
                    "plot": "最终对峙",
                    "emotion": "爆发",
                    "hook": "落幕",
                    "status": "generating",
                    "text": "",
                    "generated_text": "",
                }
            ],
        },
    )

    import backend.db.session as db_session

    monkeypatch.setattr(backend_app, "is_mysql_workflow_backend", lambda: True)
    monkeypatch.setattr(db_session, "SessionLocal", session_factory)

    restored = backend_app.restore_write_job_from_mysql("job_restore_1")

    assert restored is not None
    assert restored["task_id"] == "task_restore_step3"
    assert restored["framework_text"] == "恢复用框架"
    assert restored["blueprint"] == {}
    assert restored["chapter_plan"][0]["plot"] == "最终对峙"


def test_get_live_write_job_falls_back_to_mysql_when_cache_is_empty(mysql_repo, monkeypatch: pytest.MonkeyPatch):
    repo, session_factory = mysql_repo
    repo.save_step3_draft(
        "fallback_user",
        "task_fallback_step3",
        {
            "task_id": "task_fallback_step3",
            "title": "兜底恢复任务",
            "current_step": "step3_writing",
            "framework_text": "缓存丢失时也要能恢复",
            "novel_title": "缓存恢复小说",
            "enable_polish": True,
            "write_job_id": "job_fallback_1",
            "write_job_status": "running",
            "current_stage": "正在生成第 2 章",
            "current_chapter": 2,
            "chapter_count": 10,
            "completed_chapters": 1,
            "chapter_plan": [
                {"chapter": 2, "plot": "第二章剧情", "emotion": "升级", "hook": "第二章钩子"}
            ],
            "blueprint": {"genre": "都市逆袭"},
            "chapter_drafts": [
                {"chapter": 1, "text": "第一章正文", "generated_text": "第一章正文", "status": "completed"}
            ],
        },
    )

    import backend.db.session as db_session

    monkeypatch.setattr(backend_app, "is_mysql_workflow_backend", lambda: True)
    monkeypatch.setattr(db_session, "SessionLocal", session_factory)
    backend_app.WRITE_JOBS.clear()

    job = backend_app.get_live_write_job("job_fallback_1")

    assert job is not None
    assert job["framework_text"] == "缓存丢失时也要能恢复"
    assert job["blueprint"] == {}
    assert job["chapter_plan"][0]["chapter"] == 2
    assert backend_app.WRITE_JOBS["job_fallback_1"]["task_id"] == "task_fallback_step3"


def test_get_live_write_job_falls_back_to_job_state_when_mysql_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    job_id = "job_state_fallback_1"
    job_dir = tmp_path / "write_jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "job_id": job_id,
        "task_id": "task_state_fallback",
        "user_id": "state_user",
        "nickname": "状态用户",
        "status": "running",
        "title": "状态恢复任务",
        "model": "volc",
        "enable_polish": True,
        "current_stage": "正在生成第 2 章",
        "current_chapter": 2,
        "chapter_count": 10,
        "completed_chapters": 1,
        "framework_text": "来自 job_state 的框架",
        "blueprint": {"genre": "悬疑"},
        "chapter_plan": [{"chapter": 2, "plot": "第二章", "emotion": "紧张", "hook": "钩子"}],
        "chapters": [{"chapter": 1, "status": "completed", "text": "第一章"}],
        "job_dir": str(job_dir),
    }
    (job_dir / "job_state.json").write_text(__import__("json").dumps(payload, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(backend_app, "WRITE_JOB_OUTPUT_DIR", tmp_path / "write_jobs")
    monkeypatch.setattr(backend_app, "is_mysql_workflow_backend", lambda: True)

    def blow_up(_job_id: str):
        raise TimeoutError("mysql timeout")

    monkeypatch.setattr(backend_app, "restore_write_job_from_mysql", blow_up)
    backend_app.WRITE_JOBS.clear()

    job = backend_app.get_live_write_job(job_id)

    assert job is not None
    assert job["task_id"] == "task_state_fallback"
    assert job["framework_text"] == "来自 job_state 的框架"
    assert job["blueprint"] == {}
    assert backend_app.WRITE_JOBS[job_id]["current_chapter"] == 2
