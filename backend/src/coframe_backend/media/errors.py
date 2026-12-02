"""Structured media import errors."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from coframe_backend.errors import AppError


@dataclass(slots=True)
class MediaError(AppError):
    """Media-domain failure safe for CLI and API rendering."""

    status_code: int = 400
    code: str = "MEDIA_ERROR"
    message: str = "Media operation failed"
    import_run_id: UUID | None = None
