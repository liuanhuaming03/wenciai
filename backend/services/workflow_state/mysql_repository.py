from __future__ import annotations

import re

from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models.step1_task_split import Step1TaskSplit
from backend.models.step2_task_adapt import Step2TaskAdapt
from backend.models.step3_task_chapter import Step3TaskChapter
from backend.models.step3_task_chapter_version import Step3TaskChapterVersion
from backend.models.step3_task_write_job import Step3TaskWriteJob
from backend.models.task import Task
from backend.repositories.step1_task_split_repository import Step1TaskSplitRepository
from backend.repositories.step2_task_adapt_repository import Step2TaskAdaptRepository
from backend.repositories.step3_task_chapter_repository import Step3TaskChapterRepository
from backend.repositories.step3_task_write_job_repository import Step3TaskWriteJobRepository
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
            task.step4_status = self._nullable_str(task_data.get("step4_status")) or task.step4_status
            task.source_type = self._nullable_str(task_data.get("source_type"))
            task.last_summary = self._nullable_str(task_data.get("last_summary"))

            db.add(task)
            db.commit()
            db.refresh(task)
            return self._task_to_dict(task)

    def delete_task(self, user_id: str, task_id: str) -> bool:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)

            user = user_repo.get_by_user_id(user_id)
            if not user:
                return False

            task = task_repo.get_by_task_no(task_id)
            if not task or task.user_id != user.id:
                return False

            chapter_ids = [
                row[0]
                for row in db.query(Step3TaskChapter.id)
                .filter(Step3TaskChapter.task_id == task.id)
                .all()
            ]
            if chapter_ids:
                db.query(Step3TaskChapterVersion).filter(
                    Step3TaskChapterVersion.step3_task_chapter_id.in_(chapter_ids)
                ).delete(synchronize_session=False)
            db.query(Step3TaskChapter).filter(Step3TaskChapter.task_id == task.id).delete(synchronize_session=False)
            db.query(Step3TaskWriteJob).filter(Step3TaskWriteJob.task_id == task.id).delete(synchronize_session=False)
            db.query(Step2TaskAdapt).filter(Step2TaskAdapt.task_id == task.id).delete(synchronize_session=False)
            db.query(Step1TaskSplit).filter(Step1TaskSplit.task_id == task.id).delete(synchronize_session=False)
            db.delete(task)
            db.commit()
            return True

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
            matched_scenes_json = dict(draft_data.get("matched_scenes_json") or {})
            if draft_data.get("adaptation_requirement"):
                matched_scenes_json["adaptation_requirement"] = str(draft_data.get("adaptation_requirement") or "").strip()
            if draft_data.get("core_hook_requirement"):
                matched_scenes_json["core_hook_requirement"] = str(draft_data.get("core_hook_requirement") or "").strip()
            if draft_data.get("hot_topic_requirement"):
                matched_scenes_json["hot_topic_requirement"] = str(draft_data.get("hot_topic_requirement") or "").strip()
            step2.matched_scenes_json = matched_scenes_json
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

    def save_step3_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)
            write_job_repo = Step3TaskWriteJobRepository(db)
            chapter_repo = Step3TaskChapterRepository(db)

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

            write_job_id = str(draft_data.get("write_job_id") or f"job_{task_id}").strip()
            write_job = write_job_repo.get_by_id(write_job_id)
            if not write_job:
                write_job = write_job_repo.create(
                    id=write_job_id,
                    task_id=task.id,
                    user_id=user.id,
                    title=str(draft_data.get("novel_title") or draft_data.get("title") or "未命名小说").strip() or "未命名小说",
                    status="init",
                )

            write_job.task_id = task.id
            write_job.user_id = user.id
            write_job.title = str(draft_data.get("novel_title") or draft_data.get("title") or write_job.title).strip() or write_job.title
            write_job.status = str(draft_data.get("write_job_status") or draft_data.get("status") or write_job.status or "init")
            write_job.current_stage = self._nullable_str(draft_data.get("current_stage"))
            write_job.current_chapter = self._nullable_int(draft_data.get("current_chapter"))
            write_job.chapter_count = self._nullable_int(draft_data.get("chapter_count"))
            write_job.completed_chapters = int(draft_data.get("completed_chapters") or 0)
            write_job.selected_draft_chapter = self._nullable_int(draft_data.get("selected_draft_chapter"))
            write_job.auto_follow_draft_chapter = 1 if draft_data.get("auto_follow_draft_chapter", True) else 0
            write_job.framework_text = self._nullable_str(draft_data.get("framework_text"))
            write_job.blueprint_json = {}
            write_job.chapter_plan_json = draft_data.get("chapter_plan") or []
            generated_novel = dict(draft_data.get("generated_novel") or {})
            intro_text = self._nullable_str(draft_data.get("intro_text"))
            if intro_text:
                generated_novel["intro_text"] = intro_text
            write_job.generated_novel_json = generated_novel
            write_job.output_path = self._nullable_str(draft_data.get("output_path"))
            write_job.novel_text = self._nullable_str(draft_data.get("novel_text"))
            db.add(write_job)

            for chapter_data in draft_data.get("chapter_drafts") or []:
                chapter_no = int(chapter_data.get("chapter") or 0)
                if chapter_no <= 0:
                    continue
                chapter = chapter_repo.get_by_task_and_no(task.id, chapter_no)
                if not chapter:
                    chapter = Step3TaskChapter(
                        task_id=task.id,
                        step3_task_write_job_id=write_job.id,
                        chapter_no=chapter_no,
                        status="init",
                    )
                chapter.task_id = task.id
                chapter.step3_task_write_job_id = write_job.id
                chapter.chapter_title = self._nullable_str(chapter_data.get("title"))
                chapter.plot = self._nullable_str(chapter_data.get("plot"))
                chapter.emotion = self._nullable_str(chapter_data.get("emotion"))
                chapter.hook = self._nullable_str(chapter_data.get("hook"))
                chapter.status = str(chapter_data.get("status") or chapter.status or "init")
                chapter.ai_draft_text = self._nullable_str(chapter_data.get("generated_text"))
                chapter.user_final_text = self._nullable_str(chapter_data.get("text"))
                chapter.summary_json = chapter_data.get("summary") or {}
                chapter.scene_card_json = chapter_data.get("sceneCard") or chapter_data.get("scene_card") or {}
                chapter.word_count_ai = self._nullable_int(chapter_data.get("generated_word_count"))
                chapter.word_count_final = self._nullable_int(chapter_data.get("word_count"))
                db.add(chapter)

            db.commit()
            db.refresh(write_job)
            return self._step3_to_dict(db, write_job, task, draft_data)

    def load_step3_draft(self, user_id: str, task_id: str) -> dict | None:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)
            write_job_repo = Step3TaskWriteJobRepository(db)

            user = user_repo.get_by_user_id(user_id)
            if not user:
                return None

            task = task_repo.get_by_task_no(task_id)
            if not task or task.user_id != user.id:
                return None

            jobs = write_job_repo.list_by_task_id(task.id)
            if not jobs:
                return None

            return self._step3_to_dict(db, jobs[0], task)

    def save_step4_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)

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

            task.user_id = user.id
            task.title = str(draft_data.get("title") or task.title or "未命名任务").strip() or "未命名任务"
            task.current_step = "step4"
            task.current_step_status = str(draft_data.get("step4_status") or "init")
            task.step4_status = str(draft_data.get("step4_status") or "init")
            task.last_summary = self._nullable_str(draft_data.get("last_summary"))

            db.add(task)
            db.commit()
            db.refresh(task)
            return draft_data

    def load_step4_draft(self, user_id: str, task_id: str) -> dict | None:
        with self.session_factory() as db:
            user_repo = UserAccountRepository(db)
            task_repo = TaskRepository(db)

            user = user_repo.get_by_user_id(user_id)
            if not user:
                return None

            task = task_repo.get_by_task_no(task_id)
            if not task or task.user_id != user.id:
                return None

            return {
                "step4_id": f"step4_{task_id}",
                "task_id": task.task_no or str(task.id),
                "title": task.title,
                "current_step": task.current_step or "step4_init",
                "original_intro_text": "",
                "edited_intro_text": "",
                "edit_state_json": {},
                "gmt_modified": task.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if task.gmt_modified else "",
            }

    def _task_to_dict(self, task: Task) -> dict:
        return {
            "task_id": task.task_no or str(task.id),
            "task_no": task.task_no,
            "title": task.title,
            "entry_step": self._entry_step_from_current_step(task.current_step),
            "current_step": task.current_step,
            "current_step_status": task.current_step_status,
            "step1_status": task.step1_status,
            "step2_status": task.step2_status,
            "step3_status": task.step3_status,
            "step4_status": task.step4_status,
            "last_summary": task.last_summary,
            "gmt_modified": task.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if task.gmt_modified else "",
        }

    def _entry_step_from_current_step(self, current_step: str | None) -> str:
        value = str(current_step or "").strip()
        if value == "reverse_intro":
            return "reverse_intro"
        if value.startswith("step4"):
            return "intro"
        if value.startswith("step3"):
            return "write"
        if value.startswith("step2"):
            return "adapt"
        return "split"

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
        matched_scenes_json = step2.matched_scenes_json or {}
        return {
            "step2_id": step2.id,
            "task_id": task.task_no or str(task.id),
            "title": task.title,
            "current_step": step2.current_step,
            "selected_worldview": step2.selected_worldview or "",
            "selected_genre": step2.selected_genre or "",
            "selected_core_scene": step2.selected_core_scene or "",
            "target_audience": step2.target_audience or "",
            "adaptation_requirement": str(matched_scenes_json.get("adaptation_requirement") or "").strip(),
            "core_hook_requirement": str(matched_scenes_json.get("core_hook_requirement") or "").strip(),
            "hot_topic_requirement": str(matched_scenes_json.get("hot_topic_requirement") or "").strip(),
            "kept_original_worldview": bool(step2.kept_original_worldview),
            "kept_original_genre": bool(step2.kept_original_genre),
            "kept_original_scene": bool(step2.kept_original_scene),
            "kept_original_characters": bool(step2.kept_original_characters),
            "input_outline_text": step2.input_outline_text or "",
            "parsed_outline_json": step2.parsed_outline_json or {},
            "relationship_data_json": step2.relationship_data_json or {},
            "outline_analysis_json": step2.outline_analysis_json or {},
            "matched_scenes_json": matched_scenes_json,
            "original_characters_text": step2.original_characters_text or "",
            "ai_generated_characters_text": step2.ai_generated_characters_text or "",
            "new_outline_draft_text": step2.new_outline_draft_text or "",
            "output_outline_text": step2.output_outline_text or "",
            "gmt_modified": step2.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if step2.gmt_modified else "",
        }

    def _step3_to_dict(self, db: Session, write_job, task: Task, draft_data: dict | None = None) -> dict:
        chapter_repo = Step3TaskChapterRepository(db)
        chapters = chapter_repo.list_by_task_id(task.id)
        chapter_drafts = []
        for chapter in chapters:
            text = chapter.user_final_text or chapter.ai_draft_text or ""
            chapter_drafts.append(
                {
                    "chapter": chapter.chapter_no,
                    "title": chapter.chapter_title or "",
                    "plot": chapter.plot or "",
                    "emotion": chapter.emotion or "",
                    "hook": chapter.hook or "",
                    "text": text,
                    "generated_text": chapter.ai_draft_text or "",
                    "status": chapter.status or "init",
                    "word_count": chapter.word_count_final or chapter.word_count_ai or 0,
                    "summary": chapter.summary_json or {},
                    "sceneCard": chapter.scene_card_json or {},
                }
            )

        extra = draft_data or {}
        chapter_plan = extra.get("chapter_plan")
        if chapter_plan is None:
            chapter_plan = write_job.chapter_plan_json or []
        framework_text = extra.get("framework_text")
        if framework_text is None:
            framework_text = write_job.framework_text or ""
        generated_novel = extra.get("generated_novel")
        if generated_novel is None:
            generated_novel = write_job.generated_novel_json or {}
        intro_text = extra.get("intro_text")
        if intro_text is None and isinstance(generated_novel, dict):
            intro_text = generated_novel.get("intro_text") or generated_novel.get("intro")
        if intro_text is None:
            intro_text = self._extract_intro_text(write_job.novel_text or "")
        selected_draft_chapter = extra.get("selected_draft_chapter")
        if selected_draft_chapter is None:
            selected_draft_chapter = write_job.selected_draft_chapter or write_job.current_chapter or 1
        auto_follow_draft_chapter = extra.get("auto_follow_draft_chapter")
        if auto_follow_draft_chapter is None:
            auto_follow_draft_chapter = bool(write_job.auto_follow_draft_chapter)
        return {
            "step3_id": f"step3_{task.task_no or task.id}",
            "task_id": task.task_no or str(task.id),
            "title": task.title,
            "current_step": "step3_writing",
            "framework_text": str(framework_text or ""),
            "novel_title": write_job.title or "",
            "model": write_job.model_name or "",
            "write_job_id": write_job.id,
            "write_job_status": write_job.status or "",
            "current_stage": write_job.current_stage or "",
            "current_chapter": write_job.current_chapter,
            "chapter_count": write_job.chapter_count,
            "completed_chapters": write_job.completed_chapters,
            "selected_draft_chapter": selected_draft_chapter,
            "auto_follow_draft_chapter": auto_follow_draft_chapter,
            "blueprint": {},
            "chapter_plan": chapter_plan,
            "generated_novel": generated_novel,
            "chapter_drafts": chapter_drafts,
            "novel_text": write_job.novel_text or "",
            "output_path": write_job.output_path or "",
            "intro_text": str(intro_text or ""),
            "gmt_modified": write_job.gmt_modified.strftime("%Y-%m-%d %H:%M:%S") if write_job.gmt_modified else "",
        }

    @staticmethod
    def _extract_intro_text(text: str) -> str:
        raw = str(text or "").strip()
        if not raw:
            return ""
        match = re.search(r"(?:^|\n)\s*导语\s*(?:\n|$)(.*?)(?=\n\s*(?:[─-]{3,}|第\s*1\s*章|第\s*一\s*章)\s*(?:\n|$))", raw, re.S)
        return match.group(1).strip() if match else ""

    @staticmethod
    def _nullable_str(value) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _nullable_int(value) -> int | None:
        if value in (None, ""):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
