"""Convert a StoryTimeline into the existing Phase 02 hard-cut render plan.

This is intentionally a preview adapter. Planned music, filters, subtitles and
non-zero transitions are not silently represented as already rendered.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from coframe_contracts.edit import (
    ClipSpecification,
    EditPlan,
    OutputProfile,
    SourceTimeRange,
)
from storyopt.contracts import StoryTimeline


def to_hard_cut_preview_plan(
    timeline: StoryTimeline,
    *,
    media_scope: str,
) -> tuple[EditPlan, tuple[str, ...]]:
    if len(timeline.clips) > 100:
        raise ValueError("StoryTimeline exceeds the Phase 02 preview clip limit")
    profile: Literal["PORTRAIT_720", "LANDSCAPE_720"] = (
        "PORTRAIT_720"
        if timeline.aspect_ratio == "PORTRAIT"
        else "LANDSCAPE_720"
    )
    dimensions = (720, 1280) if profile == "PORTRAIT_720" else (1280, 720)
    clips = [
        ClipSpecification(
            clip_id=f"story-{index:03d}",
            asset_id=clip.asset_id,
            video_stream_index=0,
            audio_stream_index=(
                clip.audio_stream_index
                if clip.original_audio_enabled
                else None
            ),
            source_range=SourceTimeRange(
                start_us=clip.source_start_us,
                end_us=clip.source_end_us,
            ),
            ordinal=index,
            preserve_original_audio=clip.original_audio_enabled,
            volume_millibels=clip.source_volume_millibels,
        )
        for index, clip in enumerate(timeline.clips)
    ]
    requested_total = sum(
        clip.source_range.duration_us for clip in clips
    )
    plan = EditPlan(
        plan_id=UUID(hex=timeline.timeline_id[:32]),
        plan_version=1,
        media_scope=media_scope,
        clips=clips,
        output=OutputProfile(
            name=profile,
            width=dimensions[0],
            height=dimensions[1],
        ),
        total_duration_us=requested_total,
        source_authorization_refs=list(timeline.authorization_refs),
    )
    notes = tuple(
        [
            "PREVIEW_USES_HARD_CUTS_ONLY",
            "PLANNED_MUSIC_FILTERS_SUBTITLES_ARE_NOT_RENDERED",
            *(
                ("STRUCTURAL_TRANSITION_OVERLAP_NOT_RENDERED",)
                if any(row.overlap_us for row in timeline.transitions)
                else ()
            ),
        ]
    )
    return plan, notes


__all__ = ["to_hard_cut_preview_plan"]
