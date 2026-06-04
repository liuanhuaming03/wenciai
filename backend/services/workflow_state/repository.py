from __future__ import annotations

from typing import Protocol


class WorkflowStateRepository(Protocol):
    def list_tasks(self, user_id: str) -> list[dict]:
        ...

    def save_task(self, user_id: str, task_data: dict) -> dict:
        ...

    def delete_task(self, user_id: str, task_id: str) -> bool:
        ...

    def save_step1_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        ...

    def load_step1_draft(self, user_id: str, task_id: str) -> dict | None:
        ...

    def save_step2_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        ...

    def load_step2_draft(self, user_id: str, task_id: str) -> dict | None:
        ...

    def save_step3_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        ...

    def load_step3_draft(self, user_id: str, task_id: str) -> dict | None:
        ...

    def save_step4_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        ...

    def load_step4_draft(self, user_id: str, task_id: str) -> dict | None:
        ...
