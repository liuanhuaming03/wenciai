from __future__ import annotations

from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models.step1_task_split import Step1TaskSplit
from backend.models.step2_task_adapt import Step2TaskAdapt
from backend.models.task import Task
from backend.repositories.step1_task_split_repository import Step1TaskSplitRepository
from backend.repositories.step2_task_adapt_repository import Step2TaskAdaptRepository
from backend.repositories.task_repository import TaskRepository
from backend.repositories.user_account_repository import UserAccountRepository


class MysqlWorkflowStateRepository:
    """
    兼容现有 WorkflowStateRepository 协议的 MySQL 实现。

    说明：
    - 现有前端 / service 侧传入的 task_id 是字符串业务 ID
    - 新数据库表里 task.id 是 BIGINT，自增主键
    - 因此这里统一使用 task.task_no 承接外部 task_id
    """

    def __init__(self, session_factory=SessionLocal):
        self.session_factory = session_factory

    def list_tasks(self, user_id: str) -> list[dict]:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)

            user = user_repo.get_by_user_id(user_id)
            if not user:
                return []

            tasks = task_repo.list_by_user_id(user.id)
            return [self._task_to_dict(item) for item in tasks]

    def save_task(self, user_id: str, task_data: dict) -> dict:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)

            user = user_repo.get_or_create(
                user_id=user_id,
                nickname=str(task_data.get("nickname") or user_id),
            )

            external_task_id = str(task_data.get("task_id") or task_data.get("task_no") or "").strip()
            if not external_task_id:
                raise ValueError("task_id 不能为空")

            task = task_repo.get_by_task_no(external_task_id)
            if not task:
                task = task_repo.create(
                    task_no=external_task_id,
                    user_id=user.id,
                    title=str(task_data.get("title") or "未命名任务").strip() or "未命名任务",
                    task_status=str(task_data.get("task_status") or "init"),
                )

            task.user_id = user.id
            task.title = str(task_data.get("title") or task.title or "未命名任务").strip() or "未命名任务"
            task.task_status = str(task_data.get("task_status") or task.task_status or "init")
            task.current_step = self._nullable_str(task_data.get("current_step"))
            task.current_step_status = self._nullable_str(task_data.get("current_step_status"))
            task.step1_status = self._nullable_str(task_data.get("step1_status")) or task.step1_status
            task.step2_status = self._nullable_str(task_data.get("step2_status")) or task.step2_status
            task.step3_status = self._nullable_str(task_data.get("step3_status")) or task.step3_status
            task.source_type = self._nullable_str(task_data.get("source_type"))
            task.last_summary = self._nullable_str(task_data.get("last_summary"))

            db.add(task)
            db.commit()
            db.refresh(task)
            return self._task_to_dict(task)

    def save_step1_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)
            step1_repo = Step1TaskSplitRepository(db)

            user = user_repo.get_or_create(
                user_id=user_id,
                nickname=str(draft_data.get("nickname") or user_id),
            )

            task = task_repo.get_by_task_no(task_id)
            if not task:
                task = task_repo.create(
                    task_no=task_id,
                    user_id=user.id,
                    title=str(draft_data.get("title") or "未命名任务").strip() or "未命名任务",
                    task_status="init",
                )

            step1 = step1_repo.get_by_task_id(task.id)
            if not step1:
                step1 = Step1TaskSplit(
                    id=str(draft_data.get("step1_id") or f"step1_{task_id}"),
                    task_id=task.id,
                    user_id=user.id,
                )

            step1.user_id = user.id
            step1.current_step = self._nullable_str(draft_data.get("current_step"))
            step1.status = str(draft_data.get("status") or draft_data.get("step1_status") or "init")
            step1.input_mode = self._nullable_str(draft_data.get("input_mode"))
            step1.raw_source_text = self._nullable_str(draft_data.get("raw_source_text"))
            step1.outline_source_text = self._nullable_str(draft_data.get("outline_source_text"))
            step1.split_result_text = self._nullable_str(draft_data.get("split_result_text"))
            step1.parsed_outline_json = draft_data.get("parsed_outline_json") or {}
            step1.relationship_data_json = draft_data.get("relationship_data_json") or {}
            step1.outline_analysis_json = draft_data.get("outline_analysis_json") or {}
            step1.reference_date = self._nullable_str(draft_data.get("reference_date"))
            step1.reference_book_id = self._nullable_str(draft_data.get("reference_book_id"))
            step1.reference_title = self._nullable_str(draft_data.get("reference_title"))
            step1.reference_meta_json = draft_data.get("reference_meta_json") or {}
            step1.last_split_job_id = self._nullable_str(draft_data.get("last_split_job_id"))
            step1.last_parse_job_id = self._nullable_str(draft_data.get("last_parse_job_id"))

            db.add(step1)
            db.commit()
            return self._step1_to_dict(step1, task)

    def load_step1_draft(self, user_id: str, task_id: str) -> dict | None:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)
            step1_repo = Step1TaskSplitRepository(db)

            user = user_repo.get_by_user_id(user_id)
            if not user:
                return None

            task = task_repo.get_by_task_no(task_id)
            if not task or task.user_id != user.id:
                return None

            step1 = step1_repo.get_by_task_id(task.id)
            if not step1 or step1.user_id != user.id:
                return None

            return self._step1_to_dict(step1, task)

    def save_step2_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)
            step2_repo = Step2TaskAdaptRepository(db)

            user = user_repo.get_or_create(
                user_id=user_id,
                nickname=str(draft_data.get("nickname") or user_id),
            )

            task = task_repo.get_by_task_no(task_id)
            if not task:
                task = task_repo.create(
                    task_no=task_id,
                    user_id=user.id,
                    title=str(draft_data.get("title") or "未命名任务").strip() or "未命名任务",
                    task_status="init",
                )

            step2 = step2_repo.get_by_task_id(task.id)
            if not step2:
                step2 = Step2TaskAdapt(
                    id=str(draft_data.get("step2_id") or f"step2_{task_id}"),
                    task_id=task.id,
                    user_id=user.id,
                )

            step2.user_id = user.id
            step2.current_step = self._nullable_str(draft_data.get("current_step"))
            step2.status = str(draft_data.get("status") or draft_data.get("step2_status") or "init")
            step2.selected_worldview = self._nullable_str(draft_data.get("selected_worldview"))
            step2.selected_genre = self._nullable_str(draft_data.get("selected_genre"))
            step2.selected_core_scene = self._nullable_str(draft_data.get("selected_core_scene"))
            step2.target_audience = self._nullable_str(draft_data.get("target_audience"))
            step2.kept_original_worldview = 1 if draft_data.get("kept_original_worldview") else 0
            step2.kept_original_genre = 1 if draft_data.get("kept_original_genre") else 0
            step2.kept_original_scene = 1 if draft_data.get("kept_original_scene") else 0
            step2.kept_original_characters = 1 if draft_data.get("kept_original_characters") else 0
            step2.input_outline_text = self._nullable_str(draft_data.get("input_outline_text"))
            step2.parsed_outline_json = draft_data.get("parsed_outline_json") or {}
            step2.relationship_data_json = draft_data.get("relationship_data_json") or {}
            step2.outline_analysis_json = draft_data.get("outline_analysis_json") or {}
            step2.matched_scenes_json = draft_data.get("matched_scenes_json") or {}
            step2.original_characters_text = self._nullable_str(draft_data.get("original_characters_text"))
            step2.ai_generated_characters_text = self._nullable_str(draft_data.get("ai_generated_characters_text"))
            step2.new_outline_draft_text = self._nullable_str(draft_data.get("new_outline_draft_text"))
            step2.output_outline_text = self._nullable_str(draft_data.get("output_outline_text"))

            db.add(step2)
            db.commit()
            return self._step2_to_dict(step2, task)

    def load_step2_draft(self, user_id: str, task_id: str) -> dict | None:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)
            step2_repo = Step2TaskAdaptRepository(db)

            user = user_repo.get_by_user_id(user_id)
            if not user:
                return None

            task = task_repo.get_by_task_no(task_id)
            if not task or task.user_id != user.id:
                return None

            step2 = step2_repo.get_by_task_id(task.id)
            if not step2 or step2.user_id != user.id:
                return None

            return self._step2_to_dict(step2, task)

    def _task_to_dict(self, task: Task) -> dict:
        return {
            "task_id": task.task_no or str(task.id),
            "task_no": task.task_no,
            "title": task.title,
            "current_step": task.current_step,
            "current_step_status": task.current_step_status,
            "step1_status": task.step1_status,
            "step2_status": task.step2_status,
            "step3_status": task.step3_status,
            "last_summary": task.last_summary,
            "gmt_modified": task.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if task.gmt_modified else "",
        }

    def _step1_to_dict(self, step1: Step1TaskSplit, task: Task) -> dict:
        return {
            "step1_id": step1.id,
            "task_id": task.task_no or str(task.id),
            "title": task.title,
            "current_step": step1.current_step,
            "input_mode": step1.input_mode or "",
            "raw_source_text": step1.raw_source_text or "",
            "outline_source_text": step1.outline_source_text or "",
            "split_result_text": step1.split_result_text or "",
            "parsed_outline_json": step1.parsed_outline_json or {},
            "relationship_data_json": step1.relationship_data_json or {},
            "outline_analysis_json": step1.outline_analysis_json or {},
            "reference_date": step1.reference_date or "",
            "reference_book_id": step1.reference_book_id or "",
            "reference_title": step1.reference_title or "",
            "reference_meta_json": step1.reference_meta_json or {},
            "gmt_modified": step1.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if step1.gmt_modified else "",
        }

    def _step2_to_dict(self, step2: Step2TaskAdapt, task: Task) -> dict:
        return {
            "step2_id": step2.id,
            "task_id": task.task_no or str(task.id),
            "title": task.title,
            "current_step": step2.current_step,
            "selected_worldview": step2.selected_worldview or "",
            "selected_genre": step2.selected_genre or "",
            "selected_core_scene": step2.selected_core_scene or "",
            "target_audience": step2.target_audience or "",
            "kept_original_worldview": bool(step2.kept_original_worldview),
            "kept_original_genre": bool(step2.kept_original_genre),
            "kept_original_scene": bool(step2.kept_original_scene),
            "kept_original_characters": bool(step2.kept_original_characters),
            "input_outline_text": step2.input_outline_text or "",
            "parsed_outline_json": step2.parsed_outline_json or {},
            "relationship_data_json": step2.relationship_data_json or {},
            "outline_analysis_json": step2.outline_analysis_json or {},
            "matched_scenes_json": step2.matched_scenes_json or {},
            "original_characters_text": step2.original_characters_text or "",
            "ai_generated_characters_text": step2.ai_generated_characters_text or "",
            "new_outline_draft_text": step2.new_outline_draft_text or "",
            "output_outline_text": step2.output_outline_text or "",
            "gmt_modified": step2.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if step2.gmt_modified else "",
        }

    @staticmethod
    def _nullable_str(value) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None
