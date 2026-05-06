from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base


class Step3TaskChapterVersion(Base):
    __tablename__ = "step3_task_chapter_version"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    step3_task_chapter_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("step3_task_chapter.id"), nullable=False
    )
    version_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    operator_user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("user_account.id"), nullable=True)
    gmt_create: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
