"""Build legal cropped ClipCandidate variants from EventGraph/v2 candidates."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from uuid import UUID

from eventgraph import EventGraphResultV2, EventRecord
from storyopt.contracts import (
    ClipCandidate,
    CreationIntent,
    EventPlanningRecord,
    SourceSubtitle,
    StoryOptConfig,
    clamp,
    stable_digest,
)


def event_planning_records(
    events: Sequence[EventRecord],
) -> tuple[EventPlanningRecord, ...]:
    return tuple(
        EventPlanningRecord(
            event_id=event.event_id,
            title=event.title,
            labels=tuple(sorted(set(event.reasons))),
            importance=event.importance.creative_score,
            time_status=event.time_status,
            core_start_ref_us=event.core_start_ref_us,
            core_end_ref_us=event.core_end_ref_us,
        )
        for event in events
    )


def _lexical_relevance(
    intent: CreationIntent,
    *,
    title: str,
    labels: Sequence[str],
) -> tuple[float, tuple[str, ...]]:
    haystack = " ".join((title, *labels)).casefold()
    target_terms = {
        term.casefold()
        for term in (*intent.focus_events, *intent.include_terms)
        if term.strip()
    }
    excluded = {
        term.casefold()
        for term in intent.exclude_terms
        if term.strip()
    }
    matches = sum(term in haystack for term in target_terms)
    conflicts = sum(term in haystack for term in excluded)
    score = clamp(0.45 + min(0.45, matches * 0.18) - conflicts * 0.30)
    reasons = tuple(
        [
            *(f"INTENT_TERM_MATCH:{term}" for term in sorted(target_terms) if term in haystack),
            *(f"INTENT_TERM_EXCLUDED:{term}" for term in sorted(excluded) if term in haystack),
        ]
    )
    return score, reasons


def _preferred_duration(
    intent: CreationIntent,
    config: StoryOptConfig,
) -> int:
    if intent.style == "ENERGETIC" or intent.style == "LIGHT":
        target = 2_400_000
    elif intent.style == "CINEMATIC":
        target = 5_500_000
    elif intent.style == "DOCUMENTARY":
        target = 6_000_000
    else:
        target = 4_000_000
    return max(
        config.minimum_clip_duration_us,
        min(config.maximum_clip_duration_us, target),
    )


def _windows(
    start_us: int,
    end_us: int,
    preferred_us: int,
    minimum_us: int,
    maximum_us: int,
) -> tuple[tuple[int, int], ...]:
    available = end_us - start_us
    if available <= minimum_us:
        return ((start_us, end_us),)
    desired = min(available, max(minimum_us, preferred_us))
    maximum_desired = min(available, maximum_us)
    variants = {
        (start_us, start_us + desired),
        (max(start_us, end_us - desired), end_us),
        (
            start_us + max(0, (available - desired) // 2),
            start_us + max(0, (available - desired) // 2) + desired,
        ),
        (start_us, start_us + maximum_desired),
    }
    if available >= minimum_us * 2:
        variants.add((start_us, start_us + minimum_us))
        variants.add((end_us - minimum_us, end_us))
    return tuple(sorted(variants))


def build_clip_candidates(
    graph: EventGraphResultV2,
    intent: CreationIntent,
    config: StoryOptConfig | None = None,
    *,
    subtitles: Mapping[str, Sequence[SourceSubtitle]] | None = None,
) -> tuple[ClipCandidate, ...]:
    resolved = config or StoryOptConfig()
    if len(graph.candidates) > resolved.max_candidates:
        raise ValueError("StoryOpt candidate budget exceeded")
    event_by_id = {event.event_id: event for event in graph.events}
    rows: list[ClipCandidate] = []
    preferred = _preferred_duration(intent, resolved)
    for graph_candidate in graph.candidates:
        if graph_candidate.mapping_status in {
            "OUTSIDE_SUPPORT",
            "PARTIAL_SUPPORT_NOT_EXTRAPOLATED",
        }:
            # The source pixels remain usable, but the candidate cannot claim a
            # trustworthy reference-time relation.
            pass
        event = event_by_id.get(graph_candidate.event_id or "")
        title = event.title if event is not None else ""
        labels = tuple(
            sorted(
                {
                    *graph_candidate.scene_labels,
                    *graph_candidate.activity_labels,
                    *graph_candidate.authorized_subject_tags,
                }
            )
        )
        relevance, reasons = _lexical_relevance(
            intent,
            title=title,
            labels=labels,
        )
        for index, (start_us, end_us) in enumerate(
            _windows(
                graph_candidate.source_start_us,
                graph_candidate.source_end_us,
                preferred,
                resolved.minimum_clip_duration_us,
                resolved.maximum_clip_duration_us,
            )
        ):
            candidate_id = stable_digest(
                [
                    graph_candidate.candidate_id,
                    start_us,
                    end_us,
                ],
                "coframe.storyopt.clip-candidate",
            )
            local_subtitles = tuple(
                row
                for row in (subtitles or {}).get(candidate_id, ())
                if row.end_us > start_us and row.start_us < end_us
            )
            rows.append(
                ClipCandidate(
                    candidate_id=candidate_id,
                    event_graph_candidate_id=graph_candidate.candidate_id,
                    event_id=graph_candidate.event_id,
                    asset_id=UUID(graph_candidate.asset_id),
                    source_sha256=graph_candidate.source_sha256,
                    shot_id=graph_candidate.shot_id,
                    viewpoint_id=graph_candidate.viewpoint_id,
                    source_start_us=start_us,
                    source_end_us=end_us,
                    first_frame_index=(
                        graph_candidate.frame_indexes[0]
                        if graph_candidate.frame_indexes
                        else None
                    ),
                    last_frame_index=(
                        graph_candidate.frame_indexes[-1]
                        if graph_candidate.frame_indexes
                        else None
                    ),
                    keyframe_ids=graph_candidate.keyframe_ids,
                    event_title=title,
                    labels=labels,
                    relevance=relevance,
                    quality=graph_candidate.quality_score,
                    quality_risks=graph_candidate.quality_risks,
                    event_importance=(
                        event.importance.creative_score
                        if event is not None
                        else 0.0
                    ),
                    duplicate_group_id=graph_candidate.duplicate_group_id,
                    duplicate_kind=graph_candidate.duplicate_kind,
                    independent_view_evidence=(
                        graph_candidate.independent_view_evidence
                    ),
                    alignment_status=(
                        "EXACT_SYNC"
                        if graph_candidate.mapping_status == "SUPPORTED"
                        else "OFFSET_ONLY"
                        if graph_candidate.alignment_status == "OFFSET_ONLY"
                        else "UNKNOWN"
                    ),
                    reference_component_id=(
                        graph_candidate.reference_time_component_id
                    ),
                    reference_start_us=graph_candidate.reference_start_us,
                    reference_end_us=graph_candidate.reference_end_us,
                    alignment_uncertainty_us=(
                        graph_candidate.alignment_uncertainty_us
                    ),
                    audio_evidence=graph_candidate.audio_tokens,
                    semantic_evidence=(
                        *graph_candidate.scene_labels,
                        *graph_candidate.activity_labels,
                    ),
                    content_evidence=(
                        *graph_candidate.authorized_subject_tags,
                        *graph_candidate.local_evidence_refs,
                    ),
                    subtitles=local_subtitles,
                    has_original_audio=bool(
                        graph_candidate.audio_tokens
                        or graph_candidate.speech_tokens
                    ),
                    authorization_ok=bool(
                        graph_candidate.authorization_identity
                    ),
                    authorization_refs=(
                        graph_candidate.authorization_identity
                    ),
                    upstream_feature_identity=(
                        graph_candidate.upstream_feature_identity
                    ),
                    reasons=tuple(
                        sorted(
                            {
                                *reasons,
                                *graph_candidate.reasons,
                                f"CROP_VARIANT:{index}",
                            }
                        )
                    ),
                )
            )
    return tuple(rows)


def enrich_subtitles(
    candidates: Sequence[ClipCandidate],
    subtitles_by_asset: Mapping[UUID, Sequence[SourceSubtitle]],
) -> tuple[ClipCandidate, ...]:
    rows: list[ClipCandidate] = []
    for candidate in candidates:
        local = tuple(
            subtitle
            for subtitle in subtitles_by_asset.get(candidate.asset_id, ())
            if subtitle.end_us > candidate.source_start_us
            and subtitle.start_us < candidate.source_end_us
        )
        rows.append(candidate.model_copy(update={"subtitles": local}))
    return tuple(rows)


__all__ = [
    "build_clip_candidates",
    "enrich_subtitles",
    "event_planning_records",
]
