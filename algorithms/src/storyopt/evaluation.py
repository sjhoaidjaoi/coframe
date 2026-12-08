"""Independent engineering metrics for StoryOpt and fair baselines."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from storyopt.baselines import BaselineSelection
from storyopt.contracts import StoryOptInput
from storyopt.core import materialize_selection, optimize_story


@dataclass(frozen=True, slots=True)
class StoryEngineeringMetric:
    method: str
    status: Literal["VALID", "INFEASIBLE", "INVALID", "UNKNOWN"]
    hard_constraint_satisfaction: float
    target_duration_error_us: int
    important_event_coverage: float
    redundancy_ratio: float
    available_material_usage: float
    timeline_legal: bool
    soft_objective_score: float | None
    elapsed_ms: float
    failure_reason: str | None


def _metric_for_selection(
    story_input: StoryOptInput,
    selection: BaselineSelection,
    elapsed_ms: float,
) -> StoryEngineeringMetric:
    candidates = {row.candidate_id: row for row in story_input.candidates}
    selected = tuple(
        candidates[candidate_id]
        for candidate_id in selection.candidate_ids
        if candidate_id in candidates
    )
    if not selected:
        return StoryEngineeringMetric(
            method=selection.name,
            status="INFEASIBLE",
            hard_constraint_satisfaction=0.0,
            target_duration_error_us=abs(
                story_input.intent.target_duration_us or 0
            ),
            important_event_coverage=0.0,
            redundancy_ratio=0.0,
            available_material_usage=0.0,
            timeline_legal=False,
            soft_objective_score=None,
            elapsed_ms=elapsed_ms,
            failure_reason="EMPTY_SELECTION",
        )
    timeline = materialize_selection(story_input, selected)
    from storyopt.validation import validate_timeline

    validation = validate_timeline(timeline, story_input)
    important = {
        row.event_id
        for row in story_input.events
        if row.must_include or row.importance >= 0.70
    }
    selected_events = {
        row.event_id for row in selected if row.event_id is not None
    }
    important_coverage = (
        len(important & selected_events) / len(important)
        if important
        else 1.0
    )
    selected_sources = {
        (row.source_sha256, row.shot_id) for row in selected
    }
    available_sources = {
        (row.source_sha256, row.shot_id)
        for row in story_input.candidates
        if row.authorization_ok and row.authorization_refs
    }
    duplicate_count = len(selected) - len(selected_sources)
    hard_rows = [
        row
        for row in validation.issues
        if row.startswith(
            (
                "TARGET_",
                "ASPECT_",
                "EXCLUDED_",
                "MUST_",
                "ORIGINAL_",
                "REQUIRED_",
                "MUSIC_",
                "CLIP_AUTHORIZATION",
                "CLIP_SOURCE",
            )
        )
    ]
    checked = max(1, len(story_input.intent.hard_constraints))
    hard_satisfaction = max(0.0, 1.0 - len(hard_rows) / checked)
    return StoryEngineeringMetric(
        method=selection.name,
        status="VALID" if validation.status == "VALID" else "INVALID",
        hard_constraint_satisfaction=hard_satisfaction,
        target_duration_error_us=(
            abs(
                timeline.total_duration_us
                - story_input.intent.target_duration_us
            )
            if story_input.intent.target_duration_us is not None
            else 0
        ),
        important_event_coverage=important_coverage,
        redundancy_ratio=duplicate_count / max(1, len(selected)),
        available_material_usage=len(selected_sources)
        / max(1, len(available_sources)),
        timeline_legal=validation.status == "VALID",
        soft_objective_score=None,
        elapsed_ms=elapsed_ms,
        failure_reason=(
            None
            if validation.status == "VALID"
            else ",".join(validation.issues[:8])
        ),
    )


def evaluate_storyopt(story_input: StoryOptInput) -> StoryEngineeringMetric:
    result = optimize_story(story_input)
    if result.status != "FEASIBLE" or result.timeline is None:
        return StoryEngineeringMetric(
            method="STORYOPT",
            status=(
                result.status
                if result.status in {"INFEASIBLE", "INVALID", "UNKNOWN"}
                else "INVALID"
            ),
            hard_constraint_satisfaction=0.0,
            target_duration_error_us=abs(
                story_input.intent.target_duration_us or 0
            ),
            important_event_coverage=0.0,
            redundancy_ratio=0.0,
            available_material_usage=0.0,
            timeline_legal=False,
            soft_objective_score=None,
            elapsed_ms=result.elapsed_ms,
            failure_reason=",".join(result.infeasibility_reasons)
            or result.status,
        )
    selection = BaselineSelection(
        name="STORYOPT",
        candidate_ids=tuple(
            row.candidate_id for row in result.timeline.clips
        ),
        duration_us=result.timeline.total_duration_us,
    )
    metric = _metric_for_selection(
        story_input,
        selection,
        result.elapsed_ms,
    )
    return replace(
        metric,
        method="STORYOPT",
        soft_objective_score=(
            result.objective.total if result.objective is not None else None
        ),
    )


def evaluate_baselines(
    story_input: StoryOptInput,
    baselines: tuple[BaselineSelection, ...],
) -> tuple[StoryEngineeringMetric, ...]:
    return tuple(
        _metric_for_selection(story_input, baseline, 0.0)
        for baseline in baselines
    )


__all__ = [
    "StoryEngineeringMetric",
    "evaluate_baselines",
    "evaluate_storyopt",
]
