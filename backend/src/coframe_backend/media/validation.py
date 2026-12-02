"""FFmpeg full-stream decode validation."""

from __future__ import annotations

from pathlib import Path

from coframe_backend.media.runner import MediaToolRunner, ToolExecution
from coframe_contracts.media import (
    MediaProbeResult,
    MediaValidationResult,
    StreamDecodeResult,
)


def _safe_stderr(execution: ToolExecution, path: Path) -> str:
    text = execution.stderr.strip().replace(str(path), "<media-file>")
    if execution.stderr_truncated:
        text = f"{text}\n[stderr truncated]".strip()
    return text[:1000]


class MediaValidation:
    """Decode every supported editable stream with bounded output and timeout."""

    def __init__(self, runner: MediaToolRunner) -> None:
        self.runner = runner

    def validate(self, path: Path, probe: MediaProbeResult) -> MediaValidationResult:
        stream_results: list[StreamDecodeResult] = []
        errors: list[str] = []
        total_duration = 0

        video = self.runner.decode_stream(path, probe.selected_video_stream_index)
        total_duration += video.duration_ms
        stream_results.append(
            StreamDecodeResult(
                stream_type="VIDEO",
                stream_index=probe.selected_video_stream_index,
                exit_code=video.exit_code if video.exit_code is not None else -1,
                duration_ms=video.duration_ms,
                timed_out=video.timed_out,
                stderr_summary=_safe_stderr(video, path),
            )
        )
        if video.timed_out:
            errors.append("VIDEO_DECODE_TIMEOUT")
        elif video.exit_code != 0 or video.stderr_truncated:
            errors.append("VIDEO_DECODE_FAILED")

        for audio in probe.audio_streams:
            result = self.runner.decode_stream(path, audio.stream_index)
            total_duration += result.duration_ms
            stream_results.append(
                StreamDecodeResult(
                    stream_type="AUDIO",
                    stream_index=audio.stream_index,
                    exit_code=result.exit_code if result.exit_code is not None else -1,
                    duration_ms=result.duration_ms,
                    timed_out=result.timed_out,
                    stderr_summary=_safe_stderr(result, path),
                )
            )
            if result.timed_out:
                errors.append(f"AUDIO_DECODE_TIMEOUT:{audio.stream_index}")
            elif result.exit_code != 0 or result.stderr_truncated:
                errors.append(f"AUDIO_DECODE_FAILED:{audio.stream_index}")

        video_decoded = not any(
            item.stream_type == "VIDEO" and (item.exit_code != 0 or item.timed_out)
            for item in stream_results
        )
        audio_decoded = not any(
            item.stream_type == "AUDIO" and (item.exit_code != 0 or item.timed_out)
            for item in stream_results
        )
        return MediaValidationResult(
            status="FULLY_VALIDATED" if video_decoded and audio_decoded else "FAILED",
            video_decoded=video_decoded,
            audio_decoded=audio_decoded,
            streams=stream_results,
            total_duration_ms=total_duration,
            errors=errors,
        )
