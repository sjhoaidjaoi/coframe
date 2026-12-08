"""Autonomous constrained multi-view semantic event graph construction."""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from itertools import combinations, pairwise
from typing import Literal

from eventgraph.contracts import (
    AssessmentStatus,
    ConstraintConflict,
    DuplicateGroup,
    EventAssociation,
    EventCandidate,
    EventCandidateV2,
    EventEdge,
    EventGraphConfig,
    EventGraphMetrics,
    EventGraphResultV2,
    EventImportance,
    EventNode,
    EventRecord,
    EventShot,
    EventSignal,
    EventUserConstraint,
    EvidenceItem,
)

ALGORITHM_VERSION = "coframe.eventgraph/v0.1.1"


def _digest(value: object, domain: str) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(domain.encode("ascii") + b":" + encoded).hexdigest()


def _candidate_id(shot_id: str, start_us: int, end_us: int) -> str:
    return _digest(
        [shot_id, start_us, end_us],
        "coframe.eventgraph.candidate/v1",
    )


def _evidence(
    *,
    kind: str,
    score: float,
    weight: float,
    source_ref: str,
    reason: str,
) -> EvidenceItem:
    evidence_id = _digest(
        [kind, round(score, 6), round(weight, 6), source_ref, reason],
        "coframe.eventgraph.evidence/v1",
    )
    return EvidenceItem(
        evidence_id=evidence_id,
        kind=kind,  # type: ignore[arg-type]
        score_raw=max(0.0, min(1.0, score)),
        weight=max(0.0, min(1.0, weight)),
        source_ref=source_ref,
        reason=reason,
    )


def _cosine(left: Sequence[float], right: Sequence[float]) -> float | None:
    if not left or not right or len(left) != len(right):
        return None
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm <= 1e-12 or right_norm <= 1e-12:
        return None
    value = sum(a * b for a, b in zip(left, right, strict=True)) / (
        left_norm * right_norm
    )
    if not math.isfinite(value):
        return None
    return max(0.0, min(1.0, value))


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float | None:
    left_set, right_set = set(left), set(right)
    if not left_set or not right_set:
        return None
    return len(left_set & right_set) / len(left_set | right_set)


def _change_score(signal: EventSignal) -> float:
    return (
        0.45 * signal.visual_change
        + 0.20 * signal.audio_change
        + 0.25 * signal.semantic_change
        + 0.10 * signal.motion
    )


def _overlap_us(start_us: int, end_us: int, other_start_us: int, other_end_us: int) -> int:
    return max(0, min(end_us, other_end_us) - max(start_us, other_start_us))


def _local_evidence(
    shot: EventShot,
    start_us: int,
    end_us: int,
) -> tuple[
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    tuple[str, ...],
    float | None,
    tuple[str, ...],
    tuple[str, ...],
]:
    audio: set[str] = set()
    speech: set[str] = set()
    scenes: set[str] = set()
    activities: set[str] = set()
    keyframes: set[str] = set()
    risks: set[str] = set()
    refs: set[str] = set()
    producers: set[str] = set()
    quality_rows: list[float] = []
    for window in shot.evidence_windows:
        if _overlap_us(start_us, end_us, window.start_us, window.end_us) <= 0:
            continue
        audio.update(window.audio_tokens)
        speech.update(window.speech_tokens)
        scenes.update(window.scene_labels)
        activities.update(window.activity_labels)
        keyframes.update(window.keyframe_ids)
        risks.update(window.quality_risks)
        refs.add(window.source_ref)
        if window.producer_identity:
            producers.add(window.producer_identity)
        if window.quality_score is not None:
            quality_rows.append(window.quality_score)
    for signal in shot.signals:
        if not start_us <= signal.time_us < end_us:
            continue
        scenes.update(signal.scene_labels)
        activities.update(signal.activity_labels)
        risks.update(signal.quality_risks)
        if signal.keyframe_id:
            keyframes.add(signal.keyframe_id)
        if signal.visual_model_id:
            producers.add(signal.visual_model_id)
        if signal.quality_score is not None:
            quality_rows.append(signal.quality_score)
    quality = sum(quality_rows) / len(quality_rows) if quality_rows else None
    return (
        tuple(sorted(audio))[:128],
        tuple(sorted(speech))[:128],
        tuple(sorted(scenes)),
        tuple(sorted(activities)),
        tuple(sorted(keyframes)),
        quality,
        tuple(sorted(risks)),
        tuple(sorted(refs | producers)),
    )


def extract_event_candidates(
    shot: EventShot,
    config: EventGraphConfig,
) -> list[EventCandidate]:
    """Split a shot at bounded lightweight-change boundaries."""

    boundaries = {shot.start_us, shot.end_us}
    last_selected = shot.start_us
    for signal in shot.signals:
        if not shot.start_us < signal.time_us < shot.end_us:
            continue
        if (
            _change_score(signal) >= config.change_threshold
            and signal.time_us - last_selected >= config.minimum_segment_us
            and shot.end_us - signal.time_us >= config.minimum_segment_us
        ):
            boundaries.add(signal.time_us)
            last_selected = signal.time_us
    ordered = sorted(boundaries)
    shot_span = shot.end_us - shot.start_us
    mapped_span = (
        shot.mapped_end_us - shot.mapped_start_us
        if shot.mapped_start_us is not None and shot.mapped_end_us is not None
        else None
    )
    candidates: list[EventCandidate] = []
    for start_us, end_us in pairwise(ordered):
        center = (start_us + end_us) // 2
        embedding = shot.visual_embedding
        nearby = sorted(
            (
                (abs(signal.time_us - center), signal.visual_embedding)
                for signal in shot.signals
                if signal.visual_embedding
            ),
            key=lambda item: item[0],
        )
        if nearby:
            embedding = nearby[0][1]
        (
            audio_tokens,
            speech_tokens,
            scene_labels,
            activity_labels,
            keyframe_ids,
            local_quality,
            quality_risks,
            _local_refs,
        ) = _local_evidence(shot, start_us, end_us)
        frame_indexes = tuple(
            sorted(
                {
                    signal.frame_index
                    for signal in shot.signals
                    if start_us <= signal.time_us < end_us
                    and signal.frame_index is not None
                }
            )
        )
        mapped_start: int | None = None
        mapped_end: int | None = None
        if shot.mapped_start_us is not None and mapped_span is not None:
            mapped_start = shot.mapped_start_us + round(
                (start_us - shot.start_us) * mapped_span / shot_span
            )
            mapped_end = shot.mapped_start_us + round(
                (end_us - shot.start_us) * mapped_span / shot_span
            )
            if mapped_end <= mapped_start:
                mapped_end = mapped_start + 1
        reasons: list[str] = []
        if not shot.keyframe_ids:
            reasons.append("NO_KEYFRAME_CONTENT_INFORMATION_LIMITED")
        if len(ordered) > 2:
            reasons.append("MULTI_EVENT_SHOT_SEGMENTED")
        if shot.alignment_status == "UNKNOWN":
            reasons.append("TIME_ALIGNMENT_UNKNOWN")
        if shot.alignment_status == "OFFSET_ONLY":
            reasons.append("TIME_OFFSET_ONLY_NOT_EXACT")
        if (
            shot.alignment_support_start_us is not None
            and shot.alignment_support_end_us is not None
            and (
                start_us < shot.alignment_support_start_us
                or end_us > shot.alignment_support_end_us
            )
        ):
            reasons.append("ALIGNMENT_OUTSIDE_VALID_SOURCE_SUPPORT")
        candidates.append(
            EventCandidate(
                candidate_id=_candidate_id(shot.shot_id, start_us, end_us),
                shot_id=shot.shot_id,
                asset_id=shot.asset_id,
                viewpoint_id=shot.viewpoint_id,
                source_sha256=shot.source_sha256,
                start_us=start_us,
                end_us=end_us,
                mapped_start_us=mapped_start,
                mapped_end_us=mapped_end,
                alignment_component_id=shot.alignment_component_id,
                alignment_status=shot.alignment_status,
                quality_score=(
                    local_quality
                    if local_quality is not None
                    else shot.quality_score
                ),
                quality_risks=quality_risks or shot.quality_risks,
                visual_embedding=embedding,
                visual_hash=shot.visual_hash,
                scene_labels=(
                    scene_labels
                    if shot.evidence_windows
                    else shot.scene_labels
                ),
                activity_labels=(
                    activity_labels
                    if shot.evidence_windows
                    else shot.activity_labels
                ),
                audio_tokens=(
                    audio_tokens
                    if shot.evidence_windows
                    else shot.audio_tokens
                ),
                speech_tokens=(
                    speech_tokens
                    if shot.evidence_windows
                    else shot.speech_tokens
                ),
                authorized_subject_tags=shot.authorized_subject_tags,
                keyframe_ids=keyframe_ids,
                frame_indexes=frame_indexes,
                derived_from_asset_id=shot.derived_from_asset_id,
                derivation_kind=shot.derivation_kind,
                derived_time_offset_us=shot.derived_time_offset_us,
                reasons=tuple(reasons),
            )
        )
    return candidates


def _temporal_evidence(
    left: EventCandidate,
    right: EventCandidate,
    config: EventGraphConfig,
) -> tuple[float | None, str, str]:
    if (
        (
            left.source_sha256 == right.source_sha256
            and left.end_us <= right.start_us
        )
        or (
            left.source_sha256 == right.source_sha256
            and right.end_us <= left.start_us
        )
    ):
        gap = max(
            left.start_us - right.end_us,
            right.start_us - left.end_us,
        )
        if gap > config.maximum_event_phase_gap_us:
            return (
                0.0,
                "TIME_PHASE_OUTSIDE_CONTEXT",
                "Disjoint intervals in one source file are not one event",
            )
    if (
        left.mapped_start_us is None
        or left.mapped_end_us is None
        or right.mapped_start_us is None
        or right.mapped_end_us is None
    ):
        return None, "TIME_UNAVAILABLE", "Both candidates lack mapped local time"
    if (
        left.alignment_component_id is None
        or right.alignment_component_id is None
        or left.alignment_component_id != right.alignment_component_id
    ):
        return (
            None,
            "CROSS_TIME_COMPONENT_COMPARISON_BLOCKED",
            "Local times belong to different or unknown alignment components",
        )
    overlap = min(left.mapped_end_us, right.mapped_end_us) - max(
        left.mapped_start_us, right.mapped_start_us
    )
    if overlap > 0:
        shortest = min(
            left.mapped_end_us - left.mapped_start_us,
            right.mapped_end_us - right.mapped_start_us,
        )
        score = 0.78 + 0.22 * min(1.0, overlap / max(shortest, 1))
        return min(1.0, score), "TIME_OVERLAP", "Mapped intervals overlap"
    gap = max(
        left.mapped_start_us - right.mapped_end_us,
        right.mapped_start_us - left.mapped_end_us,
    )
    if gap <= config.maximum_event_phase_gap_us:
        return (
            max(0.0, 1.0 - gap / config.maximum_event_phase_gap_us),
            "TIME_PHASE_CONTEXT",
            "Mapped phases are separated within the configured event context",
        )
    return (
        0.0,
        "TIME_PHASE_OUTSIDE_CONTEXT",
        "Mapped phases exceed the event context; this is not a negative event claim",
    )


def _hard_constraint_status(
    left_shot: str,
    right_shot: str,
    constraints: Sequence[EventUserConstraint],
) -> tuple[AssessmentStatus | None, tuple[EvidenceItem, ...], tuple[str, ...]]:
    rows = [
        constraint
        for constraint in constraints
        if {constraint.source_shot_id, constraint.target_shot_id}
        == {left_shot, right_shot}
        and constraint.relation in {"SAME_EVENT", "DIFFERENT_EVENT"}
    ]
    if not rows:
        return None, (), ()
    evidence = tuple(
        _evidence(
            kind="USER_CONSTRAINT",
            score=1.0,
            weight=1.0,
            source_ref=row.source_ref,
            reason=f"USER_DECLARED_{row.relation}",
        )
        for row in rows
    )
    same = {row.relation for row in rows}
    if same == {"SAME_EVENT", "DIFFERENT_EVENT"}:
        return "UNKNOWN", evidence, ("USER_CONSTRAINT_CONTRADICTION",)
    status: AssessmentStatus = (
        "SAME_EVENT" if same == {"SAME_EVENT"} else "DIFFERENT_EVENT"
    )
    return status, evidence, (f"USER_DECLARED_{status}",)


def _quality_reliability(candidate: EventCandidate) -> float:
    quality = candidate.quality_score if candidate.quality_score is not None else 0.5
    return max(0.05, min(1.0, quality * (0.88 ** len(candidate.quality_risks))))


def _duration_similarity(left: EventCandidate, right: EventCandidate) -> float:
    left_duration = left.end_us - left.start_us
    right_duration = right.end_us - right.start_us
    return min(left_duration, right_duration) / max(1, left_duration, right_duration)


def _duplicate_kind(
    left: EventCandidate,
    right: EventCandidate,
    config: EventGraphConfig,
) -> str | None:
    """Return only locally supported duplicate evidence.

    File identity alone is insufficient because one source file can contain
    unrelated events at different times. Explicit derivative metadata is
    required to call different files a transcode/crop.
    """

    overlap = _overlap_us(
        left.start_us,
        left.end_us,
        right.start_us,
        right.end_us,
    )
    if left.source_sha256 == right.source_sha256:
        if left.start_us == right.start_us and left.end_us == right.end_us:
            return "EXACT_FILE"
        if overlap <= 0:
            return None
        shortest = min(left.end_us - left.start_us, right.end_us - right.start_us)
        if overlap / max(1, shortest) >= 0.80:
            return "SAME_SOURCE_OVERLAP"
        return None

    explicit_derivative = (
        left.derived_from_asset_id == right.asset_id
        or right.derived_from_asset_id == left.asset_id
        or (
            left.derivation_kind is not None
            and right.derivation_kind is not None
            and left.derivation_kind == right.derivation_kind
        )
    )
    visual = _cosine(left.visual_embedding, right.visual_embedding)
    duration_similarity = _duration_similarity(left, right)
    hash_match = (
        left.visual_hash is not None
        and left.visual_hash == right.visual_hash
        and duration_similarity >= 0.90
    )
    visual_near = (
        visual is not None
        and visual >= config.duplicate_visual_threshold
        and duration_similarity >= 0.90
    )
    if explicit_derivative and (hash_match or visual_near):
        return "TRANSCODE_OR_CROP"
    if hash_match or visual_near:
        return "VISUAL_NEAR_DUPLICATE"
    return None


def assess_candidates(
    left: EventCandidate,
    right: EventCandidate,
    config: EventGraphConfig,
    constraints: Sequence[EventUserConstraint],
) -> EventAssociation:
    hard_status, hard_evidence, hard_reasons = _hard_constraint_status(
        left.shot_id, right.shot_id, constraints
    )
    evidence: list[EvidenceItem] = list(hard_evidence)
    reasons: list[str] = list(hard_reasons)
    component_scores: dict[str, float] = {}
    component_weights: dict[str, float] = {}
    quality = math.sqrt(_quality_reliability(left) * _quality_reliability(right))
    if (
        hard_status is None
        and left.shot_id == right.shot_id
        and "MULTI_EVENT_SHOT_SEGMENTED" in left.reasons
        and "MULTI_EVENT_SHOT_SEGMENTED" in right.reasons
    ):
        segmentation = _evidence(
            kind="SEGMENTATION",
            score=1.0,
            weight=0.9,
            source_ref=f"{left.candidate_id}:{right.candidate_id}:boundary",
            reason="SHOT_INTERNAL_EVENT_BOUNDARY",
        )
        return EventAssociation(
            source_candidate_id=left.candidate_id,
            target_candidate_id=right.candidate_id,
            status="DIFFERENT_EVENT",
            score_raw=1.0,
            evidence=(segmentation,),
            support_groups=1,
            reasons=("SHOT_INTERNAL_EVENT_BOUNDARY",),
        )

    temporal, temporal_reason, temporal_text = _temporal_evidence(left, right, config)
    if temporal is not None:
        component_scores["TIME_ALIGNMENT"] = temporal
        component_weights["TIME_ALIGNMENT"] = 0.18
        evidence.append(
            _evidence(
                kind="TIME_ALIGNMENT",
                score=temporal,
                weight=0.18,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:time",
                reason=temporal_text,
            )
        )
    reasons.append(temporal_reason)

    visual = _cosine(left.visual_embedding, right.visual_embedding)
    if visual is not None:
        component_scores["VISUAL"] = visual
        component_weights["VISUAL"] = 0.28 * quality
        evidence.append(
            _evidence(
                kind="VISUAL",
                score=visual,
                weight=component_weights["VISUAL"],
                source_ref=f"{left.candidate_id}:{right.candidate_id}:visual",
                reason="LOCAL_VISUAL_EMBEDDING_SIMILARITY",
            )
        )

    audio = _jaccard(left.audio_tokens, right.audio_tokens)
    if audio is not None:
        component_scores["AUDIO"] = audio
        component_weights["AUDIO"] = 0.14
        evidence.append(
            _evidence(
                kind="AUDIO",
                score=audio,
                weight=0.14,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:audio",
                reason="SHARED_AUDIO_FINGERPRINT_TOKENS",
            )
        )

    speech = _jaccard(left.speech_tokens, right.speech_tokens)
    if speech is not None:
        component_scores["SPEECH"] = speech
        component_weights["SPEECH"] = 0.16
        evidence.append(
            _evidence(
                kind="SPEECH",
                score=speech,
                weight=0.16,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:speech",
                reason="AUTHORIZED_SPEECH_TOKEN_OVERLAP",
            )
        )

    scene = _jaccard(left.scene_labels, right.scene_labels)
    if scene is not None:
        component_scores["SCENE"] = scene
        component_weights["SCENE"] = 0.08
        evidence.append(
            _evidence(
                kind="SCENE",
                score=scene,
                weight=0.08,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:scene",
                reason="SCENE_LABEL_OVERLAP_ONLY",
            )
        )

    activity = _jaccard(left.activity_labels, right.activity_labels)
    if activity is not None:
        component_scores["ACTIVITY"] = activity
        component_weights["ACTIVITY"] = 0.10
        evidence.append(
            _evidence(
                kind="ACTIVITY",
                score=activity,
                weight=0.10,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:activity",
                reason="ACTIVITY_LABEL_OVERLAP",
            )
        )

    subjects = _jaccard(
        left.authorized_subject_tags, right.authorized_subject_tags
    )
    if subjects is not None:
        component_scores["SUBJECT"] = subjects
        component_weights["SUBJECT"] = 0.05
        evidence.append(
            _evidence(
                kind="SUBJECT",
                score=subjects,
                weight=0.05,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:subject",
                reason="AUTHORIZED_SUBJECT_TAG_OVERLAP",
            )
        )

    activity_conflict = (
        bool(left.activity_labels)
        and bool(right.activity_labels)
        and activity is not None
        and activity < 0.20
    )
    subject_conflict = (
        bool(left.authorized_subject_tags)
        and bool(right.authorized_subject_tags)
        and subjects is not None
        and subjects < 0.20
    )
    if activity_conflict:
        reasons.append("ACTIVITY_LABEL_CONFLICT")
    if subject_conflict:
        reasons.append("AUTHORIZED_SUBJECT_TAG_CONFLICT")

    duplicate_kind = _duplicate_kind(left, right, config)
    source_duplicate = duplicate_kind in {
        "EXACT_FILE",
        "SAME_SOURCE_OVERLAP",
        "TRANSCODE_OR_CROP",
    }
    if source_duplicate:
        evidence.append(
            _evidence(
                kind="SOURCE_IDENTITY",
                score=1.0,
                weight=0.20,
                source_ref=f"{left.asset_id}:{right.asset_id}:source",
                reason=duplicate_kind or "SAME_SOURCE_DUPLICATE_OR_DERIVATION",
            )
        )
    elif duplicate_kind == "VISUAL_NEAR_DUPLICATE":
        evidence.append(
            _evidence(
                kind="VISUAL",
                score=float(visual or config.duplicate_visual_threshold),
                weight=0.20,
                source_ref=f"{left.candidate_id}:{right.candidate_id}:near-duplicate",
                reason="LOCAL_VISUAL_NEAR_DUPLICATE_NOT_SAME_SOURCE",
            )
        )

    total_weight = sum(component_weights.values())
    if total_weight > 0:
        score = sum(
            component_scores[key] * component_weights[key]
            for key in component_scores
        ) / total_weight
    else:
        score = 0.0
    score = max(0.0, min(1.0, score * (0.80 + 0.20 * quality)))

    image_support = max(component_scores.get("VISUAL", 0), component_scores.get("SCENE", 0))
    audio_support = max(component_scores.get("AUDIO", 0), component_scores.get("SPEECH", 0))
    context_support = max(
        component_scores.get("ACTIVITY", 0),
        component_scores.get("SUBJECT", 0),
    )
    support_groups = sum(
        value >= config.strong_content_threshold
        for value in (image_support, audio_support, context_support)
    )
    if temporal is not None and temporal >= config.strong_content_threshold:
        support_groups += 1

    if hard_status is not None:
        status = hard_status
    elif source_duplicate and (visual is None or visual >= config.possible_event_threshold):
        status = "SAME_EVENT"
        reasons.append("SAME_SOURCE_DUPLICATE_DOES_NOT_ADD_INDEPENDENT_VIEW")
    elif (
        score >= config.same_event_threshold
        and not activity_conflict
        and not subject_conflict
        and temporal_reason != "TIME_PHASE_OUTSIDE_CONTEXT"
        and sum(
            value >= config.strong_content_threshold
            for value in (image_support, audio_support, context_support)
        )
        >= 2
    ):
        status = "SAME_EVENT"
    elif score >= config.possible_event_threshold and support_groups >= 1:
        status = "POSSIBLY_SAME_EVENT"
        reasons.append("MULTIMODAL_SUPPORT_BELOW_STRICT_SAME_EVENT_GATE")
    else:
        status = "UNKNOWN"
        reasons.append("INSUFFICIENT_INDEPENDENT_CONTENT_EVIDENCE")
    if temporal_reason == "CROSS_TIME_COMPONENT_COMPARISON_BLOCKED":
        reasons.append("SYNCHRONOUS_TIME_CLAIM_BLOCKED_ACROSS_COMPONENTS")

    return EventAssociation(
        source_candidate_id=left.candidate_id,
        target_candidate_id=right.candidate_id,
        status=status,
        score_raw=score,
        evidence=tuple(
            sorted(evidence, key=lambda row: (row.kind, row.evidence_id))
        ),
        support_groups=support_groups,
        reasons=tuple(sorted(set(reasons))),
    )


class _DisjointSet:
    def __init__(self, values: Iterable[str]) -> None:
        items = list(values)
        self.parent = {value: value for value in items}
        self.members: dict[str, set[str]] = {value: {value} for value in items}

    def find(self, value: str) -> str:
        root = value
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[value] != value:
            parent = self.parent[value]
            self.parent[value] = root
            value = parent
        return root

    def union(self, left: str, right: str) -> str:
        left_root, right_root = self.find(left), self.find(right)
        if left_root == right_root:
            return left_root
        root = min(left_root, right_root)
        child = max(left_root, right_root)
        self.parent[child] = root
        self.members[root] = self.members[root] | self.members[child]
        self.members[child] = set(self.members[root])
        return root


def _candidate_time_compatible(
    members: Iterable[EventCandidate],
    config: EventGraphConfig,
) -> bool:
    exact = [
        row
        for row in members
        if row.mapped_start_us is not None
        and row.mapped_end_us is not None
        and row.alignment_component_id is not None
    ]
    by_component: dict[str, list[EventCandidate]] = defaultdict(list)
    for row in exact:
        assert row.alignment_component_id is not None
        by_component[row.alignment_component_id].append(row)
    for rows in by_component.values():
        start = min(row.mapped_start_us or 0 for row in rows)
        end = max(row.mapped_end_us or 0 for row in rows)
        if end - start > config.maximum_event_phase_gap_us:
            return False
    return True


def _constraint_conflicts(
    candidates: Sequence[EventCandidate],
    constraints: Sequence[EventUserConstraint],
    associations: dict[tuple[str, str], EventAssociation],
) -> tuple[list[ConstraintConflict], dict[str, set[str]]]:
    by_shot: dict[str, list[str]] = defaultdict(list)
    for candidate in candidates:
        by_shot[candidate.shot_id].append(candidate.candidate_id)
    conflicts: list[ConstraintConflict] = []
    cannot: dict[str, set[str]] = defaultdict(set)
    must: list[EventUserConstraint] = []
    for constraint in constraints:
        if constraint.source_shot_id not in by_shot or constraint.target_shot_id not in by_shot:
            conflicts.append(
                ConstraintConflict(
                    conflict_id=_digest(
                        [constraint.model_dump(mode="json")],
                        "coframe.eventgraph.constraint-conflict/v1",
                    ),
                    shot_ids=(
                        constraint.source_shot_id,
                        constraint.target_shot_id,
                    ),
                    reason="CONSTRAINT_REFERENCES_UNKNOWN_SHOT",
                    constraint_refs=(constraint.source_ref,),
                )
            )
            continue
        if constraint.relation == "SAME_EVENT":
            must.append(constraint)
        elif constraint.relation == "DIFFERENT_EVENT":
            for left in by_shot[constraint.source_shot_id]:
                for right in by_shot[constraint.target_shot_id]:
                    cannot[left].add(right)
                    cannot[right].add(left)
    dsu = _DisjointSet(
        candidate.candidate_id for candidate in candidates
    )
    conflict_refs: dict[frozenset[str], set[str]] = defaultdict(set)
    for constraint in must:
        for left in by_shot[constraint.source_shot_id]:
            for right in by_shot[constraint.target_shot_id]:
                dsu.union(left, right)
                conflict_refs[frozenset((left, right))].add(constraint.source_ref)
    groups: dict[str, set[str]] = defaultdict(set)
    for candidate in candidates:
        groups[dsu.find(candidate.candidate_id)].add(candidate.candidate_id)
    for members in groups.values():
        for left, right in combinations(sorted(members), 2):
            if right in cannot[left]:
                refs = sorted(conflict_refs.get(frozenset((left, right)), set()))
                conflicts.append(
                    ConstraintConflict(
                        conflict_id=_digest(
                            [left, right],
                            "coframe.eventgraph.constraint-conflict/v1",
                        ),
                        shot_ids=tuple(
                            sorted(
                                {
                                    next(
                                        row.shot_id
                                        for row in candidates
                                        if row.candidate_id == item
                                    )
                                    for item in (left, right)
                                }
                            )
                        ),
                        reason="MUST_LINK_CONTRADICTS_CANNOT_LINK",
                        constraint_refs=tuple(refs),
                    )
                )
    directed: dict[str, set[str]] = defaultdict(set)
    directed_refs: dict[tuple[str, str], set[str]] = defaultdict(set)
    for constraint in constraints:
        if constraint.relation == "BEFORE":
            left, right = constraint.source_shot_id, constraint.target_shot_id
        elif constraint.relation == "AFTER":
            left, right = constraint.target_shot_id, constraint.source_shot_id
        else:
            continue
        directed[left].add(right)
        directed_refs[(left, right)].add(constraint.source_ref)
    visiting: set[str] = set()
    visited: set[str] = set()
    cycle_nodes: set[str] = set()

    def order_visit(node: str) -> None:
        if node in visiting:
            cycle_nodes.add(node)
            return
        if node in visited:
            return
        visiting.add(node)
        for target in sorted(directed[node]):
            order_visit(target)
            if target in visiting or target in cycle_nodes:
                cycle_nodes.update((node, target))
        visiting.remove(node)
        visited.add(node)

    for shot_id in sorted(directed):
        order_visit(shot_id)
    if cycle_nodes:
        refs = sorted(
            ref
            for (left, right), rows in directed_refs.items()
            if left in cycle_nodes or right in cycle_nodes
            for ref in rows
        )
        conflicts.append(
            ConstraintConflict(
                conflict_id=_digest(
                    sorted(cycle_nodes),
                    "coframe.eventgraph.order-conflict/v1",
                ),
                shot_ids=tuple(sorted(cycle_nodes)),
                reason="ORDER_CONSTRAINT_CYCLE",
                constraint_refs=tuple(refs),
            )
        )
    return conflicts, cannot


def _pair_key(left: str, right: str) -> tuple[str, str]:
    return tuple(sorted((left, right)))  # type: ignore[return-value]


def _cluster_associations(
    candidates: Sequence[EventCandidate],
    associations: dict[tuple[str, str], EventAssociation],
    cannot: dict[str, set[str]],
    constraints: Sequence[EventUserConstraint],
    config: EventGraphConfig,
) -> list[list[str]]:
    by_shot: dict[str, list[str]] = defaultdict(list)
    by_id = {row.candidate_id: row for row in candidates}
    for candidate in candidates:
        by_shot[candidate.shot_id].append(candidate.candidate_id)
    ambiguous_links: set[tuple[str, str]] = set()
    for candidate in candidates:
        neighbors = [
            (key, row)
            for key, row in associations.items()
            if row.status == "SAME_EVENT" and candidate.candidate_id in key
        ]
        for (left_key, left_row), (right_key, right_row) in combinations(
            neighbors, 2
        ):
            left_other = (
                left_key[1]
                if left_key[0] == candidate.candidate_id
                else left_key[0]
            )
            right_other = (
                right_key[1]
                if right_key[0] == candidate.candidate_id
                else right_key[0]
            )
            cross = associations.get(_pair_key(left_other, right_other))
            incompatible = right_other in cannot[left_other] or (
                cross is not None and cross.status == "DIFFERENT_EVENT"
            )
            if (
                incompatible
                and abs(left_row.score_raw - right_row.score_raw)
                <= config.merge_ambiguity_margin
            ):
                ambiguous_links.update((left_key, right_key))
    dsu = _DisjointSet(row.candidate_id for row in candidates)
    for constraint in constraints:
        if constraint.relation != "SAME_EVENT":
            continue
        for left in by_shot[constraint.source_shot_id]:
            for right in by_shot[constraint.target_shot_id]:
                dsu.union(left, right)

    def roots() -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = defaultdict(list)
        for candidate in candidates:
            grouped[dsu.find(candidate.candidate_id)].append(candidate.candidate_id)
        return grouped

    while True:
        groups = roots()
        best: (
            tuple[
                float,
                float,
                tuple[str, str],
                str,
                str,
            ]
            | None
        ) = None
        group_items = sorted(groups.items())
        for (left_root, left_members), (right_root, right_members) in combinations(
            group_items, 2
        ):
            if any(
                right in cannot[left]
                for left in left_members
                for right in right_members
            ):
                continue
            links = [
                associations[key]
                for left in left_members
                for right in right_members
                if (key := _pair_key(left, right)) in associations
                and key not in ambiguous_links
            ]
            if any(row.status == "DIFFERENT_EVENT" for row in links):
                continue
            same_links = [row for row in links if row.status == "SAME_EVENT"]
            if not same_links:
                continue
            cross_size = len(left_members) * len(right_members)
            density = len(same_links) / max(1, cross_size)
            if density < config.merge_density_minimum:
                continue
            weakest = min(row.score_raw for row in same_links)
            if weakest < config.cluster_pair_floor:
                continue
            merged_members = [
                by_id[item] for item in [*left_members, *right_members]
            ]
            if not _candidate_time_compatible(merged_members, config):
                continue
            average_link = sum(row.score_raw for row in same_links) / len(same_links)
            score = density * (0.55 * weakest + 0.45 * average_link)
            candidate_merge = (
                score,
                min(weakest, density),
                (left_root, right_root),
                min(left_members),
                min(right_members),
            )
            if best is None or candidate_merge > best:
                best = candidate_merge
        if best is None:
            break
        dsu.union(best[3], best[4])
    return [
        sorted(members)
        for _root, members in sorted(roots().items())
    ]


def _event_time(
    members: Sequence[EventCandidate],
) -> tuple[
    int | None,
    int | None,
    str,
    tuple[str, ...],
]:
    mapped = [
        row
        for row in members
        if row.mapped_start_us is not None and row.mapped_end_us is not None
    ]
    if len(mapped) != len(members):
        return None, None, "UNKNOWN", ("PARTIAL_CANDIDATES_LACK_MAPPED_TIME",)
    components = {row.alignment_component_id for row in members}
    if len(components) != 1 or None in components:
        return None, None, "UNKNOWN", ("CROSS_COMPONENT_TIME_NOT_COMPARABLE",)
    exact = all(row.alignment_status == "EXACT_SYNC" for row in members)
    status = "EXACT" if exact else "APPROXIMATE"
    return (
        min(row.mapped_start_us or 0 for row in members),
        max(row.mapped_end_us or 0 for row in members),
        status,
        (),
    )


def _event_importance(
    members: Sequence[EventCandidate],
    associations: dict[tuple[str, str], EventAssociation],
    duplicate_candidate_ids: set[str],
    config: EventGraphConfig,
) -> EventImportance:
    viewpoints = {row.source_sha256 for row in members}
    viewpoint_coverage = min(1.0, len(viewpoints) / max(1, len(members)))
    duration = sum(row.end_us - row.start_us for row in members)
    total_span = max(row.end_us for row in members) - min(
        row.start_us for row in members
    )
    time_coverage = min(1.0, duration / max(1, total_span))
    quality = sum(
        row.quality_score if row.quality_score is not None else 0.45
        for row in members
    ) / len(members)
    label_count = max(
        len(set(row.activity_labels) | set(row.scene_labels))
        for row in members
    )
    information = min(1.0, label_count / 8 + min(1.0, len(members) / 6) * 0.25)
    audio_value = sum(bool(row.audio_tokens or row.speech_tokens) for row in members) / len(
        members
    )
    duplicate_count = sum(row.candidate_id in duplicate_candidate_ids for row in members)
    novelty = 1.0 - duplicate_count / len(members)
    linked = [
        associations[key]
        for left, right in combinations((row.candidate_id for row in members), 2)
        if (key := _pair_key(left, right)) in associations
    ]
    reliability = (
        sum(row.score_raw for row in linked) / len(linked)
        if linked
        else max(
            row.quality_score if row.quality_score is not None else 0.45
            for row in members
        )
    )
    creative = (
        config.importance_semantic_weight * information
        + config.importance_coverage_weight * viewpoint_coverage
        + config.importance_quality_weight * quality
        + config.importance_audio_weight * audio_value
        + config.importance_novelty_weight * novelty
        + config.importance_reliability_weight * reliability
    )
    return EventImportance(
        information=information,
        viewpoint_coverage=viewpoint_coverage,
        time_coverage=time_coverage,
        technical_quality=quality,
        audio_value=audio_value,
        novelty=novelty,
        evidence_reliability=reliability,
        creative_score=creative,
    )


def _duplicate_groups(
    candidates: Sequence[EventCandidate],
    associations: dict[tuple[str, str], EventAssociation],
    config: EventGraphConfig,
) -> tuple[DuplicateGroup, ...]:
    dsu = _DisjointSet(row.candidate_id for row in candidates)
    by_id = {row.candidate_id: row for row in candidates}
    kinds: dict[frozenset[str], str] = {}
    for left, right in combinations(sorted(by_id), 2):
        a, b = by_id[left], by_id[right]
        kind = _duplicate_kind(a, b, config)
        if kind is None:
            continue
        kinds[frozenset((left, right))] = kind
        left_members = dsu.members[dsu.find(left)]
        right_members = dsu.members[dsu.find(right)]
        if left_members != right_members and not all(
            _duplicate_kind(by_id[x], by_id[y], config) is not None
            for x in left_members
            for y in right_members
        ):
            # Complete-link clustering prevents an A~B, B~C chain from
            # presenting a transitive single-link duplicate group.
            continue
        dsu.union(left, right)
    groups: dict[str, list[str]] = defaultdict(list)
    for candidate_id in sorted(by_id):
        groups[dsu.find(candidate_id)].append(candidate_id)
    result: list[DuplicateGroup] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        member_set = set(members)
        group_kinds = [
            kind
            for pair, kind in kinds.items()
            if pair <= member_set
        ]
        priority = [
            "EXACT_FILE",
            "SAME_SOURCE_OVERLAP",
            "TRANSCODE_OR_CROP",
            "VISUAL_NEAR_DUPLICATE",
        ]
        kind = next(item for item in priority if item in group_kinds)
        evidence = tuple(
            sorted(
                {
                    evidence.evidence_id: evidence
                    for left, right in combinations(sorted(members), 2)
                    for evidence in associations.get(_pair_key(left, right), EventAssociation(
                        source_candidate_id=left,
                        target_candidate_id=right,
                        status="UNKNOWN",
                        score_raw=0,
                        support_groups=0,
                    )).evidence
                    if evidence.kind in {"VISUAL", "SOURCE_IDENTITY"}
                }.values(),
                key=lambda row: row.evidence_id,
            )
        )
        shot_ids = tuple(sorted({by_id[item].shot_id for item in members}))
        result.append(
            DuplicateGroup(
                group_id=_digest(sorted(members), "coframe.eventgraph.duplicate/v1"),
                candidate_ids=tuple(sorted(members)),
                shot_ids=shot_ids,
                duplicate_kind=kind,  # type: ignore[arg-type]
                evidence=evidence,
                independent_view_count=max(
                    1,
                    len({by_id[item].source_sha256 for item in members}),
                ),
            )
        )
    covered_pairs = {
        frozenset(pair)
        for group in result
        for pair in combinations(group.candidate_ids, 2)
    }
    for pair, kind in sorted(kinds.items(), key=lambda item: sorted(item[0])):
        if pair in covered_pairs:
            continue
        pair_members = tuple(sorted(pair))
        by_member = [by_id[item] for item in pair_members]
        evidence = tuple(
            sorted(
                {
                    evidence.evidence_id: evidence
                    for evidence in associations.get(
                        _pair_key(*pair_members),
                        EventAssociation(
                            source_candidate_id=pair_members[0],
                            target_candidate_id=pair_members[1],
                            status="UNKNOWN",
                            score_raw=0,
                            support_groups=0,
                        ),
                    ).evidence
                    if evidence.kind in {"VISUAL", "SOURCE_IDENTITY"}
                }.values(),
                key=lambda row: row.evidence_id,
            )
        )
        result.append(
            DuplicateGroup(
                group_id=_digest(
                    sorted(pair_members),
                    "coframe.eventgraph.duplicate/v1",
                ),
                candidate_ids=pair_members,
                shot_ids=tuple(sorted({row.shot_id for row in by_member})),
                duplicate_kind=kind,  # type: ignore[arg-type]
                evidence=evidence,
                independent_view_count=max(
                    1,
                    len({row.source_sha256 for row in by_member}),
                ),
            )
        )
    return tuple(sorted(result, key=lambda row: row.group_id))


def _event_title(members: Sequence[EventCandidate], event_id: str) -> str:
    activities = Counter(
        label for row in members for label in row.activity_labels
    )
    scenes = Counter(label for row in members for label in row.scene_labels)
    if activities:
        return activities.most_common(1)[0][0][:200]
    if scenes:
        return scenes.most_common(1)[0][0][:200]
    return f"Unlabeled event {event_id[:8]}"


def _candidate_v2_rows(
    candidates: Sequence[EventCandidate],
    events: Sequence[EventRecord],
    duplicates: Sequence[DuplicateGroup],
    shots: Sequence[EventShot],
) -> tuple[EventCandidateV2, ...]:
    shot_by_id = {row.shot_id: row for row in shots}
    event_by_candidate = {
        candidate_id: event.event_id
        for event in events
        for candidate_id in event.candidate_ids
    }
    events_by_id = {event.event_id: event for event in events}
    duplicate_by_candidate: dict[str, DuplicateGroup] = {}
    related: dict[str, set[str]] = defaultdict(set)
    for group in duplicates:
        for candidate_id in group.candidate_ids:
            duplicate_by_candidate[candidate_id] = group
            related[candidate_id].update(set(group.candidate_ids) - {candidate_id})
    rows: list[EventCandidateV2] = []
    for candidate in candidates:
        shot = shot_by_id[candidate.shot_id]
        event_id = event_by_candidate.get(candidate.candidate_id)
        event = events_by_id.get(event_id or "")
        source_hashes = (
            {
                next(
                    row.source_sha256
                    for row in candidates
                    if row.candidate_id == member_id
                )
                for member_id in event.candidate_ids
            }
            if event is not None
            else set()
        )
        if candidate.alignment_status != "EXACT_SYNC":
            mapping_status = (
                "OFFSET_ONLY"
                if candidate.alignment_status == "OFFSET_ONLY"
                else "UNKNOWN"
            )
        else:
            support_start = shot.alignment_support_start_us
            support_end = shot.alignment_support_end_us
            if (
                support_start is None
                or support_end is None
            ):
                mapping_status = (
                    "SUPPORTED"
                    if candidate.mapped_start_us is not None
                    and candidate.mapped_end_us is not None
                    else "UNKNOWN"
                )
            elif (
                candidate.mapped_start_us is None
                or candidate.mapped_end_us is None
            ):
                mapping_status = "UNKNOWN"
            elif (
                candidate.start_us >= support_start
                and candidate.end_us <= support_end
            ):
                mapping_status = "SUPPORTED"
            elif _overlap_us(
                candidate.start_us,
                candidate.end_us,
                support_start,
                support_end,
            ):
                mapping_status = "PARTIAL_SUPPORT_NOT_EXTRAPOLATED"
            else:
                mapping_status = "OUTSIDE_SUPPORT"
        duplicate = duplicate_by_candidate.get(candidate.candidate_id)
        _audio, _speech, _scene, _activity, _keys, _quality, _risks, local_refs = (
            _local_evidence(shot, candidate.start_us, candidate.end_us)
        )
        rows.append(
            EventCandidateV2(
                **candidate.model_dump(
                    mode="python",
                    exclude={"schema_version"},
                ),
                event_id=event_id,
                source_start_us=candidate.start_us,
                source_end_us=candidate.end_us,
                reference_time_component_id=candidate.alignment_component_id,
                reference_start_us=candidate.mapped_start_us,
                reference_end_us=candidate.mapped_end_us,
                alignment_support_start_us=shot.alignment_support_start_us,
                alignment_support_end_us=shot.alignment_support_end_us,
                alignment_uncertainty_us=shot.alignment_uncertainty_us,
                mapping_status=mapping_status,  # type: ignore[arg-type]
                duplicate_group_id=duplicate.group_id if duplicate else None,
                duplicate_kind=duplicate.duplicate_kind if duplicate else None,
                independent_view_evidence=len(source_hashes) >= 2,
                related_candidate_ids=tuple(sorted(related[candidate.candidate_id])),
                upstream_feature_identity=shot.feature_identity,
                authorization_identity=shot.authorization_identity,
                local_evidence_refs=local_refs,
            )
        )
    return tuple(sorted(rows, key=lambda row: row.candidate_id))


def _event_edges(
    events: Sequence[EventRecord],
) -> tuple[list[EventEdge], tuple[str, ...], list[EventEdge]]:
    edges: list[EventEdge] = []
    warnings: list[str] = []
    ordered_edges: list[EventEdge] = []
    for left, right in combinations(sorted(events, key=lambda row: row.event_id), 2):
        if (
            left.time_status != "EXACT"
            or right.time_status != "EXACT"
            or left.core_start_ref_us is None
            or left.core_end_ref_us is None
            or right.core_start_ref_us is None
            or right.core_end_ref_us is None
        ):
            continue
        source = f"node:EVENT:{left.event_id}"
        target = f"node:EVENT:{right.event_id}"
        relation: Literal["BEFORE", "SIMULTANEOUS"]
        if left.core_end_ref_us <= right.core_start_ref_us:
            relation = "BEFORE"
            score = 1.0
        elif right.core_end_ref_us <= left.core_start_ref_us:
            source, target = target, source
            relation = "BEFORE"
            score = 1.0
        else:
            relation = "SIMULTANEOUS"
            overlap = min(left.core_end_ref_us, right.core_end_ref_us) - max(
                left.core_start_ref_us, right.core_start_ref_us
            )
            shortest = min(
                left.core_end_ref_us - left.core_start_ref_us,
                right.core_end_ref_us - right.core_start_ref_us,
            )
            score = min(1.0, overlap / max(shortest, 1))
        edge = EventEdge(
            edge_id=_digest(
                [source, target, relation],
                "coframe.eventgraph.edge/v1",
            ),
            source_node_id=source,
            target_node_id=target,
            relation=relation,
            score_raw=score,
            evidence=(
                _evidence(
                    kind="TIME_ALIGNMENT",
                    score=score,
                    weight=0.8,
                    source_ref=f"{left.event_id}:{right.event_id}:event-time",
                    reason="EXACT_EVENT_INTERVAL_RELATION",
                ),
            ),
            reasons=("TIME_RELATION_ONLY_NOT_SAME_EVENT",),
        )
        edges.append(edge)
        if relation == "BEFORE":
            ordered_edges.append(edge)
    # Detect and downgrade any impossible ordering cycle without inventing a DAG.
    hashes = {
        event.event_id: event for event in events
    }
    outgoing: dict[str, list[EventEdge]] = defaultdict(list)
    for edge in ordered_edges:
        outgoing[edge.source_node_id].append(edge)
    visiting: set[str] = set()
    visited: set[str] = set()
    removed: set[str] = set()

    def visit(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for edge in outgoing.get(node, []):
            if visit(edge.target_node_id):
                removed.add(edge.edge_id)
                warnings.append("EVENT_ORDER_CYCLE_EDGE_DOWNGRADED")
        visiting.remove(node)
        visited.add(node)
        return False

    for event in sorted(hashes.values(), key=lambda row: row.event_id):
        visit(f"node:EVENT:{event.event_id}")
    return edges, tuple(sorted(set(warnings))), [
        edge for edge in edges if edge.edge_id not in removed
    ]


def build_event_graph(
    shots: Sequence[EventShot],
    constraints: Sequence[EventUserConstraint],
    config: EventGraphConfig | None = None,
) -> EventGraphResultV2:
    started = time.perf_counter()
    resolved = config or EventGraphConfig()
    if len(shots) > resolved.max_shots:
        raise ValueError("EventGraph shot budget exceeded")
    ordered_shots = sorted(shots, key=lambda row: row.shot_id)
    if len({row.shot_id for row in ordered_shots}) != len(ordered_shots):
        raise ValueError("EventGraph shot identities must be unique")
    candidates = [
        candidate
        for shot in ordered_shots
        for candidate in extract_event_candidates(shot, resolved)
    ]
    if len(candidates) > resolved.max_candidates:
        raise ValueError("EventGraph candidate budget exceeded")
    candidates = sorted(candidates, key=lambda row: row.candidate_id)
    pair_count = len(candidates) * (len(candidates) - 1) // 2
    input_digest = _digest(
        {
            "shots": [row.model_dump(mode="json") for row in ordered_shots],
            "constraints": [
                row.model_dump(mode="json")
                for row in sorted(
                    constraints,
                    key=lambda item: (
                        item.source_shot_id,
                        item.target_shot_id,
                        item.relation,
                    ),
                )
            ],
        },
        "coframe.eventgraph.input/v1",
    )
    graph_token = _digest(
        [input_digest, resolved.sha256],
        "coframe.eventgraph.version/v1",
    )
    if pair_count > resolved.max_candidate_pairs:
        return EventGraphResultV2(
            status="PAIR_BUDGET_EXCEEDED",
            config_sha256=resolved.sha256,
            input_digest=input_digest,
            graph_token=graph_token,
            candidates=_candidate_v2_rows(
                candidates,
                (),
                (),
                ordered_shots,
            ),
            metrics=EventGraphMetrics(
                shots=len(ordered_shots),
                candidates=len(candidates),
                assessed_pairs=0,
                events=0,
                edges=0,
                unknown_assessments=0,
                possible_assessments=0,
                duplicate_groups=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                pair_budget=resolved.max_candidate_pairs,
            ),
            warnings=("CANDIDATE_PAIR_BUDGET_EXCEEDED",),
            recomputed_shot_ids=tuple(row.shot_id for row in ordered_shots),
        )

    associations: dict[tuple[str, str], EventAssociation] = {}
    for left, right in combinations(candidates, 2):
        association = assess_candidates(left, right, resolved, constraints)
        associations[_pair_key(left.candidate_id, right.candidate_id)] = association
    conflicts, cannot = _constraint_conflicts(candidates, constraints, associations)
    if conflicts:
        return EventGraphResultV2(
            status="CONSTRAINT_CONFLICT",
            config_sha256=resolved.sha256,
            input_digest=input_digest,
            graph_token=graph_token,
            candidates=_candidate_v2_rows(
                candidates,
                (),
                (),
                ordered_shots,
            ),
            assessments=tuple(associations.values()),
            conflicts=tuple(conflicts),
            metrics=EventGraphMetrics(
                shots=len(ordered_shots),
                candidates=len(candidates),
                assessed_pairs=len(associations),
                events=0,
                edges=0,
                unknown_assessments=sum(
                    row.status == "UNKNOWN" for row in associations.values()
                ),
                possible_assessments=sum(
                    row.status == "POSSIBLY_SAME_EVENT"
                    for row in associations.values()
                ),
                duplicate_groups=0,
                elapsed_ms=(time.perf_counter() - started) * 1000,
                pair_budget=resolved.max_candidate_pairs,
            ),
            warnings=("USER_CONSTRAINT_CONFLICT",),
            recomputed_shot_ids=tuple(row.shot_id for row in ordered_shots),
        )

    clusters = _cluster_associations(
        candidates,
        associations,
        cannot,
        constraints,
        resolved,
    )
    duplicates = _duplicate_groups(candidates, associations, resolved)
    duplicate_candidate_ids = {
        candidate_id
        for group in duplicates
        for candidate_id in group.candidate_ids
    }
    by_id = {row.candidate_id: row for row in candidates}
    events: list[EventRecord] = []
    nodes: list[EventNode] = []
    edges: list[EventEdge] = []
    event_by_candidate: dict[str, str] = {}
    for members in sorted(clusters, key=lambda rows: min(rows)):
        candidate_members = [by_id[item] for item in members]
        event_id = _digest(
            sorted(members),
            "coframe.eventgraph.event/v1",
        )
        for item in members:
            event_by_candidate[item] = event_id
        start, end, time_status, time_reasons = _event_time(candidate_members)
        context_start = (
            max(0, start - resolved.context_padding_us)
            if start is not None
            else None
        )
        context_end = end + resolved.context_padding_us if end is not None else None
        key_candidates: list[str] = []
        for viewpoint in sorted({row.viewpoint_id for row in candidate_members}):
            options = [row for row in candidate_members if row.viewpoint_id == viewpoint]
            key_candidates.append(
                max(
                    options,
                    key=lambda row: (
                        row.quality_score if row.quality_score is not None else 0.45,
                        -row.start_us,
                        row.candidate_id,
                    ),
                ).candidate_id
            )
        importance = _event_importance(
            candidate_members,
            associations,
            duplicate_candidate_ids,
            resolved,
        )
        hard_same = any(
            constraint.relation == "SAME_EVENT"
            and {
                constraint.source_shot_id,
                constraint.target_shot_id,
            }
            <= {row.shot_id for row in candidate_members}
            for constraint in constraints
        )
        event = EventRecord(
            event_id=event_id,
            title=_event_title(candidate_members, event_id),
            candidate_ids=tuple(sorted(members)),
            shot_ids=tuple(sorted({row.shot_id for row in candidate_members})),
            viewpoint_ids=tuple(sorted({row.viewpoint_id for row in candidate_members})),
            core_start_ref_us=start,
            core_end_ref_us=end,
            context_start_ref_us=context_start,
            context_end_ref_us=context_end,
            time_status=time_status,  # type: ignore[arg-type]
            importance=importance,
            key_candidate_ids=tuple(sorted(key_candidates)),
            user_confirmed=hard_same,
            reasons=tuple(
                sorted(
                    set(
                        time_reasons
                        + tuple(
                            reason
                            for row in candidate_members
                            for reason in row.reasons
                        )
                    )
                )
            ),
        )
        events.append(event)

    event_ids_by_shot: dict[str, set[str]] = defaultdict(set)
    for event in events:
        for shot_id in event.shot_ids:
            event_ids_by_shot[shot_id].add(event.event_id)
    event_lookup = {event.event_id: event for event in events}
    order_constraint_edges: list[EventEdge] = []
    late_conflicts: list[ConstraintConflict] = []
    for constraint in constraints:
        if constraint.relation not in {"BEFORE", "AFTER"}:
            continue
        source_events = sorted(event_ids_by_shot[constraint.source_shot_id])
        target_events = sorted(event_ids_by_shot[constraint.target_shot_id])
        for source_event in source_events:
            for target_event in target_events:
                if source_event == target_event:
                    late_conflicts.append(
                        ConstraintConflict(
                            conflict_id=_digest(
                                [source_event, constraint.source_ref],
                                "coframe.eventgraph.order-conflict/v1",
                            ),
                            shot_ids=(
                                constraint.source_shot_id,
                                constraint.target_shot_id,
                            ),
                            reason="ORDER_CONSTRAINT_WITHIN_ONE_EVENT",
                            constraint_refs=(constraint.source_ref,),
                        )
                    )
                    continue
                source_id, target_id, relation = (
                    source_event,
                    target_event,
                    constraint.relation,
                )
                source_record = event_lookup[source_id]
                target_record = event_lookup[target_id]
                if (
                    source_record.time_status == "EXACT"
                    and target_record.time_status == "EXACT"
                    and source_record.core_start_ref_us is not None
                    and source_record.core_end_ref_us is not None
                    and target_record.core_start_ref_us is not None
                    and target_record.core_end_ref_us is not None
                ):
                    correct = (
                        source_record.core_end_ref_us
                        <= target_record.core_start_ref_us
                        if relation == "BEFORE"
                        else target_record.core_end_ref_us
                        <= source_record.core_start_ref_us
                    )
                    if not correct:
                        late_conflicts.append(
                            ConstraintConflict(
                                conflict_id=_digest(
                                    [
                                        source_event,
                                        target_event,
                                        constraint.source_ref,
                                    ],
                                    "coframe.eventgraph.order-conflict/v1",
                                ),
                                shot_ids=(
                                    constraint.source_shot_id,
                                    constraint.target_shot_id,
                                ),
                                reason="EXACT_TIME_CONTRADICTS_USER_ORDER",
                                constraint_refs=(constraint.source_ref,),
                            )
                        )
                        continue
                source_node = f"node:EVENT:{source_id}"
                target_node = f"node:EVENT:{target_id}"
                order_constraint_edges.append(
                    EventEdge(
                        edge_id=_digest(
                            [source_node, target_node, relation, constraint.source_ref],
                            "coframe.eventgraph.edge/v1",
                        ),
                        source_node_id=source_node,
                        target_node_id=target_node,
                        relation=relation,
                        score_raw=1.0,
                        evidence=(
                            _evidence(
                                kind="USER_CONSTRAINT",
                                score=1.0,
                                weight=1.0,
                                source_ref=constraint.source_ref,
                                reason=f"USER_DECLARED_{relation}",
                            ),
                        ),
                        user_confirmed=True,
                        reasons=("HARD_USER_ORDER_CONSTRAINT",),
                    )
                )

    for event in events:
        event_node = f"node:EVENT:{event.event_id}"
        nodes.append(
            EventNode(
                node_id=event_node,
                node_type="EVENT",
                target_id=event.event_id,
                event_id=event.event_id,
                label=event.title,
                properties={
                    "time_status": event.time_status,
                    "creative_score": event.importance.creative_score,
                },
            )
        )
        for shot_id in event.shot_ids:
            shot_node = f"node:SHOT:{shot_id}"
            nodes.append(
                EventNode(
                    node_id=shot_node,
                    node_type="SHOT",
                    target_id=shot_id,
                    event_id=None,
                    label=shot_id,
                )
            )
            edges.append(
                EventEdge(
                    edge_id=_digest(
                        [shot_node, event_node, "PART_OF"],
                        "coframe.eventgraph.edge/v1",
                    ),
                    source_node_id=shot_node,
                    target_node_id=event_node,
                    relation="PART_OF",
                    score_raw=1.0,
                    reasons=("STRUCTURAL_CONTAINMENT",),
                )
            )
        if len(event.shot_ids) > 1:
            for left_id, right_id in combinations(event.shot_ids, 2):
                left_node, right_node = f"node:SHOT:{left_id}", f"node:SHOT:{right_id}"
                duplicate = any(
                    {left_id, right_id} <= {
                        by_id[item].shot_id for item in group.candidate_ids
                    }
                    and group.independent_view_count < 2
                    for group in duplicates
                )
                shot_relation: Literal["NEAR_DUPLICATE", "ALTERNATIVE_VIEW"] = (
                    "NEAR_DUPLICATE" if duplicate else "ALTERNATIVE_VIEW"
                )
                edges.append(
                    EventEdge(
                        edge_id=_digest(
                            [left_node, right_node, shot_relation],
                            "coframe.eventgraph.edge/v1",
                        ),
                        source_node_id=left_node,
                        target_node_id=right_node,
                        relation=shot_relation,
                        score_raw=1.0 if not duplicate else 0.95,
                        reasons=(
                            "DUPLICATE_DOES_NOT_ADD_VIEWPOINT"
                            if duplicate
                            else "SAME_EVENT_DIFFERENT_VIEWPOINT",
                        ),
                    )
                )
        unique_nodes: dict[str, EventNode] = {}
        for node in nodes:
            unique_nodes[node.node_id] = node
        nodes = list(unique_nodes.values())

    event_order_edges, order_warnings, event_order_edges = _event_edges(events)
    edges.extend(order_constraint_edges)
    edges.extend(event_order_edges)
    connected_assessment = {
        candidate_id
        for row in associations.values()
        if row.status in {"SAME_EVENT", "POSSIBLY_SAME_EVENT"}
        for candidate_id in (row.source_candidate_id, row.target_candidate_id)
    }
    unassigned = tuple(
        row.candidate_id for row in candidates if row.candidate_id not in connected_assessment
    )
    unknown_count = sum(
        row.status == "UNKNOWN" for row in associations.values()
    )
    possible_count = sum(
        row.status == "POSSIBLY_SAME_EVENT" for row in associations.values()
    )
    warnings = list(order_warnings)
    if unknown_count:
        warnings.append("UNKNOWN_RELATIONS_PRESERVED")
    if possible_count:
        warnings.append("POSSIBLE_RELATIONS_NOT_PROMOTED_TO_MUST_LINK")
    status = "OK"
    if late_conflicts:
        status = "CONSTRAINT_CONFLICT"
    if any(event.time_status == "UNKNOWN" for event in events) and status == "OK":
        status = "PARTIAL"
    storyopt_candidates = _candidate_v2_rows(
        candidates,
        events,
        duplicates,
        ordered_shots,
    )
    return EventGraphResultV2(
        status=status,  # type: ignore[arg-type]
        config_sha256=resolved.sha256,
        input_digest=input_digest,
        graph_token=graph_token,
        events=tuple(sorted(events, key=lambda row: row.event_id)),
        nodes=tuple(sorted(nodes, key=lambda row: row.node_id)),
        edges=tuple(sorted(edges, key=lambda row: row.edge_id)),
        assessments=tuple(
            sorted(
                associations.values(),
                key=lambda row: (
                    row.source_candidate_id,
                    row.target_candidate_id,
                ),
            )
        ),
        duplicates=duplicates,
        candidates=storyopt_candidates,
        unassigned_candidates=unassigned,
        conflicts=tuple([*conflicts, *late_conflicts]),
        metrics=EventGraphMetrics(
            shots=len(ordered_shots),
            candidates=len(candidates),
            assessed_pairs=len(associations),
            events=len(events),
            edges=len(edges),
            unknown_assessments=unknown_count,
            possible_assessments=possible_count,
            duplicate_groups=len(duplicates),
            elapsed_ms=(time.perf_counter() - started) * 1000,
            pair_budget=resolved.max_candidate_pairs,
        ),
        warnings=tuple(sorted(set(warnings))),
        recomputed_shot_ids=tuple(row.shot_id for row in ordered_shots),
    )


class EventGraph:
    def __init__(self, config: EventGraphConfig | None = None) -> None:
        self.config = config or EventGraphConfig()

    def build(
        self,
        shots: Sequence[EventShot],
        *,
        constraints: Sequence[EventUserConstraint] = (),
    ) -> EventGraphResultV2:
        return build_event_graph(shots, constraints, self.config)

    def incremental_update(
        self,
        prior: EventGraphResultV2,
        shots: Sequence[EventShot],
        *,
        changed_shot_ids: Sequence[str],
        constraints: Sequence[EventUserConstraint] = (),
    ) -> EventGraphResultV2:
        """Recompute completely until local reuse has a formal equivalence proof.

        The prior graph is intentionally not copied. It remains input identity
        only. This guarantees that changed content, removed shots, changed
        constraints and dependency-version changes cannot preserve stale
        events, assessments, nodes or edges.
        """

        del prior
        started = time.perf_counter()
        rebuilt = build_event_graph(shots, constraints, self.config)
        elapsed_ms = (time.perf_counter() - started) * 1000
        return rebuilt.model_copy(
            update={
                "warnings": tuple(
                    sorted(
                        {
                            *rebuilt.warnings,
                            "FULL_REBUILD_SAFE_FALLBACK",
                            "INCREMENTAL_REUSE_DISABLED_PENDING_EQUIVALENCE_PROOF",
                        }
                    )
                ),
                "recomputed_shot_ids": tuple(
                    sorted(shot.shot_id for shot in shots)
                ),
                "copied_shot_ids": (),
                "execution_strategy": "FULL_REBUILD_SAFE_FALLBACK",
                "metrics": rebuilt.metrics.model_copy(
                    update={"elapsed_ms": elapsed_ms}
                ),
            }
        )

    def _legacy_incremental_update_unused(
        self,
        prior: EventGraphResultV2,
        shots: Sequence[EventShot],
        *,
        changed_shot_ids: Sequence[str],
        constraints: Sequence[EventUserConstraint] = (),
    ) -> EventGraphResultV2:
        """Retained only for source archaeology; not reachable from the API."""

        started = time.perf_counter()
        ordered_shots = sorted(shots, key=lambda row: row.shot_id)
        by_shot = {row.shot_id: row for row in ordered_shots}
        if any(shot_id not in by_shot for shot_id in changed_shot_ids):
            raise ValueError("Changed EventGraph shot identity is unavailable")
        all_candidates = [
            candidate
            for shot in ordered_shots
            for candidate in extract_event_candidates(shot, self.config)
        ]
        candidate_by_id = {row.candidate_id: row for row in all_candidates}
        dirty_shots = set(changed_shot_ids)
        for event in prior.events:
            if dirty_shots & set(event.shot_ids):
                dirty_shots.update(event.shot_ids)
        for constraint in constraints:
            if (
                constraint.source_shot_id in dirty_shots
                or constraint.target_shot_id in dirty_shots
            ):
                dirty_shots.update(
                    (constraint.source_shot_id, constraint.target_shot_id)
                )
        dirty_candidates = {
            row.candidate_id
            for row in all_candidates
            if row.shot_id in dirty_shots
        }
        # Include direct candidate neighbors whose interpretation can change.
        changed_neighborhood = True
        while changed_neighborhood:
            changed_neighborhood = False
            for left_id in sorted(dirty_candidates):
                left = candidate_by_id[left_id]
                for right in all_candidates:
                    if right.shot_id == left.shot_id or right.candidate_id in dirty_candidates:
                        continue
                    assessment = assess_candidates(
                        left, right, self.config, constraints
                    )
                    if assessment.status in {
                        "SAME_EVENT",
                        "POSSIBLY_SAME_EVENT",
                        "DIFFERENT_EVENT",
                    }:
                        dirty_candidates.add(right.candidate_id)
                        dirty_shots.add(right.shot_id)
                        changed_neighborhood = True
        sub_shots = [
            shot for shot in ordered_shots if shot.shot_id in dirty_shots
        ]
        sub_constraints = [
            constraint
            for constraint in constraints
            if constraint.source_shot_id in dirty_shots
            and constraint.target_shot_id in dirty_shots
        ]
        rebuilt = build_event_graph(sub_shots, sub_constraints, self.config)
        affected_prior_events = {
            event.event_id
            for event in prior.events
            if dirty_shots & set(event.shot_ids)
        }
        copied_events = [
            event
            for event in prior.events
            if event.event_id not in affected_prior_events
        ]
        events = [*copied_events, *rebuilt.events]
        copied_event_ids = {event.event_id for event in copied_events}
        copied_prior_nodes = [
            node
            for node in prior.nodes
            if (
                node.node_type == "EVENT"
                and node.event_id in copied_event_ids
            )
            or (
                node.node_type == "SHOT"
                and node.target_id not in dirty_shots
            )
        ]
        node_map = {
            node.node_id: node
            for node in [*copied_prior_nodes, *rebuilt.nodes]
        }
        copied_prior_edges = [
            edge
            for edge in prior.edges
            if edge.relation
            in {"PART_OF", "ALTERNATIVE_VIEW", "NEAR_DUPLICATE", "SAME_EVENT"}
            and edge.source_node_id in node_map
            and edge.target_node_id in node_map
        ]
        order_edges, order_warnings, order_edges = _event_edges(events)
        edge_map = {
            edge.edge_id: edge
            for edge in [*copied_prior_edges, *rebuilt.edges, *order_edges]
        }
        copied_candidate_ids = {
            candidate_id
            for event in copied_events
            for candidate_id in event.candidate_ids
        }
        copied_assessments = [
            row
            for row in prior.assessments
            if row.source_candidate_id in copied_candidate_ids
            and row.target_candidate_id in copied_candidate_ids
        ]
        assessment_map = {
            (
                row.source_candidate_id,
                row.target_candidate_id,
            ): row
            for row in [*copied_assessments, *rebuilt.assessments]
        }
        duplicate_map = {
            row.group_id: row
            for row in [*prior.duplicates, *rebuilt.duplicates]
            if set(row.candidate_ids) <= copied_candidate_ids
            or row in rebuilt.duplicates
        }
        recomputed_shots = tuple(sorted(dirty_shots))
        copied_shots = tuple(
            sorted(set(by_shot) - set(recomputed_shots))
        )
        input_digest = _digest(
            {
                "shots": [row.model_dump(mode="json") for row in ordered_shots],
                "constraints": [
                    row.model_dump(mode="json")
                    for row in sorted(
                        constraints,
                        key=lambda item: (
                            item.source_shot_id,
                            item.target_shot_id,
                            item.relation,
                        ),
                    )
                ],
                "base_graph": prior.input_digest,
            },
            "coframe.eventgraph.incremental-input/v1",
        )
        graph_token = _digest(
            [input_digest, self.config.sha256],
            "coframe.eventgraph.version/v1",
        )
        status = (
            "CONSTRAINT_CONFLICT"
            if rebuilt.status == "CONSTRAINT_CONFLICT"
            else (
                "PARTIAL"
                if rebuilt.status == "PARTIAL"
                or any(event.time_status == "UNKNOWN" for event in events)
                else "OK"
            )
        )
        return EventGraphResultV2(
            status=status,  # type: ignore[arg-type]
            config_sha256=self.config.sha256,
            input_digest=input_digest,
            graph_token=graph_token,
            events=tuple(sorted(events, key=lambda row: row.event_id)),
            nodes=tuple(sorted(node_map.values(), key=lambda row: row.node_id)),
            edges=tuple(sorted(edge_map.values(), key=lambda row: row.edge_id)),
            assessments=tuple(
                sorted(
                    assessment_map.values(),
                    key=lambda row: (
                        row.source_candidate_id,
                        row.target_candidate_id,
                    ),
                )
            ),
            duplicates=tuple(sorted(duplicate_map.values(), key=lambda row: row.group_id)),
            conflicts=rebuilt.conflicts,
            metrics=EventGraphMetrics(
                shots=len(ordered_shots),
                candidates=len(all_candidates),
                assessed_pairs=len(assessment_map),
                events=len(events),
                edges=len(edge_map),
                unknown_assessments=sum(
                    row.status == "UNKNOWN" for row in assessment_map.values()
                ),
                possible_assessments=sum(
                    row.status == "POSSIBLY_SAME_EVENT"
                    for row in assessment_map.values()
                ),
                duplicate_groups=len(duplicate_map),
                elapsed_ms=(time.perf_counter() - started) * 1000,
                pair_budget=self.config.max_candidate_pairs,
            ),
            warnings=tuple(
                sorted(
                    {
                        *prior.warnings,
                        *rebuilt.warnings,
                        *order_warnings,
                        "INCREMENTAL_AFFECTED_REGION_ONLY",
                    }
                )
            ),
            recomputed_shot_ids=recomputed_shots,
            copied_shot_ids=copied_shots,
        )


__all__ = [
    "ALGORITHM_VERSION",
    "EventGraph",
    "assess_candidates",
    "build_event_graph",
    "extract_event_candidates",
]
