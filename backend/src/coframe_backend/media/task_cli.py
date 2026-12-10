"""Local task submission and inspection CLI."""

from __future__ import annotations

import argparse
import json
from codecs import BOM_UTF8
from datetime import UTC
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from coframe_backend.config import ConfigurationError, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import WorkerHeartbeat
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_service import TaskService
from coframe_backend.worker.main import run as run_worker
from coframe_contracts.task import TASK_SCHEMA, TaskSubmission


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CoFrame local media tasks")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("submit").add_argument("file", type=Path)
    for name in ("show", "events", "cancel", "retry", "result"):
        command = sub.add_parser(name)
        command.add_argument("task_id", type=UUID)
        if name == "events":
            command.add_argument("--after", type=int, default=0)
    listing = sub.add_parser("list")
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--offset", type=int, default=0)
    sub.add_parser("workers")
    sub.add_parser("worker").add_argument("--once", action="store_true")
    sub.add_parser("check")
    args = parser.parse_args(argv)
    settings = get_settings()
    if settings.app_env == "production":
        print(json.dumps({"error": "TASK_CLI_DISABLED"}))
        return 1
    if args.command == "worker":
        if not settings.media_task_worker_enabled:
            print(json.dumps({"error": "TASK_WORKER_DISABLED"}))
            return 1
        return run_worker(["--once"] if args.once else [])
    try:
        engine = create_database_engine(settings)
    except (ConfigurationError, SQLAlchemyError):
        print(json.dumps({"error": "TASK_DATABASE_UNAVAILABLE"}))
        return 1
    service = TaskService(settings, engine)
    queue = service.queue
    try:
        result: object
        if args.command == "submit":
            with args.file.open("rb") as handle:
                raw = handle.read(settings.media_max_plan_bytes + 1)
            if len(raw) > settings.media_max_plan_bytes:
                raise MediaError(code="TASK_REQUEST_TOO_LARGE", message="Task request too large")
            request = TaskSubmission.model_validate_json(raw.removeprefix(BOM_UTF8))
            result = service.submit(request).model_dump(mode="json")
        elif args.command == "list":
            if not 1 <= args.limit <= 100 or not 0 <= args.offset <= 100000:
                parser.error("list bounds are invalid")
            result = [
                row.model_dump(mode="json") for row in queue.list_tasks(args.limit, args.offset)
            ]
        elif args.command == "events":
            if args.after < 0:
                parser.error("--after must be nonnegative")
            result = [
                row.model_dump(mode="json") for row in queue.events(args.task_id, args.after, 100)
            ]
        elif args.command == "workers":
            with queue.sessions() as session:
                rows = session.scalars(
                    select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc()).limit(100)
                )
                result = [
                    {
                        "worker_id": row.worker_id,
                        "status": row.status,
                        "last_seen_at": row.last_seen_at.replace(tzinfo=UTC).isoformat(),
                    }
                    for row in rows
                ]
        elif args.command == "check":
            report = queue.consistency()
            print(json.dumps(report))
            return 0 if report["consistent"] else 1
        elif args.command == "show":
            result = queue.get(args.task_id).model_dump(mode="json")
        elif args.command == "cancel":
            result = queue.cancel(args.task_id).model_dump(mode="json")
        elif args.command == "retry":
            result = queue.retry_failed(args.task_id).model_dump(mode="json")
        else:
            result = service.result(args.task_id).model_dump(mode="json")
        print(json.dumps({"schema_version": TASK_SCHEMA, "result": result}, ensure_ascii=False))
        return 0
    except (MediaError, ValidationError, SQLAlchemyError, OSError) as exc:
        code = exc.code if isinstance(exc, MediaError) else "TASK_COMMAND_FAILED"
        print(json.dumps({"error": code}))
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
