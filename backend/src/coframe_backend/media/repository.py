"""Persistence operations for media scopes, assets, and metadata."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coframe_backend.db.models import (
    MediaAsset,
    MediaImportRun,
    MediaMetadata,
    MediaScope,
    StorageObject,
)
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage
from coframe_contracts.media import (
    MediaAssetDetail,
    MediaAssetSummary,
    MediaListResponse,
    MediaProbeResult,
    MediaValidationResult,
)


class MediaRepository:
    """Database repository used by both CLI and read-only media API."""

    def __init__(self, session: Session, storage: MediaStorage) -> None:
        self.session = session
        self.storage = storage

    def ensure_scope(self, code: str, environment: str) -> MediaScope:
        scope = self.session.scalar(select(MediaScope).where(MediaScope.code == code))
        if scope is not None:
            if scope.environment != environment:
                raise MediaError(
                    code="MEDIA_SCOPE_ENVIRONMENT_MISMATCH",
                    message="Configured media scope belongs to a different environment",
                )
            return scope
        scope = MediaScope(code=code, environment=environment)
        self.session.add(scope)
        self.session.flush()
        return scope

    def get_scope(self, code: str) -> MediaScope | None:
        return self.session.scalar(select(MediaScope).where(MediaScope.code == code))

    def get_asset_by_sha(self, scope_id: UUID, sha256: bytes) -> MediaAsset | None:
        return self.session.scalar(
            select(MediaAsset).where(
                MediaAsset.scope_id == scope_id,
                MediaAsset.sha256 == sha256,
                MediaAsset.kind == "VIDEO",
            )
        )

    def get_asset(self, scope_id: UUID, asset_id: UUID) -> MediaAsset | None:
        return self.session.scalar(
            select(MediaAsset).where(
                MediaAsset.scope_id == scope_id,
                MediaAsset.id == asset_id,
            )
        )

    def get_storage_object(self, object_id: UUID) -> StorageObject | None:
        return self.session.get(StorageObject, object_id)

    def get_object_by_sha(self, scope_id: UUID, sha256: bytes) -> StorageObject | None:
        return self.session.scalar(
            select(StorageObject).where(
                StorageObject.scope_id == scope_id,
                StorageObject.sha256 == sha256,
                StorageObject.kind == "ORIGINAL",
            )
        )

    def create_storage_object(
        self,
        *,
        scope_id: UUID,
        object_key: str,
        content_type: str,
        size_bytes: int,
        sha256: bytes,
        committed_at: datetime,
    ) -> StorageObject:
        storage_object = StorageObject(
            scope_id=scope_id,
            provider="LOCAL",
            object_key=object_key,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            kind="ORIGINAL",
            state="COMMITTED",
            committed_at=committed_at,
        )
        self.session.add(storage_object)
        self.session.flush()
        return storage_object

    def create_asset(
        self,
        *,
        scope_id: UUID,
        storage_object: StorageObject,
        source_class: str,
        sha256: bytes,
        size_bytes: int,
        container_format: str,
        original_filename: str,
        authorization_reference: str,
        retention_policy: str,
        probe: MediaProbeResult,
        validation: MediaValidationResult,
    ) -> MediaAsset:
        asset = MediaAsset(
            scope_id=scope_id,
            storage_object_id=storage_object.id,
            kind="VIDEO",
            source_class=source_class,
            status="READY",
            validation_status=validation.status,
            sha256=sha256,
            size_bytes=size_bytes,
            container_format=container_format,
            original_filename=original_filename,
            authorization_reference=authorization_reference,
            retention_policy=retention_policy,
            metadata_version=probe.schema_version,
            row_version=0,
        )
        self.session.add(asset)
        self.session.flush()
        video = probe.video_streams[
            next(
                index
                for index, stream in enumerate(probe.video_streams)
                if stream.stream_index == probe.selected_video_stream_index
            )
        ]
        audio = probe.audio_streams[0] if probe.audio_streams else None
        if video.time_base is None:
            raise MediaError(
                code="INVALID_TIME_BASE",
                message="Selected video time base is missing",
            )
        self.session.add(
            MediaMetadata(
                asset_id=asset.id,
                duration_us=probe.file.duration_us,
                video_stream_count=len(probe.video_streams),
                audio_stream_count=len(probe.audio_streams),
                selected_video_stream_index=probe.selected_video_stream_index,
                video_codec=video.codec_name,
                encoded_width=video.coded_width,
                encoded_height=video.coded_height,
                display_width=video.display_width,
                display_height=video.display_height,
                rotation_degrees=video.rotation_degrees,
                average_frame_rate_num=(
                    video.average_frame_rate.numerator
                    if video.average_frame_rate is not None
                    else None
                ),
                average_frame_rate_den=(
                    video.average_frame_rate.denominator
                    if video.average_frame_rate is not None
                    else None
                ),
                nominal_frame_rate_num=(
                    video.nominal_frame_rate.numerator
                    if video.nominal_frame_rate is not None
                    else None
                ),
                nominal_frame_rate_den=(
                    video.nominal_frame_rate.denominator
                    if video.nominal_frame_rate is not None
                    else None
                ),
                time_base_num=video.time_base.numerator,
                time_base_den=video.time_base.denominator,
                start_pts=video.start_pts,
                start_time_us=video.start_time_us,
                pixel_format=video.pixel_format,
                bit_depth=video.bit_depth,
                color_space=video.color_space,
                color_transfer=video.color_transfer,
                color_primaries=video.color_primaries,
                color_range=video.color_range,
                hdr_status=video.hdr_status,
                cadence_status=video.cadence.status,
                audio_codec=audio.codec_name if audio else None,
                audio_sample_rate_hz=audio.sample_rate_hz if audio else None,
                audio_channels=audio.channels if audio else None,
                metadata_json=probe.model_dump(mode="json"),
                validation_json=validation.model_dump(mode="json"),
                probe_version=probe.file.probe_version,
            )
        )
        self.session.flush()
        return asset

    def create_import_run(
        self,
        *,
        scope_id: UUID,
        sample_class: str,
        source_display_name: str,
        source_size_bytes: int | None,
        authorization_reference: str,
        retention_policy: str,
        run_id: UUID | None = None,
    ) -> MediaImportRun:
        run = MediaImportRun(
            scope_id=scope_id,
            sample_class=sample_class,
            status="STARTED",
            validation_status="NOT_VALIDATED",
            source_display_name=source_display_name,
            source_size_bytes=source_size_bytes,
            authorization_reference=authorization_reference,
            retention_policy=retention_policy,
            timings_json={},
        )
        if run_id is not None:
            run.id = run_id
        self.session.add(run)
        self.session.flush()
        return run

    def update_import_run(
        self,
        run: MediaImportRun,
        *,
        status: str,
        validation_status: str | None = None,
        asset_id: UUID | None = None,
        sha256: bytes | None = None,
        source_size_bytes: int | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
        timings: dict[str, object] | None = None,
    ) -> None:
        run.status = status
        if validation_status is not None:
            run.validation_status = validation_status
        if asset_id is not None:
            run.asset_id = asset_id
        if sha256 is not None:
            run.sha256 = sha256
        if source_size_bytes is not None:
            run.source_size_bytes = source_size_bytes
        run.error_code = error_code
        run.error_summary = error_summary
        if timings is not None:
            run.timings_json = timings
        self.session.flush()

    def list_assets(self, scope_id: UUID, limit: int, offset: int) -> MediaListResponse:
        total = self.session.scalar(
            select(func.count()).select_from(MediaAsset).where(MediaAsset.scope_id == scope_id)
        )
        assets = self.session.scalars(
            select(MediaAsset)
            .where(MediaAsset.scope_id == scope_id)
            .order_by(MediaAsset.created_at.desc(), MediaAsset.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return MediaListResponse(
            items=[self.to_summary(asset) for asset in assets],
            limit=limit,
            offset=offset,
            total=int(total or 0),
        )

    def get_asset_detail(self, scope_id: UUID, asset_id: UUID) -> MediaAssetDetail | None:
        asset = self.get_asset(scope_id, asset_id)
        if asset is None:
            return None
        metadata = self.session.get(MediaMetadata, asset_id)
        if metadata is None:
            raise MediaError(
                code="MEDIA_METADATA_MISSING",
                message="Media asset metadata is missing",
                status_code=500,
            )
        return MediaAssetDetail(
            asset=self.to_summary(asset),
            metadata=MediaProbeResult.model_validate(metadata.metadata_json),
            validation=MediaValidationResult.model_validate(metadata.validation_json),
        )

    def consistency_report(self, scope_id: UUID) -> dict[str, object]:
        objects = self.session.scalars(
            select(StorageObject).where(
                StorageObject.scope_id == scope_id,
                StorageObject.state == "COMMITTED",
            )
        ).all()
        missing: list[str] = []
        invalid: list[str] = []
        known_keys: set[str] = set()
        for item in objects:
            known_keys.add(item.object_key)
            try:
                path = self.storage.resolve_object_path(item.object_key)
            except MediaError:
                invalid.append(str(item.id))
                continue
            if not self.storage.verify(path, item.sha256.hex(), item.size_bytes):
                missing.append(str(item.id))
        orphan_keys = [
            path.relative_to(self.storage.root).as_posix()
            for path in self.storage.iter_object_paths()
            if path.relative_to(self.storage.root).as_posix() not in known_keys
        ]
        return {
            "scope_id": str(scope_id),
            "database_object_count": len(objects),
            "missing_or_invalid_object_ids": sorted(missing),
            "invalid_object_ids": sorted(invalid),
            "orphan_object_keys": sorted(orphan_keys),
            "consistent": not missing and not invalid and not orphan_keys,
        }

    @staticmethod
    def to_summary(asset: MediaAsset) -> MediaAssetSummary:
        return MediaAssetSummary(
            id=asset.id,
            kind="VIDEO",
            source_class=asset.source_class,  # type: ignore[arg-type]
            status=asset.status,  # type: ignore[arg-type]
            validation_status=asset.validation_status,  # type: ignore[arg-type]
            sha256=asset.sha256.hex(),
            size_bytes=asset.size_bytes,
            container_format=asset.container_format,  # type: ignore[arg-type]
            created_at=asset.created_at.replace(tzinfo=UTC),
        )
