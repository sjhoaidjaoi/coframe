"""Authorized persistence and artifact access for executable Story renders."""

from __future__ import annotations

import tempfile
import time
from datetime import UTC
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from uuid6 import uuid7

from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    MediaScope,
    StoryOptRun,
    StoryRenderRun,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.control import checkpoint, operation, temporary_path
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.task_queue import TaskQueue
from coframe_backend.storyopt.repository import StoryOptRepository
from coframe_backend.storyrender.engine import (
    STORY_RENDER_ENGINE_VERSION,
    StoryRenderEngine,
)
from coframe_contracts.story_render import (
    StoryRenderPlan,
    StoryRenderRunDetail,
    StoryRenderRunStatus,
    StoryRenderTaskInput,
)
from coframe_contracts.task import TaskStatus, TaskSubmission


class StoryRenderService:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        *,
        storage: MediaStorage | None = None,
        renderer: StoryRenderEngine | None = None,
    ) -> None:
        if not settings.story_render_enabled or settings.app_env == "production":
            raise MediaError(
                code="STORY_RENDER_DISABLED",
                message="Phase 07 story rendering is disabled",
                status_code=403,
            )
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ COMMITTED")
        )
        self.storage = storage or MediaStorage(settings)
        self.queue = TaskQueue(settings, engine)
        self.access = AnalysisAccessService(settings)
        self.renderer = renderer or StoryRenderEngine(
            settings,
            engine,
            storage=self.storage,
        )

    def _scope_id(self, session: Session) -> UUID:
        value = session.scalar(
            select(MediaScope.id).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if value is None:
            raise MediaError(
                code="STORY_RENDER_SCOPE_NOT_FOUND",
                message="Story render media scope is unavailable",
                status_code=404,
            )
        return value

    def _storyopt_plan(
        self,
        session: Session,
        storyopt_run_id: UUID,
        scope_id: UUID,
        *,
        lock: bool = True,
    ) -> tuple[StoryOptRun, StoryRenderPlan]:
        StoryOptRepository(session, scope_id, self.access, self.settings)._run(
            storyopt_run_id,
            lock=lock,
        )
        run = session.get(StoryOptRun, storyopt_run_id)
        if run is None or run.status != "FEASIBLE":
            raise MediaError(
                code="STORY_RENDER_STORYOPT_UNAVAILABLE",
                message="A feasible readable StoryOpt run is required",
                status_code=404,
            )
        value = run.result_json.get("render_plan")
        if not isinstance(value, dict):
            reason = str(run.result_json.get("render_plan_error") or "RENDER_PLAN_NOT_PRESENT")
            raise MediaError(
                code="STORY_RENDER_PLAN_UNSUPPORTED",
                message=f"A supported Story render plan is unavailable: {reason}",
                status_code=409,
            )
        try:
            plan = StoryRenderPlan.model_validate(value)
        except ValueError as exc:
            raise MediaError(
                code="STORY_RENDER_PLAN_INVALID",
                message="Persisted Story render plan is invalid",
                status_code=409,
            ) from exc
        if plan.plan_id != plan.sha256:
            raise MediaError(
                code="STORY_RENDER_PLAN_HASH_MISMATCH",
                message="Story render plan content does not match its identity",
                status_code=409,
            )
        if plan.media_scope != self.settings.resolved_media_scope_code:
            raise MediaError(
                code="STORY_RENDER_PLAN_SCOPE_MISMATCH",
                message="Story render plan belongs to another media scope",
                status_code=403,
            )
        return run, plan

    def create(self, storyopt_run_id: UUID) -> dict[str, Any]:
        started = time.perf_counter()
        control = operation.get()
        temp = temporary_path(self.storage.temp_root, f"{uuid7().hex}.part")
        render_id: UUID | None = None
        with self.sessions() as session:
            scope_id = self._scope_id(session)
            storyopt, plan = self._storyopt_plan(
                session,
                storyopt_run_id,
                scope_id,
                lock=False,
            )
            plan_hash = plan.sha256
            prior = session.scalar(
                select(StoryRenderRun)
                .where(
                    StoryRenderRun.scope_id == scope_id,
                    StoryRenderRun.storyopt_run_id == storyopt.id,
                    StoryRenderRun.plan_sha256 == bytes.fromhex(plan_hash),
                    StoryRenderRun.status == "SUCCEEDED",
                )
                .order_by(StoryRenderRun.created_at.desc())
            )
        if prior is not None and self._content_path(prior).is_file():
            path = self._content_path(prior)
            if self.storage.verify(
                path,
                prior.output_sha256.hex() if prior.output_sha256 else "",
                prior.output_size_bytes or 0,
            ):
                return self._status(prior).model_dump(mode="json") | {"cache_hit": True}
        with self.sessions() as source_session:
            sources = self.renderer.resolve_sources(
                plan,
                session=source_session,
                lock=False,
            )
        with self.sessions.begin() as session:
            checkpoint()
            render_id = uuid7() if control is None else control.artifact_id()
            row = session.get(StoryRenderRun, render_id, with_for_update=True)
            if row is None:
                row = StoryRenderRun(
                    id=render_id,
                    scope_id=scope_id,
                    task_id=None,
                    storyopt_run_id=storyopt.id,
                    plan_id=bytes.fromhex(plan.plan_id),
                    plan_sha256=bytes.fromhex(plan_hash),
                    plan_json=plan.model_dump(mode="json"),
                    status="RUNNING",
                    output_profile=plan.output.model_dump(mode="json"),
                    authorization_snapshot=list(storyopt.authorization_snapshot),
                    timings_json={},
                    created_at=utc_now_naive(),
                )
                session.add(row)
            else:
                if (
                    row.scope_id != scope_id
                    or row.storyopt_run_id != storyopt.id
                    or row.plan_sha256 != bytes.fromhex(plan_hash)
                ):
                    raise MediaError(
                        code="STORY_RENDER_ATTEMPT_IDENTITY_CONFLICT",
                        message="Failed Story render attempt has conflicting identity",
                    )
                row.status = "RUNNING"
                row.plan_json = plan.model_dump(mode="json")
                row.output_profile = plan.output.model_dump(mode="json")
                row.authorization_snapshot = list(storyopt.authorization_snapshot)
                row.output_object_key = None
                row.output_sha256 = None
                row.output_size_bytes = None
                row.validation_json = None
                row.timings_json = {}
                row.error_code = None
                row.error_summary = None
                row.completed_at = None
            session.flush()
        assert render_id is not None
        try:
            limit = self.renderer.available_disk_limit()
            if limit <= 0:
                raise MediaError(
                    code="STORY_RENDER_STORAGE_LIMIT",
                    message="No bounded local storage remains for Story rendering",
                    status_code=507,
                )
            with tempfile.TemporaryDirectory(
                prefix="coframe-story-render-",
                dir=self.storage.temp_root,
            ) as directory:
                validation, timings, quality = self.renderer.render(
                    plan,
                    sources,
                    temp,
                    work_dir=Path(directory),
                    limit=limit,
                )
            digest = validation.sha256
            size_bytes = temp.stat().st_size
            with self.sessions() as source_check:
                current_sources = self.renderer.resolve_sources(
                    plan,
                    session=source_check,
                    lock=False,
                )
            if {asset_id: row.asset.sha256 for asset_id, row in current_sources.items()} != {
                asset_id: row.asset.sha256 for asset_id, row in sources.items()
            }:
                raise MediaError(
                    code="STORY_RENDER_SOURCE_CHANGED_DURING_COMPUTE",
                    message="A Story render source changed before publication",
                    status_code=409,
                )
            with self.sessions.begin() as session:
                checkpoint()
                scope_id = self._scope_id(session)
                _locked_storyopt, locked_plan = self._storyopt_plan(
                    session,
                    storyopt_run_id,
                    scope_id,
                    lock=True,
                )
                if locked_plan.sha256 != plan.sha256:
                    raise MediaError(
                        code="STORY_RENDER_PLAN_CHANGED_DURING_COMPUTE",
                        message="Story render plan changed before publication",
                        status_code=409,
                    )
                locked_row = session.get(
                    StoryRenderRun,
                    render_id,
                    with_for_update=True,
                )
                if locked_row is None:
                    raise MediaError(
                        code="STORY_RENDER_RECORD_MISSING",
                        message="Story render record disappeared before publication",
                    )
                final = self.storage.publish_export(
                    temp,
                    render_id,
                    digest,
                    size_bytes,
                )
                locked_row.output_object_key = final.relative_to(self.storage.root).as_posix()
                locked_row.output_sha256 = bytes.fromhex(digest)
                locked_row.output_size_bytes = size_bytes
                locked_row.validation_json = validation.model_dump(mode="json") | {
                    "quality_review": quality
                }
                locked_row.status = "SUCCEEDED"
                locked_row.timings_json = {
                    **timings,
                    "total_ms": round((time.perf_counter() - started) * 1000),
                }
                locked_row.completed_at = utc_now_naive()
                session.flush()
                return self._status(locked_row).model_dump(mode="json") | {"cache_hit": False}
        except MediaError as exc:
            self.storage.cleanup_temp(temp)
            self._fail(render_id, exc)
            raise
        except (OSError, SQLAlchemyError) as exc:
            self.storage.cleanup_temp(temp)
            self._fail(
                render_id,
                MediaError(
                    code="STORY_RENDER_FAILED",
                    message="Story render file or database operation failed",
                ),
            )
            raise MediaError(
                code="STORY_RENDER_FAILED",
                message="Story render failed before publication",
            ) from exc
        finally:
            self.storage.cleanup_temp(temp)

    def _authorized(
        self,
        session: Session,
        render_id: UUID,
    ) -> tuple[StoryRenderRun, UUID]:
        scope_id = self._scope_id(session)
        row = session.scalar(
            select(StoryRenderRun).where(
                StoryRenderRun.id == render_id,
                StoryRenderRun.scope_id == scope_id,
                StoryRenderRun.status != "WITHDRAWN",
            )
        )
        if row is None:
            raise MediaError(
                code="STORY_RENDER_NOT_FOUND",
                message="Story render is unavailable",
                status_code=404,
            )
        self._storyopt_plan(
            session,
            row.storyopt_run_id,
            scope_id,
            lock=False,
        )
        return row, scope_id

    def detail(self, render_id: UUID) -> StoryRenderRunDetail:
        with self.sessions() as session:
            row, _ = self._authorized(session, render_id)
            return StoryRenderRunDetail(
                run=self._status(row),
                plan=StoryRenderPlan.model_validate(row.plan_json),
                source_authorization_refs=tuple(
                    StoryRenderPlan.model_validate(row.plan_json).source_authorization_refs
                ),
            )

    def get(self, render_id: UUID) -> StoryRenderRunStatus:
        return self.status(render_id)

    def source_identity(
        self,
        submission: TaskSubmission,
    ) -> tuple[str, ...]:
        if not isinstance(submission.input, StoryRenderTaskInput):
            raise ValueError("StoryRenderService requires STORY_RENDER input")
        with self.sessions() as session:
            scope_id = self._scope_id(session)
            storyopt, plan = self._storyopt_plan(
                session,
                submission.input.storyopt_run_id,
                scope_id,
                lock=False,
            )
            sources = self.renderer.resolve_sources(
                plan,
                session=session,
                lock=False,
            )
            return (
                STORY_RENDER_ENGINE_VERSION,
                str(storyopt.id),
                storyopt.input_digest.hex(),
                plan.plan_id,
                plan.sha256,
                *(
                    f"{asset_id}:{row.asset.sha256.hex()}:{row.asset.authorization_reference}"
                    for asset_id, row in sorted(
                        sources.items(),
                        key=lambda item: str(item[0]),
                    )
                ),
            )

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        return self.queue.submit(
            submission,
            self.source_identity(submission),
        )

    def status(self, render_id: UUID) -> StoryRenderRunStatus:
        return self.detail(render_id).run

    def content(self, render_id: UUID) -> tuple[StoryRenderRunStatus, Path]:
        with self.sessions() as session:
            row, _ = self._authorized(session, render_id)
            self._storyopt_plan(
                session,
                row.storyopt_run_id,
                row.scope_id,
                lock=False,
            )
            status = self._status(row)
            if row.status != "SUCCEEDED":
                raise MediaError(
                    code="STORY_RENDER_NOT_READY",
                    message="Story render content is not available",
                    status_code=409,
                )
            path = self._content_path(row)
            if row.output_sha256 is None or row.output_size_bytes is None:
                raise MediaError(
                    code="STORY_RENDER_INTEGRITY_FAILED",
                    message="Story render artifact metadata is incomplete",
                )
            if not self.storage.verify(
                path,
                row.output_sha256.hex(),
                row.output_size_bytes,
            ):
                raise MediaError(
                    code="STORY_RENDER_INTEGRITY_FAILED",
                    message="Story render artifact failed current integrity checks",
                )
            return status, path

    def _content_path(self, row: StoryRenderRun) -> Path:
        if row.output_object_key is None or row.output_sha256 is None:
            raise MediaError(
                code="STORY_RENDER_CONTENT_UNAVAILABLE",
                message="Story render content object is unavailable",
                status_code=404,
            )
        path = self.storage.resolve_export_path(
            row.id,
            row.output_sha256.hex(),
        )
        expected_key = path.relative_to(self.storage.root).as_posix()
        if row.output_object_key != expected_key:
            raise MediaError(
                code="STORY_RENDER_CONTENT_UNAVAILABLE",
                message="Story render content object identity is inconsistent",
                status_code=409,
            )
        return path

    def _fail(self, render_id: UUID, error: MediaError) -> None:
        with self.sessions.begin() as session:
            row = session.get(StoryRenderRun, render_id, with_for_update=True)
            if row is None or row.status != "RUNNING":
                return
            row.status = "FAILED"
            row.error_code = error.code
            row.error_summary = error.message[:500]
            row.completed_at = utc_now_naive()

    @staticmethod
    def _status(row: StoryRenderRun) -> StoryRenderRunStatus:
        return StoryRenderRunStatus(
            render_id=row.id,
            scope_id=row.scope_id,
            task_id=row.task_id,
            storyopt_run_id=row.storyopt_run_id,
            plan_id=row.plan_id.hex(),
            plan_sha256=row.plan_sha256.hex(),
            status=cast(Any, row.status),
            output_sha256=(row.output_sha256.hex() if row.output_sha256 is not None else None),
            output_size_bytes=row.output_size_bytes,
            validation=(dict(row.validation_json) if row.validation_json is not None else None),
            timings={
                key: int(value)
                for key, value in row.timings_json.items()
                if isinstance(value, (int, float))
            },
            error_code=row.error_code,
            error_summary=row.error_summary,
            created_at=row.created_at.replace(tzinfo=UTC),
            completed_at=(
                row.completed_at.replace(tzinfo=UTC) if row.completed_at is not None else None
            ),
        )


__all__ = ["StoryRenderService"]
