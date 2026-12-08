"""Scope-isolated, content-addressed storage for bounded derived feature objects."""

from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from coframe_backend.config import Settings
from coframe_backend.media.control import checkpoint, temporary_path, track_file
from coframe_backend.media.errors import MediaError

ALLOWED_EXTENSIONS = frozenset({"npz", "json", "jsonl", "png", "webp"})


@dataclass(frozen=True, slots=True)
class StagedFeatureObject:
    path: Path
    sha256: str
    size_bytes: int
    extension: str


@dataclass(frozen=True, slots=True)
class StoredFeatureObject:
    object_key: str
    path: Path
    sha256: str
    size_bytes: int


class AnalysisObjectStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.environment_media_root
        self.objects_root = self.root / "analysis"
        self.temp_root = self.root / "temp"
        self.objects_root.mkdir(parents=True, exist_ok=True)
        self.temp_root.mkdir(parents=True, exist_ok=True)

    def stage_bytes(self, content: bytes, extension: str) -> StagedFeatureObject:
        if extension not in ALLOWED_EXTENSIONS:
            raise MediaError(
                code="ANALYSIS_OBJECT_FORMAT_INVALID",
                message="Unsupported derived feature object format",
            )
        if not content or len(content) > self.settings.analysis_max_artifact_bytes:
            raise MediaError(
                code="ANALYSIS_OBJECT_SIZE_INVALID",
                message="Derived feature object exceeds its bounded size",
            )
        temporary = temporary_path(self.temp_root, f"{os.urandom(16).hex()}.{extension}.part")
        try:
            with temporary.open("xb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            checkpoint()
            digest = hashlib.sha256(content).hexdigest()
            return StagedFeatureObject(temporary, digest, len(content), extension)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def commit(self, scope_id: UUID, staged: StagedFeatureObject) -> StoredFeatureObject:
        if not self._within(staged.path, self.temp_root):
            raise MediaError(
                code="ANALYSIS_OBJECT_PATH_INVALID",
                message="Derived feature staging path is outside the controlled root",
            )
        scope_key = hashlib.sha256(str(scope_id).encode("ascii")).hexdigest()[:24]
        relative = Path("analysis", scope_key, f"{staged.sha256}.{staged.extension}")
        final = self.root / relative
        os.makedirs(self._fs_path(final.parent), exist_ok=True)
        replace_corrupt = False
        if os.path.exists(self._fs_path(final)):
            if self.verify(final, staged.sha256, staged.size_bytes):
                staged.path.unlink(missing_ok=True)
            else:
                quarantine = (
                    self.root
                    / "analysis-quarantine"
                    / scope_key
                    / f"{staged.sha256}.{os.urandom(8).hex()}.{staged.extension}"
                )
                os.makedirs(self._fs_path(quarantine.parent), exist_ok=True)
                os.replace(self._fs_path(final), self._fs_path(quarantine))
                replace_corrupt = True
        if not os.path.exists(self._fs_path(final)) or replace_corrupt:
            track_file(final, staged.sha256, staged.size_bytes)
            try:
                os.replace(self._fs_path(staged.path), self._fs_path(final))
            except OSError as exc:
                # Another concurrent publisher may have installed the exact
                # content-addressed object between the existence check and replace.
                if self.verify(final, staged.sha256, staged.size_bytes):
                    staged.path.unlink(missing_ok=True)
                    return StoredFeatureObject(
                        relative.as_posix(),
                        final,
                        staged.sha256,
                        staged.size_bytes,
                    )
                raise MediaError(
                    code="ANALYSIS_OBJECT_COMMIT_FAILED",
                    message="Derived feature object could not be committed atomically",
                ) from exc
        return StoredFeatureObject(relative.as_posix(), final, staged.sha256, staged.size_bytes)

    def resolve(self, object_key: str) -> Path:
        relative = Path(object_key)
        if relative.is_absolute() or ".." in relative.parts:
            raise MediaError(
                code="ANALYSIS_OBJECT_PATH_INVALID",
                message="Unsafe derived feature object key",
            )
        path = (self.root / relative).resolve()
        if not self._within(path, self.objects_root):
            raise MediaError(
                code="ANALYSIS_OBJECT_PATH_INVALID",
                message="Derived feature object escapes its controlled root",
            )
        return path

    @staticmethod
    def verify(path: Path, sha256: str, size_bytes: int) -> bool:
        fs_path = AnalysisObjectStore._fs_path(path)
        if not os.path.isfile(fs_path) or os.path.getsize(fs_path) != size_bytes:
            return False
        digest = hashlib.sha256()
        with open(fs_path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == sha256

    @staticmethod
    def _within(path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
        except ValueError:
            return False
        return True

    @staticmethod
    def _fs_path(path: Path) -> str:
        absolute = str(path.resolve(strict=False))
        if sys.platform == "win32" and len(absolute) >= 248 and not absolute.startswith("\\\\?\\"):
            return f"\\\\?\\{absolute}"
        return absolute
