"""File publication journal and compensation for interrupted task attempts."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import time
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import exists, select

from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    AnalysisArtifact,
    MediaDerivative,
    MediaImportRun,
    RenderRun,
    StorageObject,
)
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.control import ArtifactKind
from coframe_backend.media.errors import MediaError
from coframe_backend.media.service import MediaImportService
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.task_queue import ACTIVE, Lease, TaskQueue

logger = logging.getLogger("coframe.worker.artifacts")


class Candidate(BaseModel):
    key: str = Field(
        pattern=(
            r"^(originals/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{64}\.(mov|mp4)|"
            r"(proxies|thumbnails|exports)/[0-9a-f]{32}/[0-9a-f]{64}\.(jpg|mp4)|"
            r"analysis/[0-9a-f]{24}/"
            r"[0-9a-f]{64}\.(npz|json|jsonl|png|webp))$"
        )
    )
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    size: int = Field(gt=0)


class JournalState(BaseModel):
    schema_version: str = "coframe.task-publication-journal/v2"
    candidates: list[Candidate] = Field(max_length=20_000)


def scope_prefix(scope: str) -> str:
    return f"task-{hashlib.sha256(scope.encode()).hexdigest()[:16]}-"


def attempt_prefix(scope: str, task_id: UUID, attempt: int) -> str:
    return f"{scope_prefix(scope)}{task_id.hex}-{attempt}-"


def attempt_artifact_id(task_id: UUID, attempt: int, kind: ArtifactKind) -> UUID:
    return uuid5(task_id, f"{kind}:{attempt}")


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
        candidates: list[Candidate] = []
        if self.path.is_file():
            candidates = list(_read_journal(self.path, final=False).candidates)
        if all(item.key != candidate.key for item in candidates):
            candidates.append(candidate)
        state = JournalState(candidates=candidates)
        temporary = self.path.with_name(f"{self.path.name}.{uuid4().hex}.writing")
        with temporary.open("x", encoding="utf-8") as handle:
            handle.write(state.model_dump_json())
            handle.flush()
            os.fsync(handle.fileno())
        try:
            for attempt in range(6):
                try:
                    temporary.replace(self.path)
                    break
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.02 * (attempt + 1))
        finally:
            temporary.unlink(missing_ok=True)

    def finish(self) -> None:
        """Remove the completed-attempt journal after its database transaction commits."""

        self.path.with_suffix(".writing").unlink(missing_ok=True)
        self.path.unlink(missing_ok=True)


def _read_journal(path: Path, *, final: bool = True) -> JournalState:
    try:
        with path.open("rb") as handle:
            data = handle.read(4 * 1024 * 1024 + 1)
    except OSError:
        if not final:
            return JournalState(candidates=[])
        raise
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Publication journal exceeds its bounded size")
    if not data:
        return JournalState(candidates=[])
    try:
        state = JournalState.model_validate_json(data)
    except ValidationError as state_error:
        try:
            candidate = Candidate.model_validate_json(data)
        except ValidationError as candidate_error:
            raise state_error from candidate_error
        state = JournalState(candidates=[candidate])
    if final and not state.candidates:
        raise ValueError("Publication journal has no candidates")
    return state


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
        try:
            with importer.storage_lock(wait_seconds=0) as verify_owner:
                if not journal.is_file() or not _recoverable(queue, task_id, attempt):
                    continue
                _recover_attempt(queue, storage, journal, task_id, attempt, verify_owner)
        except MediaError as error:
            if error.code == "MEDIA_IMPORT_BUSY":
                return
            logger.warning("task_recovery_deferred", extra={"error_code": error.code})
        except OSError as error:
            logger.warning("task_recovery_deferred", extra={"error_type": type(error).__name__})


def _recover_attempt(
    queue: TaskQueue,
    storage: MediaStorage,
    journal: Path,
    task_id: UUID,
    attempt: int,
    verify_owner: Callable[[], None],
) -> None:
    resolver = MediaSourceResolver(queue.settings, storage)
    resolver._safe(journal.relative_to(storage.root).as_posix())
    state = None
    quarantine = None
    try:
        state = _read_journal(journal, final=False)
    except (OSError, ValueError, ValidationError):
        quarantine = "TASK_JOURNAL_INVALID"

    with queue.sessions.begin() as session:
        render = session.get(
            RenderRun, attempt_artifact_id(task_id, attempt, "render"), with_for_update=True
        )
        if render is not None and render.status == "RUNNING":
            render.status = "FAILED"
            render.completed_at = utc_now_naive()
            render.error_code = "WORKER_INTERRUPTED"
            render.error_summary = "Worker stopped before result publication"
            render.row_version += 1
        imported = session.get(
            MediaImportRun, attempt_artifact_id(task_id, attempt, "import"), with_for_update=True
        )
        if imported is not None and imported.status in {"STARTED", "STAGED", "PROBED", "VALIDATED"}:
            imported.status = "FAILED"
            imported.error_code = "WORKER_INTERRUPTED"
            imported.error_summary = "Worker stopped before result publication"
        for candidate in state.candidates if state is not None else ():
            key = candidate.key
            referenced = session.scalar(
                select(
                    exists().where(StorageObject.object_key == key)
                    | exists().where(MediaDerivative.object_key == key)
                    | exists().where(RenderRun.output_object_key == key)
                    | exists().where(AnalysisArtifact.object_key == key)
                )
            )
            if not referenced:
                orphan = resolver._safe(key)
                if orphan.exists():
                    if storage.verify(orphan, candidate.sha256, candidate.size):
                        verify_owner()
                        if os.name == "nt" and not (orphan.stat().st_mode & stat.S_IWRITE):
                            orphan.chmod(orphan.stat().st_mode | stat.S_IWRITE)
                        orphan.unlink()
                    else:
                        quarantine = "TASK_ORPHAN_INTEGRITY_FAILED"

    verify_owner()
    for part in storage.temp_root.glob(f"{attempt_prefix(queue.scope, task_id, attempt)}*"):
        if part != journal and part.suffix != ".quarantine":
            storage.cleanup_temp(part)
    if quarantine is None:
        journal.unlink()
    else:
        journal.rename(journal.with_suffix(".quarantine"))
        logger.warning("task_journal_quarantined", extra={"error_code": quarantine})


def _recoverable(queue: TaskQueue, task_id: UUID, attempt: int) -> bool:
    try:
        status = queue.get(task_id)
    except MediaError as exc:
        if exc.code == "TASK_NOT_FOUND":
            return False
        raise
    return status.attempt > attempt or (status.attempt == attempt and status.state not in ACTIVE)
