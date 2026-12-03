"""Local read-only import source handling and content-addressed storage."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from coframe_backend.config import Settings
from coframe_backend.media.control import checkpoint, temporary_path, track_file
from coframe_backend.media.errors import MediaError


@dataclass(frozen=True, slots=True)
class StagedMedia:
    source_path: Path
    temp_path: Path
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class StoredMedia:
    object_key: str
    path: Path
    sha256: str
    size_bytes: int


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            checkpoint()
    return digest.hexdigest()


def safe_display_name(name: str) -> str:
    """Return a bounded display-only basename, never a storage path."""

    basename = Path(name).name
    sanitized = "".join(character for character in basename if character.isprintable())
    return sanitized[:255] or "unnamed"


class MediaStorage:
    """Manage original files in a restricted local media root."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.environment_media_root
        self.originals_root = self.root / "originals"
        self.exports_root = self.root / "exports"
        self.temp_root = self.root / "temp"
        for directory in (
            self.originals_root,
            self.temp_root,
            self.root / "proxies",
            self.root / "thumbnails",
            self.exports_root,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def validate_source(self, source_path: Path) -> Path:
        absolute = source_path.absolute()
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        for component in (absolute, *absolute.parents):
            try:
                component_stat = component.lstat()
            except FileNotFoundError as exc:
                raise MediaError(
                    code="SOURCE_NOT_FILE",
                    message="Import source is not a regular file",
                ) from exc
            attributes = getattr(component_stat, "st_file_attributes", 0)
            if component.is_symlink() or attributes & reparse_flag:
                raise MediaError(
                    code="SOURCE_REPARSE_POINT_REJECTED",
                    message="Import source may not be a symlink or reparse point",
                )
        try:
            resolved = absolute.resolve(strict=True)
        except OSError as exc:
            raise MediaError(
                code="SOURCE_NOT_FILE",
                message="Import source cannot be resolved",
            ) from exc
        if not resolved.is_file():
            raise MediaError(code="SOURCE_NOT_FILE", message="Import source is not a regular file")
        source_stat = resolved.stat()
        if source_stat.st_size <= 0:
            raise MediaError(code="SOURCE_EMPTY", message="Import source is empty")
        if source_stat.st_size > self.settings.media_max_file_bytes:
            raise MediaError(code="SOURCE_TOO_LARGE", message="Import source exceeds size limit")
        try:
            resolved.relative_to(self.root)
        except ValueError:
            return resolved
        raise MediaError(
            code="SOURCE_INSIDE_MEDIA_ROOT",
            message="Import source must be outside the controlled media root",
        )

    def check_capacity(self, incoming_bytes: int) -> None:
        used = self.used_bytes()
        quota = self.settings.media_quota_gib * 1024**3
        if used + incoming_bytes > quota:
            raise MediaError(
                code="MEDIA_QUOTA_EXCEEDED",
                message="Media storage quota would be exceeded",
                status_code=507,
            )
        free = shutil.disk_usage(self.root).free
        minimum_free = self.settings.media_min_free_gib * 1024**3
        if free - incoming_bytes < minimum_free:
            raise MediaError(
                code="MEDIA_DISK_SPACE_LOW",
                message="Insufficient free disk space for media import",
                status_code=507,
            )

    def stage(self, source_path: Path) -> StagedMedia:
        resolved = self.validate_source(source_path)
        size_bytes = resolved.stat().st_size
        self.check_capacity(size_bytes)
        temp_path = temporary_path(self.temp_root, f"{uuid.uuid4().hex}.part")
        digest = hashlib.sha256()
        copied = 0
        try:
            with resolved.open("rb") as source, temp_path.open("xb") as target:
                while True:
                    chunk = source.read(self.settings.media_chunk_size_bytes)
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > self.settings.media_max_file_bytes:
                        raise MediaError(
                            code="SOURCE_TOO_LARGE",
                            message="Import source exceeds size limit during copy",
                        )
                    target.write(chunk)
                    digest.update(chunk)
                    checkpoint()
                target.flush()
                os.fsync(target.fileno())
            if copied != size_bytes:
                raise MediaError(
                    code="SOURCE_CHANGED_DURING_IMPORT",
                    message="Import source size changed during copy",
                )
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return StagedMedia(
            source_path=resolved,
            temp_path=temp_path,
            sha256=digest.hexdigest(),
            size_bytes=size_bytes,
        )

    def commit(self, staged: StagedMedia, extension: str) -> StoredMedia:
        if extension not in {"mp4", "mov"}:
            raise MediaError(code="UNSUPPORTED_CONTAINER", message="Unsupported storage extension")
        if not self._is_within(staged.temp_path, self.temp_root):
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Unsafe temporary media path")
        relative = Path(
            "originals",
            staged.sha256[:2],
            staged.sha256[2:4],
            f"{staged.sha256}.{extension}",
        )
        final_path = self.root / relative
        final_path.parent.mkdir(parents=True, exist_ok=True)
        if not final_path.exists():
            track_file(final_path, staged.sha256, staged.size_bytes)
        try:
            os.link(staged.temp_path, final_path)
        except FileExistsError:
            if not self.verify(final_path, staged.sha256, staged.size_bytes):
                raise MediaError(
                    code="STORAGE_COLLISION",
                    message="Existing storage object does not match imported content",
                ) from None
            staged.temp_path.unlink(missing_ok=True)
        except OSError as exc:
            raise MediaError(
                code="STORAGE_COMMIT_FAILED",
                message="Unable to atomically commit media object",
            ) from exc
        else:
            staged.temp_path.unlink(missing_ok=True)
        return StoredMedia(
            object_key=relative.as_posix(),
            path=final_path,
            sha256=staged.sha256,
            size_bytes=staged.size_bytes,
        )

    def resolve_object_path(self, object_key: str) -> Path:
        if ".." in Path(object_key).parts or Path(object_key).is_absolute():
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Unsafe storage object key")
        path = (self.root / object_key).resolve()
        if not self._is_within(path, self.originals_root):
            raise MediaError(
                code="UNSAFE_STORAGE_PATH",
                message="Storage object escapes media root",
            )
        return path

    def verify(self, path: Path, expected_sha256: str, expected_size: int) -> bool:
        return (
            path.is_file()
            and path.stat().st_size == expected_size
            and sha256_file(path) == expected_sha256
        )

    def resolve_export_path(self, render_id: UUID, sha256: str) -> Path:
        if len(sha256) != 64 or any(character not in "0123456789abcdef" for character in sha256):
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Invalid export digest")
        path = (self.exports_root / render_id.hex / f"{sha256}.mp4").resolve()
        if not self._is_within(path, self.exports_root):
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Export path escapes media root")
        return path

    def publish_export(self, staged: Path, render_id: UUID, sha256: str, size_bytes: int) -> Path:
        if not self._is_within(staged, self.temp_root):
            raise MediaError(code="UNSAFE_STORAGE_PATH", message="Unsafe render staging path")
        if not self.verify(staged, sha256, size_bytes):
            raise MediaError(
                code="RENDER_INTEGRITY_FAILED",
                message="Staged render no longer matches its verified digest",
            )
        final = self.resolve_export_path(render_id, sha256)
        final.parent.mkdir(parents=True, exist_ok=True)
        if not final.exists():
            track_file(final, sha256, size_bytes)
        try:
            os.link(staged, final)
        except FileExistsError:
            if not self.verify(final, sha256, size_bytes):
                raise MediaError(
                    code="EXPORT_ORPHAN_CONFLICT",
                    message="Existing export object conflicts with the staged render",
                ) from None
        except OSError as exc:
            raise MediaError(
                code="RENDER_STORAGE_FAILED",
                message="Unable to publish the verified export atomically",
            ) from exc
        staged.unlink(missing_ok=True)
        return final

    def cleanup_temp(self, path: Path) -> None:
        if self._is_within(path, self.temp_root):
            path.unlink(missing_ok=True)

    def used_bytes(self) -> int:
        total = 0
        for folder in ("originals", "thumbnails", "proxies", "exports", "temp"):
            for path in (self.root / folder).rglob("*"):
                if path.is_file() and not path.is_symlink():
                    total += path.stat().st_size
        return total

    def iter_object_paths(self) -> list[Path]:
        return sorted(
            path
            for path in self.originals_root.rglob("*")
            if path.is_file() and not path.is_symlink()
        )

    @staticmethod
    def _is_within(path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
        except ValueError:
            return False
        return True
