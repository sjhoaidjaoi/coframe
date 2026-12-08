"""Versioned read contracts for persisted Phase 03.6 multimodal analysis."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from coframe_contracts.media import ContractModel

AnalysisLifecycle = Literal["RUNNING", "SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED", "WITHDRAWN"]
AnalysisState = Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE", "FAILED"]


class AnalysisVersionSummary(ContractModel):
    schema_version: Literal["coframe.analysis-version-summary/v1"] = (
        "coframe.analysis-version-summary/v1"
    )
    run_id: UUID
    asset_id: UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int
    lifecycle: AnalysisLifecycle
    requested_modules: list[str]
    recipe_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    partial_reasons: list[str]
    created_at: datetime
    completed_at: datetime | None


class AnalysisAvailability(ContractModel):
    module: str
    state: AnalysisState
    reason_code: str | None
    algorithm_version: str
    cache_hit: bool
    feature_version_id: UUID


class AnalysisRunDetail(ContractModel):
    schema_version: Literal["coframe.analysis-run-detail/v2"] = "coframe.analysis-run-detail/v2"
    run: AnalysisVersionSummary
    modules: list[AnalysisAvailability]
    inactive_modules: list[AnalysisAvailability]
    metrics: dict[str, object]
    historical_metrics: dict[str, object]


class ShotPage(ContractModel):
    schema_version: Literal["coframe.analysis-shot-page/v1"] = "coframe.analysis-shot-page/v1"
    items: list[dict[str, object]]
    limit: int
    offset: int
    total: int


class KeyframePage(ContractModel):
    schema_version: Literal["coframe.analysis-keyframe-page/v1"] = (
        "coframe.analysis-keyframe-page/v1"
    )
    items: list[dict[str, object]]
    limit: int
    offset: int
    total: int


class QualityPage(ContractModel):
    schema_version: Literal["coframe.analysis-quality-page/v1"] = "coframe.analysis-quality-page/v1"
    items: list[dict[str, object]]
    limit: int
    offset: int
    total: int


class AudioStatus(ContractModel):
    schema_version: Literal["coframe.analysis-audio-status/v1"] = "coframe.analysis-audio-status/v1"
    state: AnalysisState
    reason_code: str | None
    audio_stream_index: int | None
    decoded_sample_count: int
    fingerprint_artifact_id: UUID | None
    fingerprint_sha256: str | None
    fingerprint_available: bool
    fingerprint_schema_version: str | None
    fingerprint_object_id: str | None
    fingerprint_count: int | None
    trusted_ranges: list[list[int]]
    metadata: dict[str, object]


class SemanticPage(ContractModel):
    schema_version: Literal["coframe.analysis-semantic-page/v1"] = (
        "coframe.analysis-semantic-page/v1"
    )
    items: list[dict[str, object]]
    transcripts: list[dict[str, object]]
    limit: int
    offset: int
    total: int


class AudioFingerprintEvidence(ContractModel):
    schema_version: Literal["coframe.audio-fingerprint-evidence/v1"] = (
        "coframe.audio-fingerprint-evidence/v1"
    )
    run_id: UUID
    asset_id: UUID
    feature_version_id: UUID
    artifact_id: UUID
    artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_version_for_object: str
    fingerprint: dict[str, object]


class FeatureBundle(ContractModel):
    """Versioned, authorization-checked input boundary for Phase 04."""

    schema_version: Literal["coframe.feature-bundle/v1"] = "coframe.feature-bundle/v1"
    run: AnalysisVersionSummary
    source_identity: dict[str, object]
    time_contract: dict[str, object]
    frames: list[dict[str, object]]
    shots: list[dict[str, object]]
    keyframes: list[dict[str, object]]
    quality_windows: list[dict[str, object]]
    audio_runs: list[dict[str, object]]
    audio_fingerprints: list[dict[str, object]]
    visual_features: list[dict[str, object]]
    semantic_features: list[dict[str, object]]
    transcripts: list[dict[str, object]]
    module_status: list[AnalysisAvailability]
    inactive_modules: list[AnalysisAvailability]
    uncertainties: list[str]
    authorization_snapshot: list[dict[str, object]]
    artifact_integrity: list[dict[str, object]]
    downstream_uses: dict[str, list[str]]


class FeatureModuleIdentity(ContractModel):
    module: str
    feature_version_id: UUID
    state: AnalysisState
    reason_code: str | None
    publication_state: str
    algorithm_version: str
    schema_version: str
    dependency_feature_version_ids: list[UUID]
    authorization_snapshot: list[dict[str, object]]


class FeatureBundleV2(ContractModel):
    """Additive diagnostics while preserving the frozen FeatureBundle/v1 shape."""

    schema_version: Literal["coframe.feature-bundle/v2"] = "coframe.feature-bundle/v2"
    run: AnalysisVersionSummary
    source_identity: dict[str, object]
    time_contract: dict[str, object]
    frames: list[dict[str, object]]
    shots: list[dict[str, object]]
    keyframes: list[dict[str, object]]
    quality_windows: list[dict[str, object]]
    quality_risk_intervals: list[dict[str, object]]
    uncertainty_intervals: list[dict[str, object]]
    no_keyframe_shots: list[dict[str, object]]
    audio_runs: list[dict[str, object]]
    audio_fingerprints: list[dict[str, object]]
    visual_features: list[dict[str, object]]
    semantic_features: list[dict[str, object]]
    transcripts: list[dict[str, object]]
    module_status: list[AnalysisAvailability]
    inactive_modules: list[AnalysisAvailability]
    module_identities: list[FeatureModuleIdentity]
    uncertainties: list[str]
    authorization_snapshot: list[dict[str, object]]
    artifact_integrity: list[dict[str, object]]
    downstream_uses: dict[str, list[str]]
    record_counts: dict[str, int]
    resource_limits: dict[str, int]
    truncated: Literal[False] = False
