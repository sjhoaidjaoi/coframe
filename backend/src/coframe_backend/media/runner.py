"""Safe subprocess execution for the locked FFmpeg/FFprobe tools."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import threading
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from coframe_backend.config import PROJECT_ROOT, Settings
from coframe_backend.media.control import operation as task_operation
from coframe_backend.media.errors import MediaError
from coframe_backend.media.windows_job import WindowsJob


@dataclass(frozen=True, slots=True)
class ToolExecution:
    operation: str
    exit_code: int | None
    duration_ms: int
    stdout: str
    stderr: str
    timed_out: bool
    stdout_truncated: bool
    stderr_truncated: bool


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_limited(stream: IO[bytes], limit: int) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    total = 0
    truncated = False
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        remaining = limit - total
        if remaining > 0:
            accepted = chunk[:remaining]
            chunks.append(accepted)
            total += len(accepted)
        if len(chunk) > remaining:
            truncated = True
    return b"".join(chunks), truncated


def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            completed = subprocess.run(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                timeout=15,
            )
        except subprocess.TimeoutExpired:
            process.kill()
        else:
            if completed.returncode != 0 and process.poll() is None:
                process.kill()
    else:
        with suppress(ProcessLookupError):
            os.killpg(  # type: ignore[attr-defined]
                os.getpgid(process.pid),  # type: ignore[attr-defined]
                signal.SIGKILL,  # type: ignore[attr-defined]
            )


def _run_process(
    operation: str,
    command: list[str],
    *,
    timeout_seconds: int,
    output_limit_bytes: int,
) -> ToolExecution:
    if not command or not Path(command[0]).is_file():
        raise MediaError(code="MEDIA_TOOL_UNAVAILABLE", message="Locked media tool is unavailable")

    creationflags = 0
    start_new_session = False
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        start_new_session = True

    control = task_operation.get()
    report_progress = control is not None and operation in {"derive", "render_edit"}
    if report_progress:
        command = [command[0], "-progress", "pipe:1", "-stats_period", "0.5", *command[1:]]
    if control is not None:
        control.checkpoint()
    started = time.perf_counter()
    job: WindowsJob | None = None
    try:
        if control is not None and os.name == "nt":
            job = WindowsJob()
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
            start_new_session=start_new_session,
        )
    except OSError as exc:
        if job is not None:
            job.close()
        raise MediaError(
            code="MEDIA_TOOL_START_FAILED",
            message="Media tool process could not be started",
            status_code=503,
        ) from exc
    if job is not None:
        try:
            job.attach(process.pid)
        except OSError as exc:
            job.close()
            if process.poll() is None:
                _terminate_process_tree(process)
                process.wait()
                if process.stdout is not None:
                    process.stdout.close()
                if process.stderr is not None:
                    process.stderr.close()
                raise MediaError(
                    code="MEDIA_TOOL_ISOLATION_FAILED",
                    message="Media tool could not be assigned to the Worker job",
                    status_code=503,
                ) from exc
    if process.stdout is None or process.stderr is None:
        if job is not None:
            job.close()
        process.kill()
        raise MediaError(
            code="MEDIA_TOOL_START_FAILED",
            message="Failed to capture media tool output",
        )
    stdout_pipe = process.stdout
    stderr_pipe = process.stderr

    stdout_parts: list[tuple[bytes, bool]] = []
    stderr_parts: list[tuple[bytes, bool]] = []
    last_encoded_us: int | None = None

    def read_stdout() -> None:
        nonlocal last_encoded_us
        if not report_progress:
            stdout_parts.append(_read_limited(stdout_pipe, output_limit_bytes))
            return
        for line in iter(lambda: stdout_pipe.readline(512), b""):
            name, _, value = line.strip().partition(b"=")
            if name == b"out_time_us" and value.isdigit():
                last_encoded_us = int(value)

    stdout_thread = threading.Thread(
        target=read_stdout,
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=lambda: stderr_parts.append(_read_limited(stderr_pipe, output_limit_bytes)),
        daemon=True,
    )
    stdout_thread.start()
    stderr_thread.start()
    timed_out = False
    try:
        deadline = started + timeout_seconds
        while process.poll() is None:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                timed_out = True
                break
            if control is not None:
                control.checkpoint(encoded_us=last_encoded_us)
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=remaining if control is None else min(0.2, remaining))
    finally:
        if job is not None:
            job.close()
        elif process.poll() is None:
            _terminate_process_tree(process)
        if process.poll() is None:
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        stdout_thread.join(timeout=5)
        stderr_thread.join(timeout=5)
        stdout_pipe.close()
        stderr_pipe.close()
    if control is not None:
        control.checkpoint(encoded_us=last_encoded_us)
        if timed_out:
            raise MediaError(
                code="MEDIA_TOOL_TIMEOUT", message="Media tool exceeded its time limit"
            )

    stdout_bytes, stdout_truncated = stdout_parts[0] if stdout_parts else (b"", False)
    stderr_bytes, stderr_truncated = stderr_parts[0] if stderr_parts else (b"", False)
    return ToolExecution(
        operation=operation,
        exit_code=process.returncode,
        duration_ms=round((time.perf_counter() - started) * 1000),
        stdout=stdout_bytes.decode("utf-8", errors="replace"),
        stderr=stderr_bytes.decode("utf-8", errors="replace"),
        timed_out=timed_out,
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
    )


class MediaToolRunner:
    """Execute only fixed FFmpeg/FFprobe operations against local files."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ffmpeg = settings.ffmpeg_path
        self.ffprobe = settings.ffprobe_path
        self.toolchain_version = ""
        self._verify_locked_tools()

    def _verify_locked_tools(self) -> None:
        lock_path = PROJECT_ROOT / "infra" / "toolchains" / "ffmpeg.lock.json"
        if not lock_path.is_file():
            raise MediaError(
                code="MEDIA_TOOL_LOCK_MISSING",
                message="Media toolchain lock file is missing",
                status_code=503,
            )
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        self.toolchain_version = str(lock["version"])
        for path, key in ((self.ffmpeg, "ffmpeg"), (self.ffprobe, "ffprobe")):
            expected = str(lock["binaries"][key]["sha256"]).lower()
            if not path.is_file() or _sha256(path) != expected:
                raise MediaError(
                    code="MEDIA_TOOL_INTEGRITY_FAILED",
                    message=f"Locked {key} executable is unavailable or changed",
                    status_code=503,
                )

    def probe_metadata(self, input_path: Path) -> ToolExecution:
        return _run_process(
            "ffprobe_metadata",
            [
                str(self.ffprobe),
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_format",
                "-show_streams",
                "-print_format",
                "json",
                str(input_path),
            ],
            timeout_seconds=self.settings.media_probe_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def probe_frames(self, input_path: Path, video_ordinal: int) -> ToolExecution:
        return _run_process(
            "ffprobe_frames",
            [
                str(self.ffprobe),
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-select_streams",
                f"v:{video_ordinal}",
                "-read_intervals",
                f"%+#{self.settings.media_max_frame_samples + 1}",
                "-show_entries",
                "frame=best_effort_timestamp,best_effort_timestamp_time,pkt_duration_time",
                "-show_frames",
                "-print_format",
                "json",
                str(input_path),
            ],
            timeout_seconds=self.settings.media_probe_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def probe_packets(
        self,
        input_path: Path,
        video_ordinal: int,
    ) -> ToolExecution:
        return _run_process(
            "ffprobe_packets",
            [
                str(self.ffprobe),
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-select_streams",
                f"v:{video_ordinal}",
                "-show_entries",
                "packet=pts,dts,duration,pts_time,dts_time,duration_time",
                "-show_packets",
                "-print_format",
                "json",
                str(input_path),
            ],
            timeout_seconds=self.settings.media_probe_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def decode_stream(self, input_path: Path, global_stream_index: int) -> ToolExecution:
        return _run_process(
            "ffmpeg_decode_stream",
            [
                str(self.ffmpeg),
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-threads",
                "1",
                "-i",
                str(input_path),
                "-map",
                f"0:{global_stream_index}",
                "-f",
                "null",
                "-",
            ],
            timeout_seconds=self.settings.media_decode_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def display_frames(self, path: Path, stream: int) -> ToolExecution:
        return _run_process(
            "display_frames",
            [
                str(self.ffprobe),
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-select_streams",
                str(stream),
                "-show_frames",
                "-show_entries",
                "frame=best_effort_timestamp",
                "-of",
                "json",
                str(path),
            ],
            timeout_seconds=self.settings.media_decode_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def audio_frame_samples(self, path: Path) -> ToolExecution:
        return _run_process(
            "audio_frame_samples",
            [
                str(self.ffprobe),
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-select_streams",
                "a:0",
                "-show_frames",
                "-show_entries",
                "frame=nb_samples",
                "-of",
                "json",
                str(path),
            ],
            timeout_seconds=self.settings.media_decode_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def quality_diagnostic(
        self,
        path: Path,
        media_filter: str,
        *,
        audio: bool = False,
    ) -> ToolExecution:
        """Run a fixed engineering diagnostic filter against one local output."""

        return _run_process(
            "quality_diagnostic",
            [
                str(self.ffmpeg),
                "-hide_banner",
                "-nostdin",
                "-v",
                "info",
                "-protocol_whitelist",
                "file",
                "-i",
                str(path),
                "-af" if audio else "-vf",
                media_filter,
                "-f",
                "null",
                "NUL",
            ],
            timeout_seconds=self.settings.media_decode_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def encode_derivative(
        self, source: Path, output: Path, options: list[str], threads: int, limit: int
    ) -> ToolExecution:
        return _run_process(
            "derive",
            [
                str(self.ffmpeg),
                "-nostdin",
                "-n",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-threads",
                str(threads),
                "-filter_threads",
                str(threads),
                "-copyts",
                "-i",
                str(source),
                *options,
                "-threads",
                str(threads),
                "-fs",
                str(limit),
                str(output),
            ],
            timeout_seconds=self.settings.media_decode_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def render_edit(
        self,
        sources: list[Path],
        output: Path,
        filter_complex: str,
        *,
        threads: int,
        quality: int,
        fps: str,
        audio: bool,
        limit: int,
    ) -> ToolExecution:
        """Render one validated sequential plan using a fixed, non-interactive command."""

        command = [
            str(self.ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-filter_threads",
            str(threads),
            "-filter_complex_threads",
            str(threads),
        ]
        for source in sources:
            command.extend(["-threads", str(threads), "-i", str(source)])
        command.extend(
            [
                "-filter_complex",
                filter_complex,
                "-map",
                "[vout]",
            ]
        )
        if audio:
            command.extend(["-map", "[aout]"])
        command.extend(
            [
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                str(quality),
                "-profile:v",
                "high",
                "-pix_fmt",
                "yuv420p",
                "-fps_mode",
                "cfr",
                "-r",
                fps,
            ]
        )
        if audio:
            command.extend(["-c:a", "aac", "-ar", "48000", "-ac", "2"])
        else:
            command.append("-an")
        command.extend(
            [
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                "-threads",
                str(threads),
                "-fs",
                str(limit),
                str(output),
            ]
        )
        return _run_process(
            "render_edit",
            command,
            timeout_seconds=self.settings.media_render_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )

    def render_story_edit(
        self,
        sources: list[Path],
        looped_sources: set[int],
        output: Path,
        filter_complex: str,
        *,
        threads: int,
        quality: int,
        fps: str,
        audio: bool,
        limit: int,
    ) -> ToolExecution:
        """Render a validated StoryRenderPlan with bounded input protocols."""

        command = [
            str(self.ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-filter_threads",
            str(threads),
            "-filter_complex_threads",
            str(threads),
        ]
        for index, source in enumerate(sources):
            if index in looped_sources:
                command.extend(["-stream_loop", "-1"])
            command.extend(["-threads", str(threads), "-i", str(source)])
        command.extend(["-filter_complex", filter_complex, "-map", "[vout]"])
        if audio:
            command.extend(["-map", "[aout]"])
        command.extend(
            [
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                str(quality),
                "-profile:v",
                "high",
                "-pix_fmt",
                "yuv420p",
                "-fps_mode",
                "cfr",
                "-r",
                fps,
            ]
        )
        if audio:
            command.extend(["-c:a", "aac", "-ar", "48000", "-ac", "2"])
        else:
            command.append("-an")
        command.extend(
            [
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                "-threads",
                str(threads),
                "-fs",
                str(limit),
                str(output),
            ]
        )
        return _run_process(
            "render_story_edit",
            command,
            timeout_seconds=self.settings.media_render_timeout_seconds,
            output_limit_bytes=self.settings.media_max_tool_output_bytes,
        )
