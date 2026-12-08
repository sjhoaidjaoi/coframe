from __future__ import annotations

import hashlib

from coframe_evaluation.eventgraph.metrics import evaluate_event_graph
from eventgraph import EventGraph, EventGraphConfig, EventShot, EventUserConstraint
from eventgraph.core import extract_event_candidates


def _shot(name: str) -> EventShot:
    return EventShot(
        shot_id=name,
        interval_id=f"interval-{name}",
        asset_id=f"asset-{name}",
        viewpoint_id=f"view-{name}",
        source_sha256=hashlib.sha256(name.encode()).hexdigest(),
        start_us=0,
        end_us=5_000_000,
        mapped_start_us=0,
        mapped_end_us=5_000_000,
        alignment_component_id="component-a",
        alignment_status="EXACT_SYNC",
        quality_score=0.8,
        visual_embedding=(1.0, 0.0, 0.0),
        visual_hash=hashlib.sha256(f"phash:{name}".encode()).hexdigest()[:16],
        audio_tokens=("audio",),
        speech_tokens=(),
        keyframe_ids=("key",),
    )


def _truth(shots: list[EventShot]) -> dict[str, str]:
    return {
        candidate.candidate_id: "event-1" if shot.shot_id in {"a", "b"} else "event-2"
        for shot in shots
        for candidate in extract_event_candidates(shot, EventGraphConfig())
    }


def test_pair_budget_failure_does_not_report_perfect_metrics() -> None:
    shots = [_shot(name) for name in ("a", "b", "c")]
    result = EventGraph(EventGraphConfig(max_candidate_pairs=1)).build(shots)
    metric = evaluate_event_graph(result, _truth(shots))
    assert result.status == "PAIR_BUDGET_EXCEEDED"
    assert metric.status == "ALGORITHM_FAILURE"
    assert metric.pair_precision is None
    assert metric.pair_f1 == 0.0
    assert metric.candidate_coverage == 0
    assert metric.unassigned_truth_candidates == 3


def test_unpredicted_truth_candidates_are_counted_as_recall_failures() -> None:
    shots = [_shot(name) for name in ("a", "b", "c")]
    result = EventGraph().build(
        shots,
        constraints=[
            EventUserConstraint(
                source_shot_id="a",
                target_shot_id="b",
                relation="SAME_EVENT",
                source_ref="controlled:ab",
            ),
            EventUserConstraint(
                source_shot_id="b",
                target_shot_id="c",
                relation="SAME_EVENT",
                source_ref="controlled:bc",
            ),
            EventUserConstraint(
                source_shot_id="a",
                target_shot_id="c",
                relation="DIFFERENT_EVENT",
                source_ref="controlled:ac-conflict",
            ),
        ],
    )
    metric = evaluate_event_graph(result, _truth(shots))
    assert result.status == "CONSTRAINT_CONFLICT"
    assert metric.status == "ALGORITHM_FAILURE"
    assert metric.unassigned_truth_candidates == 3
    assert metric.pair_recall == 0.0


def test_ari_keeps_negative_values_and_nmi_handles_degenerate_clusters() -> None:
    shots = [_shot(name) for name in ("a", "b", "c")]
    result = EventGraph().build(shots)
    truth = _truth(shots)
    metric = evaluate_event_graph(result, truth)
    assert metric.status == "VALID"
    assert metric.adjusted_rand_index is not None
    assert -1.0 <= metric.adjusted_rand_index <= 1.0
    assert metric.normalized_mutual_information is not None


def test_order_accuracy_does_not_drop_missing_predictions() -> None:
    shots = [_shot(name) for name in ("a", "b")]
    result = EventGraph().build(shots)
    truth = _truth(shots)
    ids = sorted(truth)
    metric = evaluate_event_graph(
        result,
        truth,
        order_truth={(ids[0], ids[1])},
    )
    assert metric.order_accuracy is not None
    assert 0.0 <= metric.order_accuracy <= 1.0
