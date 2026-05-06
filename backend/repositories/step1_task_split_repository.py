from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.step1_task_split import Step1TaskSplit


class Step1TaskSplitRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, step1_id: str) -> Step1TaskSplit | None:
        return self.db.get(Step1TaskSplit, step1_id)

    def get_by_task_id(self, task_id: int) -> Step1TaskSplit | None:
        stmt = select(Step1TaskSplit).where(Step1TaskSplit.task_id == task_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def upsert(self, entity: Step1TaskSplit) -> Step1TaskSplit:
        self.db.add(entity)
        self.db.flush()
        return entity
