from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.step3_task_chapter_version import Step3TaskChapterVersion


class Step3TaskChapterVersionRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, version_id: int) -> Step3TaskChapterVersion | None:
        return self.db.get(Step3TaskChapterVersion, version_id)

    def list_by_chapter_id(self, chapter_id: int) -> list[Step3TaskChapterVersion]:
        stmt = (
            select(Step3TaskChapterVersion)
            .where(Step3TaskChapterVersion.step3_task_chapter_id == chapter_id)
            .order_by(Step3TaskChapterVersion.gmt_create.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def create(self, **kwargs) -> Step3TaskChapterVersion:
        entity = Step3TaskChapterVersion(**kwargs)
        self.db.add(entity)
        self.db.flush()
        return entity
