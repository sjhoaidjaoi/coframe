"""Submit and authorize cross-device alignment tasks."""

from __future__ import annotations

import hashlib
from contextlib import nullcontext
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from coalign import CoAlignConfig
from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.config import Settings
from coframe_backend.db.models import (
    AnalysisFeatureVersion,
    AnalysisRun,
    AnalysisRunModule,
    MediaScope,
)
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import TaskQueue
from coframe_contracts.alignment import AlignmentInput
from coframe_contracts.task import TaskStatus, TaskSubmission

ALIGNMENT_SCHEMA = "coframe.alignment-run/v1"
ALIGNMENT_VERSION = "coframe.coalign/v0.1.1"


class AlignmentService:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        if not settings.alignment_enabled or settings.app_env == "production":
            raise MediaError(
                code="ALIGNMENT_DISABLED",
                message="CoAlign is disabled",
                status_code=403,
            )
        self.settings = settings
        self.engine = engine
        self.queue = TaskQueue(settings, engine)
        self.access = AnalysisAccessService(settings)
        self.config = CoAlignConfig()

    def _scope_id(self, session: Session) -> UUID:
        scope = session.scalar(
            select(MediaScope.id).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if scope is None:
            raise MediaError(
                code="ALIGNMENT_SCOPE_NOT_FOUND",
                message="Alignment media scope is unavailable",
                status_code=404,
            )
        return scope

    def _identity(
        self, input_value: AlignmentInput, *, session: Session | None = None
    ) -> tuple[str, ...]:
        if session is None:
            with self.queue.sessions() as own:
                return self._identity(input_value, session=own)
        scope_id = self._scope_id(session)
        repository = AnalysisRepository(session, scope_id, self.access)
        rows: list[str] = []
        for selection in input_value.assets:
            run = session.scalar(
                select(AnalysisRun).where(
                    AnalysisRun.id == selection.analysis_run_id,
                    AnalysisRun.asset_id == selection.asset_id,
                    AnalysisRun.scope_id == scope_id,
                    AnalysisRun.lifecycle != "WITHDRAWN",
                )
            )
            if run is None:
                raise MediaError(
                    code="ALIGNMENT_INPUT_UNAVAILABLE",
                    message="Alignment input analysis run is unavailable",
                    status_code=403,
                )
            repository._run(run.id)
            versions = list(
                session.scalars(
                    select(AnalysisFeatureVersion.id)
                    .join(
                        AnalysisRunModule,
                        AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
                    )
                    .where(
                        AnalysisRunModule.run_id == run.id,
                        AnalysisFeatureVersion.publication_state == "PUBLISHED",
                    )
                    .order_by(AnalysisFeatureVersion.id)
                )
            )
            rows.append(
                ":".join(
                    (
                        str(run.id),
                        str(run.asset_id),
                        run.source_sha256.hex(),
                        run.recipe_digest.hex(),
                        *(str(version_id) for version_id in versions),
                    )
                )
            )
        return (ALIGNMENT_SCHEMA, ALIGNMENT_VERSION, self.config.sha256, *sorted(rows))

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        input_value = submission.input
        if not isinstance(input_value, AlignmentInput):
            raise ValueError("AlignmentService requires a cross-device alignment input")
        with self.queue.sessions() as session:
            identity = self._identity(input_value, session=session)
        return self.queue.submit(submission, identity)

    def source_identity(
        self,
        submission: TaskSubmission,
        *,
        publication: Session | None = None,
    ) -> tuple[str, ...]:
        input_value = submission.input
        if not isinstance(input_value, AlignmentInput):
            raise ValueError("AlignmentService requires a cross-device alignment input")
        with (
            self.queue.sessions() if publication is None else nullcontext(publication)
        ) as session:
            return self._identity(input_value, session=session)

    def assert_readable(self, run_id: UUID) -> None:
        from coframe_backend.alignment.repository import AlignmentRepository

        with self.queue.sessions() as session:
            AlignmentRepository(
                session,
                self._scope_id(session),
                self.access,
            ).detail(run_id)

    @staticmethod
    def bundle_digest(value: object) -> bytes:
        encoded = (
            __import__("json")
            .dumps(
                value,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
            .encode("utf-8")
        )
        return hashlib.sha256(encoded).digest()
