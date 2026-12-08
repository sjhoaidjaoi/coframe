"""Server-owned analysis authorization snapshots and revocation checks."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import AnalysisGrant, MediaAsset, MediaScope
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage

AnalysisPurpose = Literal[
    "ORIGINAL_READ",
    "VISUAL_ANALYSIS",
    "AUDIO_FEATURE",
    "SEMANTIC_EMBEDDING",
    "ASR_TRANSCRIPT",
    "SUBJECT_LABEL",
    "EXPORT",
]
ANALYSIS_AUTHORIZATION_SCHEMA = "coframe.analysis-authorization/v1"


class AnalysisGrantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reference: str = Field(min_length=1, max_length=200)
    purposes: list[AnalysisPurpose] = Field(min_length=1)
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def canonical_purposes(self) -> AnalysisGrantRecord:
        if len(self.purposes) != len(set(self.purposes)):
            raise ValueError("Analysis grant purposes must be unique")
        self.purposes = sorted(self.purposes)
        if self.expires_at is not None:
            value = self.expires_at
            if value.tzinfo is None:
                value = value.replace(tzinfo=UTC)
            self.expires_at = value.astimezone(UTC)
        return self


class AnalysisAuthorizationManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["coframe.analysis-authorization/v1"] = (
        "coframe.analysis-authorization/v1"
    )
    scope: str = Field(min_length=1, max_length=64)
    grants: list[AnalysisGrantRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_assets(self) -> AnalysisAuthorizationManifest:
        ids = [item.asset_id for item in self.grants]
        if len(ids) != len(set(ids)):
            raise ValueError("Analysis authorization assets must be unique")
        return self


def load_analysis_manifest(path: Path) -> tuple[AnalysisAuthorizationManifest, str]:
    try:
        raw = path.read_bytes()
        manifest = AnalysisAuthorizationManifest.model_validate_json(raw)
    except OSError as exc:
        raise MediaError(
            code="ANALYSIS_AUTHORIZATION_MANIFEST_UNAVAILABLE",
            message="Analysis authorization manifest is unavailable",
            status_code=403,
        ) from exc
    except ValidationError as exc:
        raise MediaError(
            code="ANALYSIS_AUTHORIZATION_MANIFEST_INVALID",
            message="Analysis authorization manifest is invalid",
            status_code=403,
        ) from exc
    return manifest, hashlib.sha256(raw).hexdigest()


def required_purposes(
    modules: set[str],
    *,
    asr_requested: bool,
    visual_model_requested: bool,
) -> set[AnalysisPurpose]:
    purposes: set[AnalysisPurpose] = {"ORIGINAL_READ"}
    if modules & {"COSHOT", "COKEY", "COQUALITY", "COSENSE_VISUAL"}:
        purposes.add("VISUAL_ANALYSIS")
    if "COAUDIO" in modules or (asr_requested and "COSENSE_ASR" in modules):
        purposes.add("AUDIO_FEATURE")
    if visual_model_requested and "COSENSE_SEMANTIC" in modules:
        purposes.add("SEMANTIC_EMBEDDING")
    if asr_requested and "COSENSE_ASR" in modules:
        purposes.add("ASR_TRANSCRIPT")
    return purposes


class AnalysisGrantService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def snapshot(
        self,
        session: Session,
        asset: MediaAsset,
        *,
        purposes: set[AnalysisPurpose],
    ) -> dict[AnalysisPurpose, AnalysisGrant]:
        path = self.settings.analysis_authorization_manifest
        if path is None:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REQUIRED",
                message="An analysis authorization manifest is required",
                status_code=403,
            )
        manifest, digest = load_analysis_manifest(path)
        if manifest.scope != self.settings.resolved_media_scope_code:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_SCOPE_MISMATCH",
                message="Analysis authorization scope does not match the media scope",
                status_code=403,
            )
        record = next((item for item in manifest.grants if item.asset_id == asset.id), None)
        if (
            record is None
            or record.source_sha256 != asset.sha256.hex()
            or not purposes.issubset(record.purposes)
        ):
            raise MediaError(
                code="ANALYSIS_PURPOSE_NOT_AUTHORIZED",
                message="The current analysis manifest does not authorize every requested purpose",
                status_code=403,
            )
        if record.expires_at is not None and record.expires_at <= datetime.now(UTC):
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_EXPIRED",
                message="Analysis authorization has expired",
                status_code=403,
            )
        # Revalidate the original-media grant through the existing shared resolver.
        MediaSourceResolver(self.settings, MediaStorage(self.settings)).authorize(asset)
        result: dict[AnalysisPurpose, AnalysisGrant] = {}
        now = utc_now_naive()
        for purpose in sorted(purposes):
            latest = session.scalar(
                select(AnalysisGrant)
                .where(
                    AnalysisGrant.scope_id == asset.scope_id,
                    AnalysisGrant.asset_id == asset.id,
                    AnalysisGrant.purpose == purpose,
                )
                .order_by(AnalysisGrant.version.desc())
                .limit(1)
                .with_for_update()
            )
            desired_expiry = (
                record.expires_at.replace(tzinfo=None) if record.expires_at is not None else None
            )
            if (
                latest is not None
                and latest.state == "ACTIVE"
                and latest.reference == record.reference
                and latest.source_manifest_sha256 == bytes.fromhex(digest)
                and latest.expires_at == desired_expiry
            ):
                result[purpose] = latest
                continue
            if (
                latest is not None
                and latest.state == "REVOKED"
                and latest.reference == record.reference
                and latest.source_manifest_sha256 == bytes.fromhex(digest)
            ):
                raise MediaError(
                    code="ANALYSIS_AUTHORIZATION_REVOKED",
                    message=f"Analysis authorization was revoked for {purpose}",
                    status_code=403,
                )
            if latest is not None and latest.state == "ACTIVE":
                latest.state = "REVOKED"
                latest.revoked_at = now
                latest.row_version += 1
            created = AnalysisGrant(
                scope_id=asset.scope_id,
                asset_id=asset.id,
                purpose=purpose,
                reference=record.reference,
                source_manifest_sha256=bytes.fromhex(digest),
                version=(latest.version + 1 if latest is not None else 1),
                state="ACTIVE",
                expires_at=desired_expiry,
                created_at=now,
                row_version=0,
            )
            session.add(created)
            session.flush()
            result[purpose] = created
        return result

    def revoke(
        self,
        session: Session,
        scope_id: UUID,
        asset_id: UUID,
        purpose: AnalysisPurpose,
    ) -> dict[str, object]:
        now = utc_now_naive()
        grant = session.scalar(
            select(AnalysisGrant)
            .where(
                AnalysisGrant.scope_id == scope_id,
                AnalysisGrant.asset_id == asset_id,
                AnalysisGrant.purpose == purpose,
            )
            .order_by(AnalysisGrant.version.desc())
            .limit(1)
            .with_for_update()
        )
        if grant is None:
            raise MediaError(
                code="ANALYSIS_GRANT_NOT_FOUND",
                message="Analysis grant was not found",
                status_code=404,
            )
        if grant.state != "REVOKED":
            grant.state = "REVOKED"
            grant.revoked_at = now
            grant.row_version += 1
        return {
            "grant_id": str(grant.id),
            "purpose": purpose,
            "version": grant.version,
            "state": "REVOKED",
            "logical_invalidated": True,
            "physical_object_deletion": "DEFERRED_TO_RETENTION_POLICY",
        }


class AnalysisAccessService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def current_scope_id(self, session: Session) -> UUID:
        scope = session.scalar(
            select(MediaScope.id).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if scope is None:
            raise MediaError(
                code="ANALYSIS_SCOPE_NOT_FOUND",
                message="Analysis scope was not found",
                status_code=404,
            )
        return scope

    def require(
        self,
        session: Session,
        grant_ids: list[UUID],
        *,
        purposes: set[AnalysisPurpose],
        asset_id: UUID,
        scope_id: UUID,
        lock: bool = False,
    ) -> dict[AnalysisPurpose, AnalysisGrant]:
        query = select(AnalysisGrant).where(
            AnalysisGrant.id.in_(grant_ids),
            AnalysisGrant.asset_id == asset_id,
            AnalysisGrant.scope_id == scope_id,
        )
        if lock:
            query = query.with_for_update()
        grants = list(session.scalars(query))
        now = utc_now_naive()
        current: dict[AnalysisPurpose, AnalysisGrant] = {
            cast(AnalysisPurpose, grant.purpose): grant
            for grant in grants
            if grant.state == "ACTIVE" and (grant.expires_at is None or grant.expires_at > now)
        }
        missing = sorted(purposes - set(current))
        if missing:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REVOKED",
                message=f"Analysis authorization is unavailable for {','.join(missing)}",
                status_code=403,
            )
        self._require_current_manifest(
            session,
            asset_id=asset_id,
            scope_id=scope_id,
            grants=current,
        )
        return current

    def _require_current_manifest(
        self,
        session: Session,
        *,
        asset_id: UUID,
        scope_id: UUID,
        grants: dict[AnalysisPurpose, AnalysisGrant],
    ) -> None:
        path = self.settings.analysis_authorization_manifest
        if path is None:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REQUIRED",
                message="An analysis authorization manifest is required",
                status_code=403,
            )
        manifest, digest = load_analysis_manifest(path)
        if manifest.scope != self.settings.resolved_media_scope_code:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_SCOPE_MISMATCH",
                message="Analysis authorization scope does not match the media scope",
                status_code=403,
            )
        record = next((item for item in manifest.grants if item.asset_id == asset_id), None)
        if record is None:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REVOKED",
                message="The current authorization manifest no longer contains this asset",
                status_code=403,
            )
        asset = session.get(MediaAsset, asset_id)
        if asset is None or asset.scope_id != scope_id:
            raise MediaError(
                code="ANALYSIS_RESULT_UNAVAILABLE",
                message="Analysis result is unavailable",
                status_code=404,
            )
        if record.source_sha256 != asset.sha256.hex():
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REVOKED",
                message="The current authorization manifest no longer matches the source",
                status_code=403,
            )
        expected_digest = bytes.fromhex(digest)
        expected_expiry = (
            record.expires_at.replace(tzinfo=None) if record.expires_at is not None else None
        )
        for purpose, grant in grants.items():
            if (
                purpose not in record.purposes
                or grant.reference != record.reference
                or grant.source_manifest_sha256 != expected_digest
                or grant.expires_at != expected_expiry
            ):
                raise MediaError(
                    code="ANALYSIS_AUTHORIZATION_REVOKED",
                    message=f"The current manifest does not authorize {purpose}",
                    status_code=403,
                )
        MediaSourceResolver(self.settings, MediaStorage(self.settings)).authorize(asset)

    def invalidate_derived(
        self,
        session: Session,
        *,
        scope_id: UUID,
        asset_id: UUID,
        grant_id: UUID,
    ) -> dict[str, object]:
        """Logical revocation is atomic; physical deletion follows retention policy."""

        from coframe_backend.db.models import (
            AnalysisArtifactReference,
            AnalysisFeatureDependency,
            AnalysisFeatureVersion,
            AnalysisRun,
        )

        now = utc_now_naive()
        versions = list(
            session.scalars(
                select(AnalysisFeatureVersion)
                .where(
                    AnalysisFeatureVersion.scope_id == scope_id,
                    AnalysisFeatureVersion.asset_id == asset_id,
                )
                .with_for_update()
            )
        )
        invalidated = {
            version.id
            for version in versions
            if any(
                str(row.get("grant_id")) == str(grant_id)
                for row in version.authorization_snapshot
                if isinstance(row, dict)
            )
        }
        changed = True
        while changed:
            changed = False
            dependency_rows = session.execute(
                select(
                    AnalysisFeatureDependency.feature_version_id,
                    AnalysisFeatureDependency.dependency_version_id,
                ).where(AnalysisFeatureDependency.dependency_version_id.in_(invalidated))
            ).all()
            for owner, dependency in dependency_rows:
                if dependency in invalidated and owner not in invalidated:
                    invalidated.add(owner)
                    changed = True
        for version in versions:
            if version.id in invalidated and version.publication_state != "INVALIDATED":
                version.publication_state = "INVALIDATED"
        references = list(
            session.scalars(
                select(AnalysisArtifactReference)
                .where(
                    AnalysisArtifactReference.scope_id == scope_id,
                    AnalysisArtifactReference.asset_id == asset_id,
                    AnalysisArtifactReference.feature_version_id.in_(invalidated),
                    AnalysisArtifactReference.state == "COMMITTED",
                )
                .with_for_update()
            )
        )
        artifact_ids: set[UUID] = set()
        for reference in references:
            reference.state = "INVALIDATED"
            reference.invalidated_at = now
            artifact_ids.add(reference.artifact_id)
        grant = session.get(AnalysisGrant, grant_id)
        withdrawn = 0
        if grant is not None and grant.purpose == "ORIGINAL_READ":
            runs = session.scalars(
                select(AnalysisRun).where(
                    AnalysisRun.scope_id == scope_id,
                    AnalysisRun.asset_id == asset_id,
                    AnalysisRun.lifecycle.in_(("SUCCEEDED", "PARTIAL")),
                )
            )
            for run in runs:
                run.lifecycle = "WITHDRAWN"
                run.withdrawn_at = now
                withdrawn += 1
        from coframe_backend.db.models import (
            AlignmentInputDependency,
            AlignmentRun,
            EventGraphInputDependency,
            EventGraphRun,
            StoryOptRun,
        )

        alignment_runs = list(
            session.scalars(
                select(AlignmentRun)
                .join(
                    AlignmentInputDependency,
                    AlignmentInputDependency.run_id == AlignmentRun.id,
                )
                .where(
                    AlignmentInputDependency.feature_version_id.in_(invalidated)
                    | (AlignmentInputDependency.authorization_grant_id == grant_id),
                    AlignmentRun.status != "WITHDRAWN",
                )
                .with_for_update()
            )
        )
        for alignment_run in alignment_runs:
            alignment_run.status = "WITHDRAWN"
            alignment_run.completed_at = now
        eventgraph_runs = list(
            session.scalars(
                select(EventGraphRun)
                .join(
                    EventGraphInputDependency,
                    EventGraphInputDependency.run_id == EventGraphRun.id,
                )
                .where(
                    EventGraphInputDependency.feature_version_id.in_(invalidated)
                    | (EventGraphInputDependency.authorization_grant_id == grant_id),
                    EventGraphRun.status != "WITHDRAWN",
                )
                .with_for_update()
            )
        )
        for eventgraph_run in eventgraph_runs:
            eventgraph_run.status = "WITHDRAWN"
            eventgraph_run.completed_at = now
        storyopt_runs = []
        if eventgraph_runs:
            storyopt_runs = list(
                session.scalars(
                    select(StoryOptRun)
                    .where(
                        StoryOptRun.graph_run_id.in_(
                            row.id for row in eventgraph_runs
                        ),
                        StoryOptRun.status != "WITHDRAWN",
                    )
                    .with_for_update()
                )
            )
            for storyopt_run in storyopt_runs:
                storyopt_run.status = "WITHDRAWN"
                storyopt_run.completed_at = now
        result: dict[str, object] = {
            "feature_versions_invalidated": len(invalidated),
            "artifact_references_invalidated": len(references),
            "artifacts_logically_invalidated": len(artifact_ids),
            "runs_withdrawn": withdrawn,
            "alignment_runs_withdrawn": len(alignment_runs),
            "eventgraph_runs_withdrawn": len(eventgraph_runs),
            "storyopt_runs_withdrawn": len(storyopt_runs),
            "physical_artifact_deletion": "DEFERRED_TO_RETENTION_POLICY",
        }
        return result
