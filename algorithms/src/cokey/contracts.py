"""Versioned pure-data contracts for CoKey."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from shot_baselines.contracts import Contract, FrameIdentity

SHA256 = str
UncertaintyFlag = Literal[
    "UPSTREAM_UNCERTAIN_NEAR_BOUNDARY",
    "SHORT_INTERVAL",
    "TRANSITION_INTERVAL",
    "BOUNDARY_GUARD_APPLIED",
    "CANDIDATE_LIMIT_REACHED",
]
SelectionReason = Literal[
    "CONTENT_COVERAGE_GAIN",
    "PROVISIONAL_QUALITY",
    "TEMPORAL_SPREAD",
    "DIVERSITY_GAIN",
    "SHORT_INTERVAL_CENTER",
    "TRANSITION_MIDPOINT",
    "FALLBACK_BEST_AVAILABLE",
    "TIE_EARLIEST_SOURCE_FRAME",
]


class CokeyConfig(Contract):
    schema_version: Literal["coframe.cokey-config/v1"] = "coframe.cokey-config/v1"
    candidate_limit_per_shot: int = Field(default=120, ge=1, le=120)
    keyframe_min_per_shot: int = Field(default=1, ge=0, le=5)
    keyframe_max_per_shot: int = Field(default=5, ge=1, le=5)
    candidate_grid_ms: int = Field(default=250, ge=50, le=2000)
    boundary_guard_ms: int = Field(default=100, ge=0, le=500)
    minimum_keyframe_separation_ms: int = Field(default=120, ge=0, le=2000)
    seconds_per_extra_keyframe: int = Field(default=45, ge=1, le=600)
    complexity_threshold: float = Field(default=0.16, ge=0, le=1)
    similarity_scale: float = Field(default=0.22, gt=0, le=1)
    coverage_weight: float = Field(default=0.50, ge=0, le=1)
    quality_weight: float = Field(default=0.20, ge=0, le=1)
    time_weight: float = Field(default=0.18, ge=0, le=1)
    redundancy_weight: float = Field(default=0.12, ge=0, le=1)
    quality_enabled: bool = True
    diversity_enabled: bool = True
    adaptive_budget: bool = True
    fixed_budget: int | None = Field(default=None, ge=1, le=5)
    minimum_valid_quality: float = Field(default=0.05, ge=0, le=1)
    provisional_quality_version: Literal["cokey-quality-proxy/v1"] = "cokey-quality-proxy/v1"

    @model_validator(mode="after")
    def validate_budget(self) -> CokeyConfig:
        if self.keyframe_min_per_shot > self.keyframe_max_per_shot:
            raise ValueError("Minimum keyframes per shot exceeds maximum")
        if (
            self.fixed_budget is not None
            and not self.adaptive_budget
            and not self.keyframe_min_per_shot <= self.fixed_budget <= self.keyframe_max_per_shot
        ):
            raise ValueError("Fixed budget is outside configured per-shot limits")
        total_weight = (
            self.coverage_weight + self.quality_weight + self.time_weight + self.redundancy_weight
        )
        if total_weight <= 0:
            raise ValueError("At least one selection objective must have positive weight")
        return self

    @property
    def sha256(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


class CokeyShot(Contract):
    schema_version: Literal["coframe.cokey-shot/v1"] = "coframe.cokey-shot/v1"
    interval_id: str = Field(min_length=1)
    asset_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    detector_version: str = Field(min_length=1)
    detector_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    interval_kind: Literal["SHOT", "TRANSITION"]
    transition_type: Literal["FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"] | None = (
        None
    )
    start_frame_index: int = Field(ge=0)
    end_frame_index_exclusive: int = Field(ge=0)
    start_pts: int
    end_pts: int | None = None
    time_base_num: int = Field(gt=0)
    time_base_den: int = Field(gt=0)
    start_relative_time_us: int
    end_relative_time_us: int
    upstream_state: Literal["PROVISIONAL_SHOT_OUTPUT"] = "PROVISIONAL_SHOT_OUTPUT"
    uncertainty_flags: tuple[UncertaintyFlag, ...] = ()

    @model_validator(mode="after")
    def validate_interval(self) -> CokeyShot:
        if self.end_frame_index_exclusive <= self.start_frame_index:
            raise ValueError("CoKey shot interval must be non-empty")
        if self.end_relative_time_us <= self.start_relative_time_us:
            raise ValueError("CoKey shot relative interval must be positive")
        if self.interval_kind == "TRANSITION" and self.transition_type is None:
            raise ValueError("Transition interval requires a transition type")
        if self.interval_kind == "SHOT" and self.transition_type is not None:
            raise ValueError("Shot interval cannot carry a transition type")
        return self


class KeyframeQuality(Contract):
    state: Literal["PROVISIONAL", "FORMAL", "UNKNOWN"] = "PROVISIONAL"
    method_version: Literal["cokey-quality-proxy/v1", "coframe.coquality/v0.1.1"] = (
        "cokey-quality-proxy/v1"
    )
    blur_score: float | None = Field(default=None, ge=0, le=1)
    exposure_score: float | None = Field(default=None, ge=0, le=1)
    validity_score: float | None = Field(default=None, ge=0, le=1)
    boundary_risk: float | None = Field(default=None, ge=0, le=1)
    combined_score: float | None = Field(default=None, ge=0, le=1)


class FormalQualityReference(Contract):
    quality_window_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    algorithm_version: Literal["coframe.coquality/v0.1.1"] = "coframe.coquality/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN"]
    technical_quality_score: float | None = Field(default=None, ge=0, le=1)
    risk_flags: tuple[str, ...] = ()
    final_risk_reasons: tuple[str, ...] = ()
    invalid_interval_ids: tuple[str, ...] = ()
    risk_scope: Literal["NONE", "FINAL_INTERVAL"] = "NONE"
    selection_status: Literal[
        "RELIABLE_AVAILABLE",
        "RETAINED_WITH_RISK",
        "EVIDENCE_INSUFFICIENT",
    ] = "RELIABLE_AVAILABLE"
    quality_uncertainty_flags: tuple[str, ...] = ()
    uncertainty_interval_ids: tuple[str, ...] = ()
    selection_quality_score: float | None = Field(default=None, ge=0, le=1)
    window_start_us: int
    window_end_us: int

    @model_validator(mode="after")
    def validate_reference(self) -> FormalQualityReference:
        if self.window_end_us <= self.window_start_us:
            raise ValueError("Formal quality window must be non-empty")
        if self.state == "AVAILABLE" and self.technical_quality_score is None:
            raise ValueError("Available formal quality requires a technical score")
        if self.risk_scope == "FINAL_INTERVAL" and not self.final_risk_reasons:
            raise ValueError("Final-interval risk scope requires final risk evidence")
        if bool(self.final_risk_reasons) != bool(self.invalid_interval_ids):
            raise ValueError("Final risk reasons and interval IDs must be supplied together")
        return self


class CoverageEvidence(Contract):
    shot_content_coverage: float = Field(ge=0, le=1)
    shot_time_coverage: float = Field(ge=0, le=1)
    candidate_count: int = Field(ge=1)
    selected_time_us: int
    shot_duration_us: int = Field(gt=0)
    normalized_position: float = Field(ge=0, le=1)


class RedundancyEvidence(Contract):
    maximum_selected_similarity: float | None = Field(default=None, ge=0, le=1)
    mean_selected_similarity: float | None = Field(default=None, ge=0, le=1)
    minimum_selected_time_gap_us: int | None = Field(default=None, ge=0)


class BudgetInformation(Contract):
    per_shot_budget: int = Field(ge=0, le=5)
    selected_rank: int = Field(ge=1, le=5)
    global_budget: int = Field(ge=0)
    global_keyframes_used: int = Field(ge=0)


class Keyframe(Contract):
    schema_version: Literal["coframe.cokey-keyframe/v1"] = "coframe.cokey-keyframe/v1"
    keyframe_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    shot_interval_id: str
    frame: FrameIdentity
    rank: int = Field(ge=1, le=5)
    shot_budget: int = Field(ge=1, le=5)
    algorithm_version: Literal["coframe.cokey/v0.1.1"] = "coframe.cokey/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    selection_reason: tuple[SelectionReason, ...]
    representative_score: float = Field(ge=0, le=1)
    coverage_evidence: CoverageEvidence
    redundancy_evidence: RedundancyEvidence
    provisional_quality: KeyframeQuality
    formal_quality: FormalQualityReference | None = None
    budget_information: BudgetInformation
    uncertainty_flags: tuple[UncertaintyFlag, ...] = ()


class UncoveredShot(Contract):
    shot_interval_id: str
    reason: Literal[
        "GLOBAL_BUDGET_ZERO",
        "GLOBAL_BUDGET_EXHAUSTED",
        "NO_VALID_CANDIDATE",
        "NO_ORDINARY_SHOT_SEGMENT",
        "CANCELLED",
    ]
    detail: str
    uncertainty_flags: tuple[UncertaintyFlag, ...] = ()


class CokeyResult(Contract):
    schema_version: Literal["coframe.cokey-result/v1"] = "coframe.cokey-result/v1"
    state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "FAILED"]
    selection_method: str
    algorithm_version: Literal["coframe.cokey/v0.1.1"] = "coframe.cokey/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    upstream_state: Literal["PROVISIONAL_SHOT_OUTPUT"] = "PROVISIONAL_SHOT_OUTPUT"
    asset_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    global_budget: int = Field(ge=0)
    keyframes: tuple[Keyframe, ...]
    uncovered_shots: tuple[UncoveredShot, ...]
    candidate_frames: int = Field(ge=0)
    frames_processed: int = Field(ge=0)
    peak_candidates_current_shot: int = Field(ge=0, le=120)
    feature_cache_bytes_estimate: int = Field(ge=0)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_result(self) -> CokeyResult:
        if len(self.keyframes) > self.global_budget:
            raise ValueError("CoKey result exceeds global hard budget")
        if len({row.keyframe_id for row in self.keyframes}) != len(self.keyframes):
            raise ValueError("CoKey keyframe IDs must be unique")
        by_shot: dict[str, list[int]] = {}
        for row in self.keyframes:
            by_shot.setdefault(row.shot_interval_id, []).append(row.rank)
        if any(sorted(ranks) != list(range(1, len(ranks) + 1)) for ranks in by_shot.values()):
            raise ValueError("CoKey ranks must be contiguous within each shot")
        return self
