"""Versioned pure-data contracts for intent-driven narrative optimization."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from shot_baselines.contracts import Contract

NarrativeMode = Literal[
    "CHRONOLOGICAL",
    "THEMATIC",
    "TRAVEL_RECAP",
    "EVENT_RECORD",
    "HIGHLIGHT_REEL",
]
CreativeStyle = Literal["CALM", "LIGHT", "CINEMATIC", "ENERGETIC", "DOCUMENTARY"]
NarrativeBeatKind = Literal[
    "COLD_OPEN",
    "ESTABLISHING",
    "DEVELOPMENT",
    "ACTIVITY_PEAK",
    "EMOTIONAL_PEAK",
    "RESOLUTION",
]
ShotScale = Literal["WIDE", "MEDIUM", "CLOSE", "UNKNOWN"]
MotionEffect = Literal["NONE", "PUSH_IN", "PUSH_OUT"]
AspectRatio = Literal["LANDSCAPE", "PORTRAIT", "SQUARE"]
ConstraintKind = Literal[
    "TARGET_DURATION",
    "MIN_DURATION",
    "MAX_DURATION",
    "MAX_CANDIDATES",
    "MAX_SELECTED_CLIPS",
    "ASPECT_RATIO",
    "MUST_INCLUDE_EVENT",
    "MUST_INCLUDE_TERM",
    "EXCLUDE_EVENT",
    "EXCLUDE_TERM",
    "EXCLUDE_ASSET",
    "NO_DUPLICATES",
    "PRESERVE_ORIGINAL_AUDIO",
    "MUTE_ORIGINAL_AUDIO",
    "REQUIRE_AUDIO",
    "REQUIRE_MUSIC",
    "NO_MUSIC",
    "REQUIRE_SUBTITLES",
    "NO_SUBTITLES",
    "EVENT_BEFORE",
    "EVENT_AFTER",
]


class HardConstraint(Contract):
    schema_version: Literal["coframe.story-hard-constraint/v1"] = "coframe.story-hard-constraint/v1"
    constraint_id: str = Field(min_length=1, max_length=120)
    kind: ConstraintKind
    value: str = Field(min_length=1, max_length=300)
    source_text: str = Field(min_length=1, max_length=500)
    verifiable: Literal[True] = True


class SoftPreference(Contract):
    schema_version: Literal["coframe.story-soft-preference/v1"] = "coframe.story-soft-preference/v1"
    preference_id: str = Field(min_length=1, max_length=120)
    kind: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=300)
    weight: float = Field(default=1.0, gt=0, le=10)
    source_text: str = Field(min_length=1, max_length=500)


class CreationIntent(Contract):
    schema_version: Literal["coframe.creation-intent/v1"] = "coframe.creation-intent/v1"
    original_prompt: str = Field(min_length=1, max_length=4_000)
    theme: str | None = Field(default=None, max_length=200)
    target_duration_us: int | None = Field(default=None, gt=0)
    duration_tolerance_us: int = Field(default=2_000_000, ge=0)
    aspect_ratio: AspectRatio | None = None
    style: CreativeStyle | None = None
    narrative_mode: NarrativeMode | None = None
    story_mainline: tuple[str, ...] = ()
    focus_events: tuple[str, ...] = ()
    focus_subjects: tuple[str, ...] = ()
    include_terms: tuple[str, ...] = ()
    exclude_terms: tuple[str, ...] = ()
    preserve_original_audio: bool | None = None
    music_preference: Literal["NONE", "OPTIONAL", "REQUIRED"] = "OPTIONAL"
    subtitle_requirement: Literal["NONE", "OPTIONAL", "REQUIRED"] = "OPTIONAL"
    transition_preference: Literal[
        "HARD_CUT",
        "MIXED",
        "SOFT",
        "DISSOLVE",
        "FADE",
    ] = "MIXED"
    filter_preference: Literal["NATURAL", "WARM", "COOL", "MONO"] = "NATURAL"
    hard_constraints: tuple[HardConstraint, ...] = ()
    soft_preferences: tuple[SoftPreference, ...] = ()
    unspecified: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()
    clarification_questions: tuple[str, ...] = ()
    parser_version: Literal["coframe.story-intent-rules/v1"] = "coframe.story-intent-rules/v1"
    model_identity: str | None = Field(default=None, max_length=240)
    degraded: bool = False
    degradation_reasons: tuple[str, ...] = ()

    @property
    def duration_range(self) -> tuple[int | None, int | None]:
        lower = (
            max(1, self.target_duration_us - self.duration_tolerance_us)
            if self.target_duration_us is not None
            else None
        )
        upper = (
            self.target_duration_us + self.duration_tolerance_us
            if self.target_duration_us is not None
            else None
        )
        for constraint in self.hard_constraints:
            if constraint.kind == "MIN_DURATION":
                value = int(constraint.value)
                lower = value if lower is None else max(lower, value)
            elif constraint.kind == "MAX_DURATION":
                value = int(constraint.value)
                upper = value if upper is None else min(upper, value)
        return lower, upper


class SourceSubtitle(Contract):
    schema_version: Literal["coframe.story-source-subtitle/v1"] = "coframe.story-source-subtitle/v1"
    start_us: int = Field(ge=0)
    end_us: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=4_096)
    confidence: float | None = Field(default=None, ge=0, le=1)
    requires_confirmation: bool = False
    authorization_ref: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def validate_interval(self) -> SourceSubtitle:
        if self.end_us <= self.start_us:
            raise ValueError("Subtitle intervals must be nonempty")
        return self


class LocalEvidenceWindow(Contract):
    """Evidence whose source interval overlaps a concrete candidate crop."""

    schema_version: Literal["coframe.story-local-evidence/v1"] = "coframe.story-local-evidence/v1"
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
    audio_tokens: tuple[str, ...] = ()
    speech_tokens: tuple[str, ...] = ()
    scene_labels: tuple[str, ...] = ()
    activity_labels: tuple[str, ...] = ()
    keyframe_ids: tuple[str, ...] = ()
    quality_score: float | None = Field(default=None, ge=0, le=1)
    quality_risks: tuple[str, ...] = ()
    producer_identity: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def validate_window(self) -> LocalEvidenceWindow:
        if self.end_us <= self.start_us:
            raise ValueError("StoryOpt evidence windows must be nonempty")
        return self


class LocalFrameSample(Contract):
    schema_version: Literal["coframe.story-local-frame/v1"] = "coframe.story-local-frame/v1"
    frame_index: int = Field(ge=0)
    time_us: int = Field(ge=0)
    video_stream_index: int = Field(default=0, ge=0, le=31)


class ClipCandidate(Contract):
    schema_version: Literal[
        "coframe.story-clip-candidate/v1",
        "coframe.story-clip-candidate/v2",
    ] = "coframe.story-clip-candidate/v2"
    candidate_id: str = Field(min_length=1, max_length=160)
    event_graph_candidate_id: str = Field(min_length=1, max_length=64)
    event_id: str | None = Field(default=None, max_length=64)
    asset_id: UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    shot_id: str = Field(min_length=1, max_length=240)
    viewpoint_id: str = Field(min_length=1, max_length=200)
    source_start_us: int = Field(ge=0)
    source_end_us: int = Field(gt=0)
    source_video_stream_index: int = Field(default=0, ge=0, le=31)
    first_frame_index: int | None = Field(default=None, ge=0)
    last_frame_index: int | None = Field(default=None, ge=0)
    frame_samples: tuple[LocalFrameSample, ...] = ()
    keyframe_ids: tuple[str, ...] = ()
    event_title: str = Field(default="", max_length=200)
    labels: tuple[str, ...] = ()
    relevance: float = Field(default=0.5, ge=0, le=1)
    quality: float | None = Field(default=None, ge=0, le=1)
    quality_risks: tuple[str, ...] = ()
    event_importance: float = Field(default=0.5, ge=0, le=1)
    duplicate_group_id: str | None = Field(default=None, max_length=64)
    duplicate_kind: str | None = Field(default=None, max_length=40)
    independent_view_evidence: bool = False
    alignment_status: Literal["EXACT_SYNC", "OFFSET_ONLY", "EVENT_ONLY", "UNKNOWN"]
    reference_component_id: str | None = Field(default=None, max_length=64)
    reference_start_us: int | None = None
    reference_end_us: int | None = None
    alignment_uncertainty_us: int | None = Field(default=None, ge=0)
    audio_evidence: tuple[str, ...] = ()
    semantic_evidence: tuple[str, ...] = ()
    content_evidence: tuple[str, ...] = ()
    evidence_windows: tuple[LocalEvidenceWindow, ...] = ()
    subtitles: tuple[SourceSubtitle, ...] = ()
    has_original_audio: bool = True
    audio_stream_index: int | None = Field(default=None, ge=0, le=31)
    authorization_ok: bool = True
    authorization_refs: tuple[str, ...] = ()
    upstream_feature_identity: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_candidate(self) -> ClipCandidate:
        if self.source_end_us <= self.source_start_us:
            raise ValueError("StoryOpt candidates require nonempty source ranges")
        if (
            self.first_frame_index is not None
            and self.last_frame_index is not None
            and self.last_frame_index < self.first_frame_index
        ):
            raise ValueError("Candidate frame range is invalid")
        if any(
            sample.frame_index < (self.first_frame_index or 0)
            or sample.frame_index > (self.last_frame_index or sample.frame_index)
            or not self.source_start_us <= sample.time_us < self.source_end_us
            for sample in self.frame_samples
        ):
            raise ValueError("Candidate frame samples must be inside its source range")
        if any(
            window.end_us <= self.source_start_us or window.start_us >= self.source_end_us
            for window in self.evidence_windows
        ):
            raise ValueError("Candidate evidence must overlap its source range")
        if self.alignment_status == "EXACT_SYNC" and (
            self.reference_component_id is None
            or self.reference_start_us is None
            or self.reference_end_us is None
        ):
            raise ValueError("Exact candidates require a reference interval")
        return self

    @property
    def duration_us(self) -> int:
        return self.source_end_us - self.source_start_us


class EventPlanningRecord(Contract):
    schema_version: Literal["coframe.story-event/v1"] = "coframe.story-event/v1"
    event_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    labels: tuple[str, ...] = ()
    importance: float = Field(ge=0, le=1)
    time_status: Literal["EXACT", "APPROXIMATE", "UNKNOWN"]
    core_start_ref_us: int | None = None
    core_end_ref_us: int | None = None
    must_include: bool = False
    excluded: bool = False


class MusicAsset(Contract):
    schema_version: Literal["coframe.story-music-asset/v1"] = "coframe.story-music-asset/v1"
    music_id: str = Field(min_length=1, max_length=120)
    asset_id: UUID
    duration_us: int = Field(gt=0)
    mood: tuple[str, ...] = ()
    tempo_bpm: float | None = Field(default=None, gt=0, le=400)
    beat_positions_us: tuple[int, ...] = ()
    file_sha256: str = Field(default="0" * 64, pattern=r"^[0-9a-f]{64}$")
    media_scope: str = Field(default="legacy-unverified", min_length=1, max_length=64)
    audio_stream_index: int = Field(default=0, ge=0, le=31)
    authorization_ref: str = Field(min_length=1, max_length=240)
    authorization_version: int = Field(default=1, ge=1)
    internal_use_authorized: bool = True
    derivative_authorized: bool = True
    export_authorized: bool = False
    withdrawn: bool = True
    license_id: str = Field(min_length=1, max_length=120)
    source_url: str | None = Field(default=None, max_length=500)
    attribution: str | None = Field(default=None, max_length=500)


class StoryBeatPlan(Contract):
    schema_version: Literal["coframe.story-beat/v1"] = "coframe.story-beat/v1"
    beat_id: str
    kind: NarrativeBeatKind
    label: str = Field(min_length=1, max_length=120)
    purpose: str = Field(min_length=1, max_length=240)
    clip_ids: tuple[str, ...] = Field(min_length=1)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_interval(self) -> StoryBeatPlan:
        if self.output_end_us <= self.output_start_us:
            raise ValueError("Story beat intervals must be nonempty")
        return self


class StoryNarrativePlan(Contract):
    schema_version: Literal["coframe.story-narrative-plan/v1"] = "coframe.story-narrative-plan/v1"
    title: str = Field(min_length=1, max_length=120)
    logline: str = Field(min_length=1, max_length=500)
    structure: Literal[
        "COLD_OPEN_TO_RESOLUTION",
        "ESTABLISH_DEVELOP_RESOLVE",
        "HIGHLIGHT_ARC",
        "CALM_JOURNEY",
        "CAMPUS_RECORD",
    ]
    beats: tuple[StoryBeatPlan, ...] = Field(min_length=1)
    style_curve: tuple[float, ...] = ()


class StoryOptConfig(Contract):
    schema_version: Literal[
        "coframe.storyopt-config/v1",
        "coframe.storyopt-config/v2",
        "coframe.storyopt-config/v3",
    ] = "coframe.storyopt-config/v3"
    algorithm_version: Literal[
        "coframe.storyopt/v0.1",
        "coframe.storyopt/v0.2",
        "coframe.storyopt/v0.3",
        "coframe.storyopt/v0.3.1",
        "coframe.storyopt/v0.3.2",
    ] = "coframe.storyopt/v0.3.2"
    beam_width: int = Field(default=96, ge=4, le=512)
    max_candidates_per_event: int = Field(default=8, ge=1, le=64)
    max_selected_clips: int = Field(default=24, ge=1, le=100)
    max_candidates: int = Field(default=2_000, ge=1, le=10_000)
    max_runtime_ms: int = Field(default=5_000, ge=50, le=60_000)
    minimum_clip_duration_us: int = Field(default=1_500_000, ge=100_000)
    maximum_clip_duration_us: int = Field(default=12_000_000, ge=500_000)
    transition_duration_us: int = Field(default=650_000, ge=0, le=2_000_000)
    relevance_weight: float = Field(default=0.16, ge=0, le=1)
    quality_weight: float = Field(default=0.10, ge=0, le=1)
    event_coverage_weight: float = Field(default=0.14, ge=0, le=1)
    diversity_weight: float = Field(default=0.08, ge=0, le=1)
    viewpoint_weight: float = Field(default=0.05, ge=0, le=1)
    rhythm_weight: float = Field(default=0.08, ge=0, le=1)
    content_value_weight: float = Field(default=0.23, ge=0, le=1)
    continuity_weight: float = Field(default=0.12, ge=0, le=1)
    music_sync_weight: float = Field(default=0.04, ge=0, le=1)
    duplicate_penalty: float = Field(default=2.00, ge=0, le=10)
    low_value_penalty: float = Field(default=2.00, ge=0, le=10)
    abrupt_cut_penalty: float = Field(default=1.50, ge=0, le=10)
    source_audio_volume_millibels: int = Field(default=-6_000, ge=-6_000, le=12_000)
    music_under_speech_millibels: int = Field(default=-6_000, ge=-6_000, le=12_000)
    music_volume_millibels: int = Field(default=-4_500, ge=-6_000, le=12_000)

    @model_validator(mode="after")
    def validate_config(self) -> StoryOptConfig:
        weights = (
            self.relevance_weight
            + self.quality_weight
            + self.event_coverage_weight
            + self.diversity_weight
            + self.viewpoint_weight
            + self.rhythm_weight
            + self.content_value_weight
            + self.continuity_weight
            + self.music_sync_weight
        )
        if abs(weights - 1.0) > 1e-6:
            raise ValueError("StoryOpt objective weights must sum to one")
        if self.minimum_clip_duration_us > self.maximum_clip_duration_us:
            raise ValueError("Minimum candidate duration exceeds maximum")
        return self

    @property
    def sha256(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        return hashlib.sha256(payload).hexdigest()


class StoryOptInput(Contract):
    schema_version: Literal[
        "coframe.storyopt-input/v1",
        "coframe.storyopt-input/v2",
        "coframe.storyopt-input/v3",
    ] = "coframe.storyopt-input/v3"
    graph_run_id: UUID
    graph_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    graph_schema_version: str = Field(min_length=1, max_length=80)
    media_scope: str = Field(default="local-development", min_length=1, max_length=64)
    intent: CreationIntent
    events: tuple[EventPlanningRecord, ...] = ()
    candidates: tuple[ClipCandidate, ...] = Field(min_length=1)
    music_assets: tuple[MusicAsset, ...] = ()
    authorization_snapshot: tuple[str, ...] = ()
    config: StoryOptConfig = Field(default_factory=StoryOptConfig)
    budget_ms: int = Field(default=5_000, ge=50, le=60_000)

    @model_validator(mode="after")
    def validate_input(self) -> StoryOptInput:
        candidate_ids = [row.candidate_id for row in self.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("StoryOpt candidate IDs must be unique")
        event_ids = [row.event_id for row in self.events]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError("StoryOpt event IDs must be unique")
        known_events = set(event_ids)
        if any(
            row.event_id is not None and row.event_id not in known_events for row in self.candidates
        ):
            raise ValueError("StoryOpt candidate references an unknown event")
        return self


class TransitionPlan(Contract):
    schema_version: Literal[
        "coframe.story-transition/v1",
        "coframe.story-transition/v2",
    ] = "coframe.story-transition/v2"
    transition_id: str
    from_clip_id: str
    to_clip_id: str
    kind: Literal["HARD_CUT", "FADE", "DISSOLVE"]
    overlap_us: int = Field(ge=0, le=2_000_000)
    render_status: Literal[
        "SUPPORTED_NOW",
        "PLANNED_PHASE_07",
        "PLANNED_PHASE_11",
    ]
    reason: str
    evidence_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_transition(self) -> TransitionPlan:
        if self.kind == "HARD_CUT" and self.overlap_us != 0:
            raise ValueError("Hard cuts cannot overlap")
        if self.kind != "HARD_CUT" and self.overlap_us <= 0:
            raise ValueError("Non-zero transitions require a positive overlap")
        return self


class FilterPlan(Contract):
    schema_version: Literal["coframe.story-filter/v1"] = "coframe.story-filter/v1"
    preset: Literal["NATURAL", "WARM", "COOL", "MONO"]
    parameters: dict[str, float] = Field(default_factory=dict)
    render_status: Literal["PLANNED_PHASE_07"] = "PLANNED_PHASE_07"

    @model_validator(mode="after")
    def validate_parameters(self) -> FilterPlan:
        permitted = {"contrast", "saturation", "temperature"}
        if set(self.parameters) - permitted:
            raise ValueError("Filter parameters are not in the fixed audited set")
        expected = {
            "NATURAL": (0.0, 0.0, 0.0),
            "WARM": (0.03, 0.08, 0.12),
            "COOL": (0.0, -0.05, -0.12),
            "MONO": (0.08, -1.0, 0.0),
        }[self.preset]
        if any(
            abs(self.parameters.get(name, expected[index]) - expected[index]) > 1e-9
            for index, name in enumerate(("contrast", "saturation", "temperature"))
        ):
            raise ValueError("Filter parameters do not match the audited preset")
        return self


class TimelineClip(Contract):
    schema_version: Literal[
        "coframe.story-timeline-clip/v1",
        "coframe.story-timeline-clip/v2",
        "coframe.story-timeline-clip/v3",
    ] = "coframe.story-timeline-clip/v3"
    clip_id: str = Field(pattern=r"^[A-Za-z0-9_.:-]+$", max_length=160)
    candidate_id: str
    event_id: str | None = None
    asset_id: UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    shot_id: str
    source_start_us: int = Field(ge=0)
    source_end_us: int = Field(gt=0)
    video_stream_index: int = Field(default=0, ge=0, le=31)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)
    ordinal: int = Field(ge=0)
    original_audio_enabled: bool
    audio_stream_index: int | None = Field(default=None, ge=0, le=31)
    source_volume_millibels: int = Field(ge=-6_000, le=12_000)
    fade_in_us: int = Field(default=0, ge=0)
    fade_out_us: int = Field(default=0, ge=0)
    filter_plan: FilterPlan
    narrative_beat: NarrativeBeatKind = "DEVELOPMENT"
    shot_scale: ShotScale = "UNKNOWN"
    creative_value: float = Field(default=0.5, ge=0, le=1)
    motion_effect: MotionEffect = "NONE"
    keyframe_ids: tuple[str, ...] = ()
    selection_reasons: tuple[str, ...] = ()
    constraint_refs: tuple[str, ...] = ()
    authorization_refs: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_clip(self) -> TimelineClip:
        if self.source_end_us <= self.source_start_us:
            raise ValueError("Timeline source ranges must be nonempty")
        if self.output_end_us <= self.output_start_us:
            raise ValueError("Timeline output ranges must be nonempty")
        if self.fade_in_us + self.fade_out_us > self.output_end_us - self.output_start_us:
            raise ValueError("Clip fades exceed the output interval")
        if self.audio_stream_index is not None and not self.original_audio_enabled:
            raise ValueError("A disabled audio track cannot retain a stream index")
        return self


class AudioTrackPlan(Contract):
    schema_version: Literal[
        "coframe.story-audio-plan/v1",
        "coframe.story-audio-plan/v2",
    ] = "coframe.story-audio-plan/v2"
    track_id: str
    kind: Literal["ORIGINAL", "MUSIC"]
    asset_id: UUID | None = None
    source_start_us: int = Field(default=0, ge=0)
    source_end_us: int | None = Field(default=None, gt=0)
    output_start_us: int = Field(default=0, ge=0)
    output_end_us: int | None = Field(default=None, gt=0)
    volume_millibels: int = Field(ge=-6_000, le=12_000)
    duck_under_speech: bool = False
    fade_in_us: int = Field(default=0, ge=0)
    fade_out_us: int = Field(default=0, ge=0)
    authorization_ref: str | None = Field(default=None, max_length=240)
    render_status: Literal[
        "SOURCE_AUDIO_SUPPORTED",
        "PLANNED_PHASE_07",
        "NOT_PLANNED",
    ]
    reason: str


class SubtitleTimelineSegment(Contract):
    schema_version: Literal[
        "coframe.story-subtitle-segment/v1",
        "coframe.story-subtitle-segment/v2",
    ] = "coframe.story-subtitle-segment/v2"
    subtitle_id: str
    clip_id: str
    source_start_us: int = Field(ge=0)
    source_end_us: int = Field(gt=0)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=4_096)
    confidence: float | None = Field(default=None, ge=0, le=1)
    requires_confirmation: bool = False
    authorization_ref: str = Field(
        default="legacy:unverified",
        min_length=1,
        max_length=240,
    )
    render_status: Literal["PLANNED_PHASE_07"] = "PLANNED_PHASE_07"


class ObjectiveBreakdown(Contract):
    schema_version: Literal[
        "coframe.story-objective/v1",
        "coframe.story-objective/v2",
    ] = "coframe.story-objective/v2"
    relevance: float
    quality: float
    event_coverage: float
    diversity: float
    viewpoint_complement: float
    rhythm: float
    content_value: float = 0.0
    continuity: float = 0.0
    music_sync: float = 0.0
    low_value_penalty: float = 0.0
    abrupt_cut_penalty: float = 0.0
    duplicate_penalty: float
    target_duration_error_us: int = Field(ge=0)
    total: float
    objective_scope: Literal["HEURISTIC_APPROXIMATION"] = "HEURISTIC_APPROXIMATION"


class ConstraintEvaluation(Contract):
    schema_version: Literal[
        "coframe.story-constraint-evaluation/v1",
        "coframe.story-constraint-evaluation/v2",
    ] = "coframe.story-constraint-evaluation/v2"
    constraint_id: str
    kind: ConstraintKind = "TARGET_DURATION"
    status: Literal["SATISFIED", "UNSATISFIED", "UNKNOWN", "UNSUPPORTED"] = "UNKNOWN"
    satisfied: bool
    detail: str


class UnselectedCandidate(Contract):
    candidate_id: str
    reason: str


class StoryTimeline(Contract):
    schema_version: Literal[
        "coframe.story-timeline/v1",
        "coframe.story-timeline/v2",
        "coframe.story-timeline/v3",
    ] = "coframe.story-timeline/v3"
    timeline_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    graph_run_id: UUID
    graph_token: str
    graph_schema_version: str
    algorithm_version: Literal[
        "coframe.storyopt/v0.1",
        "coframe.storyopt/v0.2",
        "coframe.storyopt/v0.3",
        "coframe.storyopt/v0.3.1",
        "coframe.storyopt/v0.3.2",
    ] = "coframe.storyopt/v0.3.2"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    intent_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    aspect_ratio: AspectRatio
    total_duration_us: int = Field(gt=0)
    clips: tuple[TimelineClip, ...] = Field(min_length=1)
    transitions: tuple[TransitionPlan, ...] = ()
    audio_tracks: tuple[AudioTrackPlan, ...] = ()
    subtitle_segments: tuple[SubtitleTimelineSegment, ...] = ()
    story_plan: StoryNarrativePlan | None = None
    narrative_mode: NarrativeMode
    style: CreativeStyle
    event_order: tuple[str, ...] = ()
    unknown_order_event_ids: tuple[str, ...] = ()
    constraint_refs: tuple[str, ...] = ()
    authorization_refs: tuple[str, ...] = ()
    explanation: tuple[str, ...] = ()
    render_preview_capability: Literal[
        "HARD_CUT_SOURCE_AUDIO_ONLY",
        "STRUCTURAL_PLAN_ONLY",
    ] = "HARD_CUT_SOURCE_AUDIO_ONLY"

    @model_validator(mode="after")
    def validate_timeline(self) -> StoryTimeline:
        if [row.ordinal for row in self.clips] != list(range(len(self.clips))):
            raise ValueError("Timeline ordinals must be contiguous")
        if len({row.clip_id for row in self.clips}) != len(self.clips):
            raise ValueError("Timeline clip IDs must be unique")
        if {row.event_id for row in self.clips if row.event_id is None} and any(
            row.event_id is None and not row.candidate_id for row in self.clips
        ):
            raise ValueError("Timeline clips require traceable candidates")
        expected_end = self.clips[-1].output_end_us
        if expected_end != self.total_duration_us:
            raise ValueError("Timeline duration must equal the final clip end")
        overlap = sum(row.overlap_us for row in self.transitions)
        source_total = sum(row.source_end_us - row.source_start_us for row in self.clips)
        if source_total - overlap != self.total_duration_us:
            raise ValueError("Timeline duration must count only adjacent transition overlaps")
        if self.story_plan is not None:
            clip_ids = {row.clip_id for row in self.clips}
            if any(not set(beat.clip_ids) <= clip_ids for beat in self.story_plan.beats):
                raise ValueError("Story beat references an unknown clip")
            if any(row.output_end_us > self.total_duration_us for row in self.story_plan.beats):
                raise ValueError("Story beat exceeds timeline duration")
        return self


class StoryOptResult(Contract):
    schema_version: Literal[
        "coframe.storyopt-result/v1",
        "coframe.storyopt-result/v2",
        "coframe.storyopt-result/v3",
    ] = "coframe.storyopt-result/v3"
    status: Literal[
        "FEASIBLE",
        "INFEASIBLE",
        "UNKNOWN",
        "INVALID",
    ]
    solver_status: Literal[
        "FEASIBLE",
        "INFEASIBLE",
        "PROVEN_INFEASIBLE",
        "SEARCH_EXHAUSTED",
        "TIMEOUT",
        "INVALID",
    ]
    model_scope: Literal["FULL", "REDUCED"]
    objective_scope: Literal["HEURISTIC_APPROXIMATION"]
    optimality_proven: Literal[False] = False
    timeline: StoryTimeline | None = None
    objective: ObjectiveBreakdown | None = None
    constraints: tuple[ConstraintEvaluation, ...] = ()
    infeasibility_reasons: tuple[str, ...] = ()
    adjustment_suggestions: tuple[str, ...] = ()
    unselected_candidates: tuple[UnselectedCandidate, ...] = ()
    warnings: tuple[str, ...] = ()
    elapsed_ms: float = Field(ge=0)
    validation_status: Literal["VALID", "INVALID", "NOT_RUN"] = "NOT_RUN"


class TimelineValidation(Contract):
    schema_version: Literal[
        "coframe.story-timeline-validation/v1",
        "coframe.story-timeline-validation/v2",
    ] = "coframe.story-timeline-validation/v2"
    status: Literal["VALID", "INVALID"]
    issues: tuple[str, ...] = ()
    checked_clips: int = Field(ge=0)
    checked_constraints: int = Field(ge=0)
    checked_subtitles: int = Field(ge=0)


def stable_digest(value: object, domain: str) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(domain.encode("ascii") + b":" + payload).hexdigest()


def clamp(value: float) -> float:
    if not math.isfinite(value):
        return 0.0
    return max(0.0, min(1.0, value))


__all__ = [
    "AspectRatio",
    "AudioTrackPlan",
    "ClipCandidate",
    "ConstraintEvaluation",
    "CreationIntent",
    "CreativeStyle",
    "EventPlanningRecord",
    "FilterPlan",
    "HardConstraint",
    "LocalEvidenceWindow",
    "LocalFrameSample",
    "MotionEffect",
    "MusicAsset",
    "NarrativeBeatKind",
    "NarrativeMode",
    "ObjectiveBreakdown",
    "ShotScale",
    "SoftPreference",
    "SourceSubtitle",
    "StoryBeatPlan",
    "StoryNarrativePlan",
    "StoryOptConfig",
    "StoryOptInput",
    "StoryOptResult",
    "StoryTimeline",
    "SubtitleTimelineSegment",
    "TimelineClip",
    "TimelineValidation",
    "TransitionPlan",
    "UnselectedCandidate",
    "clamp",
    "stable_digest",
]
