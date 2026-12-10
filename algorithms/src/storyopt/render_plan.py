"""Build a frame-quantized executable Phase 07 plan from a StoryTimeline."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from coframe_contracts.edit import OutputProfile
from coframe_contracts.story_render import (
    StoryRenderAudioTrack,
    StoryRenderClip,
    StoryRenderPlan,
    StoryRenderSubtitle,
    StoryRenderTextOverlay,
    StoryRenderTransition,
)
from storyopt.contracts import StoryOptInput, StoryTimeline
from storyopt.validation import validate_timeline


def quantize_frame(
    time_us: int,
    *,
    fps_numerator: int,
    fps_denominator: int,
) -> int:
    numerator = time_us * fps_numerator
    denominator = 1_000_000 * fps_denominator
    return (numerator + denominator // 2) // denominator


def _profile(aspect_ratio: str) -> OutputProfile:
    if aspect_ratio == "LANDSCAPE":
        return OutputProfile(name="LANDSCAPE_720", width=1280, height=720)
    if aspect_ratio == "PORTRAIT":
        return OutputProfile(name="PORTRAIT_720", width=720, height=1280)
    raise ValueError("SQUARE_RENDER_NOT_SUPPORTED")


def build_story_render_plan(
    timeline: StoryTimeline,
    story_input: StoryOptInput,
    *,
    media_scope: str,
) -> StoryRenderPlan:
    validation = validate_timeline(timeline, story_input)
    if validation.status != "VALID":
        raise ValueError("Story timeline is not renderable: " + ",".join(validation.issues[:8]))
    profile = _profile(timeline.aspect_ratio)
    fps_num = profile.fps_numerator
    fps_den = profile.fps_denominator

    def frame_at(time_us: int) -> int:
        return quantize_frame(
            time_us,
            fps_numerator=fps_num,
            fps_denominator=fps_den,
        )

    clips: list[StoryRenderClip] = []
    quantization_errors: list[int] = []
    for clip in timeline.clips:
        start_frame = frame_at(clip.output_start_us)
        end_frame = frame_at(clip.output_end_us)
        if end_frame <= start_frame:
            raise ValueError(f"Clip quantizes to zero output frames: {clip.clip_id}")
        start_exact = clip.output_start_us * fps_num / (fps_den * 1_000_000)
        end_exact = clip.output_end_us * fps_num / (fps_den * 1_000_000)
        quantization_errors.extend(
            (
                round(abs(start_frame - start_exact) * 1_000_000 * fps_den / fps_num),
                round(abs(end_frame - end_exact) * 1_000_000 * fps_den / fps_num),
            )
        )
        clips.append(
            StoryRenderClip(
                clip_id=clip.clip_id,
                candidate_id=clip.candidate_id,
                asset_id=clip.asset_id,
                source_sha256=clip.source_sha256,
                video_stream_index=clip.video_stream_index,
                audio_stream_index=clip.audio_stream_index,
                source_start_us=clip.source_start_us,
                source_end_us=clip.source_end_us,
                output_start_us=clip.output_start_us,
                output_end_us=clip.output_end_us,
                output_start_frame=start_frame,
                output_end_frame=end_frame,
                preserve_original_audio=clip.original_audio_enabled,
                source_volume_millibels=clip.source_volume_millibels,
                filter_preset=clip.filter_plan.preset,
                filter_parameters=dict(clip.filter_plan.parameters),
                motion_effect=clip.motion_effect,
                fade_in_frames=frame_at(clip.fade_in_us),
                fade_out_frames=frame_at(clip.fade_out_us),
                authorization_refs=clip.authorization_refs,
            )
        )

    clip_by_id = {row.clip_id: row for row in clips}
    transitions: list[StoryRenderTransition] = []
    for transition in timeline.transitions:
        from_clip = clip_by_id[transition.from_clip_id]
        to_clip = clip_by_id[transition.to_clip_id]
        overlap_frames = from_clip.output_end_frame - to_clip.output_start_frame
        kind = transition.kind
        overlap_us = transition.overlap_us
        if kind != "HARD_CUT" and overlap_frames <= 0:
            # The requested overlap is below half an output frame. Quantize it
            # to a legal hard cut rather than emitting a zero-length xfade.
            kind = "HARD_CUT"
            overlap_us = 0
        filter_name: Literal["cut", "fade", "fadeblack"] = (
            "cut" if kind == "HARD_CUT" else "fadeblack" if kind == "FADE" else "fade"
        )
        transitions.append(
            StoryRenderTransition(
                transition_id=transition.transition_id,
                from_clip_id=transition.from_clip_id,
                to_clip_id=transition.to_clip_id,
                kind=kind,
                overlap_us=overlap_us,
                overlap_frames=overlap_frames,
                filter_name=filter_name,
                evidence_refs=transition.evidence_refs,
            )
        )

    music_by_asset = {row.asset_id: row for row in story_input.music_assets}
    audio_tracks: list[StoryRenderAudioTrack] = []
    for track in timeline.audio_tracks:
        music = (
            music_by_asset.get(track.asset_id)
            if track.kind == "MUSIC" and track.asset_id is not None
            else None
        )
        if track.output_end_us is None:
            raise ValueError(f"Audio track has no output end: {track.track_id}")
        output_start_frame = frame_at(track.output_start_us)
        output_end_frame = frame_at(track.output_end_us)
        if track.kind == "MUSIC" and (
            music is None
            or track.authorization_ref != music.authorization_ref
            or not music.export_authorized
            or not music.derivative_authorized
            or music.withdrawn
        ):
            raise ValueError(f"Music authorization is not executable: {track.track_id}")
        audio_tracks.append(
            StoryRenderAudioTrack(
                track_id=track.track_id,
                kind=track.kind,
                asset_id=track.asset_id,
                source_sha256=music.file_sha256 if music is not None else None,
                stream_index=music.audio_stream_index if music is not None else None,
                source_start_us=track.source_start_us,
                source_end_us=track.source_end_us,
                output_start_us=track.output_start_us,
                output_end_us=track.output_end_us,
                output_start_frame=output_start_frame,
                output_end_frame=output_end_frame,
                loop_source=bool(
                    music is not None
                    and track.output_end_us - track.output_start_us
                    > (track.source_end_us or 0) - track.source_start_us
                ),
                volume_millibels=track.volume_millibels,
                duck_under_speech=track.duck_under_speech,
                fade_in_us=track.fade_in_us,
                fade_out_us=track.fade_out_us,
                authorization_ref=track.authorization_ref,
            )
        )

    subtitles: list[StoryRenderSubtitle] = []
    for row in timeline.subtitle_segments:
        render_clip = clip_by_id[row.clip_id]
        start_frame = frame_at(row.output_start_us)
        end_frame = frame_at(row.output_end_us)
        if end_frame <= start_frame:
            if start_frame < render_clip.output_end_frame:
                end_frame = start_frame + 1
            else:
                start_frame = max(
                    render_clip.output_start_frame,
                    render_clip.output_end_frame - 1,
                )
                end_frame = start_frame + 1
        start_frame = max(render_clip.output_start_frame, start_frame)
        end_frame = min(render_clip.output_end_frame, end_frame)
        if end_frame <= start_frame:
            raise ValueError(f"Subtitle clip has no renderable output frame: {row.subtitle_id}")
        subtitles.append(
            StoryRenderSubtitle(
                subtitle_id=row.subtitle_id,
                text=row.text,
                output_start_us=row.output_start_us,
                output_end_us=row.output_end_us,
                output_start_frame=start_frame,
                output_end_frame=end_frame,
                requires_confirmation=row.requires_confirmation,
                authorization_ref=row.authorization_ref,
            )
        )

    overlays: list[StoryRenderTextOverlay] = []
    if timeline.story_plan is not None:
        title_end = min(2_500_000, timeline.total_duration_us)
        if title_end > 300_000:
            overlays.append(
                StoryRenderTextOverlay(
                    overlay_id="title-opening",
                    text=timeline.story_plan.title,
                    output_start_us=300_000,
                    output_end_us=title_end,
                    style="TITLE",
                    narrative_beat="COLD_OPEN",
                )
            )
        for beat in timeline.story_plan.beats[1:]:
            start = beat.output_start_us + 150_000
            end = min(
                beat.output_end_us,
                start + 1_400_000,
            )
            if beat.kind == "RESOLUTION":
                start = max(0, timeline.total_duration_us - 1_900_000)
                end = timeline.total_duration_us
                style: Literal["TITLE", "CHAPTER", "CLOSING"] = "CLOSING"
            else:
                style = "CHAPTER"
            if end > start:
                overlays.append(
                    StoryRenderTextOverlay(
                        overlay_id=f"overlay-{beat.beat_id}",
                        text=beat.label,
                        output_start_us=start,
                        output_end_us=end,
                        style=style,
                        narrative_beat=beat.kind,
                    )
                )

    total_frames = frame_at(timeline.total_duration_us)
    quantized_duration_us = round(total_frames * fps_den * 1_000_000 / fps_num)
    quantization_error_us = max(
        *quantization_errors,
        abs(quantized_duration_us - timeline.total_duration_us),
    )
    payload = {
        "timeline_id": timeline.timeline_id,
        "timeline_sha256": hashlib.sha256(
            json.dumps(
                timeline.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest(),
        "media_scope": media_scope,
        "output": profile.model_dump(mode="json"),
        "total_duration_us": quantized_duration_us,
        "total_frames": total_frames,
        "clips": [row.model_dump(mode="json") for row in clips],
        "transitions": [row.model_dump(mode="json") for row in transitions],
        "audio_tracks": [row.model_dump(mode="json") for row in audio_tracks],
        "subtitles": [row.model_dump(mode="json") for row in subtitles],
        "text_overlays": [row.model_dump(mode="json") for row in overlays],
        "source_authorization_refs": sorted(
            {
                *timeline.authorization_refs,
                *(
                    row.authorization_ref
                    for row in audio_tracks
                    if row.authorization_ref is not None
                ),
            }
        ),
        "supported_effects": [
            "HARD_CUT",
            "DISSOLVE",
            "FADE",
            "SOURCE_AUDIO",
            "MUSIC_MIX",
            "DUCKING",
            "SUBTITLES",
            "NATURAL",
            "WARM",
            "COOL",
            "MONO",
            "PUSH_IN",
            "PUSH_OUT",
            "TITLE_OVERLAY",
            "CHAPTER_OVERLAY",
            "CLOSING_OVERLAY",
        ],
        "unsupported_effects": [],
        "quantization_error_us": quantization_error_us,
    }
    draft = StoryRenderPlan.model_validate({"plan_id": "0" * 64} | payload)
    return draft.model_copy(update={"plan_id": draft.sha256})


__all__ = ["build_story_render_plan", "quantize_frame"]
