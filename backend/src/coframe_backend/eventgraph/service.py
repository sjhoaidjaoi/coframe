"""Submit and authorize alignment-bound EventGraph tasks."""

from __future__ import annotations

import hashlib
from contextlib import nullcontext
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from coframe_backend.alignment.repository import AlignmentRepository
from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.config import Settings
from coframe_backend.db.models import (
    AlignmentInput,
    AlignmentRun,
    AnalysisFeatureVersion,
    AnalysisRunModule,
    EventGraphRun,
    MediaScope,
)
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import TaskQueue
from coframe_contracts.eventgraph import EventGraphInput
from coframe_contracts.task import TaskStatus, TaskSubmission
from eventgraph import EventGraphConfig

EVENTGRAPH_SCHEMA = "coframe.eventgraph-run/v2"
EVENTGRAPH_VERSION = "coframe.eventgraph/v0.1.1"


class EventGraphService:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        if not settings.eventgraph_enabled or settings.app_env == "production":
            raise MediaError(
                code="EVENTGRAPH_DISABLED",
                message="EventGraph is disabled",
                status_code=403,
            )
        self.settings = settings
        self.engine = engine
        self.queue = TaskQueue(settings, engine)
        self.access = AnalysisAccessService(settings)
        self.config = EventGraphConfig()

    def _scope_id(self, session: Session) -> UUID:
        scope = session.scalar(
            select(MediaScope.id).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if scope is None:
            raise MediaError(
                code="EVENTGRAPH_SCOPE_NOT_FOUND",
                message="EventGraph media scope is unavailable",
                status_code=404,
            )
        return scope

    def _alignment(self, session: Session, run_id: UUID, scope_id: UUID) -> AlignmentRun:
        run = session.scalar(
            select(AlignmentRun).where(
                AlignmentRun.id == run_id,
                AlignmentRun.scope_id == scope_id,
                AlignmentRun.status.in_(("SUCCEEDED", "PARTIAL")),
            )
        )
        if run is None:
            raise MediaError(
                code="EVENTGRAPH_ALIGNMENT_UNAVAILABLE",
                message="EventGraph alignment input is unavailable",
                status_code=404,
            )
        AlignmentRepository(session, scope_id, self.access)._run(run_id)
        return run

    def _identity(
        self,
        input_value: EventGraphInput,
        *,
        session: Session | None = None,
    ) -> tuple[str, ...]:
        if session is None:
            with self.queue.sessions() as own:
                return self._identity(input_value, session=own)
        scope_id = self._scope_id(session)
        alignment = self._alignment(session, input_value.alignment_run_id, scope_id)
        inputs = list(
            session.scalars(
                select(AlignmentInput)
                .where(AlignmentInput.run_id == alignment.id)
                .order_by(AlignmentInput.asset_id)
            )
        )
        if len(inputs) < 2:
            raise MediaError(
                code="EVENTGRAPH_ALIGNMENT_UNAVAILABLE",
                message="EventGraph alignment input set is incomplete",
                status_code=404,
            )
        rows: list[str] = [
            str(alignment.id),
            alignment.input_digest.hex(),
            EVENTGRAPH_SCHEMA,
            EVENTGRAPH_VERSION,
            self.config.sha256,
            *(
                f"{row.asset_id}:{row.analysis_run_id}:{row.feature_bundle_digest.hex()}"
                for row in inputs
            ),
            *(
                f"constraint:{row.source_shot_id}:{row.target_shot_id}:"
                f"{row.relation}:{row.source_ref}"
                for row in input_value.constraints
            ),
        ]
        if input_value.prior_graph_run_id is not None:
            prior = session.scalar(
                select(EventGraphRun).where(
                    EventGraphRun.id == input_value.prior_graph_run_id,
                    EventGraphRun.scope_id == scope_id,
                    EventGraphRun.status != "WITHDRAWN",
                )
            )
            if prior is None:
                raise MediaError(
                    code="EVENTGRAPH_PRIOR_VERSION_UNAVAILABLE",
                    message="Prior EventGraph version is unavailable",
                    status_code=404,
                )
            rows.append(f"prior:{prior.id}:{prior.input_digest.hex()}")
        versions = list(
            session.scalars(
                select(AnalysisFeatureVersion.id)
                .join(
                    AnalysisRunModule,
                    AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
                )
                .where(
                    AnalysisRunModule.run_id.in_(
                        row.analysis_run_id for row in inputs
                    ),
                    AnalysisFeatureVersion.publication_state == "PUBLISHED",
                )
                .order_by(AnalysisFeatureVersion.id)
            )
        )
        rows.extend(f"feature:{version_id}" for version_id in versions)
        return tuple(rows)

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        if not isinstance(submission.input, EventGraphInput):
            raise ValueError("EventGraphService requires an EVENT_GRAPH input")
        return self.queue.submit(
            submission,
            self._identity(submission.input),
        )

    def source_identity(
        self,
        submission: TaskSubmission,
        *,
        publication: Session | None = None,
    ) -> tuple[str, ...]:
        if not isinstance(submission.input, EventGraphInput):
            raise ValueError("EventGraphService requires an EVENT_GRAPH input")
        with (
            self.queue.sessions() if publication is None else nullcontext(publication)
        ) as session:
            return self._identity(submission.input, session=session)

    def assert_readable(self, run_id: UUID) -> None:
        from coframe_backend.eventgraph.repository import EventGraphRepository

        with self.queue.sessions() as session:
            EventGraphRepository(
                session,
                self._scope_id(session),
                self.access,
            ).detail(run_id)

    @staticmethod
    def digest(value: object) -> bytes:
        import json

        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).digest()
