"""Persist immutable Phase 05 EventGraph runs and graph projections.

Revision ID: 0009_phase050
Revises: 0008_phase040

Data impact: additive tables only; no existing rows are rewritten.
Lock risk: metadata locks while creating empty tables. Back up metadata first.
Rollback: all EventGraph tables are empty or explicitly disposable in a clean
downgrade; otherwise preserve and export their rows before downgrade because
JSON graph results and normalized projections are removed.
Verification: upgrade from 0008, inspect FK/index/check constraints, insert a
run with inputs/events/nodes/edges/evidence in a transaction, then downgrade a
fresh test database through 0009 and recreate to head.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0009_phase050"
down_revision: str | None = "0008_phase040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_TYPE = mysql.BINARY(16)
SHA256 = mysql.BINARY(32)
DATETIME = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    op.create_table(
        "event_graph_runs",
        sa.Column("id", UUID_TYPE, nullable=False),
        sa.Column("scope_id", UUID_TYPE, nullable=False),
        sa.Column("task_id", UUID_TYPE, nullable=True),
        sa.Column("alignment_run_id", UUID_TYPE, nullable=False),
        sa.Column("prior_graph_run_id", UUID_TYPE, nullable=True),
        sa.Column("schema_version", sa.String(length=48), nullable=False),
        sa.Column("algorithm_version", sa.String(length=64), nullable=False),
        sa.Column("config_sha256", SHA256, nullable=False),
        sa.Column("input_digest", SHA256, nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("completed_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "status IN ('OK','PARTIAL','CONSTRAINT_CONFLICT',"
            "'PAIR_BUDGET_EXCEEDED','FAILED','WITHDRAWN')",
            name="ck_event_graph_run_status",
        ),
        sa.ForeignKeyConstraint(["scope_id"], ["media_scopes.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["media_tasks.id"]),
        sa.ForeignKeyConstraint(["alignment_run_id"], ["alignment_runs.id"]),
        sa.ForeignKeyConstraint(
            ["prior_graph_run_id"],
            ["event_graph_runs.id"],
            name="fk_event_graph_run_prior",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_event_graph_runs_scope_created",
        "event_graph_runs",
        ["scope_id", "created_at"],
    )
    op.create_index(
        "ix_event_graph_runs_alignment",
        "event_graph_runs",
        ["alignment_run_id", "created_at"],
    )
    op.create_table(
        "event_graph_inputs",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("asset_id", UUID_TYPE, nullable=False),
        sa.Column("analysis_run_id", UUID_TYPE, nullable=False),
        sa.Column("feature_bundle_digest", SHA256, nullable=False),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("feature_version_ids", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["media_assets.id"]),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"]),
        sa.PrimaryKeyConstraint("run_id", "asset_id"),
    )
    op.create_table(
        "event_graph_input_dependencies",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("feature_version_id", UUID_TYPE, nullable=False),
        sa.Column("authorization_grant_id", UUID_TYPE, nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"], ["analysis_feature_versions.id"]
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"], ["analysis_grants.id"]
        ),
        sa.PrimaryKeyConstraint(
            "run_id", "feature_version_id", "authorization_grant_id"
        ),
    )
    op.create_table(
        "event_graph_events",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("time_status", sa.String(length=16), nullable=False),
        sa.Column("core_start_ref_us", sa.BigInteger(), nullable=True),
        sa.Column("core_end_ref_us", sa.BigInteger(), nullable=True),
        sa.Column("creative_score", sa.Float(), nullable=False),
        sa.Column("user_confirmed", sa.Boolean(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "event_id"),
    )
    op.create_table(
        "event_graph_nodes",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("node_id", sa.String(length=240), nullable=False),
        sa.Column("node_type", sa.String(length=24), nullable=False),
        sa.Column("target_id", sa.String(length=240), nullable=True),
        sa.Column("event_id", sa.String(length=64), nullable=True),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "node_id"),
    )
    op.create_table(
        "event_graph_edges",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("edge_id", sa.String(length=64), nullable=False),
        sa.Column("source_node_id", sa.String(length=240), nullable=False),
        sa.Column("target_node_id", sa.String(length=240), nullable=False),
        sa.Column("relation", sa.String(length=32), nullable=False),
        sa.Column("score_raw", sa.Float(), nullable=False),
        sa.Column("user_confirmed", sa.Boolean(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "edge_id"),
    )
    op.create_index(
        "ix_event_graph_edges_source",
        "event_graph_edges",
        ["run_id", "source_node_id", "relation"],
    )
    op.create_index(
        "ix_event_graph_edges_target",
        "event_graph_edges",
        ["run_id", "target_node_id", "relation"],
    )
    op.create_table(
        "event_graph_assessments",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("assessment_id", sa.String(length=64), nullable=False),
        sa.Column("source_candidate_id", sa.String(length=64), nullable=False),
        sa.Column("target_candidate_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("score_raw", sa.Float(), nullable=False),
        sa.Column("support_groups", sa.SmallInteger(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "assessment_id"),
    )
    op.create_index(
        "ix_event_graph_assessments_status",
        "event_graph_assessments",
        ["run_id", "status"],
    )
    op.create_table(
        "event_graph_edge_evidence",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("edge_id", sa.String(length=64), nullable=False),
        sa.Column("evidence_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("score_raw", sa.Float(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("source_ref", sa.String(length=240), nullable=False),
        sa.Column("reason", sa.String(length=160), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["event_graph_runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "edge_id", "evidence_id"),
    )
    op.create_index(
        "ix_event_graph_evidence_kind",
        "event_graph_edge_evidence",
        ["run_id", "kind"],
    )


def downgrade() -> None:
    # MySQL DDL is non-transactional. A prior interrupted downgrade can leave a
    # valid subset of empty Phase 05 tables; finish that state instead of
    # failing on an already-dropped index/table. MySQL drops owned indexes with
    # their table, so no separate index DDL is required.
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table_name in (
        "event_graph_edge_evidence",
        "event_graph_assessments",
        "event_graph_edges",
        "event_graph_nodes",
        "event_graph_events",
        "event_graph_input_dependencies",
        "event_graph_inputs",
        "event_graph_runs",
    ):
        if table_name in existing:
            op.drop_table(table_name)
