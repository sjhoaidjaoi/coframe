"""Media import orchestration with authorization, filesystem, and MySQL consistency."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine, create_engine, pool, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from coframe_backend.config import Settings
from coframe_backend.db.models import MediaImportRun
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.control import (
    checkpoint,
    complete,
    fence,
    operation,
    stage,
    storage_owner_check,
)
from coframe_backend.media.errors import MediaError
from coframe_backend.media.manifest import (
    MediaManifestEntry,
    import_eligibility,
    load_manifest,
    resolve_manifest_path,
)
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.repository import MediaRepository
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.storage import MediaStorage, StoredMedia
from coframe_backend.media.validation import MediaValidation
from coframe_contracts.media import MediaAssetSummary
from coframe_contracts.task import TaskStage


@dataclass(frozen=True, slots=True)
class MediaImportRequest:
    source_path: Path
    sample_class: str
    device_id: str | None
    original_status: str
    internal_use_authorized: bool
    photographer_authorization: str
    participant_consent: str
    derived_from: str | None
    authorization_reference: str
    retention_policy: str
    expected_sha256: str | None = None


@dataclass(frozen=True, slots=True)
class MediaImportOutcome:
    import_run_id: UUID
    asset: MediaAssetSummary
    deduplicated: bool
    timings_ms: dict[str, int]


@dataclass(frozen=True, slots=True)
class ManifestItemResult:
    asset_id: str
    status: str
    reason: str | None
    media_id: UUID | None
    import_run_id: UUID | None
    deduplicated: bool


@dataclass(slots=True)
class MediaBatchResult:
    dataset_id: str
    results: list[ManifestItemResult] = field(default_factory=list)


class MediaImportService:
    """Import authorized local media through one shared service path."""

    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        *,
        runner: MediaToolRunner | None = None,
        storage: MediaStorage | None = None,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.runner = runner or MediaToolRunner(settings)
        self.storage = storage or MediaStorage(settings)
        self.probe = MediaProbe(self.runner, settings)
        self.validation = MediaValidation(self.runner)
        self.session_factory = create_session_factory(engine)

    @contextmanager
    def storage_lock(self, *, wait_seconds: int = 10) -> Iterator[Callable[[], None]]:
        storage_domain = str(self.storage.root.resolve()).casefold()
        lock_name = f"coframe:media:{hashlib.sha256(storage_domain.encode()).hexdigest()[:40]}"
        timeout = self.settings.db_connect_timeout
        lock_engine = create_engine(
            self.settings.database_url,
            poolclass=pool.NullPool,
            connect_args={
                "connect_timeout": timeout,
                "read_timeout": timeout,
                "write_timeout": timeout,
            },
        )
        try:
            with lock_engine.connect() as connection:
                controlled = operation.get() is not None
                while True:
                    checkpoint()
                    acquired = connection.execute(
                        text("SELECT GET_LOCK(:lock_name, :wait)"),
                        {"lock_name": lock_name, "wait": 1 if controlled else wait_seconds},
                    ).scalar_one()
                    if acquired != 0 or not controlled:
                        break
                if acquired != 1:
                    raise MediaError(
                        code="MEDIA_IMPORT_BUSY",
                        message="Media import lock could not be acquired",
                        status_code=503,
                    )

                def verify_owner() -> None:
                    if (
                        connection.invalidated
                        or connection.scalar(
                            text("SELECT IS_USED_LOCK(:lock_name) = CONNECTION_ID()"),
                            {"lock_name": lock_name},
                        )
                        != 1
                    ):
                        raise MediaError(
                            code="STORAGE_LOCK_LOST", message="Media storage lock was lost"
                        )

                token = storage_owner_check.set(verify_owner)
                try:
                    yield verify_owner
                finally:
                    storage_owner_check.reset(token)
                    if not connection.invalidated:
                        connection.execute(
                            text("SELECT RELEASE_LOCK(:lock_name)"),
                            {"lock_name": lock_name},
                        )
        finally:
            lock_engine.dispose()

    def _ensure_scope(self) -> tuple[UUID, str]:
        try:
            with self.session_factory.begin() as session:
                repository = MediaRepository(session, self.storage)
                scope = repository.ensure_scope(
                    self.settings.resolved_media_scope_code,
                    self.settings.app_env,
                )
                return scope.id, scope.code
        except IntegrityError:
            with self.session_factory() as session:
                repository = MediaRepository(session, self.storage)
                existing_scope = repository.get_scope(self.settings.resolved_media_scope_code)
                if existing_scope is None:
                    raise
                return existing_scope.id, existing_scope.code

    def _create_run(
        self,
        scope_id: UUID,
        request: MediaImportRequest,
        size_bytes: int | None,
        *,
        run_id: UUID | None = None,
    ) -> UUID:
        with self.session_factory.begin() as session:
            repository = MediaRepository(session, self.storage)
            run = repository.create_import_run(
                scope_id=scope_id,
                sample_class=request.sample_class,
                source_display_name=request.source_path.name[:255],
                source_size_bytes=size_bytes,
                authorization_reference=request.authorization_reference,
                retention_policy=request.retention_policy,
                run_id=run_id,
            )
            return run.id

    def _update_run(
        self,
        run_id: UUID,
        *,
        status: str,
        validation_status: str | None = None,
        asset_id: UUID | None = None,
        sha256: str | None = None,
        source_size_bytes: int | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
        timings: dict[str, int] | None = None,
        transaction: Session | None = None,
    ) -> None:
        with (
            self.session_factory.begin()
            if transaction is None
            else nullcontext(transaction) as session
        ):
            run = session.get(
                MediaImportRun,
                run_id,
            )
            if run is None:
                raise MediaError(
                    code="MEDIA_IMPORT_RUN_MISSING",
                    message="Media import run record is missing",
                    status_code=500,
                )
            repository = MediaRepository(session, self.storage)
            repository.update_import_run(
                run,
                status=status,
                validation_status=validation_status,
                asset_id=asset_id,
                sha256=bytes.fromhex(sha256) if sha256 else None,
                source_size_bytes=source_size_bytes,
                error_code=error_code,
                error_summary=error_summary,
                timings=dict(timings or {}),
            )

    def _record_exclusion(
        self,
        scope_id: UUID,
        entry: MediaManifestEntry,
        reason: str,
        authorization_reference: str,
    ) -> UUID:
        request = MediaImportRequest(
            source_path=Path(entry.path),
            sample_class=entry.sample_class,
            device_id=entry.device_id,
            original_status=entry.original_status,
            internal_use_authorized=entry.authorization.internal_use_authorized,
            photographer_authorization=entry.authorization.photographer_authorization,
            participant_consent=entry.authorization.participant_consent,
            derived_from=entry.derived_from,
            authorization_reference=authorization_reference,
            retention_policy=entry.authorization.retention_policy,
        )
        run_id = self._create_run(scope_id, request, None)
        self._update_run(
            run_id,
            status="EXCLUDED",
            error_code=reason,
            error_summary="Asset excluded before reading file content",
        )
        return run_id

    def import_one(self, request: MediaImportRequest) -> MediaImportOutcome:
        eligibility_reason = self._authorization_failure(request)
        if eligibility_reason is not None:
            raise MediaError(
                code=eligibility_reason,
                message="Media import authorization is incomplete",
                status_code=403,
            )

        scope_id, _scope_code = self._ensure_scope()
        control = operation.get()
        run_id = self._create_run(
            scope_id,
            request,
            None,
            run_id=None if control is None else control.artifact_id("import"),
        )
        started = time.perf_counter()
        timings: dict[str, int] = {}
        staged = None
        stored: StoredMedia | None = None
        try:
            with self.storage_lock():
                validated_source = self.storage.validate_source(request.source_path)
                source_size = validated_source.stat().st_size
                self._update_run(
                    run_id,
                    status="STARTED",
                    source_size_bytes=source_size,
                    timings=timings,
                )
                stage_started = time.perf_counter()
                staged = self.storage.stage(validated_source)
                if request.expected_sha256 is not None and staged.sha256 != request.expected_sha256:
                    raise MediaError(
                        code="TASK_SOURCE_CHANGED", message="Import source digest changed"
                    )
                timings["copy_and_hash_ms"] = round((time.perf_counter() - stage_started) * 1000)
                self._update_run(
                    run_id,
                    status="STAGED",
                    sha256=staged.sha256,
                    timings=timings,
                )

                sha_bytes = bytes.fromhex(staged.sha256)
                with self.session_factory() as session:
                    repository = MediaRepository(session, self.storage)
                    existing = repository.get_asset_by_sha(scope_id, sha_bytes)
                    if existing is not None:
                        existing_object = repository.get_storage_object(existing.storage_object_id)
                        if existing_object is None:
                            raise MediaError(
                                code="MEDIA_STORAGE_INCONSISTENT",
                                message="Existing media asset has no storage object",
                            )
                        existing_path = self.storage.resolve_object_path(existing_object.object_key)
                        if not self.storage.verify(
                            existing_path,
                            staged.sha256,
                            staged.size_bytes,
                        ):
                            raise MediaError(
                                code="MEDIA_STORAGE_INCONSISTENT",
                                message="Existing media object does not match its database record",
                            )
                        summary = repository.to_summary(existing)
                        existing_validation_status = existing.validation_status
                        existing_asset_id = existing.id
                    else:
                        summary = None
                        existing_validation_status = None
                        existing_asset_id = None

                if summary is not None and existing_asset_id is not None:
                    if control is not None and (
                        existing_validation_status != "FULLY_VALIDATED"
                        or (
                            existing is not None
                            and existing.authorization_reference != request.authorization_reference
                        )
                    ):
                        raise MediaError(
                            code="TASK_DUPLICATE_AUTHORIZATION_INVALID",
                            message="Duplicate original authorization does not match",
                            status_code=403,
                        )
                    timings["total_ms"] = round((time.perf_counter() - started) * 1000)
                    self.storage.cleanup_temp(staged.temp_path)
                    with self.session_factory.begin() as session:
                        fence(session, publishing=False)
                        self._update_run(
                            run_id,
                            status="DUPLICATE",
                            validation_status=existing_validation_status,
                            asset_id=existing_asset_id,
                            sha256=staged.sha256,
                            timings=timings,
                            transaction=session,
                        )
                        complete(session, existing_asset_id)
                    return MediaImportOutcome(
                        import_run_id=run_id,
                        asset=summary,
                        deduplicated=True,
                        timings_ms=timings,
                    )

                probe_started = time.perf_counter()
                probe = self.probe.probe(
                    staged.temp_path,
                    sha256=staged.sha256,
                    size_bytes=staged.size_bytes,
                )
                timings["probe_ms"] = round((time.perf_counter() - probe_started) * 1000)
                self._update_run(
                    run_id,
                    status="PROBED",
                    validation_status="STRUCTURE_VALID",
                    sha256=staged.sha256,
                    timings=timings,
                )

                validation_started = time.perf_counter()
                stage(TaskStage.OUTPUT_VALIDATION)
                validation = self.validation.validate(staged.temp_path, probe)
                timings["decode_validation_ms"] = round(
                    (time.perf_counter() - validation_started) * 1000
                )
                if validation.status != "FULLY_VALIDATED":
                    raise MediaError(
                        code="MEDIA_VALIDATION_FAILED",
                        message="Media streams did not pass full decode validation",
                    )
                self._update_run(
                    run_id,
                    status="VALIDATED",
                    validation_status=validation.status,
                    sha256=staged.sha256,
                    timings=timings,
                )

                extension = probe.file.container_format.lower()
                content_type = (
                    "video/mp4" if probe.file.container_format == "MP4" else "video/quicktime"
                )

                database_started = time.perf_counter()
                try:
                    with self.session_factory.begin() as session:
                        fence(session)
                        stored = self.storage.commit(staged, extension)
                        stored.path.chmod(stored.path.stat().st_mode & ~0o222)
                        repository = MediaRepository(session, self.storage)
                        storage_object = repository.get_object_by_sha(
                            scope_id, bytes.fromhex(stored.sha256)
                        )
                        if storage_object is None:
                            storage_object = repository.create_storage_object(
                                scope_id=scope_id,
                                object_key=stored.object_key,
                                content_type=content_type,
                                size_bytes=stored.size_bytes,
                                sha256=bytes.fromhex(stored.sha256),
                                committed_at=datetime.now(UTC).replace(tzinfo=None),
                            )
                        asset = repository.create_asset(
                            scope_id=scope_id,
                            storage_object=storage_object,
                            source_class=request.sample_class,
                            sha256=bytes.fromhex(stored.sha256),
                            size_bytes=stored.size_bytes,
                            container_format=probe.file.container_format,
                            original_filename=request.source_path.name[:255],
                            authorization_reference=request.authorization_reference,
                            retention_policy=request.retention_policy,
                            probe=probe,
                            validation=validation,
                        )
                        summary = repository.to_summary(asset)
                        asset_id = asset.id
                        timings["database_ms"] = round(
                            (time.perf_counter() - database_started) * 1000
                        )
                        timings["total_ms"] = round((time.perf_counter() - started) * 1000)
                        self._update_run(
                            run_id,
                            status="COMMITTED",
                            validation_status=validation.status,
                            asset_id=asset_id,
                            sha256=stored.sha256,
                            timings=timings,
                            transaction=session,
                        )
                        complete(session, asset_id)
                except SQLAlchemyError as exc:
                    raise MediaError(
                        code="MEDIA_DATABASE_COMMIT_FAILED",
                        message="Media file was committed but database persistence failed",
                        status_code=503,
                    ) from exc
                return MediaImportOutcome(
                    import_run_id=run_id,
                    asset=summary,
                    deduplicated=False,
                    timings_ms=timings,
                )
        except MediaError as exc:
            if staged is not None:
                self.storage.cleanup_temp(staged.temp_path)
            self._mark_failed(run_id, exc, timings)
            exc.import_run_id = run_id
            raise

    def import_manifest(self, manifest_path: Path, media_root: Path) -> MediaBatchResult:
        manifest, digest = load_manifest(manifest_path)
        scope_id, _scope_code = self._ensure_scope()
        result = MediaBatchResult(dataset_id=manifest.dataset_id)
        for entry in manifest.assets:
            eligible, reason = import_eligibility(entry)
            authorization_reference = self._authorization_reference(
                manifest.dataset_id,
                digest,
                entry,
            )
            if not eligible:
                run_id = self._record_exclusion(
                    scope_id,
                    entry,
                    reason or "AUTHORIZATION_REJECTED",
                    authorization_reference,
                )
                result.results.append(
                    ManifestItemResult(
                        asset_id=entry.id,
                        status="EXCLUDED",
                        reason=reason,
                        media_id=None,
                        import_run_id=run_id,
                        deduplicated=False,
                    )
                )
                continue
            try:
                source_path = resolve_manifest_path(media_root, entry.path)
            except ValueError:
                result.results.append(
                    ManifestItemResult(
                        asset_id=entry.id,
                        status="FAILED",
                        reason="MANIFEST_PATH_INVALID",
                        media_id=None,
                        import_run_id=None,
                        deduplicated=False,
                    )
                )
                continue
            request = MediaImportRequest(
                source_path=source_path,
                sample_class=entry.sample_class,
                device_id=entry.device_id,
                original_status=entry.original_status,
                internal_use_authorized=entry.authorization.internal_use_authorized,
                photographer_authorization=entry.authorization.photographer_authorization,
                participant_consent=entry.authorization.participant_consent,
                derived_from=entry.derived_from,
                authorization_reference=authorization_reference,
                retention_policy=entry.authorization.retention_policy,
            )
            try:
                imported = self.import_one(request)
            except MediaError as exc:
                result.results.append(
                    ManifestItemResult(
                        asset_id=entry.id,
                        status="FAILED",
                        reason=exc.code,
                        media_id=None,
                        import_run_id=exc.import_run_id,
                        deduplicated=False,
                    )
                )
                continue
            result.results.append(
                ManifestItemResult(
                    asset_id=entry.id,
                    status="DUPLICATE" if imported.deduplicated else "IMPORTED",
                    reason=None,
                    media_id=imported.asset.id,
                    import_run_id=imported.import_run_id,
                    deduplicated=imported.deduplicated,
                )
            )
        return result

    def _mark_failed(
        self,
        run_id: UUID,
        error: MediaError,
        timings: dict[str, int],
    ) -> None:
        with suppress(SQLAlchemyError), self.session_factory.begin() as session:
            run = session.get(MediaImportRun, run_id, with_for_update=True)
            if run is not None and run.status not in {"COMMITTED", "DUPLICATE"}:
                self._update_run(
                    run_id,
                    status="FAILED",
                    validation_status="FAILED",
                    error_code=error.code,
                    error_summary=error.message[:1000],
                    timings=timings,
                    transaction=session,
                )

    @staticmethod
    def _authorization_failure(request: MediaImportRequest) -> str | None:
        if not request.internal_use_authorized:
            return "INTERNAL_USE_NOT_AUTHORIZED"
        if not request.authorization_reference or not request.retention_policy:
            return "AUTHORIZATION_REFERENCE_MISSING"
        if request.sample_class == "AUTHORIZED_REAL":
            if request.photographer_authorization != "GRANTED":
                return "PHOTOGRAPHER_AUTHORIZATION_NOT_CONFIRMED"
            if request.participant_consent != "GRANTED":
                return "PARTICIPANT_CONSENT_NOT_CONFIRMED"
        elif request.sample_class == "DERIVED" and not request.derived_from:
            return "DERIVED_SOURCE_UNDECLARED"
        elif request.sample_class == "SYNTHETIC":
            if request.photographer_authorization not in {
                "NOT_APPLICABLE",
                "GRANTED",
            }:
                return "SYNTHETIC_AUTHORIZATION_INVALID"
        elif request.sample_class not in {"AUTHORIZED_REAL", "DERIVED"}:
            return "INVALID_SAMPLE_CLASS"
        return None

    @staticmethod
    def _authorization_reference(
        dataset_id: str,
        manifest_sha256: str,
        entry: MediaManifestEntry,
    ) -> str:
        trace = (
            f"dataset={dataset_id[:32]};manifest={manifest_sha256[:16]};asset={entry.id};evidence="
        )
        available = max(1, 200 - len(trace))
        evidence = entry.authorization.evidence_reference.strip()[:available]
        return f"{trace}{evidence}"
