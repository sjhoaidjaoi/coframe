"""Versioned pure-data contracts for cross-device CoAlign."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from shot_baselines.contracts import Contract, WireTime

AlignmentStatus = Literal[
    "EXACT_SYNC",
    "OFFSET_ONLY",
    "DRIFT_INSUFFICIENT",
    "EVENT_ONLY",
    "AMBIGUOUS",
    "NO_MATCH",
    "FEATURE_UNAVAILABLE",
    "AUTHORIZATION_INSUFFICIENT",
    "UNKNOWN",
]
EvidenceKind = Literal["AUDIO_HASH", "VISUAL_GEOMETRY", "SEMANTIC", "METADATA", "USER"]


class CoAlignConfig(Contract):
    schema_version: Literal["coframe.coalign-config/v1"] = "coframe.coalign-config/v1"
    max_assets: int = Field(default=10, ge=2, le=32)
    max_candidate_pairs: int = Field(default=45, ge=1, le=496)
    max_evidence_per_pair: int = Field(default=240, ge=1, le=2000)
    visual_min_time_points: int = Field(default=3, ge=3, le=100)
    visual_min_time_span_us: int = Field(default=400_000, ge=1)
    visual_agreement_tolerance_us: int = Field(default=220_000, ge=20_000)
    audio_visual_agreement_us: int = Field(default=250_000, ge=20_000)
    event_only_semantic_threshold: float = Field(default=0.80, ge=0, le=1)
    robust_huber_delta_us: int = Field(default=180_000, ge=10_000)
    edge_reject_threshold_us: int = Field(default=350_000, ge=50_000)
    cycle_reject_threshold_us: int = Field(default=300_000, ge=20_000)
    irls_iterations: int = Field(default=12, ge=1, le=100)
    irls_tolerance_us: float = Field(default=1.0, gt=0)
    max_edge_rebuilds: int = Field(default=3, ge=1, le=8)
    drift_min_time_span_us: int = Field(default=20_000_000, ge=1_000_000)
    drift_min_time_clusters: int = Field(default=4, ge=3, le=20)
    drift_min_points_per_asset: int = Field(default=6, ge=4, le=100)
    drift_condition_max: float = Field(default=250.0, gt=1)
    translation_uncertainty_floor_us: int = Field(default=20_000, ge=1)
    minimum_exact_evidence_weight: float = Field(default=0.55, ge=0, le=1)
    minimum_exact_independent_points: int = Field(default=2, ge=2, le=100)
    minimum_exact_modalities: int = Field(default=2, ge=2, le=8)
    edge_identification_margin: float = Field(default=0.12, gt=0, le=1)
    edge_identification_ratio: float = Field(default=1.20, gt=1, le=5)
    affine_min_residual_improvement_us: int = Field(default=20_000, ge=1)
    affine_min_rate_delta: float = Field(default=0.00001, gt=0, le=0.01)

    @property
    def sha256(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        return hashlib.sha256(payload).hexdigest()


class CoAlignAsset(Contract):
    schema_version: Literal["coframe.coalign-asset/v1"] = "coframe.coalign-asset/v1"
    asset_id: str = Field(min_length=1, max_length=200)
    analysis_run_id: str | None = Field(default=None, max_length=200)
    feature_bundle_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stream_index: int = Field(ge=0)
    duration_us: int = Field(gt=0)
    time_base_num: int = Field(gt=0)
    time_base_den: int = Field(gt=0)
    first_pts: int
    first_relative_time_us: int
    last_relative_time_us: int
    audio_state: Literal["AVAILABLE", "PARTIAL", "UNAVAILABLE", "UNKNOWN", "FAILED"]
    visual_state: Literal["AVAILABLE", "PARTIAL", "UNAVAILABLE", "UNKNOWN", "FAILED"]
    authorization_identity: list[str] = Field(default_factory=list)


class EvidencePoint(Contract):
    kind: EvidenceKind
    left_time_us: WireTime
    right_time_us: WireTime
    weight: float = Field(gt=0, le=1)
    score_raw: float = Field(ge=0, le=1)
    producer_version: str = Field(min_length=1, max_length=100)
    detail: dict[str, object] = Field(default_factory=dict)

    @property
    def canonical_delta_us(self) -> int:
        """D_ij = tau_i - tau_j for canonical asset order i < j."""

        return self.left_time_us - self.right_time_us


class PairEvidence(Contract):
    schema_version: Literal["coframe.coalign-pair-evidence/v1"] = "coframe.coalign-pair-evidence/v1"
    asset_a_id: str
    asset_b_id: str
    status: AlignmentStatus
    offset_us: int | None = None
    uncertainty_us: int | None = Field(default=None, ge=0)
    score_raw: float = Field(ge=0, le=1)
    evidence: tuple[EvidencePoint, ...] = ()
    support_count: int = Field(ge=0)
    time_span_us: int = Field(ge=0)
    time_cluster_count: int = Field(ge=0)
    corroborating_modalities: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_status(self) -> PairEvidence:
        if self.status not in {"EXACT_SYNC", "OFFSET_ONLY", "DRIFT_INSUFFICIENT"} and (
            self.offset_us is not None or self.uncertainty_us is not None
        ):
            raise ValueError("Non-exact pair evidence cannot expose a timing offset")
        if self.status in {"EXACT_SYNC", "OFFSET_ONLY", "DRIFT_INSUFFICIENT"} and (
            self.offset_us is None or not self.evidence
        ):
            raise ValueError("Timing evidence requires offset and supporting evidence")
        return self


class TimeTransform(Contract):
    asset_id: str
    component_id: str
    reference_asset_id: str
    model_type: Literal["TRANSLATION", "AFFINE"]
    a_num: int = Field(gt=0)
    a_den: int = Field(gt=0)
    b_us: int
    valid_source_start_us: int
    valid_source_end_us: int
    evidence_start_us: int
    evidence_end_us: int
    uncertainty_us: int = Field(ge=0)
    status: AlignmentStatus
    reasons: tuple[str, ...] = ()

    @property
    def rate(self) -> float:
        return self.a_num / self.a_den

    def map_us(self, source_us: int) -> int:
        return rational_round_us(source_us, self.a_num, self.a_den) + self.b_us


def rational_round_us(value: int, numerator: int, denominator: int) -> int:
    """Round a rational microsecond value deterministically, half away from zero."""

    if denominator <= 0:
        raise ValueError("Time-transform denominator must be positive")
    product = int(value) * int(numerator)
    magnitude, remainder = divmod(abs(product), denominator)
    if 2 * remainder >= denominator:
        magnitude += 1
    return magnitude if product >= 0 else -magnitude


class AlignmentEdge(Contract):
    asset_a_id: str
    asset_b_id: str
    status: Literal["ACCEPTED", "SUSPENDED", "REJECTED", "EVENT_ONLY"]
    delta_us: int | None
    weight: float = Field(gt=0, le=1)
    uncertainty_us: int = Field(ge=0)
    residual_us: int | None
    reasons: tuple[str, ...] = ()


class AlignmentComponent(Contract):
    component_id: str
    reference_asset_id: str
    asset_ids: tuple[str, ...]
    model_type: Literal["TRANSLATION", "AFFINE"]
    max_cycle_residual_us: int = Field(ge=0)
    median_abs_residual_us: int = Field(ge=0)
    transforms: tuple[TimeTransform, ...]
    reasons: tuple[str, ...] = ()


class AlignmentResult(Contract):
    schema_version: Literal["coframe.coalign-result/v1"] = "coframe.coalign-result/v1"
    algorithm_version: Literal["coframe.coalign/v0.1.1"] = "coframe.coalign/v0.1.1"
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    assets: tuple[CoAlignAsset, ...]
    pair_matches: tuple[PairEvidence, ...]
    edges: tuple[AlignmentEdge, ...]
    components: tuple[AlignmentComponent, ...]
    rejected_pairs: tuple[PairEvidence, ...] = ()
    global_iterations: int = Field(ge=0)
    warnings: tuple[str, ...] = ()
    unaligned_assets: tuple[str, ...] = ()


__all__ = [
    "AlignmentComponent",
    "AlignmentEdge",
    "AlignmentResult",
    "AlignmentStatus",
    "CoAlignAsset",
    "CoAlignConfig",
    "EvidencePoint",
    "PairEvidence",
    "TimeTransform",
    "rational_round_us",
]
