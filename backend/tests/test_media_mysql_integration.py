from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from backend.tests.media_test_utils import generate_media_fixtures, locked_ffmpeg
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from coframe_backend.config import Settings, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import MediaAsset, MediaImportRun, StorageObject
from coframe_backend.db.session import create_session_factory
from coframe_backend.main import create_app
from coframe_backend.media.errors import MediaError
from coframe_backend.media.repository import MediaRepository
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import MediaStorage, sha256_file

pytestmark = pytest.mark.mysql


def _manifest_entry(path: str, asset_id: str) -> dict[str, object]:
    return {
        "id": asset_id,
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
            "evidence_reference": "pytest-synthetic-fixture",
        },
    }


def _derived_manifest_entry(path: str, asset_id: str, derived_from: str) -> dict[str, object]:
    entry = _manifest_entry(path, asset_id)
    entry["sample_class"] = "DERIVED"
    entry["original_status"] = "KNOWN_DERIVED"
    entry["derived_from"] = derived_from
    return entry


@pytest.fixture(scope="module")
def media_integration() -> Iterator[dict[str, object]]:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("set COFRAME_RUN_MYSQL_TESTS=1 with isolated coframe_test credentials")
    get_settings.cache_clear()
    base_settings = get_settings()
    if not base_settings.db_name.endswith("_test"):
        pytest.fail("media integration tests require a DB_NAME ending in _test")

    alembic_config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")

    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        fixtures = generate_media_fixtures(root / "sources")
        derived_source = root / "sources" / "cfr_720_derived.mp4"
        completed = subprocess.run(
            [
                str(locked_ffmpeg()),
                "-hide_banner",
                "-y",
                "-i",
                str(fixtures["cfr_720"]),
                "-vf",
                "scale=320:180",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                str(derived_source),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert completed.returncode == 0, completed.stderr
        fixtures["cfr_720_derived"] = derived_source
        media_root = root / "media-test"
        settings = base_settings.model_copy(
            update={
                "media_test_root": media_root,
                "media_scope_code": "pytest-phase021",
            }
        )
        engine = create_database_engine(settings)
        manifest_path = root / "synthetic-manifest.json"
        manifest_assets = [
            _manifest_entry(fixtures[name].relative_to(root / "sources").as_posix(), name)
            for name in ("cfr_720", "cfr_1080", "no_audio", "mov", "vfr", "rotated")
        ]
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": "coframe.media-authorization/v1",
                    "dataset_id": "pytest-synthetic-phase021",
                    "assets": manifest_assets,
                }
            ),
            encoding="utf-8",
        )
        try:
            yield {
                "settings": settings,
                "engine": engine,
                "fixtures": fixtures,
                "source_root": root / "sources",
                "media_root": media_root,
                "manifest": manifest_path,
                "temporary_root": root,
            }
        finally:
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM media_task_dependencies"))
                connection.execute(text("DELETE FROM media_tasks"))
                task_scope_filter = (
                    "s.code IN ('test-phase024-pipeline','task-windows-cancel',"
                    "'task-windows-crash','task-windows-timeout','task-windows-revoked',"
                    "'test-phase024-publication')"
                )
                connection.execute(
                    text(
                        "DELETE d FROM media_derivatives d JOIN media_assets a ON d.asset_id=a.id "
                        "JOIN media_scopes s ON a.scope_id=s.id WHERE " + task_scope_filter
                    )
                )
                connection.execute(
                    text(
                        "UPDATE media_assets a JOIN media_scopes s ON a.scope_id=s.id "
                        "SET a.derivative_expires_at=NULL WHERE " + task_scope_filter
                    )
                )
            # Test-only reset of Phase 02.3 immutable-history guard before schema teardown.
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM render_clip_mappings"))
                connection.execute(text("DELETE FROM render_runs"))
                connection.execute(text("DELETE FROM edit_plans"))
            engine.dispose()

    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    get_settings.cache_clear()


def test_real_task_import_derivative_dependency_and_api(media_integration):
    from threading import Event

    from coframe_backend.db.base import utc_now_naive
    from coframe_backend.media.task_service import TaskService
    from coframe_backend.worker.main import WorkerLoop
    from coframe_contracts.derivative import DerivativeProfile
    from coframe_contracts.task import ImportInput, TaskSubmission, ThumbnailInput, ValidationInput

    source_root = media_integration["source_root"]
    source = media_integration["fixtures"]["cfr_720"]
    task_manifest = media_integration["temporary_root"] / "task-import-manifest.json"
    task_manifest.write_text(
        json.dumps(
            {
                "schema_version": "coframe.media-authorization/v1",
                "dataset_id": "pytest-task-import",
                "assets": [
                    _manifest_entry("中文 空格/cfr_720.mp4", "cfr_720"),
                    _derived_manifest_entry(
                        "cfr_720_derived.mp4",
                        "cfr_720_derived",
                        "cfr_720",
                    ),
                ],
            }
        ),
        encoding="utf-8",
    )
    settings = media_integration["settings"].model_copy(
        update={
            "media_scope_code": "test-phase024-pipeline",
            "media_test_root": media_integration["temporary_root"] / "task-media",
            "media_authorization_manifest": task_manifest,
            "media_task_inbox": source_root,
            "media_task_api_enabled": True,
            "media_task_worker_enabled": True,
        }
    )
    engine = media_integration["engine"]
    worker = WorkerLoop(settings, engine)
    base = "/api/v1/media-tasks"
    initial_digest = sha256_file(source)
    with TestClient(create_app(settings, engine)) as client:
        import_request = TaskSubmission(
            media_scope=settings.resolved_media_scope_code,
            input=ImportInput(
                task_type="MEDIA_IMPORT", manifest_entry="cfr_720", sha256=initial_digest
            ),
        )
        request = import_request.model_dump(mode="json")
        assert client.post(base, json=request | {"media_scope": "wrong-scope"}).status_code == 403
        assert (
            client.post(
                base, json=request | {"input": request["input"] | {"source_path": "not-accepted"}}
            ).status_code
            == 422
        )
        response = client.post(base, json=request)
        assert response.status_code == 202, response.text
        task_id = response.json()["task_id"]
        assert client.post(base, json=request).json()["task_id"] == task_id
        assert (
            client.post(
                base, json=request, headers={"Origin": "https://example.invalid"}
            ).status_code
            == 403
        )
        assert worker.run(cycles=1) == 0
        imported = client.get(f"{base}/{task_id}/result")
        assert imported.status_code == 200, client.get(f"{base}/{task_id}/events").text
        media_id = UUID(imported.json()["result_id"])
        thumbnail = TaskSubmission(
            media_scope=settings.resolved_media_scope_code,
            input=ThumbnailInput(
                task_type="THUMBNAIL_GENERATION",
                asset_id=media_id,
                profile=DerivativeProfile(
                    kind="thumbnail", long_edge=320, quality=4, time_us=500_000
                ),
            ),
            dependencies=[UUID(task_id)],
        )
        response = client.post(base, json=thumbnail.model_dump(mode="json"))
        assert response.status_code == 202, response.text
        thumbnail_id = response.json()["task_id"]
        task_service = TaskService(settings, engine)
        lease = task_service.queue.claim("direct-success-test")
        assert lease is not None
        task_service.execute(lease, Event(), lambda: None)
        events = client.get(f"{base}/{thumbnail_id}/events").json()
        assert [event["stage"] for event in events] == [
            "WAITING",
            "SOURCE_VALIDATION",
            "FFMPEG",
            "OUTPUT_VALIDATION",
            "FILE_PUBLICATION",
            "DATABASE_PERSISTENCE",
            "COMPLETE",
        ], events
        result = client.get(f"{base}/{thumbnail_id}/result")
        assert result.status_code == 200 and result.json()["progress"] == 100
        assert sha256_file(source) == initial_digest
        assert not list((settings.environment_media_root / "temp").glob("task-*"))

        derived_source = source_root / "cfr_720_derived.mp4"
        derived_digest = sha256_file(derived_source)
        derived_request = TaskSubmission(
            media_scope=settings.resolved_media_scope_code,
            input=ImportInput(
                task_type="MEDIA_IMPORT",
                manifest_entry="cfr_720_derived",
                sha256=derived_digest,
            ),
        )
        response = client.post(base, json=derived_request.model_dump(mode="json"))
        assert response.status_code == 202, response.text
        derived_task_id = response.json()["task_id"]
        assert worker.run(cycles=1) == 0
        derived_result = client.get(f"{base}/{derived_task_id}/result")
        assert derived_result.status_code == 200, derived_result.text
        derived_media_id = UUID(derived_result.json()["result_id"])
        assert derived_media_id != media_id
        derived_thumbnail = TaskSubmission(
            media_scope=settings.resolved_media_scope_code,
            input=ThumbnailInput(
                task_type="THUMBNAIL_GENERATION",
                asset_id=derived_media_id,
                profile=DerivativeProfile(
                    kind="thumbnail", long_edge=320, quality=4, time_us=500_000
                ),
            ),
            dependencies=[UUID(derived_task_id)],
        )
        response = client.post(base, json=derived_thumbnail.model_dump(mode="json"))
        assert response.status_code == 202, response.text
        derived_thumbnail_task = response.json()["task_id"]
        assert worker.run(cycles=1) == 0
        assert client.get(f"{base}/{derived_thumbnail_task}/result").status_code == 200, client.get(
            f"{base}/{derived_thumbnail_task}/events"
        ).text
        assert sha256_file(derived_source) == derived_digest
        assert not list((settings.environment_media_root / "temp").glob("task-*"))

        waiting = TaskSubmission(
            media_scope=settings.resolved_media_scope_code,
            input=ValidationInput(task_type="MEDIA_VALIDATION", target="MEDIA", id=media_id),
        )
        response = client.post(base, json=waiting.model_dump(mode="json"))
        assert response.status_code == 202
        waiting_id = response.json()["task_id"]
        with create_session_factory(engine).begin() as session:
            asset = session.get(MediaAsset, media_id)
            asset.derivative_expires_at = utc_now_naive()
        assert worker.run(cycles=1) == 0
        assert client.get(f"{base}/{waiting_id}").json()["error_code"] == "AUTHORIZATION_EXPIRED"
        assert client.post(base, json=thumbnail.model_dump(mode="json")).status_code == 403
        assert client.get(f"{base}/{thumbnail_id}/result").status_code == 403


@pytest.mark.skipif(os.name != "nt", reason="validates Windows Job Object process lifetime")
@pytest.mark.parametrize("action", ["cancel", "crash", "timeout", "revoked"])
def test_task_windows_real_ffmpeg_lifetime(media_integration, action):
    import ctypes
    import time
    from ctypes import wintypes

    from coframe_backend.media.task_service import TaskService
    from coframe_backend.worker.main import WorkerLoop
    from coframe_contracts.derivative import DerivativeProfile
    from coframe_contracts.task import ProxyInput, TaskStage, TaskState, TaskSubmission

    root = media_integration["temporary_root"]
    scope = f"task-windows-{action}"
    pid_file = root / f"{scope}.pid"
    media_root = root / scope
    settings = media_integration["settings"].model_copy(
        update={
            "media_scope_code": scope,
            "media_test_root": media_root,
            "media_task_worker_enabled": True,
            "media_task_lease_seconds": 5,
        }
    )
    engine = media_integration["engine"]
    imported = MediaImportService(settings, engine).import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    media_id = next(item.media_id for item in imported.results if item.asset_id == "cfr_720")
    service = TaskService(settings, engine)
    task_id = service.submit(
        TaskSubmission(
            media_scope=scope,
            max_retries=0 if action == "timeout" else 1,
            input=ProxyInput(
                task_type="PROXY_GENERATION",
                asset_id=media_id,
                profile=DerivativeProfile(kind="proxy", long_edge=640, quality=23),
            ),
        )
    ).task_id
    env = os.environ | {
        "MEDIA_SCOPE_CODE": scope,
        "MEDIA_TEST_ROOT": str(media_root),
        "MEDIA_TASK_WORKER_ENABLED": "1",
        "MEDIA_TASK_LEASE_SECONDS": "5",
        "MEDIA_TASK_TIMEOUT_SECONDS": "4" if action == "timeout" else "40",
        "WORKER_ID": f"isolated-{scope}",
    }
    # Read-rate pacing keeps the genuine encoding process observable in this isolated test.
    launch = """
import subprocess
import sys
from pathlib import Path
from coframe_backend.worker.main import run

original_popen = subprocess.Popen
def monitored(command, **kwargs):
    if '-progress' in command:
        index = command.index('-i')
        command[index:index] = ['-readrate', '0.1']
        proc = original_popen(command, **kwargs)
        Path(sys.argv[1]).write_text(str(proc.pid), encoding='ascii')
        return proc
    return original_popen(command, **kwargs)
subprocess.Popen = monitored
raise SystemExit(run(['--once']))
"""
    worker = subprocess.Popen(
        [sys.executable, "-c", launch, str(pid_file)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    tool_handle = None
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline and worker.poll() is None:
            if pid_file.is_file() and list((media_root / "temp").glob("task-*.part")):
                tool_handle = kernel.OpenProcess(0x00100000, False, int(pid_file.read_text()))
                break
            time.sleep(0.05)
        assert tool_handle
        assert kernel.WaitForSingleObject(tool_handle, 0) == 258
        assert service.queue.get(task_id).stage == TaskStage.FFMPEG
        changed_at = time.monotonic()
        if action == "cancel":
            assert service.queue.cancel(task_id).state == TaskState.CANCELLING
        elif action == "crash":
            worker.kill()
        elif action == "revoked":
            from coframe_backend.db.base import utc_now_naive

            with create_session_factory(engine).begin() as session:
                session.get(MediaAsset, media_id).derivative_expires_at = utc_now_naive()
        _stdout, stderr = worker.communicate(timeout=20)
        assert worker.returncode == (1 if action == "crash" else 0), stderr.decode(errors="replace")
        assert kernel.WaitForSingleObject(tool_handle, 2500) == 0
        if action == "crash":
            recovery = WorkerLoop(settings, engine)
            recovery.worker_id = "recovery-worker"
            recovery_deadline = time.monotonic() + 18
            while time.monotonic() < recovery_deadline:
                assert recovery.run(cycles=1) == 0
                if service.queue.get(task_id).state == TaskState.SUCCEEDED:
                    break
                time.sleep(0.2)
            status = service.result(task_id)
            assert status.attempt == 2
            assert any(
                event.error_code == "WORKER_LEASE_EXPIRED"
                for event in service.queue.events(task_id, 0, 100)
            )
            print(f"Windows crash to recovered success seconds={time.monotonic() - changed_at:.3f}")
        elif action == "cancel":
            assert service.queue.get(task_id).state == TaskState.CANCELLED
            print(f"Windows cancellation seconds={time.monotonic() - changed_at:.3f}")
        elif action == "timeout":
            status = service.queue.get(task_id)
            assert status.state == TaskState.FAILED and status.error_code == "TASK_TIMEOUT"
        else:
            status = service.queue.get(task_id)
            assert status.state == TaskState.FAILED and status.error_code == "AUTHORIZATION_EXPIRED"
        assert not list((media_root / "temp").glob("task-*"))
        assert service.queue.consistency()["consistent"]
    finally:
        if tool_handle is not None:
            kernel.CloseHandle(tool_handle)
        if worker.poll() is None:
            worker.kill()
            worker.communicate(timeout=10)


def test_task_publication_compensation_retry_and_permanent_error(media_integration):
    import time

    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    from coframe_backend.media.control import operation
    from coframe_backend.media.task_service import AttemptControl, TaskService
    from coframe_backend.worker.main import WorkerLoop
    from coframe_contracts.derivative import DerivativeProfile
    from coframe_contracts.task import TaskState, TaskSubmission, ThumbnailInput

    scope = "test-phase024-publication"
    root = media_integration["temporary_root"] / scope
    settings = media_integration["settings"].model_copy(
        update={
            "media_scope_code": scope,
            "media_test_root": root,
            "media_task_worker_enabled": True,
        }
    )
    engine = media_integration["engine"]
    batch = MediaImportService(settings, engine).import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    media_id = next(item.media_id for item in batch.results if item.asset_id == "cfr_720")
    service = TaskService(settings, engine)
    worker = WorkerLoop(settings, engine)
    submission = TaskSubmission(
        media_scope=scope,
        input=ThumbnailInput(
            task_type="THUMBNAIL_GENERATION",
            asset_id=media_id,
            profile=DerivativeProfile(kind="thumbnail", long_edge=320, quality=4),
        ),
    )
    task_id = service.submit(submission).task_id
    injected = False

    def fail_first_publication(_session):
        nonlocal injected
        control = operation.get()
        if (
            isinstance(control, AttemptControl)
            and control.publication_row is not None
            and not injected
        ):
            assert list((root / "thumbnails").rglob("*.jpg"))
            injected = True
            raise OperationalError("synthetic publication failure", None, RuntimeError())

    event.listen(Session, "before_commit", fail_first_publication)
    try:
        assert worker.run(cycles=1) == 0
    finally:
        event.remove(Session, "before_commit", fail_first_publication)
    assert injected
    status = service.queue.get(task_id)
    assert (
        status.state == TaskState.RETRY_WAIT and status.error_code == "DERIVATIVE_DATABASE_FAILED"
    )
    assert status.result_id is None and not list((root / "thumbnails").rglob("*.jpg"))
    assert not list((root / "temp").glob("task-*"))
    assert (status.available_at - status.updated_at).total_seconds() == 2
    time.sleep(2.05)
    assert worker.run(cycles=1) == 0
    assert service.result(task_id).attempt == 2
    assert len(list((root / "thumbnails").rglob("*.jpg"))) == 1
    invalid = submission.model_copy(
        update={
            "input": submission.input.model_copy(
                update={
                    "profile": DerivativeProfile(
                        kind="thumbnail",
                        long_edge=320,
                        quality=4,
                        time_us=999_000_000,
                    )
                }
            )
        }
    )
    invalid_id = service.submit(invalid).task_id
    assert worker.run(cycles=1) == 0
    status = service.queue.get(invalid_id)
    assert status.state == TaskState.FAILED and status.attempt == 1
    assert status.error_code == "THUMBNAIL_TIME_OUTSIDE_VIDEO"
    assert service.submit(invalid).task_id == invalid_id


def test_manifest_import_is_real_end_to_end_and_idempotent(
    media_integration: dict[str, object],
) -> None:
    settings = media_integration["settings"]
    engine = media_integration["engine"]
    manifest = media_integration["manifest"]
    source_root = media_integration["source_root"]
    assert isinstance(settings, Settings)
    assert isinstance(manifest, Path)
    assert isinstance(source_root, Path)
    source_hashes = {
        path.name: sha256_file(path) for path in source_root.rglob("*") if path.is_file()
    }

    service = MediaImportService(settings, engine)  # type: ignore[arg-type]
    first = service.import_manifest(manifest, source_root)
    second = service.import_manifest(manifest, source_root)

    assert [item.status for item in first.results] == ["IMPORTED"] * 6
    assert [item.status for item in second.results] == ["DUPLICATE"] * 6
    assert all(item.deduplicated for item in second.results)

    factory = create_session_factory(engine)  # type: ignore[arg-type]
    with factory() as session:
        scope = MediaRepository(session, MediaStorage(settings)).get_scope("pytest-phase021")
        assert scope is not None
        assert (
            session.scalar(
                select(func.count()).select_from(MediaAsset).where(MediaAsset.scope_id == scope.id)
            )
            == 6
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(StorageObject)
                .where(StorageObject.scope_id == scope.id)
            )
            == 6
        )
        import_runs = session.scalars(
            select(MediaImportRun).where(MediaImportRun.scope_id == scope.id)
        ).all()
        assert {run.status for run in import_runs} == {"COMMITTED", "DUPLICATE"}
        assert all(
            "evidence=pytest-synthetic-fixture" in run.authorization_reference
            for run in import_runs
        )

    storage = MediaStorage(settings)
    files = storage.iter_object_paths()
    assert len(files) == 6
    for path in source_root.rglob("*"):
        if path.is_file():
            assert sha256_file(path) == source_hashes[path.name]

    with factory() as session:
        repository = MediaRepository(session, storage)
        scope = repository.get_scope("pytest-phase021")
        assert scope is not None
        detail = repository.get_asset_detail(
            scope.id,
            first.results[0].media_id,  # type: ignore[arg-type]
        )
    assert detail is not None
    assert detail.metadata.video_streams[0].codec_name == "h264"
    assert detail.metadata.audio_streams[0].codec_name == "aac"
    assert detail.validation.status == "FULLY_VALIDATED"
    assert str(media_integration["media_root"]) not in detail.model_dump_json()


def test_media_api_and_cli_query_persisted_assets(
    media_integration: dict[str, object],
) -> None:
    settings = media_integration["settings"]
    engine = media_integration["engine"]
    assert isinstance(settings, Settings)
    app = create_app(settings, engine)  # type: ignore[arg-type]

    with TestClient(app) as client:
        listing = client.get("/api/v1/media", params={"limit": 3, "offset": 0})
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 6
        assert len(body["items"]) == 3
        media_id = body["items"][0]["id"]
        detail = client.get(f"/api/v1/media/{media_id}")
        assert detail.status_code == 200
        assert detail.json()["validation"]["status"] == "FULLY_VALIDATED"
        assert str(media_integration["media_root"]) not in detail.text
        assert client.get("/api/v1/media/00000000-0000-0000-0000-000000000000").status_code == 404
        assert client.get("/api/v1/media", params={"limit": 101}).status_code == 422

    env = os.environ.copy()
    env["MEDIA_TEST_ROOT"] = str(media_integration["media_root"])
    env["MEDIA_SCOPE_CODE"] = "pytest-phase021"
    cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "coframe_backend.media.cli",
            "list",
            "--limit",
            "2",
        ],
        cwd=Path(__file__).parents[2],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert cli.returncode == 0, cli.stderr
    assert json.loads(cli.stdout)["total"] == 6

    cli_import = subprocess.run(
        [
            sys.executable,
            "-m",
            "coframe_backend.media.cli",
            "import",
            "--media-root",
            str(media_integration["source_root"]),
            "--manifest",
            str(media_integration["manifest"]),
            "--asset-id",
            "cfr_720",
        ],
        cwd=Path(__file__).parents[2],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert cli_import.returncode == 0, cli_import.stderr
    assert json.loads(cli_import.stdout)["deduplicated"] is True


def test_invalid_media_is_recorded_as_failed(
    media_integration: dict[str, object],
) -> None:
    settings = media_integration["settings"]
    engine = media_integration["engine"]
    fixtures = media_integration["fixtures"]
    source_root = media_integration["source_root"]
    assert isinstance(settings, Settings)
    assert isinstance(fixtures, dict)
    assert isinstance(source_root, Path)
    service = MediaImportService(settings, engine)  # type: ignore[arg-type]
    for name in ("empty", "text_as_mp4", "truncated", "audio_only"):
        source = fixtures[name]
        with pytest.raises(MediaError) as caught:
            service.import_one(
                MediaImportRequest(
                    source_path=source,
                    sample_class="SYNTHETIC",
                    device_id="SYNTHETIC",
                    original_status="UNKNOWN",
                    internal_use_authorized=True,
                    photographer_authorization="NOT_APPLICABLE",
                    participant_consent="NOT_APPLICABLE",
                    derived_from=None,
                    authorization_reference="pytest-invalid-fixture",
                    retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_RETENTION",
                )
            )
        assert getattr(caught.value, "code", None) is not None
        assert caught.value.import_run_id is not None

    factory = create_session_factory(engine)  # type: ignore[arg-type]
    with factory() as session:
        failed = session.scalars(
            select(MediaImportRun).where(
                MediaImportRun.authorization_reference == "pytest-invalid-fixture"
            )
        ).all()
        assert len(failed) == 4
        assert {run.status for run in failed} == {"FAILED"}
    assert not list(MediaStorage(settings).temp_root.glob("*"))


def test_concurrent_import_creates_one_asset(
    media_integration: dict[str, object],
) -> None:
    base_settings = media_integration["settings"]
    engine = media_integration["engine"]
    fixtures = media_integration["fixtures"]
    root = media_integration["temporary_root"]
    assert isinstance(base_settings, Settings)
    assert isinstance(fixtures, dict)
    assert isinstance(root, Path)
    settings = base_settings.model_copy(
        update={
            "media_test_root": root / "concurrent-media",
            "media_scope_code": "pytest-concurrent",
        }
    )
    service = MediaImportService(settings, engine)  # type: ignore[arg-type]
    request = MediaImportRequest(
        source_path=fixtures["concurrent"],
        sample_class="SYNTHETIC",
        device_id="SYNTHETIC",
        original_status="UNKNOWN",
        internal_use_authorized=True,
        photographer_authorization="NOT_APPLICABLE",
        participant_consent="NOT_APPLICABLE",
        derived_from=None,
        authorization_reference="pytest-concurrent",
        retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: service.import_one(request), range(2)))

    assert sorted(item.deduplicated for item in outcomes) == [False, True]
    assert len(MediaStorage(settings).iter_object_paths()) == 1
    factory = create_session_factory(engine)  # type: ignore[arg-type]
    with factory() as session:
        scope = MediaRepository(session, MediaStorage(settings)).get_scope("pytest-concurrent")
        assert scope is not None
        assert (
            session.scalar(
                select(func.count()).select_from(MediaAsset).where(MediaAsset.scope_id == scope.id)
            )
            == 1
        )


def test_database_failure_rolls_back_catalog_and_reports_orphan(
    media_integration: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_settings = media_integration["settings"]
    engine = media_integration["engine"]
    fixtures = media_integration["fixtures"]
    root = media_integration["temporary_root"]
    assert isinstance(base_settings, Settings)
    assert isinstance(fixtures, dict)
    assert isinstance(root, Path)
    settings = base_settings.model_copy(
        update={
            "media_test_root": root / "rollback-media",
            "media_scope_code": "pytest-rollback",
        }
    )

    def fail_create(*_args: object, **_kwargs: object) -> None:
        raise IntegrityError("synthetic insert", {}, RuntimeError("synthetic failure"))

    monkeypatch.setattr(MediaRepository, "create_asset", fail_create)
    service = MediaImportService(settings, engine)  # type: ignore[arg-type]
    with pytest.raises(MediaError) as caught:
        service.import_one(
            MediaImportRequest(
                source_path=fixtures["cfr_720"],
                sample_class="SYNTHETIC",
                device_id="SYNTHETIC",
                original_status="UNKNOWN",
                internal_use_authorized=True,
                photographer_authorization="NOT_APPLICABLE",
                participant_consent="NOT_APPLICABLE",
                derived_from=None,
                authorization_reference="pytest-rollback",
                retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
            )
        )
    assert getattr(caught.value, "code", None) == "MEDIA_DATABASE_COMMIT_FAILED"

    storage = MediaStorage(settings)
    factory = create_session_factory(engine)  # type: ignore[arg-type]
    with factory() as session:
        repository = MediaRepository(session, storage)
        scope = repository.get_scope("pytest-rollback")
        assert scope is not None
        assert (
            session.scalar(
                select(func.count()).select_from(MediaAsset).where(MediaAsset.scope_id == scope.id)
            )
            == 0
        )
        consistency = repository.consistency_report(scope.id)
    assert consistency["consistent"] is False
    assert len(consistency["orphan_object_keys"]) == 1  # type: ignore[arg-type]


def test_unauthorized_missing_file_is_excluded_without_reading(
    media_integration: dict[str, object],
) -> None:
    settings = media_integration["settings"]
    engine = media_integration["engine"]
    root = media_integration["temporary_root"]
    assert isinstance(settings, Settings)
    assert isinstance(root, Path)
    manifest = root / "unauthorized-missing.json"
    entry = _manifest_entry("does-not-exist.mp4", "missing-unauthorized")
    entry["sample_class"] = "AUTHORIZED_REAL"
    authorization = entry["authorization"]
    assert isinstance(authorization, dict)
    authorization["photographer_authorization"] = "UNKNOWN"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "coframe.media-authorization/v1",
                "dataset_id": "unauthorized-missing",
                "assets": [entry],
            }
        ),
        encoding="utf-8",
    )

    service = MediaImportService(settings, engine)  # type: ignore[arg-type]
    result = service.import_manifest(manifest, root / "unused-source-root")

    assert result.results[0].status == "EXCLUDED"
    assert result.results[0].reason == "PHOTOGRAPHER_AUTHORIZATION_NOT_CONFIRMED"
    assert result.results[0].media_id is None


def test_derivative_mysql_cache_access_and_compensation(media_integration, monkeypatch):
    from datetime import timedelta
    from uuid import UUID

    from sqlalchemy import delete, event
    from sqlalchemy.exc import OperationalError

    from coframe_backend.db.base import utc_now_naive
    from coframe_backend.db.models import MediaDerivative
    from coframe_backend.media.derivatives import DerivativeService
    from coframe_contracts.derivative import DerivativeProfile

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "derivatives",
            "media_scope_code": "test-derivatives",
            "derivative_test_api_enabled": True,
        }
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    batch = importer.import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    mid = next(r.media_id for r in batch.results if r.asset_id == "cfr_1080")
    assert mid
    service = DerivativeService(settings, engine)
    profile = DerivativeProfile(kind="proxy", long_edge=960, quality=23)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: service.create(mid, profile), range(2)))
        assert sorted(item["cache_hit"] for item in results) == [False, True]
        assert results[0]["id"] == results[1]["id"] and results[0]["result"]["width"] == 960
        ident = UUID(results[0]["id"])
        with service.sessions() as session:
            item = session.get(MediaDerivative, ident)
            fields = {
                name: getattr(item, name)
                for name in (
                    "asset_id",
                    "cache_hash",
                    "sha256",
                    "size_bytes",
                    "kind",
                    "object_key",
                    "profile",
                    "result",
                )
            }
        with pytest.raises(IntegrityError), service.sessions.begin() as session:
            session.add(MediaDerivative(**fields))
        from uuid import uuid4

        with pytest.raises(IntegrityError), service.sessions.begin() as session:
            session.add(MediaDerivative(**(fields | {"asset_id": uuid4()})))
        _, path = service.lookup(mid, ident)
        url = f"/api/v1/media/{mid}/derivatives/{ident}/content"
        with TestClient(create_app(settings, engine)) as client:
            listing = client.get(f"/api/v1/media/{mid}/derivatives")
            assert listing.status_code == 200
            assert [item["id"] for item in listing.json()] == [str(ident)]
            response = client.get(url, headers={"Range": "bytes=3-15"})
            assert response.status_code == 206 and len(response.content) == 13
            with path.open("rb") as handle:
                handle.seek(3)
                assert handle.read(13) == response.content
            assert (
                client.get(url, headers={"Range": f"bytes={path.stat().st_size}-"}).status_code
                == 416
            )
        other = settings.model_copy(update={"media_scope_code": "another-scope"})
        with TestClient(create_app(other, engine)) as client:
            assert client.get(url).status_code == 404
        with TestClient(
            create_app(settings.model_copy(update={"derivative_test_api_enabled": False}), engine)
        ) as client:
            assert client.get(url).status_code == 403
        with service.sessions.begin() as session:
            src = session.get(MediaAsset, mid)
            src.derivative_expires_at = utc_now_naive() - timedelta(seconds=1)
        with pytest.raises(MediaError, match="Authorization expired"):
            service.create(mid, profile)
        with service.sessions.begin() as session:
            src = session.get(MediaAsset, mid)
            src.derivative_expires_at = None
            src.status = "QUARANTINED"
        with TestClient(create_app(settings, engine)) as client:
            assert client.get(url).status_code >= 400
        with service.sessions.begin() as session:
            session.get(MediaAsset, mid).status = "READY"

        def broken_commit(connection):
            raise OperationalError("synthetic commit failure", None, RuntimeError())

        event.listen(engine, "commit", broken_commit, once=True)
        with pytest.raises(MediaError, match="transaction failed"):
            service.create(mid, DerivativeProfile(kind="thumbnail", long_edge=480, quality=3))
        assert service.consistency()["orphans"] == 1
        with monkeypatch.context() as scoped:
            scoped.setattr(MediaStorage, "used_bytes", lambda self: 10**16)
            with pytest.raises(MediaError, match="quota"):
                service.create(mid, profile.model_copy(update={"quality": 22}))
        from coframe_backend.media.runner import MediaToolRunner, ToolExecution

        with monkeypatch.context() as scoped:
            scoped.setattr(
                MediaToolRunner,
                "encode_derivative",
                lambda *args: ToolExecution("encode", None, 1, "", "", True, False, False),
            )
            with pytest.raises(MediaError, match="timeout"):
                service.create(mid, profile.model_copy(update={"quality": 22}))
        assert not list(service.storage.temp_root.iterdir())
        with path.open("ab") as handle:
            handle.write(b"synthetic damage")
        assert service.consistency()["invalid"] == [str(ident)]
        with pytest.raises(MediaError, match="integrity"):
            service.create(mid, profile)
    finally:
        with service.sessions.begin() as session:
            session.get(MediaAsset, mid).derivative_expires_at = None
            session.execute(delete(MediaDerivative).where(MediaDerivative.asset_id == mid))


def test_edit_plan_render_cache_traceability_and_api(media_integration):
    from uuid import uuid4

    from coframe_backend.media.renders import RenderService
    from coframe_contracts.edit import (
        ClipSpecification,
        EditPlan,
        OutputProfile,
        SourceTimeRange,
    )

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "renders",
            "media_scope_code": "test-renders",
            "render_test_api_enabled": True,
        }
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    batch = importer.import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    by_name = {item.asset_id: item.media_id for item in batch.results}
    cfr_id = by_name["cfr_720"]
    vfr_id = by_name["vfr"]
    no_audio_id = by_name["no_audio"]
    assert cfr_id and vfr_id and no_audio_id
    with importer.session_factory() as session:
        refs = [
            session.get(MediaAsset, asset_id).authorization_reference
            for asset_id in (cfr_id, vfr_id, no_audio_id)
        ]

    clips = [
        ClipSpecification(
            clip_id="cfr-first",
            asset_id=cfr_id,
            video_stream_index=0,
            audio_stream_index=1,
            source_range=SourceTimeRange(start_us=100_000, end_us=600_000),
            ordinal=0,
        ),
        ClipSpecification(
            clip_id="vfr-silence",
            asset_id=vfr_id,
            video_stream_index=0,
            audio_stream_index=None,
            source_range=SourceTimeRange(start_us=200_000, end_us=800_000),
            ordinal=1,
        ),
        ClipSpecification(
            clip_id="cfr-reused",
            asset_id=cfr_id,
            video_stream_index=0,
            audio_stream_index=1,
            source_range=SourceTimeRange(start_us=1_000_000, end_us=1_400_000),
            ordinal=2,
        ),
    ]
    plan = EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope=settings.resolved_media_scope_code,
        clips=clips,
        output=OutputProfile(name="LANDSCAPE_720", width=1280, height=720, threads=2),
        total_duration_us=sum(item.duration_us for item in clips),
        source_authorization_refs=refs,
    )
    source_paths = {
        cfr_id: media_integration["fixtures"]["cfr_720"],
        vfr_id: media_integration["fixtures"]["vfr"],
        no_audio_id: media_integration["fixtures"]["no_audio"],
    }
    source_hashes = {asset_id: sha256_file(path) for asset_id, path in source_paths.items()}
    service = RenderService(settings, engine)
    validation = service.validate(plan)
    assert validation["status"] == "VALID"
    first = service.create(plan)
    assert first["status"] == "SUCCEEDED" and first["cache_hit"] is False
    assert len(first["mappings"]) == 3
    assert first["validation"]["output_frame_count"] == 45
    assert first["validation"]["audio_sample_count"] > 0
    assert [item["output_start_frame"] for item in first["mappings"]] == [0, 15, 33]
    assert first["mappings"][0]["original_asset_id"] == str(cfr_id)
    assert first["mappings"][2]["original_asset_id"] == str(cfr_id)
    second = service.create(plan)
    assert second["cache_hit"] is True and second["id"] == first["id"]
    assert {asset_id: sha256_file(path) for asset_id, path in source_paths.items()} == source_hashes

    render_id = UUID(first["id"])
    with TestClient(create_app(settings, engine)) as client:
        listing = client.get("/api/v1/renders")
        assert listing.status_code == 200
        assert listing.json()["total"] == 1
        detail = client.get(f"/api/v1/renders/{render_id}")
        assert detail.status_code == 200
        assert detail.json()["mappings"][1]["audio_mode"] == "SILENCE_MISSING"
        mapping = client.get(f"/api/v1/renders/{render_id}/mapping")
        assert mapping.status_code == 200 and len(mapping.json()) == 3
        content = client.get(
            f"/api/v1/renders/{render_id}/content",
            headers={"Range": "bytes=5-20"},
        )
        assert content.status_code == 206 and len(content.content) == 16
        assert str(settings.environment_media_root) not in detail.text
        other_scope = settings.model_copy(update={"media_scope_code": "another-render-scope"})
        with TestClient(create_app(other_scope, engine)) as other_client:
            assert other_client.get(f"/api/v1/renders/{render_id}").status_code == 404
        disabled = settings.model_copy(update={"render_test_api_enabled": False})
        with TestClient(create_app(disabled, engine)) as disabled_client:
            assert disabled_client.get(f"/api/v1/renders/{render_id}").status_code == 403

    reordered = plan.model_copy(
        update={
            "clips": [
                clips[0].model_copy(update={"ordinal": 0}),
                clips[2].model_copy(update={"ordinal": 1}),
                clips[1].model_copy(update={"ordinal": 2}),
            ],
            "plan_version": 2,
        }
    )
    reordered_result = service.create(reordered)
    assert reordered_result["cache_hit"] is False
    assert reordered_result["id"] != first["id"]

    conflicting = plan.model_copy(update={"clips": reordered.clips})
    with pytest.raises(MediaError, match="different content"):
        service.create(conflicting)

    concurrent_clip = clips[0].model_copy(
        update={
            "clip_id": "concurrent",
            "source_range": SourceTimeRange(start_us=100_000, end_us=600_000),
        }
    )
    concurrent_plan = EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope=settings.resolved_media_scope_code,
        clips=[concurrent_clip],
        output=plan.output,
        total_duration_us=concurrent_clip.duration_us,
        source_authorization_refs=refs,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        concurrent_results = list(pool.map(lambda _: service.create(concurrent_plan), range(2)))
    assert sorted(item["cache_hit"] for item in concurrent_results) == [False, True]
    assert concurrent_results[0]["id"] == concurrent_results[1]["id"]

    report = service.consistency()
    assert report["consistent"] is True
    _result, export_path = service.content(render_id)
    original_export = export_path.read_bytes()
    with export_path.open("ab") as handle:
        handle.write(b"damaged")
    assert service.consistency()["invalid"] == [str(render_id)]
    with pytest.raises(MediaError, match="integrity"):
        service.get(render_id)
    export_path.write_bytes(original_export)
    with service.sessions.begin() as session:
        session.get(MediaAsset, cfr_id).status = "QUARANTINED"
    with pytest.raises(MediaError):
        service.get(render_id)
    with service.sessions.begin() as session:
        session.get(MediaAsset, cfr_id).status = "READY"


def test_audio_video_pulse_content_sync(media_integration):
    import struct
    from uuid import uuid4

    from backend.tests.media_test_utils import _run_ffmpeg, locked_ffmpeg

    from coframe_backend.media.renders import RenderService
    from coframe_contracts.edit import (
        ClipSpecification,
        EditPlan,
        OutputProfile,
        SourceTimeRange,
    )

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "av-sync",
            "media_scope_code": "test-av-sync",
            "render_test_api_enabled": True,
        }
    )
    source_root = media_integration["temporary_root"] / "av-sync-source"
    source_root.mkdir()
    source = source_root / "sync-pulse.mp4"
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=640x360:r=30:d=6",
        "-f",
        "lavfi",
        "-i",
        (
            "aevalsrc='if(between(t\\,2\\,2.04)+between(t\\,4\\,4.04),"
            "0.8*sin(2*PI*1000*t)\\,0)':s=48000:d=6"
        ),
        "-vf",
        (
            "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:"
            "enable='between(t,2,2.06)+between(t,4,4.06)'"
        ),
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-g",
        "30",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-shortest",
        str(source),
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    imported = importer.import_one(
        MediaImportRequest(
            source_path=source,
            sample_class="SYNTHETIC",
            device_id="SYNTHETIC",
            original_status="KNOWN_DERIVED",
            internal_use_authorized=True,
            photographer_authorization="NOT_APPLICABLE",
            participant_consent="NOT_APPLICABLE",
            derived_from="pytest-sync-pulse-generator",
            authorization_reference="pytest-av-sync-fixture",
            retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
        )
    )
    asset_id = imported.asset.id
    with importer.session_factory() as session:
        authorization_reference = session.get(MediaAsset, asset_id).authorization_reference
    clip = ClipSpecification(
        clip_id="sync-pulse",
        asset_id=asset_id,
        video_stream_index=0,
        audio_stream_index=1,
        source_range=SourceTimeRange(start_us=1_500_000, end_us=4_500_000),
        ordinal=0,
    )
    plan = EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope=settings.resolved_media_scope_code,
        clips=[clip],
        output=OutputProfile(name="LANDSCAPE_720", width=1280, height=720, threads=2),
        total_duration_us=clip.duration_us,
        source_authorization_refs=[authorization_reference],
    )
    service = RenderService(settings, engine)
    rendered = service.create(plan)
    _result, output = service.content(UUID(rendered["id"]))

    video_bytes = subprocess.check_output(
        [
            str(locked_ffmpeg()),
            "-v",
            "error",
            "-i",
            str(output),
            "-vf",
            "scale=8:8,format=gray",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    frame_luma = [
        sum(video_bytes[index : index + 64]) / 64 for index in range(0, len(video_bytes), 64)
    ]
    video_pulses = [index / 30 for index, value in enumerate(frame_luma) if value > 128]
    audio_bytes = subprocess.check_output(
        [
            str(locked_ffmpeg()),
            "-v",
            "error",
            "-i",
            str(output),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ]
    )
    samples = struct.unpack(f"<{len(audio_bytes) // 4}f", audio_bytes)
    window = 48
    audio_pulses = [
        index / 48000
        for index in range(0, len(samples) - window, window)
        if max(abs(item) for item in samples[index : index + window]) > 0.1
    ]
    assert len(video_pulses) >= 2 and len(audio_pulses) >= 2
    video_onsets = [video_pulses[0]]
    audio_onsets = [audio_pulses[0]]
    for group, onsets in ((video_pulses, video_onsets), (audio_pulses, audio_onsets)):
        for value in group:
            if value - onsets[-1] > 0.5:
                onsets.append(value)
    sync_errors_ms = [
        abs(video_time - audio_time) * 1000
        for video_time, audio_time in zip(video_onsets[:2], audio_onsets[:2], strict=True)
    ]
    print(
        {
            "video_onsets_s": video_onsets[:2],
            "audio_onsets_s": audio_onsets[:2],
            "sync_errors_ms": sync_errors_ms,
            "audio_sample_count": rendered["validation"]["audio_sample_count"],
        }
    )
    assert max(sync_errors_ms) <= 50
    assert rendered["validation"]["audio_sample_count"] == 144000


def test_synthetic_1080p_mov_and_rotation_render(media_integration):
    from uuid import uuid4

    from coframe_backend.media.renders import RenderService
    from coframe_contracts.edit import (
        ClipSpecification,
        EditPlan,
        OutputProfile,
        SourceTimeRange,
    )

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "render-1080",
            "media_scope_code": "test-render-1080",
            "render_test_api_enabled": True,
        }
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    batch = importer.import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    by_name = {item.asset_id: item.media_id for item in batch.results}
    selected = [by_name[name] for name in ("cfr_1080", "mov", "rotated")]
    assert all(selected)
    with importer.session_factory() as session:
        refs = [session.get(MediaAsset, asset_id).authorization_reference for asset_id in selected]
    clips = []
    for ordinal, asset_id in enumerate(selected):
        clips.append(
            ClipSpecification(
                clip_id=f"synthetic-{ordinal}",
                asset_id=asset_id,
                video_stream_index=0,
                audio_stream_index=1 if ordinal < 2 else None,
                source_range=SourceTimeRange(start_us=250_000, end_us=750_000),
                ordinal=ordinal,
            )
        )
    plan = EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope=settings.resolved_media_scope_code,
        clips=clips,
        output=OutputProfile(
            name="LANDSCAPE_1080",
            width=1920,
            height=1080,
            threads=2,
        ),
        total_duration_us=1_500_000,
        source_authorization_refs=refs,
    )
    result = RenderService(settings, engine).create(plan)
    assert result["status"] == "SUCCEEDED"
    assert result["profile"]["name"] == "LANDSCAPE_1080"
    assert result["validation"]["output_width"] == 1920
    assert result["validation"]["output_height"] == 1080
    assert result["validation"]["output_frame_count"] == 45
    assert result["validation"]["full_video_decode"] is True
    assert result["mappings"][2]["audio_mode"] == "SILENCE_MISSING"


def test_edit_validation_rejects_scope_streams_ranges_authorization_and_corruption(
    media_integration,
):
    from datetime import timedelta
    from stat import S_IWRITE
    from uuid import uuid4

    from coframe_backend.db.base import utc_now_naive
    from coframe_backend.media.renders import RenderService
    from coframe_contracts.edit import (
        ClipSpecification,
        EditPlan,
        OutputProfile,
        SourceTimeRange,
    )

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "validation",
            "media_scope_code": "test-render-validation",
            "render_test_api_enabled": True,
        }
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    batch = importer.import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    media_id = next(item.media_id for item in batch.results if item.asset_id == "cfr_720")
    assert media_id
    with importer.session_factory() as session:
        asset = session.get(MediaAsset, media_id)
        authorization_reference = asset.authorization_reference
    base_clip = ClipSpecification(
        clip_id="validation",
        asset_id=media_id,
        video_stream_index=0,
        audio_stream_index=1,
        source_range=SourceTimeRange(start_us=0, end_us=500_000),
        ordinal=0,
    )

    def build(
        clip: ClipSpecification = base_clip,
        *,
        scope: str | None = None,
        total: int | None = None,
    ) -> EditPlan:
        return EditPlan(
            plan_id=uuid4(),
            plan_version=1,
            media_scope=scope or settings.resolved_media_scope_code,
            clips=[clip],
            output=OutputProfile(name="LANDSCAPE_720", width=1280, height=720, threads=2),
            total_duration_us=total or clip.duration_us,
            source_authorization_refs=[authorization_reference],
        )

    service = RenderService(settings, engine)

    def assert_codes(plan: EditPlan, *codes: str) -> None:
        with pytest.raises(MediaError) as caught:
            service.validate(plan)
        assert caught.value.code == "EDIT_PLAN_VALIDATION_FAILED"
        assert caught.value.details is not None
        actual = {
            item["code"]
            for item in caught.value.details["validation"]["issues"]  # type: ignore[index]
        }
        assert set(codes).issubset(actual)

    assert_codes(build(scope="other-scope"), "CROSS_SCOPE_PLAN")
    assert_codes(
        build(base_clip.model_copy(update={"video_stream_index": 31})),
        "VIDEO_STREAM_NOT_FOUND",
    )
    assert_codes(
        build(base_clip.model_copy(update={"audio_stream_index": 31})),
        "AUDIO_STREAM_NOT_FOUND",
    )
    assert_codes(
        build(
            base_clip.model_copy(
                update={"source_range": SourceTimeRange(start_us=0, end_us=99_000_000)}
            )
        ),
        "SOURCE_RANGE_OUT_OF_BOUNDS",
    )
    missing = base_clip.model_copy(update={"asset_id": uuid4()})
    with pytest.raises(MediaError):
        service.validate(build(missing))

    with service.sessions.begin() as session:
        session.get(MediaAsset, media_id).derivative_expires_at = utc_now_naive() - timedelta(
            seconds=1
        )
    assert_codes(build(), "AUTHORIZATION_EXPIRED")
    with service.sessions.begin() as session:
        row = session.get(MediaAsset, media_id)
        row.derivative_expires_at = None
        row.status = "QUARANTINED"
    assert_codes(build(), "SOURCE_NOT_READY")
    with service.sessions.begin() as session:
        session.get(MediaAsset, media_id).status = "READY"

    with service.sessions() as session:
        source_path = service.sources.resolve(session, media_id)[1]
    original = source_path.read_bytes()
    original_mode = source_path.stat().st_mode
    source_path.chmod(original_mode | S_IWRITE)
    with source_path.open("ab") as handle:
        handle.write(b"damage")
    assert_codes(build(), "SOURCE_INTEGRITY_FAILED")
    source_path.write_bytes(original)
    source_path.chmod(original_mode)

    from backend.tests.media_test_utils import _run_ffmpeg

    hdr_source = media_integration["temporary_root"] / "hdr-validation.mp4"
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x240:r=30:d=1",
        "-vf",
        "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(hdr_source),
    )
    hdr_import = importer.import_one(
        MediaImportRequest(
            source_path=hdr_source,
            sample_class="SYNTHETIC",
            device_id="SYNTHETIC",
            original_status="KNOWN_DERIVED",
            internal_use_authorized=True,
            photographer_authorization="NOT_APPLICABLE",
            participant_consent="NOT_APPLICABLE",
            derived_from="pytest-hdr-generator",
            authorization_reference="pytest-hdr-validation",
            retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
        )
    )
    with importer.session_factory() as session:
        hdr_asset = session.get(MediaAsset, hdr_import.asset.id)
        hdr_ref = hdr_asset.authorization_reference
    hdr_clip = ClipSpecification(
        clip_id="hdr",
        asset_id=hdr_import.asset.id,
        video_stream_index=0,
        audio_stream_index=None,
        source_range=SourceTimeRange(start_us=0, end_us=500_000),
        ordinal=0,
    )
    hdr_plan = EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope=settings.resolved_media_scope_code,
        clips=[hdr_clip],
        output=OutputProfile(name="LANDSCAPE_720", width=1280, height=720, threads=2),
        total_duration_us=hdr_clip.duration_us,
        source_authorization_refs=[hdr_ref],
    )
    assert_codes(hdr_plan, "HDR_INPUT_UNSUPPORTED")


def test_render_timeout_and_database_failure_compensation(media_integration, monkeypatch):
    from uuid import uuid4

    from sqlalchemy.exc import OperationalError

    from coframe_backend.media.renders import RenderService
    from coframe_backend.media.runner import ToolExecution
    from coframe_contracts.edit import (
        ClipSpecification,
        EditPlan,
        OutputProfile,
        SourceTimeRange,
    )

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "render-failures",
            "media_scope_code": "test-render-failures",
            "render_test_api_enabled": True,
        }
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    batch = importer.import_manifest(
        media_integration["manifest"], media_integration["source_root"]
    )
    media_id = next(item.media_id for item in batch.results if item.asset_id == "cfr_720")
    assert media_id
    with importer.session_factory() as session:
        ref = session.get(MediaAsset, media_id).authorization_reference
    service = RenderService(settings, engine)

    def make_plan() -> EditPlan:
        clip = ClipSpecification(
            clip_id="failure",
            asset_id=media_id,
            video_stream_index=0,
            audio_stream_index=1,
            source_range=SourceTimeRange(start_us=0, end_us=300_000),
            ordinal=0,
        )
        return EditPlan(
            plan_id=uuid4(),
            plan_version=1,
            media_scope=settings.resolved_media_scope_code,
            clips=[clip],
            output=OutputProfile(name="LANDSCAPE_720", width=1280, height=720, threads=2),
            total_duration_us=clip.duration_us,
            source_authorization_refs=[ref],
        )

    original_row_result = RenderService._row_result
    monkeypatch.setattr(
        RenderService,
        "_row_result",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OperationalError("synthetic publication failure", None, RuntimeError())
        ),
    )
    with pytest.raises(MediaError, match="database publication failed"):
        service.create(make_plan())
    assert service.consistency()["orphans"]

    monkeypatch.setattr(RenderService, "_row_result", original_row_result)
    monkeypatch.setattr(
        service.runner,
        "render_edit",
        lambda *_args, **_kwargs: ToolExecution(
            "render_edit", None, 1, "", "synthetic timeout", True, False, False
        ),
    )
    with pytest.raises(MediaError, match="could not render"):
        service.create(make_plan())


def test_nonzero_source_start_time_render(media_integration):
    from uuid import uuid4

    from backend.tests.media_test_utils import _run_ffmpeg

    from coframe_backend.media.renders import RenderService
    from coframe_contracts.edit import (
        ClipSpecification,
        EditPlan,
        OutputProfile,
        SourceTimeRange,
    )

    settings = media_integration["settings"].model_copy(
        update={
            "media_test_root": media_integration["temporary_root"] / "render-nonzero",
            "media_scope_code": "test-render-nonzero",
            "render_test_api_enabled": True,
        }
    )
    source = media_integration["temporary_root"] / "nonzero-start.mp4"
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x240:r=30:d=2",
        "-vf",
        "setpts=PTS+2/TB",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-bf",
        "2",
        "-pix_fmt",
        "yuv420p",
        str(source),
    )
    engine = media_integration["engine"]
    importer = MediaImportService(settings, engine)
    imported = importer.import_one(
        MediaImportRequest(
            source_path=source,
            sample_class="SYNTHETIC",
            device_id="SYNTHETIC",
            original_status="KNOWN_DERIVED",
            internal_use_authorized=True,
            photographer_authorization="NOT_APPLICABLE",
            participant_consent="NOT_APPLICABLE",
            derived_from="pytest-nonzero-generator",
            authorization_reference="pytest-nonzero",
            retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
        )
    )
    with importer.session_factory() as session:
        asset = session.get(MediaAsset, imported.asset.id)
        assert asset is not None
        ref = asset.authorization_reference
    clip = ClipSpecification(
        clip_id="nonzero",
        asset_id=imported.asset.id,
        video_stream_index=0,
        audio_stream_index=None,
        source_range=SourceTimeRange(start_us=200_000, end_us=700_000),
        ordinal=0,
    )
    plan = EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope=settings.resolved_media_scope_code,
        clips=[clip],
        output=OutputProfile(name="LANDSCAPE_720", width=1280, height=720, threads=2),
        total_duration_us=clip.duration_us,
        source_authorization_refs=[ref],
    )
    result = RenderService(settings, engine).create(plan)
    assert result["status"] == "SUCCEEDED"
    assert result["mappings"][0]["selection"]["first_source_pts"] > 0
    assert result["validation"]["output_frame_count"] == 15
