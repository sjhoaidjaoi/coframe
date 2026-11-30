from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from uuid6 import uuid7

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine, probe_database
from coframe_backend.db.models import User
from coframe_backend.main import create_app
from coframe_backend.worker.main import WorkerLoop

pytestmark = pytest.mark.mysql


def _mysql_enabled() -> bool:
    return os.getenv("COFRAME_RUN_MYSQL_TESTS") == "1"


@pytest.fixture(scope="module")
def mysql_settings() -> Iterator[object]:
    if not _mysql_enabled():
        pytest.skip("set COFRAME_RUN_MYSQL_TESTS=1 with isolated coframe_test credentials")
    get_settings.cache_clear()
    settings = get_settings()
    if not settings.db_name.endswith("_test"):
        pytest.fail("mysql tests require a DB_NAME ending in _test")
    yield settings
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def migrated_engine(mysql_settings: object) -> Iterator[object]:
    settings = mysql_settings
    assert hasattr(settings, "database_url")
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_database_engine(settings)  # type: ignore[arg-type]
    yield engine
    engine.dispose()
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_real_mysql_server_and_metadata(mysql_settings: object) -> None:
    settings = mysql_settings
    engine = create_database_engine(settings)  # type: ignore[arg-type]
    try:
        info = probe_database(engine)
    finally:
        engine.dispose()

    assert info.version.startswith("8.")
    assert info.database and info.database.endswith("_test")
    assert "coframe_test_app" in info.user
    assert info.character_set == "utf8mb4"


def test_orm_insert_read_unique_and_rollback(migrated_engine: object) -> None:
    engine = migrated_engine
    factory = sessionmaker(bind=engine, expire_on_commit=False)  # type: ignore[arg-type]
    synthetic_email = "synthetic-phase01@example.invalid"

    with factory() as session:
        user = User(
            id=uuid7(),
            email_normalized=synthetic_email,
            password_hash="synthetic-cannot-authenticate",
            status="PENDING",
            row_version=0,
        )
        session.add(user)
        session.commit()
        loaded = session.get(User, user.id)
        assert loaded is not None
        assert loaded.email_normalized == synthetic_email

        session.add(
            User(
                id=uuid7(),
                email_normalized=synthetic_email,
                password_hash="synthetic-cannot-authenticate",
                status="PENDING",
                row_version=0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    with factory() as session:
        rolled_back = User(
            id=uuid7(),
            email_normalized="synthetic-rollback@example.invalid",
            password_hash="synthetic-cannot-authenticate",
            status="PENDING",
            row_version=0,
        )
        session.add(rolled_back)
        session.flush()
        session.rollback()
        assert session.get(User, rolled_back.id) is None


def test_worker_writes_real_heartbeat(migrated_engine: object) -> None:
    engine = migrated_engine
    settings = get_settings()
    worker = WorkerLoop(settings, engine)  # type: ignore[arg-type]
    worker.worker_id = "synthetic-integration-worker"

    assert worker.run(cycles=1) == 0
    with engine.connect() as connection:  # type: ignore[attr-defined]
        row = connection.execute(
            text(
                "SELECT status, app_version FROM worker_heartbeats "
                "WHERE worker_id = :worker_id"
            ),
            {"worker_id": worker.worker_id},
        ).one()
    assert row.status == "IDLE"


def test_ready_uses_real_mysql(mysql_settings: object, migrated_engine: object) -> None:
    app = create_app(mysql_settings, migrated_engine)  # type: ignore[arg-type]

    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["database"] == "available"
    assert body["database_name"].endswith("_test")
