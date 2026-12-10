"""MySQL state transitions for the local media task queue."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Engine, func, select, text
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session, aliased

from coframe_backend.config import Settings
from coframe_backend.db.models import MediaScope, MediaTask, MediaTaskDependency, MediaTaskEvent
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.errors import MediaError
from coframe_contracts.task import (
    TASK_SCHEMA,
    TaskEvent,
    TaskStage,
    TaskState,
    TaskStatus,
    TaskSubmission,
)

ACTIVE = (TaskState.RUNNING, TaskState.VALIDATING, TaskState.CANCELLING)
WAITING = (TaskState.QUEUED, TaskState.RETRY_WAIT)
TERMINAL = (TaskState.SUCCEEDED, TaskState.CANCELLED, TaskState.FAILED)
TRANSITIONS = {
    TaskState.QUEUED: {TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED},
    TaskState.RETRY_WAIT: {TaskState.RUNNING, TaskState.CANCELLED, TaskState.FAILED},
    TaskState.RUNNING: {
        TaskState.VALIDATING,
        TaskState.CANCELLING,
        TaskState.RETRY_WAIT,
        TaskState.FAILED,
        TaskState.SUCCEEDED,
    },
    TaskState.VALIDATING: {
        TaskState.CANCELLING,
        TaskState.RETRY_WAIT,
        TaskState.FAILED,
        TaskState.SUCCEEDED,
    },
    TaskState.CANCELLING: {TaskState.CANCELLED},
    TaskState.SUCCEEDED: set(),
    TaskState.CANCELLED: set(),
    TaskState.FAILED: set(),
}


@dataclass(frozen=True, slots=True)
class Lease:
    task_id: UUID
    worker_id: str
    attempt: int
    submission: TaskSubmission
    source_identity: tuple[str, ...]


class TaskDeferred(Exception):
    """Release coordination task execution until submitted children finish."""

    def __init__(self, stage: TaskStage, reason: str) -> None:
        super().__init__(reason)
        self.stage = stage
        self.reason = reason


def _now(session: Session) -> datetime:
    return cast(datetime, session.scalar(text("SELECT UTC_TIMESTAMP(6)")))


def _utc(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)


def _transition(row: MediaTask, state: TaskState) -> None:
    if state not in TRANSITIONS[TaskState(row.state)]:
        raise RuntimeError(f"Invalid task transition {row.state} -> {state}")
    row.state = state


def _record(session: Session, row: MediaTask, now: datetime) -> None:
    row.updated_at = now
    row.event_sequence += 1
    session.add(
        MediaTaskEvent(
            task_id=row.id,
            sequence=row.event_sequence,
            attempt=row.attempt,
            worker_id=row.worker_id,
            state=row.state,
            stage=row.stage,
            progress=row.progress,
            error_code=row.error_code,
            created_at=now,
        )
    )


class TaskQueue:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ COMMITTED")
        )
        self.scope = settings.resolved_media_scope_code

    def _scope(self, session: Session, *, create: bool = False) -> UUID | None:
        query = select(MediaScope.id).where(
            MediaScope.code == self.scope,
            MediaScope.environment == self.settings.app_env,
        )
        if create:
            stmt = insert(MediaScope).values(code=self.scope, environment=self.settings.app_env)
            session.execute(stmt.on_duplicate_key_update(code=stmt.inserted.code))
            query = query.with_for_update()
        return session.scalar(query)

    def submit(self, submission: TaskSubmission, source_identity: tuple[str, ...]) -> TaskStatus:
        if self.settings.app_env == "production" or submission.media_scope != self.scope:
            raise MediaError(
                code="TASK_SCOPE_INVALID", message="Task scope is unavailable", status_code=403
            )
        dependencies = sorted(set(submission.dependencies))
        snapshot = submission.model_dump(mode="json")
        snapshot["dependencies"] = [str(item) for item in dependencies]
        key = hashlib.sha256(
            json.dumps(
                [
                    self.scope,
                    TASK_SCHEMA,
                    snapshot["input"],
                    snapshot["dependencies"],
                    source_identity,
                ],
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).digest()
        with self.sessions.begin() as session:
            scope_id = self._scope(session, create=True)
            if scope_id is None:
                raise MediaError(code="TASK_SCOPE_INVALID", message="Task scope is unavailable")
            prior = session.scalar(
                select(MediaTask)
                .where(MediaTask.scope_id == scope_id, MediaTask.idempotency_key == key)
                .with_for_update()
            )
            if prior is not None:
                return self._status(prior)
            pending = session.scalar(
                select(func.count())
                .select_from(MediaTask)
                .where(MediaTask.scope_id == scope_id, MediaTask.state.in_(ACTIVE + WAITING))
            )
            if pending is not None and pending >= self.settings.media_task_capacity:
                raise MediaError(
                    code="TASK_QUEUE_FULL", message="Task queue is full", status_code=429
                )
            if dependencies:
                found = set(
                    session.scalars(
                        select(MediaTask.id).where(
                            MediaTask.scope_id == scope_id, MediaTask.id.in_(dependencies)
                        )
                    )
                )
                if found != set(dependencies):
                    raise MediaError(
                        code="TASK_DEPENDENCY_INVALID",
                        message="Prerequisite not found in this scope",
                    )
            now = _now(session)
            row = MediaTask(
                scope_id=scope_id,
                schema_version=TASK_SCHEMA,
                task_type=submission.input.task_type,
                input_json=snapshot,
                idempotency_key=key,
                source_identity=list(source_identity),
                priority=submission.priority,
                state=TaskState.QUEUED,
                stage=TaskStage.WAITING,
                attempt=0,
                event_sequence=0,
                max_retries=submission.max_retries,
                available_at=now,
                cancel_requested=False,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            session.add_all(
                MediaTaskDependency(task_id=row.id, prerequisite_id=item) for item in dependencies
            )
            _record(session, row, now)
            return self._status(row)

    def _row(self, session: Session, task_id: UUID, *, lock: bool = False) -> MediaTask:
        query = (
            select(MediaTask)
            .join(MediaScope)
            .where(
                MediaTask.id == task_id,
                MediaScope.code == self.scope,
                MediaScope.environment == self.settings.app_env,
            )
        )
        # Avoid locking MediaScope during a task update or final publication.
        if lock:
            scope_id = self._scope(session)
            query = (
                select(MediaTask)
                .where(MediaTask.id == task_id, MediaTask.scope_id == scope_id)
                .with_for_update()
            )
        row = session.scalar(query)
        if row is None:
            raise MediaError(code="TASK_NOT_FOUND", message="Task not found", status_code=404)
        return row

    def claim(self, worker_id: str) -> Lease | None:
        with self.sessions.begin() as session:
            scope_id = self._scope(session)
            if scope_id is None:
                return None
            now = _now(session)
            expired = session.scalars(
                select(MediaTask)
                .where(
                    MediaTask.scope_id == scope_id,
                    MediaTask.state.in_(ACTIVE),
                    MediaTask.lease_expires_at <= now,
                )
                .order_by(MediaTask.lease_expires_at, MediaTask.id)
                .limit(8)
                .with_for_update(skip_locked=True)
            )
            for expired_row in expired:
                self._failure(session, expired_row, now, "WORKER_LEASE_EXPIRED", retryable=True)
            prerequisite = aliased(MediaTask)
            deps = (
                select(MediaTaskDependency.task_id)
                .join(prerequisite, prerequisite.id == MediaTaskDependency.prerequisite_id)
                .where(MediaTaskDependency.task_id == MediaTask.id)
            )
            blocked = session.scalars(
                select(MediaTask)
                .where(
                    MediaTask.scope_id == scope_id,
                    MediaTask.state.in_(WAITING),
                    deps.where(
                        prerequisite.state.in_((TaskState.FAILED, TaskState.CANCELLED))
                    ).exists(),
                )
                .order_by(MediaTask.id)
                .limit(8)
                .with_for_update(skip_locked=True)
            )
            for blocked_row in blocked:
                self._failure(
                    session, blocked_row, now, "PREREQUISITE_UNSUCCESSFUL", retryable=False
                )
            session.flush()
            row = session.scalar(
                select(MediaTask)
                .where(
                    MediaTask.scope_id == scope_id,
                    MediaTask.state.in_(WAITING),
                    MediaTask.available_at <= now,
                    ~deps.where(prerequisite.state != TaskState.SUCCEEDED).exists(),
                )
                .order_by(MediaTask.priority.desc(), MediaTask.available_at, MediaTask.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return None
            _transition(row, TaskState.RUNNING)
            row.attempt += 1
            row.worker_id = worker_id
            row.started_at = row.started_at or now
            row.lease_expires_at = now + timedelta(seconds=self.settings.media_task_lease_seconds)
            row.stage = TaskStage.SOURCE_VALIDATION
            row.error_code = row.error_message = None
            _record(session, row, now)
            return Lease(
                row.id,
                worker_id,
                row.attempt,
                TaskSubmission.model_validate(row.input_json),
                tuple(row.source_identity),
            )

    def owned(
        self, session: Session, lease: Lease, *, allow_cancellation: bool = False
    ) -> tuple[MediaTask, datetime]:
        row = self._row(session, lease.task_id, lock=True)
        now = _now(session)
        if (
            row.attempt != lease.attempt
            or row.worker_id != lease.worker_id
            or row.state not in ACTIVE
            or row.lease_expires_at is None
            or row.lease_expires_at <= now
        ):
            raise MediaError(
                code="TASK_LEASE_LOST", message="Task lease is no longer valid", status_code=409
            )
        if row.cancel_requested and not allow_cancellation:
            raise MediaError(code="TASK_CANCELLED", message="Task was cancelled", status_code=409)
        return row, now

    def renew(self, lease: Lease, stage: TaskStage, progress: int | None) -> None:
        with self.sessions.begin() as session:
            row, now = self.owned(session, lease)
            row.lease_expires_at = now + timedelta(seconds=self.settings.media_task_lease_seconds)
            if stage == TaskStage.OUTPUT_VALIDATION and row.state == TaskState.RUNNING:
                _transition(row, TaskState.VALIDATING)
            if progress is not None:
                progress = max(row.progress or 0, min(99, progress))
            else:
                progress = row.progress
            if (stage, progress) != (row.stage, row.progress):
                row.stage, row.progress = stage, progress
                _record(session, row, now)
            row.updated_at = now

    def succeed(
        self,
        session: Session,
        row: MediaTask,
        result_id: UUID,
    ) -> None:
        now = _now(session)
        if row.lease_expires_at is None or row.lease_expires_at <= now:
            raise MediaError(
                code="TASK_LEASE_LOST",
                message="Task lease expired before persistence",
                status_code=409,
            )
        _transition(row, TaskState.SUCCEEDED)
        row.result_id = result_id
        row.progress = 100
        row.stage = TaskStage.COMPLETE
        row.completed_at = now
        row.lease_expires_at = None
        _record(session, row, now)

    def mark_persistence(self, session: Session, row: MediaTask) -> None:
        row.stage = TaskStage.DATABASE_PERSISTENCE
        _record(session, row, _now(session))

    def fail(self, lease: Lease, code: str, *, retryable: bool) -> None:
        with self.sessions.begin() as session:
            row, now = self.owned(session, lease, allow_cancellation=True)
            self._failure(session, row, now, code, retryable=retryable)

    def _failure(
        self,
        session: Session,
        row: MediaTask,
        now: datetime,
        code: str,
        *,
        retryable: bool,
    ) -> None:
        if row.cancel_requested:
            state = TaskState.CANCELLED
            code = "TASK_CANCELLED"
        elif retryable and row.attempt <= row.max_retries:
            state = TaskState.RETRY_WAIT
            row.available_at = now + timedelta(seconds=min(2**row.attempt, 30))
        else:
            state = TaskState.FAILED
        _transition(row, state)
        row.lease_expires_at = None
        row.error_code = code
        row.error_message = code.replace("_", " ").lower()[:160]
        if state in TERMINAL:
            row.completed_at = now
        _record(session, row, now)

    def cancel(self, task_id: UUID) -> TaskStatus:
        with self.sessions.begin() as session:
            row = self._row(session, task_id, lock=True)
            now = _now(session)
            if row.state in WAITING:
                row.cancel_requested = True
                self._failure(session, row, now, "TASK_CANCELLED", retryable=False)
            elif row.state in ACTIVE and not row.cancel_requested:
                _transition(row, TaskState.CANCELLING)
                row.cancel_requested = True
                _record(session, row, now)
            return self._status(row)

    def retry_failed(self, task_id: UUID) -> TaskStatus:
        """Explicitly requeue a terminal failed task without changing its input."""

        with self.sessions.begin() as session:
            row = self._row(session, task_id, lock=True)
            if row.state != TaskState.FAILED:
                raise MediaError(
                    code="TASK_RETRY_NOT_ALLOWED",
                    message="Only failed tasks can be explicitly retried",
                    status_code=409,
                )
            now = _now(session)
            row.state = TaskState.QUEUED
            row.stage = TaskStage.WAITING
            row.progress = None
            row.attempt = 0
            row.max_retries = min(4, row.max_retries + 1)
            row.worker_id = None
            row.lease_expires_at = None
            row.cancel_requested = False
            row.result_id = None
            row.error_code = None
            row.error_message = None
            row.available_at = now
            row.completed_at = None
            _record(session, row, now)
            return self._status(row)

    def defer(self, lease: Lease, stage: TaskStage, reason: str) -> None:
        """Release a lease without consuming a retry or publishing a result."""

        with self.sessions.begin() as session:
            row, now = self.owned(session, lease)
            _transition(row, TaskState.RETRY_WAIT)
            # Coordination yields are not failed attempts. Reusing the attempt
            # number keeps the retry budget reserved for actual operation errors.
            row.attempt = max(0, row.attempt - 1)
            row.worker_id = None
            row.lease_expires_at = None
            row.available_at = now + timedelta(seconds=min(2.0, self.settings.worker_poll_interval))
            row.stage = stage
            row.error_code = "AUTO_EDIT_WAITING"
            row.error_message = reason[:160]
            _record(session, row, now)

    def get(self, task_id: UUID) -> TaskStatus:
        with self.sessions() as session:
            return self._status(self._row(session, task_id))

    def payload(self, task_id: UUID) -> TaskSubmission:
        with self.sessions() as session:
            return TaskSubmission.model_validate(self._row(session, task_id).input_json)

    def list_tasks(self, limit: int, offset: int) -> list[TaskStatus]:
        with self.sessions() as session:
            rows = session.scalars(
                select(MediaTask)
                .where(MediaTask.scope_id == self._scope(session))
                .order_by(MediaTask.created_at.desc(), MediaTask.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return [self._status(row) for row in rows]

    def events(self, task_id: UUID, after: int, limit: int) -> list[TaskEvent]:
        with self.sessions() as session:
            self._row(session, task_id)
            events = session.scalars(
                select(MediaTaskEvent)
                .where(MediaTaskEvent.task_id == task_id, MediaTaskEvent.sequence > after)
                .order_by(MediaTaskEvent.sequence)
                .limit(limit)
            )
            return [
                TaskEvent(
                    sequence=row.sequence,
                    attempt=row.attempt,
                    worker_id=row.worker_id,
                    state=TaskState(row.state),
                    stage=TaskStage(row.stage),
                    progress=row.progress,
                    error_code=row.error_code,
                    created_at=row.created_at.replace(tzinfo=UTC),
                )
                for row in events
            ]

    def consistency(self) -> dict[str, object]:
        with self.sessions() as session:
            scope = self._scope(session)
            now = _now(session)
            base = select(func.count()).select_from(MediaTask).where(MediaTask.scope_id == scope)
            invalid = session.scalar(
                base.where(
                    (MediaTask.state.in_(ACTIVE) != MediaTask.lease_expires_at.is_not(None))
                    | (MediaTask.state.in_(TERMINAL) != MediaTask.completed_at.is_not(None))
                    | ((MediaTask.state == TaskState.SUCCEEDED) != MediaTask.result_id.is_not(None))
                )
            )
            expired = session.scalar(
                base.where(MediaTask.state.in_(ACTIVE), MediaTask.lease_expires_at <= now)
            )
            return {
                "schema_version": TASK_SCHEMA,
                "media_scope": self.scope,
                "task_count": session.scalar(base),
                "invalid": invalid,
                "expired_pending_recovery": expired,
                "consistent": invalid == 0 and expired == 0,
            }

    def _status(self, row: MediaTask) -> TaskStatus:
        data: dict[str, Any] = {
            col.name: getattr(row, col.name)
            for col in MediaTask.__table__.columns
            if col.name in TaskStatus.model_fields
        }
        for field in (
            "lease_expires_at",
            "available_at",
            "created_at",
            "started_at",
            "updated_at",
            "completed_at",
        ):
            data[field] = _utc(data[field])
        return TaskStatus.model_validate(data | {"task_id": row.id, "media_scope": self.scope})
