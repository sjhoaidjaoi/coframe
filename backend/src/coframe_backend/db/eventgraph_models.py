"""Phase 05 EventGraph persistence models."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    SmallInteger,
    String,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from uuid6 import uuid7

from coframe_backend.db.base import Base, utc_now_naive
from coframe_backend.db.types import SHA256Binary, UUIDBinary

MYSQL_DATETIME_6 = DateTime().with_variant(DATETIME(fsp=6), "mysql")


class EventGraphRun(Base):
    __tablename__ = "event_graph_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OK','PARTIAL','CONSTRAINT_CONFLICT',"
            "'PAIR_BUDGET_EXCEEDED','FAILED','WITHDRAWN')",
            name="event_graph_run_status",
        ),
        Index("ix_event_graph_runs_scope_created", "scope_id", "created_at"),
        Index("ix_event_graph_runs_alignment", "alignment_run_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    task_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(), ForeignKey("media_tasks.id", ondelete="RESTRICT")
    )
    alignment_run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("alignment_runs.id", ondelete="RESTRICT"), nullable=False
    )
    prior_graph_run_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(), ForeignKey("event_graph_runs.id", ondelete="RESTRICT")
    )
    schema_version: Mapped[str] = mapped_column(String(48), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(64), nullable=False)
    config_sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    input_digest: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    result_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    authorization_snapshot: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    completed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)


class EventGraphInput(Base):
    __tablename__ = "event_graph_inputs"

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    asset_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_assets.id", ondelete="RESTRICT"), primary_key=True
    )
    analysis_run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("analysis_runs.id", ondelete="RESTRICT"), nullable=False
    )
    feature_bundle_digest: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    authorization_snapshot: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    feature_version_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)


class EventGraphInputDependency(Base):
    __tablename__ = "event_graph_input_dependencies"

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    feature_version_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("analysis_feature_versions.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    authorization_grant_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("analysis_grants.id", ondelete="RESTRICT"), primary_key=True
    )


class EventGraphEvent(Base):
    __tablename__ = "event_graph_events"

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    time_status: Mapped[str] = mapped_column(String(16), nullable=False)
    core_start_ref_us: Mapped[int | None] = mapped_column(BigInteger)
    core_end_ref_us: Mapped[int | None] = mapped_column(BigInteger)
    creative_score: Mapped[float] = mapped_column(Float, nullable=False)
    user_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)


class EventGraphNode(Base):
    __tablename__ = "event_graph_nodes"

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    node_id: Mapped[str] = mapped_column(String(240), primary_key=True)
    node_type: Mapped[str] = mapped_column(String(24), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(240))
    event_id: Mapped[str | None] = mapped_column(String(64))
    label: Mapped[str | None] = mapped_column(String(200))
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)


class EventGraphEdge(Base):
    __tablename__ = "event_graph_edges"
    __table_args__ = (
        Index("ix_event_graph_edges_source", "run_id", "source_node_id", "relation"),
        Index("ix_event_graph_edges_target", "run_id", "target_node_id", "relation"),
    )

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    edge_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_node_id: Mapped[str] = mapped_column(String(240), nullable=False)
    target_node_id: Mapped[str] = mapped_column(String(240), nullable=False)
    relation: Mapped[str] = mapped_column(String(32), nullable=False)
    score_raw: Mapped[float] = mapped_column(Float, nullable=False)
    user_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)


class EventGraphAssessment(Base):
    __tablename__ = "event_graph_assessments"
    __table_args__ = (Index("ix_event_graph_assessments_status", "run_id", "status"),)

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    assessment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_candidate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_candidate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    score_raw: Mapped[float] = mapped_column(Float, nullable=False)
    support_groups: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)


class EventGraphEdgeEvidence(Base):
    __tablename__ = "event_graph_edge_evidence"
    __table_args__ = (Index("ix_event_graph_evidence_kind", "run_id", "kind"),)

    run_id: Mapped[UUID] = mapped_column(
        UUIDBinary(),
        ForeignKey("event_graph_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    edge_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    score_raw: Mapped[float] = mapped_column(Float, nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)
    source_ref: Mapped[str] = mapped_column(String(240), nullable=False)
    reason: Mapped[str] = mapped_column(String(160), nullable=False)


__all__ = [
    "EventGraphAssessment",
    "EventGraphEdge",
    "EventGraphEdgeEvidence",
    "EventGraphEvent",
    "EventGraphInput",
    "EventGraphInputDependency",
    "EventGraphNode",
    "EventGraphRun",
]
