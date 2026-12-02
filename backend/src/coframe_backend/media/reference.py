"""Build persisted, explainable mappings for each output clip."""

from __future__ import annotations

from typing import Literal

from coframe_backend.media.edit_validator import ValidatedEditPlan
from coframe_backend.media.timeline import PlannedClip
from coframe_contracts.edit import ClipRenderMapping


def build_clip_mappings(
    planned: list[PlannedClip],
    validated: ValidatedEditPlan,
) -> list[ClipRenderMapping]:
    mappings: list[ClipRenderMapping] = []
    for clip in planned:
        preserve = (
            validated.plan.audio_policy != "NONE" and clip.specification.preserve_original_audio
        )
        audio_mode: Literal["SOURCE_ORIGINAL", "SILENCE_MISSING", "SILENCE_DISABLED", "NONE"]
        if validated.plan.audio_policy == "NONE":
            audio_mode = "NONE"
        elif clip.specification.audio_stream_index is None:
            audio_mode = "SILENCE_MISSING" if preserve else "SILENCE_DISABLED"
        else:
            audio_mode = "SOURCE_ORIGINAL" if preserve else "SILENCE_DISABLED"
        mappings.append(
            ClipRenderMapping(
                clip_id=clip.specification.clip_id,
                ordinal=clip.specification.ordinal,
                original_asset_id=clip.specification.asset_id,
                original_sha256=validated.sources[str(clip.specification.asset_id)][0].sha256.hex(),
                selection=clip.selection,
                planned_output_start_us=clip.planned_output_start_us,
                planned_output_end_us=clip.planned_output_end_us,
                output_start_frame=clip.output_start_frame,
                output_end_frame=clip.output_end_frame,
                output_frame_count=clip.output_end_frame - clip.output_start_frame,
                audio_mode=audio_mode,
                video_transform=(
                    "DECODE_SELECT_PTS_CFR+FIT+FIT_PADDING+SAR_SQUARE+ROTATION_NORMALIZED"
                ),
                render_config="H264 yuv420p + AAC 48kHz stereo CFR",
                limitation=(
                    "Source frame selection uses the last displayed frame at or before "
                    "each CFR target; exact requested microseconds may not contain a frame"
                ),
            )
        )
    return mappings
