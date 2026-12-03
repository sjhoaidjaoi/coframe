"""Single-pass FFmpeg rendering and hard output validation for edit plans."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from coframe_backend.db.models import MediaAsset
from coframe_backend.media.control import stage
from coframe_backend.media.derivative_engine import checked, frame_times, selected
from coframe_backend.media.edit_validator import ValidatedEditPlan
from coframe_backend.media.errors import MediaError
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.timeline import PlannedClip, SourceFrameTimeline
from coframe_backend.media.validation import MediaValidation
from coframe_contracts.edit import RenderValidation
from coframe_contracts.media import MediaProbeResult
from coframe_contracts.task import TaskStage
from coframe_contracts.time import TimeBase, ticks_to_us

RENDER_ENGINE_VERSION = "coframe.edit-render/v1"


def first_frame_absolute_us(source: SourceFrameTimeline) -> int:
    if source.probe.time_base is None:
        raise MediaError(code="INVALID_TIME_BASE", message="Video time base is unavailable")
    return ticks_to_us(
        source.pts[0],
        TimeBase(source.probe.time_base.numerator, source.probe.time_base.denominator),
    )


def _video_filter(clip: PlannedClip, validated: ValidatedEditPlan) -> str:
    output = validated.plan.output
    output_frames = clip.output_end_frame - clip.output_start_frame
    first_index = clip.selected_source_indices[0]
    last_index = clip.selected_source_indices[-1]
    return (
        f"select='between(n\\,{first_index}\\,{last_index})',"
        "setpts=PTS-STARTPTS,"
        f"fps=fps={output.fps_numerator}/{output.fps_denominator}:"
        "start_time=0:eof_action=pass:round=near,"
        "tpad=stop_mode=clone:stop_duration=1,"
        f"trim=end_frame={output_frames},"
        f"setpts=N*{output.fps_denominator}/({output.fps_numerator}*TB),"
        "scale=w='trunc(iw*sar/2)*2':h=ih,setsar=1,"
        f"scale=w={output.width}:h={output.height}:"
        "force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"pad={output.width}:{output.height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        "setsar=1,format=yuv420p"
    )


def _audio_filter(
    clip: PlannedClip,
    validated: ValidatedEditPlan,
    metadata: MediaProbeResult,
) -> tuple[str, str, int]:
    output = validated.plan.output
    duration_us = round(
        (clip.output_end_frame - clip.output_start_frame)
        * output.fps_denominator
        * 1_000_000
        / output.fps_numerator
    )
    duration_seconds = f"{duration_us / 1_000_000:.9f}"
    if validated.plan.audio_policy == "NONE" or not clip.specification.preserve_original_audio:
        mode = "NONE" if validated.plan.audio_policy == "NONE" else "SILENCE_DISABLED"
        return (
            f"anullsrc=r=48000:cl=stereo,atrim=duration={duration_seconds},asetpts=PTS-STARTPTS",
            mode,
            0,
        )
    if clip.specification.audio_stream_index is None:
        return (
            f"anullsrc=r=48000:cl=stereo,atrim=duration={duration_seconds},asetpts=PTS-STARTPTS",
            "SILENCE_MISSING",
            0,
        )
    audio = next(
        (
            item
            for item in metadata.audio_streams
            if item.stream_index == clip.specification.audio_stream_index
        ),
        None,
    )
    if audio is None:
        return (
            f"anullsrc=r=48000:cl=stereo,atrim=duration={duration_seconds},asetpts=PTS-STARTPTS",
            "SILENCE_MISSING",
            0,
        )

    absolute_start = first_frame_absolute_us(clip.source) + clip.specification.source_range.start_us
    absolute_end = first_frame_absolute_us(clip.source) + clip.specification.source_range.end_us
    delay_us = (
        max(0, (audio.start_time_us or 0) - absolute_start)
        if audio.start_time_us is not None
        else 0
    )
    filters = [
        f"atrim=start={absolute_start / 1_000_000:.9f}:end={absolute_end / 1_000_000:.9f}",
        "asetpts=PTS-STARTPTS",
        "aresample=48000",
        "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo",
    ]
    if clip.specification.volume_millibels:
        filters.append(f"volume={clip.specification.volume_millibels / 1000:.3f}dB")
    if delay_us:
        filters.append(f"adelay=delays={round(delay_us / 1000)}:all=1")
    filters.extend(
        [
            f"apad=pad_dur={duration_seconds}",
            f"atrim=duration={duration_seconds}",
            "asetpts=PTS-STARTPTS",
        ]
    )
    return ",".join(filters), "SOURCE_ORIGINAL", delay_us


def build_render_graph(
    validated: ValidatedEditPlan,
    planned: list[PlannedClip],
    sources: Mapping[str, tuple[MediaAsset, Path, MediaProbeResult, SourceFrameTimeline]],
) -> tuple[list[Path], str, bool, list[tuple[str, int, int]]]:
    ordered_assets = list(dict.fromkeys(clip.specification.asset_id for clip in planned))
    input_index = {str(asset_id): index for index, asset_id in enumerate(ordered_assets)}
    paths = [sources[str(asset_id)][1] for asset_id in ordered_assets]
    audio = validated.plan.audio_policy != "NONE"
    graph_parts: list[str] = []
    concat_inputs: list[str] = []
    audio_modes: list[tuple[str, int, int]] = []
    for index, clip in enumerate(planned):
        input_id = input_index[str(clip.specification.asset_id)]
        metadata = sources[str(clip.specification.asset_id)][2]
        graph_parts.append(
            f"[{input_id}:{clip.specification.video_stream_index}]"
            f"{_video_filter(clip, validated)}[v{index}]"
        )
        concat_inputs.append(f"[v{index}]")
        if audio:
            audio_filter, mode, delay = _audio_filter(clip, validated, metadata)
            if mode == "SOURCE_ORIGINAL":
                graph_parts.append(
                    f"[{input_id}:{clip.specification.audio_stream_index}]{audio_filter}[a{index}]"
                )
            else:
                graph_parts.append(f"{audio_filter}[a{index}]")
            concat_inputs.append(f"[a{index}]")
            audio_modes.append((mode, delay, index))
    graph_parts.append(
        "".join(concat_inputs)
        + f"concat=n={len(planned)}:v=1:a={1 if audio else 0}"
        + ("[vout][aout]" if audio else "[vout]")
    )
    return paths, ";".join(graph_parts), audio, audio_modes


def _audio_sample_count(runner: MediaToolRunner, path: Path) -> int:
    data = json.loads(
        checked(
            runner.audio_frame_samples(path),
        ).stdout
    )
    frames = data.get("frames")
    if not isinstance(frames, list):
        raise MediaError(code="AUDIO_VALIDATION_FAILED", message="Audio frames are unavailable")
    return sum(int(frame.get("nb_samples", 0)) for frame in frames if isinstance(frame, dict))


def render_and_validate(
    runner: MediaToolRunner,
    validated: ValidatedEditPlan,
    planned: list[PlannedClip],
    sources: Mapping[str, tuple[MediaAsset, Path, MediaProbeResult, SourceFrameTimeline]],
    output: Path,
    limit: int,
) -> tuple[RenderValidation, int]:
    paths, graph, audio, _ = build_render_graph(validated, planned, sources)
    profile = validated.plan.output
    stage(TaskStage.FFMPEG, expected_us=planned[-1].planned_output_end_us)
    execution = runner.render_edit(
        paths,
        output,
        graph,
        threads=profile.threads,
        quality=profile.quality,
        fps=f"{profile.fps_numerator}/{profile.fps_denominator}",
        audio=audio,
        limit=limit,
    )
    if execution.timed_out or execution.exit_code != 0 or execution.stderr_truncated:
        stderr = execution.stderr
        for path in paths:
            stderr = stderr.replace(str(path), "<media-file>")
        stderr = stderr.replace(str(output), "<render-output>")
        raise MediaError(
            code="RENDER_TOOL_FAILED",
            message="FFmpeg could not render the validated edit plan",
            details={
                "exit_code": execution.exit_code,
                "timed_out": execution.timed_out,
                "stderr_summary": stderr[-2000:],
            },
        )
    stage(TaskStage.OUTPUT_VALIDATION)
    if not output.is_file() or output.stat().st_size <= 0 or output.stat().st_size >= limit:
        raise MediaError(code="RENDER_FILE_SIZE_INVALID", message="Rendered MP4 size is invalid")
    digest = sha256_file(output)
    probe = MediaProbe(runner, runner.settings).probe(
        output,
        sha256=digest,
        size_bytes=output.stat().st_size,
    )
    video = selected(probe)
    expected_frames = planned[-1].output_end_frame
    errors: list[str] = []
    if video.codec_name != "h264":
        errors.append("VIDEO_CODEC_MISMATCH")
    if video.pixel_format != "yuv420p":
        errors.append("PIXEL_FORMAT_MISMATCH")
    if (video.display_width, video.display_height) != (profile.width, profile.height):
        errors.append("OUTPUT_CANVAS_MISMATCH")
    if video.rotation_degrees != 0:
        errors.append("OUTPUT_ROTATION_NOT_NORMALIZED")
    validation_result = MediaValidation(runner).validate(output, probe)
    if not validation_result.video_decoded:
        errors.append("VIDEO_DECODE_FAILED")
    if audio and not validation_result.audio_decoded:
        errors.append("AUDIO_DECODE_FAILED")
    if audio and len(probe.audio_streams) != 1:
        errors.append("AUDIO_STREAM_COUNT_MISMATCH")
    audio_probe = probe.audio_streams[0] if probe.audio_streams else None
    if audio:
        if (
            audio_probe is None
            or audio_probe.codec_name != "aac"
            or audio_probe.sample_rate_hz != 48000
            or audio_probe.channels != 2
        ):
            errors.append("AUDIO_FORMAT_MISMATCH")
    elif probe.audio_streams:
        errors.append("UNEXPECTED_AUDIO_STREAM")
    _out_pts, out_times = frame_times(runner, output, video)
    if len(out_times) != expected_frames:
        errors.append("OUTPUT_FRAME_COUNT_MISMATCH")
    expected_audio_samples = round(output_duration_seconds(validated) * 48000) if audio else None
    sample_count = _audio_sample_count(runner, output) if audio else None
    if (
        audio
        and sample_count is not None
        and expected_audio_samples is not None
        and abs(sample_count - expected_audio_samples) > 4096
    ):
        errors.append("AUDIO_SAMPLE_COUNT_DRIFT")

    result = RenderValidation(
        status="FAILED" if errors else "FULLY_VALIDATED",
        file_exists=True,
        file_size_valid=True,
        sha256=digest,
        full_video_decode=validation_result.video_decoded,
        full_audio_decode=validation_result.audio_decoded if audio else not probe.audio_streams,
        output_width=video.display_width,
        output_height=video.display_height,
        output_frame_count=len(out_times),
        expected_frame_count=expected_frames,
        output_duration_us=video.duration_us or 0,
        video_codec=video.codec_name,
        pixel_format=video.pixel_format or "UNKNOWN",
        audio_codec=audio_probe.codec_name if audio_probe else None,
        audio_sample_rate_hz=audio_probe.sample_rate_hz if audio_probe else None,
        audio_channels=audio_probe.channels if audio_probe else None,
        audio_sample_count=sample_count,
        expected_audio_sample_count=expected_audio_samples,
        errors=errors,
    )
    if errors:
        raise MediaError(
            code="RENDER_VALIDATION_FAILED",
            message="Rendered MP4 failed one or more hard validation checks",
            details={"validation": result.model_dump(mode="json")},
        )
    return result, execution.duration_ms


def output_duration_seconds(validated: ValidatedEditPlan) -> float:
    output = validated.plan.output
    canonical_frames = round(
        validated.plan.total_duration_us
        * output.fps_numerator
        / (output.fps_denominator * 1_000_000)
    )
    return canonical_frames * output.fps_denominator / output.fps_numerator
