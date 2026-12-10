"""Persistent end-to-end automatic edit coordination state."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from uuid6 import uuid7

from coframe_backend.db.base import Base, utc_now_naive
from coframe_backend.db.types import SHA256Binary, UUIDBinary

MYSQL_DATETIME_6 = DateTime().with_variant(DATETIME(fsp=6), "mysql")


class AutoEditRun(Base):
    __tablename__ = "auto_edit_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','INFEASIBLE','FAILED','CANCELLED','WITHDRAWN')",
            name="auto_edit_run_status",
        ),
        CheckConstraint(
            "stage IN ('ANALYSIS','ALIGNMENT','EVENT_GRAPH','STORY_OPT',"
            "'RENDER','COMPLETE','FAILED')",
            name="auto_edit_run_stage",
        ),
        Index("ix_auto_edit_scope_created", "scope_id", "created_at"),
        Index("ix_auto_edit_task", "task_id"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("media_scopes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    task_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("media_tasks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    prompt: Mapped[str] = mapped_column(String(4000), nullable=False)
    asset_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    requested_music_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    input_digest: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False)
    progress: Mapped[int] = mapped_column(nullable=False, default=0)
    analysis_task_ids: Mapped[dict[str, object]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    analysis_run_ids: Mapped[dict[str, object]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    alignment_task_id: Mapped[UUID | None] = mapped_column(UUIDBinary())
    alignment_run_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(),
        ForeignKey("alignment_runs.id", ondelete="RESTRICT"),
    )
    eventgraph_task_id: Mapped[UUID | None] = mapped_column(UUIDBinary())
    eventgraph_run_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="RESTRICT"),
    )
    storyopt_task_id: Mapped[UUID | None] = mapped_column(UUIDBinary())
    storyopt_run_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(),
        ForeignKey("storyopt_runs.id", ondelete="RESTRICT"),
    )
    render_task_id: Mapped[UUID | None] = mapped_column(UUIDBinary())
    render_run_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(),
        ForeignKey("story_render_runs.id", ondelete="RESTRICT"),
    )
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_summary: Mapped[str | None] = mapped_column(String(500))
    timings_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6,
        nullable=False,
        default=utc_now_naive,
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6,
        nullable=False,
        default=utc_now_naive,
    )
    completed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)


__all__ = ["AutoEditRun"]
