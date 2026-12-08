"""Create Phase 03.6 authorization, feature-version and multimodal persistence.

Revision ID: 0006_phase036
Revises: 0005_phase024

Data impact: new empty tables. The migration does not rewrite Phase 02 media or
task rows. Existing metadata tables are referenced with restrictive foreign keys.
Lock risk: brief metadata locks while creating tables and indexes. Back up the
database, verify the Alembic revision and validate all foreign keys after upgrade.
Rollback is permitted only after analysis history has been archived.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0006_phase036"
down_revision: str | None = "0005_phase024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DATETIME = mysql.DATETIME(fsp=6)
UUID = mysql.BINARY(16)
SHA256 = mysql.BINARY(32)


def _timestamps(table: str) -> list[sa.Column[object]]:
    if table == "analysis_runs":
        return [
            sa.Column("created_at", DATETIME, nullable=False),
            sa.Column("completed_at", DATETIME, nullable=True),
            sa.Column("withdrawn_at", DATETIME, nullable=True),
        ]
    if table == "analysis_grants":
        return [
            sa.Column("created_at", DATETIME, nullable=False),
            sa.Column("revoked_at", DATETIME, nullable=True),
        ]
    return [sa.Column("created_at", DATETIME, nullable=False)]


def upgrade() -> None:
    op.create_table(
        "analysis_grants",
        sa.Column("id", UUID, nullable=False),
        sa.Column("scope_id", UUID, nullable=False),
        sa.Column("asset_id", UUID, nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("reference", sa.String(length=200), nullable=False),
        sa.Column("source_manifest_sha256", SHA256, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("expires_at", DATETIME, nullable=True),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("revoked_at", DATETIME, nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('ORIGINAL_READ','VISUAL_ANALYSIS','AUDIO_FEATURE',"
            "'SEMANTIC_EMBEDDING','ASR_TRANSCRIPT','SUBJECT_LABEL','EXPORT')",
            name="ck_analysis_grant_purpose",
        ),
        sa.CheckConstraint(
            "state IN ('ACTIVE','REVOKED','EXPIRED')",
            name="ck_analysis_grant_state",
        ),
        sa.CheckConstraint("version >= 1", name="ck_analysis_grant_version_positive"),
        sa.ForeignKeyConstraint(
            ["scope_id"], ["media_scopes.id"], name="fk_analysis_grant_scope"
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["media_assets.id"], name="fk_analysis_grant_asset"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_grants"),
    )
    op.create_index(
        "uq_analysis_grants_scope_asset_purpose_version",
        "analysis_grants",
        ["scope_id", "asset_id", "purpose", "version"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_grants_scope_asset_purpose_state",
        "analysis_grants",
        ["scope_id", "asset_id", "purpose", "state"],
        unique=False,
    )

    op.create_table(
        "analysis_runs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("scope_id", UUID, nullable=False),
        sa.Column("asset_id", UUID, nullable=False),
        sa.Column("task_id", UUID, nullable=True),
        sa.Column("schema_version", sa.String(length=40), nullable=False),
        sa.Column("source_sha256", SHA256, nullable=False),
        sa.Column("source_stream_index", sa.Integer(), nullable=False),
        sa.Column("source_time_base_num", sa.Integer(), nullable=False),
        sa.Column("source_time_base_den", sa.Integer(), nullable=False),
        sa.Column("requested_modules", sa.JSON(), nullable=False),
        sa.Column("recipe_digest", SHA256, nullable=False),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("lifecycle", sa.String(length=16), nullable=False),
        sa.Column("partial_reasons", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("completed_at", DATETIME, nullable=True),
        sa.Column("withdrawn_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "lifecycle IN ('RUNNING','SUCCEEDED','PARTIAL','FAILED','CANCELLED','WITHDRAWN')",
            name="ck_analysis_run_lifecycle",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"], ["media_scopes.id"], name="fk_analysis_run_scope"
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["media_assets.id"], name="fk_analysis_run_asset"
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["media_tasks.id"], name="fk_analysis_run_task"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_runs"),
    )
    op.create_index("uq_analysis_runs_task_id", "analysis_runs", ["task_id"], unique=True)
    op.create_index(
        "ix_analysis_runs_scope_asset_created",
        "analysis_runs",
        ["scope_id", "asset_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_runs_scope_lifecycle",
        "analysis_runs",
        ["scope_id", "lifecycle", "created_at"],
        unique=False,
    )

    op.create_table(
        "analysis_feature_versions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("scope_id", UUID, nullable=False),
        sa.Column("asset_id", UUID, nullable=False),
        sa.Column("created_by_run_id", UUID, nullable=False),
        sa.Column("module", sa.String(length=24), nullable=False),
        sa.Column("schema_version", sa.String(length=48), nullable=False),
        sa.Column("algorithm_version", sa.String(length=64), nullable=False),
        sa.Column("config_sha256", SHA256, nullable=False),
        sa.Column("cache_key", SHA256, nullable=False),
        sa.Column("dependency_digest", SHA256, nullable=False),
        sa.Column("model_weight_sha256", SHA256, nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=160), nullable=True),
        sa.Column("authorization_snapshot", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("publication_state", sa.String(length=16), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.CheckConstraint(
            "module IN ('COSHOT','COKEY','COQUALITY','COAUDIO','COSENSE_VISUAL',"
            "'COSENSE_SEMANTIC','COSENSE_ASR')",
            name="ck_analysis_feature_module",
        ),
        sa.CheckConstraint(
            "state IN ('AVAILABLE','PARTIAL','UNKNOWN','UNAVAILABLE','FAILED')",
            name="ck_analysis_feature_state",
        ),
        sa.CheckConstraint(
            "publication_state IN ('PUBLISHED','INVALIDATED')",
            name="ck_analysis_feature_publication_state",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"], ["media_scopes.id"], name="fk_analysis_feature_scope"
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["media_assets.id"], name="fk_analysis_feature_asset"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_run_id"], ["analysis_runs.id"], name="fk_analysis_feature_run"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_feature_versions"),
    )
    op.create_index(
        "uq_analysis_feature_scope_asset_module_cache",
        "analysis_feature_versions",
        ["scope_id", "asset_id", "module", "cache_key"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_feature_scope_asset_module_created",
        "analysis_feature_versions",
        ["scope_id", "asset_id", "module", "created_at"],
        unique=False,
    )

    op.create_table(
        "analysis_run_modules",
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("module", sa.String(length=24), nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("cache_hit", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "module IN ('COSHOT','COKEY','COQUALITY','COAUDIO','COSENSE_VISUAL',"
            "'COSENSE_SEMANTIC','COSENSE_ASR')",
            name="ck_analysis_run_module_name",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["analysis_runs.id"], name="fk_analysis_run_module_run", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_run_module_version",
        ),
        sa.PrimaryKeyConstraint("run_id", "module", name="pk_analysis_run_modules"),
    )
    op.create_index(
        "uq_analysis_run_modules_run_module",
        "analysis_run_modules",
        ["run_id", "module"],
        unique=True,
    )

    op.create_table(
        "analysis_feature_dependencies",
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("dependency_version_id", UUID, nullable=False),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_feature_dependency_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dependency_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_feature_dependency_target",
        ),
        sa.PrimaryKeyConstraint(
            "feature_version_id",
            "dependency_version_id",
            name="pk_analysis_feature_dependencies",
        ),
    )

    op.create_table(
        "analysis_artifacts",
        sa.Column("id", UUID, nullable=False),
        sa.Column("scope_id", UUID, nullable=False),
        sa.Column("asset_id", UUID, nullable=False),
        sa.Column("created_by_run_id", UUID, nullable=False),
        sa.Column("authorization_grant_id", UUID, nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("object_key", sa.String(length=500), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("format_name", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("dtype", sa.String(length=32), nullable=True),
        sa.Column("shape_json", sa.JSON(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", SHA256, nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", DATETIME, nullable=False),
        sa.Column("invalidated_at", DATETIME, nullable=True),
        sa.CheckConstraint(
            "kind IN ('KEYFRAME_IMAGE','AUDIO_FINGERPRINT','ORB_DESCRIPTOR',"
            "'VISUAL_EMBEDDING','STRUCTURED_FEATURE')",
            name="ck_analysis_artifact_kind",
        ),
        sa.CheckConstraint("provider = 'LOCAL'", name="ck_analysis_artifact_provider"),
        sa.CheckConstraint(
            "state IN ('COMMITTED','INVALIDATED','DELETING','DELETED')",
            name="ck_analysis_artifact_state",
        ),
        sa.ForeignKeyConstraint(
            ["scope_id"], ["media_scopes.id"], name="fk_analysis_artifact_scope"
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["media_assets.id"], name="fk_analysis_artifact_asset"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_run_id"], ["analysis_runs.id"], name="fk_analysis_artifact_run"
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"],
            ["analysis_grants.id"],
            name="fk_analysis_artifact_grant",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_artifacts"),
    )
    op.create_index(
        "uq_analysis_artifacts_scope_sha_kind",
        "analysis_artifacts",
        ["scope_id", "sha256", "kind"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_artifacts_scope_run",
        "analysis_artifacts",
        ["scope_id", "created_by_run_id"],
        unique=False,
    )

    op.create_table(
        "analysis_feature_artifacts",
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("artifact_id", UUID, nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_feature_artifact_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["analysis_artifacts.id"],
            name="fk_analysis_feature_artifact_object",
        ),
        sa.PrimaryKeyConstraint(
            "feature_version_id", "artifact_id", name="pk_analysis_feature_artifacts"
        ),
    )
    op.create_index(
        "uq_analysis_feature_artifacts_link",
        "analysis_feature_artifacts",
        ["feature_version_id", "artifact_id"],
        unique=True,
    )

    op.create_table(
        "analysis_shots",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("interval_id", sa.String(length=64), nullable=False),
        sa.Column("interval_kind", sa.String(length=16), nullable=False),
        sa.Column("transition_type", sa.String(length=24), nullable=True),
        sa.Column("start_us", sa.BigInteger(), nullable=False),
        sa.Column("end_us", sa.BigInteger(), nullable=False),
        sa.Column("start_frame_index", sa.Integer(), nullable=False),
        sa.Column("end_frame_index_exclusive", sa.Integer(), nullable=False),
        sa.Column("start_pts", sa.BigInteger(), nullable=False),
        sa.Column("end_pts", sa.BigInteger(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "start_us >= 0 AND end_us > start_us", name="ck_analysis_shot_range"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["analysis_runs.id"], name="fk_analysis_shot_run", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_shot_version",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_shots"),
    )
    op.create_index(
        "uq_analysis_shots_version_interval",
        "analysis_shots",
        ["feature_version_id", "interval_id"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_shots_run_start", "analysis_shots", ["run_id", "start_us"], unique=False
    )

    op.create_table(
        "analysis_keyframes",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("keyframe_id", sa.String(length=64), nullable=False),
        sa.Column("shot_interval_id", sa.String(length=64), nullable=False),
        sa.Column("frame_index", sa.Integer(), nullable=False),
        sa.Column("pts", sa.BigInteger(), nullable=False),
        sa.Column("relative_time_us", sa.BigInteger(), nullable=False),
        sa.Column("rank", sa.SmallInteger(), nullable=False),
        sa.Column("quality_window_id", sa.String(length=64), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["analysis_runs.id"], name="fk_analysis_keyframe_run", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_keyframe_version",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_keyframes"),
    )
    op.create_index(
        "uq_analysis_keyframes_version_key",
        "analysis_keyframes",
        ["feature_version_id", "keyframe_id"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_keyframes_run_frame",
        "analysis_keyframes",
        ["run_id", "frame_index"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_keyframes_shot_rank",
        "analysis_keyframes",
        ["run_id", "shot_interval_id", "rank"],
        unique=False,
    )

    op.create_table(
        "analysis_quality_windows",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("quality_window_id", sa.String(length=64), nullable=False),
        sa.Column("shot_interval_id", sa.String(length=64), nullable=False),
        sa.Column("start_us", sa.BigInteger(), nullable=False),
        sa.Column("end_us", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("technical_quality_score", sa.Float(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "start_us >= 0 AND end_us > start_us", name="ck_analysis_quality_range"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["analysis_runs.id"],
            name="fk_analysis_quality_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_quality_version",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_quality_windows"),
    )
    op.create_index(
        "uq_analysis_quality_version_window",
        "analysis_quality_windows",
        ["feature_version_id", "quality_window_id"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_quality_run_time",
        "analysis_quality_windows",
        ["run_id", "start_us"],
        unique=False,
    )

    op.create_table(
        "analysis_audio_runs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=160), nullable=True),
        sa.Column("audio_stream_index", sa.Integer(), nullable=True),
        sa.Column("decoded_sample_count", sa.BigInteger(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["analysis_runs.id"], name="fk_analysis_audio_run", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_audio_version",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_audio_runs"),
    )
    op.create_index(
        "uq_analysis_audio_feature_version",
        "analysis_audio_runs",
        ["feature_version_id"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_audio_run_state",
        "analysis_audio_runs",
        ["run_id", "state"],
        unique=False,
    )

    op.create_table(
        "analysis_visual_features",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("authorization_grant_id", UUID, nullable=False),
        sa.Column("keyframe_id", sa.String(length=64), nullable=False),
        sa.Column("frame_index", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("uncertainty_json", sa.JSON(), nullable=False),
        sa.Column("orb_artifact_id", UUID, nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["analysis_runs.id"],
            name="fk_analysis_visual_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_visual_version",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"],
            ["analysis_grants.id"],
            name="fk_analysis_visual_grant",
        ),
        sa.ForeignKeyConstraint(
            ["orb_artifact_id"],
            ["analysis_artifacts.id"],
            name="fk_analysis_visual_artifact",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_visual_features"),
    )
    op.create_index(
        "uq_analysis_visual_version_keyframe",
        "analysis_visual_features",
        ["feature_version_id", "keyframe_id"],
        unique=True,
    )
    op.create_index(
        "ix_analysis_visual_run_frame",
        "analysis_visual_features",
        ["run_id", "frame_index"],
        unique=False,
    )

    op.create_table(
        "analysis_semantic_features",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("feature_version_id", UUID, nullable=False),
        sa.Column("authorization_grant_id", UUID, nullable=False),
        sa.Column("variant", sa.String(length=24), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=160), nullable=True),
        sa.Column("keyframe_id", sa.String(length=64), nullable=True),
        sa.Column("frame_index", sa.Integer(), nullable=True),
        sa.Column("start_us", sa.BigInteger(), nullable=True),
        sa.Column("end_us", sa.BigInteger(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "variant IN ('IMAGE_EMBEDDING','SCENE_LABELS','ASR_TRANSCRIPT',"
            "'USER_SUBJECT_LABEL')",
            name="ck_analysis_semantic_variant",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["analysis_runs.id"],
            name="fk_analysis_semantic_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["feature_version_id"],
            ["analysis_feature_versions.id"],
            name="fk_analysis_semantic_version",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"],
            ["analysis_grants.id"],
            name="fk_analysis_semantic_grant",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_semantic_features"),
    )
    op.create_index(
        "ix_analysis_semantic_run_variant",
        "analysis_semantic_features",
        ["run_id", "variant", "state"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_semantic_frame",
        "analysis_semantic_features",
        ["run_id", "frame_index"],
        unique=False,
    )

    op.create_table(
        "analysis_transcript_segments",
        sa.Column("id", UUID, nullable=False),
        sa.Column("run_id", UUID, nullable=False),
        sa.Column("semantic_feature_id", UUID, nullable=False),
        sa.Column("authorization_grant_id", UUID, nullable=False),
        sa.Column("clock_run_id", sa.String(length=64), nullable=False),
        sa.Column("start_us", sa.BigInteger(), nullable=False),
        sa.Column("end_us", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.String(length=4096), nullable=False),
        sa.Column("timestamp_granularity", sa.String(length=24), nullable=False),
        sa.CheckConstraint("start_us < end_us", name="ck_analysis_transcript_range"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["analysis_runs.id"],
            name="fk_analysis_transcript_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["semantic_feature_id"],
            ["analysis_semantic_features.id"],
            name="fk_analysis_transcript_feature",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["authorization_grant_id"],
            ["analysis_grants.id"],
            name="fk_analysis_transcript_grant",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_transcript_segments"),
    )
    op.create_index(
        "ix_analysis_transcript_run_time",
        "analysis_transcript_segments",
        ["run_id", "start_us", "end_us"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_transcript_grant",
        "analysis_transcript_segments",
        ["authorization_grant_id"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    for table, statement in (
        ("analysis_runs", sa.text("SELECT COUNT(*) FROM analysis_runs")),
        ("analysis_grants", sa.text("SELECT COUNT(*) FROM analysis_grants")),
    ):
        count = bind.execute(statement).scalar_one()
        if count:
            raise RuntimeError(f"Archive Phase 03.6 {table} history before rollback")
    op.drop_table("analysis_transcript_segments")
    op.drop_table("analysis_semantic_features")
    op.drop_table("analysis_visual_features")
    op.drop_table("analysis_audio_runs")
    op.drop_table("analysis_quality_windows")
    op.drop_table("analysis_keyframes")
    op.drop_table("analysis_shots")
    op.drop_table("analysis_feature_artifacts")
    op.drop_table("analysis_artifacts")
    op.drop_table("analysis_feature_dependencies")
    op.drop_table("analysis_run_modules")
    op.drop_table("analysis_feature_versions")
    op.drop_table("analysis_runs")
    op.drop_table("analysis_grants")
