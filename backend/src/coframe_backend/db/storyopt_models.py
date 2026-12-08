"""Immutable StoryOpt runs and dependency projection."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from uuid6 import uuid7

from coframe_backend.db.base import Base, utc_now_naive
from coframe_backend.db.types import SHA256Binary, UUIDBinary

MYSQL_DATETIME_6 = DateTime().with_variant(DATETIME(fsp=6), "mysql")


class StoryOptRun(Base):
    __tablename__ = "storyopt_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('FEASIBLE','INFEASIBLE','UNKNOWN','INVALID',"
            "'FAILED','WITHDRAWN')",
            name="storyopt_run_status",
        ),
        Index("ix_storyopt_runs_scope_created", "scope_id", "created_at"),
        Index("ix_storyopt_runs_graph", "graph_run_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    task_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(), ForeignKey("media_tasks.id", ondelete="RESTRICT")
    )
    graph_run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(64), nullable=False)
    config_sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    input_digest: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    result_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    authorization_snapshot: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    completed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)


class StoryOptDependency(Base):
    __tablename__ = "storyopt_dependencies"

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("storyopt_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    dependency_type: Mapped[str] = mapped_column(
        String(32), primary_key=True
    )
    dependency_id: Mapped[str] = mapped_column(
        String(240), primary_key=True
    )
    dependency_digest: Mapped[bytes] = mapped_column(
        SHA256Binary(), nullable=False
    )
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)


class StoryOptTimelineClip(Base):
    __tablename__ = "storyopt_timeline_clips"
    __table_args__ = (
        Index("ix_storyopt_clips_order", "run_id", "ordinal"),
        CheckConstraint("ordinal >= 0", name="storyopt_clip_order_nonnegative"),
        CheckConstraint(
            "source_end_us > source_start_us",
            name="storyopt_clip_source_range",
        ),
        CheckConstraint(
            "output_end_us > output_start_us",
            name="storyopt_clip_output_range",
        ),
    )

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("storyopt_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    clip_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    ordinal: Mapped[int] = mapped_column(BigInteger, nullable=False)
    candidate_id: Mapped[str] = mapped_column(String(160), nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(64))
    asset_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False
    )
    source_sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    source_start_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_end_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    output_start_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    output_end_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)


__all__ = [
    "StoryOptDependency",
    "StoryOptRun",
    "StoryOptTimelineClip",
]
