from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base


class Task(Base):
    __tablename__ = "task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_no: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("user_account.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    task_status: Mapped[str] = mapped_column(String(32), nullable=False, default="init")
    current_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_step_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    step1_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default="init")
    step2_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default="init")
    step3_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default="init")
    step4_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default="init")
    step1_modified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    step2_modified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    step3_modified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_operator_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_archived: Mapped[int] = mapped_column(nullable=False, default=0)
    is_deleted: Mapped[int] = mapped_column(nullable=False, default=0)
    gmt_create: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    gmt_modified: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )
