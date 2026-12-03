"""File publication journal and compensation for interrupted task attempts."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path
from uuid import UUID, uuid5

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import exists, select

from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import MediaDerivative, RenderRun, StorageObject
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.errors import MediaError
from coframe_backend.media.service import MediaImportService
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.task_queue import ACTIVE, Lease, TaskQueue


class Candidate(BaseModel):
    key: str = Field(
        pattern=(
            r"^(originals/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{64}\.(mov|mp4)|"
            r"(proxies|thumbnails|exports)/[0-9a-f]{32}/[0-9a-f]{64}\.(jpg|mp4))$"
        )
    )
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    size: int = Field(gt=0)


def scope_prefix(scope: str) -> str:
    return f"task-{hashlib.sha256(scope.encode()).hexdigest()[:16]}-"


def attempt_prefix(scope: str, task_id: UUID, attempt: int) -> str:
    return f"{scope_prefix(scope)}{task_id.hex}-{attempt}-"


def render_id(task_id: UUID, attempt: int) -> UUID:
    return uuid5(task_id, f"render:{attempt}")


class AttemptJournal:
    def __init__(self, storage: MediaStorage, lease: Lease) -> None:
        self.storage = storage
        self.prefix = attempt_prefix(lease.submission.media_scope, lease.task_id, lease.attempt)
        self.path = storage.temp_root / f"{self.prefix}publication.json"

    def start(self) -> None:
        self.path.touch(exist_ok=False)

    def record(self, path: Path, digest: str, size: int) -> None:
        candidate = Candidate(
            key=path.relative_to(self.storage.root).as_posix(), sha256=digest, size=size
        )
        temporary = self.path.with_suffix(".writing")
        with temporary.open("x", encoding="utf-8") as handle:
            handle.write(candidate.model_dump_json())
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(self.path)

    def finish(self) -> None:
        """Remove the completed-attempt journal after its database transaction commits."""

        self.path.with_suffix(".writing").unlink(missing_ok=True)
        self.path.unlink(missing_ok=True)


def recover_attempts(queue: TaskQueue, storage: MediaStorage, importer: MediaImportService) -> None:
    prefix = scope_prefix(queue.scope)
    pattern = re.compile(rf"{prefix}([0-9a-f]{{32}})-(\d{{1,2}})-publication\.json")
    for journal in storage.temp_root.glob(f"{prefix}*-publication.json"):
        match = pattern.fullmatch(journal.name)
        if match is None:
            continue
        task_id, attempt = UUID(hex=match[1]), int(match[2])
        if not _recoverable(queue, task_id, attempt):
            continue
        with importer.storage_lock():
            if not journal.is_file() or not _recoverable(queue, task_id, attempt):
                continue
            resolver = MediaSourceResolver(queue.settings, storage)
            resolver._safe(journal.relative_to(storage.root).as_posix())
            with journal.open("rb") as handle:
                data = handle.read(2049)
            try:
                candidate = Candidate.model_validate_json(data) if data else None
            except ValidationError as exc:
                raise MediaError(
                    code="TASK_JOURNAL_INVALID", message="Task publication journal is invalid"
                ) from exc
            with queue.sessions.begin() as session:
                run = session.get(RenderRun, render_id(task_id, attempt), with_for_update=True)
                if run is not None and run.status == "RUNNING":
                    run.status = "FAILED"
                    run.completed_at = utc_now_naive()
                    run.error_code = "WORKER_INTERRUPTED"
                    run.error_summary = "Worker stopped before result publication"
                    run.row_version += 1
                if candidate is not None:
                    key = candidate.key
                    referenced = session.scalar(
                        select(
                            exists().where(StorageObject.object_key == key)
                            | exists().where(MediaDerivative.object_key == key)
                            | exists().where(RenderRun.output_object_key == key)
                        )
                    )
                    if not referenced:
                        orphan = resolver._safe(key)
                        if storage.verify(orphan, candidate.sha256, candidate.size):
                            if os.name == "nt" and not (orphan.stat().st_mode & stat.S_IWRITE):
                                orphan.chmod(orphan.stat().st_mode | stat.S_IWRITE)
                            orphan.unlink()
            for part in storage.temp_root.glob(f"{attempt_prefix(queue.scope, task_id, attempt)}*"):
                if part != journal:
                    storage.cleanup_temp(part)
            journal.unlink()


def _recoverable(queue: TaskQueue, task_id: UUID, attempt: int) -> bool:
    try:
        status = queue.get(task_id)
    except MediaError as exc:
        if exc.code == "TASK_NOT_FOUND":
            return False
        raise
    return status.attempt > attempt or (status.attempt == attempt and status.state not in ACTIVE)
