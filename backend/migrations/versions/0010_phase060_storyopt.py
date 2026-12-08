"""Persist immutable StoryOpt runs, dependencies and timeline clips.

Revision ID: 0010_phase060
Revises: 0009_phase050

Data impact: additive tables only; existing EventGraph and media rows are unchanged.
Lock risk: metadata locks while creating empty tables; run in a maintenance window
if concurrent DDL is prohibited.
Index impact: two run indexes and one timeline ordinal index are added.
Backup: back up metadata before production execution.
Rollback: export StoryOpt JSON/timelines first, then drop only these three tables.
Verification: upgrade from 0009, verify FKs/checks, insert a run/dependency/clip,
then downgrade on a disposable schema and recreate to head.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0010_phase060"
down_revision: str | None = "0009_phase050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_TYPE = mysql.BINARY(16)
SHA256 = mysql.BINARY(32)
DATETIME = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    op.create_table(
        "storyopt_runs",
        sa.Column("id", UUID_TYPE, nullable=False),
        sa.Column("scope_id", UUID_TYPE, nullable=False),
        sa.Column("task_id", UUID_TYPE, nullable=True),
        sa.Column("graph_run_id", UUID_TYPE, nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("algorithm_version", sa.String(length=64), nullable=False),
        sa.Column("config_sha256", SHA256, nullable=False),
        sa.Column("input_digest", SHA256, nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("completed_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "status IN ('FEASIBLE','INFEASIBLE','UNKNOWN','INVALID',"
            "'FAILED','WITHDRAWN')",
            name="ck_storyopt_run_status",
        ),
        sa.ForeignKeyConstraint(["scope_id"], ["media_scopes.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["media_tasks.id"]),
        sa.ForeignKeyConstraint(["graph_run_id"], ["event_graph_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_storyopt_runs_scope_created",
        "storyopt_runs",
        ["scope_id", "created_at"],
    )
    op.create_index(
        "ix_storyopt_runs_graph",
        "storyopt_runs",
        ["graph_run_id", "created_at"],
    )
    op.create_table(
        "storyopt_dependencies",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("dependency_type", sa.String(length=32), nullable=False),
        sa.Column("dependency_id", sa.String(length=240), nullable=False),
        sa.Column("dependency_digest", SHA256, nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["storyopt_runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "dependency_type", "dependency_id"),
    )
    op.create_table(
        "storyopt_timeline_clips",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("clip_id", sa.String(length=160), nullable=False),
        sa.Column("ordinal", sa.BigInteger(), nullable=False),
        sa.Column("candidate_id", sa.String(length=160), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=True),
        sa.Column("asset_id", UUID_TYPE, nullable=False),
        sa.Column("source_sha256", SHA256, nullable=False),
        sa.Column("source_start_us", sa.BigInteger(), nullable=False),
        sa.Column("source_end_us", sa.BigInteger(), nullable=False),
        sa.Column("output_start_us", sa.BigInteger(), nullable=False),
        sa.Column("output_end_us", sa.BigInteger(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "ordinal >= 0",
            name="ck_storyopt_clip_order_nonnegative",
        ),
        sa.CheckConstraint(
            "source_end_us > source_start_us",
            name="ck_storyopt_clip_source_range",
        ),
        sa.CheckConstraint(
            "output_end_us > output_start_us",
            name="ck_storyopt_clip_output_range",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["storyopt_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["media_assets.id"]),
        sa.PrimaryKeyConstraint("run_id", "clip_id"),
    )
    op.create_index(
        "ix_storyopt_clips_order",
        "storyopt_timeline_clips",
        ["run_id", "ordinal"],
    )


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table_name in (
        "storyopt_timeline_clips",
        "storyopt_dependencies",
        "storyopt_runs",
    ):
        if table_name in existing:
            op.drop_table(table_name)
