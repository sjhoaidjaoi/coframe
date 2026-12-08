"""B4 bounded grouping, voting, representative selection, and failure tests."""

from __future__ import annotations

import json
from fractions import Fraction

import pytest

from coframe_contracts.time import TimeBase, ticks_to_us
from shot_baselines.b4_evidence_fusion import (
    ALGORITHM_VERSION,
    B4EvidenceFusionDetector,
    B4InputError,
    B4Parameters,
    fuse_asset,
)
from shot_baselines.contracts import Detection, FrameIdentity

BASE = TimeBase(1, 1_000)
SOURCE = "a" * 64


def _identity(index: int, *, first: int = 0, step: int = 40) -> FrameIdentity:
    pts = first + index * step
    return FrameIdentity(
        asset_id="b4-test",
        source_sha256=SOURCE,
        source_stream_index=2,
        frame_index=index,
        pts=pts,
        first_pts=first,
        time_base_num=BASE.numerator,
        time_base_den=BASE.denominator,
        source_time_us=ticks_to_us(pts, BASE),
        relative_time_us=ticks_to_us(pts - first, BASE),
    )


def _event(
    algorithm: str,
    index: int,
    *,
    score: float = 0.8,
    pts: int | None = None,
    first: int = 0,
    duplicate: str = "",
) -> Detection:
    frame = _identity(index, first=first)
    if pts is not None:
        frame = frame.model_copy(
            update={
                "pts": pts,
                "source_time_us": ticks_to_us(pts, BASE),
                "relative_time_us": ticks_to_us(pts - first, BASE),
            }
        )
    return Detection(
        detection_id=f"{algorithm}-{index}-{duplicate or 'a'}",
        algorithm_version=f"{algorithm}-test/v1",
        config_sha256=algorithm[0] * 64,
        kind="HARD_CUT",
        start=frame,
        score=score,
        evidence={"threshold": score},
    )


def _parameters(
    vote: int = 2,
    tolerance_us: int = 100_000,
    strategy: str = "median_closest",
    doublet: int = 0,
) -> dict[str, object]:
    return B4Parameters(vote, tolerance_us, strategy, doublet).as_parameters()


def test_three_algorithms_same_boundary_vote_three():
    events = [_event(name, 20) for name in ("b1", "b2", "b3")]
    (fused,) = fuse_asset(events, _parameters(vote=3))
    assert fused.start == events[0].start
    assert fused.evidence["contributors"] == "b1,b2,b3"
    assert fused.evidence["vote_count"] == 3
    assert fused.algorithm_version == ALGORITHM_VERSION


@pytest.mark.parametrize(("present", "vote"), [("b1", 1), ("b2", 1), ("b3", 1)])
def test_single_algorithm_detection_can_form_one_of_three_vote(present, vote):
    events = [_event(present, 20)]
    assert [event.start.frame_index for event in fuse_asset(events, _parameters(vote=vote))] == [20]


def test_two_algorithms_at_different_positions_are_aligned():
    events = [
        _event("b1", 20),
        _event("b2", 20, pts=20 * 40 + 40),
        _event("b3", 20, pts=20 * 40 + 80),
    ]
    (fused,) = fuse_asset(events, _parameters(vote=2, tolerance_us=100_000))
    payload = json.loads(str(fused.evidence["candidate_times"]))
    assert [item["algorithm"] for item in payload] == ["b1", "b2", "b3"]
    assert fused.evidence["candidate_time_span_us"] == "80000"


def test_neighboring_boundaries_are_not_transitively_merged():
    events = [
        _event("b1", 20),
        _event("b2", 23),
        _event("b1", 28),
    ]
    fused = fuse_asset(events, _parameters(vote=1, tolerance_us=100_000))
    assert [event.start.frame_index for event in fused] == [20, 23, 28]


def test_same_algorithm_duplicate_contributes_only_one_vote_and_is_explained():
    events = [
        _event("b1", 20, score=0.7, duplicate="low"),
        _event("b1", 20, score=0.9, duplicate="high"),
        _event("b2", 20),
    ]
    (fused,) = fuse_asset(events, _parameters(vote=2))
    assert fused.evidence["vote_count"] == 2
    excluded = json.loads(str(fused.evidence["excluded_candidates"]))
    assert excluded[0]["reason"].startswith("DUPLICATE_ALGORITHM")


@pytest.mark.parametrize(
    ("tolerance_us", "expected"),
    [
        (0, []),
        (50_000, []),
        (100_000, [20]),
        (150_000, [20]),
    ],
)
def test_alignment_tolerance_grid(tolerance_us, expected):
    events = [_event("b1", 20), _event("b2", 22)]
    fused = fuse_asset(events, _parameters(vote=2, tolerance_us=tolerance_us))
    assert [event.start.frame_index for event in fused] == expected


def test_representative_strategies_return_an_existing_candidate_frame():
    events = [
        _event("b1", 20),
        _event("b2", 21, pts=20 * 40 + 40),
        _event("b3", 22, pts=20 * 40 + 80),
    ]
    identities = {event.start for event in events}
    for strategy in ("median_closest", "minimum_total_distance", "fixed_priority"):
        (fused,) = fuse_asset(events, _parameters(vote=3, strategy=strategy))
        assert fused.start in identities
        assert fused.evidence["representative_strategy"] == strategy


def test_vfr_nonzero_and_large_pts_round_trip_exactly():
    first = 2**56 + 17
    base = TimeBase(1, 90_000)
    times = (first, first + 3_001, first + 8_000, first + 16_007)
    identities = [
        FrameIdentity(
            asset_id="b4-vfr",
            source_sha256=SOURCE,
            source_stream_index=3,
            frame_index=index,
            pts=pts,
            first_pts=first,
            time_base_num=base.numerator,
            time_base_den=base.denominator,
            source_time_us=ticks_to_us(pts, base),
            relative_time_us=ticks_to_us(pts - first, base),
        )
        for index, pts in enumerate(times)
    ]
    events = [
        Detection(
            detection_id=f"{name}-vfr",
            algorithm_version=f"{name}-test/v1",
            config_sha256=name[0] * 64,
            kind="HARD_CUT",
            start=identities[2],
            score=0.8,
            evidence={},
        )
        for name in ("b1", "b2", "b3")
    ]
    (fused,) = fuse_asset(events, _parameters(vote=3, tolerance_us=0))
    assert fused.start == identities[2]
    assert fused.start.source_time == Fraction(times[2] - first + first, 90_000)


def test_output_is_deterministic_and_preserves_frame_identity():
    events = [
        _event(name, 20, score=0.8 + offset / 10) for offset, name in enumerate(("b1", "b2", "b3"))
    ]
    first = fuse_asset(events, _parameters(vote=2))
    second = fuse_asset(events, _parameters(vote=2))
    assert first == second
    assert first[0].detection_id.startswith("b4-")
    assert first[0].start == events[0].start


def test_empty_and_missing_candidates_are_not_applicable_not_synthetic_false_negatives():
    assert fuse_asset([], _parameters()) == []
    detector = B4EvidenceFusionDetector()
    assert list(detector.fuse({"asset-a": [], "asset-b": []}, _parameters())) == []


@pytest.mark.parametrize("index", [-1])
def test_invalid_boundary_frame_is_rejected(index):
    with pytest.raises(ValueError):
        _event("b1", index)


def test_first_frame_candidate_is_rejected_by_fusion():
    event = _event("b1", 1)
    event = event.model_copy(update={"start": event.start.model_copy(update={"frame_index": 0})})
    with pytest.raises(B4InputError, match="CANNOT_BE_FIRST_FRAME"):
        fuse_asset([event], _parameters())


def test_mixed_sources_are_rejected_without_mutating_inputs():
    left = _event("b1", 20)
    right = _event("b2", 20).model_copy(
        update={"start": _event("b2", 20).start.model_copy(update={"asset_id": "b4-other"})}
    )
    events = [left, right]
    before = list(events)
    with pytest.raises(B4InputError, match="MIXED_SOURCE"):
        fuse_asset(events, _parameters())
    assert events == before


def test_doublet_suppression_is_explicit_and_repeatable():
    events = [
        _event("b1", 20),
        _event("b2", 20),
        _event("b1", 22),
        _event("b2", 22),
    ]
    assert fuse_asset(events, _parameters(vote=2, tolerance_us=0, doublet=3)) == []
    assert len(fuse_asset(events, _parameters(vote=2, tolerance_us=0, doublet=0))) == 2


def test_configuration_hash_includes_every_strategy_field():
    hashes = {
        B4Parameters(1, 0, "median_closest", 0).sha256,
        B4Parameters(2, 50_000, "minimum_total_distance", 0).sha256,
        B4Parameters(3, 100_000, "fixed_priority", 2).sha256,
    }
    assert len(hashes) == 3
