"""Authorization, dispatch, and publication for scheduled media operations."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from coframe_backend.alignment.pipeline import AlignmentPipeline
from coframe_backend.alignment.service import AlignmentService
from coframe_backend.analysis.pipeline import AnalysisPipeline
from coframe_backend.analysis.service import AnalysisService
from coframe_backend.autoedit.pipeline import AutoEditPipeline
from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import PROJECT_ROOT, Settings
from coframe_backend.db.models import MediaAsset, MediaScope, MediaTask, RenderRun
from coframe_backend.eventgraph.pipeline import EventGraphPipeline
from coframe_backend.eventgraph.service import EventGraphService
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.control import ArtifactKind, operation, stage, verify_storage_owner
from coframe_backend.media.derivative_engine import ENGINE_VERSION
from coframe_backend.media.derivatives import DerivativeService
from coframe_backend.media.edit_engine import RENDER_ENGINE_VERSION
from coframe_backend.media.errors import MediaError
from coframe_backend.media.manifest import import_eligibility, load_manifest, resolve_manifest_path
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.renders import RenderService
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import MediaStorage, sha256_file
from coframe_backend.media.task_artifacts import (
    AttemptJournal,
    attempt_artifact_id,
    recover_attempts,
    scope_prefix,
)
from coframe_backend.media.task_queue import Lease, TaskDeferred, TaskQueue
from coframe_backend.media.validation import MediaValidation
from coframe_backend.storyopt.pipeline import StoryOptPipeline
from coframe_backend.storyopt.service import StoryOptService
from coframe_backend.storyrender.service import StoryRenderService
from coframe_contracts.alignment import AlignmentInput
from coframe_contracts.auto_edit import AutoEditTaskInput
from coframe_contracts.eventgraph import EventGraphInput
from coframe_contracts.story_render import StoryRenderTaskInput
from coframe_contracts.storyopt import StoryOptTaskInput
from coframe_contracts.task import (
    AnalysisInput,
    ImportInput,
    ProxyInput,
    RenderInput,
    TaskStage,
    TaskState,
    TaskStatus,
    TaskSubmission,
    ThumbnailInput,
    ValidationInput,
)

RETRYABLE = frozenset(
    {
        "TASK_TIMEOUT",
        "MEDIA_TOOL_TIMEOUT",
        "MEDIA_TOOL_START_FAILED",
        "MEDIA_TOOL_ISOLATION_FAILED",
        "DATABASE_UNAVAILABLE",
        "MEDIA_IMPORT_BUSY",
        "STORAGE_TEMPORARY_FAILURE",
        "STORAGE_LOCK_LOST",
        "DERIVATIVE_DATABASE_FAILED",
        "DERIVATIVE_STORAGE_FAILED",
        "RENDER_DATABASE_FAILED",
        "RENDER_DATABASE_COMMIT_FAILED",
        "RENDER_STORAGE_FAILED",
        "STORY_RENDER_FAILED",
        "STORY_RENDER_STORAGE_LIMIT",
        "AUTO_EDIT_STORAGE_TEMPORARY_FAILURE",
        "STORAGE_COMMIT_FAILED",
        "MEDIA_DATABASE_COMMIT_FAILED",
        "ANALYSIS_MODEL_TEMPORARY_FAILURE",
        "ANALYSIS_MODEL_TIMEOUT",
        "ANALYSIS_FRAME_DECODE_TIMEOUT",
        "WORKER_SHUTDOWN",
    }
)

logger = logging.getLogger("coframe.worker.artifacts")


def _denied(code: str, message: str) -> MediaError:
    return MediaError(code=code, message=message, status_code=403)


class TaskService:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.engine = engine
        self.queue = TaskQueue(settings, engine)

    def _import_request(self, spec: ImportInput) -> MediaImportRequest:
        path = self.settings.media_authorization_manifest
        inbox = self.settings.media_task_inbox
        if path is None or inbox is None:
            raise _denied("TASK_IMPORT_DISABLED", "Local import manifest and inbox are required")
        manifest, digest = load_manifest(path)
        entry = next((item for item in manifest.assets if item.id == spec.manifest_entry), None)
        if entry is None or not import_eligibility(entry)[0]:
            raise _denied("TASK_IMPORT_NOT_AUTHORIZED", "Import entry is not authorized")
        try:
            source = resolve_manifest_path(inbox, entry.path)
            if not source.resolve().is_relative_to(inbox.resolve()):
                raise ValueError("Inbox boundary")
        except (OSError, ValueError) as exc:
            raise _denied("TASK_IMPORT_PATH_INVALID", "Invalid local inbox entry") from exc
        auth = entry.authorization
        return MediaImportRequest(
            source_path=source,
            sample_class=entry.sample_class,
            device_id=entry.device_id,
            original_status=entry.original_status,
            internal_use_authorized=auth.internal_use_authorized,
            photographer_authorization=auth.photographer_authorization,
            participant_consent=auth.participant_consent,
            derived_from=entry.derived_from,
            authorization_reference=MediaImportService._authorization_reference(
                manifest.dataset_id, digest, entry
            ),
            retention_policy=auth.retention_policy,
            expected_sha256=spec.sha256,
        )

    def _render_sources(self, session: Session, render_id: UUID) -> set[UUID]:
        run = session.scalar(
            select(RenderRun)
            .join(MediaScope)
            .where(
                RenderRun.id == render_id,
                MediaScope.code == self.queue.scope,
                MediaScope.environment == self.settings.app_env,
                RenderRun.status == "SUCCEEDED",
            )
        )
        if run is None:
            raise MediaError(code="RENDER_NOT_FOUND", message="Render not found", status_code=404)
        return {UUID(str(item["original_asset_id"])) for item in run.mappings_json}

    def _authorize_asset(
        self,
        session: Session,
        resolver: MediaSourceResolver,
        asset_id: UUID,
        *,
        verify: bool,
        lock: bool = False,
    ) -> MediaAsset:
        if verify:
            return resolver.resolve(session, asset_id)[0]
        scope = (
            select(MediaScope.id)
            .where(
                MediaScope.code == self.queue.scope,
                MediaScope.environment == self.settings.app_env,
            )
            .scalar_subquery()
        )
        query = select(MediaAsset).where(MediaAsset.id == asset_id, MediaAsset.scope_id == scope)
        asset = session.scalar(
            query.with_for_update().execution_options(populate_existing=True) if lock else query
        )
        if asset is None or asset.status != "READY" or asset.validation_status != "FULLY_VALIDATED":
            raise _denied("TASK_SOURCE_NOT_READY", "Task source is unavailable")
        resolver.authorize(asset)
        return asset

    def _source_identity(
        self,
        submission: TaskSubmission,
        *,
        verify: bool,
        publication: Session | None = None,
    ) -> tuple[str, ...]:
        if self.settings.app_env == "production" or submission.media_scope != self.queue.scope:
            raise _denied("TASK_SCOPE_INVALID", "Task scope is unavailable")
        spec = submission.input
        storage = MediaStorage(self.settings)
        if isinstance(spec, ImportInput):
            request = self._import_request(spec)
            if verify and sha256_file(storage.validate_source(request.source_path)) != spec.sha256:
                raise MediaError(code="TASK_SOURCE_CHANGED", message="Import source digest changed")
            return (request.authorization_reference, spec.sha256)
        if isinstance(spec, AnalysisInput):
            return AnalysisService(self.settings, self.engine).source_identity(
                submission,
                verify=verify,
                publication=publication,
            )
        if isinstance(spec, AlignmentInput):
            return AlignmentService(self.settings, self.engine).source_identity(submission)
        if isinstance(spec, EventGraphInput):
            return EventGraphService(self.settings, self.engine).source_identity(
                submission,
                publication=publication,
            )
        if isinstance(spec, StoryOptTaskInput):
            return StoryOptService(self.settings, self.engine).source_identity(
                submission,
                publication=publication,
            )
        if isinstance(spec, StoryRenderTaskInput):
            return StoryRenderService(
                self.settings,
                self.engine,
            ).source_identity(submission)
        if isinstance(spec, AutoEditTaskInput):
            return AutoEditService(self.settings, self.engine).source_identity(submission)
        resolver = MediaSourceResolver(self.settings, storage)
        with self.queue.sessions() if publication is None else nullcontext(publication) as session:
            if isinstance(spec, RenderInput):
                ids = {clip.asset_id for clip in spec.plan.clips}
                if (
                    len(ids) > self.settings.media_task_max_sources
                    or len(spec.plan.clips) > self.settings.media_max_edit_clips
                    or spec.plan.output.threads > self.settings.media_task_threads
                ):
                    raise MediaError(
                        code="TASK_RESOURCE_LIMIT", message="Render exceeds task limits"
                    )
            elif isinstance(spec, ValidationInput):
                ids = (
                    {spec.id} if spec.target == "MEDIA" else self._render_sources(session, spec.id)
                )
            else:
                if spec.profile.threads > self.settings.media_task_threads:
                    raise MediaError(
                        code="TASK_RESOURCE_LIMIT", message="Profile exceeds task limits"
                    )
                ids = {spec.asset_id}
            assets = (
                self._authorize_asset(
                    session, resolver, item, verify=verify, lock=publication is not None
                )
                for item in sorted(ids)
            )
            return tuple(
                f"{asset.id}:{asset.sha256.hex()}:{asset.authorization_reference}"
                for asset in assets
            )

    def _identity(
        self,
        submission: TaskSubmission,
        *,
        verify: bool,
        publication: Session | None = None,
    ) -> tuple[str, ...]:
        lock = PROJECT_ROOT / "infra" / "toolchains" / "ffmpeg.lock.json"
        toolchain = hashlib.sha256(lock.read_bytes()).hexdigest()
        return (
            ENGINE_VERSION,
            RENDER_ENGINE_VERSION,
            toolchain,
            *self._source_identity(submission, verify=verify, publication=publication),
        )

    def submit(self, submission: TaskSubmission) -> TaskStatus:
        if isinstance(submission.input, AlignmentInput):
            return AlignmentService(self.settings, self.engine).submit(submission)
        if isinstance(submission.input, AnalysisInput):
            return AnalysisService(self.settings, self.engine).submit(submission)
        if isinstance(submission.input, EventGraphInput):
            return EventGraphService(self.settings, self.engine).submit(submission)
        if isinstance(submission.input, StoryOptTaskInput):
            return StoryOptService(self.settings, self.engine).submit(submission)
        if isinstance(submission.input, StoryRenderTaskInput):
            return StoryRenderService(self.settings, self.engine).submit(submission)
        if isinstance(submission.input, AutoEditTaskInput):
            return AutoEditService(self.settings, self.engine).submit(submission)
        return self.queue.submit(submission, self._identity(submission, verify=True))

    def result(self, task_id: UUID) -> TaskStatus:
        result = self.queue.get(task_id)
        if result.state != TaskState.SUCCEEDED or result.result_id is None:
            raise MediaError(
                code="TASK_RESULT_UNAVAILABLE",
                message="Task result is unavailable",
                status_code=409,
            )
        submission = self.queue.payload(task_id)
        spec = submission.input
        if isinstance(spec, AlignmentInput):
            AlignmentService(self.settings, self.engine).source_identity(submission)
        elif isinstance(spec, EventGraphInput):
            EventGraphService(self.settings, self.engine).source_identity(submission)
        else:
            self._source_identity(submission, verify=not isinstance(spec, ImportInput))
        if isinstance(spec, AnalysisInput):
            assert result.result_id is not None
            AnalysisService(self.settings, self.engine).assert_readable(result.result_id)
            return result
        if isinstance(spec, AlignmentInput):
            assert result.result_id is not None
            AlignmentService(self.settings, self.engine).assert_readable(result.result_id)
            return result
        if isinstance(spec, EventGraphInput):
            assert result.result_id is not None
            EventGraphService(self.settings, self.engine).assert_readable(result.result_id)
            return result
        if isinstance(spec, StoryOptTaskInput):
            assert result.result_id is not None
            StoryOptService(self.settings, self.engine).assert_readable(result.result_id)
            return result
        if isinstance(spec, StoryRenderTaskInput):
            assert result.result_id is not None
            StoryRenderService(self.settings, self.engine).get(result.result_id)
            return result
        if isinstance(spec, AutoEditTaskInput):
            assert result.result_id is not None
            AutoEditService(self.settings, self.engine).get(result.result_id)
            return result
        if isinstance(spec, (ThumbnailInput, ProxyInput)):
            DerivativeService(self.settings, self.engine).lookup(spec.asset_id, result.result_id)
        elif isinstance(spec, RenderInput) or (
            isinstance(spec, ValidationInput) and spec.target == "RENDER"
        ):
            RenderService(self.settings, self.engine).content(result.result_id)
        else:
            resolver = MediaSourceResolver(self.settings, MediaStorage(self.settings))
            with self.queue.sessions() as session:
                resolver.resolve(session, result.result_id)
        return result

    def _execute(self, lease: Lease) -> UUID:
        spec = lease.submission.input
        if isinstance(spec, AnalysisInput):
            return AnalysisPipeline(self.settings, self.engine).run(lease)
        if isinstance(spec, AlignmentInput):
            return AlignmentPipeline(self.settings, self.engine).run(lease)
        if isinstance(spec, EventGraphInput):
            return EventGraphPipeline(self.settings, self.engine).run(lease)
        if isinstance(spec, StoryOptTaskInput):
            return StoryOptPipeline(self.settings, self.engine).run(lease)
        if isinstance(spec, StoryRenderTaskInput):
            render = StoryRenderService(
                self.settings,
                self.engine,
            ).create(spec.storyopt_run_id)
            return UUID(render["render_id"])
        if isinstance(spec, AutoEditTaskInput):
            return AutoEditPipeline(self.settings, self.engine).run(lease)
        if isinstance(spec, ImportInput):
            service = MediaImportService(self.settings, self.engine)
            return service.import_one(self._import_request(spec)).asset.id
        if isinstance(spec, (ThumbnailInput, ProxyInput)):
            derivative = DerivativeService(self.settings, self.engine).create(
                spec.asset_id, spec.profile
            )
            return UUID(derivative["id"])
        if isinstance(spec, RenderInput):
            render = RenderService(self.settings, self.engine).create(spec.plan)
            return UUID(render["id"])
        runner = MediaToolRunner(self.settings)
        if spec.target == "RENDER":
            _, path = RenderService(self.settings, self.engine, runner=runner).content(spec.id)
        else:
            resolver = MediaSourceResolver(self.settings, MediaStorage(self.settings))
            with self.queue.sessions() as session:
                _, path = resolver.resolve(session, spec.id)
        importer = MediaImportService(self.settings, self.engine, runner=runner)
        with importer.storage_lock():
            stage(TaskStage.OUTPUT_VALIDATION)
            probe = MediaProbe(runner, self.settings).probe(
                path,
                sha256=sha256_file(path),
                size_bytes=path.stat().st_size,
            )
            validation = MediaValidation(runner).validate(path, probe)
        if validation.status != "FULLY_VALIDATED" or validation.errors:
            raise MediaError(
                code="MEDIA_VALIDATION_FAILED", message="Full decode validation failed"
            )
        return spec.id

    def execute(self, lease: Lease, stop: Event, heartbeat: Callable[[], None]) -> None:
        def authorize(publication: Session | None) -> None:
            if isinstance(lease.submission.input, AlignmentInput):
                current_identity = AlignmentService(self.settings, self.engine).source_identity(
                    lease.submission,
                    publication=publication,
                )
            elif isinstance(lease.submission.input, EventGraphInput):
                current_identity = EventGraphService(self.settings, self.engine).source_identity(
                    lease.submission,
                    publication=publication,
                )
            elif isinstance(lease.submission.input, StoryRenderTaskInput):
                current_identity = StoryRenderService(
                    self.settings,
                    self.engine,
                ).source_identity(lease.submission)
            elif isinstance(lease.submission.input, StoryOptTaskInput):
                current_identity = StoryOptService(
                    self.settings,
                    self.engine,
                ).source_identity(
                    lease.submission,
                    publication=publication,
                )
            elif isinstance(lease.submission.input, AutoEditTaskInput):
                current_identity = AutoEditService(
                    self.settings,
                    self.engine,
                ).source_identity(lease.submission)
            else:
                current_identity = self._identity(
                    lease.submission,
                    verify=False,
                    publication=publication,
                )
            if current_identity != lease.source_identity:
                raise _denied(
                    "TASK_SOURCE_CHANGED", "Task source identity or authorization changed"
                )
            for task_id in lease.submission.dependencies:
                result = self.queue.get(task_id)
                if result.state != TaskState.SUCCEEDED or result.result_id is None:
                    raise _denied("TASK_DEPENDENCY_INVALID", "Task prerequisite is unavailable")
                submission = self.queue.payload(task_id)
                self._source_identity(submission, verify=False, publication=publication)
                if isinstance(submission.input, ImportInput):
                    resolver = MediaSourceResolver(self.settings, MediaStorage(self.settings))
                    with (
                        self.queue.sessions() if publication is None else nullcontext(publication)
                    ) as session:
                        self._authorize_asset(
                            session,
                            resolver,
                            result.result_id,
                            verify=False,
                            lock=publication is not None,
                        )

        journal = AttemptJournal(MediaStorage(self.settings), lease)
        control = AttemptControl(self.queue, lease, stop, heartbeat, authorize, journal)
        token = operation.set(control)
        succeeded = False
        try:
            control.checkpoint()
            journal.start()
            for task_id in lease.submission.dependencies:
                self.result(task_id)
            result_id = self._execute(lease)
            if control.publication_row is None:
                with self.queue.sessions.begin() as session:
                    control.fence(session, publishing=False)
                    control.complete(session, result_id)
            succeeded = True
        except TaskDeferred as deferred:
            try:
                journal.finish()
            except OSError as error:
                logger.warning(
                    "task_deferral_journal_cleanup_failed",
                    extra={"error_type": type(error).__name__},
                )
            self.queue.defer(
                lease,
                deferred.stage,
                deferred.reason,
            )
        except (MediaError, SQLAlchemyError, OSError) as error:
            if isinstance(error, MediaError):
                code = error.code
            elif isinstance(error, SQLAlchemyError):
                code = "DATABASE_UNAVAILABLE"
            else:
                code = "STORAGE_TEMPORARY_FAILURE"
            logger.error(
                "task_execution_failed",
                extra={"task_id": str(lease.task_id), "error_code": code},
                exc_info=error,
            )
            if code != "TASK_LEASE_LOST":
                try:
                    self.queue.fail(lease, code, retryable=code in RETRYABLE)
                except MediaError as exc:
                    if exc.code != "TASK_LEASE_LOST":
                        raise
        except (TypeError, ValueError, RuntimeError) as error:
            logger.error(
                "task_internal_error",
                extra={
                    "task_id": str(lease.task_id),
                    "error_code": "TASK_INTERNAL_ERROR",
                    "error_type": type(error).__name__,
                },
                exc_info=error,
            )
            self.queue.fail(
                lease,
                "TASK_INTERNAL_ERROR",
                retryable=False,
            )
        finally:
            operation.reset(token)
            if succeeded:
                try:
                    journal.finish()
                except OSError as error:
                    logger.warning(
                        "task_recovery_deferred", extra={"error_type": type(error).__name__}
                    )

    def recover(self) -> None:
        storage = MediaStorage(self.settings)
        if (
            next(
                storage.temp_root.glob(f"{scope_prefix(self.queue.scope)}*-publication.json"), None
            )
            is not None
        ):
            importer = MediaImportService(self.settings, self.engine, storage=storage)
            recover_attempts(self.queue, storage, importer)


class AttemptControl:
    def __init__(
        self,
        queue: TaskQueue,
        lease: Lease,
        stop: Event,
        heartbeat: Callable[[], None],
        authorize: Callable[[Session | None], None],
        journal: AttemptJournal,
    ) -> None:
        self.queue = queue
        self.lease = lease
        self.stop = stop
        self.heartbeat = heartbeat
        self.authorize = authorize
        self.journal = journal
        self.deadline = time.monotonic() + queue.settings.media_task_timeout_seconds
        self.next_poll = 0.0
        self.stage = TaskStage.SOURCE_VALIDATION
        self.expected_us: int | None = None
        self.publication_row: MediaTask | None = None
        self._authorizing = False

    def _authorize(self, publication: Session | None) -> None:
        if self._authorizing:
            return
        self._authorizing = True
        try:
            self.authorize(publication)
        finally:
            self._authorizing = False

    def checkpoint(self, *, encoded_us: int | None = None) -> None:
        now = time.monotonic()
        if now >= self.deadline:
            raise MediaError(code="TASK_TIMEOUT", message="Task exceeded its time limit")
        if self.publication_row is not None:
            return
        if self.stop.is_set():
            raise MediaError(code="WORKER_SHUTDOWN", message="Worker is shutting down")
        if now < self.next_poll:
            return
        verify_storage_owner()
        progress = None
        if self.expected_us and encoded_us is not None:
            progress = min(95, max(0, 95 * encoded_us // self.expected_us))
        self.queue.renew(self.lease, self.stage, progress)
        self._authorize(None)
        self.heartbeat()
        self.next_poll = now + 0.75

    def set_stage(self, stage: TaskStage, *, expected_us: int | None = None) -> None:
        self.stage, self.expected_us = stage, expected_us
        self.next_poll = 0.0
        self.checkpoint()

    def fence(self, session: Session, *, publishing: bool) -> None:
        self.set_stage(TaskStage.FILE_PUBLICATION if publishing else self.stage)
        self._authorize(session)
        self.publication_row, _now = self.queue.owned(session, self.lease)

    def complete(self, session: Session, result_id: UUID) -> None:
        assert self.publication_row is not None
        self.checkpoint()
        verify_storage_owner()
        self._authorize(session)
        self.queue.mark_persistence(session, self.publication_row)
        self.queue.succeed(session, self.publication_row, result_id)

    def temp_prefix(self) -> str:
        return self.journal.prefix

    def artifact_id(self, kind: ArtifactKind = "render") -> UUID:
        return attempt_artifact_id(self.lease.task_id, self.lease.attempt, kind)

    def track_file(self, path: Path, digest: str, size: int) -> None:
        verify_storage_owner()
        self.journal.record(path, digest, size)
