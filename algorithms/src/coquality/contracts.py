"""Versioned pure-data contracts for CoQuality."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from shot_baselines.contracts import Contract

SHA256 = str
QualityState = Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE"]
ComponentName = Literal[
    "sharpness",
    "exposure",
    "motion_stability",
    "freeze_evidence",
    "occlusion_safety",
    "visual_information",
]
RiskReason = Literal[
    "BLUR_SUSPECTED",
    "BLACK_SCREEN",
    "UNDER_EXPOSED",
    "OVER_EXPOSED",
    "MOTION_UNSTABLE",
    "FREEZE_SUSPECTED",
    "OCCLUSION_SUSPECTED",
    "TRANSITION_RISK",
    "LOW_INFORMATION",
]
UncertaintyFlag = Literal[
    "UPSTREAM_UNCERTAIN_NEAR_BOUNDARY",
    "SHORT_INTERVAL",
    "TRANSITION_INTERVAL",
    "BOUNDARY_GUARD_APPLIED",
    "CANDIDATE_LIMIT_REACHED",
    "LOW_TEXTURE_CONTRAST_UNKNOWN",
    "OPTICAL_FLOW_INSUFFICIENT",
    "FAST_MOTION_AMBIGUOUS",
    "INTENTIONAL_DARK_OR_STATIC_UNVERIFIED",
]

COMPONENT_WEIGHTS: dict[ComponentName, float] = {
    "sharpness": 0.28,
    "exposure": 0.24,
    "motion_stability": 0.24,
    "freeze_evidence": 0.10,
    "occlusion_safety": 0.09,
    "visual_information": 0.05,
}


class CoQualityConfig(Contract):
    schema_version: Literal["coframe.coquality-config/v1"] = "coframe.coquality-config/v1"
    window_ms: int = Field(default=500, ge=200, le=2000)
    hop_ms: int = Field(default=250, ge=100, le=1000)
    min_window_frames: int = Field(default=2, ge=1, le=120)
    analysis_long_edge: int = Field(default=256, ge=128, le=256)
    motion_long_edge: int = Field(default=128, ge=64, le=192)
    max_motion_corners: int = Field(default=300, ge=20, le=300)
    min_motion_inliers: int = Field(default=8, ge=4, le=100)
    optical_flow_max_error: float = Field(default=20.0, gt=0, le=100)
    fast_motion_fraction: float = Field(default=0.22, gt=0, le=1)
    low_texture_threshold: float = Field(default=0.018, ge=0, le=0.2)
    sharpness_scale: float = Field(default=0.0008, gt=0, le=0.1)
    motion_jitter_scale: float = Field(default=15.0, gt=0, le=5000)
    repeat_delta_threshold: float = Field(default=0.0025, ge=0, le=0.1)
    risk_enter: float = Field(default=0.72, ge=0, le=1)
    risk_exit: float = Field(default=0.45, ge=0, le=1)
    risk_exit_windows: int = Field(default=2, ge=1, le=10)
    min_risk_duration_ms: int = Field(default=500, ge=0, le=10000)
    freeze_min_duration_ms: int = Field(default=1800, ge=0, le=30000)
    merge_gap_ms: int = Field(default=300, ge=0, le=2000)
    black_luma: float = Field(default=0.035, ge=0, le=0.2)
    severe_dark_fraction: float = Field(default=0.985, ge=0.5, le=1)
    severe_bright_fraction: float = Field(default=0.985, ge=0.5, le=1)
    dominant_flat_fraction: float = Field(default=0.94, ge=0.5, le=1)
    minimum_usable_coverage: float = Field(default=0.50, ge=0, le=1)
    motion_enabled: bool = True
    missing_component_policy: Literal["EXCLUDE", "NEUTRAL_0_5"] = "EXCLUDE"

    @model_validator(mode="after")
    def validate_temporal_settings(self) -> CoQualityConfig:
        if self.hop_ms > self.window_ms:
            raise ValueError("CoQuality hop must not exceed window")
        if self.risk_exit > self.risk_enter:
            raise ValueError("CoQuality exit threshold must not exceed enter threshold")
        if sum(COMPONENT_WEIGHTS.values()) <= 0:
            raise ValueError("CoQuality component weights must be positive")
        return self

    @property
    def sha256(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


class QualityComponent(Contract):
    unit: Literal["ratio", "score", "pixels", "count", "degrees", "microseconds"]
    method: str = Field(min_length=1)
    raw: float | None = None
    normalized: float | None = Field(default=None, ge=0, le=1)
    state: QualityState
    reliability: float = Field(ge=0, le=1)
    detail_code: str | None = None

    @model_validator(mode="after")
    def validate_availability(self) -> QualityComponent:
        if self.state in ("AVAILABLE", "PARTIAL") and self.normalized is None:
            raise ValueError("Available quality component requires a normalized value")
        if self.state in ("UNKNOWN", "UNAVAILABLE") and self.normalized is not None:
            raise ValueError("Unavailable quality component cannot carry a normalized score")
        return self


class QualityWindow(Contract):
    schema_version: Literal["coframe.quality-window/v1"] = "coframe.quality-window/v1"
    quality_window_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    asset_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    algorithm_version: Literal["coframe.coquality/v0.1.1"] = "coframe.coquality/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    start_us: int
    end_us: int
    shot_interval_id: str
    interval_kind: Literal["SHOT", "TRANSITION"]
    start_frame_index: int = Field(ge=0)
    end_frame_index_exclusive: int = Field(ge=1)
    sample_count: int = Field(ge=0)
    coverage: float = Field(ge=0, le=1)
    state: QualityState
    components: dict[ComponentName, QualityComponent]
    technical_quality_score: float | None = Field(default=None, ge=0, le=1)
    risk_flags: tuple[RiskReason, ...] = ()
    risk_indicators: dict[RiskReason, float]
    uncertainty_flags: tuple[UncertaintyFlag, ...] = ()
    evidence_codes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_window(self) -> QualityWindow:
        if self.end_us <= self.start_us:
            raise ValueError("QualityWindow must be non-empty")
        if self.end_frame_index_exclusive <= self.start_frame_index:
            raise ValueError("QualityWindow must contain a positive frame span")
        if self.state == "UNKNOWN" and self.technical_quality_score is not None:
            raise ValueError("Unknown quality window cannot carry an aggregate score")
        if any(not 0 <= value <= 1 for value in self.risk_indicators.values()):
            raise ValueError("Risk indicators must be in [0,1]")
        return self


class InvalidInterval(Contract):
    schema_version: Literal["coframe.invalid-interval/v1"] = "coframe.invalid-interval/v1"
    invalid_interval_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    asset_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    algorithm_version: Literal["coframe.coquality/v0.1.1"] = "coframe.coquality/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    start_us: int
    end_us: int
    shot_interval_id: str
    reason: RiskReason
    supporting_window_ids: tuple[str, ...]
    severity: float = Field(ge=0, le=1)
    disposition: Literal["SUSPECTED"] = "SUSPECTED"
    uncertainty_flags: tuple[UncertaintyFlag, ...] = ()

    @model_validator(mode="after")
    def validate_interval(self) -> InvalidInterval:
        if self.end_us <= self.start_us:
            raise ValueError("InvalidInterval must be non-empty")
        if not self.supporting_window_ids:
            raise ValueError("InvalidInterval requires supporting windows")
        return self


class UncertaintyInterval(Contract):
    schema_version: Literal["coframe.quality-uncertainty/v1"] = "coframe.quality-uncertainty/v1"
    uncertainty_interval_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    asset_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    algorithm_version: Literal["coframe.coquality/v0.1.1"] = "coframe.coquality/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    start_us: int
    end_us: int
    shot_interval_id: str
    supporting_window_ids: tuple[str, ...]
    reason_codes: tuple[str, ...]

    @model_validator(mode="after")
    def validate_interval(self) -> UncertaintyInterval:
        if self.end_us <= self.start_us:
            raise ValueError("UncertaintyInterval must be non-empty")
        return self


class CoQualityResult(Contract):
    schema_version: Literal["coframe.coquality-result/v1"] = "coframe.coquality-result/v1"
    state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "FAILED"]
    asset_id: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    algorithm_version: Literal["coframe.coquality/v0.1.1"] = "coframe.coquality/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    windows: tuple[QualityWindow, ...]
    invalid_intervals: tuple[InvalidInterval, ...]
    uncertainty_intervals: tuple[UncertaintyInterval, ...]
    frames_processed: int = Field(ge=0)
    unknown_window_count: int = Field(ge=0)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_result(self) -> CoQualityResult:
        if len({row.quality_window_id for row in self.windows}) != len(self.windows):
            raise ValueError("QualityWindow IDs must be unique")
        if len({row.invalid_interval_id for row in self.invalid_intervals}) != len(
            self.invalid_intervals
        ):
            raise ValueError("InvalidInterval IDs must be unique")
        if self.frames_processed and not self.windows:
            raise ValueError("Processed frames must produce quality windows")
        return self


__all__ = [
    "COMPONENT_WEIGHTS",
    "CoQualityConfig",
    "CoQualityResult",
    "ComponentName",
    "InvalidInterval",
    "QualityComponent",
    "QualityWindow",
    "RiskReason",
    "UncertaintyFlag",
    "UncertaintyInterval",
]
