"""Validated single-pass FFmpeg execution for StoryRenderPlan/v1."""

from __future__ import annotations

import json
import re
import shutil
import statistics
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from coframe_backend.config import Settings
from coframe_backend.db.models import MediaAsset, MediaMetadata
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.control import stage
from coframe_backend.media.derivative_engine import frame_times, selected
from coframe_backend.media.errors import MediaError
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.storage import MediaStorage, sha256_file
from coframe_backend.media.validation import MediaValidation
from coframe_contracts.edit import RenderValidation
from coframe_contracts.media import MediaProbeResult
from coframe_contracts.story_render import StoryRenderPlan
from coframe_contracts.task import TaskStage

STORY_RENDER_ENGINE_VERSION = "coframe.story-render/v2.1"


@dataclass(frozen=True, slots=True)
class StoryRenderSource:
    asset: MediaAsset
    path: Path
    metadata: MediaProbeResult


def _seconds(value_us: int) -> str:
    return f"{value_us / 1_000_000:.9f}"


def _video_filter(
    plan: StoryRenderPlan,
    clip_index: int,
    source: StoryRenderSource,
) -> str:
    clip = plan.clips[clip_index]
    profile = plan.output
    video = next(
        (
            row
            for row in source.metadata.video_streams
            if row.stream_index == clip.video_stream_index
        ),
        None,
    )
    origin_us = (video.start_time_us if video is not None else 0) or 0
    preset = clip.filter_preset
    if preset == "WARM":
        color = (
            "eq=contrast=1.08:saturation=1.15:gamma=0.98,"
            "colorbalance=rs=0.07:gs=0.015:bs=-0.045:"
            "rm=0.025:bm=-0.020"
        )
    elif preset == "COOL":
        color = (
            "eq=contrast=1.06:saturation=0.93,"
            "colorbalance=rs=-0.045:gs=-0.005:bs=0.065:"
            "rm=-0.020:bm=0.030"
        )
    elif preset == "MONO":
        color = "hue=s=0,eq=contrast=1.14:gamma=0.98"
    else:
        color = "eq=contrast=1.045:saturation=1.035,unsharp=5:5:0.25:3:3:0"
    clip_frames = clip.output_end_frame - clip.output_start_frame
    filters = [
        (
            f"trim=start={_seconds(origin_us + clip.source_start_us)}:"
            f"end={_seconds(origin_us + clip.source_end_us)},"
            "setpts=PTS-STARTPTS"
        ),
        (
            f"fps=fps={profile.fps_numerator}/{profile.fps_denominator}:"
            "start_time=0:eof_action=pass:round=near"
        ),
        "tpad=stop_mode=clone:stop_duration=1",
        f"trim=end_frame={clip_frames}",
        f"setpts=N*{profile.fps_denominator}/({profile.fps_numerator}*TB)",
        f"settb=expr=1/{profile.fps_numerator}",
        "scale=w='trunc(iw*sar/2)*2':h=ih,setsar=1",
        (
            f"scale=w={profile.width}:h={profile.height}:"
            "force_original_aspect_ratio=decrease:force_divisible_by=2"
        ),
        (f"pad={profile.width}:{profile.height}:(ow-iw)/2:(oh-ih)/2:color=black"),
    ]
    if clip.motion_effect != "NONE":
        denominator = max(1, clip_frames - 1)
        zoom = (
            f"1+0.055*on/{denominator}"
            if clip.motion_effect == "PUSH_IN"
            else f"1.055-0.055*on/{denominator}"
        )
        filters.append(
            f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d=1:s={profile.width}x{profile.height}:"
            f"fps={profile.fps_numerator}/{profile.fps_denominator}"
        )
        filters.append(
            f"trim=end_frame={clip_frames},"
            f"setpts=N*{profile.fps_denominator}/({profile.fps_numerator}*TB),"
            f"settb=expr=1/{profile.fps_numerator}"
        )
    filters.append(color)
    if clip.fade_in_frames:
        fade_in_duration_us = round(
            clip.fade_in_frames * 1_000_000 * profile.fps_denominator / profile.fps_numerator
        )
        filters.append(f"fade=t=in:st=0:d={_seconds(fade_in_duration_us)}")
    if clip.fade_out_frames:
        fade_out_duration_us = round(
            clip.fade_out_frames * 1_000_000 * profile.fps_denominator / profile.fps_numerator
        )
        fade_start = max(
            0,
            (clip.output_end_us - clip.output_start_us) - fade_out_duration_us,
        )
        filters.append(f"fade=t=out:st={_seconds(fade_start)}:d={_seconds(fade_out_duration_us)}")
    filters.extend(["setsar=1", "format=yuv420p"])
    return ",".join(filters)


def _audio_clip_filter(
    plan: StoryRenderPlan,
    clip_index: int,
    source: StoryRenderSource,
) -> tuple[str, bool]:
    clip = plan.clips[clip_index]
    duration_us = clip.output_end_us - clip.output_start_us
    duration_seconds = _seconds(duration_us)
    silence = f"anullsrc=r=48000:cl=stereo,atrim=duration={duration_seconds},asetpts=PTS-STARTPTS"
    if not clip.preserve_original_audio or clip.audio_stream_index is None:
        return silence, False
    audio = next(
        (
            row
            for row in source.metadata.audio_streams
            if row.stream_index == clip.audio_stream_index
        ),
        None,
    )
    if audio is None:
        return silence, False
    video = next(
        (
            row
            for row in source.metadata.video_streams
            if row.stream_index == clip.video_stream_index
        ),
        None,
    )
    origin_us = (video.start_time_us if video is not None else 0) or 0
    audio_origin_us = audio.start_time_us if audio.start_time_us is not None else origin_us
    common_start = origin_us + clip.source_start_us
    common_end = origin_us + clip.source_end_us
    audio_start = common_start - audio_origin_us
    audio_end = common_end - audio_origin_us
    lead_us = max(0, -audio_start)
    trim_start = max(0, audio_start)
    trim_end = max(trim_start + 1, audio_end)
    filters = [
        f"atrim=start={_seconds(trim_start)}:end={_seconds(trim_end)}",
        "asetpts=PTS-STARTPTS",
        "aresample=48000",
        "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo",
    ]
    if lead_us:
        filters.append(f"adelay={round(lead_us / 1000)}:all=1")
    if clip.source_volume_millibels:
        filters.append(f"volume={clip.source_volume_millibels / 1000:.3f}dB")
    if clip.fade_in_frames:
        fade_in_duration_us = round(
            clip.fade_in_frames
            * 1_000_000
            * plan.output.fps_denominator
            / plan.output.fps_numerator
        )
        filters.append(f"afade=t=in:st=0:d={_seconds(fade_in_duration_us)}")
    if clip.fade_out_frames:
        fade_out_duration_us = round(
            clip.fade_out_frames
            * 1_000_000
            * plan.output.fps_denominator
            / plan.output.fps_numerator
        )
        filters.append(
            f"afade=t=out:st={_seconds(max(0, duration_us - fade_out_duration_us))}:"
            f"d={_seconds(fade_out_duration_us)}"
        )
    filters.extend(
        [
            f"apad=pad_dur={duration_seconds}",
            f"atrim=duration={duration_seconds}",
            "asetpts=PTS-STARTPTS",
        ]
    )
    return ",".join(filters), True


def _ass_time(value_us: int) -> str:
    total_centiseconds = max(0, round(value_us / 10_000))
    hours, remainder = divmod(total_centiseconds, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    seconds, centiseconds = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


def write_subtitles(
    plan: StoryRenderPlan,
    path: Path,
    *,
    font_name: str,
) -> None:
    portrait = plan.output.height > plan.output.width
    font_size = 64 if portrait else 42
    margin_v = 120 if portrait else 54
    format_line = (
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding"
    )
    style_line = (
        f"Style: Default,{font_name},{font_size},&H00FFFFFF,&H00FFFFFF,"
        "&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,60,60,"
        f"{margin_v},1"
    )
    title_size = 72 if portrait else 58
    chapter_size = 54 if portrait else 38
    closing_size = 64 if portrait else 46
    style_lines = (
        f"{style_line}\n"
        f"Style: Title,{font_name},{title_size},&H00FFFFFF,&H00FFFFFF,"
        "&H00101B20,&H78000000,-1,0,0,0,100,100,1,0,1,4,1,8,70,70,90,1\n"
        f"Style: Chapter,{font_name},{chapter_size},&H00FFFFFF,&H00FFFFFF,"
        "&H00101B20,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,7,60,60,54,1\n"
        f"Style: Closing,{font_name},{closing_size},&H00FFFFFF,&H00FFFFFF,"
        "&H00101B20,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,2,70,70,150,1"
    )
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {plan.output.width}\n"
        f"PlayResY: {plan.output.height}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        f"{format_line}\n"
        f"{style_lines}\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    dialogue: list[tuple[int, str]] = []

    def safe_text(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace("{", chr(0xFF5B))
            .replace("}", chr(0xFF5D))
            .replace("\r", "")
            .replace("\n", "\\N")
        )

    for subtitle in plan.subtitles:
        text = safe_text(subtitle.text)
        if subtitle.requires_confirmation:
            text = "{\\i1}待确认: " + text + "{\\i0}"
        dialogue.append(
            (
                subtitle.output_start_us,
                "Dialogue: 0,"
                f"{_ass_time(subtitle.output_start_us)},"
                f"{_ass_time(subtitle.output_end_us)},"
                "Default,,0,0,0,,"
                f"{text}",
            )
        )
    for overlay in plan.text_overlays:
        dialogue.append(
            (
                overlay.output_start_us,
                "Dialogue: 1,"
                f"{_ass_time(overlay.output_start_us)},"
                f"{_ass_time(overlay.output_end_us)},"
                f"{overlay.style.title()},,0,0,0,,"
                f"{safe_text(overlay.text)}",
            )
        )
    ordered_dialogue = [row[1] for row in sorted(dialogue, key=lambda row: row[0])]
    path.write_text(header + "\n".join(ordered_dialogue) + "\n", encoding="utf-8")


def _filter_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace(":", "\\:")


def run_media_diagnostic(
    runner: MediaToolRunner,
    path: Path,
    media_filter: str,
    *,
    audio: bool = False,
) -> str:
    execution = runner.quality_diagnostic(path, media_filter, audio=audio)
    if execution.timed_out or execution.exit_code != 0:
        raise MediaError(
            code="STORY_RENDER_QUALITY_DIAGNOSTIC_FAILED",
            message="Rendered Story media quality diagnostic failed",
        )
    return execution.stderr


class StoryRenderEngine:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        *,
        runner: MediaToolRunner | None = None,
        storage: MediaStorage | None = None,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(engine)
        self.runner = runner or MediaToolRunner(settings)
        self.storage = storage or MediaStorage(settings)
        self.resolver = MediaSourceResolver(settings, self.storage)

    def resolve_sources(
        self,
        plan: StoryRenderPlan,
        *,
        session: Session,
        lock: bool,
    ) -> dict[UUID, StoryRenderSource]:
        asset_ids = list(
            dict.fromkeys(
                [
                    *(row.asset_id for row in plan.clips),
                    *(row.asset_id for row in plan.audio_tracks if row.asset_id is not None),
                ]
            )
        )
        resolved: dict[UUID, StoryRenderSource] = {}
        for asset_id in asset_ids:
            asset, path = self.resolver.resolve(session, asset_id, lock=lock)
            metadata_row = session.get(MediaMetadata, asset_id)
            if metadata_row is None:
                raise MediaError(
                    code="STORY_RENDER_METADATA_MISSING",
                    message="A Story render source has no validated metadata",
                )
            resolved[asset_id] = StoryRenderSource(
                asset=asset,
                path=path,
                metadata=MediaProbeResult.model_validate(metadata_row.metadata_json),
            )
        for clip in plan.clips:
            source = resolved[clip.asset_id]
            if source.asset.sha256.hex() != clip.source_sha256:
                raise MediaError(
                    code="STORY_RENDER_SOURCE_IDENTITY_CHANGED",
                    message="A Story render clip source changed after planning",
                )
            video = next(
                (
                    row
                    for row in source.metadata.video_streams
                    if row.stream_index == clip.video_stream_index
                ),
                None,
            )
            duration_us = (
                video.duration_us
                if video is not None and video.duration_us is not None
                else source.metadata.file.duration_us
            )
            if (
                video is None
                or video.attached_picture
                or duration_us is None
                or clip.source_end_us > duration_us
            ):
                raise MediaError(
                    code="STORY_RENDER_SOURCE_RANGE_INVALID",
                    message="A Story render clip source stream or range is invalid",
                )
        for track in plan.audio_tracks:
            if track.kind != "MUSIC":
                continue
            if track.asset_id is None or track.source_sha256 is None or track.stream_index is None:
                raise MediaError(
                    code="STORY_RENDER_MUSIC_IDENTITY_MISSING",
                    message="A Story render music track lacks an executable identity",
                )
            source = resolved[track.asset_id]
            if source.asset.sha256.hex() != track.source_sha256:
                raise MediaError(
                    code="STORY_RENDER_MUSIC_CHANGED",
                    message="A Story render music source changed after planning",
                )
            if not any(
                row.stream_index == track.stream_index for row in source.metadata.audio_streams
            ):
                raise MediaError(
                    code="STORY_RENDER_MUSIC_STREAM_MISSING",
                    message="A Story render music stream is unavailable",
                )
        return resolved

    def render(
        self,
        plan: StoryRenderPlan,
        sources: dict[UUID, StoryRenderSource],
        output: Path,
        *,
        work_dir: Path,
        limit: int,
    ) -> tuple[
        RenderValidation,
        dict[str, int],
        dict[str, object],
    ]:
        if (plan.subtitles or plan.text_overlays) and (
            self.settings.story_render_font is None
            or not self.settings.story_render_font.is_file()
            or not self.settings.story_render_font_license.strip()
        ):
            raise MediaError(
                code="STORY_RENDER_FONT_REQUIRED",
                message="Subtitles require a reviewed bundled font and declared license",
            )
        ordered_assets = list(
            dict.fromkeys(
                [
                    *(row.asset_id for row in plan.clips),
                    *(row.asset_id for row in plan.audio_tracks if row.asset_id is not None),
                ]
            )
        )
        input_index = {asset_id: index for index, asset_id in enumerate(ordered_assets)}
        paths = [sources[asset_id].path for asset_id in ordered_assets]
        looped = {
            input_index[row.asset_id]
            for row in plan.audio_tracks
            if row.kind == "MUSIC" and row.asset_id is not None and row.loop_source
        }
        audio_enabled = bool(plan.audio_tracks)
        graph: list[str] = []
        for index, clip in enumerate(plan.clips):
            source = sources[clip.asset_id]
            input_id = input_index[clip.asset_id]
            graph.append(
                f"[{input_id}:{clip.video_stream_index}]"
                f"{_video_filter(plan, index, source)}[v{index}]"
            )
            if audio_enabled:
                audio_filter, has_source_audio = _audio_clip_filter(plan, index, source)
                if has_source_audio:
                    graph.append(f"[{input_id}:{clip.audio_stream_index}]{audio_filter}[a{index}]")
                else:
                    graph.append(f"{audio_filter}[a{index}]")

        video_label = "v0"
        audio_label = "a0"
        for index in range(1, len(plan.clips)):
            transition = plan.transitions[index - 1]
            next_video = f"vx{index}"
            next_audio = f"ax{index}"
            if transition.kind == "HARD_CUT":
                graph.append(f"[{video_label}][v{index}]concat=n=2:v=1:a=0[vxraw{index}]")
                if audio_enabled:
                    graph.append(f"[{audio_label}][a{index}]concat=n=2:v=0:a=1[{next_audio}]")
            else:
                offset = _seconds(plan.clips[index - 1].output_end_us - transition.overlap_us)
                duration = _seconds(transition.overlap_us)
                graph.append(
                    f"[{video_label}][v{index}]xfade="
                    f"transition={transition.filter_name}:duration={duration}:"
                    f"offset={offset}[vxraw{index}]"
                )
                if audio_enabled:
                    graph.append(
                        f"[{audio_label}][a{index}]acrossfade="
                        f"d={duration}:c1=tri:c2=tri[{next_audio}]"
                    )
            graph.append(
                f"[vxraw{index}]fps=fps={plan.output.fps_numerator}/"
                f"{plan.output.fps_denominator}:start_time=0:round=near,"
                f"settb=expr=1/{plan.output.fps_numerator},"
                f"setpts=N*{plan.output.fps_denominator}/"
                f"({plan.output.fps_numerator}*TB)[{next_video}]"
            )
            video_label = next_video
            if audio_enabled:
                audio_label = next_audio

        graph.append(
            f"[{video_label}]trim=end_frame={plan.total_frames},"
            f"setpts=N*{plan.output.fps_denominator}/"
            f"({plan.output.fps_numerator}*TB),format=yuv420p[vbase]"
        )
        if plan.subtitles or plan.text_overlays:
            assert self.settings.story_render_font is not None
            ass_path = work_dir / "subtitles.ass"
            write_subtitles(plan, ass_path, font_name="Noto Sans CJK SC")
            font_dir = _filter_path(self.settings.story_render_font.parent)
            graph.append(
                f"[vbase]ass=filename='{_filter_path(ass_path)}':fontsdir='{font_dir}'[vout]"
            )
        else:
            graph.append("[vbase]null[vout]")

        music_tracks = [row for row in plan.audio_tracks if row.kind == "MUSIC"]
        if not audio_enabled:
            pass
        elif not music_tracks:
            graph.append(
                f"[{audio_label}]alimiter=limit=0.95,"
                "loudnorm=I=-16:LRA=9:TP=-1.5,aresample=48000[aout]"
            )
        else:
            if len(music_tracks) != 1:
                raise MediaError(
                    code="STORY_RENDER_MULTIPLE_MUSIC_UNSUPPORTED",
                    message="Phase 07 supports one mixed background music track",
                )
            music = music_tracks[0]
            if music.asset_id is None or music.stream_index is None or music.source_end_us is None:
                raise MediaError(
                    code="STORY_RENDER_MUSIC_IDENTITY_MISSING",
                    message="Background music has no executable source",
                )
            music_input = input_index[music.asset_id]
            music_duration = _seconds(music.output_end_us - music.output_start_us)
            music_fade_out_start = max(
                0,
                music.output_end_us - music.output_start_us - music.fade_out_us,
            )
            music_end = "" if music.loop_source else f":end={_seconds(music.source_end_us)}"
            graph.append(
                f"[{music_input}:{music.stream_index}]"
                f"atrim=start={_seconds(music.source_start_us)}{music_end},"
                "asetpts=PTS-STARTPTS,"
                "aresample=48000,"
                "aformat=sample_fmts=fltp:sample_rates=48000:"
                "channel_layouts=stereo,"
                f"volume={music.volume_millibels / 1000:.3f}dB,"
                f"afade=t=in:st=0:d={_seconds(music.fade_in_us)},"
                f"afade=t=out:st={_seconds(music_fade_out_start)}:"
                f"d={_seconds(music.fade_out_us)},"
                f"apad=pad_dur={music_duration},"
                f"atrim=duration={music_duration},asetpts=PTS-STARTPTS[music]"
            )
            if music.duck_under_speech:
                graph.append(f"[{audio_label}]asplit=2[origmix][origside]")
                graph.append(
                    "[music][origside]sidechaincompress="
                    "threshold=0.03:ratio=8:attack=20:release=300[musicduck]"
                )
                graph.append(
                    "[origmix][musicduck]amix=inputs=2:duration=first:normalize=0,"
                    "alimiter=limit=0.95,loudnorm=I=-16:LRA=9:TP=-1.5,"
                    "aresample=48000[aout]"
                )
            else:
                graph.append(
                    f"[{audio_label}][music]amix=inputs=2:duration=first:"
                    "normalize=0,alimiter=limit=0.95,"
                    "loudnorm=I=-16:LRA=9:TP=-1.5,aresample=48000[aout]"
                )

        stage(TaskStage.FFMPEG)
        execution = self.runner.render_story_edit(
            paths,
            looped,
            output,
            ";".join(graph),
            threads=plan.output.threads,
            quality=plan.output.quality,
            fps=f"{plan.output.fps_numerator}/{plan.output.fps_denominator}",
            audio=audio_enabled,
            limit=limit,
        )
        if execution.timed_out or execution.exit_code != 0 or execution.stderr_truncated:
            stderr = execution.stderr
            for path in paths:
                stderr = stderr.replace(str(path), "<media-file>")
            stderr = stderr.replace(str(output), "<render-output>")
            raise MediaError(
                code="STORY_RENDER_TOOL_FAILED",
                message="FFmpeg could not render the validated Story plan",
                details={
                    "exit_code": execution.exit_code,
                    "timed_out": execution.timed_out,
                    "stderr_summary": stderr[-2000:],
                },
            )
        stage(TaskStage.OUTPUT_VALIDATION)
        if not output.is_file() or output.stat().st_size <= 0 or output.stat().st_size >= limit:
            raise MediaError(
                code="STORY_RENDER_FILE_SIZE_INVALID",
                message="Rendered Story MP4 size is invalid",
            )
        digest = sha256_file(output)
        probe = MediaProbe(self.runner, self.settings).probe(
            output,
            sha256=digest,
            size_bytes=output.stat().st_size,
        )
        video = selected(probe)
        errors: list[str] = []
        if video.codec_name != "h264":
            errors.append("VIDEO_CODEC_MISMATCH")
        if video.pixel_format != "yuv420p":
            errors.append("PIXEL_FORMAT_MISMATCH")
        if (video.display_width, video.display_height) != (
            plan.output.width,
            plan.output.height,
        ):
            errors.append("OUTPUT_CANVAS_MISMATCH")
        if video.rotation_degrees != 0:
            errors.append("OUTPUT_ROTATION_NOT_NORMALIZED")
        full = MediaValidation(self.runner).validate(output, probe)
        if not full.video_decoded:
            errors.append("VIDEO_DECODE_FAILED")
        has_audio = bool(plan.audio_tracks)
        audio_probe = probe.audio_streams[0] if probe.audio_streams else None
        if has_audio:
            if not full.audio_decoded:
                errors.append("AUDIO_DECODE_FAILED")
            if (
                audio_probe is None
                or audio_probe.codec_name != "aac"
                or audio_probe.sample_rate_hz != 48000
                or audio_probe.channels != 2
            ):
                errors.append("AUDIO_FORMAT_MISMATCH")
        elif probe.audio_streams:
            errors.append("UNEXPECTED_AUDIO_STREAM")
        _, output_times = frame_times(self.runner, output, video)
        if len(output_times) != plan.total_frames:
            errors.append("OUTPUT_FRAME_COUNT_MISMATCH")
        expected_audio_samples = (
            round(
                plan.total_frames * plan.output.fps_denominator * 48_000 / plan.output.fps_numerator
            )
            if has_audio
            else None
        )
        sample_count = self._audio_sample_count(output) if has_audio else None
        if (
            sample_count is not None
            and expected_audio_samples is not None
            and abs(sample_count - expected_audio_samples) > 4096
        ):
            errors.append("AUDIO_SAMPLE_COUNT_DRIFT")
        actual_duration_us = round(
            plan.total_frames * plan.output.fps_denominator * 1_000_000 / plan.output.fps_numerator
        )
        validation = RenderValidation(
            status="FAILED" if errors else "FULLY_VALIDATED",
            file_exists=True,
            file_size_valid=True,
            sha256=digest,
            full_video_decode=full.video_decoded,
            full_audio_decode=full.audio_decoded if has_audio else not probe.audio_streams,
            output_width=video.display_width,
            output_height=video.display_height,
            output_frame_count=len(output_times),
            expected_frame_count=plan.total_frames,
            output_duration_us=actual_duration_us,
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
                code="STORY_RENDER_VALIDATION_FAILED",
                message="Rendered Story MP4 failed hard validation",
                details={"validation": validation.model_dump(mode="json")},
            )
        quality = self._quality_review(plan, output)
        return (
            validation,
            {
                "ffmpeg_render_ms": execution.duration_ms,
                "input_count": len(paths),
                "graph_chars": len(";".join(graph)),
                "quantization_error_us": plan.quantization_error_us,
            },
            quality,
        )

    def _quality_review(
        self,
        plan: StoryRenderPlan,
        output: Path,
    ) -> dict[str, object]:
        clip_durations = [row.output_end_us - row.output_start_us for row in plan.clips]
        ultra_short = sum(duration < 1_200_000 for duration in clip_durations)
        black = run_media_diagnostic(
            self.runner,
            output,
            "blackdetect=d=0.25:pix_th=0.08",
        )
        freeze = run_media_diagnostic(
            self.runner,
            output,
            "freezedetect=n=0.002:d=0.4",
        )
        volume = run_media_diagnostic(
            self.runner,
            output,
            "volumedetect",
            audio=True,
        )
        black_durations = [
            float(end) - float(start)
            for start, end in re.findall(
                r"black_start:([0-9.]+)\s+black_end:([0-9.]+)",
                black,
            )
        ]
        freezes = re.findall(
            r"freeze_start:\s*([0-9.]+).*?freeze_duration:\s*([0-9.]+)",
            freeze,
            flags=re.DOTALL,
        )
        mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", volume)
        max_match = re.search(r"max_volume:\s*(-?[0-9.]+) dB", volume)
        flags: list[str] = []
        if ultra_short / max(1, len(clip_durations)) > 0.20:
            flags.append("EXCESSIVE_ULTRA_SHORT_CLIPS")
        if sum(black_durations) > 0.15:
            flags.append("UNEXPECTED_BLACK_INTERVALS")
        if any(float(duration) >= 0.60 for _start, duration in freezes):
            flags.append("LONG_FREEZE_DETECTED")
        if mean_match and float(mean_match.group(1)) < -30:
            flags.append("AUDIO_MEAN_TOO_LOW")
        if max_match and float(max_match.group(1)) > -0.2:
            flags.append("AUDIO_NEAR_CLIPPING")
        transition_counts = Counter(row.kind for row in plan.transitions)
        motion_counts = Counter(row.motion_effect for row in plan.clips)
        beat_counts = Counter(overlay.narrative_beat for overlay in plan.text_overlays)
        return {
            "schema_version": "coframe.story-render-quality/v1",
            "status": "PASS" if not flags else "WARN",
            "flags": flags,
            "clip_count": len(clip_durations),
            "minimum_clip_duration_us": min(clip_durations),
            "median_clip_duration_us": round(statistics.median(clip_durations)),
            "maximum_clip_duration_us": max(clip_durations),
            "ultra_short_clip_count": ultra_short,
            "ultra_short_ratio": round(ultra_short / max(1, len(clip_durations)), 6),
            "transition_counts": dict(sorted(transition_counts.items())),
            "motion_effect_counts": dict(sorted(motion_counts.items())),
            "story_beat_counts": dict(sorted(beat_counts.items())),
            "text_overlay_count": len(plan.text_overlays),
            "black_interval_seconds": black_durations,
            "freeze_intervals": freezes,
            "mean_volume_db": float(mean_match.group(1)) if mean_match else None,
            "max_volume_db": float(max_match.group(1)) if max_match else None,
            "automatic_user_satisfaction_claim": False,
            "manual_visual_review_required": True,
        }

    def _audio_sample_count(self, path: Path) -> int:
        from coframe_backend.media.derivative_engine import checked

        data = json.loads(checked(self.runner.audio_frame_samples(path)).stdout)
        frames = data.get("frames")
        if not isinstance(frames, list):
            raise MediaError(
                code="STORY_RENDER_AUDIO_VALIDATION_FAILED",
                message="Rendered Story audio frames are unavailable",
            )
        return sum(int(frame.get("nb_samples", 0)) for frame in frames if isinstance(frame, dict))

    def available_disk_limit(self) -> int:
        return min(
            self.settings.media_max_file_bytes,
            self.settings.media_quota_gib * 1024**3 - self.storage.used_bytes(),
            shutil.disk_usage(self.storage.root).free - self.settings.media_min_free_gib * 1024**3,
        )


__all__ = [
    "STORY_RENDER_ENGINE_VERSION",
    "StoryRenderEngine",
    "StoryRenderSource",
    "write_subtitles",
]
