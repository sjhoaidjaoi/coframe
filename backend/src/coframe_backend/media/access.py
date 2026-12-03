"""Shared authorization and integrity resolution for persisted media sources."""

from __future__ import annotations

import stat
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import MediaAsset, MediaScope, StorageObject
from coframe_backend.media.errors import MediaError
from coframe_backend.media.manifest import import_eligibility, load_manifest
from coframe_backend.media.service import MediaImportService
from coframe_backend.media.storage import MediaStorage


class MediaSourceResolver:
    """Resolve only fully validated, currently authorized originals in scope."""

    def __init__(self, settings: Settings, storage: MediaStorage):
        self.settings = settings
        self.storage = storage

    def resolve(
        self,
        session: Session,
        media_id: UUID,
        *,
        lock: bool = False,
    ) -> tuple[MediaAsset, Path]:
        query = (
            select(MediaAsset)
            .join(MediaScope)
            .where(
                MediaAsset.id == media_id,
                MediaScope.code == self.settings.resolved_media_scope_code,
                MediaScope.environment == self.settings.app_env,
            )
        )
        asset = session.scalar(
            query.with_for_update().execution_options(populate_existing=True) if lock else query
        )
        if asset is None:
            raise MediaError(code="MEDIA_NOT_FOUND", message="Media not found", status_code=404)
        if asset.status != "READY" or asset.validation_status != "FULLY_VALIDATED":
            raise MediaError(
                code="SOURCE_NOT_READY",
                message="Source media is not ready for processing",
            )
        self.authorize(asset)
        storage_object = session.get(
            StorageObject,
            asset.storage_object_id,
            with_for_update=lock,
        )
        if (
            storage_object is None
            or storage_object.state != "COMMITTED"
            or storage_object.scope_id != asset.scope_id
            or storage_object.sha256 != asset.sha256
        ):
            raise MediaError(
                code="SOURCE_NOT_READY",
                message="Source storage object is not ready",
            )
        self._safe(storage_object.object_key)
        path = self.storage.resolve_object_path(storage_object.object_key)
        if not self.storage.verify(path, asset.sha256.hex(), asset.size_bytes):
            raise MediaError(
                code="SOURCE_INTEGRITY_FAILED",
                message="Source media integrity verification failed",
            )
        return asset, path

    def authorize(self, asset: MediaAsset) -> None:
        if (
            asset.derivative_expires_at is not None
            and asset.derivative_expires_at <= utc_now_naive()
        ):
            raise MediaError(
                code="AUTHORIZATION_EXPIRED",
                message="Authorization expired for media processing",
                status_code=403,
            )
        if asset.source_class == "SYNTHETIC":
            return
        path = self.settings.media_authorization_manifest
        if asset.source_class not in {"AUTHORIZED_REAL", "DERIVED"} or path is None:
            raise MediaError(
                code="RENDER_AUTHORIZATION_REQUIRED",
                message="A current local authorization manifest is required",
                status_code=403,
            )
        manifest, digest = load_manifest(path)
        expected = {
            MediaImportService._authorization_reference(manifest.dataset_id, digest, entry)
            for entry in manifest.assets
            if import_eligibility(entry)[0]
            and entry.sample_class in {"AUTHORIZED_REAL", "DERIVED"}
            and entry.authorization.retention_policy == asset.retention_policy
        }
        if asset.authorization_reference not in expected:
            raise MediaError(
                code="RENDER_AUTHORIZATION_REQUIRED",
                message="The current manifest does not authorize this media source",
                status_code=403,
            )

    def _safe(self, key: str) -> Path:
        path = self.storage.root / key
        if (
            Path(key).is_absolute()
            or ".." in Path(key).parts
            or not path.resolve().is_relative_to(self.storage.root)
        ):
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Unsafe storage object key")
        for component in (path, *path.parents):
            if component == self.storage.root:
                break
            if component.exists() or component.is_symlink():
                attributes = getattr(component.lstat(), "st_file_attributes", 0)
                if component.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise MediaError(
                        code="UNSAFE_STORAGE_PATH",
                        message="Storage path contains a symlink or reparse point",
                    )
        return path
