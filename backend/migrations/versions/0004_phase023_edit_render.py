"""Add immutable edit plans, render runs, and source mappings.

Impact: forward-only DDL creates three tables and indexes; existing rows are
not rewritten. MySQL metadata locks may briefly affect media reads. Back up
the schema and database before applying. Downgrade is refused when edit or
render data exists so immutable history and export authorization are not lost.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0004_phase023"
down_revision = "0003_phase022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "edit_plans",
        sa.Column("id", mysql.BINARY(16), primary_key=True),
        sa.Column(
            "scope_id",
            mysql.BINARY(16),
            sa.ForeignKey("media_scopes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plan_id", mysql.BINARY(16), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.String(40), nullable=False),
        sa.Column("plan_hash", mysql.BINARY(32), nullable=False),
        sa.Column("document_hash", mysql.BINARY(32), nullable=False),
        sa.Column("total_duration_us", sa.BigInteger(), nullable=False),
        sa.Column("output_profile", sa.JSON(), nullable=False),
        sa.Column("plan_json", sa.JSON(), nullable=False),
        sa.Column("source_authorization_refs", sa.JSON(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.CheckConstraint("plan_version >= 1", name="ck_edit_plans_edit_plan_version_positive"),
        sa.CheckConstraint(
            "total_duration_us > 0", name="ck_edit_plans_edit_plan_duration_positive"
        ),
    )
    op.create_index(
        "uq_edit_plans_scope_plan_version",
        "edit_plans",
        ["scope_id", "plan_id", "plan_version"],
        unique=True,
    )
    op.create_index("ix_edit_plans_scope_created", "edit_plans", ["scope_id", "created_at"])

    op.create_table(
        "render_runs",
        sa.Column("id", mysql.BINARY(16), primary_key=True),
        sa.Column(
            "scope_id",
            mysql.BINARY(16),
            sa.ForeignKey("media_scopes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "plan_record_id",
            mysql.BINARY(16),
            sa.ForeignKey("edit_plans.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("output_profile", sa.JSON(), nullable=False),
        sa.Column("plan_hash", mysql.BINARY(32), nullable=False),
        sa.Column("cache_key", mysql.BINARY(32), nullable=False),
        sa.Column("output_sha256", mysql.BINARY(32)),
        sa.Column("output_size_bytes", sa.BigInteger()),
        sa.Column("output_object_key", sa.String(500)),
        sa.Column("color_status", sa.String(16), nullable=False),
        sa.Column("color_assumption", sa.String(255), nullable=False),
        sa.Column("validation_json", sa.JSON()),
        sa.Column("mappings_json", sa.JSON(), nullable=False),
        sa.Column("timings_json", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(80)),
        sa.Column("error_summary", sa.String(1000)),
        sa.Column("started_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("completed_at", mysql.DATETIME(fsp=6)),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','FAILED')",
            name="ck_render_runs_render_run_status_values",
        ),
    )
    op.create_index(
        "uq_render_runs_scope_cache", "render_runs", ["scope_id", "cache_key"], unique=True
    )
    op.create_index("ix_render_runs_plan_created", "render_runs", ["plan_record_id", "created_at"])

    op.create_table(
        "render_clip_mappings",
        sa.Column("id", mysql.BINARY(16), primary_key=True),
        sa.Column(
            "render_id",
            mysql.BINARY(16),
            sa.ForeignKey("render_runs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("clip_id", sa.String(64), nullable=False),
        sa.Column(
            "original_asset_id",
            mysql.BINARY(16),
            sa.ForeignKey("media_assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("original_sha256", mysql.BINARY(32), nullable=False),
        sa.Column("requested_start_us", sa.BigInteger(), nullable=False),
        sa.Column("requested_end_us", sa.BigInteger(), nullable=False),
        sa.Column("actual_start_us", sa.BigInteger(), nullable=False),
        sa.Column("actual_end_us", sa.BigInteger(), nullable=False),
        sa.Column("planned_output_start_us", sa.BigInteger(), nullable=False),
        sa.Column("planned_output_end_us", sa.BigInteger(), nullable=False),
        sa.Column("output_start_frame", sa.Integer(), nullable=False),
        sa.Column("output_end_frame", sa.Integer(), nullable=False),
        sa.Column("audio_mode", sa.String(32), nullable=False),
        sa.Column("mapping_json", sa.JSON(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.CheckConstraint(
            "ordinal >= 0", name="ck_render_clip_mappings_render_mapping_order_nonnegative"
        ),
        sa.CheckConstraint(
            "output_start_frame >= 0",
            name="ck_render_clip_mappings_render_mapping_frame_nonnegative",
        ),
        sa.CheckConstraint(
            "output_end_frame > output_start_frame",
            name="ck_render_clip_mappings_render_mapping_frame_range",
        ),
    )
    op.create_index(
        "uq_render_clip_mapping_order",
        "render_clip_mappings",
        ["render_id", "ordinal"],
        unique=True,
    )
    op.create_index("ix_render_clip_mapping_asset", "render_clip_mappings", ["original_asset_id"])


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS(SELECT 1 FROM edit_plans) "
                "OR EXISTS(SELECT 1 FROM render_runs) "
                "OR EXISTS(SELECT 1 FROM render_clip_mappings)"
            )
        )
        .scalar()
    ):
        raise RuntimeError("Archive Phase 02.3 edit and render history before rollback")
    op.drop_table("render_clip_mappings")
    op.drop_table("render_runs")
    op.drop_table("edit_plans")
