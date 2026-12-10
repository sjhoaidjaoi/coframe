"""Submit and inspect one real Phase 07 automatic edit experiment."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from uuid import UUID

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_contracts.auto_edit import AutoEditTaskInput
from coframe_contracts.task import TaskSubmission

ROOT = Path(__file__).resolve().parents[1]
PREPARATION = ROOT / ".tools/phase-07/live/preparation.json"


def _auto_service() -> tuple[AutoEditService, object]:
    settings = get_settings()
    engine = create_database_engine(settings)
    return AutoEditService(settings, engine), engine


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", required=False)
    parser.add_argument("--music-id", action="append", default=[])
    parser.add_argument("--asset", choices=("travel", "campus", "all"), default="all")
    parser.add_argument("--status", type=UUID)
    parser.add_argument("--wait-seconds", type=int, default=0)
    args = parser.parse_args()
    preparation = json.loads(PREPARATION.read_text(encoding="utf-8"))
    asset_ids = preparation["asset_ids"]
    service, engine = _auto_service()
    try:
        if args.status is not None:
            run_id = args.status
            initial = service.get(run_id)
            print(json.dumps(initial, ensure_ascii=False, indent=2))
        else:
            if not args.prompt:
                parser.error("--prompt is required unless --status is used")
            if args.asset == "travel":
                selected = [
                    asset_ids["travel-a"],
                    asset_ids["travel-b"],
                    asset_ids["travel-hoian"],
                ]
            elif args.asset == "campus":
                selected = [
                    asset_ids["campus-c"],
                    asset_ids["campus-apsan-60s"],
                    asset_ids["campus-commencement-60s"],
                ]
            else:
                selected = [
                    asset_ids["travel-a"],
                    asset_ids["travel-b"],
                    asset_ids["travel-hoian"],
                    asset_ids["campus-c"],
                ]
            from uuid import UUID as Uuid

            settings = get_settings()
            task = service.submit(
                TaskSubmission(
                    media_scope=settings.resolved_media_scope_code,
                    input=AutoEditTaskInput(
                        task_type="AUTO_EDIT",
                        asset_ids=[Uuid(value) for value in selected],
                        prompt=args.prompt,
                        requested_music_ids=args.music_id,
                    ),
                    max_retries=1,
                )
            )
            run_id = service.ensure_run(task.task_id).id
            print(
                json.dumps(
                    {
                        "task_id": str(task.task_id),
                        "auto_edit_run_id": str(run_id),
                    },
                    ensure_ascii=False,
                )
            )
        deadline = time.monotonic() + max(0, args.wait_seconds)
        while args.wait_seconds and time.monotonic() < deadline:
            status = service.get(run_id)
            if status["status"] != "RUNNING":
                print(json.dumps(status, ensure_ascii=False, indent=2))
                return 0 if status["status"] == "SUCCEEDED" else 1
            time.sleep(2)
        if args.wait_seconds:
            print(json.dumps(service.get(run_id), ensure_ascii=False, indent=2))
            return 2
        return 0
    finally:
        engine.dispose()  # type: ignore[attr-defined]


if __name__ == "__main__":
    raise SystemExit(main())
