"""Deterministic source-frame mapping on one cumulative CFR output grid."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction

from coframe_backend.media.errors import MediaError
from coframe_contracts.edit import ClipSpecification, EditPlan, SourceFrameSelection
from coframe_contracts.media import MediaTimeBase, VideoStreamProbe
from coframe_contracts.time import round_ratio_half_away


@dataclass(frozen=True, slots=True)
class SourceFrameTimeline:
    probe: VideoStreamProbe
    pts: tuple[int, ...]
    relative_us: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PlannedClip:
    specification: ClipSpecification
    source: SourceFrameTimeline
    selected_source_indices: tuple[int, ...]
    selection: SourceFrameSelection
    planned_output_start_us: int
    planned_output_end_us: int
    output_start_frame: int
    output_end_frame: int


def frame_at_us(source: SourceFrameTimeline, target_us: int) -> int:
    """Choose the last displayed frame whose PTS does not exceed the target."""

    index = bisect_right(source.relative_us, target_us) - 1
    if index < 0:
        raise MediaError(
            code="SOURCE_FRAME_NOT_AVAILABLE",
            message="The requested source time precedes the first displayed frame",
        )
    return index


def _frame_boundary_at_or_after(source: SourceFrameTimeline, target_us: int) -> int:
    index = bisect_left(source.relative_us, target_us)
    if index < len(source.relative_us):
        return source.relative_us[index]
    return max(target_us, source.relative_us[-1])


def output_frame_at_us(time_us: int, fps_numerator: int, fps_denominator: int) -> int:
    """Quantize a canonical microsecond boundary once onto the shared frame grid."""

    return round_ratio_half_away(
        time_us * fps_numerator,
        fps_denominator * 1_000_000,
    )


def source_target_us(
    start_us: int,
    local_output_frame: int,
    fps_numerator: int,
    fps_denominator: int,
    end_us: int,
) -> int:
    offset = round_ratio_half_away(
        local_output_frame * fps_denominator * 1_000_000,
        fps_numerator,
    )
    return min(start_us + offset, end_us - 1)


def plan_clips(
    plan: EditPlan,
    sources: dict[str, SourceFrameTimeline],
) -> list[PlannedClip]:
    """Map every output frame to one source frame without per-clip rounding drift."""

    planned: list[PlannedClip] = []
    planned_start = 0
    for clip in plan.clips:
        source = sources[str(clip.asset_id)]
        start_us = clip.source_range.start_us
        end_us = clip.source_range.end_us
        if not source.relative_us:
            raise MediaError(code="SOURCE_HAS_NO_DISPLAY_FRAMES", message="Source has no frames")
        if start_us >= source.relative_us[-1]:
            raise MediaError(
                code="SOURCE_RANGE_NO_FRAMES",
                message="Source range starts at or after the last displayed frame",
            )

        output_start_us = planned_start
        output_end_us = planned_start + clip.duration_us
        start_frame = output_frame_at_us(
            output_start_us,
            plan.output.fps_numerator,
            plan.output.fps_denominator,
        )
        end_frame = output_frame_at_us(
            output_end_us,
            plan.output.fps_numerator,
            plan.output.fps_denominator,
        )
        if end_frame <= start_frame:
            raise MediaError(
                code="CLIP_SHORTER_THAN_ONE_OUTPUT_FRAME",
                message=f"Clip {clip.clip_id} cannot occupy one output frame",
            )

        selected = tuple(
            frame_at_us(
                source,
                source_target_us(
                    start_us,
                    local,
                    plan.output.fps_numerator,
                    plan.output.fps_denominator,
                    end_us,
                ),
            )
            for local in range(end_frame - start_frame)
        )
        first_index, last_index = selected[0], selected[-1]
        actual_start = source.relative_us[first_index]
        actual_end = _frame_boundary_at_or_after(source, end_us)
        selection = SourceFrameSelection(
            requested_start_us=start_us,
            requested_end_us=end_us,
            actual_start_us=actual_start,
            actual_end_us=actual_end,
            first_source_frame_index=first_index,
            last_source_frame_index=last_index,
            first_source_pts=source.pts[first_index],
            last_source_pts=source.pts[last_index],
            source_time_base=MediaTimeBase.model_validate(
                source.probe.time_base.model_dump()
                if source.probe.time_base is not None
                else {"numerator": 1, "denominator": 1}
            ),
            start_error_us=actual_start - start_us,
            end_error_us=actual_end - end_us,
        )
        planned.append(
            PlannedClip(
                specification=clip,
                source=source,
                selected_source_indices=selected,
                selection=selection,
                planned_output_start_us=output_start_us,
                planned_output_end_us=output_end_us,
                output_start_frame=start_frame,
                output_end_frame=end_frame,
            )
        )
        planned_start = output_end_us

    return planned


def output_duration_us(
    total_frames: int,
    fps_numerator: int,
    fps_denominator: int,
) -> int:
    return round_ratio_half_away(
        total_frames * fps_denominator * 1_000_000,
        fps_numerator,
    )


def timing_summary(
    clips: list[PlannedClip],
    fps_numerator: int,
    fps_denominator: int,
) -> dict[str, int]:
    total_frames = clips[-1].output_end_frame
    requested_total_us = sum(item.specification.duration_us for item in clips)
    actual_output_us = output_duration_us(total_frames, fps_numerator, fps_denominator)
    return {
        "requested_total_us": requested_total_us,
        "output_frame_count": total_frames,
        "output_duration_us": actual_output_us,
        "global_duration_error_us": actual_output_us - requested_total_us,
        "max_start_boundary_error_us": max(abs(item.selection.start_error_us) for item in clips),
        "max_end_boundary_error_us": max(abs(item.selection.end_error_us) for item in clips),
        "one_output_frame_us": round(Fraction(fps_denominator, fps_numerator) * 1_000_000),
    }
