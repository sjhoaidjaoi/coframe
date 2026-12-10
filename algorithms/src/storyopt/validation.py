"""Independent, constraint-specific validation of StoryOpt timelines."""

from __future__ import annotations

from collections import Counter
from itertools import combinations, pairwise

from storyopt.contracts import (
    ClipCandidate,
    ConstraintEvaluation,
    HardConstraint,
    StoryOptInput,
    StoryTimeline,
    TimelineClip,
    TimelineValidation,
    stable_digest,
)


def _evaluation(
    constraint: HardConstraint,
    status: str,
    detail: str,
) -> ConstraintEvaluation:
    return ConstraintEvaluation(
        constraint_id=constraint.constraint_id,
        kind=constraint.kind,
        status=status,  # type: ignore[arg-type]
        satisfied=status == "SATISFIED",
        detail=detail,
    )


def _candidate_haystack(candidate: ClipCandidate) -> str:
    return " ".join((candidate.event_title, *candidate.labels)).casefold()


def _clip_candidate(
    clip: TimelineClip,
    candidates: dict[str, ClipCandidate],
) -> ClipCandidate | None:
    return candidates.get(clip.candidate_id)


def _source_ranges_overlap(left: ClipCandidate, right: ClipCandidate) -> bool:
    return left.source_sha256 == right.source_sha256 and min(
        left.source_end_us, right.source_end_us
    ) > max(left.source_start_us, right.source_start_us)


def _audio_present(timeline: StoryTimeline) -> bool:
    return any(
        track.output_end_us is not None and track.output_end_us > track.output_start_us
        for track in timeline.audio_tracks
    )


def _subtitle_authorized(
    timeline: StoryTimeline,
    input_value: StoryOptInput,
) -> bool:
    candidates = {row.candidate_id: row for row in input_value.candidates}
    for subtitle in timeline.subtitle_segments:
        clip = next(
            (row for row in timeline.clips if row.clip_id == subtitle.clip_id),
            None,
        )
        candidate = candidates.get(clip.candidate_id) if clip is not None else None
        if candidate is None:
            return False
        if not any(
            source.text == subtitle.text
            and source.start_us < subtitle.source_end_us
            and source.end_us > subtitle.source_start_us
            and source.authorization_ref == subtitle.authorization_ref
            for source in candidate.subtitles
        ):
            return False
    return bool(timeline.subtitle_segments)


def evaluate_constraint(
    constraint: HardConstraint,
    input_value: StoryOptInput,
    timeline: StoryTimeline | None,
) -> ConstraintEvaluation:
    """Evaluate one hard constraint from actual selected material."""

    if timeline is None:
        return _evaluation(constraint, "UNSATISFIED", "NO_TIMELINE")
    candidates = {row.candidate_id: row for row in input_value.candidates}
    selected = tuple(
        candidate
        for clip in timeline.clips
        if (candidate := _clip_candidate(clip, candidates)) is not None
    )
    selected_events = {clip.event_id for clip in timeline.clips if clip.event_id is not None}

    if constraint.kind == "TARGET_DURATION":
        expected = int(constraint.value)
        delta = abs(timeline.total_duration_us - expected)
        if delta <= input_value.intent.duration_tolerance_us:
            return _evaluation(
                constraint,
                "SATISFIED",
                f"DURATION={timeline.total_duration_us};TARGET={expected};DELTA={delta}",
            )
        return _evaluation(
            constraint,
            "UNSATISFIED",
            f"DURATION={timeline.total_duration_us};TARGET={expected};DELTA={delta}",
        )
    if constraint.kind in {"MIN_DURATION", "MAX_DURATION"}:
        expected = int(constraint.value)
        satisfied = (
            timeline.total_duration_us >= expected
            if constraint.kind == "MIN_DURATION"
            else timeline.total_duration_us <= expected
        )
        return _evaluation(
            constraint,
            "SATISFIED" if satisfied else "UNSATISFIED",
            f"DURATION={timeline.total_duration_us};VALUE={expected}",
        )
    if constraint.kind == "MAX_CANDIDATES":
        expected = int(constraint.value)
        return _evaluation(
            constraint,
            "SATISFIED" if len(input_value.candidates) <= expected else "UNSATISFIED",
            f"ACTUAL={len(input_value.candidates)};MAX={expected}",
        )
    if constraint.kind == "MAX_SELECTED_CLIPS":
        expected = int(constraint.value)
        return _evaluation(
            constraint,
            "SATISFIED" if len(timeline.clips) <= expected else "UNSATISFIED",
            f"ACTUAL={len(timeline.clips)};MAX={expected}",
        )
    if constraint.kind == "ASPECT_RATIO":
        return _evaluation(
            constraint,
            "SATISFIED" if timeline.aspect_ratio == constraint.value else "UNSATISFIED",
            f"ACTUAL={timeline.aspect_ratio};EXPECTED={constraint.value}",
        )
    if constraint.kind == "MUST_INCLUDE_EVENT":
        return _evaluation(
            constraint,
            "SATISFIED" if constraint.value in selected_events else "UNSATISFIED",
            f"EXPECTED={constraint.value};SELECTED={','.join(sorted(selected_events))}",
        )
    if constraint.kind == "MUST_INCLUDE_TERM":
        needle = constraint.value.casefold()
        matches = [row.candidate_id for row in selected if needle in _candidate_haystack(row)]
        return _evaluation(
            constraint,
            "SATISFIED" if matches else "UNSATISFIED",
            f"TERM={constraint.value};MATCHES={','.join(sorted(matches))}",
        )
    if constraint.kind == "EXCLUDE_EVENT":
        return _evaluation(
            constraint,
            "SATISFIED" if constraint.value not in selected_events else "UNSATISFIED",
            f"EVENT={constraint.value};SELECTED={constraint.value in selected_events}",
        )
    if constraint.kind in {"EXCLUDE_TERM", "EXCLUDE_ASSET"}:
        needle = constraint.value.casefold()
        matches = [
            row.candidate_id
            for row in selected
            if (
                needle in _candidate_haystack(row)
                if constraint.kind == "EXCLUDE_TERM"
                else needle == str(row.asset_id).casefold()
            )
        ]
        return _evaluation(
            constraint,
            "SATISFIED" if not matches else "UNSATISFIED",
            f"VALUE={constraint.value};MATCHES={','.join(sorted(matches))}",
        )
    if constraint.kind == "NO_DUPLICATES":
        duplicate_groups = [row.duplicate_group_id for row in selected if row.duplicate_group_id]
        overlap_pairs = [
            (left.candidate_id, right.candidate_id)
            for left, right in combinations(selected, 2)
            if (left.duplicate_group_id and left.duplicate_group_id == right.duplicate_group_id)
            or _source_ranges_overlap(left, right)
        ]
        duplicate = len(duplicate_groups) != len(set(duplicate_groups)) or bool(overlap_pairs)
        return _evaluation(
            constraint,
            "SATISFIED" if not duplicate else "UNSATISFIED",
            f"DUPLICATE_GROUPS={len(duplicate_groups)};"
            f"UNIQUE_GROUPS={len(set(duplicate_groups))};"
            f"OVERLAP_PAIRS={len(overlap_pairs)}",
        )
    if constraint.kind == "PRESERVE_ORIGINAL_AUDIO":
        preserved = [
            clip.candidate_id
            for clip in timeline.clips
            if clip.original_audio_enabled
            and (candidate := candidates.get(clip.candidate_id)) is not None
            and candidate.has_original_audio
        ]
        return _evaluation(
            constraint,
            "SATISFIED" if preserved else "UNSATISFIED",
            f"PRESERVED={','.join(sorted(preserved))}",
        )
    if constraint.kind == "MUTE_ORIGINAL_AUDIO":
        disabled = all(not row.original_audio_enabled for row in timeline.clips)
        return _evaluation(
            constraint,
            "SATISFIED" if disabled else "UNSATISFIED",
            f"ORIGINAL_AUDIO_ENABLED={not disabled}",
        )
    if constraint.kind == "REQUIRE_AUDIO":
        status = "SATISFIED" if _audio_present(timeline) else "UNSATISFIED"
        return _evaluation(constraint, status, f"AUDIO_TRACKS={len(timeline.audio_tracks)}")
    if constraint.kind == "REQUIRE_MUSIC":
        music = [row for row in timeline.audio_tracks if row.kind == "MUSIC"]
        authorized = [
            row
            for row in music
            if row.authorization_ref
            and any(
                asset.music_id in row.track_id
                and asset.authorization_ref == row.authorization_ref
                and asset.internal_use_authorized
                and asset.derivative_authorized
                and asset.export_authorized
                and not asset.withdrawn
                for asset in input_value.music_assets
            )
        ]
        return _evaluation(
            constraint,
            "SATISFIED" if authorized else "UNSATISFIED",
            f"MUSIC_TRACKS={len(music)};AUTHORIZED={len(authorized)}",
        )
    if constraint.kind == "NO_MUSIC":
        music_present = any(row.kind == "MUSIC" for row in timeline.audio_tracks)
        return _evaluation(
            constraint,
            "SATISFIED" if not music_present else "UNSATISFIED",
            f"MUSIC_PRESENT={music_present}",
        )
    if constraint.kind == "REQUIRE_SUBTITLES":
        status = "SATISFIED" if _subtitle_authorized(timeline, input_value) else "UNSATISFIED"
        return _evaluation(
            constraint,
            status,
            f"SUBTITLES={len(timeline.subtitle_segments)}",
        )
    if constraint.kind == "NO_SUBTITLES":
        return _evaluation(
            constraint,
            "SATISFIED" if not timeline.subtitle_segments else "UNSATISFIED",
            f"SUBTITLES={len(timeline.subtitle_segments)}",
        )
    if constraint.kind in {"EVENT_BEFORE", "EVENT_AFTER"}:
        try:
            left, right = constraint.value.split(">", 1)
        except ValueError:
            return _evaluation(constraint, "UNSATISFIED", "EVENT_ORDER_VALUE_INVALID")
        observed: list[str] = []
        for clip in timeline.clips:
            if clip.event_id is not None and clip.event_id not in observed:
                observed.append(clip.event_id)
        if left not in observed or right not in observed:
            return _evaluation(
                constraint,
                "UNSATISFIED",
                f"ORDER_ENDPOINTS_NOT_SELECTED:{left}>{right}",
            )
        actual_before = observed.index(left) < observed.index(right)
        expected_before = constraint.kind == "EVENT_BEFORE"
        return _evaluation(
            constraint,
            "SATISFIED" if actual_before == expected_before else "UNSATISFIED",
            f"OBSERVED={','.join(observed)};EXPECTED={constraint.kind}:{left}>{right}",
        )
    return _evaluation(
        constraint,
        "UNSUPPORTED",
        f"CONSTRAINT_KIND_NOT_IMPLEMENTED:{constraint.kind}",
    )


def constraint_report(
    input_value: StoryOptInput,
    timeline: StoryTimeline | None,
) -> tuple[ConstraintEvaluation, ...]:
    return tuple(
        evaluate_constraint(constraint, input_value, timeline)
        for constraint in input_value.intent.hard_constraints
    )


def validate_timeline(
    timeline: StoryTimeline,
    story_input: StoryOptInput,
) -> TimelineValidation:
    issues: list[str] = []
    candidates = {row.candidate_id: row for row in story_input.candidates}
    events = {row.event_id: row for row in story_input.events}
    clips = timeline.clips

    if timeline.graph_run_id != story_input.graph_run_id:
        issues.append("GRAPH_RUN_ID_MISMATCH")
    if timeline.graph_token != story_input.graph_token:
        issues.append("GRAPH_TOKEN_MISMATCH")
    if timeline.graph_schema_version != story_input.graph_schema_version:
        issues.append("GRAPH_SCHEMA_VERSION_MISMATCH")
    if timeline.config_sha256 != story_input.config.sha256:
        issues.append("CONFIG_DIGEST_MISMATCH")
    if timeline.intent_digest != stable_digest(
        story_input.intent.model_dump(mode="json"),
        "coframe.storyopt.intent",
    ):
        issues.append("INTENT_DIGEST_MISMATCH")
    if timeline.aspect_ratio != (story_input.intent.aspect_ratio or "LANDSCAPE"):
        issues.append("TIMELINE_ASPECT_RATIO_MISMATCH")
    if [row.ordinal for row in clips] != list(range(len(clips))):
        issues.append("ORDINALS_NOT_CONTIGUOUS")
    if len({row.clip_id for row in clips}) != len(clips):
        issues.append("DUPLICATE_CLIP_ID")
    if len({row.candidate_id for row in clips}) != len(clips):
        issues.append("DUPLICATE_CANDIDATE_SELECTION")
    if clips and clips[0].output_start_us != 0:
        issues.append("FIRST_CLIP_DOES_NOT_START_AT_ZERO")

    transitions = {(row.from_clip_id, row.to_clip_id): row for row in timeline.transitions}
    if len(transitions) != len(timeline.transitions):
        issues.append("DUPLICATE_TRANSITION_ENDPOINT")
    expected_transition_ids = {f"transition-{index}" for index in range(1, len(clips))}
    actual_transition_ids = {row.transition_id for row in timeline.transitions}
    if actual_transition_ids != expected_transition_ids:
        issues.append("TRANSITION_IDS_DO_NOT_MATCH_ADJACENCY")
    actual_transition_pairs = {(row.from_clip_id, row.to_clip_id) for row in timeline.transitions}
    expected_transition_pairs = {(left.clip_id, right.clip_id) for left, right in pairwise(clips)}
    if actual_transition_pairs != expected_transition_pairs:
        issues.append("TRANSITION_ENDPOINTS_DO_NOT_MATCH_ADJACENCY")

    selected_duplicate_groups: list[str] = []
    selected_candidates: list[ClipCandidate] = []
    for index, clip in enumerate(clips):
        candidate = candidates.get(clip.candidate_id)
        if candidate is None:
            issues.append(f"UNKNOWN_CANDIDATE:{clip.clip_id}")
            continue
        selected_candidates.append(candidate)
        if not candidate.authorization_ok or not candidate.authorization_refs:
            issues.append(f"CLIP_AUTHORIZATION_INVALID:{clip.clip_id}")
        if not set(clip.authorization_refs) <= set(candidate.authorization_refs):
            issues.append(f"CLIP_AUTHORIZATION_IDENTITY_MISMATCH:{clip.clip_id}")
        if (
            clip.asset_id != candidate.asset_id
            or clip.source_sha256 != candidate.source_sha256
            or clip.shot_id != candidate.shot_id
            or clip.video_stream_index != candidate.source_video_stream_index
        ):
            issues.append(f"CLIP_SOURCE_IDENTITY_MISMATCH:{clip.clip_id}")
        if clip.event_id != candidate.event_id:
            issues.append(f"CLIP_EVENT_IDENTITY_MISMATCH:{clip.clip_id}")
        if clip.event_id is not None and clip.event_id not in events:
            issues.append(f"CLIP_UNKNOWN_EVENT:{clip.clip_id}")
        if (
            clip.source_start_us < candidate.source_start_us
            or clip.source_end_us > candidate.source_end_us
        ):
            issues.append(f"CLIP_SOURCE_RANGE_OUTSIDE_CANDIDATE:{clip.clip_id}")
        if clip.source_end_us <= clip.source_start_us:
            issues.append(f"CLIP_NONPOSITIVE_SOURCE_DURATION:{clip.clip_id}")
        if clip.output_end_us <= clip.output_start_us:
            issues.append(f"CLIP_NONPOSITIVE_OUTPUT_DURATION:{clip.clip_id}")
        if clip.source_end_us - clip.source_start_us != clip.output_end_us - clip.output_start_us:
            issues.append(f"UNSUPPORTED_TIMELINE_SPEED_MAPPING:{clip.clip_id}")
        if clip.original_audio_enabled and candidate.has_original_audio:
            if clip.audio_stream_index != candidate.audio_stream_index:
                issues.append(f"CLIP_AUDIO_STREAM_IDENTITY_MISMATCH:{clip.clip_id}")
        elif clip.original_audio_enabled:
            issues.append(f"CLIP_AUDIO_CLAIMED_WITHOUT_SOURCE:{clip.clip_id}")
        if index:
            previous = clips[index - 1]
            transition = transitions.get((previous.clip_id, clip.clip_id))
            if transition is None:
                issues.append(f"ADJACENCY_TRANSITION_MISSING:{clip.clip_id}")
                continue
            expected_start = previous.output_end_us - transition.overlap_us
            if clip.output_start_us != expected_start:
                issues.append(f"CLIP_OUTPUT_GAP_OR_OVERLAP:{clip.clip_id}")
            if transition.overlap_us > min(
                previous.output_end_us - previous.output_start_us,
                clip.output_end_us - clip.output_start_us,
            ):
                issues.append(f"TRANSITION_EXCEEDS_CLIP:{clip.clip_id}")
            if story_input.intent.transition_preference == "HARD_CUT" and (
                transition.kind != "HARD_CUT" or transition.overlap_us != 0
            ):
                issues.append(f"HARD_CUT_PREFERENCE_VIOLATED:{clip.clip_id}")
            if story_input.intent.transition_preference == "DISSOLVE" and (
                transition.kind != "DISSOLVE" or transition.overlap_us <= 0
            ):
                issues.append(f"DISSOLVE_PREFERENCE_VIOLATED:{clip.clip_id}")
            if story_input.intent.transition_preference == "FADE" and (
                transition.kind != "FADE" or transition.overlap_us <= 0
            ):
                issues.append(f"FADE_PREFERENCE_VIOLATED:{clip.clip_id}")
            if transition.kind == "HARD_CUT" and transition.overlap_us != 0:
                issues.append(f"HARD_CUT_HAS_OVERLAP:{clip.clip_id}")
            if transition.kind != "HARD_CUT" and transition.overlap_us <= 0:
                issues.append(f"NONZERO_TRANSITION_HAS_NO_OVERLAP:{clip.clip_id}")
            previous_candidate = candidates.get(previous.candidate_id)
            if transition.overlap_us and previous_candidate is not None:  # noqa: SIM102
                if (
                    previous_candidate.event_id == candidate.event_id
                    and previous_candidate.viewpoint_id != candidate.viewpoint_id
                ):
                    reference_overlap = min(
                        previous_candidate.reference_end_us or 0,
                        candidate.reference_end_us or 0,
                    ) - max(
                        previous_candidate.reference_start_us or 0,
                        candidate.reference_start_us or 0,
                    )
                    if (
                        previous_candidate.alignment_status != "EXACT_SYNC"
                        or candidate.alignment_status != "EXACT_SYNC"
                        or previous_candidate.reference_component_id
                        != candidate.reference_component_id
                        or previous_candidate.viewpoint_id == candidate.viewpoint_id
                        or not previous_candidate.independent_view_evidence
                        or not candidate.independent_view_evidence
                        or reference_overlap < transition.overlap_us
                    ):
                        issues.append(f"MULTIVIEW_TRANSITION_EVIDENCE_INVALID:{clip.clip_id}")
        if timeline.algorithm_version in {
            "coframe.storyopt/v0.3",
            "coframe.storyopt/v0.3.1",
            "coframe.storyopt/v0.3.2",
        }:
            if clip.output_end_us - clip.output_start_us < 1_200_000:
                issues.append(f"EXTREMELY_SHORT_SELECTED_CLIP:{clip.clip_id}")
            if not 0.0 <= clip.creative_value <= 1.0:
                issues.append(f"CREATIVE_VALUE_INVALID:{clip.clip_id}")
        if candidate.duplicate_group_id:
            selected_duplicate_groups.append(candidate.duplicate_group_id)

    for _left, right in pairwise(clips):
        incoming = next(
            (row.overlap_us for row in timeline.transitions if row.to_clip_id == right.clip_id),
            0,
        )
        outgoing = next(
            (row.overlap_us for row in timeline.transitions if row.from_clip_id == right.clip_id),
            0,
        )
        if outgoing and incoming + outgoing >= right.output_end_us - right.output_start_us:
            issues.append(f"TRIPLE_TRANSITION_OVERLAP:{right.clip_id}")

    for group_id, count in Counter(selected_duplicate_groups).items():
        if count > 1:
            issues.append(f"DUPLICATE_GROUP_SELECTED_TWICE:{group_id}")
    for candidate_left, candidate_right in combinations(selected_candidates, 2):
        if _source_ranges_overlap(candidate_left, candidate_right):
            issues.append(
                "SOURCE_INTERVAL_OVERLAP:"
                f"{candidate_left.candidate_id}:{candidate_right.candidate_id}"
            )

    if clips and clips[-1].output_end_us != timeline.total_duration_us:
        issues.append("TIMELINE_TOTAL_DURATION_MISMATCH")
    source_total = sum(row.source_end_us - row.source_start_us for row in clips)
    overlap_total = sum(row.overlap_us for row in timeline.transitions)
    if source_total - overlap_total != timeline.total_duration_us:
        issues.append("TIMELINE_TRANSITION_ACCOUNTING_MISMATCH")

    music_by_id = {row.music_id: row for row in story_input.music_assets}
    for track in timeline.audio_tracks:
        if track.output_end_us is None or track.output_end_us <= track.output_start_us:
            issues.append(f"AUDIO_OUTPUT_RANGE_INVALID:{track.track_id}")
        if track.output_start_us < 0 or (
            track.output_end_us is not None and track.output_end_us > timeline.total_duration_us
        ):
            issues.append(f"AUDIO_OUTPUT_RANGE_OUTSIDE_TIMELINE:{track.track_id}")
        if track.fade_in_us + track.fade_out_us > (
            (track.output_end_us or 0) - track.output_start_us
        ):
            issues.append(f"AUDIO_FADE_EXCEEDS_RANGE:{track.track_id}")
        if track.kind == "ORIGINAL":
            if track.asset_id is not None:
                issues.append(f"ORIGINAL_AUDIO_TRACK_HAS_ASSET:{track.track_id}")
        else:
            music = music_by_id.get(track.track_id.removeprefix("music:"))
            if music is None:
                issues.append(f"MUSIC_ASSET_UNKNOWN:{track.track_id}")
                continue
            if (
                track.asset_id != music.asset_id
                or track.authorization_ref != music.authorization_ref
                or not music.internal_use_authorized
                or not music.derivative_authorized
                or not music.export_authorized
                or music.withdrawn
            ):
                issues.append(f"MUSIC_AUTHORIZATION_IDENTITY_INVALID:{track.track_id}")
            if (
                track.source_start_us < 0
                or track.source_end_us is None
                or track.source_end_us > music.duration_us
            ):
                issues.append(f"MUSIC_SOURCE_RANGE_INVALID:{track.track_id}")

    clips_by_id = {row.clip_id: row for row in clips}
    for subtitle in timeline.subtitle_segments:
        subtitle_clip = clips_by_id.get(subtitle.clip_id)
        if subtitle_clip is None:
            issues.append(f"SUBTITLE_UNKNOWN_CLIP:{subtitle.clip_id}")
            continue
        if (
            subtitle.source_start_us < subtitle_clip.source_start_us
            or subtitle.source_end_us > subtitle_clip.source_end_us
            or subtitle.source_end_us <= subtitle.source_start_us
        ):
            issues.append(f"SUBTITLE_SOURCE_RANGE_INVALID:{subtitle.subtitle_id}")
        expected_start = (
            subtitle_clip.output_start_us + subtitle.source_start_us - subtitle_clip.source_start_us
        )
        expected_end = (
            subtitle_clip.output_start_us + subtitle.source_end_us - subtitle_clip.source_start_us
        )
        if (
            subtitle.output_start_us != expected_start
            or subtitle.output_end_us != expected_end
            or subtitle.output_start_us < subtitle_clip.output_start_us
            or subtitle.output_end_us > subtitle_clip.output_end_us
        ):
            issues.append(f"SUBTITLE_OUTPUT_MAPPING_INVALID:{subtitle.subtitle_id}")
        candidate = candidates.get(subtitle_clip.candidate_id)
        if candidate is None or not any(
            source.authorization_ref == subtitle.authorization_ref
            and source.text == subtitle.text
            and source.start_us < subtitle.source_end_us
            and source.end_us > subtitle.source_start_us
            and source.requires_confirmation == subtitle.requires_confirmation
            for source in candidate.subtitles
        ):
            issues.append(f"SUBTITLE_AUTHORIZATION_OR_TEXT_INVALID:{subtitle.subtitle_id}")

    selected_events = {row.event_id for row in clips if row.event_id is not None}
    for event_id, event in events.items():
        if event.must_include and event_id not in selected_events:
            issues.append(f"MUST_INCLUDE_EVENT_MISSING:{event_id}")
        if event.excluded and event_id in selected_events:
            issues.append(f"EXCLUDED_EVENT_SELECTED:{event_id}")
    observed_event_order: list[str] = []
    for clip in clips:
        if clip.event_id is not None and clip.event_id not in observed_event_order:
            observed_event_order.append(clip.event_id)
    if not set(observed_event_order) <= set(timeline.event_order):
        issues.append("TIMELINE_EVENT_ORDER_IDENTITY_MISMATCH")
    else:
        expected_observed = [
            event_id for event_id in timeline.event_order if event_id in observed_event_order
        ]
        if observed_event_order != expected_observed:
            issues.append("TIMELINE_EVENT_ORDER_MISMATCH")
    if (
        timeline.unknown_order_event_ids
        and not set(timeline.unknown_order_event_ids) <= selected_events
    ):
        issues.append("UNKNOWN_ORDER_METADATA_INCONSISTENT")

    if timeline.algorithm_version in {
        "coframe.storyopt/v0.3",
        "coframe.storyopt/v0.3.1",
        "coframe.storyopt/v0.3.2",
    }:
        if timeline.story_plan is None:
            issues.append("STORY_PLAN_MISSING")
        else:
            planned = {clip_id for beat in timeline.story_plan.beats for clip_id in beat.clip_ids}
            if planned != {row.clip_id for row in clips}:
                issues.append("STORY_PLAN_CLIP_COVERAGE_MISMATCH")
            for beat in timeline.story_plan.beats:
                for clip_id in beat.clip_ids:
                    beat_clip = clips_by_id.get(clip_id)
                    if beat_clip is not None and not (
                        beat.output_start_us <= beat_clip.output_start_us
                        and beat_clip.output_end_us <= beat.output_end_us
                    ):
                        issues.append(f"STORY_BEAT_INTERVAL_MISMATCH:{clip_id}")

    constraint_rows = constraint_report(story_input, timeline)
    for row in constraint_rows:
        if not row.satisfied:
            issues.append(f"CONSTRAINT_{row.status}:{row.constraint_id}:{row.kind}:{row.detail}")
    if story_input.intent.conflicts:
        issues.append("UNRESOLVED_INTENT_CONFLICT")
    return TimelineValidation(
        status="INVALID" if issues else "VALID",
        issues=tuple(sorted(set(issues))),
        checked_clips=len(clips),
        checked_constraints=len(constraint_rows),
        checked_subtitles=len(timeline.subtitle_segments),
    )


__all__ = ["constraint_report", "evaluate_constraint", "validate_timeline"]
