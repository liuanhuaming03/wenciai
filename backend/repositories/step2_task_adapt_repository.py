from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.step2_task_adapt import Step2TaskAdapt


class Step2TaskAdaptRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, step2_id: str) -> Step2TaskAdapt | None:
        return self.db.get(Step2TaskAdapt, step2_id)

    def get_by_task_id(self, task_id: int) -> Step2TaskAdapt | None:
        stmt = select(Step2TaskAdapt).where(Step2TaskAdapt.task_id == task_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def upsert(self, entity: Step2TaskAdapt) -> Step2TaskAdapt:
        self.db.add(entity)
        self.db.flush()
        return entity
