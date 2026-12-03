"""CoFrame database models."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from uuid6 import uuid7

from coframe_backend.db.base import Base, utc_now_naive
from coframe_backend.db.types import SHA256Binary, UUIDBinary

MYSQL_DATETIME_6 = DateTime().with_variant(DATETIME(fsp=6), "mysql")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE','PENDING','LOCKED','DELETING','DELETED')",
            name="user_status_values",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    __table_args__ = (Index("ix_worker_heartbeats_status_last_seen_at", "status", "last_seen_at"),)

    worker_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="IDLE")
    app_version: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MediaScope(Base):
    __tablename__ = "media_scopes"
    __table_args__ = (
        CheckConstraint(
            "environment IN ('development','test')",
            name="media_scope_environment_values",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )


class MediaTask(Base):
    __tablename__ = "media_tasks"
    __table_args__ = (
        Index("uq_media_tasks_scope_identity", "scope_id", "idempotency_key", unique=True),
        Index("ix_media_tasks_claim", "scope_id", "state", "available_at", "priority"),
        Index("ix_media_tasks_expiry", "scope_id", "state", "lease_expires_at"),
        Index("ix_media_tasks_scope_created", "scope_id", "created_at"),
        CheckConstraint(
            "state IN ('QUEUED','RUNNING','VALIDATING','RETRY_WAIT',"
            "'CANCELLING','CANCELLED','SUCCEEDED','FAILED')",
            name="state_values",
        ),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
        CheckConstraint("attempt >= 0 AND max_retries BETWEEN 0 AND 4", name="attempt_limits"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(40))
    task_type: Mapped[str] = mapped_column(String(32))
    input_json: Mapped[dict[str, object]] = mapped_column(JSON)
    source_identity: Mapped[list[str]] = mapped_column(JSON)
    idempotency_key: Mapped[bytes] = mapped_column(SHA256Binary())
    priority: Mapped[int] = mapped_column(SmallInteger)
    state: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(24))
    progress: Mapped[int | None] = mapped_column(SmallInteger)
    attempt: Mapped[int] = mapped_column(Integer)
    event_sequence: Mapped[int] = mapped_column(Integer)
    max_retries: Mapped[int] = mapped_column(SmallInteger)
    available_at: Mapped[datetime] = mapped_column(MYSQL_DATETIME_6)
    worker_id: Mapped[str | None] = mapped_column(String(160))
    lease_expires_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)
    cancel_requested: Mapped[bool] = mapped_column(Boolean)
    result_id: Mapped[UUID | None] = mapped_column(UUIDBinary())
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(MYSQL_DATETIME_6)
    started_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)
    updated_at: Mapped[datetime] = mapped_column(MYSQL_DATETIME_6)
    completed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)


class MediaTaskEvent(Base):
    __tablename__ = "media_task_events"

    task_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_tasks.id", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt: Mapped[int] = mapped_column(Integer)
    worker_id: Mapped[str | None] = mapped_column(String(160))
    state: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(24))
    progress: Mapped[int | None] = mapped_column(SmallInteger)
    error_code: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(MYSQL_DATETIME_6)


class MediaTaskDependency(Base):
    __tablename__ = "media_task_dependencies"

    task_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_tasks.id", ondelete="CASCADE"), primary_key=True
    )
    prerequisite_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_tasks.id", ondelete="RESTRICT"), primary_key=True
    )


class StorageObject(Base):
    __tablename__ = "storage_objects"
    __table_args__ = (
        CheckConstraint("provider = 'LOCAL'", name="storage_object_provider"),
        CheckConstraint("kind = 'ORIGINAL'", name="storage_object_kind"),
        CheckConstraint(
            "state IN ('COMMITTED','TAINTED','DELETING','DELETED')",
            name="storage_object_state_values",
        ),
        Index(
            "uq_storage_objects_scope_object_key",
            "scope_id",
            "object_key",
            unique=True,
        ),
        Index(
            "uq_storage_objects_scope_sha_kind",
            "scope_id",
            "sha256",
            "kind",
            unique=True,
        ),
        Index("ix_storage_objects_scope_kind_state", "scope_id", "kind", "state"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="LOCAL")
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="ORIGINAL")
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="COMMITTED")
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    committed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint("kind = 'VIDEO'", name="media_asset_kind"),
        CheckConstraint(
            "source_class IN ('AUTHORIZED_REAL','SYNTHETIC','DERIVED')",
            name="media_asset_sample_class",
        ),
        CheckConstraint("status IN ('READY','QUARANTINED')", name="media_asset_status"),
        CheckConstraint(
            "validation_status IN "
            "('NOT_VALIDATED','STRUCTURE_VALID','STREAMS_DECODED','FULLY_VALIDATED','FAILED')",
            name="media_asset_validation_status",
        ),
        Index(
            "uq_media_assets_scope_sha_asset_kind",
            "scope_id",
            "sha256",
            "kind",
            unique=True,
        ),
        Index("ix_media_assets_scope_status_created", "scope_id", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    storage_object_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("storage_objects.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="VIDEO")
    source_class: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="READY")
    validation_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="FULLY_VALIDATED"
    )
    sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    container_format: Mapped[str] = mapped_column(String(16), nullable=False)
    derivative_expires_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    authorization_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    retention_policy: Mapped[str] = mapped_column(String(96), nullable=False)
    metadata_version: Mapped[str] = mapped_column(String(32), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_summary: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MediaMetadata(Base):
    __tablename__ = "media_metadata"
    __table_args__ = (
        CheckConstraint("video_stream_count >= 1", name="media_metadata_video_count"),
        CheckConstraint("audio_stream_count >= 0", name="media_metadata_audio_count"),
    )

    asset_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_assets.id", ondelete="RESTRICT"), primary_key=True
    )
    duration_us: Mapped[int | None] = mapped_column(BigInteger)
    video_stream_count: Mapped[int] = mapped_column(Integer, nullable=False)
    audio_stream_count: Mapped[int] = mapped_column(Integer, nullable=False)
    selected_video_stream_index: Mapped[int] = mapped_column(Integer, nullable=False)
    video_codec: Mapped[str] = mapped_column(String(64), nullable=False)
    encoded_width: Mapped[int] = mapped_column(Integer, nullable=False)
    encoded_height: Mapped[int] = mapped_column(Integer, nullable=False)
    display_width: Mapped[int] = mapped_column(Integer, nullable=False)
    display_height: Mapped[int] = mapped_column(Integer, nullable=False)
    rotation_degrees: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    average_frame_rate_num: Mapped[int | None] = mapped_column(Integer)
    average_frame_rate_den: Mapped[int | None] = mapped_column(Integer)
    nominal_frame_rate_num: Mapped[int | None] = mapped_column(Integer)
    nominal_frame_rate_den: Mapped[int | None] = mapped_column(Integer)
    time_base_num: Mapped[int] = mapped_column(Integer, nullable=False)
    time_base_den: Mapped[int] = mapped_column(Integer, nullable=False)
    start_pts: Mapped[int | None] = mapped_column(BigInteger)
    start_time_us: Mapped[int | None] = mapped_column(BigInteger)
    pixel_format: Mapped[str | None] = mapped_column(String(64))
    bit_depth: Mapped[int | None] = mapped_column(SmallInteger)
    color_space: Mapped[str | None] = mapped_column(String(64))
    color_transfer: Mapped[str | None] = mapped_column(String(64))
    color_primaries: Mapped[str | None] = mapped_column(String(64))
    color_range: Mapped[str | None] = mapped_column(String(64))
    hdr_status: Mapped[str] = mapped_column(String(16), nullable=False)
    cadence_status: Mapped[str] = mapped_column(String(40), nullable=False)
    audio_codec: Mapped[str | None] = mapped_column(String(64))
    audio_sample_rate_hz: Mapped[int | None] = mapped_column(Integer)
    audio_channels: Mapped[int | None] = mapped_column(SmallInteger)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    validation_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    probe_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )


class MediaImportRun(Base):
    __tablename__ = "media_import_runs"
    __table_args__ = (
        CheckConstraint(
            "sample_class IN ('AUTHORIZED_REAL','SYNTHETIC','DERIVED')",
            name="media_import_run_sample_class",
        ),
        CheckConstraint(
            "status IN "
            "('STARTED','STAGED','PROBED','VALIDATED','COMMITTED','DUPLICATE','FAILED','EXCLUDED')",
            name="media_import_run_status",
        ),
        CheckConstraint(
            "validation_status IN "
            "('NOT_VALIDATED','STRUCTURE_VALID','STREAMS_DECODED','FULLY_VALIDATED','FAILED')",
            name="media_import_run_validation_status",
        ),
        Index("ix_media_import_runs_scope_created", "scope_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    asset_id: Mapped[UUID | None] = mapped_column(
        UUIDBinary(), ForeignKey("media_assets.id", ondelete="RESTRICT")
    )
    sample_class: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="STARTED")
    validation_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="NOT_VALIDATED"
    )
    source_display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[bytes | None] = mapped_column(SHA256Binary())
    authorization_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    retention_policy: Mapped[str] = mapped_column(String(96), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_summary: Mapped[str | None] = mapped_column(String(1000))
    timings_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )


class MediaDerivative(Base):
    __tablename__ = "media_derivatives"
    __table_args__ = (Index("uq_derivative_asset_cache", "asset_id", "cache_hash", unique=True),)
    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    asset_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False
    )
    cache_hash: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    profile: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    result: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, default=utc_now_naive, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, default=utc_now_naive, onupdate=utc_now_naive, nullable=False
    )
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class EditPlanRecord(Base):
    __tablename__ = "edit_plans"
    __table_args__ = (
        Index(
            "uq_edit_plans_scope_plan_version", "scope_id", "plan_id", "plan_version", unique=True
        ),
        Index("ix_edit_plans_scope_created", "scope_id", "created_at"),
        CheckConstraint("plan_version >= 1", name="edit_plan_version_positive"),
        CheckConstraint("total_duration_us > 0", name="edit_plan_duration_positive"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    plan_id: Mapped[UUID] = mapped_column(UUIDBinary(), nullable=False)
    plan_version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(40), nullable=False)
    plan_hash: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    document_hash: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    total_duration_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    output_profile: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    plan_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    source_authorization_refs: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )


class RenderRun(Base):
    __tablename__ = "render_runs"
    __table_args__ = (
        Index("uq_render_runs_scope_cache", "scope_id", "cache_key", unique=True),
        Index("ix_render_runs_plan_created", "plan_record_id", "created_at"),
        CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','FAILED')",
            name="render_run_status_values",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    scope_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_scopes.id", ondelete="RESTRICT"), nullable=False
    )
    plan_record_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("edit_plans.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    output_profile: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    plan_hash: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    cache_key: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    output_sha256: Mapped[bytes | None] = mapped_column(SHA256Binary())
    output_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    output_object_key: Mapped[str | None] = mapped_column(String(500))
    color_status: Mapped[str] = mapped_column(String(16), nullable=False)
    color_assumption: Mapped[str] = mapped_column(String(255), nullable=False)
    validation_json: Mapped[dict[str, object] | None] = mapped_column(JSON)
    mappings_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    timings_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_summary: Mapped[str | None] = mapped_column(String(1000))
    started_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    completed_at: Mapped[datetime | None] = mapped_column(MYSQL_DATETIME_6)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class RenderClipMapping(Base):
    __tablename__ = "render_clip_mappings"
    __table_args__ = (
        Index("uq_render_clip_mapping_order", "render_id", "ordinal", unique=True),
        Index("ix_render_clip_mapping_asset", "original_asset_id"),
        CheckConstraint("ordinal >= 0", name="render_mapping_order_nonnegative"),
        CheckConstraint("output_start_frame >= 0", name="render_mapping_frame_nonnegative"),
        CheckConstraint("output_end_frame > output_start_frame", name="render_mapping_frame_range"),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    render_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("render_runs.id", ondelete="RESTRICT"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    clip_id: Mapped[str] = mapped_column(String(64), nullable=False)
    original_asset_id: Mapped[UUID] = mapped_column(
        UUIDBinary(), ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False
    )
    original_sha256: Mapped[bytes] = mapped_column(SHA256Binary(), nullable=False)
    requested_start_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    requested_end_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_start_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_end_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    planned_output_start_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    planned_output_end_us: Mapped[int] = mapped_column(BigInteger, nullable=False)
    output_start_frame: Mapped[int] = mapped_column(Integer, nullable=False)
    output_end_frame: Mapped[int] = mapped_column(Integer, nullable=False)
    audio_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    mapping_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
