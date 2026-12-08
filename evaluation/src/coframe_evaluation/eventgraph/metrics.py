"""Deterministic metrics for controlled EventGraph experiments."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from itertools import combinations
from typing import Any, Literal

from pydantic import Field

from eventgraph import EventGraphResult
from shot_baselines.contracts import Contract


class EventGraphMetricsResult(Contract):
    schema_version: Literal["coframe.eventgraph-evaluation/v1"] = (
        "coframe.eventgraph-evaluation/v1"
    )
    status: Literal[
        "VALID",
        "NO_TRUTH",
        "NO_PREDICTION",
        "ALGORITHM_FAILURE",
    ]
    pair_precision: float | None = Field(default=None, ge=0, le=1)
    pair_recall: float | None = Field(default=None, ge=0, le=1)
    pair_f1: float | None = Field(default=None, ge=0, le=1)
    adjusted_rand_index: float | None = Field(default=None, ge=-1, le=1)
    normalized_mutual_information: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )
    merged_event_count: int = Field(ge=0)
    split_event_count: int = Field(ge=0)
    unknown_ratio: float = Field(ge=0, le=1)
    duplicate_f1: float | None = Field(default=None, ge=0, le=1)
    order_accuracy: float | None = Field(default=None, ge=0, le=1)
    comparable_pairs: int = Field(ge=0)
    truth_candidates: int = Field(ge=0)
    predicted_candidates: int = Field(ge=0)
    assigned_truth_candidates: int = Field(ge=0)
    unassigned_truth_candidates: int = Field(ge=0)
    candidate_coverage: float = Field(ge=0, le=1)
    unpredicted_pair_errors: int = Field(ge=0)


def _predicted_clusters(result: EventGraphResult) -> dict[str, str]:
    return {
        candidate_id: event.event_id
        for event in result.events
        for candidate_id in event.candidate_ids
    }


def _ari(left: list[str], right: list[str]) -> float | None:
    if len(left) < 2:
        return None
    contingency: Counter[tuple[str, str]] = Counter(zip(left, right, strict=True))

    def pair_count(values: Counter[Any]) -> int:
        return sum(count * (count - 1) // 2 for count in values.values())

    sum_combinations = pair_count(contingency)
    left_combinations = pair_count(Counter(left))
    right_combinations = pair_count(Counter(right))
    total_combinations = len(left) * (len(left) - 1) // 2
    expected = left_combinations * right_combinations / max(1, total_combinations)
    maximum = 0.5 * (left_combinations + right_combinations)
    if abs(maximum - expected) <= 1e-15:
        return 1.0
    return max(-1.0, min(1.0, (sum_combinations - expected) / (maximum - expected)))


def _nmi(left: list[str], right: list[str]) -> float | None:
    if len(left) < 2:
        return None
    count = len(left)
    left_counts = Counter(left)
    right_counts = Counter(right)
    joint = Counter(zip(left, right, strict=True))
    mutual = sum(
        value / count * math.log((value * count) / (left_counts[a] * right_counts[b]))
        for (a, b), value in joint.items()
    )
    left_entropy = -sum(value / count * math.log(value / count) for value in left_counts.values())
    right_entropy = -sum(
        value / count * math.log(value / count) for value in right_counts.values()
    )
    if left_entropy <= 1e-15 and right_entropy <= 1e-15:
        return 1.0
    if left_entropy <= 1e-15 or right_entropy <= 1e-15:
        return 0.0
    denominator = math.sqrt(left_entropy * right_entropy)
    return max(0.0, min(1.0, mutual / denominator))


def evaluate_event_graph(
    result: EventGraphResult,
    truth: dict[str, str],
    *,
    duplicate_truth: set[tuple[str, str]] | None = None,
    order_truth: set[tuple[str, str]] | None = None,
) -> EventGraphMetricsResult:
    predicted = _predicted_clusters(result)
    ids = sorted(truth)
    assigned_ids = sorted(set(truth) & set(predicted))
    missing_ids = sorted(set(truth) - set(predicted))
    predicted_ids = {
        candidate_id: predicted.get(candidate_id, f"__MISSING__:{candidate_id}")
        for candidate_id in ids
    }
    predicted_pairs = {
        frozenset((left, right))
        for left, right in combinations(ids, 2)
        if predicted_ids[left] == predicted_ids[right]
    }
    truth_pairs = {
        frozenset((left, right))
        for left, right in combinations(ids, 2)
        if truth[left] == truth[right]
    }
    true_positive = len(predicted_pairs & truth_pairs)
    precision = (
        true_positive / len(predicted_pairs)
        if predicted_pairs
        else None
    )
    recall = true_positive / len(truth_pairs) if truth_pairs else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None
        and recall is not None
        and precision + recall > 0
        else (0.0 if truth_pairs or predicted_pairs else None)
    )
    truth_by_event: dict[str, set[str]] = defaultdict(set)
    predicted_by_event: dict[str, set[str]] = defaultdict(set)
    for candidate_id in ids:
        truth_by_event[truth[candidate_id]].add(candidate_id)
        predicted_by_event[predicted_ids[candidate_id]].add(candidate_id)
    merged = sum(
        len({truth[candidate_id] for candidate_id in members}) > 1
        for members in predicted_by_event.values()
    )
    split = sum(
        len(
            {
                predicted_ids[candidate_id]
                for candidate_id in members
            }
        )
        > 1
        for members in truth_by_event.values()
    )
    duplicate_predicted = {
        frozenset(pair)
        for group in result.duplicates
        for pair in combinations(group.candidate_ids, 2)
    }
    duplicate_f1: float | None = None
    if duplicate_truth is not None:
        id_set = set(ids)
        duplicate_predicted = {
            pair for pair in duplicate_predicted if pair <= id_set
        }
        duplicate_truth_sets = {
            frozenset(pair) for pair in duplicate_truth if frozenset(pair) <= id_set
        }
        tp = len(duplicate_predicted & duplicate_truth_sets)
        p = (
            tp / len(duplicate_predicted)
            if duplicate_predicted
            else None
        )
        r = (
            tp / len(duplicate_truth_sets)
            if duplicate_truth_sets
            else None
        )
        duplicate_f1 = (
            2 * p * r / (p + r)
            if p is not None and r is not None and p + r > 0
            else (
                0.0
                if duplicate_predicted or duplicate_truth_sets
                else None
            )
        )
    order_accuracy: float | None = None
    if order_truth is not None:
        event_node = {
            event.event_id: f"node:EVENT:{event.event_id}" for event in result.events
        }
        candidate_event = {
            candidate_id: event.event_id
            for event in result.events
            for candidate_id in event.candidate_ids
        }
        valid_order_truth = {
            (left, right)
            for left, right in order_truth
            if left in truth and right in truth
        }
        observed = {
            (left.event_id, right.event_id)
            for left in result.events
            for right in result.events
            if any(
                edge.source_node_id == event_node[left.event_id]
                and edge.target_node_id == event_node[right.event_id]
                and edge.relation == "BEFORE"
                for edge in result.edges
            )
        }
        correct = sum(
            left in candidate_event
            and right in candidate_event
            and (candidate_event[left], candidate_event[right]) in observed
            for left, right in valid_order_truth
        )
        order_accuracy = (
            correct / len(valid_order_truth) if valid_order_truth else None
        )
    unknown = sum(row.status == "UNKNOWN" for row in result.assessments)
    status: Literal[
        "VALID",
        "NO_TRUTH",
        "NO_PREDICTION",
        "ALGORITHM_FAILURE",
    ]
    if result.status in {
        "PAIR_BUDGET_EXCEEDED",
        "CONSTRAINT_CONFLICT",
        "FAILED",
    }:
        status = "ALGORITHM_FAILURE"
    elif not truth or not truth_pairs:
        status = "NO_TRUTH"
    elif not assigned_ids:
        status = "NO_PREDICTION"
    else:
        status = "VALID"
    candidate_coverage = len(assigned_ids) / max(1, len(ids))
    return EventGraphMetricsResult(
        status=status,
        pair_precision=precision,
        pair_recall=recall,
        pair_f1=f1,
        adjusted_rand_index=_ari(
            [truth[candidate_id] for candidate_id in ids],
            [predicted_ids[candidate_id] for candidate_id in ids],
        ),
        normalized_mutual_information=_nmi(
            [truth[candidate_id] for candidate_id in ids],
            [predicted_ids[candidate_id] for candidate_id in ids],
        ),
        merged_event_count=merged,
        split_event_count=split,
        unknown_ratio=unknown / max(1, len(result.assessments)),
        duplicate_f1=duplicate_f1,
        order_accuracy=order_accuracy,
        comparable_pairs=len(ids) * (len(ids) - 1) // 2,
        truth_candidates=len(ids),
        predicted_candidates=len(set(predicted) & set(truth)),
        assigned_truth_candidates=len(assigned_ids),
        unassigned_truth_candidates=len(missing_ids),
        candidate_coverage=candidate_coverage,
        unpredicted_pair_errors=sum(
            truth[left] == truth[right]
            for left, right in combinations(missing_ids, 2)
        ),
    )


__all__ = ["EventGraphMetricsResult", "evaluate_event_graph"]
