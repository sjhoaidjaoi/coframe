from __future__ import annotations

from types import SimpleNamespace

import pytest

from coalign.contracts import CoAlignConfig
from coalign.matching import match_visual_evidence
from cosense.visual import VisualConfig


def _visual(key: str, time_us: int, *, uncertainty: tuple[str, ...] = ()) -> object:
    return SimpleNamespace(
        keyframe_id=key,
        frame=SimpleNamespace(relative_time_us=time_us),
        uncertainty=uncertainty,
    )


def test_visual_inliers_are_filtered_against_their_own_offsets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    left = (
        _visual("l2", 2_000_000),
        _visual("l0", 0),
        _visual("l1", 1_000_000),
    )
    right = (
        _visual("r0", 5_000_000),
        _visual("r2", 7_000_000),
        _visual("r1", 6_000_000),
    )

    def compare(left_row: object, right_row: object, _config: VisualConfig) -> object:
        return SimpleNamespace(
            kind="POSSIBLE_SHARED_CONTENT",
            geometry_inliers=40,
            rank_score=0.9,
            left_keyframe_id=left_row.keyframe_id,  # type: ignore[attr-defined]
            right_keyframe_id=right_row.keyframe_id,  # type: ignore[attr-defined]
            projected_overlap=0.6,
        )

    monkeypatch.setattr("coalign.matching.compare_visual", compare)
    result = match_visual_evidence(
        "a",
        "b",
        left,  # type: ignore[arg-type]
        right,  # type: ignore[arg-type]
        CoAlignConfig(drift_min_time_span_us=100_000_000),
        visual_config=VisualConfig(),
    )
    assert result.offset_us == -5_000_000
    assert {(point.left_time_us, point.right_time_us) for point in result.evidence} == {
        (0, 5_000_000),
        (1_000_000, 6_000_000),
        (2_000_000, 7_000_000),
    }


def test_visual_quality_risk_reduces_evidence_weight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    left = tuple(_visual(f"l{index}", index * 1_000_000) for index in range(4))
    right = tuple(
        _visual(
            f"r{index}",
            5_000_000 + index * 1_000_000,
            uncertainty=("LOW_TEXTURE",),
        )
        for index in range(4)
    )

    def compare(left_row: object, right_row: object, _config: VisualConfig) -> object:
        return SimpleNamespace(
            kind="POSSIBLE_SHARED_CONTENT",
            geometry_inliers=40,
            rank_score=1.0,
            left_keyframe_id=left_row.keyframe_id,  # type: ignore[attr-defined]
            right_keyframe_id=right_row.keyframe_id,  # type: ignore[attr-defined]
            projected_overlap=0.6,
        )

    monkeypatch.setattr("coalign.matching.compare_visual", compare)
    result = match_visual_evidence(
        "a",
        "b",
        left,  # type: ignore[arg-type]
        right,  # type: ignore[arg-type]
        CoAlignConfig(drift_min_time_span_us=100_000_000),
        visual_config=VisualConfig(),
    )
    assert result.evidence
    assert max(point.weight for point in result.evidence) <= 0.55
