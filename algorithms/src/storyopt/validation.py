"""Independent validation of a proposed StoryOpt timeline."""

from __future__ import annotations

from collections import Counter, defaultdict

from storyopt.contracts import (
    StoryOptInput,
    StoryTimeline,
    TimelineValidation,
)


def validate_timeline(
    timeline: StoryTimeline,
    story_input: StoryOptInput,
) -> TimelineValidation:
    issues: list[str] = []
    candidates = {row.candidate_id: row for row in story_input.candidates}
    events = {row.event_id: row for row in story_input.events}
    clips = timeline.clips
    if not clips:
        issues.append("EMPTY_TIMELINE")
    if clips and clips[0].output_start_us != 0:
        issues.append("FIRST_CLIP_DOES_NOT_START_AT_ZERO")
    transitions = {
        (row.from_clip_id, row.to_clip_id): row
        for row in timeline.transitions
    }
    selected_duplicate_groups: list[str] = []
    for index, clip in enumerate(clips):
        candidate = candidates.get(clip.candidate_id)
        if candidate is None:
            issues.append(f"UNKNOWN_CANDIDATE:{clip.clip_id}")
            continue
        if not candidate.authorization_ok:
            issues.append(f"CLIP_AUTHORIZATION_INVALID:{clip.clip_id}")
        if (
            clip.asset_id != candidate.asset_id
            or clip.source_sha256 != candidate.source_sha256
            or clip.shot_id != candidate.shot_id
        ):
            issues.append(f"CLIP_SOURCE_IDENTITY_MISMATCH:{clip.clip_id}")
        if (
            clip.source_start_us < candidate.source_start_us
            or clip.source_end_us > candidate.source_end_us
        ):
            issues.append(f"CLIP_SOURCE_RANGE_OUTSIDE_CANDIDATE:{clip.clip_id}")
        if clip.source_end_us <= clip.source_start_us:
            issues.append(f"CLIP_NONPOSITIVE_SOURCE_DURATION:{clip.clip_id}")
        if clip.output_end_us <= clip.output_start_us:
            issues.append(f"CLIP_NONPOSITIVE_OUTPUT_DURATION:{clip.clip_id}")
        if index:
            previous = clips[index - 1]
            transition = transitions.get(
                (previous.clip_id, clip.clip_id)
            )
            expected_start = (
                previous.output_end_us
                - (transition.overlap_us if transition is not None else 0)
            )
            if clip.output_start_us != expected_start:
                issues.append(f"CLIP_OUTPUT_GAP_OR_OVERLAP:{clip.clip_id}")
            if transition is None:
                issues.append(f"ADJACENCY_TRANSITION_MISSING:{clip.clip_id}")
            elif (
                transition.overlap_us
                > min(
                    previous.output_end_us - previous.output_start_us,
                    clip.output_end_us - clip.output_start_us,
                )
            ):
                issues.append(f"TRANSITION_EXCEEDS_CLIP:{clip.clip_id}")
        if candidate.duplicate_group_id:
            selected_duplicate_groups.append(candidate.duplicate_group_id)
    for group_id, count in Counter(selected_duplicate_groups).items():
        if count > 1:
            issues.append(f"DUPLICATE_GROUP_SELECTED_TWICE:{group_id}")

    if clips and clips[-1].output_end_us != timeline.total_duration_us:
        issues.append("TIMELINE_TOTAL_DURATION_MISMATCH")
    source_total = sum(
        row.source_end_us - row.source_start_us for row in clips
    )
    overlap_total = sum(row.overlap_us for row in timeline.transitions)
    if source_total - overlap_total != timeline.total_duration_us:
        issues.append("TIMELINE_TRANSITION_ACCOUNTING_MISMATCH")
    if {
        row.transition_id for row in timeline.transitions
    } != {
        f"transition-{index}" for index in range(1, len(clips))
    }:
        issues.append("TRANSITION_SET_DOES_NOT_MATCH_ADJACENCY")

    selected_events = {
        row.event_id for row in clips if row.event_id is not None
    }
    for event_id, event in events.items():
        if event.must_include and event_id not in selected_events:
            issues.append(f"MUST_INCLUDE_EVENT_MISSING:{event_id}")
        if event.excluded and event_id in selected_events:
            issues.append(f"EXCLUDED_EVENT_SELECTED:{event_id}")

    selected_candidates = [
        candidates[row.candidate_id]
        for row in clips
        if row.candidate_id in candidates
    ]
    for constraint in story_input.intent.hard_constraints:
        if constraint.kind == "TARGET_DURATION":
            lower, upper = story_input.intent.duration_range
            if lower is not None and not lower <= timeline.total_duration_us <= (upper or lower):
                issues.append(
                    f"TARGET_DURATION_UNSATISFIED:{timeline.total_duration_us}"
                )
        elif constraint.kind == "ASPECT_RATIO":
            if timeline.aspect_ratio != constraint.value:
                issues.append(f"ASPECT_RATIO_UNSATISFIED:{constraint.value}")
        elif constraint.kind == "EXCLUDE_TERM":
            needle = constraint.value.casefold()
            for candidate in selected_candidates:
                haystack = " ".join(
                    (candidate.event_title, *candidate.labels)
                ).casefold()
                if needle in haystack:
                    issues.append(
                        f"EXCLUDED_TERM_SELECTED:{constraint.value}:"
                        f"{candidate.candidate_id}"
                    )
        elif constraint.kind == "MUTE_ORIGINAL_AUDIO":
            if any(row.original_audio_enabled for row in clips):
                issues.append("ORIGINAL_AUDIO_NOT_MUTED")
        elif constraint.kind == "PRESERVE_ORIGINAL_AUDIO":
            if any(
                candidate.has_original_audio
                and not next(
                    row.original_audio_enabled
                    for row in clips
                    if row.candidate_id == candidate.candidate_id
                )
                for candidate in selected_candidates
            ):
                issues.append("AVAILABLE_ORIGINAL_AUDIO_DISCARDED")
        elif constraint.kind == "REQUIRE_MUSIC":
            if not any(row.kind == "MUSIC" for row in timeline.audio_tracks):
                issues.append("REQUIRED_MUSIC_MISSING")
        elif constraint.kind == "NO_MUSIC":
            if any(row.kind == "MUSIC" for row in timeline.audio_tracks):
                issues.append("MUSIC_PRESENT_WHEN_FORBIDDEN")
        elif (
            constraint.kind == "REQUIRE_SUBTITLES"
            and not timeline.subtitle_segments
        ):
            issues.append("REQUIRED_SUBTITLES_MISSING")

    clips_by_id = {row.clip_id: row for row in clips}
    for subtitle in timeline.subtitle_segments:
        subtitle_clip = clips_by_id.get(subtitle.clip_id)
        if subtitle_clip is None:
            issues.append(f"SUBTITLE_UNKNOWN_CLIP:{subtitle.clip_id}")
            continue
        if (
            subtitle.source_start_us < subtitle_clip.source_start_us
            or subtitle.source_end_us > subtitle_clip.source_end_us
        ):
            issues.append(f"SUBTITLE_SOURCE_RANGE_INVALID:{subtitle.subtitle_id}")
        if subtitle.output_end_us <= subtitle.output_start_us:
            issues.append(f"SUBTITLE_OUTPUT_RANGE_INVALID:{subtitle.subtitle_id}")

    selected_by_event: dict[str, set[str]] = defaultdict(set)
    for candidate in selected_candidates:
        if candidate.event_id:
            selected_by_event[candidate.event_id].add(candidate.viewpoint_id)
    if (
        timeline.unknown_order_event_ids
        and not set(timeline.unknown_order_event_ids) <= selected_events
    ):
        issues.append("UNKNOWN_ORDER_METADATA_INCONSISTENT")
    observed_event_order: list[str] = []
    for clip in clips:
        if (
            clip.event_id is not None
            and clip.event_id not in observed_event_order
        ):
            observed_event_order.append(clip.event_id)
    observed_position = {
        event_id: index for index, event_id in enumerate(observed_event_order)
    }
    for constraint in story_input.intent.hard_constraints:
        if constraint.kind not in {"EVENT_BEFORE", "EVENT_AFTER"}:
            continue
        try:
            left, right = constraint.value.split(">", 1)
        except ValueError:
            issues.append(
                f"EVENT_ORDER_VALUE_INVALID:{constraint.constraint_id}"
            )
            continue
        if left not in observed_position or right not in observed_position:
            continue
        expected_before = constraint.kind == "EVENT_BEFORE"
        actual_before = (
            observed_position[left] < observed_position[right]
        )
        if actual_before != expected_before:
            issues.append(
                f"EVENT_ORDER_UNSATISFIED:{constraint.constraint_id}"
            )

    if story_input.intent.conflicts:
        issues.append("UNRESOLVED_INTENT_CONFLICT")
    return TimelineValidation(
        status="INVALID" if issues else "VALID",
        issues=tuple(sorted(set(issues))),
        checked_clips=len(clips),
        checked_constraints=len(story_input.intent.hard_constraints),
        checked_subtitles=len(timeline.subtitle_segments),
    )


__all__ = ["validate_timeline"]
