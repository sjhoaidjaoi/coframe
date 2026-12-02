"""API-safe exceptions and response helpers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class AppError(Exception):
    status_code: int
    code: str
    message: str
    details: dict[str, object] | None = None

    def __post_init__(self) -> None:
        Exception.__init__(self, self.message)


def error_payload(
    code: str, message: str, request_id: str | None = None
) -> dict[str, dict[str, object]]:
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
        }
    }
