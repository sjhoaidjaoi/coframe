from __future__ import annotations

from pathlib import Path

from sqlalchemy.exc import OperationalError

from coframe_backend.config import Settings
from coframe_backend.worker.main import WorkerLoop


class BrokenEngine:
    def begin(self) -> None:
        raise OperationalError("SELECT 1", {}, RuntimeError("synthetic database failure"))


def test_worker_once_reports_database_error() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        worker_id="synthetic-worker",
        worker_poll_interval=0.1,
        media_root=Path("./synthetic-media"),
    )
    worker = WorkerLoop(settings, BrokenEngine())  # type: ignore[arg-type]

    assert worker.run(cycles=1) == 1


def test_worker_stop_event_ends_idle_loop() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        worker_id="synthetic-worker",
        worker_poll_interval=0.1,
        media_root=Path("./synthetic-media"),
    )
    worker = WorkerLoop(settings, BrokenEngine(), sleep=lambda _: None)  # type: ignore[arg-type]
    worker.request_stop()

    assert worker.run() == 0
