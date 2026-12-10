"""Versioned pure-data contracts for multi-view semantic event graphs."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from shot_baselines.contracts import Contract

AlignmentState = Literal["EXACT_SYNC", "OFFSET_ONLY", "EVENT_ONLY", "UNKNOWN"]
TimeStatus = Literal["EXACT", "APPROXIMATE", "UNKNOWN"]
AssessmentStatus = Literal[
    "SAME_EVENT",
    "POSSIBLY_SAME_EVENT",
    "DIFFERENT_EVENT",
    "UNKNOWN",
]
RelationType = Literal[
    "SAME_EVENT",
    "PART_OF",
    "BEFORE",
    "AFTER",
    "OVERLAP",
    "SIMULTANEOUS",
    "ALTERNATIVE_VIEW",
    "NEAR_DUPLICATE",
    "POSSIBLY_RELATED",
    "CONFLICTS",
    "CAPTURED_BY",
    "DERIVED_FROM",
]
EvidenceKind = Literal[
    "TIME_ALIGNMENT",
    "VISUAL",
    "AUDIO",
    "SPEECH",
    "SCENE",
    "ACTIVITY",
    "SUBJECT",
    "SOURCE_IDENTITY",
    "QUALITY",
    "USER_CONSTRAINT",
    "SEGMENTATION",
]
NodeKind = Literal["EVENT", "SHOT", "VIEWPOINT", "SCENE", "AUTHORIZED_SUBJECT"]


class EventGraphConfig(Contract):
    schema_version: Literal["coframe.eventgraph-config/v1"] = "coframe.eventgraph-config/v1"
    max_shots: int = Field(default=500, ge=1, le=500)
    max_candidates: int = Field(default=1_000, ge=1, le=5_000)
    max_candidate_pairs: int = Field(default=50_000, ge=1, le=200_000)
    neighbor_limit: int = Field(default=12, ge=1, le=64)
    minimum_segment_us: int = Field(default=800_000, ge=100_000)
    change_threshold: float = Field(default=0.52, ge=0.05, le=1)
    possible_event_threshold: float = Field(default=0.55, ge=0, le=1)
    same_event_threshold: float = Field(default=0.70, ge=0, le=1)
    strong_content_threshold: float = Field(default=0.66, ge=0, le=1)
    merge_density_minimum: float = Field(default=0.67, ge=0, le=1)
    cluster_pair_floor: float = Field(default=0.52, ge=0, le=1)
    merge_ambiguity_margin: float = Field(default=0.03, ge=0, le=1)
    temporal_overlap_tolerance_us: int = Field(default=350_000, ge=0)
    maximum_event_phase_gap_us: int = Field(default=30 * 60 * 1_000_000, ge=1_000_000)
    duplicate_visual_threshold: float = Field(default=0.94, ge=0, le=1)
    context_padding_us: int = Field(default=2_000_000, ge=0)
    importance_semantic_weight: float = Field(default=0.20, ge=0, le=1)
    importance_coverage_weight: float = Field(default=0.20, ge=0, le=1)
    importance_quality_weight: float = Field(default=0.15, ge=0, le=1)
    importance_audio_weight: float = Field(default=0.10, ge=0, le=1)
    importance_novelty_weight: float = Field(default=0.15, ge=0, le=1)
    importance_reliability_weight: float = Field(default=0.20, ge=0, le=1)

    @model_validator(mode="after")
    def validate_thresholds(self) -> EventGraphConfig:
        if self.possible_event_threshold >= self.same_event_threshold:
            raise ValueError("Possible-event threshold must be below same-event threshold")
        weights = (
            self.importance_semantic_weight
            + self.importance_coverage_weight
            + self.importance_quality_weight
            + self.importance_audio_weight
            + self.importance_novelty_weight
            + self.importance_reliability_weight
        )
        if abs(weights - 1.0) > 1e-6:
            raise ValueError("Event importance weights must sum to one")
        return self

    @property
    def sha256(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        return hashlib.sha256(payload).hexdigest()


class EventSignal(Contract):
    time_us: int = Field(ge=0)
    visual_change: float = Field(default=0, ge=0, le=1)
    audio_change: float = Field(default=0, ge=0, le=1)
    semantic_change: float = Field(default=0, ge=0, le=1)
    motion: float = Field(default=0, ge=0, le=1)
    visual_embedding: tuple[float, ...] = Field(default=(), max_length=4096)
    keyframe_id: str | None = Field(default=None, max_length=200)
    frame_index: int | None = Field(default=None, ge=0)
    scene_labels: tuple[str, ...] = Field(default=(), max_length=64)
    activity_labels: tuple[str, ...] = Field(default=(), max_length=64)
    quality_score: float | None = Field(default=None, ge=0, le=1)
    quality_risks: tuple[str, ...] = ()
    visual_model_id: str | None = Field(default=None, max_length=200)


class EventEvidenceWindow(Contract):
    """Locally scoped evidence; it must not be copied to an unrelated segment."""

    schema_version: Literal["coframe.eventgraph-evidence-window/v1"] = (
        "coframe.eventgraph-evidence-window/v1"
    )
    start_us: int = Field(ge=0)
    end_us: int = Field(gt=0)
    source_ref: str = Field(min_length=1, max_length=240)
    evidence_kind: Literal[
        "VISUAL",
        "AUDIO",
        "SPEECH",
        "QUALITY",
        "SEMANTIC",
    ]
    audio_tokens: tuple[str, ...] = Field(default=(), max_length=128)
    speech_tokens: tuple[str, ...] = Field(default=(), max_length=128)
    scene_labels: tuple[str, ...] = Field(default=(), max_length=64)
    activity_labels: tuple[str, ...] = Field(default=(), max_length=64)
    keyframe_ids: tuple[str, ...] = Field(default=(), max_length=16)
    quality_score: float | None = Field(default=None, ge=0, le=1)
    quality_risks: tuple[str, ...] = ()
    independent_group: str | None = Field(default=None, max_length=120)
    producer_identity: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def validate_window(self) -> EventEvidenceWindow:
        if self.end_us <= self.start_us:
            raise ValueError("Event evidence windows must be nonempty")
        return self


class EventFrameSample(Contract):
    """A verified source frame retained by a candidate crop."""

    schema_version: Literal["coframe.eventgraph-frame-sample/v1"] = (
        "coframe.eventgraph-frame-sample/v1"
    )
    frame_index: int = Field(ge=0)
    time_us: int = Field(ge=0)
    keyframe_id: str | None = Field(default=None, max_length=200)


class EventShot(Contract):
    schema_version: Literal["coframe.eventgraph-shot/v1"] = "coframe.eventgraph-shot/v1"
    shot_id: str = Field(min_length=1, max_length=200)
    interval_id: str = Field(min_length=1, max_length=128)
    asset_id: str = Field(min_length=1, max_length=200)
    viewpoint_id: str = Field(min_length=1, max_length=200)
    device_id: str | None = Field(default=None, max_length=200)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    video_stream_index: int = Field(default=0, ge=0, le=31)
    start_us: int = Field(ge=0)
    end_us: int = Field(gt=0)
    mapped_start_us: int | None = None
    mapped_end_us: int | None = None
    alignment_component_id: str | None = Field(default=None, max_length=64)
    alignment_status: AlignmentState = "UNKNOWN"
    quality_score: float | None = Field(default=None, ge=0, le=1)
    quality_risks: tuple[str, ...] = ()
    visual_embedding: tuple[float, ...] = Field(default=(), max_length=4096)
    visual_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    scene_labels: tuple[str, ...] = Field(default=(), max_length=64)
    activity_labels: tuple[str, ...] = Field(default=(), max_length=64)
    audio_tokens: tuple[str, ...] = Field(default=(), max_length=512)
    speech_tokens: tuple[str, ...] = Field(default=(), max_length=512)
    authorized_subject_tags: tuple[str, ...] = Field(default=(), max_length=64)
    keyframe_ids: tuple[str, ...] = Field(default=(), max_length=64)
    signals: tuple[EventSignal, ...] = ()
    evidence_windows: tuple[EventEvidenceWindow, ...] = ()
    derived_from_asset_id: str | None = Field(default=None, max_length=200)
    derivation_kind: (
        Literal[
            "TRANSCODE",
            "CROP",
            "REENCODE",
            "COPY",
        ]
        | None
    ) = None
    derived_time_offset_us: int | None = None
    alignment_support_start_us: int | None = None
    alignment_support_end_us: int | None = None
    alignment_uncertainty_us: int | None = Field(default=None, ge=0)
    first_verified_frame_index: int | None = Field(default=None, ge=0)
    last_verified_frame_index: int | None = Field(default=None, ge=0)
    feature_identity: tuple[str, ...] = ()
    authorization_identity: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_shot(self) -> EventShot:
        if self.end_us <= self.start_us:
            raise ValueError("EventGraph shot interval must be nonempty")
        if (self.mapped_start_us is None) != (self.mapped_end_us is None):
            raise ValueError("Mapped event time must provide both ends")
        if self.mapped_start_us is not None and (
            self.mapped_end_us is None or self.mapped_end_us <= self.mapped_start_us
        ):
            raise ValueError("Mapped event time must be nonempty")
        if self.alignment_status == "EXACT_SYNC" and (
            self.alignment_component_id is None
            or self.mapped_start_us is None
            or self.mapped_end_us is None
        ):
            raise ValueError("EXACT_SYNC event shots require a mapped component interval")
        if any(
            left.time_us >= right.time_us
            for left, right in zip(self.signals, self.signals[1:], strict=False)
        ):
            raise ValueError("Event signal times must be strictly ordered")
        if (self.alignment_support_start_us is None) != (self.alignment_support_end_us is None):
            raise ValueError("Alignment support range must provide both ends")
        if self.alignment_support_start_us is not None and (
            self.alignment_support_end_us is None
            or self.alignment_support_end_us <= self.alignment_support_start_us
        ):
            raise ValueError("Alignment support range must be nonempty")
        if self.derivation_kind is not None and not self.derived_from_asset_id:
            raise ValueError("Explicit derivative evidence requires an origin asset")
        return self


class EventUserConstraint(Contract):
    schema_version: Literal["coframe.eventgraph-constraint/v1"] = "coframe.eventgraph-constraint/v1"
    source_shot_id: str
    target_shot_id: str
    relation: Literal["SAME_EVENT", "DIFFERENT_EVENT", "BEFORE", "AFTER"]
    hard: Literal[True] = True
    source_ref: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def no_self_constraint(self) -> EventUserConstraint:
        if self.source_shot_id == self.target_shot_id:
            raise ValueError("User event constraints cannot be self-referential")
        return self


class EventCandidate(Contract):
    schema_version: Literal["coframe.eventgraph-candidate/v1"] = "coframe.eventgraph-candidate/v1"
    candidate_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    shot_id: str
    asset_id: str
    viewpoint_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    start_us: int = Field(ge=0)
    end_us: int = Field(gt=0)
    mapped_start_us: int | None = None
    mapped_end_us: int | None = None
    alignment_component_id: str | None = None
    alignment_status: AlignmentState
    quality_score: float | None = Field(default=None, ge=0, le=1)
    quality_risks: tuple[str, ...] = ()
    visual_embedding: tuple[float, ...] = ()
    visual_hash: str | None = None
    scene_labels: tuple[str, ...] = ()
    activity_labels: tuple[str, ...] = ()
    audio_tokens: tuple[str, ...] = ()
    speech_tokens: tuple[str, ...] = ()
    authorized_subject_tags: tuple[str, ...] = ()
    keyframe_ids: tuple[str, ...] = ()
    frame_indexes: tuple[int, ...] = ()
    derived_from_asset_id: str | None = Field(default=None, max_length=200)
    derivation_kind: (
        Literal[
            "TRANSCODE",
            "CROP",
            "REENCODE",
            "COPY",
        ]
        | None
    ) = None
    derived_time_offset_us: int | None = None
    reasons: tuple[str, ...] = ()


class EventCandidateV2(EventCandidate):
    """StoryOpt-ready candidate with traceable local evidence and support."""

    schema_version: Literal["coframe.eventgraph-candidate/v2"] = "coframe.eventgraph-candidate/v2"  # type: ignore[assignment]
    event_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_start_us: int = Field(ge=0)
    source_end_us: int = Field(gt=0)
    source_video_stream_index: int = Field(default=0, ge=0, le=31)
    local_evidence_windows: tuple[EventEvidenceWindow, ...] = ()
    local_frame_samples: tuple[EventFrameSample, ...] = ()
    reference_time_component_id: str | None = Field(default=None, max_length=64)
    reference_start_us: int | None = None
    reference_end_us: int | None = None
    alignment_support_start_us: int | None = None
    alignment_support_end_us: int | None = None
    alignment_uncertainty_us: int | None = Field(default=None, ge=0)
    mapping_status: Literal[
        "SUPPORTED",
        "PARTIAL_SUPPORT_NOT_EXTRAPOLATED",
        "OUTSIDE_SUPPORT",
        "OFFSET_ONLY",
        "UNKNOWN",
    ]
    duplicate_group_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    duplicate_kind: (
        Literal[
            "EXACT_FILE",
            "SAME_SOURCE_OVERLAP",
            "TRANSCODE_OR_CROP",
            "VISUAL_NEAR_DUPLICATE",
        ]
        | None
    ) = None
    independent_view_evidence: bool = False
    related_candidate_ids: tuple[str, ...] = ()
    upstream_feature_identity: tuple[str, ...] = ()
    authorization_identity: tuple[str, ...] = ()
    local_evidence_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_candidate_v2(self) -> EventCandidateV2:
        if self.source_end_us <= self.source_start_us:
            raise ValueError("StoryOpt source intervals must be nonempty")
        if self.source_start_us != self.start_us or self.source_end_us != self.end_us:
            raise ValueError("Legacy and v2 source intervals must agree")
        if any(
            window.end_us <= self.source_start_us or window.start_us >= self.source_end_us
            for window in self.local_evidence_windows
        ):
            raise ValueError("Candidate-local evidence must overlap the source interval")
        if any(
            not self.source_start_us <= row.time_us < self.source_end_us
            for row in self.local_frame_samples
        ):
            raise ValueError("Candidate-local frame samples must be inside the source interval")
        if (self.reference_start_us is None) != (self.reference_end_us is None):
            raise ValueError("Reference interval must provide both ends")
        if self.reference_start_us is not None and (
            self.reference_end_us is None or self.reference_end_us <= self.reference_start_us
        ):
            raise ValueError("Reference interval must be nonempty")
        if self.mapping_status == "SUPPORTED" and (
            self.reference_time_component_id is None
            or self.reference_start_us is None
            or self.reference_end_us is None
        ):
            raise ValueError("Supported mapping requires component and interval")
        return self


class EvidenceItem(Contract):
    evidence_id: str
    kind: EvidenceKind
    score_raw: float = Field(ge=0, le=1)
    weight: float = Field(ge=0, le=1)
    source_ref: str = Field(min_length=1, max_length=240)
    reason: str = Field(min_length=1, max_length=160)


class EventAssociation(Contract):
    schema_version: Literal["coframe.eventgraph-assessment/v1"] = "coframe.eventgraph-assessment/v1"
    source_candidate_id: str
    target_candidate_id: str
    status: AssessmentStatus
    score_raw: float = Field(ge=0, le=1)
    evidence: tuple[EvidenceItem, ...] = ()
    support_groups: int = Field(ge=0)
    reasons: tuple[str, ...] = ()
    compared: Literal[True] = True


class EventImportance(Contract):
    information: float = Field(ge=0, le=1)
    viewpoint_coverage: float = Field(ge=0, le=1)
    time_coverage: float = Field(ge=0, le=1)
    technical_quality: float = Field(ge=0, le=1)
    audio_value: float = Field(ge=0, le=1)
    novelty: float = Field(ge=0, le=1)
    evidence_reliability: float = Field(ge=0, le=1)
    creative_score: float = Field(ge=0, le=1)


class EventRecord(Contract):
    event_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: str = Field(min_length=1, max_length=200)
    granularity: Literal["MACRO", "MESO", "MICRO"] = "MESO"
    candidate_ids: tuple[str, ...]
    shot_ids: tuple[str, ...]
    viewpoint_ids: tuple[str, ...]
    core_start_ref_us: int | None = None
    core_end_ref_us: int | None = None
    context_start_ref_us: int | None = None
    context_end_ref_us: int | None = None
    time_status: TimeStatus
    importance: EventImportance
    key_candidate_ids: tuple[str, ...]
    user_confirmed: bool = False
    reasons: tuple[str, ...] = ()


class EventNode(Contract):
    node_id: str
    node_type: NodeKind
    target_id: str | None = None
    event_id: str | None = None
    label: str | None = None
    properties: dict[str, object] = Field(default_factory=dict)


class EventEdge(Contract):
    edge_id: str
    source_node_id: str
    target_node_id: str
    relation: RelationType
    score_raw: float = Field(ge=0, le=1)
    evidence: tuple[EvidenceItem, ...] = ()
    user_confirmed: bool = False
    reasons: tuple[str, ...] = ()


class DuplicateGroup(Contract):
    group_id: str
    candidate_ids: tuple[str, ...]
    shot_ids: tuple[str, ...]
    duplicate_kind: Literal[
        "EXACT_FILE",
        "SAME_SOURCE_OVERLAP",
        "TRANSCODE_OR_CROP",
        "VISUAL_NEAR_DUPLICATE",
    ]
    evidence: tuple[EvidenceItem, ...] = ()
    independent_view_count: int = Field(ge=1)


class ConstraintConflict(Contract):
    conflict_id: str
    shot_ids: tuple[str, ...]
    reason: str
    constraint_refs: tuple[str, ...] = ()


class EventGraphMetrics(Contract):
    shots: int = Field(ge=0)
    candidates: int = Field(ge=0)
    assessed_pairs: int = Field(ge=0)
    events: int = Field(ge=0)
    edges: int = Field(ge=0)
    unknown_assessments: int = Field(ge=0)
    possible_assessments: int = Field(ge=0)
    duplicate_groups: int = Field(ge=0)
    elapsed_ms: float = Field(ge=0)
    pair_budget: int = Field(ge=0)


class EventGraphResult(Contract):
    schema_version: Literal["coframe.eventgraph-result/v1"] = "coframe.eventgraph-result/v1"
    algorithm_version: Literal["coframe.eventgraph/v0.1"] = "coframe.eventgraph/v0.1"
    status: Literal[
        "OK",
        "PARTIAL",
        "CONSTRAINT_CONFLICT",
        "PAIR_BUDGET_EXCEEDED",
    ]
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    graph_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    events: tuple[EventRecord, ...] = ()
    nodes: tuple[EventNode, ...] = ()
    edges: tuple[EventEdge, ...] = ()
    assessments: tuple[EventAssociation, ...] = ()
    duplicates: tuple[DuplicateGroup, ...] = ()
    unassigned_candidates: tuple[str, ...] = ()
    conflicts: tuple[ConstraintConflict, ...] = ()
    metrics: EventGraphMetrics
    warnings: tuple[str, ...] = ()
    recomputed_shot_ids: tuple[str, ...] = ()
    copied_shot_ids: tuple[str, ...] = ()


class EventGraphResultV2(EventGraphResult):
    """Additive candidate contract while EventGraphResult/v1 remains readable."""

    schema_version: Literal["coframe.eventgraph-result/v2"] = "coframe.eventgraph-result/v2"  # type: ignore[assignment]
    algorithm_version: Literal["coframe.eventgraph/v0.1.1"] = "coframe.eventgraph/v0.1.1"  # type: ignore[assignment]
    candidates: tuple[EventCandidateV2, ...] = ()
    execution_strategy: Literal[
        "FULL_BUILD",
        "FULL_REBUILD_SAFE_FALLBACK",
    ] = "FULL_BUILD"


__all__ = [
    "AssessmentStatus",
    "ConstraintConflict",
    "DuplicateGroup",
    "EventAssociation",
    "EventCandidate",
    "EventCandidateV2",
    "EventEdge",
    "EventEvidenceWindow",
    "EventFrameSample",
    "EventGraphConfig",
    "EventGraphMetrics",
    "EventGraphResult",
    "EventGraphResultV2",
    "EventImportance",
    "EventNode",
    "EventRecord",
    "EventShot",
    "EventSignal",
    "EventUserConstraint",
    "EvidenceItem",
    "NodeKind",
    "RelationType",
    "TimeStatus",
]
