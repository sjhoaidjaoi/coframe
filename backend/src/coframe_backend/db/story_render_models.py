"""Immutable StoryRenderPlan executions and artifact traceability."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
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


class StoryRenderRun(Base):
    __tablename__ = "story_render_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','FAILED','WITHDRAWN')",
            name="story_render_run_status",
        ),
        Index("ix_story_render_scope_created", "scope_id", "created_at"),
        Index("ix_story_render_storyopt", "storyopt_run_id", "created_at"),
        Index("ix_story_render_plan", "plan_id"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("media_scopes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    task_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(),
        ForeignKey("media_tasks.id", ondelete="RESTRICT"),
    )
    storyopt_run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("storyopt_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    plan_id: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    plan_sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    plan_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    output_profile: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    authorization_snapshot: Mapped[list[dict[str, object]]] = mapped_column(
        JSON,
        nullable=False,
    )
    output_object_key: Mapped[str | None] = mapped_column(String(512))
    output_sha256: Mapped[bytes | None] = mapped_column(SHA256Binary())
    output_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    validation_json: Mapped[dict[str, object] | None] = mapped_column(JSON)
    timings_json: Mapped[dict[str, object]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_summary: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6,
        nullable=False,
        default=utc_now_naive,
    )
    completed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)


__all__ = ["StoryRenderRun"]
