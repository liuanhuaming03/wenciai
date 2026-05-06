from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, String, func
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base


class Step1TaskSplit(Base):
    __tablename__ = "step1_task_split"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("task.id"), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("user_account.id"), nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="init")
    input_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_source_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    outline_source_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    split_result_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    parsed_outline_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    relationship_data_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    outline_analysis_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    split_model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parse_model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    split_chapter_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    split_tags_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reference_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reference_book_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reference_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reference_meta_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    last_split_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_parse_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gmt_create: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    gmt_modified: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )
