from __future__ import annotations

from datetime import datetime

from .repository import WorkflowStateRepository


DEFAULT_CURRENT_STEP = "step1_init"
DEFAULT_STATUS = "init"
DEFAULT_STEP2_CURRENT_STEP = "input_outline"
DEFAULT_STEP3_CURRENT_STEP = "step3_writing"


class TaskService:
    def __init__(self, repository: WorkflowStateRepository):
        self.repository = repository

    def list_tasks(self, user_id: str) -> list[dict]:
        return self.repository.list_tasks(user_id)

    def create_task(self, user_id: str, payload: dict) -> dict:
        task_id = str(payload.get("task_id") or payload.get("task_no") or "").strip()
        if not task_id:
            raise ValueError("task_id 不能为空")
        title = str(payload.get("title") or "未命名任务").strip() or "未命名任务"
        entry_step = str(payload.get("entry_step") or "split").strip() or "split"
        current_step_map = {
            "split": "step1_init",
            "adapt": "step2_adapt",
            "write": "step3_writing",
            "intro": "step4_intro",
            "reverse_intro": "reverse_intro",
        }
        current_step = current_step_map.get(entry_step, "step1_init")
        task_record = {
            "task_id": task_id,
            "task_no": task_id,
            "title": title,
            "entry_step": entry_step,
            "task_status": str(payload.get("task_status") or "init"),
            "current_step": current_step,
            "current_step_status": str(payload.get("current_step_status") or "init"),
            "step1_status": "init",
            "step2_status": "init",
            "step3_status": "init",
            "step4_status": "init",
            "source_type": str(payload.get("source") or "manual"),
            "last_summary": str(payload.get("last_summary") or "新建任务"),
            "nickname": str(payload.get("nickname") or ""),
        }
        return self.repository.save_task(user_id, task_record)

    def delete_task(self, user_id: str, task_id: str) -> dict:
        normalized_task_id = str(task_id or "").strip()
        if not normalized_task_id:
            raise ValueError("task_id 不能为空")
        deleted = self.repository.delete_task(user_id, normalized_task_id)
        if not deleted:
            raise FileNotFoundError(f"未找到 task_id={normalized_task_id} 的任务")
        return {"success": True, "task_id": normalized_task_id}


class Step1DraftService:
    def __init__(self, repository: WorkflowStateRepository):
        self.repository = repository

    def save(self, user_id: str, payload: dict) -> dict:
        task_id = str(payload.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("task_id 不能为空")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        current_step = str(payload.get("current_step") or DEFAULT_CURRENT_STEP).strip() or DEFAULT_CURRENT_STEP
        step1_status = self._infer_step1_status(current_step)

        draft_record = {
            "step1_id": f"step1_{task_id}",
            "task_id": task_id,
            "title": str(payload.get("title") or "").strip() or "未命名任务",
            "current_step": current_step,
            "input_mode": str(payload.get("input_mode") or "").strip(),
            "raw_source_text": str(payload.get("raw_source_text") or ""),
            "outline_source_text": str(payload.get("outline_source_text") or ""),
            "split_result_text": str(payload.get("split_result_text") or ""),
            "parsed_outline_json": payload.get("parsed_outline_json") or {},
            "relationship_data_json": payload.get("relationship_data_json") or {},
            "outline_analysis_json": payload.get("outline_analysis_json") or {},
            "reference_date": str(payload.get("reference_date") or ""),
            "reference_book_id": str(payload.get("reference_book_id") or ""),
            "reference_title": str(payload.get("reference_title") or ""),
            "reference_meta_json": payload.get("reference_meta_json") or {},
            "gmt_modified": now,
        }
        self.repository.save_step1_draft(user_id, task_id, draft_record)

        task_record = {
            "task_id": task_id,
            "task_no": str(payload.get("task_no") or task_id),
            "title": draft_record["title"],
            "current_step": current_step,
            "current_step_status": step1_status,
            "step1_status": step1_status,
            "step2_status": "init",
            "step3_status": "init",
            "last_summary": self._build_summary(draft_record),
            "gmt_modified": now,
        }
        self.repository.save_task(user_id, task_record)

        return {
            "success": True,
            "task_id": task_id,
            "step1_id": draft_record["step1_id"],
            "gmt_modified": now,
        }

    def load(self, user_id: str, task_id: str) -> dict:
        record = self.repository.load_step1_draft(user_id, task_id)
        if not record:
            raise FileNotFoundError(f"未找到 task_id={task_id} 的第一阶段保存记录")
        return record

    def _infer_step1_status(self, current_step: str) -> str:
        if current_step == "step1_init":
            return "init"
        return "processing"

    def _build_summary(self, draft_record: dict) -> str:
        current_step = str(draft_record.get("current_step") or DEFAULT_CURRENT_STEP)
        if current_step == "step1_parse_done":
            return "已完成解析，可进入改编"
        if current_step == "step1_split_done":
            return "已完成拆解，待解析"
        if current_step == "step1_raw_input":
            return "已录入原文，待拆解"
        if draft_record.get("reference_title"):
            return "已载入历史爆款参考，可继续解析"
        return "尚未开始第一阶段处理"


class Step2DraftService:
    def __init__(self, repository: WorkflowStateRepository):
        self.repository = repository

    def save(self, user_id: str, payload: dict) -> dict:
        task_id = str(payload.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("task_id 不能为空")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        current_step = str(payload.get("current_step") or DEFAULT_STEP2_CURRENT_STEP).strip() or DEFAULT_STEP2_CURRENT_STEP
        step2_status = self._infer_step2_status(payload, current_step)

        draft_record = {
            "step2_id": f"step2_{task_id}",
            "task_id": task_id,
            "title": str(payload.get("title") or "").strip() or "未命名任务",
            "current_step": current_step,
            "selected_worldview": str(payload.get("selected_worldview") or "").strip(),
            "selected_genre": str(payload.get("selected_genre") or "").strip(),
            "selected_core_scene": str(payload.get("selected_core_scene") or "").strip(),
            "target_audience": str(payload.get("target_audience") or "").strip(),
            "adaptation_requirement": str(payload.get("adaptation_requirement") or "").strip(),
            "core_hook_requirement": str(payload.get("core_hook_requirement") or "").strip(),
            "hot_topic_requirement": str(payload.get("hot_topic_requirement") or "").strip(),
            "kept_original_worldview": bool(payload.get("kept_original_worldview", False)),
            "kept_original_genre": bool(payload.get("kept_original_genre", False)),
            "kept_original_scene": bool(payload.get("kept_original_scene", False)),
            "kept_original_characters": bool(payload.get("kept_original_characters", False)),
            "input_outline_text": str(payload.get("input_outline_text") or ""),
            "parsed_outline_json": payload.get("parsed_outline_json") or {},
            "relationship_data_json": payload.get("relationship_data_json") or {},
            "outline_analysis_json": payload.get("outline_analysis_json") or {},
            "matched_scenes_json": payload.get("matched_scenes_json") or {},
            "original_characters_text": str(payload.get("original_characters_text") or ""),
            "ai_generated_characters_text": str(payload.get("ai_generated_characters_text") or ""),
            "new_outline_draft_text": str(payload.get("new_outline_draft_text") or ""),
            "output_outline_text": str(payload.get("output_outline_text") or ""),
            "gmt_modified": now,
        }
        self.repository.save_step2_draft(user_id, task_id, draft_record)

        task_record = {
            "task_id": task_id,
            "task_no": str(payload.get("task_no") or task_id),
            "title": draft_record["title"],
            "current_step": "step2",
            "current_step_status": step2_status,
            "step1_status": str(payload.get("step1_status") or "completed"),
            "step2_status": step2_status,
            "step3_status": str(payload.get("step3_status") or "init"),
            "last_summary": self._build_summary(draft_record),
            "gmt_modified": now,
        }
        self.repository.save_task(user_id, task_record)

        return {
            "success": True,
            "task_id": task_id,
            "step2_id": draft_record["step2_id"],
            "gmt_modified": now,
        }

    def load(self, user_id: str, task_id: str) -> dict:
        record = self.repository.load_step2_draft(user_id, task_id)
        if not record:
            raise FileNotFoundError(f"未找到 task_id={task_id} 的第二阶段保存记录")
        return record

    def _infer_step2_status(self, payload: dict, current_step: str) -> str:
        if str(payload.get("output_outline_text") or "").strip():
            return "completed"
        if current_step == DEFAULT_STEP2_CURRENT_STEP:
            return "init"
        return "processing"

    def _build_summary(self, draft_record: dict) -> str:
        if draft_record.get("output_outline_text"):
            return "已生成新大纲，可进入正文生成"
        if draft_record.get("ai_generated_characters_text") or draft_record.get("original_characters_text"):
            return "已完成人物设定，待生成新大纲"
        if draft_record.get("selected_worldview") and draft_record.get("selected_genre"):
            return "已完成改编设定，待确认人物方案"
        return "尚未开始第二阶段处理"


class Step3DraftService:
    def __init__(self, repository: WorkflowStateRepository):
        self.repository = repository

    def save(self, user_id: str, payload: dict) -> dict:
        task_id = str(payload.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("task_id 不能为空")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        current_step = str(payload.get("current_step") or DEFAULT_STEP3_CURRENT_STEP).strip() or DEFAULT_STEP3_CURRENT_STEP
        step3_status = self._infer_step3_status(payload)
        intro_text = str(payload.get("intro_text") or "").strip()
        generated_novel = dict(payload.get("generated_novel") or {})
        if intro_text:
            generated_novel["intro_text"] = intro_text

        draft_record = {
            "step3_id": f"step3_{task_id}",
            "task_id": task_id,
            "title": str(payload.get("title") or "").strip() or "未命名任务",
            "current_step": current_step,
            "framework_text": str(payload.get("framework_text") or ""),
            "novel_title": str(payload.get("novel_title") or "").strip(),
            "model": str(payload.get("model") or "").strip(),
            "write_job_id": str(payload.get("write_job_id") or "").strip(),
            "write_job_status": str(payload.get("write_job_status") or "").strip(),
            "current_stage": str(payload.get("current_stage") or "").strip(),
            "current_chapter": payload.get("current_chapter"),
            "chapter_count": payload.get("chapter_count"),
            "completed_chapters": payload.get("completed_chapters"),
            "selected_draft_chapter": payload.get("selected_draft_chapter"),
            "auto_follow_draft_chapter": bool(payload.get("auto_follow_draft_chapter", True)),
            "blueprint": {},
            "chapter_plan": payload.get("chapter_plan") or [],
            "generated_novel": generated_novel,
            "chapter_drafts": payload.get("chapter_drafts") or [],
            "novel_text": str(payload.get("novel_text") or ""),
            "output_path": str(payload.get("output_path") or ""),
            "intro_text": intro_text,
            "gmt_modified": now,
        }
        self.repository.save_step3_draft(user_id, task_id, draft_record)

        task_record = {
            "task_id": task_id,
            "task_no": str(payload.get("task_no") or task_id),
            "title": draft_record["title"],
            "current_step": "step3",
            "current_step_status": step3_status,
            "step1_status": str(payload.get("step1_status") or "completed"),
            "step2_status": str(payload.get("step2_status") or "completed"),
            "step3_status": step3_status,
            "last_summary": self._build_summary(draft_record),
            "gmt_modified": now,
        }
        self.repository.save_task(user_id, task_record)

        return {
            "success": True,
            "task_id": task_id,
            "step3_id": draft_record["step3_id"],
            "gmt_modified": now,
        }

    def load(self, user_id: str, task_id: str) -> dict:
        record = self.repository.load_step3_draft(user_id, task_id)
        if not record:
            raise FileNotFoundError(f"未找到 task_id={task_id} 的第三阶段保存记录")
        return record

    def _infer_step3_status(self, payload: dict) -> str:
        write_status = str(payload.get("write_job_status") or "").strip().lower()
        if write_status in {"completed", "done", "success"}:
            return "completed"
        if write_status in {"failed", "error"}:
            return "failed"
        if self._has_completed_full_novel(payload):
            return "completed"
        if write_status in {"queued", "running", "processing"}:
            return "processing"
        return "init"

    def _build_summary(self, draft_record: dict) -> str:
        completed = int(draft_record.get("completed_chapters") or 0)
        total = int(draft_record.get("chapter_count") or 0)
        write_status = str(draft_record.get("write_job_status") or "").strip().lower()
        if self._has_completed_full_novel(draft_record):
            return "已生成完整正文，可继续校对和导出"
        if write_status in {"queued", "running", "processing"} and total > 0:
            return f"正在生成正文，已完成 {completed} / {total} 章"
        if draft_record.get("framework_text"):
            return "已准备最终框架，待开始正文生成"
        return "尚未开始第三阶段处理"

    @staticmethod
    def _has_completed_full_novel(payload: dict) -> bool:
        novel_text = str(payload.get("novel_text") or "").strip()
        if not novel_text:
            return False

        total = int(payload.get("chapter_count") or 0)
        completed = int(payload.get("completed_chapters") or 0)
        if total > 0:
            return completed >= total

        return not str(payload.get("write_job_id") or "").strip()


class Step4DraftService:
    def __init__(self, repository: WorkflowStateRepository):
        self.repository = repository

    def save(self, user_id: str, payload: dict) -> dict:
        task_id = str(payload.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("task_id 不能为空")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        current_step = str(payload.get("current_step") or "step4_init").strip() or "step4_init"
        step4_status = self._infer_step4_status(payload)

        draft_record = {
            "step4_id": f"step4_{task_id}",
            "task_id": task_id,
            "title": str(payload.get("title") or "").strip() or "未命名任务",
            "current_step": current_step,
            "original_intro_text": str(payload.get("original_intro_text") or ""),
            "edited_intro_text": str(payload.get("edited_intro_text") or ""),
            "edit_state_json": payload.get("edit_state_json") or {},
            "gmt_modified": now,
        }
        self.repository.save_step4_draft(user_id, task_id, draft_record)

        task_record = {
            "task_id": task_id,
            "task_no": str(payload.get("task_no") or task_id),
            "title": draft_record["title"],
            "current_step": "step4",
            "current_step_status": step4_status,
            "step1_status": str(payload.get("step1_status") or "completed"),
            "step2_status": str(payload.get("step2_status") or "completed"),
            "step3_status": str(payload.get("step3_status") or "completed"),
            "step4_status": step4_status,
            "last_summary": self._build_summary(draft_record),
            "gmt_modified": now,
        }
        self.repository.save_task(user_id, task_record)

        return {
            "success": True,
            "task_id": task_id,
            "step4_id": draft_record["step4_id"],
            "gmt_modified": now,
        }

    def load(self, user_id: str, task_id: str) -> dict:
        record = self.repository.load_step4_draft(user_id, task_id)
        if not record:
            raise FileNotFoundError(f"未找到 task_id={task_id} 的第四阶段保存记录")
        return record

    def _infer_step4_status(self, payload: dict) -> str:
        if str(payload.get("edited_intro_text") or "").strip():
            return "completed"
        if payload.get("edit_state_json") and isinstance(payload["edit_state_json"], dict):
            if payload["edit_state_json"].get("final_result"):
                return "completed"
        return "init"

    def _build_summary(self, draft_record: dict) -> str:
        if draft_record.get("edited_intro_text"):
            return "已完成导语编辑优化"
        if draft_record.get("edit_state_json"):
            return "导语编辑进行中"
        return "尚未开始导语编辑"
