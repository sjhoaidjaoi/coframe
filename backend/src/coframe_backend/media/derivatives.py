"""Scoped derivative generation, cache publication, and authorized reads."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from coframe_backend.config import Settings
from coframe_backend.db.models import (
    MediaAsset,
    MediaDerivative,
    MediaMetadata,
    MediaScope,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.control import complete, fence, temporary_path, track_file
from coframe_backend.media.derivative_engine import ENGINE_VERSION, generate, require
from coframe_backend.media.errors import MediaError
from coframe_backend.media.service import MediaImportService
from coframe_backend.media.storage import MediaStorage, sha256_file
from coframe_contracts.derivative import DerivativeProfile
from coframe_contracts.media import MediaProbeResult


def summary(row: MediaDerivative) -> dict[str, Any]:
    return {
        "schema_version": ENGINE_VERSION,
        "id": str(row.id),
        "media_id": str(row.asset_id),
        "kind": row.kind,
        "sha256": row.sha256.hex(),
        "size_bytes": row.size_bytes,
        "profile": row.profile,
        "result": row.result,
    }


class DerivativeService:
    def __init__(self, settings: Settings, engine: Engine):
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(engine)
        self.storage = MediaStorage(settings)
        self.source_resolver = MediaSourceResolver(settings, self.storage)

    def _source(self, s: Session, media_id: UUID, *, lock: bool = False) -> tuple[MediaAsset, Path]:
        return self.source_resolver.resolve(s, media_id, lock=lock)

    def _authorize(self, asset: MediaAsset) -> None:
        self.source_resolver.authorize(asset)

    def _safe(self, key: str) -> Path:
        path = self.storage.root / key
        require(
            not Path(key).is_absolute()
            and ".." not in Path(key).parts
            and path.resolve().is_relative_to(self.storage.root),
            "UNSAFE_STORAGE_PATH",
        )
        for component in (path, *path.parents):
            if component == self.storage.root:
                break
            if component.exists() or component.is_symlink():
                require(
                    not component.is_symlink()
                    and not (getattr(component.lstat(), "st_file_attributes", 0) & 0x400),
                    "UNSAFE_STORAGE_PATH",
                )
        return path

    def _file(self, row: MediaDerivative) -> Path:
        folder, ext = ("proxies", "mp4") if row.kind == "proxy" else ("thumbnails", "jpg")
        expected = f"{folder}/{row.asset_id.hex}/{row.cache_hash.hex()}.{ext}"
        require(row.object_key == expected, "UNSAFE_STORAGE_PATH")
        path = self._safe(expected)
        require(
            self.storage.verify(path, row.sha256.hex(), row.size_bytes),
            "DERIVATIVE_INTEGRITY_FAILED",
        )
        return path

    def create(self, media_id: UUID, profile: DerivativeProfile) -> dict[str, Any]:
        importer = MediaImportService(self.settings, self.engine, storage=self.storage)
        runner = importer.runner
        temp = temporary_path(self.storage.temp_root, f"{uuid4().hex}.part")
        self._safe(temp.relative_to(self.storage.root).as_posix())
        with importer.storage_lock():
            try:
                with self.sessions.begin() as s:
                    asset, source = self._source(s, media_id)
                    identity = [
                        asset.sha256.hex(),
                        profile.model_dump(),
                        ENGINE_VERSION,
                        runner.toolchain_version,
                    ]
                    cache = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).digest()
                    row = s.scalar(
                        select(MediaDerivative).where(
                            MediaDerivative.asset_id == media_id,
                            MediaDerivative.cache_hash == cache,
                        )
                    )
                    if row is not None:
                        self._file(row)
                        fence(s, publishing=False)
                        complete(s, row.id)
                        return summary(row) | {"cache_hit": True}
                    data = s.get(MediaMetadata, media_id)
                    require(data is not None, "METADATA_MISSING")
                    assert data is not None
                    metadata = MediaProbeResult.model_validate(data.metadata_json)
                    limit = min(
                        self.settings.media_max_file_bytes,
                        self.settings.media_quota_gib * 1024**3 - self.storage.used_bytes(),
                        shutil.disk_usage(self.storage.root).free
                        - self.settings.media_min_free_gib * 1024**3,
                    )
                    self.storage.check_capacity(1)
                    details = generate(runner, source, temp, metadata, profile, limit)
                    self.storage.check_capacity(0)
                    self._authorize(asset)
                    folder, ext = (
                        ("proxies", "mp4") if profile.kind == "proxy" else ("thumbnails", "jpg")
                    )
                    key = f"{folder}/{media_id.hex}/{cache.hex()}.{ext}"
                    final = self._safe(key)
                    final.parent.mkdir(parents=True, exist_ok=True)
                    digest = sha256_file(temp)
                    size = temp.stat().st_size
                    with temp.open("rb+") as handle:
                        os.fsync(handle.fileno())
                    self._source(s, media_id, lock=True)
                    fence(s)
                    row = MediaDerivative(
                        asset_id=media_id,
                        cache_hash=cache,
                        sha256=bytes.fromhex(digest),
                        size_bytes=size,
                        kind=profile.kind,
                        object_key=key,
                        profile=profile.model_dump(),
                        result=details,
                    )
                    s.add(row)
                    s.flush()
                    if final.exists():
                        require(
                            self.storage.verify(final, digest, size), "DERIVATIVE_ORPHAN_CONFLICT"
                        )
                    else:
                        track_file(final, digest, size)
                        os.link(temp, final)
                    complete(s, row.id)
                    result = summary(row) | {"cache_hit": False}
                return result
            except SQLAlchemyError as exc:
                raise MediaError(
                    code="DERIVATIVE_DATABASE_FAILED",
                    message="Derivative transaction failed",
                    status_code=503,
                ) from exc
            except OSError as exc:
                raise MediaError(
                    code="DERIVATIVE_STORAGE_FAILED", message="Derivative storage failed"
                ) from exc
            finally:
                self.storage.cleanup_temp(temp)

    def lookup(self, media_id: UUID, derivative_id: UUID) -> tuple[dict[str, Any], Path]:
        with self.sessions() as s:
            self._source(s, media_id)
            row = s.scalar(
                select(MediaDerivative).where(
                    MediaDerivative.id == derivative_id, MediaDerivative.asset_id == media_id
                )
            )
            if row is None:
                raise MediaError(
                    code="DERIVATIVE_NOT_FOUND", message="Derivative not found", status_code=404
                )
            return summary(row), self._file(row)

    def list(self, media_id: UUID) -> list[dict[str, Any]]:
        with self.sessions() as s:
            self._source(s, media_id)
            rows = s.scalars(
                select(MediaDerivative)
                .where(MediaDerivative.asset_id == media_id)
                .order_by(MediaDerivative.id)
            )
            result = []
            for row in rows:
                self._file(row)
                result.append(summary(row))
            return result

    def consistency(self) -> dict[str, Any]:
        with self.sessions() as s:
            rows = s.scalars(
                select(MediaDerivative)
                .join(MediaAsset)
                .join(MediaScope)
                .where(MediaScope.code == self.settings.resolved_media_scope_code)
            ).all()
            invalid = []
            skipped = []
            examined: set[UUID] = set()
            for row in rows:
                try:
                    if row.asset_id not in examined:
                        self._source(s, row.asset_id)
                        examined.add(row.asset_id)
                    self._file(row)
                except MediaError as exc:
                    if exc.code in {
                        "AUTHORIZATION_EXPIRED",
                        "DERIVATIVE_AUTHORIZATION_REQUIRED",
                        "SOURCE_NOT_READY",
                        "AUTHORIZATION_MANIFEST_INVALID",
                        "AUTHORIZATION_MANIFEST_UNREADABLE",
                    }:
                        skipped.append(str(row.id))
                    else:
                        invalid.append(str(row.id))
            files = {
                p.relative_to(self.storage.root).as_posix()
                for folder in ("thumbnails", "proxies")
                for p in (self.storage.root / folder).rglob("*")
                if p.is_file()
            }
            orphans = len(files - {row.object_key for row in rows})
            return {
                "schema_version": ENGINE_VERSION,
                "count": len(rows),
                "invalid": invalid,
                "orphans": orphans,
                "skipped": skipped,
                "consistent": not invalid and not orphans and not skipped,
            }
