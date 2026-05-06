from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.step3_task_chapter import Step3TaskChapter


class Step3TaskChapterRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, chapter_id: int) -> Step3TaskChapter | None:
        return self.db.get(Step3TaskChapter, chapter_id)

    def get_by_task_and_no(self, task_id: int, chapter_no: int) -> Step3TaskChapter | None:
        stmt = select(Step3TaskChapter).where(
            Step3TaskChapter.task_id == task_id,
            Step3TaskChapter.chapter_no == chapter_no,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_task_id(self, task_id: int) -> list[Step3TaskChapter]:
        stmt = (
            select(Step3TaskChapter)
            .where(Step3TaskChapter.task_id == task_id)
            .order_by(Step3TaskChapter.chapter_no.asc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def create(self, **kwargs) -> Step3TaskChapter:
        entity = Step3TaskChapter(**kwargs)
        self.db.add(entity)
        self.db.flush()
        return entity

    def save(self, entity: Step3TaskChapter) -> Step3TaskChapter:
        self.db.add(entity)
        self.db.flush()
        return entity
