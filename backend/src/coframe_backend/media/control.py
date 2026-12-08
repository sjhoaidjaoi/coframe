"""Optional execution controls shared by synchronous engines and the task Worker."""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from coframe_contracts.task import TaskStage

ArtifactKind = Literal["render", "import"]


class ExecutionControl(Protocol):
    def checkpoint(self, *, encoded_us: int | None = None) -> None: ...
    def set_stage(self, stage: TaskStage, *, expected_us: int | None = None) -> None: ...
    def fence(self, session: Session, *, publishing: bool) -> None: ...
    def complete(self, session: Session, result_id: UUID) -> None: ...
    def temp_prefix(self) -> str: ...
    def artifact_id(self, kind: ArtifactKind = "render") -> UUID: ...
    def track_file(self, path: Path, digest: str, size: int) -> None: ...


operation: ContextVar[ExecutionControl | None] = ContextVar("media_operation", default=None)
storage_owner_check: ContextVar[Callable[[], None] | None] = ContextVar(
    "media_storage_owner_check", default=None
)


def verify_storage_owner() -> None:
    if (check := storage_owner_check.get()) is not None:
        check()


def checkpoint() -> None:
    if (control := operation.get()) is not None:
        control.checkpoint()


def stage(value: TaskStage, *, expected_us: int | None = None) -> None:
    if (control := operation.get()) is not None:
        control.set_stage(value, expected_us=expected_us)


def temporary_path(directory: Path, filename: str) -> Path:
    control = operation.get()
    return directory / (filename if control is None else control.temp_prefix() + filename)


def fence(session: Session, *, publishing: bool = True) -> None:
    if (control := operation.get()) is not None:
        control.fence(session, publishing=publishing)


def complete(session: Session, result_id: UUID) -> None:
    if (control := operation.get()) is not None:
        control.complete(session, result_id)


def track_file(path: Path, digest: str, size: int) -> None:
    if (control := operation.get()) is not None:
        control.track_file(path, digest, size)
