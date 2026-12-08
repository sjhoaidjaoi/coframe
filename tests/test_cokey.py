from __future__ import annotations

import hashlib
from collections.abc import Iterator

import numpy as np
import pytest

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.cokey.config import load_frozen
from cokey import CoKey, CokeyConfig, CokeyShot, KeyframeQuality
from cokey.features import CandidateFeature
from cokey.selector import CokeyCancelled
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample, ImageInfo

WIDTH = 64
HEIGHT = 48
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


def _frame(index: int, *, pts: int, first_pts: int, den: int = 1000) -> FrameIdentity:
    base = TimeBase(1, den)
    return FrameIdentity(
        asset_id="cokey-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        frame_index=index,
        pts=pts,
        time_base_num=1,
        time_base_den=den,
        first_pts=first_pts,
        source_time_us=ticks_to_us(pts, base),
        relative_time_us=ticks_to_us(pts - first_pts, base),
    )


def _image(seed: int, *, flat: bool = False) -> np.ndarray:
    if flat:
        return np.full((HEIGHT, WIDTH, 3), seed % 256, dtype=np.uint8)
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    base = ((x * (seed + 1) + y * (seed + 3)) % 256).astype(np.uint8)
    return np.stack((base, np.roll(base, seed * 3, axis=1), 255 - base), axis=2)


def _samples(
    count: int,
    *,
    pts_step: int = 40,
    first_pts: int = 0,
    seed_step: int = 11,
    flat: bool = False,
) -> Iterator[FrameSample]:
    for index in range(count):
        identity = _frame(index, pts=first_pts + index * pts_step, first_pts=first_pts)
        yield FrameSample(
            FrameMetadata(identity=identity, image=IMAGE),
            _image(index * seed_step, flat=flat).tobytes(),
        )


def _shot(
    start: int,
    end: int,
    *,
    start_pts: int = 0,
    pts_step: int = 40,
    interval_id: str | None = None,
    kind: str = "SHOT",
    transition_type: str | None = None,
    uncertainty: tuple[str, ...] = (),
) -> CokeyShot:
    start_relative = start * pts_step * 1000
    end_relative = end * pts_step * 1000
    return CokeyShot(
        interval_id=interval_id or f"shot-{start}-{end}",
        asset_id="cokey-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        detector_version="coframe.coshot/v0.2.3",
        detector_config_sha256="b" * 64,
        interval_kind=kind,
        transition_type=transition_type,
        start_frame_index=start,
        end_frame_index_exclusive=end,
        start_pts=start_pts + start * pts_step,
        end_pts=start_pts + end * pts_step,
        time_base_num=1,
        time_base_den=1000,
        start_relative_time_us=start_relative,
        end_relative_time_us=end_relative,
        uncertainty_flags=uncertainty,
    )


def _collect(
    count: int,
    shots: list[CokeyShot],
    *,
    config: CokeyConfig | None = None,
    pts_step: int = 40,
    first_pts: int = 0,
):
    selected = config or CokeyConfig()
    return CoKey().collect(
        _samples(count, pts_step=pts_step, first_pts=first_pts),
        shots,
        selected,
    )


def _feature(
    index: int,
    grey: int,
    *,
    quality: KeyframeQuality | None,
    valid: bool = True,
    shot_id: str = "shot",
) -> CandidateFeature:
    identity = _frame(index, pts=index * 40, first_pts=0)
    return CandidateFeature(
        frame=identity,
        shot_interval_id=shot_id,
        relative_position=(index % 10) / 10,
        grey=np.full((32, 32), grey, dtype=np.uint8),
        histogram=np.full(24, 1 / 24, dtype=np.float32),
        edge_grid=np.zeros(16, dtype=np.float32),
        perceptual_hash=grey,
        quality=quality,
        valid=valid,
    )


def _good_quality(score: float = 0.8) -> KeyframeQuality:
    return KeyframeQuality(
        blur_score=score,
        exposure_score=score,
        validity_score=score,
        boundary_risk=0.1,
        combined_score=score,
    )


def test_single_frame_short_shot_and_eof_interval() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=100)
    single = _collect(1, [_shot(0, 1)], config=config)
    result = CoKey().select(single, 1, config)
    assert result.state == "AVAILABLE"
    assert len(result.keyframes) == 1
    assert result.keyframes[0].frame.frame_index == 0
    assert result.keyframes[0].coverage_evidence.shot_duration_us == 40_000

    short = _collect(3, [_shot(0, 3)], config=config)
    short_result = CoKey().select(short, 1, config)
    assert len(short_result.keyframes) == 1
    assert 0 <= short_result.keyframes[0].frame.frame_index < 3


def test_repeated_frames_and_equal_features_choose_earliest_stably() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    collection = CoKey().collect(_samples(12, seed_step=0), [_shot(0, 12)], config)
    first = CoKey().select(collection, 3, config)
    second = CoKey().select(collection, 3, config)
    assert first == second
    assert [row.frame.frame_index for row in first.keyframes] == [0]


def test_missing_quality_and_all_bad_quality_are_explicit() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    shot = _shot(0, 4, interval_id="shot")
    candidates = tuple(_feature(index, index * 20, quality=None) for index in range(4))
    from cokey.selector import CandidateCollection

    missing = CandidateCollection((shot,), {"shot": candidates}, 4, 4, 100)
    result = CoKey().select(missing, 2, config)
    assert len(result.keyframes) == 2
    assert all(row.provisional_quality.state == "UNKNOWN" for row in result.keyframes)

    bad = tuple(
        _feature(
            index,
            index * 20,
            quality=_good_quality(0.01),
            valid=True,
        )
        for index in range(4)
    )
    bad_collection = CandidateCollection((shot,), {"shot": bad}, 4, 4, 100)
    bad_result = CoKey().select(bad_collection, 2, config)
    assert bad_result.state == "PARTIAL"
    assert not bad_result.keyframes
    assert bad_result.uncovered_shots[0].reason == "NO_VALID_CANDIDATE"


def test_budget_zero_insufficient_and_larger_than_candidates() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    shots = [_shot(0, 4, interval_id="a"), _shot(4, 8, interval_id="b")]
    collection = _collect(8, shots, config=config)
    zero = CoKey().select(collection, 0, config)
    assert zero.state == "PARTIAL"
    assert [row.reason for row in zero.uncovered_shots] == [
        "GLOBAL_BUDGET_ZERO",
        "GLOBAL_BUDGET_ZERO",
    ]
    one = CoKey().select(collection, 1, config)
    assert len(one.keyframes) == 1
    assert len(one.uncovered_shots) == 1
    large = CoKey().select(collection, 100, config)
    assert len(large.keyframes) <= sum(len(collection.by_shot[shot.interval_id]) for shot in shots)
    assert all(row.budget_information.per_shot_budget <= 5 for row in large.keyframes)


def test_invalid_shots_do_not_consume_budget_before_valid_shots() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    long_invalid = _shot(0, 80, interval_id="invalid-long")
    short_valid = _shot(80, 90, interval_id="valid-short")
    invalid_rows = tuple(
        _feature(
            index,
            20,
            quality=_good_quality(0.01),
            valid=True,
            shot_id="invalid-long",
        )
        for index in (0, 20, 40, 60, 79)
    )
    valid_rows = tuple(
        _feature(
            index,
            200,
            quality=_good_quality(0.9),
            valid=True,
            shot_id="valid-short",
        )
        for index in (80, 82, 84, 86, 89)
    )
    from cokey.selector import CandidateCollection

    collection = CandidateCollection(
        (long_invalid, short_valid),
        {"invalid-long": invalid_rows, "valid-short": valid_rows},
        90,
        5,
        1000,
    )
    result = CoKey().select(collection, 1, config)
    assert len(result.keyframes) == 1
    assert result.keyframes[0].shot_interval_id == "valid-short"
    reasons = {row.shot_interval_id: row.reason for row in result.uncovered_shots}
    assert reasons == {"invalid-long": "NO_VALID_CANDIDATE"}


def test_multiple_invalid_shots_and_partial_validity_are_distinguished() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    shots = [
        _shot(0, 10, interval_id="invalid-a"),
        _shot(10, 20, interval_id="invalid-b"),
        _shot(20, 30, interval_id="valid"),
    ]
    invalid_a = tuple(
        _feature(index, 0, quality=_good_quality(0.01), shot_id="invalid-a") for index in (0, 5, 9)
    )
    invalid_b = tuple(
        _feature(index, 0, quality=_good_quality(0.01), shot_id="invalid-b")
        for index in (10, 15, 19)
    )
    valid = tuple(
        _feature(index, 200, quality=_good_quality(0.9), shot_id="valid") for index in (20, 25, 29)
    )
    from cokey.selector import CandidateCollection

    collection = CandidateCollection(
        tuple(shots),
        {"invalid-a": invalid_a, "invalid-b": invalid_b, "valid": valid},
        30,
        3,
        1000,
    )
    result = CoKey().select(collection, 2, config)
    assert [row.shot_interval_id for row in result.keyframes] == ["valid"]
    assert {row.reason for row in result.uncovered_shots} == {"NO_VALID_CANDIDATE"}


def test_invalid_partition_source_and_start_identity_are_rejected() -> None:
    config = CokeyConfig()
    overlapping = [_shot(0, 5, interval_id="a"), _shot(4, 8, interval_id="b")]
    with pytest.raises(ValueError, match="contiguous"):
        _collect(8, overlapping, config=config)

    wrong_source = _shot(0, 4)
    wrong_source = wrong_source.model_copy(update={"source_sha256": "c" * 64})
    with pytest.raises(ValueError, match="source"):
        _collect(4, [wrong_source], config=config)

    wrong_start = _shot(0, 4).model_copy(update={"start_pts": 1})
    with pytest.raises(ValueError, match="inconsistent"):
        _collect(4, [wrong_start], config=config)


def test_duplicate_interval_and_detector_identity_are_rejected() -> None:
    config = CokeyConfig()
    duplicate = [
        _shot(0, 4, interval_id="same"),
        _shot(4, 8, interval_id="same"),
    ]
    with pytest.raises(ValueError, match="unique"):
        _collect(8, duplicate, config=config)

    detector_mismatch = _shot(4, 8, interval_id="b").model_copy(
        update={"detector_version": "other-detector/v1"}
    )
    with pytest.raises(ValueError, match="detector identity"):
        _collect(
            8,
            [_shot(0, 4, interval_id="a"), detector_mismatch],
            config=config,
        )


def test_midstream_first_pts_time_base_and_eof_identity_changes_are_rejected() -> None:
    config = CokeyConfig(candidate_grid_ms=50)
    base = list(_samples(4))
    first_pts_changed = base.copy()
    identity = first_pts_changed[2].metadata.identity.model_copy(
        update={
            "first_pts": 1,
            "source_time_us": identity_time_us(first_pts_changed[2]),
            "relative_time_us": identity_relative_us(first_pts_changed[2], 1),
        }
    )
    first_pts_changed[2] = FrameSample(
        FrameMetadata(identity=identity, image=IMAGE),
        first_pts_changed[2].pixels,
    )
    with pytest.raises(ValueError, match="first PTS"):
        CoKey().collect(first_pts_changed, [_shot(0, 4)], config)

    eof_changed = base.copy()
    last = eof_changed[-1].metadata.identity.model_copy(
        update={"duration_pts": 1, "duration_source": "FROZEN_FRAME_INDEX"}
    )
    eof_changed[-1] = FrameSample(
        FrameMetadata(identity=last, image=IMAGE),
        eof_changed[-1].pixels,
    )
    with pytest.raises(ValueError, match="final trusted frame duration"):
        CoKey().collect(eof_changed, [_shot(0, 4)], config)


def identity_time_us(sample: FrameSample) -> int:
    return sample.metadata.identity.pts * 1000


def identity_relative_us(sample: FrameSample, first_pts: int) -> int:
    return (sample.metadata.identity.pts - first_pts) * 1000


def test_vfr_nonzero_first_pts_and_contiguous_frame_identity() -> None:
    steps = [40, 40, 70, 35, 90, 45]
    pts = [1000]
    for step in steps:
        pts.append(pts[-1] + step)
    frames = [
        FrameSample(
            FrameMetadata(
                identity=_frame(index, pts=value, first_pts=1000),
                image=IMAGE,
            ),
            _image(index * 17).tobytes(),
        )
        for index, value in enumerate(pts)
    ]
    shot = CokeyShot(
        interval_id="vfr",
        asset_id="cokey-test",
        source_sha256=SOURCE,
        source_stream_index=0,
        detector_version="coframe.coshot/v0.2.3",
        detector_config_sha256="b" * 64,
        interval_kind="SHOT",
        start_frame_index=0,
        end_frame_index_exclusive=len(pts),
        start_pts=1000,
        end_pts=pts[-1] + 45,
        time_base_num=1,
        time_base_den=1000,
        start_relative_time_us=0,
        end_relative_time_us=(pts[-1] - 1000) * 1000 + 45_000,
    )
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    collection = CoKey().collect(frames, [shot], config)
    assert collection.frames_processed == len(pts)
    result = CoKey().select(collection, 2, config)
    assert [row.frame.pts for row in result.keyframes] == sorted(
        row.frame.pts for row in result.keyframes
    )


def test_transition_and_uncertainty_flags_are_not_hidden() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    shots = [
        _shot(0, 4, interval_id="a", uncertainty=("SHORT_INTERVAL",)),
        _shot(
            4,
            6,
            interval_id="t",
            kind="TRANSITION",
            transition_type="DISSOLVE",
            uncertainty=("TRANSITION_INTERVAL", "UPSTREAM_UNCERTAIN_NEAR_BOUNDARY"),
        ),
    ]
    collection = _collect(6, shots, config=config)
    result = CoKey().select(collection, 3, config)
    by_shot = {row.shot_interval_id: row for row in result.keyframes}
    assert "TRANSITION_INTERVAL" in by_shot["t"].uncertainty_flags
    assert "UPSTREAM_UNCERTAIN_NEAR_BOUNDARY" in by_shot["t"].uncertainty_flags

    transition_only_shot = shots[1].model_copy(
        update={
            "start_frame_index": 0,
            "end_frame_index_exclusive": 2,
            "start_pts": 0,
            "end_pts": 80,
            "start_relative_time_us": 0,
            "end_relative_time_us": 80_000,
        }
    )
    transition_only = _collect(2, [transition_only_shot], config=config)
    transition_result = CoKey().select(transition_only, 2, config)
    assert transition_result.state == "UNKNOWN"
    assert transition_result.reason == "NO_ORDINARY_SHOT_SEGMENT"


def test_determinism_keyframe_identity_and_output_contract() -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    collection = _collect(20, [_shot(0, 20)], config=config)
    first = CoKey().select(collection, 4, config)
    second = CoKey().select(collection, 4, config)
    assert first == second
    for keyframe in first.keyframes:
        payload = (
            f"coframe.cokey/v0.1.1:{config.sha256}:{keyframe.shot_interval_id}:"
            f"{keyframe.frame.model_dump_json()}:"
        )
        assert keyframe.keyframe_id == hashlib.sha256(payload.encode()).hexdigest()
        assert keyframe.algorithm_version == "coframe.cokey/v0.1.1"
        assert keyframe.config_sha256 == config.sha256
        assert keyframe.frame.asset_id == SOURCE_ASSET


SOURCE_ASSET = "cokey-test"


def test_long_shot_candidate_cache_is_bounded() -> None:
    config = CokeyConfig(candidate_limit_per_shot=120, candidate_grid_ms=50)
    collection = _collect(500, [_shot(0, 500)], config=config)
    assert collection.peak_candidates_current_shot <= 120
    assert len(collection.by_shot["shot-0-500"]) <= 120
    assert collection.feature_cache_bytes_estimate > 0


@pytest.mark.parametrize(
    ("method", "expected_max"),
    [
        ("midpoint", 1),
        ("uniform", 3),
        ("cluster", 3),
        ("quality", 3),
        ("cokey-fixed-1", 1),
        ("cokey-fixed-2", 2),
    ],
)
def test_baselines_use_same_candidates_and_legal_budgets(method: str, expected_max: int) -> None:
    config = CokeyConfig(candidate_grid_ms=50, boundary_guard_ms=0)
    collection = _collect(15, [_shot(0, 15)], config=config)
    result = CoKey().select(collection, 3, config, method=method)  # type: ignore[arg-type]
    assert len(result.keyframes) <= expected_max
    assert all(0 <= row.frame.frame_index < 15 for row in result.keyframes)


def test_cancellation_is_visible() -> None:
    config = CokeyConfig(candidate_grid_ms=50)
    with pytest.raises(CokeyCancelled, match="cancelled"):
        CoKey().collect(
            _samples(8),
            [_shot(0, 8)],
            config,
            cancel=lambda: True,
        )


def test_no_shot_input_is_failure_not_success() -> None:
    config = CokeyConfig()
    from cokey.selector import CandidateCollection

    result = CoKey().select(CandidateCollection((), {}, 0, 0, 0), 10, config)
    assert result.state == "FAILED"
    assert result.reason == "NO_SHOT_SEGMENTS"
    assert not result.keyframes


def test_frozen_config_binds_current_source_and_parameters() -> None:
    frozen, config = load_frozen()
    assert frozen["algorithm_version"] == "coframe.cokey/v0.1.1"
    assert frozen["config_sha256"] == config.sha256
    assert frozen["parameter_tuning_after_final_natural_run"] is False


def test_candidate_time_must_be_within_half_open_shot() -> None:
    sample = next(_samples(1))
    shot = _shot(0, 1).model_copy(
        update={
            "start_relative_time_us": 1,
            "end_relative_time_us": 2,
            "end_frame_index_exclusive": 1,
        }
    )
    with pytest.raises(ValueError, match="relative time"):
        from cokey.features import extract_candidate

        extract_candidate(sample, shot)
