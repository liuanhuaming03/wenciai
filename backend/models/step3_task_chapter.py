from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base


class Step3TaskChapter(Base):
    __tablename__ = "step3_task_chapter"
    __table_args__ = (UniqueConstraint("task_id", "chapter_no", name="uk_task_chapter_no"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("task.id"), nullable=False)
    step3_task_write_job_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("step3_task_write_job.id"), nullable=False
    )
    chapter_no: Mapped[int] = mapped_column(Integer, nullable=False)
    chapter_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    plot: Mapped[str | None] = mapped_column(Text, nullable=True)
    emotion: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hook: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="init")
    budget: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_draft_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    user_final_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    summary_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    scene_card_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    word_count_ai: Mapped[int | None] = mapped_column(Integer, nullable=True)
    word_count_final: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gmt_create: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    gmt_modified: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )
