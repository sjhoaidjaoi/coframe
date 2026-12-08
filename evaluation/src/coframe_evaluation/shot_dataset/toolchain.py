"""Locked FFmpeg process execution without shell interpolation."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile

from coframe_evaluation.shot_dataset.paths import FFMPEG_LOCK

MAX_TOOL_OUTPUT_BYTES = 64 * 1024 * 1024


class ToolchainError(RuntimeError):
    """Raised when the locked media toolchain is unavailable or altered."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class SourceIntegrityError(RuntimeError):
    """A media source cannot be bound to the expected manifest digest."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _file_identity(stat: os.stat_result) -> tuple[int, int, int, int, int]:
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@dataclass(frozen=True, slots=True)
class VerifiedSource:
    path: Path
    expected_sha256: str
    identity: tuple[int, int, int, int, int]

    @classmethod
    def verify(cls, path: Path, expected_sha256: str) -> VerifiedSource:
        try:
            with path.open("rb") as handle:
                identity = _file_identity(os.fstat(handle.fileno()))
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
                if _file_identity(os.fstat(handle.fileno())) != identity:
                    raise SourceIntegrityError("SOURCE_CHANGED")
            source = cls(path, expected_sha256, identity)
            source.check_identity()
        except OSError as exc:
            raise SourceIntegrityError("SOURCE_UNAVAILABLE") from exc
        if digest != expected_sha256:
            raise SourceIntegrityError("SOURCE_SHA256_MISMATCH")
        return source

    def check_identity(self) -> None:
        try:
            with self.path.open("rb") as handle:
                if _file_identity(os.fstat(handle.fileno())) != self.identity:
                    raise SourceIntegrityError("SOURCE_CHANGED")
        except OSError as exc:
            raise SourceIntegrityError("SOURCE_UNAVAILABLE") from exc

    def reverify(self) -> None:
        self.check_identity()
        try:
            current = self.verify(self.path, self.expected_sha256)
        except SourceIntegrityError as exc:
            raise SourceIntegrityError("SOURCE_CHANGED") from exc
        if current.identity != self.identity:
            raise SourceIntegrityError("SOURCE_CHANGED")


@dataclass(frozen=True, slots=True)
class MediaToolchain:
    ffmpeg: Path
    ffprobe: Path
    ffmpeg_version: str
    ffprobe_version: str
    ffmpeg_sha256: str
    ffprobe_sha256: str

    @classmethod
    def load(cls, repo_root: Path) -> MediaToolchain:
        lock_path = repo_root / FFMPEG_LOCK
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        ffmpeg = repo_root / str(lock["binaries"]["ffmpeg"]["path"])
        ffprobe = repo_root / str(lock["binaries"]["ffprobe"]["path"])
        expected_ffmpeg = str(lock["binaries"]["ffmpeg"]["sha256"]).lower()
        expected_ffprobe = str(lock["binaries"]["ffprobe"]["sha256"]).lower()
        if not ffmpeg.is_file() or not ffprobe.is_file():
            raise ToolchainError("Locked FFmpeg/FFprobe binaries are missing")
        actual_ffmpeg = sha256_file(ffmpeg)
        actual_ffprobe = sha256_file(ffprobe)
        if actual_ffmpeg != expected_ffmpeg or actual_ffprobe != expected_ffprobe:
            raise ToolchainError("Locked FFmpeg/FFprobe binary hashes do not match")
        return cls(
            ffmpeg=ffmpeg,
            ffprobe=ffprobe,
            ffmpeg_version=str(lock["version"]),
            ffprobe_version=str(lock["version"]),
            ffmpeg_sha256=actual_ffmpeg,
            ffprobe_sha256=actual_ffprobe,
        )

    def run(
        self,
        arguments: list[str],
        *,
        timeout_seconds: int = 600,
        binary: str = "ffmpeg",
        text: bool = True,
    ) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        executable = self.ffmpeg if binary == "ffmpeg" else self.ffprobe
        try:
            with TemporaryFile() as stdout_file, TemporaryFile() as stderr_file:
                completed = subprocess.run(  # noqa: S603
                    [str(executable), *arguments],
                    stdout=stdout_file,
                    stderr=stderr_file,
                    timeout=timeout_seconds,
                    check=False,
                )
                stdout_size = stdout_file.tell()
                stderr_size = stderr_file.tell()
                if max(stdout_size, stderr_size) > MAX_TOOL_OUTPUT_BYTES:
                    raise ToolchainError(
                        f"{binary} output exceeded the {MAX_TOOL_OUTPUT_BYTES} byte limit"
                    )
                stdout_file.seek(0)
                stderr_file.seek(0)
                stdout_bytes = stdout_file.read()
                stderr_bytes = stderr_file.read()
            command_arguments = [str(executable), *arguments]
            if text:
                return subprocess.CompletedProcess[str](
                    args=command_arguments,
                    returncode=completed.returncode,
                    stdout=stdout_bytes.decode("utf-8", errors="replace"),
                    stderr=stderr_bytes.decode("utf-8", errors="replace"),
                )
            return subprocess.CompletedProcess[bytes](
                args=command_arguments,
                returncode=completed.returncode,
                stdout=stdout_bytes,
                stderr=stderr_bytes,
            )
        except subprocess.TimeoutExpired as exc:
            raise ToolchainError(f"{binary} exceeded the {timeout_seconds}s timeout") from exc

    def probe_json(
        self,
        path: Path,
        arguments: list[str],
        *,
        timeout_seconds: int = 120,
    ) -> dict[str, object]:
        completed = self.run(
            ["-v", "error", "-print_format", "json", *arguments, str(path)],
            binary="ffprobe",
            timeout_seconds=timeout_seconds,
        )
        if not isinstance(completed.stdout, str) or completed.returncode != 0:
            raise ToolchainError(f"ffprobe failed for {path.name}")
        decoded = json.loads(completed.stdout)
        if not isinstance(decoded, dict):
            raise ToolchainError(f"ffprobe returned a non-object for {path.name}")
        return decoded
