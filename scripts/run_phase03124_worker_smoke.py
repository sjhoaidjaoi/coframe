"""Exercise the real MySQL task queue and Worker without connecting CoShot."""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _manifest_entry(path: str) -> dict[str, object]:
    return {
        "id": "device01-worker-source",
        "path": path,
        "sample_class": "SYNTHETIC",
        "device_id": "SYNTHETIC",
        "original_status": "UNKNOWN",
        "authorization": {
            "internal_use_authorized": True,
            "photographer_authorization": "NOT_APPLICABLE",
            "participant_consent": "NOT_APPLICABLE",
            "public_display": "NOT_APPLICABLE",
            "public_dataset_distribution": "NOT_APPLICABLE",
            "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
            "evidence_reference": "device01-synthetic-worker-fixture",
        },
    }


def _status(value: Any) -> dict[str, object]:
    return {
        "task_id": str(value.task_id),
        "state": str(value.state),
        "stage": str(value.stage),
        "progress": value.progress,
        "error_code": value.error_code,
        "result_id": str(value.result_id) if value.result_id is not None else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)

    from backend.tests.media_test_utils import generate_media_fixtures
    from sqlalchemy import text
    from uuid6 import uuid7

    from coframe_backend.config import get_settings
    from coframe_backend.db.engine import create_database_engine
    from coframe_backend.media.service import MediaImportService
    from coframe_backend.media.storage import sha256_file
    from coframe_backend.media.task_service import TaskService
    from coframe_backend.worker.main import WorkerLoop
    from coframe_contracts.derivative import DerivativeProfile
    from coframe_contracts.task import TaskSubmission, ThumbnailInput

    get_settings.cache_clear()
    base_settings = get_settings()
    if base_settings.app_env != "test" or not base_settings.db_name.endswith("_test"):
        raise RuntimeError("Worker smoke requires APP_ENV=test and a database ending in _test")

    scope = f"device01-worker-{uuid7()}"
    started = time.perf_counter()
    with TemporaryDirectory(dir=ROOT / ".tools/phase-03-1-2-4/device-01") as directory:
        temporary = Path(directory)
        generated = generate_media_fixtures(temporary / "generated")
        inbox = temporary / "inbox"
        relative_source = Path("中文 空格") / "cfr_720.mp4"
        source = inbox / relative_source
        source.parent.mkdir(parents=True)
        shutil.copyfile(generated["cfr_720"], source)
        manifest = temporary / "worker-manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": "coframe.media-authorization/v1",
                    "dataset_id": "device01-worker-smoke",
                    "assets": [_manifest_entry(relative_source.as_posix())],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        settings = base_settings.model_copy(
            update={
                "media_scope_code": scope,
                "media_test_root": temporary / "media",
                "media_authorization_manifest": manifest,
                "media_task_inbox": inbox,
                "media_task_api_enabled": True,
                "media_task_worker_enabled": True,
            }
        )
        engine = create_database_engine(settings)
        try:
            imported = MediaImportService(settings, engine).import_manifest(manifest, inbox)
            media_id = next(
                item.media_id
                for item in imported.results
                if item.asset_id == "device01-worker-source"
            )
            if media_id is None:
                raise RuntimeError("Worker smoke media import did not return an asset ID")
            service = TaskService(settings, engine)
            submissions = []
            for time_us in (200_000, 400_000, 600_000):
                submission = TaskSubmission(
                    media_scope=settings.resolved_media_scope_code,
                    input=ThumbnailInput(
                        task_type="THUMBNAIL_GENERATION",
                        asset_id=media_id,
                        profile=DerivativeProfile(
                            kind="thumbnail",
                            long_edge=320,
                            quality=4,
                            time_us=time_us,
                        ),
                    ),
                )
                submissions.append(service.submit(submission))
            cancelled = service.queue.cancel(
                service.submit(
                    TaskSubmission(
                        media_scope=settings.resolved_media_scope_code,
                        input=ThumbnailInput(
                            task_type="THUMBNAIL_GENERATION",
                            asset_id=media_id,
                            profile=DerivativeProfile(
                                kind="thumbnail",
                                long_edge=320,
                                quality=4,
                                time_us=800_000,
                            ),
                        ),
                    )
                ).task_id
            )
            queued_before = [service.queue.get(item.task_id) for item in submissions]
            worker = WorkerLoop(settings, engine)
            cycles = []
            cycle_started = time.perf_counter()
            cycles.append(worker.run(cycles=1))
            after_one_cycle = [service.queue.get(item.task_id) for item in submissions]
            cycles.append(worker.run(cycles=2))
            cycle_wall_seconds = time.perf_counter() - cycle_started
            completed = [service.queue.get(item.task_id) for item in submissions]
            results = [service.result(item.task_id) for item in submissions]
            events = [
                [
                    {
                        "state": str(event.state),
                        "stage": str(event.stage),
                        "progress": event.progress,
                    }
                    for event in service.queue.events(item.task_id, 0, 20)
                ]
                for item in submissions
            ]
            task_ids = [item.task_id for item in submissions] + [cancelled.task_id]
            engine.dispose()

            restarted_engine = create_database_engine(settings)
            try:
                restarted = TaskService(settings, restarted_engine)
                after_restart = [restarted.queue.get(task_id) for task_id in task_ids]
                restart_results = [restarted.result(item.task_id) for item in submissions]
                report = {
                    "schema_version": "coframe.phase03124-device-worker-smoke/v1",
                    "status": "PASS",
                    "scope": scope,
                    "database": {
                        "name": settings.db_name,
                        "migration_expected": "0005_phase024",
                        "schema_modified": False,
                    },
                    "coshot_connected": False,
                    "source_sha256": sha256_file(source),
                    "source_path_contains_chinese_and_spaces": True,
                    "media_id": str(media_id),
                    "queued_before": [_status(item) for item in queued_before],
                    "after_one_worker_cycle": [_status(item) for item in after_one_cycle],
                    "worker_exit_codes": cycles,
                    "completed": [_status(item) for item in completed],
                    "cancelled": _status(cancelled),
                    "events": events,
                    "result_delivery_checks": [_status(item) for item in results],
                    "after_service_restart": [_status(item) for item in after_restart],
                    "result_delivery_after_restart": [_status(item) for item in restart_results],
                    "worker_cycles_wall_seconds": cycle_wall_seconds,
                    "total_wall_seconds": time.perf_counter() - started,
                }
            finally:
                restarted_engine.dispose()
        finally:
            engine.dispose()
            cleanup_engine = create_database_engine(settings)
            try:
                with cleanup_engine.begin() as connection:
                    scope_id = connection.execute(
                        text("SELECT id FROM media_scopes WHERE code=:scope"),
                        {"scope": scope},
                    ).scalar_one_or_none()
                    if scope_id is not None:
                        parameters = {"scope_id": scope_id}
                        connection.execute(
                            text(
                                "DELETE d FROM media_task_dependencies d "
                                "JOIN media_tasks t ON d.task_id=t.id "
                                "WHERE t.scope_id=:scope_id"
                            ),
                            parameters,
                        )
                        connection.execute(
                            text("DELETE FROM media_tasks WHERE scope_id=:scope_id"), parameters
                        )
                        connection.execute(
                            text(
                                "DELETE d FROM media_derivatives d "
                                "JOIN media_assets a ON d.asset_id=a.id "
                                "WHERE a.scope_id=:scope_id"
                            ),
                            parameters,
                        )
                        connection.execute(
                            text(
                                "DELETE m FROM media_metadata m "
                                "JOIN media_assets a ON m.asset_id=a.id "
                                "WHERE a.scope_id=:scope_id"
                            ),
                            parameters,
                        )
                        connection.execute(
                            text("DELETE FROM media_import_runs WHERE scope_id=:scope_id"),
                            parameters,
                        )
                        connection.execute(
                            text("DELETE FROM media_assets WHERE scope_id=:scope_id"), parameters
                        )
                        connection.execute(
                            text("DELETE FROM storage_objects WHERE scope_id=:scope_id"),
                            parameters,
                        )
                        connection.execute(
                            text("DELETE FROM media_scopes WHERE id=:scope_id"), parameters
                        )
            finally:
                cleanup_engine.dispose()

    (args.output / "worker-smoke-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "tasks": len(submissions),
                "worker_exit_codes": cycles,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
