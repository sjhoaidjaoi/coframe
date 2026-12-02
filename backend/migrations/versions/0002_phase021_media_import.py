"""Create Phase 02.1 media import and metadata tables.

Revision ID: 0002_phase021
Revises: 0001_phase01
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0002_phase021"
down_revision: str | None = "0001_phase01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_scopes",
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("environment", sa.String(length=16), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.CheckConstraint(
            "environment IN ('development','test')",
            name="ck_media_scopes_media_scope_environment_values",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_media_scopes"),
        sa.UniqueConstraint("code", name="uq_media_scopes_code"),
    )
    op.create_table(
        "storage_objects",
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column("scope_id", mysql.BINARY(16), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("object_key", sa.String(length=500), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", mysql.BINARY(32), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("committed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.CheckConstraint(
            "provider = 'LOCAL'",
            name="ck_storage_objects_storage_object_provider",
        ),
        sa.CheckConstraint(
            "kind = 'ORIGINAL'",
            name="ck_storage_objects_storage_object_kind",
        ),
        sa.CheckConstraint(
            "state IN ('COMMITTED','TAINTED','DELETING','DELETED')",
            name="ck_storage_objects_storage_object_state_values",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"],
            ["media_scopes.id"],
            name="fk_storage_objects_scope_id_media_scopes",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_storage_objects"),
        sa.UniqueConstraint(
            "scope_id",
            "object_key",
            name="uq_storage_objects_scope_object_key",
        ),
        sa.UniqueConstraint(
            "scope_id",
            "sha256",
            "kind",
            name="uq_storage_objects_scope_sha_kind",
        ),
    )
    op.create_index(
        "ix_storage_objects_scope_kind_state",
        "storage_objects",
        ["scope_id", "kind", "state"],
        unique=False,
    )
    op.create_table(
        "media_assets",
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column("scope_id", mysql.BINARY(16), nullable=False),
        sa.Column("storage_object_id", mysql.BINARY(16), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("source_class", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("validation_status", sa.String(length=24), nullable=False),
        sa.Column("sha256", mysql.BINARY(32), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("container_format", sa.String(length=16), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("authorization_reference", sa.String(length=200), nullable=False),
        sa.Column("retention_policy", sa.String(length=96), nullable=False),
        sa.Column("metadata_version", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_summary", sa.String(length=1000), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.CheckConstraint("kind = 'VIDEO'", name="ck_media_assets_media_asset_kind"),
        sa.CheckConstraint(
            "source_class IN ('AUTHORIZED_REAL','SYNTHETIC','DERIVED')",
            name="ck_media_assets_media_asset_sample_class",
        ),
        sa.CheckConstraint(
            "status IN ('READY','QUARANTINED')",
            name="ck_media_assets_media_asset_status",
        ),
        sa.CheckConstraint(
            "validation_status IN "
            "('NOT_VALIDATED','STRUCTURE_VALID','STREAMS_DECODED','FULLY_VALIDATED','FAILED')",
            name="ck_media_assets_media_asset_validation_status",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"],
            ["media_scopes.id"],
            name="fk_media_assets_scope_id_media_scopes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["storage_object_id"],
            ["storage_objects.id"],
            name="fk_media_assets_storage_object_id_storage_objects",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_media_assets"),
        sa.UniqueConstraint(
            "scope_id",
            "sha256",
            "kind",
            name="uq_media_assets_scope_sha_asset_kind",
        ),
    )
    op.create_index(
        "ix_media_assets_scope_status_created",
        "media_assets",
        ["scope_id", "status", "created_at"],
        unique=False,
    )
    op.create_table(
        "media_metadata",
        sa.Column("asset_id", mysql.BINARY(16), nullable=False),
        sa.Column("duration_us", sa.BigInteger(), nullable=True),
        sa.Column("video_stream_count", sa.Integer(), nullable=False),
        sa.Column("audio_stream_count", sa.Integer(), nullable=False),
        sa.Column("selected_video_stream_index", sa.Integer(), nullable=False),
        sa.Column("video_codec", sa.String(length=64), nullable=False),
        sa.Column("encoded_width", sa.Integer(), nullable=False),
        sa.Column("encoded_height", sa.Integer(), nullable=False),
        sa.Column("display_width", sa.Integer(), nullable=False),
        sa.Column("display_height", sa.Integer(), nullable=False),
        sa.Column("rotation_degrees", sa.SmallInteger(), nullable=False),
        sa.Column("average_frame_rate_num", sa.Integer(), nullable=True),
        sa.Column("average_frame_rate_den", sa.Integer(), nullable=True),
        sa.Column("nominal_frame_rate_num", sa.Integer(), nullable=True),
        sa.Column("nominal_frame_rate_den", sa.Integer(), nullable=True),
        sa.Column("time_base_num", sa.Integer(), nullable=False),
        sa.Column("time_base_den", sa.Integer(), nullable=False),
        sa.Column("start_pts", sa.BigInteger(), nullable=True),
        sa.Column("start_time_us", sa.BigInteger(), nullable=True),
        sa.Column("pixel_format", sa.String(length=64), nullable=True),
        sa.Column("bit_depth", sa.SmallInteger(), nullable=True),
        sa.Column("color_space", sa.String(length=64), nullable=True),
        sa.Column("color_transfer", sa.String(length=64), nullable=True),
        sa.Column("color_primaries", sa.String(length=64), nullable=True),
        sa.Column("color_range", sa.String(length=64), nullable=True),
        sa.Column("hdr_status", sa.String(length=16), nullable=False),
        sa.Column("cadence_status", sa.String(length=40), nullable=False),
        sa.Column("audio_codec", sa.String(length=64), nullable=True),
        sa.Column("audio_sample_rate_hz", sa.Integer(), nullable=True),
        sa.Column("audio_channels", sa.SmallInteger(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("validation_json", sa.JSON(), nullable=False),
        sa.Column("probe_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.CheckConstraint(
            "video_stream_count >= 1",
            name="ck_media_metadata_media_metadata_video_count",
        ),
        sa.CheckConstraint(
            "audio_stream_count >= 0",
            name="ck_media_metadata_media_metadata_audio_count",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"],
            ["media_assets.id"],
            name="fk_media_metadata_asset_id_media_assets",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("asset_id", name="pk_media_metadata"),
    )
    op.create_table(
        "media_import_runs",
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column("scope_id", mysql.BINARY(16), nullable=False),
        sa.Column("asset_id", mysql.BINARY(16), nullable=True),
        sa.Column("sample_class", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("validation_status", sa.String(length=24), nullable=False),
        sa.Column("source_display_name", sa.String(length=255), nullable=False),
        sa.Column("source_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("sha256", mysql.BINARY(32), nullable=True),
        sa.Column("authorization_reference", sa.String(length=200), nullable=False),
        sa.Column("retention_policy", sa.String(length=96), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_summary", sa.String(length=1000), nullable=True),
        sa.Column("timings_json", sa.JSON(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.CheckConstraint(
            "sample_class IN ('AUTHORIZED_REAL','SYNTHETIC','DERIVED')",
            name="ck_media_import_runs_media_import_run_sample_class",
        ),
        sa.CheckConstraint(
            "status IN "
            "('STARTED','STAGED','PROBED','VALIDATED','COMMITTED','DUPLICATE','FAILED','EXCLUDED')",
            name="ck_media_import_runs_media_import_run_status",
        ),
        sa.CheckConstraint(
            "validation_status IN "
            "('NOT_VALIDATED','STRUCTURE_VALID','STREAMS_DECODED','FULLY_VALIDATED','FAILED')",
            name="ck_media_import_runs_media_import_run_validation_status",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"],
            ["media_scopes.id"],
            name="fk_media_import_runs_scope_id_media_scopes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"],
            ["media_assets.id"],
            name="fk_media_import_runs_asset_id_media_assets",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_media_import_runs"),
    )
    op.create_index(
        "ix_media_import_runs_scope_created",
        "media_import_runs",
        ["scope_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("media_import_runs")
    op.drop_table("media_metadata")
    op.drop_table("media_assets")
    op.drop_table("storage_objects")
    op.drop_table("media_scopes")
