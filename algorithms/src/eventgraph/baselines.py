"""Simple event-clustering baselines for controlled Phase 05 comparisons."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from itertools import combinations
from typing import Literal

from pydantic import Field

from eventgraph.contracts import EventGraphConfig, EventShot, EventUserConstraint
from eventgraph.core import _cosine, _jaccard, assess_candidates, extract_event_candidates
from shot_baselines.contracts import Contract

BaselineName = Literal[
    "FILE_TIME",
    "VISUAL_ONLY",
    "SEMANTIC_ONLY",
    "FIXED_WEIGHT",
    "UNCONSTRAINED",
]


class BaselineResult(Contract):
    schema_version: Literal["coframe.eventgraph-baseline/v1"] = (
        "coframe.eventgraph-baseline/v1"
    )
    name: BaselineName
    clusters: tuple[tuple[str, ...], ...]
    pair_scores: dict[str, float] = Field(default_factory=dict)
    warnings: tuple[str, ...] = ()


def _components(
    ids: Sequence[str],
    linked: set[tuple[str, str]],
) -> tuple[tuple[str, ...], ...]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for left, right in linked:
        adjacency[left].add(right)
        adjacency[right].add(left)
    seen: set[str] = set()
    result: list[tuple[str, ...]] = []
    for root in sorted(ids):
        if root in seen:
            continue
        queue = [root]
        seen.add(root)
        members: list[str] = []
        while queue:
            node = queue.pop()
            members.append(node)
            for neighbor in sorted(adjacency[node]):
                if neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(neighbor)
        result.append(tuple(sorted(members)))
    return tuple(result)


def _run_baseline(
    name: BaselineName,
    shots: Sequence[EventShot],
    score: Callable[[object, object], float | None],
    threshold: float,
) -> BaselineResult:
    config = EventGraphConfig()
    candidates = [
        candidate
        for shot in sorted(shots, key=lambda row: row.shot_id)
        for candidate in extract_event_candidates(shot, config)
    ]
    linked: set[tuple[str, str]] = set()
    scores: dict[str, float] = {}
    for left, right in combinations(candidates, 2):
        value = score(left, right)
        if value is None:
            continue
        key = "|".join(sorted((left.candidate_id, right.candidate_id)))
        scores[key] = value
        if value >= threshold:
            linked.add((left.candidate_id, right.candidate_id))
    return BaselineResult(
        name=name,
        clusters=_components(
            [row.candidate_id for row in candidates],
            linked,
        ),
        pair_scores=scores,
        warnings=(
            "BASELINE_SINGLE_LINKAGE_MAY_CHAIN",
            "BASELINE_USES_CONTROLLED_ENGINEERING_INPUTS",
        ),
    )


def file_time_baseline(
    shots: Sequence[EventShot],
    *,
    window_us: int = 2_000_000,
) -> BaselineResult:
    def score(left: object, right: object) -> float | None:
        left_start = float(left.start_us)  # type: ignore[attr-defined]
        right_start = float(right.start_us)  # type: ignore[attr-defined]
        distance = abs(left_start - right_start)
        return max(0.0, 1.0 - distance / max(1, window_us))

    return _run_baseline("FILE_TIME", shots, score, 0.5)


def visual_baseline(
    shots: Sequence[EventShot],
    *,
    threshold: float = 0.72,
) -> BaselineResult:
    return _run_baseline(
        "VISUAL_ONLY",
        shots,
        lambda left, right: _cosine(
            left.visual_embedding,  # type: ignore[attr-defined]
            right.visual_embedding,  # type: ignore[attr-defined]
        ),
        threshold,
    )


def semantic_baseline(
    shots: Sequence[EventShot],
    *,
    threshold: float = 0.60,
) -> BaselineResult:
    def score(left: object, right: object) -> float | None:
        values = [
            value
            for value in (
                _jaccard(
                    left.scene_labels,  # type: ignore[attr-defined]
                    right.scene_labels,  # type: ignore[attr-defined]
                ),
                _jaccard(
                    left.activity_labels,  # type: ignore[attr-defined]
                    right.activity_labels,  # type: ignore[attr-defined]
                ),
                _jaccard(
                    left.speech_tokens,  # type: ignore[attr-defined]
                    right.speech_tokens,  # type: ignore[attr-defined]
                ),
            )
            if value is not None
        ]
        return sum(values) / len(values) if values else None

    return _run_baseline("SEMANTIC_ONLY", shots, score, threshold)


def fixed_weight_baseline(
    shots: Sequence[EventShot],
    *,
    threshold: float = 0.62,
) -> BaselineResult:
    config = EventGraphConfig()
    candidates = [
        candidate
        for shot in shots
        for candidate in extract_event_candidates(shot, config)
    ]
    linked: set[tuple[str, str]] = set()
    scores: dict[str, float] = {}
    for left, right in combinations(candidates, 2):
        assessment = assess_candidates(left, right, config, ())
        key = "|".join(sorted((left.candidate_id, right.candidate_id)))
        scores[key] = assessment.score_raw
        if assessment.score_raw >= threshold:
            linked.add((left.candidate_id, right.candidate_id))
    return BaselineResult(
        name="FIXED_WEIGHT",
        clusters=_components(
            [row.candidate_id for row in candidates],
            linked,
        ),
        pair_scores=scores,
        warnings=(
            "FIXED_WEIGHT_IGNORES_STRICT_MULTIMODAL_SUPPORT_GATE",
            "UNCONSTRAINED_SINGLE_LINKAGE",
        ),
    )


def unconstrained_baseline(
    shots: Sequence[EventShot],
    constraints: Sequence[EventUserConstraint],
    *,
    threshold: float = 0.55,
) -> BaselineResult:
    config = EventGraphConfig()
    candidates = [
        candidate
        for shot in shots
        for candidate in extract_event_candidates(shot, config)
    ]
    linked: set[tuple[str, str]] = set()
    scores: dict[str, float] = {}
    for left, right in combinations(candidates, 2):
        assessment = assess_candidates(left, right, config, ())
        key = "|".join(sorted((left.candidate_id, right.candidate_id)))
        scores[key] = assessment.score_raw
        if assessment.score_raw >= threshold:
            linked.add((left.candidate_id, right.candidate_id))
    return BaselineResult(
        name="UNCONSTRAINED",
        clusters=_components(
            [row.candidate_id for row in candidates],
            linked,
        ),
        pair_scores=scores,
        warnings=(
            "USER_CONSTRAINTS_REMOVED",
            "ALL_SOFT_LINKS_MAY_CHAIN",
        ),
    )


__all__ = [
    "BaselineResult",
    "file_time_baseline",
    "fixed_weight_baseline",
    "semantic_baseline",
    "unconstrained_baseline",
    "visual_baseline",
]
