"""CoSense versioned local evidence and model identity."""

from __future__ import annotations

from math import isclose
from typing import Literal

from pydantic import Field, model_validator

from cokey.contracts import FormalQualityReference
from shot_baselines.contracts import SHA256, AssetID, Contract, FrameIdentity, ImageInfo, WireTime

Availability = Literal["AVAILABLE", "PARTIAL", "UNAVAILABLE", "BLOCKED", "FAILED"]
Variant = Literal["IMAGE_EMBEDDING", "SCENE_LABELS", "ASR_TRANSCRIPT", "USER_SUBJECT_LABEL"]


class VisualFeature(Contract):
    schema_version: Literal["coframe.visual-feature/v1"] = "coframe.visual-feature/v1"
    algorithm_version: Literal["coframe.cosense/v0.1"] = "coframe.cosense/v0.1"
    keyframe_id: SHA256
    frame: FrameIdentity
    coordinate_transform_id: SHA256
    image: ImageInfo
    state: Literal["AVAILABLE", "PARTIAL"]
    config_sha256: SHA256
    quality: FormalQualityReference | None
    uncertainty: tuple[str, ...]
    pixel_sha256: SHA256
    phash: str = Field(pattern=r"^[a-f0-9]{16}$")
    hsv_histogram: tuple[float, ...] = Field(min_length=256, max_length=256)
    luma_mean: float = Field(ge=0, le=1)
    luma_std: float = Field(ge=0, le=1)
    edge_mean: float = Field(ge=0, le=1)
    orb_points: tuple[tuple[float, float], ...] = Field(max_length=500)
    orb_descriptors: tuple[str, ...] = Field(max_length=500)
    descriptor_kind: Literal["ORB_UINT8_32"] = "ORB_UINT8_32"

    @model_validator(mode="after")
    def validate_features(self) -> VisualFeature:
        if any(value < 0 for value in self.hsv_histogram) or not isclose(
            sum(self.hsv_histogram), 1.0, abs_tol=1e-6
        ):
            raise ValueError("HSV histogram must be nonnegative and L1 normalized")
        if len(self.orb_points) != len(self.orb_descriptors):
            raise ValueError("ORB points and descriptors must be paired")
        if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in self.orb_points):
            raise ValueError("ORB coordinates must be in the normalized display space")
        for descriptor in self.orb_descriptors:
            if len(descriptor) != 64 or any(
                value not in "0123456789abcdef" for value in descriptor
            ):
                raise ValueError("ORB descriptor must encode exactly 32 uint8 elements")
        if not self.orb_descriptors and self.state == "AVAILABLE":
            raise ValueError("An empty ORB branch must be explicitly partial")
        return self


class ModelIdentity(Contract):
    name: str = Field(min_length=1, max_length=160)
    version: str = Field(min_length=1, max_length=80)
    weight_sha256: SHA256
    preprocessing_version: str = Field(min_length=1)
    license_id: str = Field(min_length=1)


class SemanticLabel(Contract):
    class_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    language: str = Field(pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
    score: float | None = None


class TranscriptSegment(Contract):
    clock_run_id: SHA256
    start_us: WireTime
    end_us: WireTime
    text: str = Field(min_length=1, max_length=4096)
    timestamp_granularity: Literal["SEGMENT", "PCM_WINDOW"]

    @model_validator(mode="after")
    def validate_interval(self) -> TranscriptSegment:
        if self.start_us >= self.end_us or not self.text.strip():
            raise ValueError("Transcript requires a non-empty time span and text")
        return self


class SemanticFeature(Contract):
    schema_version: Literal["coframe.semantic-feature/v1"] = "coframe.semantic-feature/v1"
    variant: Variant
    state: Availability
    reason: str | None = None
    asset_id: AssetID
    source_sha256: SHA256
    frame: FrameIdentity | None = None
    quality: FormalQualityReference | None = None
    model: ModelIdentity | None = None
    language: str | None = Field(default=None, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
    dimension: int | None = Field(default=None, gt=0, le=4096)
    normalization: Literal["L2", "NONE"] | None = None
    score_type: Literal["MODEL_LOGIT", "USER_LABEL"] | None = None
    label_source: str | None = None
    embedding: tuple[float, ...] = Field(default=(), max_length=4096)
    labels: tuple[SemanticLabel, ...] = Field(default=(), max_length=32)
    segments: tuple[TranscriptSegment, ...] = ()
    authorization_ref: str | None = None

    @model_validator(mode="after")
    def validate_payload(self) -> SemanticFeature:
        if self.frame is not None and (
            self.frame.asset_id != self.asset_id or self.frame.source_sha256 != self.source_sha256
        ):
            raise ValueError("Semantic frame source mismatch")
        if self.state not in {"AVAILABLE", "PARTIAL"} and (
            self.embedding or self.labels or self.segments
        ):
            raise ValueError("Unavailable semantic evidence cannot contain payloads")
        if self.state != "AVAILABLE" and not self.reason:
            raise ValueError("A reason is required for degraded semantic evidence")
        if self.variant in {"IMAGE_EMBEDDING", "SCENE_LABELS"} and self.frame is None:
            raise ValueError("Visual semantics require source frame identity")
        if self.embedding and (
            self.variant != "IMAGE_EMBEDDING"
            or self.model is None
            or self.dimension != len(self.embedding)
            or self.normalization != "L2"
            or not isclose(sum(value * value for value in self.embedding), 1, abs_tol=1e-5)
        ):
            raise ValueError("Embedding model, dimensions or normalization are incompatible")
        if self.labels and (
            not self.label_source
            or (
                self.variant == "SCENE_LABELS"
                and (
                    self.model is None
                    or self.score_type != "MODEL_LOGIT"
                    or self.dimension is None
                    or any(label.score is None for label in self.labels)
                )
            )
            or (
                self.variant == "USER_SUBJECT_LABEL"
                and (
                    not self.authorization_ref
                    or self.score_type != "USER_LABEL"
                    or any(label.score is not None for label in self.labels)
                )
            )
            or self.variant not in {"SCENE_LABELS", "USER_SUBJECT_LABEL"}
        ):
            raise ValueError("Label source, scoring or authorization is missing")
        if self.segments and (
            self.variant != "ASR_TRANSCRIPT"
            or self.model is None
            or not self.language
            or not self.authorization_ref
            or self.frame is not None
            or any(
                a.end_us > b.start_us
                for a, b in zip(self.segments, self.segments[1:], strict=False)
            )
        ):
            raise ValueError("Transcript requires distinct ordered intervals and ASR authorization")
        if self.state == "AVAILABLE" and not (self.embedding or self.labels or self.segments):
            raise ValueError("Available semantic feature requires a payload")
        return self


def embedding_similarity(left: SemanticFeature, right: SemanticFeature) -> float:
    if (
        not left.embedding
        or not right.embedding
        or left.model != right.model
        or left.dimension != right.dimension
        or left.normalization != right.normalization
    ):
        raise ValueError("Incompatible image embeddings")
    return max(
        -1.0, min(1.0, sum(a * b for a, b in zip(left.embedding, right.embedding, strict=True)))
    )


def user_subject_feature(
    frame: FrameIdentity,
    labels: tuple[SemanticLabel, ...],
    *,
    authorization_ref: str | None,
    quality: FormalQualityReference | None = None,
) -> SemanticFeature:
    """Associate only labels supplied by the authorized project input."""

    authorized = bool(authorization_ref and authorization_ref.strip())
    subject_state: Availability = (
        ("AVAILABLE" if labels else "UNAVAILABLE") if authorized else "BLOCKED"
    )
    reason = (
        "SUBJECT_LABEL_PURPOSE_NOT_AUTHORIZED"
        if not authorized
        else ("NO_PROVIDED_SUBJECT_LABELS" if not labels else None)
    )
    return SemanticFeature(
        variant="USER_SUBJECT_LABEL",
        state=subject_state,
        reason=reason,
        labels=labels if authorized else (),
        score_type="USER_LABEL",
        label_source="AUTHORIZED_PROJECT_LABELS/v1",
        authorization_ref=authorization_ref if authorized else None,
        asset_id=frame.asset_id,
        source_sha256=frame.source_sha256,
        frame=frame,
        quality=quality,
    )
