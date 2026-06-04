from __future__ import annotations

import json
from pathlib import Path


class FileWorkflowStateRepository:
    def __init__(self, base_dir: Path | str):
        self.base_dir = Path(base_dir)

    def list_tasks(self, user_id: str) -> list[dict]:
        task_dir = self._task_dir(user_id)
        if not task_dir.exists():
            return []
        items: list[dict] = []
        for path in task_dir.glob("*.json"):
            with path.open("r", encoding="utf-8") as f:
                items.append(json.load(f))
        items.sort(key=lambda item: item.get("gmt_modified", ""), reverse=True)
        return items

    def save_task(self, user_id: str, task_data: dict) -> dict:
        path = self._task_path(user_id, str(task_data["task_id"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(task_data, f, ensure_ascii=False, indent=2)
        return task_data

    def delete_task(self, user_id: str, task_id: str) -> bool:
        deleted = False
        for path in [
            self._task_path(user_id, task_id),
            self._step1_path(user_id, task_id),
            self._step2_path(user_id, task_id),
            self._step3_path(user_id, task_id),
            self._step4_path(user_id, task_id),
        ]:
            if path.exists():
                path.unlink()
                deleted = True
        return deleted

    def save_step1_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        path = self._step1_path(user_id, task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(draft_data, f, ensure_ascii=False, indent=2)
        return draft_data

    def load_step1_draft(self, user_id: str, task_id: str) -> dict | None:
        path = self._step1_path(user_id, task_id)
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def save_step2_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        path = self._step2_path(user_id, task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(draft_data, f, ensure_ascii=False, indent=2)
        return draft_data

    def load_step2_draft(self, user_id: str, task_id: str) -> dict | None:
        path = self._step2_path(user_id, task_id)
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def save_step3_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        path = self._step3_path(user_id, task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(draft_data, f, ensure_ascii=False, indent=2)
        return draft_data

    def load_step3_draft(self, user_id: str, task_id: str) -> dict | None:
        path = self._step3_path(user_id, task_id)
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _user_dir(self, user_id: str) -> Path:
        return self.base_dir / user_id

    def _task_dir(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "tasks"

    def _step1_dir(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "step1"

    def _step2_dir(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "step2"

    def _step3_dir(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "step3"

    def _step4_dir(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "step4"

    def _task_path(self, user_id: str, task_id: str) -> Path:
        return self._task_dir(user_id) / f"{task_id}.json"

    def _step1_path(self, user_id: str, task_id: str) -> Path:
        return self._step1_dir(user_id) / f"{task_id}.json"

    def _step2_path(self, user_id: str, task_id: str) -> Path:
        return self._step2_dir(user_id) / f"{task_id}.json"

    def _step3_path(self, user_id: str, task_id: str) -> Path:
        return self._step3_dir(user_id) / f"{task_id}.json"

    def _step4_path(self, user_id: str, task_id: str) -> Path:
        return self._step4_dir(user_id) / f"{task_id}.json"

    def save_step4_draft(self, user_id: str, task_id: str, draft_data: dict) -> dict:
        path = self._step4_path(user_id, task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(draft_data, f, ensure_ascii=False, indent=2)
        return draft_data

    def load_step4_draft(self, user_id: str, task_id: str) -> dict | None:
        path = self._step4_path(user_id, task_id)
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
