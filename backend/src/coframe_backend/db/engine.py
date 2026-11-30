"""SQLAlchemy engine construction and real MySQL readiness probing."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, create_engine, text

from coframe_backend.config import Settings


@dataclass(frozen=True, slots=True)
class DatabaseInfo:
    version: str
    database: str | None
    user: str
    character_set: str
    collation: str
    session_time_zone: str


def create_database_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_recycle=settings.db_pool_recycle,
        pool_size=settings.db_pool_size,
        max_overflow=0,
        pool_timeout=settings.db_connect_timeout,
        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            "read_timeout": settings.db_connect_timeout,
            "write_timeout": settings.db_connect_timeout,
            "charset": "utf8mb4",
            "init_command": "SET time_zone = '+00:00'",
        },
    )


def probe_database(engine: Engine) -> DatabaseInfo:
    query = text(
        """
        SELECT
            VERSION() AS version,
            DATABASE() AS database_name,
            CURRENT_USER() AS current_db_user,
            @@character_set_server AS character_set_server,
            @@collation_server AS collation_server,
            @@session.time_zone AS session_time_zone
        """
    )
    with engine.connect() as connection:
        row = connection.execute(query).mappings().one()
    return DatabaseInfo(
        version=str(row["version"]),
        database=row["database_name"],
        user=str(row["current_db_user"]),
        character_set=str(row["character_set_server"]),
        collation=str(row["collation_server"]),
        session_time_zone=str(row["session_time_zone"]),
    )
