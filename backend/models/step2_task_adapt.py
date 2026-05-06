from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, JSON, String, func
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.base import Base


class Step2TaskAdapt(Base):
    __tablename__ = "step2_task_adapt"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("task.id"), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("user_account.id"), nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="init")
    selected_worldview: Mapped[str | None] = mapped_column(String(64), nullable=True)
    selected_genre: Mapped[str | None] = mapped_column(String(64), nullable=True)
    selected_core_scene: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_audience: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kept_original_worldview: Mapped[int] = mapped_column(nullable=False, default=0)
    kept_original_genre: Mapped[int] = mapped_column(nullable=False, default=0)
    kept_original_scene: Mapped[int] = mapped_column(nullable=False, default=0)
    kept_original_characters: Mapped[int] = mapped_column(nullable=False, default=0)
    input_outline_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    parsed_outline_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    relationship_data_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    outline_analysis_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    matched_scenes_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    original_characters_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    ai_generated_characters_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    new_outline_draft_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    output_outline_text: Mapped[str | None] = mapped_column(LONGTEXT, nullable=True)
    gmt_create: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    gmt_modified: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )
