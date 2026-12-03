"""Frame selection and CPU-only encoding through the locked media runner."""

from __future__ import annotations

import json
import re
import time
from bisect import bisect_right
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any

from coframe_backend.media.control import stage
from coframe_backend.media.errors import MediaError
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.runner import MediaToolRunner, ToolExecution
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.validation import MediaValidation
from coframe_contracts.derivative import DerivativeProfile
from coframe_contracts.media import MediaProbeResult, VideoStreamProbe
from coframe_contracts.task import TaskStage
from coframe_contracts.time import TimeBase, ticks_to_us

ENGINE_VERSION = "coframe.derivative/v1"


def require(ok: bool, code: str) -> None:
    if not ok:
        raise MediaError(code=code, message=code.replace("_", " ").capitalize())


def checked(run: ToolExecution) -> ToolExecution:
    require(not run.timed_out, "DERIVATIVE_TIMEOUT")
    require(
        run.exit_code == 0 and not run.stdout_truncated and not run.stderr_truncated,
        "DERIVATIVE_TOOL_FAILED",
    )
    return run


def dimensions(v: VideoStreamProbe, profile: DerivativeProfile) -> tuple[int, int]:
    require(v.rotation_degrees in (0, 90, -90, 180), "UNSUPPORTED_DISPLAY_TRANSFORM")
    for matrix in v.display_matrix:
        rows = re.findall(
            r"[0-9a-fA-F]{8}:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)", str(matrix.get("displaymatrix", ""))
        )
        require(len(rows) == 3, "UNSUPPORTED_DISPLAY_TRANSFORM")
        a, b, u, c, d, w, _, _, z = (int(n) for row in rows for n in row)
        canonical = {
            0: (65536, 0, 0, 65536),
            90: (0, -65536, 65536, 0),
            -90: (0, 65536, -65536, 0),
            180: (-65536, 0, 0, -65536),
        }
        require(
            (a, b, c, d) == canonical[v.rotation_degrees] and (u, w, z) == (0, 0, 1 << 30),
            "UNSUPPORTED_DISPLAY_TRANSFORM",
        )
    sar = v.sample_aspect_ratio
    ratio = Fraction(sar.numerator, sar.denominator) if sar and sar.numerator > 0 else Fraction(1)
    width, height = Fraction(v.coded_width) * ratio, Fraction(v.coded_height)
    if abs(v.rotation_degrees) == 90:
        width, height = height, width
    scale = min(Fraction(1), Fraction(profile.long_edge) / max(width, height))
    result = tuple(max(2, 2 * round(dim * scale / 2)) for dim in (width, height))
    require(result[0] * result[1] <= profile.max_pixels, "DERIVATIVE_PIXEL_LIMIT")
    require(
        abs(Fraction(result[0], result[1]) / (width / height) - 1) <= Fraction(3, 100),
        "DISPLAY_ASPECT_UNREPRESENTABLE",
    )
    return result[0], result[1]


def selected(probe: MediaProbeResult) -> VideoStreamProbe:
    return next(
        v for v in probe.video_streams if v.stream_index == probe.selected_video_stream_index
    )


def frame_times(
    runner: MediaToolRunner, path: Path, v: VideoStreamProbe
) -> tuple[list[int], list[int]]:
    require(v.time_base is not None, "VIDEO_TIME_BASE_UNKNOWN")
    assert v.time_base is not None
    data = json.loads(checked(runner.display_frames(path, v.stream_index)).stdout)
    frames = data.get("frames", [])
    require(0 < len(frames) <= runner.settings.media_max_frame_samples, "FRAME_TIMELINE_LIMIT")
    require(all("best_effort_timestamp" in f for f in frames), "FRAME_PTS_UNKNOWN")
    pts = [int(f["best_effort_timestamp"]) for f in frames]
    require(all(a < b for a, b in pairwise(pts)), "FRAME_PTS_AMBIGUOUS")
    base = TimeBase(v.time_base.numerator, v.time_base.denominator)
    return pts, [ticks_to_us(p - pts[0], base) for p in pts]


def generate(
    runner: MediaToolRunner,
    source: Path,
    output: Path,
    metadata: MediaProbeResult,
    p: DerivativeProfile,
    limit: int,
) -> dict[str, Any]:
    v = selected(metadata)
    require(
        v.hdr_status != "HDR" and v.color_transfer not in ("smpte2084", "arib-std-b67"),
        "HDR_DERIVATIVE_UNSUPPORTED",
    )
    # Some Dolby Vision and HDR10+ files have ambiguous stream-level colour tags.
    streams = json.loads(checked(runner.probe_metadata(source)).stdout)["streams"]
    stream = next(item for item in streams if item["index"] == v.stream_index)
    side = [
        str(item.get("side_data_type", "")).lower() for item in stream.get("side_data_list", [])
    ]
    require(
        not any(
            tag in item
            for item in side
            for tag in ("dovi", "dolby", "hdr", "mastering display", "content light")
        ),
        "HDR_DERIVATIVE_UNSUPPORTED",
    )
    require(
        v.color_primaries != "bt2020" and (v.bit_depth or 8) <= 8, "WIDE_GAMUT_PREVIEW_UNSUPPORTED"
    )
    width, height = dimensions(v, p)
    pts, times = frame_times(runner, source, v)
    duration = v.duration_us or metadata.file.duration_us
    require(duration is not None and duration > 0, "VIDEO_DURATION_UNKNOWN")
    assert duration is not None
    filters = f"scale={width}:{height},setsar=1"
    opts = ["-map_metadata", "-1", "-map_chapters", "-1", "-map", f"0:{v.stream_index}"]
    details: dict[str, Any] = {
        "schema_version": ENGINE_VERSION,
        "width": width,
        "height": height,
        "color_status": v.hdr_status,
    }
    if p.kind == "thumbnail":
        target = p.time_us if p.time_us is not None else min(duration // 10, 3_000_000)
        require(0 <= target < duration, "THUMBNAIL_TIME_OUTSIDE_VIDEO")
        index = bisect_right(times, target) - 1
        opts += [
            "-vf",
            f"select=eq(n\\,{index}),{filters}",
            "-frames:v",
            "1",
            "-an",
            "-c:v",
            "mjpeg",
            "-q:v",
            str(p.quality),
            "-f",
            "image2",
            "-update",
            "1",
        ]
        details.update(
            request_us=target,
            actual_us=times[index],
            error_us=times[index] - target,
            frame_pts=pts[index],
            first_pts=pts[0],
            source_time_base=v.time_base.model_dump() if v.time_base else None,
        )
    else:
        opts += [
            "-vf",
            filters,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            str(p.quality),
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            "filter",
            "-video_track_timescale",
            str(v.time_base.denominator if v.time_base else 90000),
        ]
        if metadata.audio_streams:
            audio = metadata.audio_streams[0]
            require(audio.channels in (1, 2), "AUDIO_LAYOUT_UNSUPPORTED")
            opts += ["-map", f"0:{audio.stream_index}", "-c:a", "aac", "-ar", "48000"]
        else:
            opts += ["-an"]
        opts += ["-movflags", "+faststart", "-f", "mp4"]
    stage(TaskStage.FFMPEG, expected_us=duration if p.kind == "proxy" else None)
    run = checked(runner.encode_derivative(source, output, opts, p.threads, limit))
    stage(TaskStage.OUTPUT_VALIDATION)
    details["encode_ms"] = run.duration_ms
    require(0 < output.stat().st_size < limit, "DERIVATIVE_SIZE_LIMIT")
    start = time.perf_counter()
    if p.kind == "thumbnail":
        stream = json.loads(checked(runner.probe_metadata(output)).stdout)["streams"][0]
        require(
            (stream["codec_name"], stream["width"], stream["height"]) == ("mjpeg", width, height),
            "THUMBNAIL_VALIDATION_FAILED",
        )
        checked(runner.decode_stream(output, 0))
    else:
        probe = MediaProbe(runner, runner.settings).probe(
            output, sha256=sha256_file(output), size_bytes=output.stat().st_size
        )
        out = selected(probe)
        require(
            out.codec_name == "h264"
            and out.pixel_format == "yuv420p"
            and (out.display_width, out.display_height) == (width, height)
            and out.rotation_degrees == 0,
            "PROXY_FORMAT_MISMATCH",
        )
        decoded = MediaValidation(runner).validate(output, probe)
        require(decoded.status == "FULLY_VALIDATED" and not decoded.errors, "PROXY_DECODE_FAILED")
        out_pts, out_times = frame_times(runner, output, out)
        require(len(out_times) == len(times), "PROXY_FRAME_COUNT_MISMATCH")
        errors = [b - a for a, b in zip(times, out_times, strict=True)]
        require(max(map(abs, errors)) <= 1000, "PROXY_PTS_DRIFT")
        duration_delta = (out.duration_us or 0) - duration
        require(abs(duration_delta) <= 50_000, "PROXY_DURATION_DRIFT")
        av: dict[str, Any] = {}
        require(
            len(probe.audio_streams) == min(1, len(metadata.audio_streams)), "PROXY_AUDIO_MISSING"
        )
        if probe.audio_streams:
            src, dst = metadata.audio_streams[0], probe.audio_streams[0]
            require(
                dst.codec_name == "aac"
                and dst.sample_rate_hz == 48000
                and dst.channels == src.channels,
                "PROXY_AUDIO_FORMAT",
            )
            offset = (
                (dst.start_time_us or 0)
                - (out.start_time_us or 0)
                - (src.start_time_us or 0)
                + (v.start_time_us or 0)
            )
            end_error = offset + (dst.duration_us or 0) - (src.duration_us or 0) - duration_delta
            require(max(abs(offset), abs(end_error)) <= 50_000, "PROXY_AUDIO_DRIFT")
            av = {"audio_start_error_us": offset, "audio_end_error_us": end_error}
        details.update(
            mapping={
                "version": "relative-display/v1",
                "source_first_pts": pts[0],
                "proxy_first_pts": out_pts[0],
                "source_time_base": v.time_base.model_dump() if v.time_base else None,
                "proxy_time_base": out.time_base.model_dump() if out.time_base else None,
                "policy": "VFR_PASSTHROUGH",
                "input_duration_us": duration,
                "output_duration_us": out.duration_us,
                "duration_delta_us": duration_delta,
                "frame_count": len(times),
                "first_error_us": errors[0],
                "middle_error_us": errors[len(times) // 2],
                "last_error_us": errors[-1],
                "max_error_us": max(map(abs, errors)),
                **av,
            },
            audio=[a.model_dump() for a in probe.audio_streams],
            video_codec=out.codec_name,
            pixel_format=out.pixel_format,
            rotation=out.rotation_degrees,
            decode_ms=decoded.total_duration_ms,
        )
    details["validation_ms"] = round((time.perf_counter() - start) * 1000)
    details["integrity"] = "FULLY_VALIDATED"
    return details
