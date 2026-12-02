"""Alembic environment wired to CoFrame settings and metadata."""

from __future__ import annotations

from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.dialects import mysql

from coframe_backend.config import get_settings
from coframe_backend.db import models as database_models
from coframe_backend.db.types import SHA256Binary, UUIDBinary

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = database_models.Base.metadata


def compare_type(
    _context: Any,
    _inspected_column: Any,
    _metadata_column: Any,
    inspected_type: Any,
    metadata_type: Any,
) -> bool | None:
    expected_length: int | None = None
    if isinstance(metadata_type, UUIDBinary):
        expected_length = 16
    elif isinstance(metadata_type, SHA256Binary):
        expected_length = 32
    if expected_length is not None:
        return not (
            isinstance(inspected_type, mysql.BINARY) and inspected_type.length == expected_length
        )
    return None


def run_migrations_offline() -> None:
    settings = get_settings()
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=compare_type,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    settings = get_settings()
    connectable = create_engine(settings.database_url, poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=compare_type,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
