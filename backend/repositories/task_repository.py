from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.task import Task


class TaskRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, task_id: int) -> Task | None:
        return self.db.get(Task, task_id)

    def get_by_task_no(self, task_no: str) -> Task | None:
        stmt = select(Task).where(Task.task_no == task_no)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_user_id(self, user_id: int) -> list[Task]:
        stmt = (
            select(Task)
            .where(Task.user_id == user_id, Task.is_deleted == 0)
            .order_by(Task.gmt_modified.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def create(self, **kwargs) -> Task:
        entity = Task(**kwargs)
        self.db.add(entity)
        self.db.flush()
        return entity

    def save(self, entity: Task) -> Task:
        self.db.add(entity)
        self.db.flush()
        return entity
