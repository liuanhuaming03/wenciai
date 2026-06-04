from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.workflow_state.service import Step3DraftService


class _FakeRepository:
    def __init__(self):
        self.saved_step3_draft: dict | None = None
        self.saved_task: dict | None = None

    def save_step3_draft(self, _user_id: str, _task_id: str, draft_data: dict) -> dict:
        self.saved_step3_draft = draft_data
        return draft_data

    def save_task(self, _user_id: str, task_data: dict) -> dict:
        self.saved_task = task_data
        return task_data

    def load_step3_draft(self, _user_id: str, _task_id: str) -> dict | None:
        return self.saved_step3_draft


def test_step3_save_keeps_processing_when_partial_preview_text_exists():
    repo = _FakeRepository()
    service = Step3DraftService(repo)

    service.save(
        "user_1",
        {
            "task_id": "task_partial_step3",
            "title": "逐章生成中任务",
            "write_job_id": "job_partial_1",
            "write_job_status": "running",
            "chapter_count": 10,
            "completed_chapters": 2,
            "novel_text": "这是前两章的拼接预览，不是整本正文",
        },
    )

    assert repo.saved_task is not None
    assert repo.saved_task["current_step_status"] == "processing"
    assert repo.saved_task["step3_status"] == "processing"
    assert repo.saved_task["last_summary"] == "正在生成正文，已完成 2 / 10 章"


def test_step3_save_marks_completed_when_all_chapters_are_done():
    repo = _FakeRepository()
    service = Step3DraftService(repo)

    service.save(
        "user_1",
        {
            "task_id": "task_finished_step3",
            "title": "已完成正文任务",
            "write_job_id": "job_finished_1",
            "write_job_status": "running",
            "chapter_count": 10,
            "completed_chapters": 10,
            "novel_text": "这是完整正文",
            "intro_text": "这是完整正文导语",
            "generated_novel": {"title": "已完成正文任务"},
        },
    )

    assert repo.saved_task is not None
    assert repo.saved_task["current_step_status"] == "completed"
    assert repo.saved_task["step3_status"] == "completed"
    assert repo.saved_task["last_summary"] == "已生成完整正文，可继续校对和导出"
    assert repo.saved_step3_draft is not None
    assert repo.saved_step3_draft["intro_text"] == "这是完整正文导语"
    assert repo.saved_step3_draft["generated_novel"]["intro_text"] == "这是完整正文导语"


def test_step3_save_keeps_init_when_only_framework_is_saved():
    repo = _FakeRepository()
    service = Step3DraftService(repo)

    service.save(
        "user_1",
        {
            "task_id": "task_idle_step3",
            "title": "只保存框架任务",
            "framework_text": "这是已经准备好的最终框架",
            "write_job_id": "job_task_idle_step3",
            "write_job_status": "idle",
            "chapter_count": 10,
            "completed_chapters": 0,
        },
    )

    assert repo.saved_task is not None
    assert repo.saved_task["current_step_status"] == "init"
    assert repo.saved_task["step3_status"] == "init"
    assert repo.saved_task["last_summary"] == "已准备最终框架，待开始正文生成"
