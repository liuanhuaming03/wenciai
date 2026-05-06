from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.step3_task_write_job import Step3TaskWriteJob


class Step3TaskWriteJobRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, job_id: str) -> Step3TaskWriteJob | None:
        return self.db.get(Step3TaskWriteJob, job_id)

    def list_by_task_id(self, task_id: int) -> list[Step3TaskWriteJob]:
        stmt = (
            select(Step3TaskWriteJob)
            .where(Step3TaskWriteJob.task_id == task_id)
            .order_by(Step3TaskWriteJob.gmt_modified.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def create(self, **kwargs) -> Step3TaskWriteJob:
        entity = Step3TaskWriteJob(**kwargs)
        self.db.add(entity)
        self.db.flush()
        return entity

    def save(self, entity: Step3TaskWriteJob) -> Step3TaskWriteJob:
        self.db.add(entity)
        self.db.flush()
        return entity
