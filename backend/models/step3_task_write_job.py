from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base


class Step3TaskWriteJob(Base):
    __tablename__ = "step3_task_write_job"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("task.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("user_account.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enable_polish: Mapped[int] = mapped_column(nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="init")
    current_stage: Mapped[str | None] = mapped_column(String(128), nullable=True)
    current_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chapter_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completed_chapters: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    selected_draft_chapter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto_follow_draft_chapter: Mapped[int] = mapped_column(nullable=False, default=1)
    framework_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    blueprint_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    chapter_plan_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    generated_novel_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    output_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    novel_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    word_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    gmt_create: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    gmt_modified: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )
