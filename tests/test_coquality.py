from __future__ import annotations

from collections.abc import Callable, Iterator

import cv2
import numpy as np
import pytest

from coframe_contracts.time import TimeBase, ticks_to_us
from cokey import CokeyConfig, CokeyShot
from coquality import CoQuality, CoQualityConfig
from coquality.cokey_adapter import select_with_formal_quality
from coquality.contracts import (
    InvalidInterval,
    QualityComponent,
    QualityWindow,
    UncertaintyInterval,
)
from coquality.core import _motion_jitter
from coquality.features import FrameQualitySignal
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample, ImageInfo

WIDTH = 96
HEIGHT = 64
SOURCE = "a" * 64
IMAGE = ImageInfo(
    source_width=WIDTH,
    source_height=HEIGHT,
    display_width=WIDTH,
    display_height=HEIGHT,
    width=WIDTH,
    height=HEIGHT,
    sar_num=1,
    sar_den=1,
    rotation_degrees=0,
    source_pixel_format="bgr24",
    source_colour_space="bt709",
    source_colour_range="pc",
    source_colour_transfer="bt709",
    source_colour_primaries="bt709",
    normalization="test-bgr",
)


def _frame(index: int, *, pts_step: int = 40, first_pts: int = 0) -> FrameIdentity:
    pts = first_pts + index * pts_step
    base = TimeBase(1, 1000)
    return FrameIdentity(
        asset_id="quality-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        frame_index=index,
        pts=pts,
        time_base_num=1,
        time_base_den=1000,
        first_pts=first_pts,
        source_time_us=ticks_to_us(pts, base),
        relative_time_us=ticks_to_us(pts - first_pts, base),
    )


def _shot(count: int, *, first_pts: int = 0, pts_step: int = 40) -> CokeyShot:
    return CokeyShot(
        interval_id="shot",
        asset_id="quality-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        detector_version="coframe.coshot/v0.2.3",
        detector_config_sha256="b" * 64,
        interval_kind="SHOT",
        start_frame_index=0,
        end_frame_index_exclusive=count,
        start_pts=first_pts,
        end_pts=first_pts + count * pts_step,
        time_base_num=1,
        time_base_den=1000,
        start_relative_time_us=0,
        end_relative_time_us=count * pts_step * 1000,
    )


def _texture(index: int, shift: int = 0, seed: int = 0) -> np.ndarray:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    base = ((x * 5 + y * 7 + (x // 5) * 31 + (y // 4) * 17 + index * 2 + seed) % 256).astype(
        np.uint8
    )
    base = np.roll(base, shift, axis=1)
    return np.stack((base, np.roll(base, 3, axis=0), 255 - base), axis=2)


def _samples(
    count: int,
    factory: Callable[[int], np.ndarray],
    *,
    first_pts: int = 0,
    pts_step: int = 40,
) -> Iterator[FrameSample]:
    for index in range(count):
        yield FrameSample(
            FrameMetadata(
                identity=_frame(index, pts_step=pts_step, first_pts=first_pts),
                image=IMAGE,
            ),
            factory(index).tobytes(),
        )


def _config(**updates: object) -> CoQualityConfig:
    values = {
        "window_ms": 200,
        "hop_ms": 100,
        "min_window_frames": 2,
        "analysis_long_edge": 128,
        "motion_long_edge": 64,
        "min_motion_inliers": 4,
        "min_risk_duration_ms": 200,
        "freeze_min_duration_ms": 200,
        "merge_gap_ms": 100,
    }
    values.update(updates)
    return CoQualityConfig.model_validate(values)


def _motion_signal(
    index: int,
    relative_time_us: int,
    *,
    displacement: float,
    rotation: float = 0.0,
    valid: bool = True,
) -> FrameQualitySignal:
    return FrameQualitySignal(
        identity=FrameIdentity(
            asset_id="quality-test",
            source_sha256=SOURCE,
            source_stream_index=0,
            frame_index=index,
            pts=relative_time_us,
            time_base_num=1,
            time_base_den=1_000_000,
            first_pts=0,
            source_time_us=relative_time_us,
            relative_time_us=relative_time_us,
        ),
        sharpness=0.8,
        sharpness_raw=1.0,
        exposure=0.8,
        exposure_raw=0.8,
        mean_luma=0.45,
        dark_fraction=0.0,
        bright_fraction=0.0,
        clipped_fraction=0.0,
        dynamic_range=0.6,
        texture_evidence=0.8,
        visual_information=0.8,
        dominant_flat_fraction=0.1,
        repeat_delta=0.1,
        exact_repeat=False,
        motion_stability=0.8 if valid else None,
        motion_residual=0.1 if valid else None,
        motion_inlier_fraction=0.9 if valid else None,
        motion_dx_fraction=displacement,
        motion_dy_fraction=0.0,
        motion_rotation_degrees=rotation,
        motion_scale_change=0.0,
        motion_fast=False,
        motion_unknown_reason=None if valid else "OPTICAL_FLOW_INSUFFICIENT",
        occlusion_onset=False,
    )


def test_black_screen_is_suspected_interval_and_not_auto_deleted() -> None:
    config = _config()
    result = CoQuality().run(
        _samples(25, lambda _: np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)),
        [_shot(25)],
        config,
    )
    assert result.state == "PARTIAL"
    assert result.invalid_intervals
    black = [row for row in result.invalid_intervals if row.reason == "BLACK_SCREEN"]
    assert black
    assert all(row.disposition == "SUSPECTED" for row in result.invalid_intervals)
    assert black[0].start_us >= 0
    assert black[0].start_us < black[0].end_us <= 1_000_000


def test_freeze_is_distinguished_from_changing_static_scene() -> None:
    config = _config()
    frozen = CoQuality().run(
        _samples(
            25,
            lambda index: _texture(7) if 8 <= index < 19 else _texture(index),
        ),
        [_shot(25)],
        config,
    )
    assert any(row.reason == "FREEZE_SUSPECTED" for row in frozen.invalid_intervals)

    normal = CoQuality().run(
        _samples(25, lambda index: _texture(index, seed=index % 3)),
        [_shot(25)],
        config,
    )
    assert not any(row.reason == "FREEZE_SUSPECTED" for row in normal.invalid_intervals)

    static_repeat = CoQuality().run(
        _samples(40, lambda _: _texture(0)),
        [_shot(40)],
        config,
    )
    assert not any(row.reason == "FREEZE_SUSPECTED" for row in static_repeat.invalid_intervals)
    assert static_repeat.uncertainty_intervals


def test_low_texture_still_has_unknown_sharpness_not_black() -> None:
    result = CoQuality().run(
        _samples(15, lambda _: np.full((HEIGHT, WIDTH, 3), 120, dtype=np.uint8)),
        [_shot(15)],
        _config(),
    )
    assert result.windows
    assert all(row.components["sharpness"].normalized is None for row in result.windows)
    assert all(row.components["sharpness"].state == "UNKNOWN" for row in result.windows)
    assert not any(row.reason == "BLACK_SCREEN" for row in result.invalid_intervals)
    assert not result.invalid_intervals


def test_blur_is_a_suspected_technical_risk_not_an_artistic_score() -> None:
    def blurred(index: int) -> np.ndarray:
        image = _texture(index, seed=index % 4)
        return (
            image if index < 8 else np.asarray(cv2.GaussianBlur(image, (0, 0), 5), dtype=np.uint8)
        )

    result = CoQuality().run(_samples(25, blurred), [_shot(25)], _config())
    blur = [row for row in result.invalid_intervals if row.reason == "BLUR_SUSPECTED"]
    assert blur
    assert blur[0].disposition == "SUSPECTED"


def test_sustained_exposure_extremes_are_reported_but_single_flash_is_suppressed() -> None:
    config = _config()
    dark = CoQuality().run(
        _samples(25, lambda _: np.full((HEIGHT, WIDTH, 3), 2, dtype=np.uint8)),
        [_shot(25)],
        config,
    )
    assert any(row.reason == "BLACK_SCREEN" for row in dark.invalid_intervals)

    def flash(index: int) -> np.ndarray:
        if index == 10:
            return np.full((HEIGHT, WIDTH, 3), 255, dtype=np.uint8)
        return _texture(index)

    flashed = CoQuality().run(_samples(25, flash), [_shot(25)], config)
    assert not any(row.reason == "OVER_EXPOSED" for row in flashed.invalid_intervals)


def test_abrupt_flat_occlusion_is_suspected() -> None:
    def covered(index: int) -> np.ndarray:
        if index < 8:
            return _texture(index)
        image = np.full((HEIGHT, WIDTH, 3), 28, dtype=np.uint8)
        image[:8, :8] = _texture(index)[:8, :8]
        return image

    result = CoQuality().run(_samples(30, covered), [_shot(30)], _config())
    assert any(row.reason == "OCCLUSION_SUSPECTED" for row in result.invalid_intervals)


def test_vfr_nonzero_first_pts_and_half_open_windows() -> None:
    steps = [25, 40, 65, 35, 80, 45, 50, 30, 60, 45, 55, 40]
    first_pts = 5000
    pts = first_pts
    values = [pts]
    for step in steps:
        pts += step
        values.append(pts)
    shot = CokeyShot(
        interval_id="vfr",
        asset_id="quality-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        detector_version="coframe.coshot/v0.2.3",
        detector_config_sha256="b" * 64,
        interval_kind="SHOT",
        start_frame_index=0,
        end_frame_index_exclusive=len(values),
        start_pts=first_pts,
        end_pts=pts + steps[-1],
        time_base_num=1,
        time_base_den=1000,
        start_relative_time_us=0,
        end_relative_time_us=(pts + steps[-1] - first_pts) * 1000,
    )
    samples = [
        FrameSample(
            FrameMetadata(
                identity=FrameIdentity(
                    asset_id="quality-test",
                    source_sha256=SOURCE,
                    source_stream_index=0,
                    frame_index=index,
                    pts=value,
                    time_base_num=1,
                    time_base_den=1000,
                    first_pts=first_pts,
                    source_time_us=value * 1000,
                    relative_time_us=(value - first_pts) * 1000,
                ),
                image=IMAGE,
            ),
            _texture(index).tobytes(),
        )
        for index, value in enumerate(values)
    ]
    result = CoQuality().run(samples, [shot], _config(window_ms=200, hop_ms=100))
    assert result.windows
    for window in result.windows:
        assert window.start_us < window.end_us
        assert window.start_us >= 0
        assert window.end_us <= shot.end_relative_time_us
    assert sum(window.sample_count for window in result.windows) == len(values)


def test_transition_risk_and_unknown_quality_are_explicit() -> None:
    transition = _shot(15).model_copy(
        update={
            "interval_id": "transition",
            "interval_kind": "TRANSITION",
            "transition_type": "DISSOLVE",
            "uncertainty_flags": ("TRANSITION_INTERVAL",),
        }
    )
    result = CoQuality().run(
        _samples(15, lambda index: np.full((HEIGHT, WIDTH, 3), 120, dtype=np.uint8)),
        [transition],
        _config(),
    )
    assert any(row.reason == "TRANSITION_RISK" for row in result.invalid_intervals)
    assert any("LOW_TEXTURE_CONTRAST_UNKNOWN" in row.uncertainty_flags for row in result.windows)
    assert any(row.reason == "TRANSITION_RISK" for row in result.invalid_intervals)


def test_formal_quality_feeds_new_cokey_version_and_missing_frames_stay_unknown() -> None:
    from cokey import CandidateCollection
    from cokey.features import extract_candidate

    count = 20
    shot = _shot(count)
    sample_rows = list(_samples(count, lambda index: _texture(index, seed=index % 4)))
    quality_config = _config()
    quality = CoQuality().run(iter(sample_rows), [shot], quality_config)
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    candidates = [extract_candidate(sample, shot) for sample in sample_rows]
    collection = CandidateCollection(
        (shot,),
        {"shot": tuple(candidates)},
        count,
        count,
        sum(row.estimate_bytes for row in candidates),
    )
    result = select_with_formal_quality(collection, quality, 3, config)
    assert result.algorithm_version == "coframe.cokey/v0.1.1"
    assert result.keyframes
    assert all(row.formal_quality is not None for row in result.keyframes)
    assert all(
        row.provisional_quality.method_version == "coframe.coquality/v0.1.1"
        for row in result.keyframes
    )


def test_cancel_and_invalid_input_fail_closed() -> None:
    from coquality import CoQualityCancelled

    with pytest.raises(CoQualityCancelled):
        CoQuality().run(
            _samples(10, lambda index: _texture(index)),
            [_shot(10)],
            _config(),
            cancel=lambda: True,
        )
    with pytest.raises(ValueError, match="frame 0"):
        CoQuality().run(
            _samples(4, lambda index: _texture(index)),
            [_shot(4).model_copy(update={"start_frame_index": 1, "end_frame_index_exclusive": 5})],
            _config(),
        )


def test_single_frame_determinism_and_shot_boundaries() -> None:
    config = _config(window_ms=200, hop_ms=100)
    single = CoQuality().run(
        _samples(1, lambda _: _texture(0)),
        [_shot(1)],
        config,
    )
    assert single.frames_processed == 1
    assert len(single.windows) == 1
    assert single.windows[0].start_us == 0
    assert single.windows[0].end_us == 40_000

    first = _shot(12).model_copy(update={"interval_id": "first"})
    second = _shot(12).model_copy(
        update={
            "interval_id": "second",
            "start_frame_index": 12,
            "end_frame_index_exclusive": 24,
            "start_pts": 12 * 40,
            "end_pts": 24 * 40,
            "start_relative_time_us": 12 * 40_000,
            "end_relative_time_us": 24 * 40_000,
        }
    )
    samples = list(_samples(24, lambda index: _texture(index)))
    once = CoQuality().run(iter(samples), [first, second], config)
    twice = CoQuality().run(iter(samples), [first, second], config)
    assert once == twice
    assert {row.shot_interval_id for row in once.windows} == {"first", "second"}
    assert all(
        row.start_us < row.end_us
        for row in once.invalid_intervals + tuple(once.uncertainty_intervals)
    )


def test_unknown_comprehensive_quality_is_explicitly_nullable() -> None:
    component = QualityComponent(
        unit="score",
        method="test-unknown/v1",
        raw=None,
        normalized=None,
        state="UNKNOWN",
        reliability=0,
        detail_code="NOT_ENOUGH_EVIDENCE",
    )
    window = QualityWindow(
        quality_window_id="a" * 64,
        asset_id="quality-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        config_sha256="b" * 64,
        start_us=0,
        end_us=100_000,
        shot_interval_id="shot",
        interval_kind="SHOT",
        start_frame_index=0,
        end_frame_index_exclusive=3,
        sample_count=3,
        coverage=1,
        state="UNKNOWN",
        components={"sharpness": component},
        technical_quality_score=None,
        risk_indicators={},
    )
    assert window.technical_quality_score is None
    assert window.state == "UNKNOWN"


def test_motion_jitter_uses_each_actual_vfr_interval() -> None:
    steps = [20_000, 65_000, 30_000, 80_000, 45_000]
    velocity = 0.25
    rows = [_motion_signal(0, 0, displacement=0.0)]
    time_us = 0
    for index, step in enumerate(steps, start=1):
        time_us += step
        rows.append(
            _motion_signal(
                index,
                time_us,
                displacement=velocity * step / 1_000_000,
            )
        )
    jitter = _motion_jitter(rows, _config())
    assert jitter is not None
    assert jitter < 1e-9


def test_motion_jitter_does_not_bridge_optical_flow_failures() -> None:
    rows = [
        _motion_signal(0, 0, displacement=0.0),
        _motion_signal(1, 40_000, displacement=0.01),
        _motion_signal(2, 80_000, displacement=0.5, valid=False),
        _motion_signal(3, 120_000, displacement=-0.5),
        _motion_signal(4, 160_000, displacement=0.4),
    ]
    assert _motion_jitter(rows, _config()) is None


def test_final_interval_risk_is_distinct_from_window_risk_flags() -> None:
    from cokey import CandidateCollection
    from cokey.features import extract_candidate

    count = 20
    shot = _shot(count)
    sample_rows = list(_samples(count, lambda index: _texture(index, seed=index % 4)))
    quality = CoQuality().run(iter(sample_rows), [shot], _config())
    first = quality.windows[0]
    invalid = InvalidInterval(
        invalid_interval_id="c" * 64,
        asset_id=first.asset_id,
        source_sha256=first.source_sha256,
        source_stream_index=first.source_stream_index,
        config_sha256=first.config_sha256,
        start_us=shot.start_relative_time_us,
        end_us=shot.end_relative_time_us,
        shot_interval_id=first.shot_interval_id,
        reason="MOTION_UNSTABLE",
        supporting_window_ids=(first.quality_window_id,),
        severity=0.8,
    )
    uncertainty = UncertaintyInterval(
        uncertainty_interval_id="d" * 64,
        asset_id=first.asset_id,
        source_sha256=first.source_sha256,
        source_stream_index=first.source_stream_index,
        config_sha256=first.config_sha256,
        start_us=shot.start_relative_time_us,
        end_us=shot.end_relative_time_us,
        shot_interval_id=first.shot_interval_id,
        supporting_window_ids=tuple(row.quality_window_id for row in quality.windows),
        reason_codes=("FAST_MOTION_AMBIGUOUS",),
    )
    quality = quality.model_copy(
        update={
            "invalid_intervals": (invalid,),
            "uncertainty_intervals": (uncertainty,),
        }
    )
    candidates = [extract_candidate(sample, shot) for sample in sample_rows]
    collection = CandidateCollection(
        (shot,),
        {"shot": tuple(candidates)},
        count,
        count,
        sum(row.estimate_bytes for row in candidates),
    )
    result = select_with_formal_quality(
        collection,
        quality,
        3,
        CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0),
    )
    affected = list(result.keyframes)
    assert affected
    assert all(row.formal_quality is not None for row in affected)
    for row in affected:
        formal = row.formal_quality
        assert formal is not None
        assert formal.risk_flags == ()
        assert formal.risk_scope == "FINAL_INTERVAL"
        assert formal.final_risk_reasons == ("MOTION_UNSTABLE",)
        assert formal.invalid_interval_ids == ("c" * 64,)
        assert formal.uncertainty_interval_ids == ("d" * 64,)
        assert formal.selection_status == "RETAINED_WITH_RISK"
        assert formal.selection_quality_score == pytest.approx(
            formal.technical_quality_score * 0.72
        )
        assert row.provisional_quality.state == "FORMAL"


def test_reliable_black_interval_rejects_candidates_without_deleting_source() -> None:
    from cokey import CandidateCollection
    from cokey.features import extract_candidate

    count = 20
    shot = _shot(count)
    sample_rows = list(_samples(count, lambda index: _texture(index, seed=index % 4)))
    quality = CoQuality().run(iter(sample_rows), [shot], _config())
    first = quality.windows[0]
    black = InvalidInterval(
        invalid_interval_id="e" * 64,
        asset_id=first.asset_id,
        source_sha256=first.source_sha256,
        source_stream_index=first.source_stream_index,
        config_sha256=first.config_sha256,
        start_us=shot.start_relative_time_us,
        end_us=shot.end_relative_time_us,
        shot_interval_id=first.shot_interval_id,
        reason="BLACK_SCREEN",
        supporting_window_ids=tuple(row.quality_window_id for row in quality.windows),
        severity=0.95,
    )
    quality = quality.model_copy(update={"invalid_intervals": (black,)})
    candidates = [extract_candidate(sample, shot) for sample in sample_rows]
    collection = CandidateCollection(
        (shot,),
        {"shot": tuple(candidates)},
        count,
        count,
        sum(row.estimate_bytes for row in candidates),
    )
    result = select_with_formal_quality(
        collection,
        quality,
        3,
        CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0),
    )
    assert not result.keyframes
    assert result.uncovered_shots[0].reason == "NO_VALID_CANDIDATE"
    assert quality.invalid_intervals[0].disposition == "SUSPECTED"
