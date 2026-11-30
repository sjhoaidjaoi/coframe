"""Phase 01 database models."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column
from uuid6 import uuid7

from coframe_backend.db.base import Base, utc_now_naive
from coframe_backend.db.types import UUIDBinary

MYSQL_DATETIME_6 = DateTime().with_variant(DATETIME(fsp=6), "mysql")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE','PENDING','LOCKED','DELETING','DELETED')",
            name="user_status_values",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUIDBinary(), primary_key=True, default=uuid7)
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    __table_args__ = (
        Index("ix_worker_heartbeats_status_last_seen_at", "status", "last_seen_at"),
    )

    worker_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="IDLE")
    app_version: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        MYSQL_DATETIME_6, nullable=False, default=utc_now_naive
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
