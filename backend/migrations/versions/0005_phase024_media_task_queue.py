"""Create the local media task queue, event log, and prerequisite links.

Revision ID: 0005_phase024
Revises: 0004_phase023
Existing rows are preserved. Back up before upgrade and check revision, indexes,
foreign keys and counts after upgrade. Foreign keys briefly lock parent metadata.
Rollback is limited to an empty queue after draining workers and archiving history.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0005_phase024"
down_revision: str | None = "0004_phase023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_tasks",
        sa.Column("id", mysql.BINARY(16), nullable=False),
        sa.Column("scope_id", mysql.BINARY(16), nullable=False),
        sa.Column("schema_version", sa.String(length=40), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column("input_json", sa.JSON(), nullable=False),
        sa.Column("source_identity", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", mysql.BINARY(32), nullable=False),
        sa.Column("priority", sa.SmallInteger(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("stage", sa.String(length=24), nullable=False),
        sa.Column("progress", sa.SmallInteger(), nullable=True),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("event_sequence", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.SmallInteger(), nullable=False),
        sa.Column("available_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("worker_id", sa.String(length=160), nullable=True),
        sa.Column("lease_expires_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("result_id", mysql.BINARY(16), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.String(length=160), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("started_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("completed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.CheckConstraint(
            "state IN ('QUEUED','RUNNING','VALIDATING','RETRY_WAIT',"
            "'CANCELLING','CANCELLED','SUCCEEDED','FAILED')",
            name=op.f("ck_media_tasks_state_values"),
        ),
        sa.CheckConstraint(
            "attempt >= 0 AND max_retries BETWEEN 0 AND 4",
            name=op.f("ck_media_tasks_attempt_limits"),
        ),
        sa.CheckConstraint(
            "progress BETWEEN 0 AND 100", name=op.f("ck_media_tasks_progress_range")
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"],
            ["media_scopes.id"],
            name=op.f("fk_media_tasks_scope_id_media_scopes"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_tasks")),
    )
    op.create_index(
        "ix_media_tasks_claim",
        "media_tasks",
        ["scope_id", "state", "available_at", "priority"],
        unique=False,
    )
    op.create_index(
        "ix_media_tasks_expiry",
        "media_tasks",
        ["scope_id", "state", "lease_expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_media_tasks_scope_created", "media_tasks", ["scope_id", "created_at"], unique=False
    )
    op.create_index(
        "uq_media_tasks_scope_identity", "media_tasks", ["scope_id", "idempotency_key"], unique=True
    )
    op.create_table(
        "media_task_dependencies",
        sa.Column("task_id", mysql.BINARY(16), nullable=False),
        sa.Column("prerequisite_id", mysql.BINARY(16), nullable=False),
        sa.ForeignKeyConstraint(
            ["prerequisite_id"],
            ["media_tasks.id"],
            name=op.f("fk_media_task_dependencies_prerequisite_id_media_tasks"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["media_tasks.id"],
            name=op.f("fk_media_task_dependencies_task_id_media_tasks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "task_id", "prerequisite_id", name=op.f("pk_media_task_dependencies")
        ),
    )
    op.create_table(
        "media_task_events",
        sa.Column("task_id", mysql.BINARY(16), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(length=160), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("stage", sa.String(length=24), nullable=False),
        sa.Column("progress", sa.SmallInteger(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["media_tasks.id"],
            name=op.f("fk_media_task_events_task_id_media_tasks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("task_id", "sequence", name=op.f("pk_media_task_events")),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT EXISTS(SELECT 1 FROM media_tasks)")).scalar():
        raise RuntimeError("Archive Phase 02.4 task history before rollback")
    # MySQL removes indexes with the table, including the index backing the scope FK.
    op.drop_table("media_task_events", if_exists=True)
    op.drop_table("media_task_dependencies", if_exists=True)
    op.drop_table("media_tasks")
