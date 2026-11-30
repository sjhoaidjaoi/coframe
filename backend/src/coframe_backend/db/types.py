"""Shared SQLAlchemy database types."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import LargeBinary
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator


class UUIDBinary(TypeDecorator[UUID]):
    """Store RFC 4122 UUID values as fixed-width BINARY(16)."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(length=16)

    def process_bind_param(self, value: Any, dialect: Dialect) -> bytes | None:
        if value is None:
            return None
        identifier = value if isinstance(value, UUID) else UUID(str(value))
        return identifier.bytes

    def process_result_value(self, value: Any, dialect: Dialect) -> UUID | None:
        if value is None:
            return None
        return UUID(bytes=bytes(value))
