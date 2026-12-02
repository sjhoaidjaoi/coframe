from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from alembic import command
from alembic.config import Config
from backend.tests.media_test_utils import generate_media_fixtures
from fastapi.testclient import TestClient
from sqlalchemy import func, select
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
            engine.dispose()

    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    get_settings.cache_clear()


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
