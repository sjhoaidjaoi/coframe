"""Add derivative metadata and optional UTC processing expiry.

Back up the schema and metadata before DDL. Adds a nullable asset column and a
new indexed child table. MySQL may briefly take metadata locks. Verify head,
alembic check and original asset counts. Downgrade only on an empty derivative
catalog after backup; restore the backup if expiry restrictions must survive.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0003_phase022"
down_revision = "0002_phase021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("media_assets", sa.Column("derivative_expires_at", mysql.DATETIME(fsp=6)))
    op.create_table(
        "media_derivatives",
        sa.Column("id", mysql.BINARY(16), primary_key=True),
        sa.Column(
            "asset_id",
            mysql.BINARY(16),
            sa.ForeignKey("media_assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("cache_hash", mysql.BINARY(32), nullable=False),
        sa.Column("sha256", mysql.BINARY(32), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("object_key", sa.String(500), nullable=False),
        sa.Column("profile", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
    )
    op.create_index(
        "uq_derivative_asset_cache", "media_derivatives", ["asset_id", "cache_hash"], unique=True
    )


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS(SELECT 1 FROM media_derivatives) OR "
                "EXISTS(SELECT 1 FROM media_assets WHERE derivative_expires_at IS NOT NULL)"
            )
        )
        .scalar()
    ):
        raise RuntimeError("Archive derivative metadata and expiry restrictions before rollback")
    op.drop_table("media_derivatives")
    op.drop_column("media_assets", "derivative_expires_at")
