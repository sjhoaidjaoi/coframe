"""Create, identify, and read automatic edit coordination runs."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from uuid6 import uuid7

from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import AutoEditRun, MediaScope
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.task_queue import TaskQueue
from coframe_backend.storyrender.engine import STORY_RENDER_ENGINE_VERSION
from coframe_contracts.auto_edit import (
    AutoEditRunDetail,
    AutoEditRunStatus,
    AutoEditTaskInput,
)
from coframe_contracts.task import TaskStatus, TaskSubmission
from storyopt import ALGORITHM_VERSION, StoryOptConfig


class AutoEditService:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        if not settings.auto_edit_enabled or settings.app_env == "production":
            raise MediaError(
                code="AUTO_EDIT_DISABLED",
                message="Automatic edit orchestration is disabled",
                status_code=403,
            )
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ_COMMITTED")
        )
        self.queue = TaskQueue(settings, engine)
        self.storage = MediaStorage(settings)

    def _scope_id(self, session: Session) -> UUID:
        scope_id = session.scalar(
            select(MediaScope.id).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if scope_id is None:
            raise MediaError(
                code="AUTO_EDIT_SCOPE_NOT_FOUND",
                message="Automatic edit media scope is unavailable",
                status_code=404,
            )
        return scope_id

    def source_identity(
        self,
        submission: TaskSubmission,
    ) -> tuple[str, ...]:
        if not isinstance(submission.input, AutoEditTaskInput):
            raise ValueError("AutoEditService requires AUTO_EDIT input")
        with self.sessions() as session:
            scope_id = self._scope_id(session)
            resolver = MediaSourceResolver(self.settings, self.storage)
            assets = [
                resolver.resolve(session, asset_id) for asset_id in submission.input.asset_ids
            ]
            return (
                "coframe.auto-edit/v1.1",
                ALGORITHM_VERSION,
                StoryOptConfig().sha256,
                STORY_RENDER_ENGINE_VERSION,
                *(
                    f"{asset.id}:{asset.sha256.hex()}:{asset.authorization_reference}"
                    for asset, _path in sorted(
                        assets,
                        key=lambda item: str(item[0].id),
                    )
                ),
                hashlib.sha256(
                    json.dumps(
                        {
                            "prompt": submission.input.prompt,
                            "music": sorted(submission.input.requested_music_ids),
                            "scope": str(scope_id),
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                ).hexdigest(),
                (
                    hashlib.sha256(
                        self.settings.storyopt_music_manifest.read_bytes()
                    ).hexdigest()
                    if self.settings.storyopt_music_manifest is not None
                    and self.settings.storyopt_music_manifest.is_file()
                    else "music-manifest:none"
                ),
            )

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        if not isinstance(submission.input, AutoEditTaskInput):
            raise ValueError("AutoEditService requires AUTO_EDIT input")
        if len(submission.input.asset_ids) != len(set(submission.input.asset_ids)):
            raise MediaError(
                code="AUTO_EDIT_ASSET_DUPLICATE",
                message="Automatic edit assets must be unique",
                status_code=422,
            )
        status = self.queue.submit(
            submission,
            self.source_identity(submission),
        )
        self.ensure_run(status.task_id)
        return status

    def ensure_run(self, task_id: UUID) -> AutoEditRun:
        status = self.queue.get(task_id)
        if not isinstance(status, TaskStatus):
            raise TypeError("Task status contract is invalid")
        submission = self.queue.payload(task_id)
        if not isinstance(submission.input, AutoEditTaskInput):
            raise ValueError("AUTO_EDIT task payload is invalid")
        with self.sessions.begin() as session:
            row = session.scalar(
                select(AutoEditRun).where(AutoEditRun.task_id == task_id).with_for_update()
            )
            if row is not None:
                return row
            scope_id = self._scope_id(session)
            digest = hashlib.sha256(
                json.dumps(
                    submission.input.model_dump(mode="json"),
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ).digest()
            now = utc_now_naive()
            row = AutoEditRun(
                id=uuid7(),
                scope_id=scope_id,
                task_id=task_id,
                prompt=submission.input.prompt,
                asset_ids=[str(value) for value in submission.input.asset_ids],
                requested_music_ids=list(submission.input.requested_music_ids),
                input_digest=digest,
                status="RUNNING",
                stage="ANALYSIS",
                progress=0,
                analysis_task_ids={},
                analysis_run_ids={},
                timings_json={},
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            return row

    def get(self, run_id: UUID) -> dict[str, Any]:
        with self.sessions() as session:
            row = self._run(session, run_id)
            return self._status(row).model_dump(mode="json")

    def cancel(self, run_id: UUID) -> dict[str, Any]:
        with self.sessions.begin() as session:
            row = self._run(session, run_id)
            if row.status in {"SUCCEEDED", "FAILED", "INFEASIBLE", "CANCELLED"}:
                return self._status(row).model_dump(mode="json")
            child_ids = [
                *(UUID(str(value)) for value in row.analysis_task_ids.values()),
                *(
                    value
                    for value in (
                        row.alignment_task_id,
                        row.eventgraph_task_id,
                        row.storyopt_task_id,
                        row.render_task_id,
                    )
                    if value is not None
                ),
            ]
            row.status = "CANCELLED"
            row.stage = "FAILED"
            row.error_code = "AUTO_EDIT_CANCELLED"
            row.error_summary = "Automatic edit run was cancelled"
            row.updated_at = utc_now_naive()
            row.completed_at = utc_now_naive()
            task_id = row.task_id
        self.queue.cancel(task_id)
        for child_id in child_ids:
            try:
                self.queue.cancel(child_id)
            except MediaError:
                continue
        return self.get(run_id)

    def retry(self, run_id: UUID) -> dict[str, Any]:
        with self.sessions.begin() as session:
            row = self._run(session, run_id)
            if row.status != "FAILED":
                raise MediaError(
                    code="AUTO_EDIT_RETRY_NOT_ALLOWED",
                    message="Only failed automatic edit runs can be retried",
                    status_code=409,
                )
            stage = (
                "RENDER"
                if row.render_task_id is not None
                else "STORY_OPT"
                if row.storyopt_task_id is not None
                else "EVENT_GRAPH"
                if row.eventgraph_task_id is not None
                else "ALIGNMENT"
                if row.alignment_task_id is not None
                else "ANALYSIS"
            )
            child_ids = [
                *(UUID(str(value)) for value in row.analysis_task_ids.values()),
                *(
                    value
                    for value in (
                        row.alignment_task_id,
                        row.eventgraph_task_id,
                        row.storyopt_task_id,
                        row.render_task_id,
                    )
                    if value is not None
                ),
            ]
            row.status = "RUNNING"
            row.stage = stage
            row.error_code = None
            row.error_summary = None
            row.completed_at = None
            row.updated_at = utc_now_naive()
            task_id = row.task_id
        for child_id in child_ids:
            child = self.queue.get(child_id)
            if child.state.value == "FAILED":
                self.queue.retry_failed(child_id)
        parent = self.queue.get(task_id)
        if parent.state.value == "FAILED":
            self.queue.retry_failed(task_id)
        return self.get(run_id)

    def detail(self, run_id: UUID) -> AutoEditRunDetail:
        with self.sessions() as session:
            row = self._run(session, run_id)
            task_ids = [
                *(UUID(str(value)) for value in row.analysis_task_ids.values()),
                *(
                    value
                    for value in (
                        row.alignment_task_id,
                        row.eventgraph_task_id,
                        row.storyopt_task_id,
                        row.render_task_id,
                    )
                    if value is not None
                ),
            ]
            child_tasks = {
                str(task_id): self.queue.get(task_id).model_dump(mode="json")
                for task_id in task_ids
            }
            return AutoEditRunDetail(
                run=self._status(row),
                child_tasks=child_tasks,
            )

    def _run(self, session: Session, run_id: UUID) -> AutoEditRun:
        scope_id = self._scope_id(session)
        row = session.scalar(
            select(AutoEditRun).where(
                AutoEditRun.id == run_id,
                AutoEditRun.scope_id == scope_id,
                AutoEditRun.status != "WITHDRAWN",
            )
        )
        if row is None:
            raise MediaError(
                code="AUTO_EDIT_NOT_FOUND",
                message="Automatic edit run is unavailable",
                status_code=404,
            )
        return row

    @staticmethod
    def _status(row: AutoEditRun) -> AutoEditRunStatus:
        return AutoEditRunStatus(
            run_id=row.id,
            scope_id=row.scope_id,
            task_id=row.task_id,
            status=row.status,  # type: ignore[arg-type]
            stage=row.stage,  # type: ignore[arg-type]
            progress=row.progress,
            asset_ids=[UUID(str(value)) for value in row.asset_ids],
            prompt=row.prompt,
            requested_music_ids=list(row.requested_music_ids),
            analysis_task_ids={
                str(key): UUID(str(value)) for key, value in row.analysis_task_ids.items()
            },
            analysis_run_ids={
                str(key): UUID(str(value)) for key, value in row.analysis_run_ids.items()
            },
            alignment_task_id=row.alignment_task_id,
            alignment_run_id=row.alignment_run_id,
            eventgraph_task_id=row.eventgraph_task_id,
            eventgraph_run_id=row.eventgraph_run_id,
            storyopt_task_id=row.storyopt_task_id,
            storyopt_run_id=row.storyopt_run_id,
            render_task_id=row.render_task_id,
            render_run_id=row.render_run_id,
            timings={
                key: int(value)
                for key, value in row.timings_json.items()
                if isinstance(value, (int, float))
            },
            error_code=row.error_code,
            error_summary=row.error_summary,
            created_at=row.created_at.replace(tzinfo=UTC),
            updated_at=row.updated_at.replace(tzinfo=UTC),
            completed_at=(
                row.completed_at.replace(tzinfo=UTC) if row.completed_at is not None else None
            ),
        )


__all__ = ["AutoEditService"]
