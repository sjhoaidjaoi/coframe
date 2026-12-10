"""Constrained, event-aware narrative planning without external optimizers."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from itertools import combinations, pairwise

from storyopt.contracts import (
    AudioTrackPlan,
    ClipCandidate,
    ConstraintEvaluation,
    FilterPlan,
    MusicAsset,
    ObjectiveBreakdown,
    StoryOptInput,
    StoryOptResult,
    StoryTimeline,
    SubtitleTimelineSegment,
    TimelineClip,
    TransitionPlan,
    UnselectedCandidate,
    clamp,
    stable_digest,
)
from storyopt.creative import (
    build_story_plan,
    candidate_signals,
    music_sync_score,
    sequence_signals,
    style_profile,
)
from storyopt.validation import constraint_report, validate_timeline

ALGORITHM_VERSION = "coframe.storyopt/v0.3.2"
_FILTER_PRESETS = {
    "NATURAL": {"contrast": 0.0, "saturation": 0.0, "temperature": 0.0},
    "WARM": {"contrast": 0.03, "saturation": 0.08, "temperature": 0.12},
    "COOL": {"contrast": 0.0, "saturation": -0.05, "temperature": -0.12},
    "MONO": {"contrast": 0.08, "saturation": -1.0, "temperature": 0.0},
}


@dataclass(frozen=True, slots=True)
class _State:
    selected: tuple[ClipCandidate, ...]
    duration_us: int
    events: frozenset[str]
    duplicate_groups: frozenset[str]
    source_hashes: frozenset[str]
    labels: frozenset[str]
    heuristic_score: float


def _candidate_authorized(candidate: ClipCandidate) -> bool:
    return candidate.authorization_ok and bool(candidate.authorization_refs)


def _candidate_haystack(candidate: ClipCandidate) -> str:
    return " ".join((candidate.event_title, *candidate.labels)).casefold()


def _overlaps(left: ClipCandidate, right: ClipCandidate) -> bool:
    return (
        left.source_sha256 == right.source_sha256
        and left.shot_id == right.shot_id
        and min(left.source_end_us, right.source_end_us)
        > max(left.source_start_us, right.source_start_us)
    )


def _can_add(candidate: ClipCandidate, selected: tuple[ClipCandidate, ...]) -> bool:
    if any(row.candidate_id == candidate.candidate_id for row in selected):
        return False
    if candidate.duplicate_group_id and any(
        row.duplicate_group_id == candidate.duplicate_group_id for row in selected
    ):
        return False
    return not any(_overlaps(row, candidate) for row in selected)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _constraint_int(
    story_input: StoryOptInput,
    kind: str,
    default: int,
) -> int:
    values: list[int] = []
    for row in story_input.intent.hard_constraints:
        if row.kind != kind:
            continue
        try:
            values.append(int(row.value))
        except ValueError:
            return 0
    return min(values) if values else default


def _event_weights(story_input: StoryOptInput) -> dict[str, float]:
    weights = {
        event.event_id: max(0.05, event.importance)
        for event in story_input.events
        if not event.excluded
    }
    selected_total = sum(weights.values())
    return {key: value / selected_total for key, value in weights.items()} if selected_total else {}


def _state_score(
    story_input: StoryOptInput,
    selected: tuple[ClipCandidate, ...],
    duration_us: int,
) -> float:
    config = story_input.config
    profile = style_profile(story_input.intent, config)
    weights = _event_weights(story_input)
    selected_events = {row.event_id for row in selected if row.event_id is not None}
    coverage = sum(weight for event_id, weight in weights.items() if event_id in selected_events)
    relevance = _mean([row.relevance for row in selected])
    quality = _mean([row.quality if row.quality is not None else 0.45 for row in selected])
    creative = sequence_signals(
        selected,
        story_input.intent,
        config,
        profile,
        duration_us=duration_us,
    )
    music = _music(story_input, duration_us)
    if music is not None and music.beat_positions_us and selected:
        boundaries: list[int] = []
        cursor = 0
        for index, row in enumerate(selected):
            cursor += row.duration_us
            if index < len(selected) - 1:
                cursor -= min(
                    profile.transition_us,
                    row.duration_us // 4,
                    selected[index + 1].duration_us // 4,
                )
            boundaries.append(cursor)
        music_sync = music_sync_score(
            tuple(boundaries),
            music.beat_positions_us,
            profile.transition_us,
        )
    else:
        music_sync = 0.5
    labels = {label for row in selected for label in row.labels}
    diversity = min(1.0, len(labels) / max(1, len(selected) * 2))
    event_viewpoints: dict[str, set[str]] = {}
    for row in selected:
        event_viewpoints.setdefault(row.event_id or "", set()).add(row.viewpoint_id)
    viewpoint = _mean([min(1.0, (len(views) - 1) / 2) for views in event_viewpoints.values()])
    rhythm = creative.pacing_fit
    target = story_input.intent.target_duration_us
    tolerance = max(1, story_input.intent.duration_tolerance_us)
    effective_duration = _effective_duration(
        story_input,
        selected,
        duration_us,
    )
    target_score = (
        clamp(1.0 - abs(effective_duration - target) / (tolerance * 4))
        if target is not None
        else 0.5
    )
    duplicate_count = len([row for row in selected if row.duplicate_group_id is not None])
    duplicate_penalty = min(
        1.0,
        duplicate_count / max(1, len(selected)),
    )
    weighted = (
        config.relevance_weight * relevance
        + config.quality_weight * quality
        + config.event_coverage_weight * coverage
        + config.diversity_weight * diversity
        + config.viewpoint_weight * viewpoint
        + config.rhythm_weight * (0.55 * rhythm + 0.45 * target_score)
        + config.content_value_weight * creative.content_value
        + config.continuity_weight * creative.continuity
        + config.music_sync_weight * music_sync
        - config.low_value_penalty * creative.low_value_penalty
        - config.abrupt_cut_penalty * creative.abrupt_cut_penalty
        - config.duplicate_penalty * duplicate_penalty
    )
    return weighted if math.isfinite(weighted) else -1e9


def _effective_duration(
    story_input: StoryOptInput,
    selected: tuple[ClipCandidate, ...],
    source_duration_us: int,
) -> int:
    if len(selected) < 2:
        return source_duration_us
    profile = style_profile(story_input.intent, story_input.config)
    overlap_total = 0
    for index, (left, right) in enumerate(pairwise(selected), start=1):
        _kind, desired, _reason = _transition_choice(
            index,
            left,
            right,
            story_input,
        )
        overlap_total += min(
            desired,
            left.duration_us // 5,
            right.duration_us // 5,
            profile.transition_us,
        )
    return max(1, source_duration_us - overlap_total)


def _select_state(
    story_input: StoryOptInput,
    candidates: tuple[ClipCandidate, ...],
    *,
    started: float,
) -> _State | None:
    lower, upper = story_input.intent.duration_range
    config = story_input.config
    profile = style_profile(story_input.intent, config)
    target = story_input.intent.target_duration_us
    style_clip_budget = (
        max(4, math.ceil(target / max(1, round(profile.preferred_clip_us * 0.90))))
        if target is not None
        else config.max_selected_clips
    )
    transition_reserve = (
        style_clip_budget * style_profile(story_input.intent, config).transition_us
        if story_input.intent.transition_preference
        in {"DISSOLVE", "FADE", "SOFT", "MIXED"}
        else 0
    )
    maximum = (upper + transition_reserve) if upper is not None else sum(
        row.duration_us for row in candidates
    )
    maximum_selected = min(
        config.max_selected_clips,
        style_clip_budget,
        _constraint_int(story_input, "MAX_SELECTED_CLIPS", config.max_selected_clips),
    )
    by_event: dict[str, list[ClipCandidate]] = {}
    for candidate in candidates:
        by_event.setdefault(candidate.event_id or "__unassigned__", []).append(candidate)
    must_events = {event.event_id for event in story_input.events if event.must_include}
    states = [
        _State(
            selected=(),
            duration_us=0,
            events=frozenset(),
            duplicate_groups=frozenset(),
            source_hashes=frozenset(),
            labels=frozenset(),
            heuristic_score=0.0,
        )
    ]
    for event_id, rows in sorted(by_event.items()):
        if time.monotonic() - started > config.max_runtime_ms / 1000:
            return None
        ranked = sorted(
            rows,
            key=lambda row: (
                (
                    -candidate_signals(
                        row,
                        story_input.intent,
                        profile,
                    ).content_value
                ),
                -row.duration_us,
                row.candidate_id,
            ),
        )[: config.max_candidates_per_event]
        options: list[tuple[ClipCandidate, ...]] = [
            (),
            *((row,) for row in ranked),
        ]
        options.extend(
            (left, right)
            for left, right in combinations(ranked[:4], 2)
            if (
                left.viewpoint_id != right.viewpoint_id
                and left.duration_us + right.duration_us <= maximum
                and _can_add(right, (left,))
            )
        )
        next_states: list[_State] = []
        for state in states:
            for option in options:
                if not option:
                    if event_id in must_events and event_id not in state.events:
                        continue
                    next_states.append(state)
                    continue
                additions: list[ClipCandidate] = []
                valid = True
                for candidate in option:
                    if not _can_add(candidate, (*state.selected, *additions)):
                        valid = False
                        break
                    additions.append(candidate)
                if not valid or len(state.selected) + len(additions) > maximum_selected:
                    continue
                duration = state.duration_us + sum(row.duration_us for row in additions)
                if duration > maximum:
                    continue
                next_selected = (*state.selected, *additions)
                next_states.append(
                    _State(
                        selected=next_selected,
                        duration_us=duration,
                        events=state.events
                        | ({event_id} if event_id != "__unassigned__" else set()),
                        duplicate_groups=state.duplicate_groups
                        | ({row.duplicate_group_id for row in additions if row.duplicate_group_id}),
                        source_hashes=state.source_hashes
                        | {row.source_sha256 for row in additions},
                        labels=state.labels | {label for row in additions for label in row.labels},
                        heuristic_score=_state_score(
                            story_input,
                            next_selected,
                            duration,
                        ),
                    )
                )
        states = sorted(
            {
                tuple(row.candidate_id for row in state.selected): state
                for state in next_states
                if (event_id not in must_events or event_id in state.events)
            }.values(),
            key=lambda state: (
                -state.heuristic_score,
                state.duration_us,
                tuple(row.candidate_id for row in state.selected),
            ),
        )[: config.beam_width]
    if not states:
        return None

    def feasible_key(state: _State) -> tuple[float, float, int, tuple[str, ...]]:
        effective = _effective_duration(
            story_input,
            state.selected,
            state.duration_us,
        )
        in_range = lower is not None and upper is not None and lower <= effective <= upper
        return (
            1.0 if in_range else 0.0,
            state.heuristic_score,
            -abs(effective - (story_input.intent.target_duration_us or effective)),
            tuple(row.candidate_id for row in state.selected),
        )

    best = max(states, key=feasible_key)
    selected_list = list(best.selected)
    duration_us = best.duration_us

    # Greedy fill remains inside the user's hard upper bound and never pads
    # with an overlapping crop or duplicate group.
    ranked_remaining = sorted(
        (
            row
            for row in candidates
            if all(item.candidate_id != row.candidate_id for item in selected_list)
        ),
        key=lambda row: (
            -candidate_signals(
                row,
                story_input.intent,
                profile,
            ).content_value,
            -row.duration_us,
            row.candidate_id,
        ),
    )
    changed = True
    while changed and len(selected_list) < maximum_selected:
        changed = False
        current_score = _state_score(
            story_input,
            tuple(selected_list),
            duration_us,
        )
        for candidate in ranked_remaining:
            if duration_us + candidate.duration_us > maximum:
                continue
            if any(row.candidate_id == candidate.candidate_id for row in selected_list):
                continue
            if not _can_add(candidate, tuple(selected_list)):
                continue
            trial = tuple([*selected_list, candidate])
            trial_duration = duration_us + candidate.duration_us
            score = _state_score(story_input, trial, trial_duration)
            target = story_input.intent.target_duration_us
            trial_effective = _effective_duration(
                story_input,
                trial,
                trial_duration,
            )
            current_effective = _effective_duration(
                story_input,
                tuple(selected_list),
                duration_us,
            )
            moves_toward_target = target is not None and abs(trial_effective - target) < abs(
                current_effective - target
            )
            needs_minimum = lower is not None and current_effective < lower
            if score > current_score + 1e-9 or (moves_toward_target and needs_minimum):
                selected_list.append(candidate)
                duration_us = trial_duration
                changed = True
                break
    return _State(
        selected=tuple(selected_list),
        duration_us=duration_us,
        events=frozenset(row.event_id for row in selected_list if row.event_id is not None),
        duplicate_groups=frozenset(
            row.duplicate_group_id for row in selected_list if row.duplicate_group_id
        ),
        source_hashes=frozenset(row.source_sha256 for row in selected_list),
        labels=frozenset(label for row in selected_list for label in row.labels),
        heuristic_score=_state_score(
            story_input,
            tuple(selected_list),
            duration_us,
        ),
    )


def _event_order(
    story_input: StoryOptInput,
) -> tuple[list[str], list[str], bool]:
    mode = story_input.intent.narrative_mode or "EVENT_RECORD"
    events = [event for event in story_input.events if not event.excluded]
    if mode in {"CHRONOLOGICAL", "TRAVEL_RECAP", "EVENT_RECORD"}:
        ordered = sorted(
            events,
            key=lambda row: (
                row.core_start_ref_us is None,
                row.core_start_ref_us or 0,
                -row.importance,
                row.event_id,
            ),
        )
    elif mode == "HIGHLIGHT_REEL":
        ordered = sorted(
            events,
            key=lambda row: (-row.importance, row.event_id),
        )
    else:
        focus = tuple(term.casefold() for term in story_input.intent.focus_events)
        ordered = sorted(
            events,
            key=lambda row: (
                next(
                    (
                        index
                        for index, term in enumerate(focus)
                        if term in row.title.casefold()
                        or any(term in label.casefold() for label in row.labels)
                    ),
                    len(focus),
                ),
                -row.importance,
                row.event_id,
            ),
        )
    unknown = [row.event_id for row in ordered if row.time_status != "EXACT"]
    base = [row.event_id for row in ordered]
    rank = {event_id: index for index, event_id in enumerate(base)}
    edges: dict[str, set[str]] = {event_id: set() for event_id in base}
    indegree = {event_id: 0 for event_id in base}
    for constraint in story_input.intent.hard_constraints:
        if constraint.kind not in {"EVENT_BEFORE", "EVENT_AFTER"}:
            continue
        try:
            left, right = constraint.value.split(">", 1)
        except ValueError:
            continue
        if left not in edges or right not in edges or left == right:
            continue
        source, target = (left, right) if constraint.kind == "EVENT_BEFORE" else (right, left)
        if target not in edges[source]:
            edges[source].add(target)
            indegree[target] += 1
    available = sorted(
        (event_id for event_id, degree in indegree.items() if degree == 0),
        key=lambda event_id: rank[event_id],
    )
    constrained: list[str] = []
    while available:
        event_id = available.pop(0)
        constrained.append(event_id)
        for target in sorted(
            edges[event_id],
            key=lambda item: rank[item],
        ):
            indegree[target] -= 1
            if indegree[target] == 0:
                available.append(target)
                available.sort(key=lambda item: rank[item])
    cycle = len(constrained) != len(base)
    return (base if cycle else constrained), unknown, cycle


def _ordered_selection(
    selected: tuple[ClipCandidate, ...],
    event_order: list[str],
) -> tuple[ClipCandidate, ...]:
    rank = {event_id: index for index, event_id in enumerate(event_order)}
    return tuple(
        sorted(
            selected,
            key=lambda row: (
                rank.get(row.event_id or "", len(rank)),
                (
                    row.reference_start_us
                    if row.reference_start_us is not None
                    else row.source_start_us
                ),
                -row.relevance,
                row.candidate_id,
            ),
        )
    )


def _music(
    story_input: StoryOptInput,
    duration_us: int,
) -> MusicAsset | None:
    if story_input.intent.music_preference == "NONE":
        return None
    candidates = [
        row
        for row in story_input.music_assets
        if (
            row.internal_use_authorized
            and row.derivative_authorized
            and row.export_authorized
            and not row.withdrawn
            and row.media_scope == story_input.media_scope
        )
    ]
    if not candidates:
        return None
    mood_terms = {
        term.casefold()
        for term in (
            *story_input.intent.include_terms,
            *((story_input.intent.style,) if story_input.intent.style is not None else ()),
        )
    }
    return min(
        candidates,
        key=lambda row: (
            -sum(any(term in mood.casefold() for mood in row.mood) for term in mood_terms),
            abs(row.duration_us - duration_us),
            row.music_id,
        ),
    )


def _transition_choice(
    index: int,
    left: ClipCandidate,
    right: ClipCandidate,
    story_input: StoryOptInput,
) -> tuple[str, int, str]:
    preference = story_input.intent.transition_preference
    profile = style_profile(story_input.intent, story_input.config)
    overlap = min(
        profile.transition_us,
        left.duration_us // 5,
        right.duration_us // 5,
    )
    if preference == "HARD_CUT":
        return "HARD_CUT", 0, "USER_REQUIRED_HARD_CUT"
    if preference == "DISSOLVE":
        return "DISSOLVE", overlap, "USER_REQUIRED_DISSOLVE"
    if preference == "FADE":
        return "FADE", overlap, "USER_REQUIRED_FADE_THROUGH_BLACK"
    if preference == "SOFT" and (left.event_id != right.event_id or index % 3 == 0):
        return "DISSOLVE", overlap, "SOFT_STYLE_DISSOLVE"
    if preference == "MIXED":
        dissolve = (
            left.event_id != right.event_id
            or index % 4 == 0
            or (story_input.intent.style in {"CALM", "CINEMATIC", "DOCUMENTARY"} and index % 2 == 0)
        )
        if dissolve:
            return "DISSOLVE", overlap, "STYLE_PACED_DISSOLVE"
    return "HARD_CUT", 0, "ACTION_OR_RHYTHM_HARD_CUT"


def _materialize(
    story_input: StoryOptInput,
    selected: tuple[ClipCandidate, ...],
    event_order: list[str],
    unknown_events: list[str],
) -> StoryTimeline:
    ordered = _ordered_selection(selected, event_order)
    profile = style_profile(story_input.intent, story_input.config)
    clip_ids = tuple(
        stable_digest(
            [candidate.candidate_id, ordinal],
            "coframe.storyopt.clip-id",
        )[:32]
        for ordinal, candidate in enumerate(ordered)
    )
    lower, _upper = story_input.intent.duration_range
    source_total = sum(row.duration_us for row in ordered)
    transition_rows: list[TransitionPlan] = []
    for index, (left, right) in enumerate(
        pairwise(ordered),
        start=1,
    ):
        transition_kind, desired_overlap, reason = _transition_choice(
            index,
            left,
            right,
            story_input,
        )
        total_overlap = sum(row.overlap_us for row in transition_rows)
        if desired_overlap and source_total - total_overlap - desired_overlap >= (lower or 0):
            overlap = desired_overlap
        elif desired_overlap and story_input.intent.transition_preference in {
            "DISSOLVE",
            "FADE",
        }:
            overlap = min(desired_overlap, source_total - total_overlap)
        else:
            overlap = 0
            transition_kind = "HARD_CUT"
            reason = "INSUFFICIENT_DURATION_HARD_CUT"
        if transition_kind != "HARD_CUT" and overlap <= 0:
            raise ValueError("Requested non-zero transition has no renderable overlap")
        transition_rows.append(
            TransitionPlan(
                transition_id=f"transition-{index}",
                from_clip_id=clip_ids[index - 1],
                to_clip_id=clip_ids[index],
                kind=transition_kind,  # type: ignore[arg-type]
                overlap_us=overlap,
                render_status=("SUPPORTED_NOW" if overlap == 0 else "PLANNED_PHASE_07"),
                reason=reason,
                evidence_refs=(
                    tuple(
                        sorted(
                            {
                                *left.content_evidence,
                                *right.content_evidence,
                            }
                        )
                    )
                    if transition_kind != "HARD_CUT"
                    else ()
                ),
            )
        )
    transition_by_to = {row.to_clip_id: row for row in transition_rows}
    clip_outputs: list[tuple[int, int]] = []
    output_cursor = 0
    for ordinal, candidate in enumerate(ordered):
        clip_id = clip_ids[ordinal]
        transition = transition_by_to.get(clip_id)
        if transition is not None:
            output_cursor -= transition.overlap_us
        output_end = output_cursor + candidate.duration_us
        clip_outputs.append((output_cursor, output_end))
        output_cursor = output_end
    total_duration = output_cursor
    music = _music(story_input, total_duration)
    story_plan, creative_metadata = build_story_plan(
        ordered,
        clip_ids,
        tuple(clip_outputs),
        story_input.intent,
        profile,
    )
    clips: list[TimelineClip] = []
    for ordinal, candidate in enumerate(ordered):
        clip_id = clip_ids[ordinal]
        output_start, output_end = clip_outputs[ordinal]
        metadata = creative_metadata[candidate.candidate_id]
        fade_in = (
            min(450_000, candidate.duration_us // 5)
            if ordinal == 0 and story_input.intent.style in {"CALM", "CINEMATIC", "DOCUMENTARY"}
            else 0
        )
        fade_out = (
            min(650_000, candidate.duration_us // 5)
            if ordinal == len(ordered) - 1
            and story_input.intent.style in {"CALM", "CINEMATIC", "DOCUMENTARY"}
            else 0
        )
        clips.append(
            TimelineClip(
                clip_id=clip_id,
                candidate_id=candidate.candidate_id,
                event_id=candidate.event_id,
                asset_id=candidate.asset_id,
                source_sha256=candidate.source_sha256,
                shot_id=candidate.shot_id,
                source_start_us=candidate.source_start_us,
                source_end_us=candidate.source_end_us,
                video_stream_index=candidate.source_video_stream_index,
                output_start_us=output_start,
                output_end_us=output_end,
                ordinal=ordinal,
                original_audio_enabled=(
                    candidate.has_original_audio
                    and story_input.intent.preserve_original_audio is not False
                ),
                audio_stream_index=(
                    candidate.audio_stream_index
                    if candidate.has_original_audio
                    and story_input.intent.preserve_original_audio is not False
                    else None
                ),
                source_volume_millibels=(story_input.config.source_audio_volume_millibels),
                fade_in_us=fade_in,
                fade_out_us=fade_out,
                filter_plan=FilterPlan(
                    preset=story_input.intent.filter_preference,
                    parameters=_FILTER_PRESETS[story_input.intent.filter_preference],
                ),
                narrative_beat=metadata.narrative_beat,
                shot_scale=metadata.shot_scale,
                creative_value=metadata.creative_value,
                motion_effect=metadata.motion_effect,  # type: ignore[arg-type]
                keyframe_ids=candidate.keyframe_ids,
                selection_reasons=tuple(
                    sorted(
                        {
                            *candidate.reasons,
                            f"EVENT_IMPORTANCE:{candidate.event_importance:.3f}",
                            f"RELEVANCE:{candidate.relevance:.3f}",
                            f"CREATIVE_VALUE:{metadata.creative_value:.3f}",
                            f"NARRATIVE_BEAT:{metadata.narrative_beat}",
                        }
                    )
                ),
                constraint_refs=tuple(
                    row.constraint_id for row in story_input.intent.hard_constraints
                ),
                authorization_refs=candidate.authorization_refs,
            )
        )
    audio_tracks: list[AudioTrackPlan] = []
    if story_input.intent.preserve_original_audio is not False and any(
        row.original_audio_enabled for row in clips
    ):
        audio_tracks.append(
            AudioTrackPlan(
                track_id="source-audio",
                kind="ORIGINAL",
                output_start_us=0,
                output_end_us=total_duration,
                volume_millibels=story_input.config.source_audio_volume_millibels,
                duck_under_speech=False,
                render_status="SOURCE_AUDIO_SUPPORTED",
                reason="PRESERVE_AUTHORIZED_SOURCE_AUDIO",
                authorization_ref=(
                    sorted({ref for row in clips for ref in row.authorization_refs})[0]
                ),
            )
        )
    if music is not None and story_input.intent.music_preference != "NONE":
        audio_tracks.append(
            AudioTrackPlan(
                track_id=f"music:{music.music_id}",
                kind="MUSIC",
                asset_id=music.asset_id,
                source_start_us=0,
                source_end_us=music.duration_us,
                output_start_us=0,
                output_end_us=total_duration,
                volume_millibels=story_input.config.music_volume_millibels,
                duck_under_speech=any(
                    candidate.subtitles
                    or any(
                        token.casefold().startswith(("speech", "voice", "对话"))
                        for token in candidate.audio_evidence
                    )
                    for candidate in ordered
                ),
                fade_in_us=500_000,
                fade_out_us=700_000,
                authorization_ref=music.authorization_ref,
                render_status="PLANNED_PHASE_07",
                reason="LICENSED_MUSIC_SELECTED",
            )
        )
    subtitles: list[SubtitleTimelineSegment] = []
    clip_by_candidate = {row.candidate_id: row for row in clips}
    for candidate in ordered:
        clip = clip_by_candidate[candidate.candidate_id]
        for index, subtitle in enumerate(candidate.subtitles):
            local_start = max(subtitle.start_us, candidate.source_start_us)
            local_end = min(subtitle.end_us, candidate.source_end_us)
            if local_end <= local_start:
                continue
            output_start = clip.output_start_us + local_start - candidate.source_start_us
            output_end = clip.output_start_us + local_end - candidate.source_start_us
            subtitles.append(
                SubtitleTimelineSegment(
                    subtitle_id=stable_digest(
                        [candidate.candidate_id, index, local_start, local_end],
                        "coframe.storyopt.subtitle",
                    )[:24],
                    clip_id=clip.clip_id,
                    source_start_us=local_start,
                    source_end_us=local_end,
                    output_start_us=output_start,
                    output_end_us=output_end,
                    text=subtitle.text,
                    confidence=subtitle.confidence,
                    requires_confirmation=subtitle.requires_confirmation,
                    authorization_ref=subtitle.authorization_ref,
                )
            )
    timeline_payload = {
        "graph_run_id": str(story_input.graph_run_id),
        "graph_token": story_input.graph_token,
        "intent": story_input.intent.model_dump(mode="json"),
        "clips": [row.model_dump(mode="json") for row in clips],
        "transitions": [row.model_dump(mode="json") for row in transition_rows],
        "audio_tracks": [row.model_dump(mode="json") for row in audio_tracks],
        "subtitles": [row.model_dump(mode="json") for row in subtitles],
        "story_plan": story_plan.model_dump(mode="json"),
    }
    timeline_id = stable_digest(
        timeline_payload,
        "coframe.storyopt.timeline",
    )
    explanation = [
        f"NARRATIVE_MODE:{story_input.intent.narrative_mode}",
        f"SELECTED_EVENTS:{len({row.event_id for row in ordered})}",
        f"SELECTED_VIEWPOINTS:{len({row.viewpoint_id for row in ordered})}",
        f"TARGET_DURATION_US:{story_input.intent.target_duration_us}",
        f"ACTUAL_DURATION_US:{total_duration}",
        f"MUSIC:{music.music_id if music else 'NONE'}",
        f"STORY_STRUCTURE:{story_plan.structure}",
        f"STORY_TITLE:{story_plan.title}",
        f"CREATIVE_VALUE:{_mean([row.creative_value for row in clips]):.3f}",
        "UNKNOWN_TIME_ORDER_PRESERVED_FOR_EXPLANATION_ONLY",
    ]
    return StoryTimeline(
        timeline_id=timeline_id,
        graph_run_id=story_input.graph_run_id,
        graph_token=story_input.graph_token,
        graph_schema_version=story_input.graph_schema_version,
        config_sha256=story_input.config.sha256,
        intent_digest=stable_digest(
            story_input.intent.model_dump(mode="json"),
            "coframe.storyopt.intent",
        ),
        aspect_ratio=story_input.intent.aspect_ratio or "LANDSCAPE",
        total_duration_us=total_duration,
        clips=tuple(clips),
        transitions=tuple(transition_rows),
        audio_tracks=tuple(audio_tracks),
        subtitle_segments=tuple(subtitles),
        story_plan=story_plan,
        narrative_mode=story_input.intent.narrative_mode or "EVENT_RECORD",
        style=story_input.intent.style or "CALM",
        event_order=tuple(event_order),
        unknown_order_event_ids=tuple(
            event_id for event_id in unknown_events if event_id in {row.event_id for row in ordered}
        ),
        constraint_refs=tuple(row.constraint_id for row in story_input.intent.hard_constraints),
        authorization_refs=tuple(
            sorted({ref for candidate in ordered for ref in candidate.authorization_refs})
        ),
        explanation=tuple(explanation),
        render_preview_capability="HARD_CUT_SOURCE_AUDIO_ONLY",
    )


def _objective(
    story_input: StoryOptInput,
    timeline: StoryTimeline,
) -> ObjectiveBreakdown:
    selected = tuple(
        next(
            candidate
            for candidate in story_input.candidates
            if candidate.candidate_id == clip.candidate_id
        )
        for clip in timeline.clips
    )
    weights = _event_weights(story_input)
    selected_events = {row.event_id for row in selected if row.event_id is not None}
    coverage = sum(weight for event_id, weight in weights.items() if event_id in selected_events)
    relevance = _mean([row.relevance for row in selected])
    quality = _mean([row.quality if row.quality is not None else 0.45 for row in selected])
    labels = {label for row in selected for label in row.labels}
    diversity = min(1.0, len(labels) / max(1, len(selected) * 2))
    viewpoints: dict[str, set[str]] = {}
    for row in selected:
        viewpoints.setdefault(row.event_id or "", set()).add(row.viewpoint_id)
    view_complement = _mean([min(1.0, (len(values) - 1) / 2) for values in viewpoints.values()])
    profile = style_profile(story_input.intent, story_input.config)
    creative = sequence_signals(
        selected,
        story_input.intent,
        story_input.config,
        profile,
        duration_us=timeline.total_duration_us,
    )
    music = _music(story_input, timeline.total_duration_us)
    music_sync = (
        music_sync_score(
            tuple(row.output_end_us for row in timeline.clips),
            music.beat_positions_us,
            profile.transition_us,
        )
        if music is not None and music.beat_positions_us
        else 0.5
    )
    rhythm = creative.pacing_fit
    duplicate_penalty = min(
        1.0,
        len([row for row in selected if row.duplicate_group_id]) / max(1, len(selected)),
    )
    error = abs(
        timeline.total_duration_us
        - (story_input.intent.target_duration_us or timeline.total_duration_us)
    )
    config = story_input.config
    total = (
        config.relevance_weight * relevance
        + config.quality_weight * quality
        + config.event_coverage_weight * coverage
        + config.diversity_weight * diversity
        + config.viewpoint_weight * view_complement
        + config.rhythm_weight * rhythm
        + config.content_value_weight * creative.content_value
        + config.continuity_weight * creative.continuity
        + config.music_sync_weight * music_sync
        - config.low_value_penalty * creative.low_value_penalty
        - config.abrupt_cut_penalty * creative.abrupt_cut_penalty
        - config.duplicate_penalty * duplicate_penalty
    )
    return ObjectiveBreakdown(
        relevance=relevance,
        quality=quality,
        event_coverage=coverage,
        diversity=diversity,
        viewpoint_complement=view_complement,
        rhythm=rhythm,
        content_value=creative.content_value,
        continuity=creative.continuity,
        music_sync=music_sync,
        low_value_penalty=creative.low_value_penalty,
        abrupt_cut_penalty=creative.abrupt_cut_penalty,
        duplicate_penalty=duplicate_penalty,
        target_duration_error_us=error,
        total=total if math.isfinite(total) else -1e9,
    )


def _constraint_report(
    story_input: StoryOptInput,
    timeline: StoryTimeline | None,
) -> tuple[ConstraintEvaluation, ...]:
    return constraint_report(story_input, timeline)


def materialize_selection(
    story_input: StoryOptInput,
    selected: tuple[ClipCandidate, ...],
) -> StoryTimeline:
    event_order, unknown_events, cycle = _event_order(story_input)
    if cycle:
        raise ValueError("Event order constraints contain a cycle")
    return _materialize(
        story_input,
        selected,
        event_order,
        unknown_events,
    )


def optimize_story(story_input: StoryOptInput) -> StoryOptResult:
    started = time.monotonic()
    excluded_assets = {
        row.value for row in story_input.intent.hard_constraints if row.kind == "EXCLUDE_ASSET"
    }
    excluded_events = {event.event_id for event in story_input.events if event.excluded} | {
        row.value for row in story_input.intent.hard_constraints if row.kind == "EXCLUDE_EVENT"
    }
    candidates = tuple(
        row
        for row in story_input.candidates
        if _candidate_authorized(row)
        and str(row.asset_id) not in excluded_assets
        and not any(
            term.casefold() in _candidate_haystack(row) for term in story_input.intent.exclude_terms
        )
        and row.event_id not in excluded_events
    )
    profile = style_profile(story_input.intent, story_input.config)
    lower, upper = story_input.intent.duration_range
    required_duration = lower or story_input.intent.target_duration_us or 0
    long_enough = tuple(row for row in candidates if row.duration_us >= profile.minimum_clip_us)
    if long_enough and sum(row.duration_us for row in long_enough) >= round(
        required_duration * 0.75
    ):
        candidates = long_enough
    if not candidates:
        return StoryOptResult(
            status="INFEASIBLE",
            solver_status="PROVEN_INFEASIBLE",
            model_scope="FULL",
            objective_scope="HEURISTIC_APPROXIMATION",
            infeasibility_reasons=(
                "NO_AUTHORIZED_CANDIDATES",
                *(story_input.intent.conflicts),
            ),
            adjustment_suggestions=(
                "Provide authorized media and analysis evidence.",
                "Remove only constraints that the user explicitly agrees to change.",
            ),
            constraints=_constraint_report(story_input, None),
            elapsed_ms=(time.monotonic() - started) * 1000,
        )

    must_events = {
        event.event_id for event in story_input.events if event.must_include and not event.excluded
    } | {
        row.value
        for row in story_input.intent.hard_constraints
        if row.kind == "MUST_INCLUDE_EVENT" and row.value not in excluded_events
    }
    event_candidates = {row.event_id for row in candidates if row.event_id is not None}
    missing_events = sorted(must_events - event_candidates)
    unique_sources: dict[tuple[str, str], ClipCandidate] = {}
    for candidate in candidates:
        key = (candidate.source_sha256, candidate.shot_id)
        existing = unique_sources.get(key)
        if existing is None or candidate.duration_us > existing.duration_us:
            unique_sources[key] = candidate
    available_duration = sum(row.duration_us for row in unique_sources.values())
    has_authorized_music = any(
        row.internal_use_authorized
        and row.derivative_authorized
        and row.export_authorized
        and not row.withdrawn
        and row.media_scope == story_input.media_scope
        for row in story_input.music_assets
    )
    has_subtitles = any(row.subtitles for row in candidates)
    has_source_audio = any(row.has_original_audio for row in candidates)
    must_terms = {
        row.value.casefold()
        for row in story_input.intent.hard_constraints
        if row.kind == "MUST_INCLUDE_TERM"
    }
    missing_terms = sorted(
        term
        for term in must_terms
        if not any(term in _candidate_haystack(row) for row in candidates)
    )
    _, _, order_cycle = _event_order(story_input)
    infeasible = [
        *(
            f"MUST_INCLUDE_EVENT_HAS_NO_AUTHORIZED_CANDIDATE:{event_id}"
            for event_id in missing_events
        ),
        *(f"MUST_INCLUDE_TERM_HAS_NO_AUTHORIZED_EVIDENCE:{term}" for term in missing_terms),
        *("UNRESOLVED_INTENT_CONFLICT" for _ in story_input.intent.conflicts),
        *(
            ("TARGET_DURATION_LOWER_BOUND_EXCEEDS_AVAILABLE",)
            if lower is not None and available_duration < lower
            else ()
        ),
        *(
            ("REQUIRED_MUSIC_HAS_NO_AUTHORIZED_CANDIDATE",)
            if any(row.kind == "REQUIRE_MUSIC" for row in story_input.intent.hard_constraints)
            and not has_authorized_music
            else ()
        ),
        *(
            ("REQUIRED_SUBTITLES_HAVE_NO_AUTHORIZED_ASR",)
            if any(row.kind == "REQUIRE_SUBTITLES" for row in story_input.intent.hard_constraints)
            and not has_subtitles
            else ()
        ),
        *(
            ("PRESERVE_ORIGINAL_AUDIO_HAS_NO_SOURCE_AUDIO",)
            if any(
                row.kind == "PRESERVE_ORIGINAL_AUDIO" for row in story_input.intent.hard_constraints
            )
            and not has_source_audio
            else ()
        ),
        *(
            ("REQUIRE_AUDIO_HAS_NO_SOURCE_OR_MUSIC",)
            if any(row.kind == "REQUIRE_AUDIO" for row in story_input.intent.hard_constraints)
            and not has_source_audio
            and not has_authorized_music
            else ()
        ),
        *(("USER_EVENT_ORDER_CONSTRAINT_CYCLE",) if order_cycle else ()),
    ]
    if infeasible:
        return StoryOptResult(
            status="INFEASIBLE",
            solver_status="PROVEN_INFEASIBLE",
            model_scope="FULL",
            objective_scope="HEURISTIC_APPROXIMATION",
            infeasibility_reasons=tuple(sorted(set(infeasible))),
            adjustment_suggestions=tuple(
                [
                    *story_input.intent.clarification_questions,
                    "Add authorized footage for required events.",
                    "Reduce the requested duration or widen its tolerance.",
                ]
            ),
            constraints=_constraint_report(story_input, None),
            elapsed_ms=(time.monotonic() - started) * 1000,
        )

    best = _select_state(story_input, candidates, started=started)
    if best is None:
        timed_out = time.monotonic() - started > story_input.config.max_runtime_ms / 1000
        return StoryOptResult(
            status="UNKNOWN",
            solver_status="TIMEOUT" if timed_out else "SEARCH_EXHAUSTED",
            model_scope="REDUCED",
            objective_scope="HEURISTIC_APPROXIMATION",
            infeasibility_reasons=("SEARCH_TIMEOUT" if timed_out else "SEARCH_EXHAUSTED",),
            adjustment_suggestions=("Increase the planning budget or reduce the candidate set.",),
            constraints=_constraint_report(story_input, None),
            elapsed_ms=(time.monotonic() - started) * 1000,
        )
    if not best.selected:
        return StoryOptResult(
            status="UNKNOWN",
            solver_status="SEARCH_EXHAUSTED",
            model_scope="REDUCED",
            objective_scope="HEURISTIC_APPROXIMATION",
            infeasibility_reasons=("SEARCH_EXHAUSTED_WITHOUT_SELECTION",),
            adjustment_suggestions=tuple(story_input.intent.clarification_questions),
            constraints=_constraint_report(story_input, None),
            elapsed_ms=(time.monotonic() - started) * 1000,
        )

    timeline = materialize_selection(story_input, best.selected)
    outside_duration_range = (lower is not None and timeline.total_duration_us < lower) or (
        upper is not None and timeline.total_duration_us > upper
    )
    if outside_duration_range:
        return StoryOptResult(
            status="UNKNOWN",
            solver_status="SEARCH_EXHAUSTED",
            model_scope="REDUCED",
            objective_scope="HEURISTIC_APPROXIMATION",
            infeasibility_reasons=(
                "NO_SELECTION_WITHIN_DURATION_RANGE_FOUND",
                f"ACTUAL_DURATION_US:{timeline.total_duration_us}",
                f"REQUIRED_RANGE_US:{lower}..{upper}",
            ),
            adjustment_suggestions=(
                "Widen the duration tolerance or provide more authorized footage.",
            ),
            constraints=_constraint_report(story_input, timeline),
            elapsed_ms=(time.monotonic() - started) * 1000,
        )

    validation = validate_timeline(timeline, story_input)
    selected_ids = {row.candidate_id for row in best.selected}
    unselected = tuple(
        UnselectedCandidate(
            candidate_id=row.candidate_id,
            reason=(
                "EXCLUDED_BY_USER_TERM"
                if any(
                    term.casefold() in _candidate_haystack(row)
                    for term in story_input.intent.exclude_terms
                )
                else "UNAUTHORIZED"
                if not _candidate_authorized(row)
                else "DUPLICATE_OR_OVERLAPPING_CROP"
                if not _can_add(row, best.selected)
                else "LOWER_MARGINAL_OBJECTIVE_VALUE"
                if row.candidate_id not in selected_ids
                else "SELECTED"
            ),
        )
        for row in story_input.candidates
        if row.candidate_id not in selected_ids
    )
    constraint_issues = [issue for issue in validation.issues if issue.startswith("CONSTRAINT_")]
    if constraint_issues:
        return StoryOptResult(
            status="INFEASIBLE",
            solver_status="PROVEN_INFEASIBLE",
            model_scope="REDUCED",
            objective_scope="HEURISTIC_APPROXIMATION",
            timeline=timeline,
            constraints=_constraint_report(story_input, timeline),
            infeasibility_reasons=validation.issues,
            unselected_candidates=unselected,
            elapsed_ms=(time.monotonic() - started) * 1000,
            validation_status="INVALID",
        )
    if validation.status != "VALID":
        return StoryOptResult(
            status="INVALID",
            solver_status="INVALID",
            model_scope="REDUCED",
            objective_scope="HEURISTIC_APPROXIMATION",
            timeline=timeline,
            constraints=_constraint_report(story_input, timeline),
            infeasibility_reasons=validation.issues,
            unselected_candidates=unselected,
            elapsed_ms=(time.monotonic() - started) * 1000,
            validation_status="INVALID",
        )
    return StoryOptResult(
        status="FEASIBLE",
        solver_status="FEASIBLE",
        model_scope="REDUCED",
        objective_scope="HEURISTIC_APPROXIMATION",
        timeline=timeline,
        objective=_objective(story_input, timeline),
        constraints=_constraint_report(story_input, timeline),
        unselected_candidates=unselected,
        warnings=(
            "EXACT_GLOBAL_OPTIMUM_NOT_PROVEN",
            *(("MODEL_UNAVAILABLE_RULE_INTENT_FALLBACK",) if story_input.intent.degraded else ()),
            *(
                ("TIME_ORDER_UNKNOWN_FOR_REFERENCE_ONLY",)
                if timeline.unknown_order_event_ids
                else ()
            ),
            *story_input.intent.degradation_reasons,
        ),
        elapsed_ms=(time.monotonic() - started) * 1000,
        validation_status="VALID",
    )


__all__ = ["ALGORITHM_VERSION", "materialize_selection", "optimize_story"]
