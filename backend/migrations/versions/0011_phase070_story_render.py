"""Persist Phase 07 automatic edit, executable plans and validated MP4 artifacts.

Revision ID: 0011_phase070
Revises: 0010_phase060

Data impact: additive Story render and automatic edit tables only.
Lock risk: metadata locks while creating two empty tables and five indexes.
Index impact: scope/time, StoryOpt/time, plan and coordination-task indexes.
Backup: no existing row rewrite; back up metadata before ordinary release.
Rollback: preserve MP4 objects and export run JSON first, then drop both tables.
Verification: upgrade from 0010, insert a referenced execution, downgrade on a
disposable schema, and upgrade again.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0011_phase070"
down_revision: str | None = "0010_phase060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_TYPE = mysql.BINARY(16)
SHA256 = mysql.BINARY(32)
DATETIME = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    op.create_table(
        "story_render_runs",
        sa.Column("id", UUID_TYPE, nullable=False),
        sa.Column("scope_id", UUID_TYPE, nullable=False),
        sa.Column("task_id", UUID_TYPE, nullable=True),
        sa.Column("storyopt_run_id", UUID_TYPE, nullable=False),
        sa.Column("plan_id", SHA256, nullable=False),
        sa.Column("plan_sha256", SHA256, nullable=False),
        sa.Column("plan_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("output_profile", sa.JSON(), nullable=False),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("output_object_key", sa.String(length=512), nullable=True),
        sa.Column("output_sha256", SHA256, nullable=True),
        sa.Column("output_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("validation_json", sa.JSON(), nullable=True),
        sa.Column("timings_json", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_summary", sa.String(length=500), nullable=True),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("completed_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','FAILED','WITHDRAWN')",
            name="ck_story_render_run_status",
        ),
        sa.ForeignKeyConstraint(["scope_id"], ["media_scopes.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["media_tasks.id"]),
        sa.ForeignKeyConstraint(["storyopt_run_id"], ["storyopt_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_story_render_scope_created",
        "story_render_runs",
        ["scope_id", "created_at"],
    )
    op.create_index(
        "ix_story_render_storyopt",
        "story_render_runs",
        ["storyopt_run_id", "created_at"],
    )
    op.create_index("ix_story_render_plan", "story_render_runs", ["plan_id"])
    op.create_table(
        "auto_edit_runs",
        sa.Column("id", UUID_TYPE, nullable=False),
        sa.Column("scope_id", UUID_TYPE, nullable=False),
        sa.Column("task_id", UUID_TYPE, nullable=False),
        sa.Column("prompt", sa.String(length=4000), nullable=False),
        sa.Column("asset_ids", sa.JSON(), nullable=False),
        sa.Column("requested_music_ids", sa.JSON(), nullable=False),
        sa.Column("input_digest", SHA256, nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("stage", sa.String(length=24), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("analysis_task_ids", sa.JSON(), nullable=False),
        sa.Column("analysis_run_ids", sa.JSON(), nullable=False),
        sa.Column("alignment_task_id", UUID_TYPE, nullable=True),
        sa.Column("alignment_run_id", UUID_TYPE, nullable=True),
        sa.Column("eventgraph_task_id", UUID_TYPE, nullable=True),
        sa.Column("eventgraph_run_id", UUID_TYPE, nullable=True),
        sa.Column("storyopt_task_id", UUID_TYPE, nullable=True),
        sa.Column("storyopt_run_id", UUID_TYPE, nullable=True),
        sa.Column("render_task_id", UUID_TYPE, nullable=True),
        sa.Column("render_run_id", UUID_TYPE, nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_summary", sa.String(length=500), nullable=True),
        sa.Column("timings_json", sa.JSON(), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("updated_at", DATETIME, nullable=False),
        sa.Column("completed_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "status IN ('RUNNING','SUCCEEDED','INFEASIBLE','FAILED',"
            "'CANCELLED','WITHDRAWN')",
            name="ck_auto_edit_run_status",
        ),
        sa.CheckConstraint(
            "stage IN ('ANALYSIS','ALIGNMENT','EVENT_GRAPH','STORY_OPT',"
            "'RENDER','COMPLETE','FAILED')",
            name="ck_auto_edit_run_stage",
        ),
        sa.ForeignKeyConstraint(["scope_id"], ["media_scopes.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["media_tasks.id"]),
        sa.ForeignKeyConstraint(["alignment_run_id"], ["alignment_runs.id"]),
        sa.ForeignKeyConstraint(["eventgraph_run_id"], ["event_graph_runs.id"]),
        sa.ForeignKeyConstraint(["storyopt_run_id"], ["storyopt_runs.id"]),
        sa.ForeignKeyConstraint(["render_run_id"], ["story_render_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_auto_edit_scope_created",
        "auto_edit_runs",
        ["scope_id", "created_at"],
    )
    op.create_index("ix_auto_edit_task", "auto_edit_runs", ["task_id"])


def downgrade() -> None:
    op.drop_table("auto_edit_runs")
    op.drop_table("story_render_runs")
