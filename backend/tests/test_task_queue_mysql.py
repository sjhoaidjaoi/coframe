from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from uuid import UUID

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.engine import Engine
from uuid6 import uuid7

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import MediaScope, MediaTask, MediaTaskDependency
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import TaskQueue, _transition
from coframe_contracts.task import TaskStage, TaskState, TaskSubmission, ValidationInput


@pytest.fixture
def queue() -> Iterator[tuple[TaskQueue, Engine]]:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    settings = get_settings()
    assert settings.app_env == "test" and settings.db_name.endswith("_test")
    settings = settings.model_copy(update={"media_scope_code": f"task-test-{uuid7()}"})
    engine = create_database_engine(settings)
    queue = TaskQueue(settings, engine)
    try:
        yield queue, engine
    finally:
        with queue.sessions.begin() as session:
            scope = select(MediaScope.id).where(MediaScope.code == queue.scope).scalar_subquery()
            tasks = select(MediaTask.id).where(MediaTask.scope_id == scope).scalar_subquery()
            session.execute(
                delete(MediaTaskDependency).where(MediaTaskDependency.task_id.in_(tasks))
            )
            session.execute(delete(MediaTask).where(MediaTask.scope_id == scope))
            session.execute(delete(MediaScope).where(MediaScope.code == queue.scope))
        engine.dispose()


def _request(queue: TaskQueue, *dependencies: UUID, max_retries: int = 2) -> TaskSubmission:
    return TaskSubmission(
        media_scope=queue.scope,
        input=ValidationInput(task_type="MEDIA_VALIDATION", target="MEDIA", id=uuid7()),
        dependencies=list(dependencies),
        max_retries=max_retries,
    )


@pytest.mark.mysql
def test_concurrent_claim_and_idempotency(queue: tuple[TaskQueue, Engine]) -> None:
    repository, _engine = queue
    submission = _request(repository)
    barrier = Barrier(2)

    def submit_and_claim(worker: str) -> tuple[UUID, bool]:
        row = repository.submit(submission, ("synthetic-test",))
        barrier.wait(timeout=15)
        return row.task_id, repository.claim(worker) is not None

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(submit_and_claim, ["first", "second"])
    assert first[0] == second[0]
    assert first[1] != second[1]
    history = repository.events(first[0], 0, 10)
    assert [event.state for event in history] == [TaskState.QUEUED, TaskState.RUNNING]


@pytest.mark.mysql
def test_lease_recovery_progress_and_fencing(queue: tuple[TaskQueue, Engine]) -> None:
    repository, _engine = queue
    result = repository.submit(_request(repository), ("source",))
    lease = repository.claim("old-worker")
    assert lease is not None
    repository.renew(lease, TaskStage.FFMPEG, 40)
    repository.renew(lease, TaskStage.FFMPEG, 25)
    assert repository.get(result.task_id).progress == 40
    with repository.sessions.begin() as session:
        row = session.get(MediaTask, result.task_id)
        assert row is not None
        with pytest.raises(RuntimeError, match="Invalid task transition"):
            _transition(row, TaskState.CANCELLED)
        row.lease_expires_at = session.scalar(text("SELECT UTC_TIMESTAMP(6)"))
    assert repository.claim("new-worker") is None
    waiting = repository.get(result.task_id)
    assert waiting.state == TaskState.RETRY_WAIT
    assert waiting.error_code == "WORKER_LEASE_EXPIRED"
    assert (waiting.available_at - waiting.updated_at).total_seconds() == 2
    with repository.sessions.begin() as session:
        row = session.get(MediaTask, result.task_id)
        assert row is not None
        row.available_at = session.scalar(text("SELECT UTC_TIMESTAMP(6)"))
    current = repository.claim("new-worker")
    assert current is not None and current.attempt == 2
    assert repository.get(result.task_id).progress is None
    for stale in (lease, replace(current, worker_id="old-worker")):
        with pytest.raises(MediaError) as error:
            repository.renew(stale, TaskStage.FILE_PUBLICATION, None)
        assert error.value.code == "TASK_LEASE_LOST"
    repository.renew(current, TaskStage.OUTPUT_VALIDATION, 98)
    with repository.sessions.begin() as session:
        row, _now = repository.owned(session, current)
        repository.succeed(session, row, uuid7())
    assert repository.get(result.task_id).progress == 100


@pytest.mark.mysql
def test_cancel_and_dependencies(queue: tuple[TaskQueue, Engine]) -> None:
    repository, _engine = queue
    parent = repository.submit(_request(repository), ()).task_id
    child = repository.submit(_request(repository, parent, parent), ()).task_id
    with pytest.raises(MediaError) as error:
        repository.submit(_request(repository, uuid7()), ())
    assert error.value.code == "TASK_DEPENDENCY_INVALID"
    lease = repository.claim("worker")
    assert lease is not None and lease.task_id == parent
    assert repository.claim("other") is None
    assert repository.cancel(parent).state == TaskState.CANCELLING
    repository.fail(lease, "TASK_CANCELLED", retryable=False)
    assert repository.get(parent).state == TaskState.CANCELLED
    assert repository.claim("other") is None
    assert repository.get(child).error_code == "PREREQUISITE_UNSUCCESSFUL"
    waiting = repository.submit(_request(repository), ()).task_id
    assert repository.cancel(waiting).state == TaskState.CANCELLED
    assert repository.claim("other") is None


@pytest.mark.mysql
def test_retry_exhaustion_capacity_and_scope(queue: tuple[TaskQueue, Engine]) -> None:
    repository, engine = queue
    repository.settings = repository.settings.model_copy(update={"media_task_capacity": 1})
    first = repository.submit(_request(repository, max_retries=1), ())
    outside = TaskQueue(
        repository.settings.model_copy(update={"media_scope_code": "synthetic-unrelated-scope"}),
        engine,
    )
    with pytest.raises(MediaError) as foreign:
        outside.get(first.task_id)
    assert foreign.value.code == "TASK_NOT_FOUND"
    with pytest.raises(MediaError) as full:
        repository.submit(_request(repository), ())
    assert full.value.code == "TASK_QUEUE_FULL"
    attempt1 = repository.claim("retry-worker")
    assert attempt1 is not None
    repository.fail(attempt1, "DATABASE_UNAVAILABLE", retryable=True)
    assert repository.claim("retry-worker") is None
    with repository.sessions.begin() as session:
        row = session.get(MediaTask, first.task_id)
        assert row is not None
        row.available_at = session.scalar(text("SELECT UTC_TIMESTAMP(6)"))
    attempt2 = repository.claim("retry-worker")
    assert attempt2 is not None
    repository.fail(attempt2, "DATABASE_UNAVAILABLE", retryable=True)
    assert repository.get(first.task_id).state == TaskState.FAILED
    assert repository.claim("retry-worker") is None
    assert [
        (item.attempt, item.error_code)
        for item in repository.events(first.task_id, 0, 10)
        if item.error_code is not None
    ] == [(1, "DATABASE_UNAVAILABLE"), (2, "DATABASE_UNAVAILABLE")]
    assert repository.submit(_request(repository), ()).state == TaskState.QUEUED
