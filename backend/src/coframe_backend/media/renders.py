"""Synchronous edit-plan validation, rendering, storage, and traceability."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from uuid6 import uuid7

from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    EditPlanRecord,
    MediaScope,
    RenderClipMapping,
    RenderRun,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.control import complete, fence, operation, temporary_path
from coframe_backend.media.edit_engine import RENDER_ENGINE_VERSION, render_and_validate
from coframe_backend.media.edit_validator import (
    EditPlanValidator,
    ValidatedEditPlan,
)
from coframe_backend.media.errors import MediaError
from coframe_backend.media.reference import build_clip_mappings
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.service import MediaImportService
from coframe_backend.media.storage import MediaStorage, sha256_file
from coframe_backend.media.timeline import plan_clips, timing_summary
from coframe_contracts.edit import (
    ClipRenderMapping,
    EditPlan,
    RenderListResponse,
    RenderResult,
)


class RenderService:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        *,
        runner: MediaToolRunner | None = None,
        storage: MediaStorage | None = None,
    ):
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(engine)
        self.storage = storage or MediaStorage(settings)
        self.runner = runner or MediaToolRunner(settings)
        self.validator = EditPlanValidator(
            settings,
            engine,
            runner=self.runner,
            storage=self.storage,
        )
        self.sources = MediaSourceResolver(settings, self.storage)

    def load_plan(self, path: Path) -> EditPlan:
        try:
            resolved = path.resolve(strict=True)
        except OSError as exc:
            raise MediaError(
                code="EDIT_PLAN_UNREADABLE", message="Edit plan cannot be read"
            ) from exc
        if not resolved.is_file() or resolved.stat().st_size > self.settings.media_max_plan_bytes:
            raise MediaError(
                code="EDIT_PLAN_SIZE_INVALID",
                message="Edit plan is not a bounded local JSON file",
            )
        try:
            return EditPlan.model_validate_json(resolved.read_bytes())
        except (OSError, ValueError) as exc:
            raise MediaError(
                code="EDIT_PLAN_INVALID",
                message="Edit plan JSON does not satisfy the versioned contract",
            ) from exc

    def _scope_id(self, session: Session) -> UUID:
        scope = session.scalar(
            select(MediaScope).where(
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        if scope is None:
            raise MediaError(
                code="MEDIA_SCOPE_NOT_FOUND",
                message="Configured media scope does not exist",
                status_code=404,
            )
        return scope.id

    def validate(self, plan: EditPlan) -> dict[str, Any]:
        result = self.validator.validate(plan)
        return result.validation.model_dump(mode="json")

    def create(self, plan: EditPlan) -> dict[str, Any]:
        operation_started = time.perf_counter()
        importer = MediaImportService(
            self.settings, self.engine, storage=self.storage, runner=self.runner
        )
        temp = temporary_path(self.storage.temp_root, f"{uuid4().hex}.part")
        control = operation.get()
        render_id: UUID | None = None
        with importer.storage_lock():
            try:
                with self.sessions.begin() as session:
                    transaction_started = time.perf_counter()
                    validated = self.validator.validate(plan, session=session, lock=True)
                    initial_validation_ms = round(
                        (time.perf_counter() - transaction_started) * 1000
                    )
                    scope_id = self._scope_id(session)
                    plan_record = self._ensure_plan(session, scope_id, validated)
                    cache_key = self._cache_key(validated)
                    existing = session.scalar(
                        select(RenderRun).where(
                            RenderRun.scope_id == scope_id,
                            RenderRun.cache_key == bytes.fromhex(cache_key),
                        )
                    )
                    if existing is not None:
                        result = self._row_result(session, existing)
                        if result.status == "SUCCEEDED":
                            self._verify_export(existing)
                            fence(session, publishing=False)
                            complete(session, existing.id)
                            body = result.model_dump(mode="json")
                            body["timings"] = body["timings"] | {
                                "cache_hit_ms": round(
                                    (time.perf_counter() - operation_started) * 1000
                                )
                            }
                            return body | {"cache_hit": True}
                        if existing.status == "FAILED":
                            existing.cache_key = self._failed_attempt_key(existing)
                            session.flush()
                        elif existing.status == "RUNNING" and control is not None:
                            existing.status = "FAILED"
                            existing.error_code = "WORKER_INTERRUPTED"
                            existing.error_summary = "Previous execution stopped before publication"
                            existing.completed_at = utc_now_naive()
                            existing.cache_key = self._failed_attempt_key(existing)
                            session.flush()
                    planned = plan_clips(
                        validated.plan,
                        {asset_id: item[3] for asset_id, item in validated.sources.items()},
                    )
                    mappings = build_clip_mappings(planned, validated)
                    render_id = uuid7() if control is None else control.artifact_id()
                    row = RenderRun(
                        id=render_id,
                        scope_id=scope_id,
                        plan_record_id=plan_record.id,
                        status="RUNNING",
                        output_profile=plan.output.model_dump(mode="json"),
                        plan_hash=bytes.fromhex(validated.plan_hash),
                        cache_key=bytes.fromhex(cache_key),
                        color_status=self._color_status(validated),
                        color_assumption=(
                            "UNKNOWN colour input is not relabelled as BT.709; "
                            "explicit SDR is preserved where the merge permits it"
                        ),
                        mappings_json=[item.model_dump(mode="json") for item in mappings],
                        timings_json={},
                        started_at=utc_now_naive(),
                    )
                    session.add(row)
                    session.flush()
                    for mapping in mappings:
                        session.add(
                            RenderClipMapping(
                                render_id=render_id,
                                ordinal=mapping.ordinal,
                                clip_id=mapping.clip_id,
                                original_asset_id=mapping.original_asset_id,
                                original_sha256=bytes.fromhex(mapping.original_sha256),
                                requested_start_us=mapping.selection.requested_start_us,
                                requested_end_us=mapping.selection.requested_end_us,
                                actual_start_us=mapping.selection.actual_start_us,
                                actual_end_us=mapping.selection.actual_end_us,
                                planned_output_start_us=mapping.planned_output_start_us,
                                planned_output_end_us=mapping.planned_output_end_us,
                                output_start_frame=mapping.output_start_frame,
                                output_end_frame=mapping.output_end_frame,
                                audio_mode=mapping.audio_mode,
                                mapping_json=mapping.model_dump(mode="json"),
                            )
                        )

                prepare_started = time.perf_counter()
                source_hashes = {
                    str(asset.id): asset.sha256.hex()
                    for asset, *_rest in validated.sources.values()
                }
                limit = min(
                    self.settings.media_max_file_bytes,
                    self.settings.media_quota_gib * 1024**3 - self.storage.used_bytes(),
                    shutil.disk_usage(self.storage.root).free
                    - self.settings.media_min_free_gib * 1024**3,
                )
                if limit <= 0:
                    raise MediaError(
                        code="MEDIA_QUOTA_EXCEEDED",
                        message="No storage capacity remains for rendering",
                        status_code=507,
                    )
                prepare_ms = round((time.perf_counter() - prepare_started) * 1000)
                validation_started = time.perf_counter()
                validation, render_ms = render_and_validate(
                    self.runner,
                    validated,
                    planned,
                    validated.sources,
                    temp,
                    limit,
                )
                render_validation_ms = round((time.perf_counter() - validation_started) * 1000)
                assert render_id is not None
                for source_asset_id, expected_hash in source_hashes.items():
                    source = validated.sources[source_asset_id]
                    if sha256_file(source[1]) != expected_hash:
                        raise MediaError(
                            code="SOURCE_CHANGED_DURING_RENDER",
                            message="A source file changed while rendering",
                        )
                authorization_started = time.perf_counter()
                with self.sessions.begin() as session:
                    self.validator.validate(plan, session=session, lock=True)
                    asset_ids = [item.original_asset_id for item in mappings]
                    for mapping_asset_id in dict.fromkeys(asset_ids):
                        self.sources.resolve(session, mapping_asset_id)
                authorization_ms = round((time.perf_counter() - authorization_started) * 1000)

                digest = validation.sha256
                size_bytes = temp.stat().st_size
                timings = timing_summary(
                    planned,
                    plan.output.fps_numerator,
                    plan.output.fps_denominator,
                )
                timings |= {
                    "initial_validation_ms": initial_validation_ms,
                    "file_prepare_ms": prepare_ms,
                    "ffmpeg_render_ms": render_ms,
                    "render_validation_ms": max(0, render_validation_ms - render_ms),
                    "authorization_recheck_ms": authorization_ms,
                    "publish_ms": 0,
                    "database_ms": 0,
                }
                database_started = time.perf_counter()
                try:
                    with self.sessions.begin() as session:
                        render_row = session.get(RenderRun, render_id, with_for_update=True)
                        if render_row is None:
                            raise MediaError(
                                code="RENDER_RECORD_MISSING",
                                message="Render record disappeared before completion",
                                status_code=500,
                            )
                        fence(session)
                        publish_started = time.perf_counter()
                        final = self.storage.publish_export(temp, render_id, digest, size_bytes)
                        key = final.relative_to(self.storage.root).as_posix()
                        timings["publish_ms"] = round(
                            (time.perf_counter() - publish_started) * 1000
                        )
                        render_row.status = "SUCCEEDED"
                        render_row.output_sha256 = bytes.fromhex(digest)
                        render_row.output_size_bytes = size_bytes
                        render_row.output_object_key = key
                        render_row.validation_json = validation.model_dump(mode="json")
                        render_row.error_code = None
                        render_row.error_summary = None
                        render_row.completed_at = utc_now_naive()
                        render_row.row_version += 1
                        timings["database_ms"] = round(
                            (time.perf_counter() - database_started) * 1000
                        )
                        timings["total_ms"] = round(
                            (time.perf_counter() - operation_started) * 1000
                        )
                        render_row.timings_json = dict(timings)
                        session.flush()
                        complete(session, render_id)
                        return self._row_result(session, render_row).model_dump(mode="json") | {
                            "cache_hit": False
                        }
                except SQLAlchemyError as exc:
                    raise MediaError(
                        code="RENDER_DATABASE_COMMIT_FAILED",
                        message="Verified export was written but database publication failed",
                        status_code=503,
                    ) from exc
            except MediaError as exc:
                self.storage.cleanup_temp(temp)
                if render_id is not None:
                    self._mark_failed(render_id, exc)
                raise
            except SQLAlchemyError as exc:
                self.storage.cleanup_temp(temp)
                raise MediaError(
                    code="RENDER_DATABASE_FAILED",
                    message="Render persistence failed",
                    status_code=503,
                ) from exc
            finally:
                self.storage.cleanup_temp(temp)

    def _ensure_plan(
        self,
        session: Session,
        scope_id: UUID,
        validated: ValidatedEditPlan,
    ) -> EditPlanRecord:
        existing = session.scalar(
            select(EditPlanRecord).where(
                EditPlanRecord.scope_id == scope_id,
                EditPlanRecord.plan_id == validated.plan.plan_id,
                EditPlanRecord.plan_version == validated.plan.plan_version,
            )
        )
        if existing is not None:
            if existing.plan_hash.hex() != validated.plan_hash:
                raise MediaError(
                    code="PLAN_VERSION_CONFLICT",
                    message="The plan ID/version already exists with different content",
                    status_code=409,
                )
            return existing
        document = validated.plan.model_dump(mode="json")
        encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
        record = EditPlanRecord(
            id=uuid7(),
            scope_id=scope_id,
            plan_id=validated.plan.plan_id,
            plan_version=validated.plan.plan_version,
            schema_version=validated.plan.schema_version,
            plan_hash=bytes.fromhex(validated.plan_hash),
            document_hash=hashlib.sha256(encoded).digest(),
            total_duration_us=validated.plan.total_duration_us,
            output_profile=validated.plan.output.model_dump(mode="json"),
            plan_json=document,
            source_authorization_refs=validated.plan.source_authorization_refs,
        )
        session.add(record)
        session.flush()
        return record

    def _cache_key(self, validated: ValidatedEditPlan) -> str:
        source_hashes = [
            [str(clip.asset_id), validated.sources[str(clip.asset_id)][0].sha256.hex()]
            for clip in validated.plan.clips
        ]
        identity = {
            "plan_hash": validated.plan_hash,
            "ordered_sources": source_hashes,
            "output": validated.plan.output.model_dump(mode="json"),
            "engine": RENDER_ENGINE_VERSION,
            "toolchain": self.runner.toolchain_version,
            "authorization": sorted(validated.plan.source_authorization_refs),
            "audio_policy": validated.plan.audio_policy,
        }
        return hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    @staticmethod
    def _color_status(validated: ValidatedEditPlan) -> str:
        statuses = {timeline.probe.hdr_status for *_prefix, timeline in validated.sources.values()}
        return "SDR" if statuses == {"SDR"} else "UNKNOWN"

    def _verify_export(self, row: RenderRun) -> Path:
        if (
            row.output_sha256 is None
            or row.output_size_bytes is None
            or row.output_object_key is None
        ):
            raise MediaError(code="EXPORT_NOT_READY", message="Export artifact is incomplete")
        expected = f"exports/{row.id.hex}/{row.output_sha256.hex()}.mp4"
        if row.output_object_key != expected:
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Unsafe export object key")
        path = self.storage.resolve_export_path(row.id, row.output_sha256.hex())
        if not self.storage.verify(path, row.output_sha256.hex(), row.output_size_bytes):
            raise MediaError(
                code="EXPORT_INTEGRITY_FAILED", message="Export integrity check failed"
            )
        return path

    def _row_result(self, session: Session, row: RenderRun) -> RenderResult:
        plan = session.get(EditPlanRecord, row.plan_record_id)
        if plan is None:
            raise MediaError(
                code="EDIT_PLAN_MISSING",
                message="Render plan snapshot is missing",
                status_code=500,
            )
        mappings = [ClipRenderMapping.model_validate(item) for item in row.mappings_json]
        artifact = None
        validation = None
        if row.status == "SUCCEEDED" and row.output_sha256 is not None:
            artifact = {
                "sha256": row.output_sha256.hex(),
                "size_bytes": row.output_size_bytes,
                "container": "mp4",
                "video_codec": "h264",
                "audio_codec": (
                    "aac"
                    if isinstance(row.validation_json, dict)
                    and row.validation_json.get("audio_codec") == "aac"
                    else None
                ),
            }
            if row.validation_json is not None:
                validation = row.validation_json
        return RenderResult.model_validate(
            {
                "id": row.id,
                "plan_id": plan.plan_id,
                "plan_version": plan.plan_version,
                "media_scope": self.settings.resolved_media_scope_code,
                "status": row.status,
                "profile": row.output_profile,
                "plan_hash": row.plan_hash.hex(),
                "cache_key": row.cache_key.hex(),
                "color_status": row.color_status,
                "color_assumption": row.color_assumption,
                "artifact": artifact,
                "validation": validation,
                "mappings": [item.model_dump(mode="json") for item in mappings],
                "timings": {
                    key: int(value)
                    for key, value in (
                        row.timings_json.items() if isinstance(row.timings_json, dict) else []
                    )
                    if isinstance(value, (int, float))
                },
                "error_code": row.error_code,
                "created_at": row.created_at,
                "completed_at": row.completed_at,
            }
        )

    def _mark_failed(self, render_id: UUID, error: MediaError) -> None:
        try:
            with self.sessions.begin() as session:
                row = session.get(RenderRun, render_id, with_for_update=True)
                if row is not None and row.status == "RUNNING":
                    row.status = "FAILED"
                    row.cache_key = self._failed_attempt_key(row)
                    row.error_code = error.code
                    row.error_summary = error.message[:1000]
                    row.completed_at = utc_now_naive()
                    row.row_version += 1
        except SQLAlchemyError:
            pass

    @staticmethod
    def _failed_attempt_key(row: RenderRun) -> bytes:
        return hashlib.sha256(f"{row.cache_key.hex()}:failed:{row.id}".encode()).digest()

    def _authorized_plan(
        self, session: Session, render_id: UUID
    ) -> tuple[RenderRun, EditPlanRecord]:
        row = session.get(RenderRun, render_id)
        if row is None:
            raise MediaError(code="RENDER_NOT_FOUND", message="Render not found", status_code=404)
        scope_id = self._scope_id(session)
        if row.scope_id != scope_id:
            raise MediaError(code="RENDER_NOT_FOUND", message="Render not found", status_code=404)
        plan_record = session.get(EditPlanRecord, row.plan_record_id)
        if plan_record is None:
            raise MediaError(code="EDIT_PLAN_MISSING", message="Edit plan is missing")
        plan = EditPlan.model_validate(plan_record.plan_json)
        for clip in plan.clips:
            self.sources.resolve(session, clip.asset_id)
        return row, plan_record

    def get(self, render_id: UUID) -> dict[str, Any]:
        with self.sessions() as session:
            row, _ = self._authorized_plan(session, render_id)
            if row.status == "SUCCEEDED":
                self._verify_export(row)
            return self._row_result(session, row).model_dump(mode="json")

    def mapping(self, render_id: UUID) -> list[dict[str, Any]]:
        result = self.get(render_id)
        return cast(list[dict[str, Any]], result["mappings"])

    def content(self, render_id: UUID) -> tuple[dict[str, Any], Path]:
        with self.sessions() as session:
            row, _ = self._authorized_plan(session, render_id)
            if row.status != "SUCCEEDED":
                raise MediaError(code="EXPORT_NOT_READY", message="Export is not available")
            result = self._row_result(session, row)
            return result.model_dump(mode="json"), self._verify_export(row)

    def list(self, limit: int, offset: int) -> RenderListResponse:
        with self.sessions() as session:
            scope_id = self._scope_id(session)
            total = session.scalar(
                select(func.count()).select_from(RenderRun).where(RenderRun.scope_id == scope_id)
            )
            rows = session.scalars(
                select(RenderRun)
                .where(RenderRun.scope_id == scope_id)
                .order_by(RenderRun.created_at.desc(), RenderRun.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
            items = [self._row_result(session, row) for row in rows]
            return RenderListResponse(
                items=items,
                limit=limit,
                offset=offset,
                total=int(total or 0),
            )

    def consistency(self) -> dict[str, Any]:
        with self.sessions() as session:
            scope_id = self._scope_id(session)
            rows = session.scalars(select(RenderRun).where(RenderRun.scope_id == scope_id)).all()
            missing: list[str] = []
            invalid: list[str] = []
            unauthorized: list[str] = []
            known: set[str] = set()
            for row in rows:
                if row.status != "SUCCEEDED":
                    continue
                try:
                    plan_record = session.get(EditPlanRecord, row.plan_record_id)
                    if plan_record is None:
                        missing.append(str(row.id))
                        continue
                    plan = EditPlan.model_validate(plan_record.plan_json)
                    for asset_id in dict.fromkeys(item.asset_id for item in plan.clips):
                        self.sources.resolve(session, asset_id)
                    path = self._verify_export(row)
                    known.add(path.relative_to(self.storage.root).as_posix())
                except MediaError as exc:
                    if exc.code in {
                        "AUTHORIZATION_EXPIRED",
                        "RENDER_AUTHORIZATION_REQUIRED",
                        "SOURCE_NOT_READY",
                    }:
                        unauthorized.append(str(row.id))
                    elif exc.code in {"EXPORT_NOT_READY", "EDIT_PLAN_MISSING"}:
                        missing.append(str(row.id))
                    else:
                        invalid.append(str(row.id))
            files = {
                path.relative_to(self.storage.root).as_posix()
                for path in self.storage.exports_root.rglob("*")
                if path.is_file() and not path.is_symlink()
            }
            orphans = sorted(files - known)
            return {
                "schema_version": RENDER_ENGINE_VERSION,
                "scope": self.settings.resolved_media_scope_code,
                "render_count": len(rows),
                "missing": missing,
                "invalid": invalid,
                "unauthorized": unauthorized,
                "orphans": orphans,
                "consistent": not missing and not invalid and not unauthorized and not orphans,
            }
