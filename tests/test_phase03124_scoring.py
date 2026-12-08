from __future__ import annotations

from fractions import Fraction

from coframe_evaluation.coshot_phase03124.scoring import (
    _frame_timing,
    _iou,
    _match_intervals,
    score_asset,
)


def _frames(times_us: list[int], *, final_duration_us: int = 100_000) -> list[dict[str, object]]:
    return [
        {
            "frame_index": index,
            "relative_time_us": time_us,
            "duration_us": final_duration_us if index == len(times_us) - 1 else None,
            "duration_pts": None,
            "time_base_num": None,
            "time_base_den": None,
        }
        for index, time_us in enumerate(times_us)
    ]


def _decision(
    start: int,
    end: int | None,
    *,
    kind: str = "DISSOLVE",
    start_us: int | None = None,
    end_us: int | None = None,
    continuation_of: str | None = None,
) -> dict[str, object]:
    return {
        "anchor": {
            "frame_index": start,
            "relative_time_us": start * 100_000 if start_us is None else start_us,
        },
        "selected": {
            "kind": kind,
            "end_frame": (
                {
                    "frame_index": end,
                    "relative_time_us": end * 100_000 if end_us is None else end_us,
                }
                if end is not None
                else None
            ),
        },
        "continuation_of": continuation_of,
        "category": kind,
    }


def _reference(start: int, end: int | None, *, kind: str = "DISSOLVE") -> dict[str, object]:
    return {"start_frame": start, "end_frame": end, "kind": kind}


def test_gradual_match_maximizes_cardinality_before_total_iou() -> None:
    first = _decision(0, 9)
    second = _decision(2, 12)
    left = _reference(0, 10)
    right = _reference(5, 15)
    times = [index * 100_000 for index in range(16)]
    matches = _match_intervals([first, second], [left, right], times)
    assert len(matches) == 2
    assert [(prediction, reference) for prediction, reference, _ in matches] == [
        (first, left),
        (second, right),
    ]


def test_vfr_interval_uses_time_not_frame_distance() -> None:
    times = [0, 1_000_000, 2_000_000, 3_000_000, 4_000_000, 10_000_000]
    prediction = _decision(0, 4, start_us=0, end_us=4_000_000)
    reference = _reference(0, 5)
    assert _iou(prediction, reference, times) == Fraction(2, 5)
    assert _match_intervals([prediction], [reference], times) == []


def test_iou_threshold_boundary_and_half_open_adjacency() -> None:
    times = [0, 1_000_000, 2_000_000, 3_000_000, 4_000_000]
    exact_threshold = _decision(0, 2, start_us=0, end_us=2_000_000)
    assert _iou(exact_threshold, _reference(0, 4), times) == 1 / 2
    assert len(_match_intervals([exact_threshold], [_reference(0, 4)], times)) == 1
    adjacent = _decision(2, 3, start_us=2_000_000, end_us=3_000_000)
    assert _iou(adjacent, _reference(0, 2), times) == 0


def test_competing_candidates_use_one_to_one_maximum_cardinality_then_iou() -> None:
    times = [index * 100_000 for index in range(20)]
    broad = _decision(0, 10, start_us=0, end_us=1_000_000)
    precise = _decision(0, 4, start_us=0, end_us=400_000)
    other = _decision(10, 18, start_us=1_000_000, end_us=1_800_000)
    references = [_reference(0, 5), _reference(10, 18)]
    matches = _match_intervals([broad, precise, other], references, times)
    assert len(matches) == 2
    assert {
        (left["anchor"]["relative_time_us"], right["start_frame"]) for left, right, _ in matches
    } == {(0, 0), (1_000_000, 10)}
    assert next(score for left, _, score in matches if left is precise) == Fraction(4, 5)


def test_frame_timing_uses_exact_final_duration_for_vfr_eof() -> None:
    frames = [
        {
            "relative_time_us": 1_000_000,
            "duration_us": None,
            "duration_pts": 1,
            "time_base_num": 1001,
            "time_base_den": 30_000,
        },
        {
            "relative_time_us": 2_000_000,
            "duration_us": None,
            "duration_pts": 1,
            "time_base_num": 1,
            "time_base_den": 15_360,
        },
    ]
    times, duration_us = _frame_timing(frames)
    assert times == [1_000_000, 2_000_000]
    assert duration_us == 2_000_000 + round(1_000_000 / 15_360)


def test_final_frame_duration_supports_different_rational_time_bases() -> None:
    for numerator, denominator, duration_pts in ((1, 15_360, 1_536), (1001, 30_000, 3_000)):
        frames = [
            {
                "relative_time_us": 1_000_000,
                "duration_us": None,
                "duration_pts": duration_pts,
                "time_base_num": numerator,
                "time_base_den": denominator,
            }
        ]
        _, duration_us = _frame_timing(frames)
        assert duration_us == 1_000_000 + round(duration_pts * numerator * 1_000_000 / denominator)


def test_vfr_duration_drives_false_alarm_per_minute_denominator() -> None:
    times = [0, 500_000, 5_000_000, 9_000_000]
    frames = _frames(times, final_duration_us=1_000_000)
    references = [_reference(1, None, kind="HARD_CUT")]
    decisions = [
        _decision(1, None, kind="HARD_CUT", start_us=500_000),
        _decision(3, None, kind="HARD_CUT", start_us=9_000_000),
    ]
    result = score_asset("vfr", decisions, references, frames)
    assert result["duration_us"] == 10_000_000
    assert result["hard_cut"]["tp"] == 1
    assert result["hard_cut"]["fp"] == 1


def test_candidate_metrics_do_not_mix_with_primary_final_boundaries() -> None:
    times = [index * 100_000 for index in range(20)]
    frames = _frames(times)
    references = [_reference(5, None, kind="HARD_CUT")]
    decisions = [
        _decision(5, None, kind="HARD_CUT"),
        _decision(5, None, kind="HARD_CUT", continuation_of="candidate-0"),
    ]
    result = score_asset("separate", decisions, references, frames)
    assert result["hard_cut"]["tp"] == 1
    assert result["hard_cut"]["fp"] == 0
    assert result["edit_candidates"]["tp"] == 1
    assert result["edit_candidates"]["fp"] == 1
    assert "All HARD_CUT" in result["edit_candidates"]["definition"]
