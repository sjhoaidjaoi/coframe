"""Build legal cropped ClipCandidate variants from EventGraph/v2 candidates."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from uuid import UUID

from eventgraph import EventCandidateV2, EventGraphResultV2, EventRecord
from storyopt.contracts import (
    ClipCandidate,
    CreationIntent,
    EventPlanningRecord,
    LocalEvidenceWindow,
    LocalFrameSample,
    SourceSubtitle,
    StoryOptConfig,
    clamp,
    stable_digest,
)
from storyopt.creative import style_profile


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
        term.casefold() for term in (*intent.focus_events, *intent.include_terms) if term.strip()
    }
    excluded = {term.casefold() for term in intent.exclude_terms if term.strip()}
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
    return style_profile(intent, config).preferred_clip_us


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
    return tuple(sorted(variants))


def build_clip_candidates(
    graph: EventGraphResultV2,
    intent: CreationIntent,
    config: StoryOptConfig | None = None,
    *,
    subtitles: Mapping[UUID, Sequence[SourceSubtitle]] | None = None,
) -> tuple[ClipCandidate, ...]:
    resolved = config or StoryOptConfig()
    if len(graph.candidates) > resolved.max_candidates:
        raise ValueError("StoryOpt candidate budget exceeded")
    event_by_id = {event.event_id: event for event in graph.events}
    rows: list[ClipCandidate] = []
    preferred = _preferred_duration(intent, resolved)
    profile = style_profile(intent, resolved)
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
        for index, (start_us, end_us) in enumerate(
            _windows(
                graph_candidate.source_start_us,
                graph_candidate.source_end_us,
                preferred,
                profile.minimum_clip_us,
                profile.maximum_clip_us,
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
            evidence_windows = tuple(
                LocalEvidenceWindow(
                    start_us=max(start_us, window.start_us),
                    end_us=min(end_us, window.end_us),
                    source_ref=window.source_ref,
                    evidence_kind=window.evidence_kind,
                    audio_tokens=window.audio_tokens,
                    speech_tokens=window.speech_tokens,
                    scene_labels=window.scene_labels,
                    activity_labels=window.activity_labels,
                    keyframe_ids=window.keyframe_ids,
                    quality_score=window.quality_score,
                    quality_risks=window.quality_risks,
                    producer_identity=window.producer_identity,
                )
                for window in graph_candidate.local_evidence_windows
                if window.end_us > start_us and window.start_us < end_us
            )
            labels = tuple(
                sorted(
                    {
                        *(
                            label
                            for window in evidence_windows
                            for label in (
                                *window.scene_labels,
                                *window.activity_labels,
                            )
                        ),
                    }
                )
            )
            relevance, reasons = _lexical_relevance(
                intent,
                title=title,
                labels=labels,
            )
            frame_samples = tuple(
                LocalFrameSample(
                    frame_index=sample.frame_index,
                    time_us=sample.time_us,
                    video_stream_index=graph_candidate.source_video_stream_index,
                )
                for sample in graph_candidate.local_frame_samples
                if start_us <= sample.time_us < end_us
            )
            quality_values = [
                window.quality_score
                for window in evidence_windows
                if window.quality_score is not None
            ]
            reference_start, reference_end = _mapped_crop_reference(
                graph_candidate,
                start_us,
                end_us,
            )
            local_subtitles = tuple(
                row
                for row in (subtitles or {}).get(
                    UUID(graph_candidate.asset_id),
                    (),
                )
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
                    source_video_stream_index=graph_candidate.source_video_stream_index,
                    first_frame_index=(
                        min((sample.frame_index for sample in frame_samples), default=None)
                    ),
                    last_frame_index=(
                        max((sample.frame_index for sample in frame_samples), default=None)
                    ),
                    frame_samples=frame_samples,
                    keyframe_ids=tuple(
                        sorted(
                            {
                                keyframe
                                for window in evidence_windows
                                for keyframe in window.keyframe_ids
                            }
                        )
                    ),
                    event_title=title,
                    labels=labels,
                    relevance=relevance,
                    quality=(sum(quality_values) / len(quality_values) if quality_values else None),
                    quality_risks=tuple(
                        sorted(
                            {risk for window in evidence_windows for risk in window.quality_risks}
                        )
                    ),
                    event_importance=(
                        event.importance.creative_score if event is not None else 0.0
                    ),
                    duplicate_group_id=graph_candidate.duplicate_group_id,
                    duplicate_kind=graph_candidate.duplicate_kind,
                    independent_view_evidence=(graph_candidate.independent_view_evidence),
                    alignment_status=(
                        "EXACT_SYNC"
                        if graph_candidate.mapping_status == "SUPPORTED"
                        else "OFFSET_ONLY"
                        if graph_candidate.alignment_status == "OFFSET_ONLY"
                        else "UNKNOWN"
                    ),
                    reference_component_id=(graph_candidate.reference_time_component_id),
                    reference_start_us=reference_start,
                    reference_end_us=reference_end,
                    alignment_uncertainty_us=(graph_candidate.alignment_uncertainty_us),
                    audio_evidence=tuple(
                        sorted(
                            {
                                token
                                for window in evidence_windows
                                for token in (*window.audio_tokens, *window.speech_tokens)
                            }
                        )
                    ),
                    semantic_evidence=labels,
                    content_evidence=tuple(
                        sorted({window.source_ref for window in evidence_windows})
                    ),
                    evidence_windows=evidence_windows,
                    subtitles=local_subtitles,
                    has_original_audio=any(
                        window.audio_tokens or window.speech_tokens for window in evidence_windows
                    ),
                    authorization_ok=bool(graph_candidate.authorization_identity),
                    authorization_refs=graph_candidate.authorization_identity,
                    upstream_feature_identity=(graph_candidate.upstream_feature_identity),
                    reasons=tuple(
                        sorted(
                            {
                                *reasons,
                                *graph_candidate.reasons,
                                f"CROP_VARIANT:{index}",
                                *(
                                    ("LOCAL_EVIDENCE_WINDOWS_APPLIED",)
                                    if evidence_windows
                                    else ("LOCAL_EVIDENCE_UNAVAILABLE",)
                                ),
                            }
                        )
                    ),
                )
            )
    return tuple(rows)


def _mapped_crop_reference(
    graph_candidate: EventCandidateV2,
    start_us: int,
    end_us: int,
) -> tuple[int | None, int | None]:
    candidate_start = graph_candidate.source_start_us
    candidate_end = graph_candidate.source_end_us
    reference_start = graph_candidate.reference_start_us
    reference_end = graph_candidate.reference_end_us
    if (
        graph_candidate.mapping_status != "SUPPORTED"
        or reference_start is None
        or reference_end is None
        or int(reference_end) - int(reference_start) != candidate_end - candidate_start
    ):
        return None, None
    return (
        int(reference_start) + start_us - candidate_start,
        int(reference_start) + end_us - candidate_start,
    )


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
