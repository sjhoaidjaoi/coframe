"""Separate physical artifact content from logical authorization references.

Revision ID: 0007_phase037
Revises: 0006_phase036

Data impact: creates analysis_artifact_references and backfills one logical
reference for every existing feature/artifact link. It preserves all Phase 03.6
feature, run, grant and artifact rows. The non-unique feature cache index permits
documented re-publication after invalidation while keeping historical rows.
Lock risk: metadata locks while adding the new table/index and replacing the
feature-cache index. Existing foreign keys are validated. Take a database backup
before upgrade and verify counts + orphan checks before accepting the revision.
Rollback removes only the 0007 reference table and cache index; it does not delete
feature or artifact history.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0007_phase037"
down_revision: str | None = "0006_phase036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DATETIME = mysql.DATETIME(fsp=6)
UUID = mysql.BINARY(16)
SHA256 = mysql.BINARY(32)


def upgrade() -> None:
    op.drop_index(
        "uq_analysis_feature_scope_asset_module_cache",
        table_name="analysis_feature_versions",
    )
    op.create_index(
        "ix_analysis_feature_scope_asset_module_cache",
        "analysis_feature_versions",
        ["scope_id", "asset_id", "module", "cache_key"],
        unique=False,
    )
    op.create_table(
        "analysis_artifact_references",
        sa.Column("id", UUID, nullable=False),
        sa.Column("scope_id", UUID, nullable=False),
        sa.Column("asset_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("artifact_id", UUID, nullable=False),
        sa.Column("authorization_grant_id", UUID, nullable=False),
        sa.Column("authorization_purpose", sa.String(length=32), nullable=False),
        sa.Column("reference_sha256", SHA256, nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("invalidated_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "state IN ('COMMITTED','INVALIDATED')",
            name="ck_analysis_artifact_reference_state",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"],
            ["media_scopes.id"],
            name="fk_analysis_artifact_reference_scope",
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"],
            ["media_assets.id"],
            name="fk_analysis_artifact_reference_asset",
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_artifact_reference_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["analysis_artifacts.id"],
            name="fk_analysis_artifact_reference_artifact",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"],
            ["analysis_grants.id"],
            name="fk_analysis_artifact_reference_grant",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_artifact_references"),
    )
    op.create_index(
        "uq_analysis_artifact_reference_identity",
        "analysis_artifact_references",
        ["feature_version_id", "artifact_id", "authorization_grant_id"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_artifact_reference_asset_state",
        "analysis_artifact_references",
        ["scope_id", "asset_id", "state"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_artifact_reference_artifact",
        "analysis_artifact_references",
        ["artifact_id", "state"],
        unique=False,
    )

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT
                fv.scope_id,
                fv.asset_id,
                fa.feature_version_id,
                fa.artifact_id,
                aa.authorization_grant_id,
                ag.purpose,
                aa.state,
                aa.created_at
            FROM analysis_feature_artifacts AS fa
            JOIN analysis_feature_versions AS fv
              ON fv.id = fa.feature_version_id
            JOIN analysis_artifacts AS aa
              ON aa.id = fa.artifact_id
            JOIN analysis_grants AS ag
              ON ag.id = aa.authorization_grant_id
            ORDER BY fv.id, fa.artifact_id, aa.authorization_grant_id
            """
        )
    ).mappings()
    table = sa.table(
        "analysis_artifact_references",
        sa.column("id", UUID),
        sa.column("scope_id", UUID),
        sa.column("asset_id", UUID),
        sa.column("feature_version_id", UUID),
        sa.column("artifact_id", UUID),
        sa.column("authorization_grant_id", UUID),
        sa.column("authorization_purpose", sa.String),
        sa.column("reference_sha256", SHA256),
        sa.column("state", sa.String),
        sa.column("created_at", DATETIME),
    )
    for row in rows:
        identity = b"|".join(
            (
                bytes(row["feature_version_id"]),
                bytes(row["artifact_id"]),
                bytes(row["authorization_grant_id"]),
            )
        )
        digest = hashlib.sha256(identity).digest()
        connection.execute(
            table.insert().values(
                id=hashlib.sha256(b"reference-id|" + identity).digest()[:16],
                scope_id=row["scope_id"],
                asset_id=row["asset_id"],
                feature_version_id=row["feature_version_id"],
                artifact_id=row["artifact_id"],
                authorization_grant_id=row["authorization_grant_id"],
                authorization_purpose=row["purpose"],
                reference_sha256=digest,
                state="COMMITTED",
                created_at=row["created_at"],
            )
        )
    # Legacy invalidation marked the shared physical row. Physical availability is
    # verified from bytes on every trusted read; the new reference rows carry logic.
    op.execute("UPDATE analysis_artifacts SET state = 'COMMITTED', invalidated_at = NULL")


def downgrade() -> None:
    duplicate = op.get_bind().scalar(
        sa.text(
            """
            SELECT 1
            FROM analysis_feature_versions
            GROUP BY scope_id, asset_id, module, cache_key
            HAVING COUNT(*) > 1
            LIMIT 1
            """
        )
    )
    if duplicate is not None:
        raise RuntimeError(
            "Archive or explicitly resolve duplicate Phase 03.7 cache-key history "
            "before downgrading to the Phase 03.6 unique-key schema."
        )
    op.drop_table("analysis_artifact_references")
    op.drop_index(
        "ix_analysis_feature_scope_asset_module_cache",
        table_name="analysis_feature_versions",
    )
    op.create_index(
        "uq_analysis_feature_scope_asset_module_cache",
        "analysis_feature_versions",
        ["scope_id", "asset_id", "module", "cache_key"],
        unique=True,
    )
