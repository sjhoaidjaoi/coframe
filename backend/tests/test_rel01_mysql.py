"""REL-01 fault checkpoints against the isolated MySQL integration server."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from backend.tests.test_media_mysql_integration import media_integration as media_integration
from backend.tests.test_task_queue_mysql import queue as queue
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from uuid6 import uuid7

from coframe_backend.config import Settings
from coframe_backend.db.models import MediaImportRun
from coframe_backend.main import create_app
from coframe_backend.media import derivatives
from coframe_backend.media.control import checkpoint
from coframe_backend.media.errors import MediaError
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import MediaStorage, sha256_file
from coframe_backend.media.task_artifacts import AttemptJournal, attempt_artifact_id
from coframe_backend.media.task_queue import TaskQueue
from coframe_backend.media.task_service import TaskService
from coframe_backend.worker.main import WorkerLoop
from coframe_contracts.derivative import DerivativeProfile
from coframe_contracts.task import (
    ImportInput,
    TaskStage,
    TaskState,
    TaskSubmission,
    ThumbnailInput,
    ValidationInput,
)

pytestmark = pytest.mark.mysql


@pytest.fixture
def rel_media(media_integration: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield media_integration
    # The shared fixture checks the guarded downgrade after its test-only teardown.
    with media_integration["engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE d FROM media_derivatives d JOIN media_assets a ON d.asset_id=a.id "
                "JOIN media_scopes s ON a.scope_id=s.id WHERE s.code LIKE 'rel01-%'"
            )
        )


WORKER_FAULT = """
import sys
from pathlib import Path
from threading import Event

from sqlalchemy import event
from sqlalchemy.orm import Session

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media import derivatives
from coframe_backend.media.control import operation
from coframe_backend.media.task_service import AttemptControl
from coframe_backend.worker.main import WorkerLoop

phase, marker = sys.argv[1:]
settings = get_settings()
assert settings.app_env == 'test' and settings.db_name.endswith('_test')
engine = create_database_engine(settings)
worker = WorkerLoop(settings, engine)

def pause():
    Path(marker).touch(exist_ok=False)
    Event().wait(30)
    raise RuntimeError('Test did not terminate worker at the fault checkpoint')

if phase == 'claimed':
    assert worker.tasks.queue.claim(worker.worker_id) is not None
    pause()
elif phase == 'partial':
    def generate(_runner, _source, temp, *_args):
        temp.write_bytes(b'incomplete staged output')
        pause()
    derivatives.generate = generate
else:
    @event.listens_for(Session, 'before_commit')
    def stop_before_commit(_session):
        control = operation.get()
        if isinstance(control, AttemptControl) and control.publication_row is not None:
            pause()
worker.run_once()
"""


def _setting(integration: dict[str, Any], scope: str) -> Settings:
    settings: Settings = integration["settings"]
    return settings.model_copy(
        update={
            "media_scope_code": scope,
            "media_test_root": integration["temporary_root"] / scope,
            "media_task_inbox": integration["source_root"],
            "media_authorization_manifest": integration["manifest"],
            "media_task_worker_enabled": True,
            "media_task_api_enabled": True,
            "media_task_lease_seconds": 5,
        }
    )


def _thumbnail(service: TaskService, source: Path) -> TaskSubmission:
    media = MediaImportService(service.settings, service.engine).import_one(
        MediaImportRequest(
            source_path=source,
            sample_class="SYNTHETIC",
            device_id="SYNTHETIC",
            original_status="UNKNOWN",
            internal_use_authorized=True,
            photographer_authorization="NOT_APPLICABLE",
            participant_consent="NOT_APPLICABLE",
            derived_from=None,
            authorization_reference="rel01-synthetic-authorization",
            retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
        )
    )
    return TaskSubmission(
        media_scope=service.queue.scope,
        input=ThumbnailInput(
            task_type="THUMBNAIL_GENERATION",
            asset_id=media.asset.id,
            profile=DerivativeProfile(kind="thumbnail", long_edge=320, quality=4),
        ),
        max_retries=1,
    )


def _validation(repository: TaskQueue) -> TaskSubmission:
    return TaskSubmission(
        media_scope=repository.scope,
        input=ValidationInput(task_type="MEDIA_VALIDATION", target="MEDIA", id=uuid7()),
    )


def _restart_until_success(service: TaskService, task_id: UUID) -> None:
    worker = WorkerLoop(service.settings, service.engine)
    worker.worker_id = "rel01-replacement-worker"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        assert worker.run(cycles=1) == 0
        if service.queue.get(task_id).state in (TaskState.SUCCEEDED, TaskState.FAILED):
            break
        time.sleep(0.1)
    result = service.result(task_id)
    assert result.state == TaskState.SUCCEEDED and result.attempt == 2


@pytest.mark.parametrize("phase", ["claimed", "partial", "published"])
def test_process_crash_recovers_the_actual_work(rel_media, phase: str) -> None:
    media_integration = rel_media
    settings = _setting(media_integration, f"rel01-crash-{phase}")
    service = TaskService(settings, media_integration["engine"])
    source = media_integration["fixtures"]["cfr_720"]
    source_hash = sha256_file(source)
    if phase == "published":
        submission = TaskSubmission(
            media_scope=service.queue.scope,
            input=ImportInput(
                task_type="MEDIA_IMPORT", manifest_entry="cfr_720", sha256=source_hash
            ),
            max_retries=1,
        )
    else:
        submission = _thumbnail(service, source)
    task_id = service.submit(submission).task_id
    storage = MediaStorage(settings)
    marker = media_integration["temporary_root"] / f"rel01-{phase}.ready"
    environment = os.environ | {
        "MEDIA_SCOPE_CODE": service.queue.scope,
        "MEDIA_TEST_ROOT": str(storage.root),
        "MEDIA_TASK_INBOX": str(settings.media_task_inbox),
        "MEDIA_AUTHORIZATION_MANIFEST": str(settings.media_authorization_manifest),
        "MEDIA_TASK_WORKER_ENABLED": "1",
        "MEDIA_TASK_LEASE_SECONDS": "5",
        "WORKER_ID": f"rel01-crash-{phase}",
    }
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", WORKER_FAULT, phase, str(marker)],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert marker.exists(), f"Worker did not reach {phase}, exit={process.poll()}"
        process.kill()
        assert process.wait(timeout=10) != 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)

    assert service.queue.get(task_id).result_id is None
    if phase == "claimed":
        assert not list(storage.temp_root.glob("task-*"))
    elif phase == "partial":
        assert len(list(storage.temp_root.glob("task-*.part"))) == 1
        assert not list(storage.root.glob("thumbnails/**/*.jpg"))
    else:
        assert len(list(storage.originals_root.rglob("*.mp4"))) == 1
        with service.queue.sessions() as session:
            run = session.get(MediaImportRun, attempt_artifact_id(task_id, 1, "import"))
            assert run is not None and run.status == "VALIDATED" and run.asset_id is None

    _restart_until_success(service, task_id)
    assert not list(storage.temp_root.glob("task-*"))
    assert sha256_file(source) == source_hash
    events = service.queue.events(task_id, 0, 100)
    assert any(item.error_code == "WORKER_LEASE_EXPIRED" for item in events)
    if phase == "published":
        assert len(list(storage.originals_root.rglob("*.mp4"))) == 1
        with service.queue.sessions() as session:
            previous = session.get(MediaImportRun, attempt_artifact_id(task_id, 1, "import"))
            committed = session.get(MediaImportRun, attempt_artifact_id(task_id, 2, "import"))
            assert previous is not None and previous.error_code == "WORKER_INTERRUPTED"
            assert committed is not None and committed.status == "COMMITTED"
            assert committed.asset_id == service.queue.get(task_id).result_id
    else:
        assert len(list(storage.root.glob("thumbnails/**/*.jpg"))) == 1


def test_killed_storage_connection_interrupts_and_retries(rel_media, monkeypatch) -> None:
    media_integration = rel_media
    settings = _setting(media_integration, "rel01-lock-disconnect")
    engine = media_integration["engine"]
    service = TaskService(settings, engine)
    source = media_integration["fixtures"]["cfr_720"]
    task_id = service.submit(_thumbnail(service, source)).task_id
    lease = service.queue.claim("rel01-disconnected-worker")
    assert lease is not None
    storage = MediaStorage(settings)
    domain = str(storage.root.resolve()).casefold()
    lock = f"coframe:media:{hashlib.sha256(domain.encode()).hexdigest()[:40]}"
    processing, release = Event(), Event()

    def pause_generation(*_args: object) -> None:
        processing.set()
        while not release.wait(0.05):
            checkpoint()
        raise AssertionError("Execution failed to detect the lost storage connection")

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as executor:
        patch.setattr(derivatives, "generate", pause_generation)
        execution = executor.submit(service.execute, lease, Event(), lambda: None)
        try:
            assert processing.wait(8)
            with engine.begin() as connection:
                owner = connection.scalar(text("SELECT IS_USED_LOCK(:lock)"), {"lock": lock})
                assert owner is not None
                connection.exec_driver_sql(f"KILL CONNECTION {int(owner)}")
            execution.result(timeout=10)
        finally:
            release.set()
    waiting = service.queue.get(task_id)
    assert waiting.state == TaskState.RETRY_WAIT
    assert waiting.error_code == "DERIVATIVE_DATABASE_FAILED"
    assert not list(storage.root.glob("thumbnails/**/*.jpg"))
    _restart_until_success(service, task_id)
    assert len(list(storage.root.glob("thumbnails/**/*.jpg"))) == 1


@pytest.mark.parametrize("first", ["cancel", "complete"])
def test_cancellation_and_completion_have_one_winner(
    queue: tuple[TaskQueue, Engine], first
) -> None:
    repository, engine = queue
    task = repository.submit(_validation(repository), ())
    lease = repository.claim("rel01-publication")
    assert lease is not None
    restarted = TaskQueue(repository.settings, engine)
    result_id = uuid7()
    if first == "cancel":
        assert restarted.cancel(task.task_id).state == TaskState.CANCELLING
        with (
            pytest.raises(MediaError, match="Task was cancelled"),
            repository.sessions.begin() as s,
        ):
            row, _ = repository.owned(s, lease)
            repository.succeed(s, row, result_id)
        repository.fail(lease, "TASK_CANCELLED", retryable=False)
        expected = TaskState.CANCELLED
    else:
        starting_cancel = Event()

        def race_cancel():
            starting_cancel.set()
            return restarted.cancel(task.task_id)

        with ThreadPoolExecutor(max_workers=1) as executor:
            with repository.sessions.begin() as session:
                row, _ = repository.owned(session, lease)
                future = executor.submit(race_cancel)
                assert starting_cancel.wait(5)
                repository.succeed(session, row, result_id)
            assert future.result(timeout=5).state == TaskState.SUCCEEDED
        expected = TaskState.SUCCEEDED

    snapshot = restarted.get(task.task_id)
    assert snapshot.state == expected
    assert snapshot.result_id == (result_id if first == "complete" else None)
    history = restarted.events(task.task_id, 0, 10)
    assert restarted.cancel(task.task_id) == restarted.cancel(task.task_id) == snapshot
    assert restarted.events(task.task_id, 0, 10) == history
    with pytest.raises(MediaError, match="lease is no longer valid"):
        repository.renew(lease, TaskStage.FFMPEG, 30)
    assert restarted.get(task.task_id) == snapshot


def test_quarantined_journals_do_not_block_work_and_missing_result_is_denied(rel_media):
    media_integration = rel_media
    settings = _setting(media_integration, "rel01-quarantine")
    engine = media_integration["engine"]
    service = TaskService(settings, engine)
    storage = MediaStorage(settings)
    orphan = storage.root / "thumbnails" / uuid7().hex / f"{'a' * 64}.jpg"
    orphan.parent.mkdir()
    orphan.write_bytes(b"preserve mismatched data")
    for fault in ("invalid", "digest"):
        task = service.queue.submit(_validation(service.queue), ())
        lease = service.queue.claim("rel01-interrupted")
        assert lease is not None and lease.task_id == task.task_id
        journal = AttemptJournal(storage, lease)
        journal.start()
        if fault == "invalid":
            journal.path.write_text("invalid JSON", encoding="utf-8")
        else:
            journal.record(orphan, "0" * 64, orphan.stat().st_size)
        service.queue.fail(lease, "TEST_INTERRUPT", retryable=False)

    with TestClient(create_app(settings, engine)) as client:
        base = "/api/v1/media-tasks"
        sub = _thumbnail(service, media_integration["fixtures"]["cfr_720"])
        task_id = service.submit(sub).task_id
        assert WorkerLoop(settings, engine).run(cycles=1) == 0
        assert client.get(f"{base}/{task_id}/result").status_code == 200
        assert len(list(storage.temp_root.glob("*.quarantine"))) == 2
        assert orphan.read_bytes() == b"preserve mismatched data"
        target = next(path for path in storage.root.glob("thumbnails/**/*.jpg") if path != orphan)
        hidden = target.with_suffix(".missing-test")
        target.rename(hidden)
        try:
            missing = client.get(f"{base}/{task_id}/result")
            assert missing.status_code >= 400
            assert missing.json()["error"]["code"] == "DERIVATIVE_INTEGRITY_FAILED"
            assert client.get(f"{base}/{task_id}").json()["state"] == "SUCCEEDED"
        finally:
            hidden.rename(target)
        assert client.get(f"{base}/{task_id}/result").status_code == 200


def test_migration_refuses_to_drop_persisted_queue(queue: tuple[TaskQueue, Engine]) -> None:
    repository, engine = queue
    task = repository.submit(_validation(repository), ())
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    with pytest.raises(RuntimeError, match=r"Archive Phase 02\.4 task history before rollback"):
        command.downgrade(config, "0004_phase023")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0005_phase024"
    restarted = TaskQueue(repository.settings, engine)
    assert restarted.get(task.task_id) == task
    cancelled = restarted.cancel(task.task_id)
    assert cancelled.state == TaskState.CANCELLED
    assert restarted.cancel(task.task_id) == cancelled
    assert restarted.claim("rel01-after-restart") is None
