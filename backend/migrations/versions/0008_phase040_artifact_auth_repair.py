"""Repair historical artifact references and add Phase 04 alignment persistence.

Revision ID: 0008_phase040
Revises: 0007_phase037

Data impact: rewrites only analysis_artifact_references authorization identity.
It derives the expected purpose from artifact kind/schema and selects the grant
from the owning feature version's authorization snapshot. Unrecoverable or
revoked identities are isolated as INVALIDATED. All runs, feature versions and
artifacts are retained. New alignment tables are empty on upgrade.
Lock risk: metadata locks while adding one column and alignment tables; bounded
row locks while correcting artifact references. Back up the database first.
Rollback removes new alignment tables/column but cannot reconstruct the wrong
historical authorization foreign keys without an external recovery snapshot.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0008_phase040"
down_revision: str | None = "0007_phase037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DATETIME = mysql.DATETIME(fsp=6)
UUID_TYPE = mysql.BINARY(16)
SHA256 = mysql.BINARY(32)


def _expected_purpose(kind: str, schema: str) -> str | None:
    if kind == "AUDIO_FINGERPRINT":
        return "AUDIO_FEATURE"
    if kind in {"KEYFRAME_IMAGE", "ORB_DESCRIPTOR"}:
        return "VISUAL_ANALYSIS"
    if kind == "VISUAL_EMBEDDING":
        return "SEMANTIC_EMBEDDING"
    if kind == "STRUCTURED_FEATURE":
        if schema == "coframe.frame-index/v1":
            return "ORIGINAL_READ"
        if schema == "coframe.coshot-decisions/v1":
            return "VISUAL_ANALYSIS"
    return None


def _snapshot(value: object) -> list[dict[str, object]]:
    if isinstance(value, str):
        decoded = json.loads(value)
        return decoded if isinstance(decoded, list) else []
    return value if isinstance(value, list) else []


def upgrade() -> None:
    op.add_column(
        "analysis_artifact_references",
        sa.Column("resolution_reason", sa.String(length=160), nullable=True),
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT
                r.id,
                r.scope_id,
                r.asset_id,
                r.feature_version_id,
                r.artifact_id,
                r.state,
                r.created_at,
                a.kind,
                a.schema_version AS artifact_schema,
                v.authorization_snapshot,
                v.publication_state
            FROM analysis_artifact_references AS r
            JOIN analysis_artifacts AS a ON a.id = r.artifact_id
            JOIN analysis_feature_versions AS v ON v.id = r.feature_version_id
            ORDER BY r.id
            """
        )
    ).mappings()
    for row in rows:
        purpose = _expected_purpose(str(row["kind"]), str(row["artifact_schema"]))
        snapshot = _snapshot(row["authorization_snapshot"])
        selected = next(
            (item for item in snapshot if purpose is not None and item.get("purpose") == purpose),
            None,
        )
        grant = None
        if selected is not None:
            try:
                grant_id = UUID(str(selected["grant_id"]))
            except (KeyError, ValueError):
                grant_id = None
            if grant_id is not None:
                grant = (
                    connection.execute(
                        sa.text(
                            """
                        SELECT id, state, expires_at
                        FROM analysis_grants
                        WHERE id = :grant_id
                          AND scope_id = :scope_id
                          AND asset_id = :asset_id
                          AND purpose = :purpose
                        """
                        ),
                        {
                            "grant_id": grant_id.bytes,
                            "scope_id": row["scope_id"],
                            "asset_id": row["asset_id"],
                            "purpose": purpose,
                        },
                    )
                    .mappings()
                    .first()
                )
        viable = (
            grant is not None
            and grant["state"] == "ACTIVE"
            and (
                grant["expires_at"] is None
                or grant["expires_at"] > datetime.now(UTC).replace(tzinfo=None)
            )
            and row["publication_state"] == "PUBLISHED"
            and row["state"] == "COMMITTED"
        )
        reason = None
        if purpose is None:
            reason = "ARTIFACT_PURPOSE_UNRESOLVED"
        elif selected is None:
            reason = "FEATURE_SNAPSHOT_GRANT_MISSING"
        elif grant is None:
            reason = "HISTORICAL_GRANT_IDENTITY_INVALID"
        elif grant["state"] != "ACTIVE":
            reason = "HISTORICAL_GRANT_REVOKED"
        elif row["publication_state"] != "PUBLISHED":
            reason = "FEATURE_VERSION_INVALIDATED"
        if not viable:
            connection.execute(
                sa.text(
                    """
                    UPDATE analysis_artifact_references
                    SET state = 'INVALIDATED',
                        invalidated_at = COALESCE(invalidated_at, UTC_TIMESTAMP(6)),
                        resolution_reason = :reason
                    WHERE id = :id
                    """
                ),
                {"id": row["id"], "reason": reason},
            )
            continue
        identity = hashlib.sha256(
            b"|".join(
                (
                    bytes(row["scope_id"]),
                    bytes(row["asset_id"]),
                    bytes(row["feature_version_id"]),
                    bytes(row["artifact_id"]),
                    grant["id"],
                    purpose.encode("ascii"),
                )
            )
        ).digest()
        connection.execute(
            sa.text(
                """
                UPDATE analysis_artifact_references
                SET authorization_grant_id = :grant_id,
                    authorization_purpose = :purpose,
                    reference_sha256 = :digest,
                    state = 'COMMITTED',
                    resolution_reason = 'BACKFILLED_FROM_FEATURE_SNAPSHOT'
                WHERE id = :id
                """
            ),
            {
                "id": row["id"],
                "grant_id": grant["id"],
                "purpose": purpose,
                "digest": identity,
            },
        )

    op.create_table(
        "alignment_runs",
        sa.Column("id", UUID_TYPE, nullable=False),
        sa.Column("scope_id", UUID_TYPE, nullable=False),
        sa.Column("task_id", UUID_TYPE, nullable=True),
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
            "status IN ('SUCCEEDED','PARTIAL','FAILED','WITHDRAWN')",
            name="ck_alignment_run_status",
        ),
        sa.ForeignKeyConstraint(["scope_id"], ["media_scopes.id"], name="fk_alignment_run_scope"),
        sa.ForeignKeyConstraint(["task_id"], ["media_tasks.id"], name="fk_alignment_run_task"),
        sa.PrimaryKeyConstraint("id", name="pk_alignment_runs"),
    )
    op.create_index(
        "ix_alignment_runs_scope_created",
        "alignment_runs",
        ["scope_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "alignment_inputs",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("asset_id", UUID_TYPE, nullable=False),
        sa.Column("analysis_run_id", UUID_TYPE, nullable=False),
        sa.Column("feature_bundle_digest", SHA256, nullable=False),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("feature_version_ids", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["alignment_runs.id"],
            name="fk_alignment_input_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["media_assets.id"], name="fk_alignment_input_asset"),
        sa.ForeignKeyConstraint(
            ["analysis_run_id"],
            ["analysis_runs.id"],
            name="fk_alignment_input_analysis_run",
        ),
        sa.PrimaryKeyConstraint("run_id", "asset_id", name="pk_alignment_inputs"),
    )
    op.create_table(
        "alignment_input_dependencies",
        sa.Column("run_id", UUID_TYPE, nullable=False),
        sa.Column("feature_version_id", UUID_TYPE, nullable=False),
        sa.Column("authorization_grant_id", UUID_TYPE, nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["alignment_runs.id"],
            name="fk_alignment_input_dependency_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_alignment_input_dependency_version",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"],
            ["analysis_grants.id"],
            name="fk_alignment_input_dependency_grant",
        ),
        sa.PrimaryKeyConstraint(
            "run_id",
            "feature_version_id",
            "authorization_grant_id",
            name="pk_alignment_input_dependencies",
        ),
    )


def downgrade() -> None:
    # MySQL is non-transactional for DDL. Resume safely if a previous rollback
    # already dropped a subset of the Phase 04 tables/column.
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table_name in (
        "alignment_input_dependencies",
        "alignment_inputs",
        "alignment_runs",
    ):
        if table_name in tables:
            op.drop_table(table_name)
    columns = {
        row["name"]
        for row in sa.inspect(op.get_bind()).get_columns(
            "analysis_artifact_references"
        )
    }
    if "resolution_reason" in columns:
        op.drop_column("analysis_artifact_references", "resolution_reason")
