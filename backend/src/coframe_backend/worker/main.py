"""Independent media Worker with persistent heartbeat and lease execution."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from coframe_backend import APP_VERSION
from coframe_backend.config import ConfigurationError, Settings, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.logging_config import configure_logging
from coframe_backend.media.task_service import TaskService

logger = logging.getLogger("coframe.worker")


class WorkerLoop:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.sleep = sleep
        self.stop_event = threading.Event()
        self.worker_id = settings.worker_id or f"{socket.gethostname()}-{os.getpid()}"
        self.tasks = (
            TaskService(settings, engine)
            if settings.media_task_worker_enabled and settings.app_env != "production"
            else None
        )
        self.last_heartbeat = 0.0

    def request_stop(self) -> None:
        self.stop_event.set()

    def heartbeat(self, status: str) -> None:
        now = datetime.now(UTC).replace(tzinfo=None)
        statement = text(
            """
            INSERT INTO worker_heartbeats
                (worker_id, status, app_version, started_at, last_seen_at, row_version)
            VALUES
                (:worker_id, :status, :app_version, :now, :now, 0)
            ON DUPLICATE KEY UPDATE
                status = VALUES(status),
                app_version = VALUES(app_version),
                last_seen_at = VALUES(last_seen_at),
                row_version = row_version + 1
            """
        )
        with self.engine.begin() as connection:
            connection.execute(
                statement,
                {
                    "worker_id": self.worker_id,
                    "app_version": APP_VERSION,
                    "now": now,
                    "status": status,
                },
            )
        self.last_heartbeat = time.monotonic()
        logger.info("worker_heartbeat", extra={"worker_id": self.worker_id})

    def _active_heartbeat(self) -> None:
        if time.monotonic() - self.last_heartbeat >= 5:
            self.heartbeat("RUNNING")

    def run_once(self) -> None:
        self.heartbeat("IDLE")
        if self.tasks is not None and not self.stop_event.is_set():
            claim_started = time.perf_counter()
            lease = self.tasks.queue.claim(self.worker_id)
            if lease is not None:
                logger.info(
                    "media_task_claimed",
                    extra={
                        "worker_id": self.worker_id,
                        "task_id": str(lease.task_id),
                        "duration_ms": round((time.perf_counter() - claim_started) * 1000),
                    },
                )
            self.tasks.recover()
            if lease is not None:
                self.heartbeat("RUNNING")
                self.tasks.execute(lease, self.stop_event, self._active_heartbeat)
                self.heartbeat("IDLE")
                self.tasks.recover()

    def run(self, *, cycles: int | None = None) -> int:
        completed = 0
        backoff = 1.0
        while not self.stop_event.is_set():
            try:
                self.run_once()
                completed += 1
                backoff = 1.0
            except SQLAlchemyError as exc:
                logger.error(
                    "worker_database_error",
                    extra={"worker_id": self.worker_id, "error_type": type(exc).__name__},
                )
                if cycles is not None:
                    return 1
                self.stop_event.wait(min(backoff, 30.0))
                backoff = min(backoff * 2, 30.0)
                continue
            if cycles is not None and completed >= cycles:
                break
            self.stop_event.wait(self.settings.worker_poll_interval)
        logger.info("worker_stopped", extra={"worker_id": self.worker_id})
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CoFrame media Worker")
    parser.add_argument("--once", action="store_true", help="Process up to one task and exit")
    return parser


def run(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        engine = create_database_engine(settings)
    except (ConfigurationError, SQLAlchemyError) as exc:
        logger.error(
            "worker_database_initialization_failed",
            extra={"error_type": type(exc).__name__},
        )
        return 1
    worker = WorkerLoop(settings, engine)

    def stop_handler(_signum: int, _frame: object) -> None:
        worker.request_stop()

    signal.signal(signal.SIGINT, stop_handler)
    signal.signal(signal.SIGTERM, stop_handler)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, stop_handler)
    try:
        return worker.run(cycles=1 if args.once else None)
    finally:
        engine.dispose()


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
