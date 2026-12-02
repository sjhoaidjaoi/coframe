from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from coframe_backend.media.errors import MediaError
from coframe_backend.media.timeline import (
    SourceFrameTimeline,
    output_frame_at_us,
    plan_clips,
    timing_summary,
)
from coframe_contracts.edit import (
    ClipSpecification,
    EditPlan,
    OutputProfile,
    SourceTimeRange,
)
from coframe_contracts.media import CadenceSummary, VideoStreamProbe


def clip(
    ordinal: int,
    asset_id: UUID,
    start_us: int = 0,
    end_us: int = 2_000_000,
) -> ClipSpecification:
    return ClipSpecification(
        clip_id=f"clip-{ordinal}",
        asset_id=asset_id,
        video_stream_index=0,
        audio_stream_index=1,
        source_range=SourceTimeRange(start_us=start_us, end_us=end_us),
        ordinal=ordinal,
    )


def plan(*clips: ClipSpecification) -> EditPlan:
    return EditPlan(
        plan_id=uuid4(),
        plan_version=1,
        media_scope="pytest-edit",
        clips=list(clips),
        output=OutputProfile(
            name="LANDSCAPE_720",
            width=1280,
            height=720,
        ),
        total_duration_us=sum(item.duration_us for item in clips),
        source_authorization_refs=["pytest-auth"],
    )


def timeline(asset_id: UUID, times: list[int]) -> SourceFrameTimeline:
    probe = VideoStreamProbe(
        stream_index=0,
        attached_picture=False,
        codec_name="h264",
        codec_profile="High",
        coded_width=640,
        coded_height=360,
        display_width=640,
        display_height=360,
        sample_aspect_ratio=None,
        display_aspect_ratio=None,
        rotation_degrees=0,
        display_matrix=[],
        pixel_format="yuv420p",
        bit_depth=8,
        average_frame_rate={"numerator": 30, "denominator": 1},
        nominal_frame_rate={"numerator": 30, "denominator": 1},
        time_base={"numerator": 1, "denominator": 90000},
        start_pts=0,
        start_time_us=0,
        duration_us=times[-1] + 33_334,
        frame_count=len(times),
        packet_timing=None,
        color_space="bt709",
        color_transfer="bt709",
        color_primaries="bt709",
        color_range="tv",
        hdr_status="SDR",
        cadence=CadenceSummary(
            status="VFR",
            sampled_full_sequence=True,
            frame_count=len(times),
            first_pts=times[0],
            last_pts=times[-1],
            median_interval_us=33_333,
            min_interval_us=1,
            max_interval_us=100_000,
            anomalous_interval_count=1,
            detail="pytest",
        ),
    )
    return SourceFrameTimeline(
        probe=probe,
        pts=tuple(round(value * 90) for value in times),
        relative_us=tuple(times),
    )


def test_contract_rejects_illegal_intervals_duplicates_and_paths() -> None:
    with pytest.raises(ValidationError):
        SourceTimeRange(start_us=50, end_us=50)
    with pytest.raises(ValidationError):
        SourceTimeRange(start_us=-1, end_us=10)
    asset_id = uuid4()
    first = clip(0, asset_id)
    with pytest.raises(ValidationError, match="unique"):
        plan(first, first)
    with pytest.raises(ValidationError, match="ordinals"):
        plan(first, clip(2, uuid4()))
    with pytest.raises(ValidationError, match="sum"):
        EditPlan.model_validate(
            plan(first).model_dump() | {"total_duration_us": first.duration_us + 1}
        )
    with pytest.raises(ValidationError):
        ClipSpecification.model_validate(first.model_dump() | {"clip_id": "../escape"})


def test_cumulative_frame_grid_has_no_per_clip_drift() -> None:
    asset_a, asset_b = uuid4(), uuid4()
    target = plan(
        clip(0, asset_a, 0, 1_000_000),
        clip(1, asset_b, 0, 1_000_000),
        clip(2, asset_a, 1_000_000, 2_000_000),
    )
    sources = {
        str(asset_a): timeline(asset_a, list(range(0, 2_000_000, 33_333))),
        str(asset_b): timeline(asset_b, list(range(0, 1_000_000, 40_000))),
    }
    planned = plan_clips(target, sources)
    summary = timing_summary(planned, 30, 1)
    assert [item.output_end_frame - item.output_start_frame for item in planned] == [30, 30, 30]
    assert planned[0].output_start_frame == 0
    assert planned[1].output_start_frame == 30
    assert planned[2].output_end_frame == 90
    assert summary["output_frame_count"] == 90
    assert summary["global_duration_error_us"] == 0
    assert output_frame_at_us(1_000_000, 30, 1) == 30


def test_vfr_range_uses_actual_display_frames_and_short_clip_rejected() -> None:
    asset_id = uuid4()
    source = timeline(asset_id, [0, 11, 250_000, 750_000, 1_500_000])
    target = plan(clip(0, asset_id, 20, 1_000_000))
    planned = plan_clips(target, {str(asset_id): source})
    assert planned[0].selection.first_source_frame_index == 1
    assert planned[0].selection.last_source_frame_index == 3
    assert planned[0].selection.actual_end_us == 1_500_000
    tiny = plan(clip(0, asset_id, 10, 100))
    with pytest.raises(MediaError, match="one output frame"):
        plan_clips(tiny, {str(asset_id): source})
