"""Submit and authorize StoryOpt tasks."""

from __future__ import annotations

import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.config import Settings
from coframe_backend.db.models import (
    EventGraphInput,
    EventGraphRun,
    MediaScope,
)
from coframe_backend.eventgraph.repository import EventGraphRepository
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import TaskQueue
from coframe_contracts.storyopt import StoryOptTaskInput
from coframe_contracts.task import TaskStatus, TaskSubmission
from eventgraph import EventGraphResultV2
from storyopt import ALGORITHM_VERSION, StoryOptConfig

STORYOPT_SCHEMA = "coframe.storyopt-run/v1"


class StoryOptService:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        if not settings.storyopt_enabled or settings.app_env == "production":
            raise MediaError(
                code="STORYOPT_DISABLED",
                message="StoryOpt is disabled",
                status_code=403,
            )
        self.settings = settings
        self.engine = engine
        self.queue = TaskQueue(settings, engine)
        self.access = AnalysisAccessService(settings)
        self.config = StoryOptConfig()

    def _scope_id(self, session: Session) -> UUID:
        value = session.scalar(
            select(MediaScope.id).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if value is None:
            raise MediaError(
                code="STORYOPT_SCOPE_NOT_FOUND",
                message="StoryOpt media scope is unavailable",
                status_code=404,
            )
        return value

    def _graph(
        self,
        session: Session,
        graph_run_id: UUID,
        scope_id: UUID,
    ) -> tuple[EventGraphRun, EventGraphResultV2]:
        EventGraphRepository(session, scope_id, self.access)._run(graph_run_id)
        run = session.scalar(
            select(EventGraphRun).where(
                EventGraphRun.id == graph_run_id,
                EventGraphRun.scope_id == scope_id,
                EventGraphRun.status.in_(("OK", "PARTIAL")),
            )
        )
        if run is None:
            raise MediaError(
                code="STORYOPT_EVENTGRAPH_UNAVAILABLE",
                message="A successful EventGraph version is required",
                status_code=404,
            )
        payload = {
            key: value
            for key, value in run.result_json.items()
            if key != "dependency_identity"
        }
        try:
            graph = EventGraphResultV2.model_validate_json(
                json.dumps(payload)
            )
        except ValueError as exc:
            raise MediaError(
                code="STORYOPT_EVENTGRAPH_V2_REQUIRED",
                message="StoryOpt requires EventGraph candidate contract v2",
                status_code=409,
            ) from exc
        if not graph.candidates:
            raise MediaError(
                code="STORYOPT_EVENTGRAPH_CANDIDATES_EMPTY",
                message="EventGraph returned no StoryOpt-ready candidates",
                status_code=409,
            )
        return run, graph

    def _identity(
        self,
        input_value: StoryOptTaskInput,
        *,
        session: Session | None = None,
    ) -> tuple[str, ...]:
        if session is None:
            with self.queue.sessions() as own:
                return self._identity(input_value, session=own)
        scope_id = self._scope_id(session)
        graph_run, graph = self._graph(
            session,
            input_value.graph_run_id,
            scope_id,
        )
        inputs = list(
            session.scalars(
                select(EventGraphInput)
                .where(EventGraphInput.run_id == graph_run.id)
                .order_by(EventGraphInput.asset_id)
            )
        )
        return (
            str(graph_run.id),
            graph_run.input_digest.hex(),
            graph.graph_token,
            graph.schema_version,
            ALGORITHM_VERSION,
            self.config.sha256,
            self.digest({"prompt": input_value.prompt}).hex(),
            *(
                f"music:{value}" for value in input_value.requested_music_ids
            ),
            *(
                f"graph-input:{row.asset_id}:{row.analysis_run_id}:"
                f"{row.feature_bundle_digest.hex()}"
                for row in inputs
            ),
        )

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        if not isinstance(submission.input, StoryOptTaskInput):
            raise ValueError("StoryOptService requires a STORY_OPT input")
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
        if not isinstance(submission.input, StoryOptTaskInput):
            raise ValueError("StoryOptService requires a STORY_OPT input")
        with (
            self.queue.sessions()
            if publication is None
            else nullcontext(publication)
        ) as session:
            return self._identity(submission.input, session=session)

    def assert_readable(self, run_id: UUID) -> None:
        from coframe_backend.storyopt.repository import StoryOptRepository

        with self.queue.sessions() as session:
            StoryOptRepository(
                session,
                self._scope_id(session),
                self.access,
            ).detail(run_id)

    def music_manifest_digest(self) -> str | None:
        path = self.settings.storyopt_music_manifest
        if path is None:
            return None
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    @staticmethod
    def digest(value: object) -> bytes:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).digest()


__all__ = ["STORYOPT_SCHEMA", "StoryOptService"]
