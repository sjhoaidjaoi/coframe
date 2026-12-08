from __future__ import annotations

from itertools import permutations

import pytest
from pydantic import ValidationError

from coalign import CoAlign
from coalign.contracts import (
    CoAlignAsset,
    CoAlignConfig,
    EvidencePoint,
    PairEvidence,
    TimeTransform,
)
from coalign.graph import build_alignment_graph, solve_affine


def _pair(
    a: str,
    b: str,
    offset_us: int,
    *,
    points: int = 8,
    status: str = "EXACT_SYNC",
    score: float = 0.9,
    point_weight: float = 0.9,
    step_us: int = 1_000_000,
    start_us: int = 0,
) -> PairEvidence:
    evidence = tuple(
        EvidencePoint(
            kind="AUDIO_HASH",
            left_time_us=start_us + index * step_us,
            right_time_us=start_us + index * step_us - offset_us,
            weight=point_weight,
            score_raw=min(1.0, point_weight + 0.05),
            producer_version="fixture/v1",
        )
        for index in range(points)
    )
    return PairEvidence(
        asset_a_id=a,
        asset_b_id=b,
        status=status,  # type: ignore[arg-type]
        offset_us=offset_us,
        uncertainty_us=10_000,
        score_raw=score,
        evidence=evidence,
        support_count=len(evidence),
        time_span_us=(points - 1) * step_us,
        time_cluster_count=len({row.left_time_us // 1_000_000 for row in evidence}),
        corroborating_modalities=("AUDIO_HASH", "VISUAL_GEOMETRY"),
    )


def _affine_pair(
    a: str,
    b: str,
    rate: float,
    bias_us: int,
    *,
    origin_us: int,
    span_us: int,
    points: int = 13,
) -> PairEvidence:
    step = span_us // (points - 1)
    evidence = tuple(
        EvidencePoint(
            kind="AUDIO_HASH",
            left_time_us=round(rate * (origin_us + index * step) + bias_us),
            right_time_us=origin_us + index * step,
            weight=0.9,
            score_raw=0.9,
            producer_version="fixture/v1",
        )
        for index in range(points)
    )
    return PairEvidence(
        asset_a_id=a,
        asset_b_id=b,
        status="EXACT_SYNC",
        offset_us=bias_us,
        uncertainty_us=10_000,
        score_raw=0.95,
        evidence=evidence,
        support_count=len(evidence),
        time_span_us=span_us,
        time_cluster_count=points,
        corroborating_modalities=("AUDIO_HASH", "VISUAL_GEOMETRY"),
    )


def test_translation_sign_components_and_disconnected_groups() -> None:
    config = CoAlignConfig(drift_min_time_span_us=100_000_000)
    pairs = [
        _pair("a", "b", 2_000_000),
        _pair("a", "c", 5_000_000),
        _pair("b", "c", 3_000_000),
        _pair("x", "y", -1_500_000),
    ]
    _, edges, components, _ = build_alignment_graph(
        {"a", "b", "c", "x", "y"},
        pairs,
        config,
    )
    assert all(edge.status == "ACCEPTED" for edge in edges)
    assert len(components) == 2
    by_assets = {component.asset_ids: component for component in components}
    abc = by_assets[("a", "b", "c")]
    transforms = {row.asset_id: row for row in abc.transforms}
    assert transforms["a"].b_us == 0
    assert transforms["b"].b_us == 2_000_000
    assert transforms["c"].b_us == 5_000_000
    xy = by_assets[("x", "y")]
    assert {row.asset_id: row.b_us for row in xy.transforms} == {
        "x": 0,
        "y": -1_500_000,
    }


@pytest.mark.parametrize("wrong_key", [("a", "b"), ("a", "c"), ("b", "c")])
@pytest.mark.parametrize("reverse_input", [False, True])
def test_low_reliability_error_edge_is_identified_in_every_position(
    wrong_key: tuple[str, str],
    reverse_input: bool,
) -> None:
    true = {("a", "b"): 2, ("a", "c"): 5, ("b", "c"): -3}
    pairs = []
    for (left, right), seconds in true.items():
        wrong = {left, right} == set(wrong_key)
        pairs.append(
            _pair(
                left,
                right,
                (30 if wrong else seconds) * 1_000_000,
                points=1 if wrong else 8,
                score=0.99 if wrong else 0.86,
                point_weight=0.62 if wrong else 0.90,
            )
        )
    if reverse_input:
        pairs.reverse()
    _, edges, components, _ = build_alignment_graph(
        {"a", "b", "c"},
        pairs,
        CoAlignConfig(drift_min_time_span_us=100_000_000),
    )
    rejected = {
        tuple(sorted((edge.asset_a_id, edge.asset_b_id)))
        for edge in edges
        if edge.status == "REJECTED"
    }
    assert rejected == {tuple(sorted(wrong_key))}
    assert len(components) == 1
    accepted = {
        (edge.asset_a_id, edge.asset_b_id, edge.delta_us)
        for edge in edges
        if edge.status == "ACCEPTED"
    }
    expected = {
        (left, right, seconds * 1_000_000)
        for (left, right), seconds in true.items()
        if {left, right} != set(wrong_key)
    }
    assert accepted == expected


def test_equal_weight_cycle_conflict_is_ambiguous_not_force_aligned() -> None:
    pairs = [
        _pair("a", "b", 2_000_000),
        _pair("a", "c", 5_000_000),
        _pair("b", "c", 30_000_000),
    ]
    _, edges, components, _ = build_alignment_graph(
        {"a", "b", "c"},
        pairs,
        CoAlignConfig(drift_min_time_span_us=100_000_000),
    )
    assert components == []
    assert {edge.status for edge in edges} == {"SUSPENDED"}
    assert all("CYCLE_CONFLICT_NOT_IDENTIFIABLE" in edge.reasons for edge in edges)


def test_input_order_and_reference_support_do_not_change_consensus() -> None:
    base = {
        ("a", "b"): _pair("a", "b", 2_000_000),
        ("a", "c"): _pair("a", "c", 5_000_000),
        ("b", "c"): _pair("b", "c", 31_000_000, points=1, score=0.99),
    }
    expected: tuple[dict[str, int], set[str]] | None = None
    for ordering in permutations(base):
        _, edges, components, _ = build_alignment_graph(
            {"a", "b", "c"},
            [base[key] for key in ordering],
            CoAlignConfig(drift_min_time_span_us=100_000_000),
        )
        rejected = {
            f"{edge.asset_a_id}{edge.asset_b_id}"
            for edge in edges
            if edge.status == "REJECTED"
        }
        biases = {row.asset_id: row.b_us for row in components[0].transforms}
        observed = (biases, rejected)
        if expected is None:
            expected = observed
        assert observed == expected


def test_exact_status_propagates_only_through_exact_evidence_paths() -> None:
    pairs = [
        _pair("a", "b", 2_000_000, status="EXACT_SYNC"),
        _pair("b", "c", 3_000_000, status="OFFSET_ONLY"),
    ]
    _, edges, components, _ = build_alignment_graph(
        {"a", "b", "c"},
        pairs,
        CoAlignConfig(drift_min_time_span_us=100_000_000),
    )
    assert all(edge.status == "ACCEPTED" for edge in edges)
    transforms = {row.asset_id: row for row in components[0].transforms}
    assert transforms["a"].status == "EXACT_SYNC"
    assert transforms["b"].status == "EXACT_SYNC"
    assert transforms["c"].status == "OFFSET_ONLY"
    assert "EXACT_PATH_TO_REFERENCE_NOT_PROVEN" in transforms["c"].reasons


def test_exact_pair_with_one_weak_anchor_is_not_an_exact_path() -> None:
    pair = _pair("a", "b", 2_000_000, points=1, point_weight=0.2)
    _, _, components, _ = build_alignment_graph(
        {"a", "b"},
        [pair],
        CoAlignConfig(drift_min_time_span_us=100_000_000),
    )
    transform = next(row for row in components[0].transforms if row.asset_id == "b")
    assert transform.status == "OFFSET_ONLY"


def test_bridge_edge_is_not_rejected_without_conflicting_cycle() -> None:
    pairs = [
        _pair("a", "b", 2_000_000),
        _pair("b", "c", 3_000_000, status="OFFSET_ONLY", points=2, score=0.45),
    ]
    _, edges, components, _ = build_alignment_graph(
        {"a", "b", "c"},
        pairs,
        CoAlignConfig(drift_min_time_span_us=100_000_000),
    )
    assert [edge.status for edge in edges] == ["ACCEPTED", "ACCEPTED"]
    assert len(components) == 1


@pytest.mark.parametrize(
    ("rate", "bias_us", "origin_us", "span_us"),
    [
        (1.003, -750_000, 10_000_000, 30_000_000),
        (1.003, -750_000, 10_000_000, 300_000_000),
        (0.997, 1_250_000, 50_000_000, 900_000_000),
        (1.0007, -20_000, -30_000_000, 600_000_000),
    ],
)
def test_affine_mapping_is_exact_at_nonzero_origin_and_long_spans(
    rate: float,
    bias_us: int,
    origin_us: int,
    span_us: int,
) -> None:
    config = CoAlignConfig(
        drift_min_time_span_us=30_000_000,
        drift_min_time_clusters=4,
        drift_min_points_per_asset=6,
    )
    pair = _affine_pair(
        "a",
        "b",
        rate,
        bias_us,
        origin_us=origin_us,
        span_us=span_us,
    )
    result, reason = solve_affine(["a", "b"], [pair], "a", config)
    assert reason is None
    assert result is not None
    fitted_rate, fitted_bias = result["b"]
    fitted = TimeTransform(
        asset_id="b",
        component_id="0" * 64,
        reference_asset_id="a",
        model_type="AFFINE",
        a_num=round(fitted_rate * 1_000_000),
        a_den=1_000_000,
        b_us=round(fitted_bias),
        valid_source_start_us=origin_us,
        valid_source_end_us=origin_us + span_us,
        evidence_start_us=origin_us,
        evidence_end_us=origin_us + span_us,
        uncertainty_us=20_000,
        status="EXACT_SYNC",
    )
    truth = TimeTransform(
        asset_id="b",
        component_id="0" * 64,
        reference_asset_id="a",
        model_type="AFFINE",
        a_num=round(rate * 1_000_000),
        a_den=1_000_000,
        b_us=bias_us,
        valid_source_start_us=origin_us,
        valid_source_end_us=origin_us + span_us,
        evidence_start_us=origin_us,
        evidence_end_us=origin_us + span_us,
        uncertainty_us=0,
        status="EXACT_SYNC",
    )
    for point in pair.evidence:
        assert (
            abs(
                fitted.map_us(point.right_time_us)
                - truth.map_us(point.right_time_us)
            )
            <= 5
        )


def test_affine_multi_asset_nonzero_origin_maps_each_source() -> None:
    config = CoAlignConfig(
        drift_min_time_span_us=30_000_000,
        drift_min_time_clusters=4,
        drift_min_points_per_asset=6,
    )
    pairs = [
        _affine_pair(
            "a", "b", 1.002, -400_000, origin_us=20_000_000, span_us=300_000_000
        ),
        _affine_pair(
            "a", "c", 0.998, 900_000, origin_us=20_000_000, span_us=300_000_000
        ),
    ]
    result, reason = solve_affine(["a", "b", "c"], pairs, "a", config)
    assert reason is None
    assert result is not None
    assert result["b"][0] == pytest.approx(1.002, abs=2e-6)
    assert result["c"][0] == pytest.approx(0.998, abs=2e-6)
    assert abs(result["b"][1] + 400_000) < 2_000
    assert abs(result["c"][1] - 900_000) < 2_000


def test_short_window_drift_is_not_identifiable() -> None:
    config = CoAlignConfig(drift_min_time_span_us=30_000_000)
    pair = _pair("a", "b", 2_000_000, points=4)
    result, reason = solve_affine(["a", "b"], [pair], "a", config)
    assert result is None
    assert reason == "DRIFT_TIME_SPAN_OR_CLUSTER_SUPPORT_INSUFFICIENT"


def test_non_exact_status_cannot_expose_offset() -> None:
    with pytest.raises(ValidationError):
        PairEvidence(
            asset_a_id="a",
            asset_b_id="b",
            status="EVENT_ONLY",
            offset_us=1,
            score_raw=0.5,
            support_count=0,
            time_span_us=0,
            time_cluster_count=0,
        )


def test_time_transform_maps_relative_source_time_exactly() -> None:
    _, _, components, _ = build_alignment_graph(
        {"a", "b"},
        [_pair("a", "b", 2_000_000)],
        CoAlignConfig(drift_min_time_span_us=100_000_000),
    )
    transform = next(row for row in components[0].transforms if row.asset_id == "b")
    assert transform.map_us(4_000_000) == 6_000_000


def test_isolated_asset_is_explicitly_unaligned() -> None:
    asset_hash = "0" * 64
    assets = [
        CoAlignAsset(
            asset_id=name,
            source_sha256=asset_hash,
            source_stream_index=0,
            duration_us=10_000_000,
            time_base_num=1,
            time_base_den=1_000_000,
            first_pts=0,
            first_relative_time_us=0,
            last_relative_time_us=9_000_000,
            audio_state="UNAVAILABLE",
            visual_state="UNAVAILABLE",
        )
        for name in ("a", "b", "isolated")
    ]
    result = CoAlign(CoAlignConfig(drift_min_time_span_us=100_000_000)).align(assets)
    assert result.unaligned_assets == ("a", "b", "isolated")
