"""Submission and read authorization for the formal multimodal analysis task."""

from __future__ import annotations

import hashlib
from typing import cast
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from coframe_backend.analysis.grants import (
    AnalysisAccessService,
    AnalysisGrantService,
    AnalysisPurpose,
    required_purposes,
)
from coframe_backend.analysis.pipeline import AnalysisPipeline
from coframe_backend.config import PROJECT_ROOT, Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    AnalysisFeatureVersion,
    AnalysisGrant,
    AnalysisRun,
    AnalysisRunModule,
    MediaAsset,
    MediaMetadata,
    MediaScope,
)
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.derivative_engine import ENGINE_VERSION
from coframe_backend.media.edit_engine import RENDER_ENGINE_VERSION
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.task_queue import TaskQueue
from coframe_contracts.task import AnalysisInput, TaskStatus, TaskSubmission


class AnalysisService:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.engine = engine
        self.queue = TaskQueue(settings, engine)
        self.grants = AnalysisGrantService(settings)
        self.access = AnalysisAccessService(settings)

    def _asset(
        self,
        session: Session,
        asset_id: UUID,
        *,
        verify_path: bool,
    ) -> tuple[MediaAsset, MediaMetadata]:
        storage = MediaStorage(self.settings)
        resolver = MediaSourceResolver(self.settings, storage)
        if verify_path:
            resolved_asset, _path = resolver.resolve(session, asset_id)
        else:
            scope_id = session.scalar(
                select(MediaScope.id).where(
                    MediaScope.code == self.settings.resolved_media_scope_code,
                    MediaScope.environment == self.settings.app_env,
                )
            )
            selected_asset = session.scalar(
                select(MediaAsset).where(
                    MediaAsset.id == asset_id,
                    MediaAsset.scope_id == scope_id,
                )
            )
            if (
                selected_asset is None
                or selected_asset.status != "READY"
                or selected_asset.validation_status != "FULLY_VALIDATED"
            ):
                raise MediaError(
                    code="ANALYSIS_SOURCE_NOT_READY",
                    message="Analysis source is unavailable",
                    status_code=403,
                )
            resolver.authorize(selected_asset)
            resolved_asset = selected_asset
        metadata = session.get(MediaMetadata, resolved_asset.id)
        if metadata is None:
            raise MediaError(
                code="ANALYSIS_METADATA_MISSING",
                message="Analysis source metadata is unavailable",
            )
        return resolved_asset, metadata

    def _purposes(self, submission: AnalysisInput) -> set[AnalysisPurpose]:
        return required_purposes(
            set(submission.requested_modules),
            asr_requested=submission.asr_requested,
            visual_model_requested=submission.visual_model_requested,
        )

    def _identity(
        self,
        submission: AnalysisInput,
        grants: dict[AnalysisPurpose, AnalysisGrant],
        *,
        verify_path: bool,
    ) -> tuple[str, ...]:
        recipe = AnalysisPipeline(self.settings, self.engine)._recipe_digest(submission)
        grant_rows = tuple(
            sorted(
                ":".join(
                    (
                        grant.purpose,
                        str(grant.id),
                        str(grant.version),
                        grant.source_manifest_sha256.hex(),
                    )
                )
                for grant in grants.values()
            )
        )
        return (
            "MULTIMODAL_ANALYSIS",
            recipe,
            *grant_rows,
        )

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        if not self.settings.analysis_enabled or self.settings.app_env == "production":
            raise MediaError(
                code="ANALYSIS_DISABLED",
                message="Multimodal analysis is disabled",
                status_code=403,
            )
        input_value = submission.input
        if not isinstance(input_value, AnalysisInput):
            raise ValueError("AnalysisService requires an analysis submission")
        with self.queue.sessions.begin() as session:
            asset, _metadata = self._asset(session, input_value.asset_id, verify_path=True)
            grants = self.grants.snapshot(session, asset, purposes=self._purposes(input_value))
            identity = (
                f"{asset.id}:{asset.sha256.hex()}:{asset.authorization_reference}",
                *self._identity(input_value, grants, verify_path=True),
            )
        toolchain = hashlib.sha256(
            (PROJECT_ROOT / "infra" / "toolchains" / "ffmpeg.lock.json").read_bytes()
        ).hexdigest()
        return self.queue.submit(
            submission,
            (ENGINE_VERSION, RENDER_ENGINE_VERSION, toolchain, *identity),
        )

    def source_identity(
        self,
        submission: TaskSubmission,
        *,
        verify: bool,
        publication: Session | None = None,
    ) -> tuple[str, ...]:
        input_value = submission.input
        if not isinstance(input_value, AnalysisInput):
            raise ValueError("AnalysisService requires an analysis submission")

        def resolve(session: Session) -> tuple[str, ...]:
            asset, _metadata = self._asset(session, input_value.asset_id, verify_path=verify)
            purposes = self._purposes(input_value)
            grants = {}
            for purpose in sorted(purposes):
                grant = session.scalar(
                    select(AnalysisGrant)
                    .where(
                        AnalysisGrant.scope_id == asset.scope_id,
                        AnalysisGrant.asset_id == asset.id,
                        AnalysisGrant.purpose == purpose,
                        AnalysisGrant.state == "ACTIVE",
                    )
                    .order_by(AnalysisGrant.version.desc())
                    .limit(1)
                )
                if grant is None:
                    raise MediaError(
                        code="ANALYSIS_AUTHORIZATION_REVOKED",
                        message=f"Analysis authorization is unavailable for {purpose}",
                        status_code=403,
                    )
                if grant.expires_at is not None and grant.expires_at <= utc_now_naive():
                    raise MediaError(
                        code="ANALYSIS_AUTHORIZATION_EXPIRED",
                        message=f"Analysis authorization expired for {purpose}",
                        status_code=403,
                    )
                grants[purpose] = grant
            return (
                f"{asset.id}:{asset.sha256.hex()}:{asset.authorization_reference}",
                *self._identity(input_value, grants, verify_path=verify),
            )

        if publication is not None:
            return resolve(publication)
        with self.queue.sessions() as session:
            return resolve(session)

    def assert_readable(self, run_id: UUID) -> AnalysisRun:
        return self._assert_readable(run_id, module=None)

    def assert_module_readable(self, run_id: UUID, module: str) -> AnalysisRun:
        return self._assert_readable(run_id, module=module)

    def revoke(self, asset_id: UUID, purpose: AnalysisPurpose) -> dict[str, object]:
        with self.queue.sessions.begin() as session:
            scope = session.scalar(
                select(MediaScope).where(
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
            revoked = self.grants.revoke(session, scope.id, asset_id, purpose)
            grant_id = UUID(str(revoked["grant_id"]))
            propagation = self.access.invalidate_derived(
                session,
                scope_id=scope.id,
                asset_id=asset_id,
                grant_id=grant_id,
            )
            return {**revoked, **propagation}

    def _assert_readable(self, run_id: UUID, *, module: str | None) -> AnalysisRun:
        with self.queue.sessions() as session:
            run = session.scalar(
                select(AnalysisRun)
                .join(MediaScope)
                .where(
                    AnalysisRun.id == run_id,
                    MediaScope.code == self.settings.resolved_media_scope_code,
                    MediaScope.environment == self.settings.app_env,
                    AnalysisRun.lifecycle != "WITHDRAWN",
                )
            )
            if run is None:
                raise MediaError(
                    code="ANALYSIS_RESULT_UNAVAILABLE",
                    message="Analysis result is unavailable",
                    status_code=404,
                )
            if module is None:
                snapshot = list(run.authorization_snapshot)
            else:
                version = session.scalar(
                    select(AnalysisFeatureVersion)
                    .join(
                        AnalysisRunModule,
                        AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
                    )
                    .where(
                        AnalysisRunModule.run_id == run_id,
                        AnalysisRunModule.module == module,
                        AnalysisFeatureVersion.publication_state == "PUBLISHED",
                    )
                )
                if version is None:
                    raise MediaError(
                        code="ANALYSIS_MODULE_UNAVAILABLE",
                        message="Analysis module result is unavailable",
                        status_code=404,
                    )
                snapshot = list(version.authorization_snapshot)
            grant_ids = [UUID(str(row["grant_id"])) for row in snapshot]
            purposes = {cast(AnalysisPurpose, str(row["purpose"])) for row in snapshot}
            if module is None and "ORIGINAL_READ" in purposes:
                original = next(row for row in snapshot if row["purpose"] == "ORIGINAL_READ")
                grant_ids = [UUID(str(original["grant_id"]))]
                purposes = {"ORIGINAL_READ"}
            self.access.require(
                session,
                grant_ids,
                purposes=purposes,
                asset_id=run.asset_id,
                scope_id=run.scope_id,
            )
            return run
