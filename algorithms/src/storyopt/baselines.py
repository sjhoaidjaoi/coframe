"""Simple reproducible baselines sharing StoryOpt inputs and permissions."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from storyopt.contracts import ClipCandidate, StoryOptInput, stable_digest


@dataclass(frozen=True, slots=True)
class BaselineSelection:
    name: str
    candidate_ids: tuple[str, ...]
    duration_us: int
    notes: tuple[str, ...] = ()


def _authorized_rows(story_input: StoryOptInput) -> list[ClipCandidate]:
    excluded = tuple(term.casefold() for term in story_input.intent.exclude_terms)
    excluded_events = {event.event_id for event in story_input.events if event.excluded}
    return [
        row
        for row in story_input.candidates
        if row.authorization_ok
        and row.authorization_refs
        and row.event_id not in excluded_events
        and not any(
            term in " ".join((row.event_title, *row.labels)).casefold() for term in excluded
        )
    ]


def _take_until(
    rows: list[ClipCandidate],
    maximum_us: int,
    *,
    one_per_event: bool = False,
) -> list[ClipCandidate]:
    selected: list[ClipCandidate] = []
    events: set[str] = set()
    groups: set[str] = set()
    duration = 0
    for row in rows:
        if duration + row.duration_us > maximum_us:
            continue
        if one_per_event and row.event_id in events:
            continue
        if row.duplicate_group_id and row.duplicate_group_id in groups:
            continue
        selected.append(row)
        duration += row.duration_us
        if row.event_id:
            events.add(row.event_id)
        if row.duplicate_group_id:
            groups.add(row.duplicate_group_id)
    return selected


def run_baselines(story_input: StoryOptInput) -> tuple[BaselineSelection, ...]:
    rows = _authorized_rows(story_input)
    upper = story_input.intent.duration_range[1] or sum(row.duration_us for row in rows)
    original = sorted(
        rows,
        key=lambda row: (
            row.reference_start_us is None,
            row.reference_start_us or row.source_start_us,
            row.candidate_id,
        ),
    )
    uniform = sorted(
        rows,
        key=lambda row: stable_digest(
            row.candidate_id,
            "coframe.storyopt.uniform-baseline",
        ),
    )
    quality = sorted(
        rows,
        key=lambda row: (
            -(row.quality if row.quality is not None else 0.0),
            row.candidate_id,
        ),
    )
    relevance = sorted(
        rows,
        key=lambda row: (-row.relevance, row.candidate_id),
    )
    template: list[ClipCandidate] = []
    by_event: dict[str, list[ClipCandidate]] = defaultdict(list)
    for row in rows:
        by_event[row.event_id or "__unassigned__"].append(row)
    for event_id in sorted(by_event):
        template.append(
            max(
                by_event[event_id],
                key=lambda row: (
                    row.relevance,
                    row.quality or 0.0,
                    -row.duration_us,
                    row.candidate_id,
                ),
            )
        )
    no_coverage = sorted(
        rows,
        key=lambda row: (
            -(0.55 * row.relevance + 0.30 * (row.quality or 0.0) + 0.15 * row.event_importance),
            row.candidate_id,
        ),
    )
    cases = (
        ("ORIGINAL_ORDER", _take_until(original, upper)),
        ("UNIFORM_SAMPLE", _take_until(uniform, upper)),
        ("QUALITY_TOP_K", _take_until(quality, upper)),
        ("RELEVANCE_TOP_K", _take_until(relevance, upper)),
        (
            "FIXED_TEMPLATE",
            _take_until(template, upper, one_per_event=True),
        ),
        ("NO_EVENT_COVERAGE", _take_until(no_coverage, upper)),
    )
    result: list[BaselineSelection] = []
    for name, selected in cases:
        result.append(
            BaselineSelection(
                name=name,
                candidate_ids=tuple(row.candidate_id for row in selected),
                duration_us=sum(row.duration_us for row in selected),
                notes=(
                    "SAME_AUTHORIZED_CANDIDATES_AS_STORYOPT",
                    "BASELINE_DOES_NOT_RECEIVE_ADDITIONAL_HINTS",
                ),
            )
        )
    return tuple(result)


def remove_ablation(
    story_input: StoryOptInput,
    component: str,
) -> StoryOptInput:
    """Return an explicit config ablation without silently changing hard rules."""

    config = story_input.config
    weights = {
        "event_coverage": config.event_coverage_weight,
        "relevance": config.relevance_weight,
        "duplicate_penalty": config.duplicate_penalty,
        "viewpoint": config.viewpoint_weight,
        "rhythm": config.rhythm_weight,
        "content_value": config.content_value_weight,
        "continuity": config.continuity_weight,
        "music_sync": config.music_sync_weight,
    }
    if component not in weights:
        raise ValueError("Unknown StoryOpt ablation")
    if component == "duplicate_penalty":
        return story_input.model_copy(
            update={"config": config.model_copy(update={"duplicate_penalty": 0.0})}
        )
    keys = (
        "relevance_weight",
        "quality_weight",
        "event_coverage_weight",
        "diversity_weight",
        "viewpoint_weight",
        "rhythm_weight",
        "content_value_weight",
        "continuity_weight",
        "music_sync_weight",
    )
    target_key = f"{component}_weight"
    remaining = 1.0 - getattr(config, target_key)
    if remaining <= 1e-9:
        raise ValueError("Cannot remove the only objective component")
    update: dict[str, float] = {
        key: (0.0 if key == target_key else getattr(config, key) / remaining) for key in keys
    }
    normalized = sum(
        update[key]
        for key in (
            "relevance_weight",
            "quality_weight",
            "event_coverage_weight",
            "diversity_weight",
            "viewpoint_weight",
            "rhythm_weight",
            "content_value_weight",
            "continuity_weight",
            "music_sync_weight",
        )
    )
    if abs(normalized - 1.0) > 1e-6:
        raise ValueError("Ablation failed to normalize objective weights")
    return story_input.model_copy(update={"config": config.model_copy(update=update)})


__all__ = ["BaselineSelection", "remove_ablation", "run_baselines"]
