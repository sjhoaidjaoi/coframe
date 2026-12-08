"""Validated data contracts for the CoShot Phase 03.1.0 dataset."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")

RightsStatus = Literal["ACCEPTED", "PENDING_REVIEW", "REJECTED"]
SampleClass = Literal[
    "PUBLIC_REAL",
    "PUBLIC_ANIMATION",
    "PUBLIC_VISUALIZATION",
    "AUTHORIZED_REAL",
    "SYNTHETIC",
    "DERIVED",
]
DownloadStatus = Literal[
    "EXISTING",
    "DOWNLOADED",
    "FAILED",
    "SKIPPED",
    "PENDING",
]
OriginalStatus = Literal[
    "OWNER_CONFIRMED_ORIGINAL",
    "EXTERNAL_ORIGINAL",
    "KNOWN_DERIVED",
    "UNKNOWN",
]
SplitName = Literal["train", "validation", "blind_test", "quarantine"]
BoundaryType = Literal[
    "HARD_CUT",
    "FADE_IN",
    "FADE_OUT",
    "DISSOLVE",
    "WIPE",
    "OTHER_GRADUAL",
    "CONTINUOUS",
    "FLASH_NEGATIVE",
    "MOTION_NEGATIVE",
    "OCCLUSION_NEGATIVE",
    "EXPOSURE_NEGATIVE",
    "UNCERTAIN",
]
AnnotationStatus = Literal[
    "NOT_STARTED",
    "IN_PROGRESS",
    "COMPLETE",
    "NEEDS_ARBITRATION",
]
AssetAnnotationStatus = Literal["IN_PROGRESS", "COMPLETE", "NEEDS_ARBITRATION"]
AnnotationRole = Literal["PRIMARY", "SECONDARY", "ARBITRATION", "SYNTHETIC_REFERENCE"]


class StrictModel(BaseModel):
    """Base contract that rejects unknown fields."""

    model_config = ConfigDict(extra="forbid")


class TimeBase(StrictModel):
    num: Annotated[int, Field(gt=0)]
    den: Annotated[int, Field(gt=0)]


class PublicSource(StrictModel):
    """A public source work whose rights were reviewed before download."""

    source_work_id: str = Field(min_length=1, max_length=160)
    asset_id: str = Field(pattern=SAFE_ID_PATTERN.pattern)
    title: str = Field(min_length=1, max_length=300)
    author: str = Field(min_length=1, max_length=300)
    source_site: str = Field(min_length=1, max_length=100)
    source_page_url: str = Field(pattern=r"^https://")
    download_url: str = Field(pattern=r"^https://")
    license: str = Field(min_length=1, max_length=80)
    license_url: str = Field(min_length=1, max_length=1000)
    attribution: str = Field(min_length=1, max_length=500)
    attribution_required: bool
    rights_status: RightsStatus
    rights_notes: list[str] = Field(default_factory=list)
    content_tags: list[str] = Field(default_factory=list)
    sample_class: Literal["PUBLIC_REAL", "PUBLIC_ANIMATION"]
    reviewed_at_utc: datetime
    source_metadata_size_bytes: Annotated[int, Field(ge=0)] | None = None
    source_metadata_sha1: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    output_filename: str = Field(min_length=1, max_length=180)

    @field_validator("output_filename")
    @classmethod
    def validate_output_filename(cls, value: str) -> str:
        if "/" in value or "\\" in value or value in {".", ".."} or "\x00" in value:
            raise ValueError("output_filename must be a plain filename")
        normalized = value.lower()
        if not normalized.endswith((".mp4", ".mov", ".webm", ".mkv")):
            raise ValueError("output_filename must use a reviewed video extension")
        return value

    @model_validator(mode="after")
    def accepted_sources_require_rights(self) -> PublicSource:
        if self.rights_status == "ACCEPTED":
            if not self.license_url or not self.source_page_url:
                raise ValueError("Accepted public sources require license and source URLs")
            if self.attribution_required and not self.attribution:
                raise ValueError("Attribution is required for this source")
        return self


class PublicSourceConfig(StrictModel):
    schema_version: Literal["coframe.shot-public-sources/v1"]
    dataset_version: str = Field(min_length=1, max_length=80)
    reviewed_at_utc: datetime
    sources: list[PublicSource] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_sources(self) -> PublicSourceConfig:
        asset_ids = [item.asset_id for item in self.sources]
        output_names = [item.output_filename.casefold() for item in self.sources]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("public source asset_id values must be unique")
        if len(output_names) != len(set(output_names)):
            raise ValueError("public source output_filename values must be unique")
        return self


class DatasetAsset(StrictModel):
    schema_version: Literal["coframe.shot-dataset/v1"] = "coframe.shot-dataset/v1"
    asset_id: str = Field(pattern=SAFE_ID_PATTERN.pattern)
    source_work_id: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=300)
    author: str = Field(min_length=1, max_length=300)
    source_page_url: str
    download_url: str | None = None
    license: str = Field(min_length=1, max_length=120)
    license_url: str = Field(min_length=1, max_length=1000)
    attribution: str = Field(min_length=1, max_length=500)
    acquisition_time_utc: datetime
    original_filename: str = Field(min_length=1, max_length=180)
    relative_path: str = Field(min_length=1, max_length=240)
    file_size: Annotated[int, Field(ge=0)]
    sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    download_status: DownloadStatus
    rights_status: RightsStatus
    sample_class: SampleClass
    original_status: OriginalStatus
    source_selector: Literal[
        "SELF_AUTHORIZED_ROOT",
        "PUBLIC_EXISTING_ROOT",
        "DATASET_PUBLIC",
        "DATASET_SYNTHETIC",
    ]
    device_id: str | None = Field(default=None, max_length=80)
    derived_from: str | None = Field(default=None, max_length=160)
    alias_count: Annotated[int, Field(ge=1)] = 1
    content_tags: list[str] = Field(default_factory=list)
    rights_notes: list[str] = Field(default_factory=list)

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        if (
            value.startswith(("/", "\\"))
            or re.match(r"^[A-Za-z]:", value)
            or ".." in value.replace("\\", "/").split("/")
            or "\x00" in value
        ):
            raise ValueError("relative_path must remain inside the selected media root")
        return value.replace("\\", "/")

    @model_validator(mode="after")
    def validate_class_rights(self) -> DatasetAsset:
        if (
            self.sample_class
            in {
                "AUTHORIZED_REAL",
                "PUBLIC_REAL",
                "PUBLIC_ANIMATION",
                "PUBLIC_VISUALIZATION",
            }
            and self.rights_status != "ACCEPTED"
        ):
            raise ValueError("Formal real or animation assets must have accepted rights")
        if self.sample_class == "AUTHORIZED_REAL":
            if self.original_status != "OWNER_CONFIRMED_ORIGINAL":
                raise ValueError("Authorized real assets require owner-confirmed originals")
            if not self.device_id:
                raise ValueError("Authorized real assets require an anonymous device ID")
        if self.sample_class == "DERIVED" and not self.derived_from:
            raise ValueError("Derived assets require derived_from")
        return self


class DatasetManifest(StrictModel):
    schema_version: Literal["coframe.shot-dataset-manifest/v1"]
    dataset_version: str = Field(min_length=1, max_length=80)
    generated_at_utc: datetime
    assets: list[DatasetAsset]

    @model_validator(mode="after")
    def validate_unique_assets(self) -> DatasetManifest:
        asset_ids = [item.asset_id for item in self.assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("asset_id values must be unique")
        return self


class LicenseRegistryRecord(StrictModel):
    asset_id: str = Field(pattern=SAFE_ID_PATTERN.pattern)
    source_work_id: str
    title: str
    author: str
    source_page_url: str
    license: str
    license_url: str
    attribution: str
    rights_status: RightsStatus
    review_notes: list[str] = Field(default_factory=list)
    reviewed_at_utc: datetime


class LicenseRegistry(StrictModel):
    schema_version: Literal["coframe.shot-license-registry/v1"]
    dataset_version: str
    generated_at_utc: datetime
    records: list[LicenseRegistryRecord]


class SourceRegistryRecord(StrictModel):
    source_work_id: str
    title: str
    author: str
    source_site: str
    source_page_url: str
    license: str
    rights_status: RightsStatus
    asset_ids: list[str]
    original_source_group: str


class SourceRegistry(StrictModel):
    schema_version: Literal["coframe.shot-source-registry/v1"]
    generated_at_utc: datetime
    sources: list[SourceRegistryRecord]


class PendingLicenseReview(StrictModel):
    schema_version: Literal["coframe.shot-pending-license-review/v1"]
    generated_at_utc: datetime
    items: list[dict[str, object]]


class FrameTiming(StrictModel):
    cadence: Literal["CFR", "VFR", "UNKNOWN"]
    frame_count: Annotated[int, Field(ge=0)]
    # v1 probe records predate per-row PTS coverage and load with unknown coverage.
    missing_pts_count: Annotated[int, Field(ge=0)] | None = None
    invalid_pts_count: Annotated[int, Field(ge=0)] | None = None
    first_pts: int | None
    last_pts: int | None
    median_interval_ticks: float | None
    min_interval_ticks: int | None
    max_interval_ticks: int | None
    duplicate_pts_count: Annotated[int, Field(ge=0)]
    non_monotonic_count: Annotated[int, Field(ge=0)]
    first_frame_pts_seconds: float | None
    last_frame_pts_seconds: float | None


class ProbeRecord(StrictModel):
    schema_version: Literal["coframe.shot-probe/v1", "coframe.shot-probe/v2"]
    asset_id: str
    sample_class: SampleClass
    relative_path: str
    size_bytes: Annotated[int, Field(ge=0)]
    sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    container: str
    duration_us: int | None
    video_codec: str
    width: int
    height: int
    display_width: int
    display_height: int
    rotation_degrees: float
    sar: str
    time_base: TimeBase
    frame_rate: str
    audio_stream_count: Annotated[int, Field(ge=0)]
    audio_codecs: list[str]
    timing: FrameTiming
    video_full_decode: bool
    audio_full_decode: Literal["PASS", "FAIL", "NOT_APPLICABLE"]
    hash_unchanged: bool
    ffmpeg_version: str
    ffprobe_version: str


class FrameIndexRecord(StrictModel):
    schema_version: Literal["coframe.frame-index/v1"] = "coframe.frame-index/v1"
    asset_id: str
    source_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    stream_index: Annotated[int, Field(ge=0)]
    frame_index: Annotated[int, Field(ge=0)]
    pts: int
    best_effort_timestamp: int | None
    time_base_num: Annotated[int, Field(gt=0)]
    time_base_den: Annotated[int, Field(gt=0)]
    presentation_time: str
    presentation_time_us: int
    relative_time: str
    relative_time_us: int
    duration_pts: int | None
    duration_us: int | None
    key_frame: bool
    picture_type: str | None
    timestamp_provenance: Literal["SOURCE_PTS"]


class FrameIndexSummary(StrictModel):
    schema_version: Literal["coframe.frame-index-summary/v1"]
    asset_id: str
    source_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    stream_index: Annotated[int, Field(ge=0)]
    frame_count: Annotated[int, Field(gt=0)]
    first_pts: int
    last_pts: int
    time_base_num: Annotated[int, Field(gt=0)]
    time_base_den: Annotated[int, Field(gt=0)]
    index_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    generated_at_utc: datetime
    ffprobe_version: str


class HashRecord(StrictModel):
    asset_id: str
    sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    md5: str = Field(pattern=r"^[0-9a-f]{32}$")
    size_bytes: Annotated[int, Field(ge=0)]


class ExactDuplicateGroup(StrictModel):
    sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    asset_ids: list[str] = Field(min_length=2)
    size_bytes: Annotated[int, Field(ge=0)]


class NearDuplicateCandidate(StrictModel):
    asset_ids: list[str] = Field(min_length=2, max_length=2)
    same_source_group: bool
    minimum_hamming_distance: Annotated[int, Field(ge=0, le=64)]
    sample_count: Annotated[int, Field(gt=0)]
    disposition: Literal["REVIEW_ONLY", "SAME_SOURCE_CONFIRMED"]


class DuplicateReport(StrictModel):
    schema_version: Literal["coframe.shot-duplicate-report/v1"]
    generated_at_utc: datetime
    exact_groups: list[ExactDuplicateGroup]
    near_duplicate_candidates: list[NearDuplicateCandidate]
    exact_duplicate_assets_removed: Annotated[int, Field(ge=0)]
    perceptual_similarity_never_marks_same_original: Literal[True] = True


class SyntheticEvent(StrictModel):
    boundary_type: BoundaryType
    boundary_pts: int | None = None
    start_pts: int | None = None
    end_pts: int | None = None

    @model_validator(mode="after")
    def validate_event_shape(self) -> SyntheticEvent:
        if self.boundary_type == "HARD_CUT":
            if self.boundary_pts is None or self.start_pts is not None or self.end_pts is not None:
                raise ValueError("HARD_CUT requires only boundary_pts")
        elif self.boundary_type in {
            "FADE_IN",
            "FADE_OUT",
            "DISSOLVE",
            "WIPE",
            "OTHER_GRADUAL",
        }:
            if (
                self.boundary_pts is not None
                or self.start_pts is None
                or self.end_pts is None
                or self.start_pts >= self.end_pts
            ):
                raise ValueError("Gradual events require a non-empty [start_pts, end_pts)")
        elif self.boundary_pts is not None:
            raise ValueError("Negative and continuous events do not define a cut boundary")
        return self


class SyntheticRecord(StrictModel):
    schema_version: Literal["coframe.shot-synthetic/v1"] = "coframe.shot-synthetic/v1"
    synthetic_id: str = Field(pattern=SAFE_ID_PATTERN.pattern)
    source_work_id: str
    generator_script_version: str
    random_seed: int
    scene_config: str
    synthetic_category: str
    relative_path: str
    output_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    file_size: Annotated[int, Field(ge=0)]
    time_base: TimeBase
    frame_rate: TimeBase
    duration_pts: Annotated[int, Field(gt=0)]
    input_content: list[str]
    ffmpeg_arguments: list[str]
    events: list[SyntheticEvent]
    boundary_verification: Literal["PASS", "FAIL"]
    verification_details: list[str]


class SyntheticManifest(StrictModel):
    schema_version: Literal["coframe.shot-synthetic-manifest/v1"]
    generated_at_utc: datetime
    generator_script_version: str
    records: list[SyntheticRecord]


class AnnotationRecord(StrictModel):
    schema_version: Literal["coframe.shot-annotation/v1"] = "coframe.shot-annotation/v1"
    annotation_id: str = Field(pattern=SAFE_ID_PATTERN.pattern)
    asset_id: str
    source_work_id: str
    annotation_version: str
    annotator_id: str
    annotation_role: AnnotationRole
    annotation_status: AnnotationStatus
    boundary_type: BoundaryType | None
    frame_identity_version: Literal["coframe.frame-index/v1"] | None = None
    frame_index: int | None = None
    pts: int | None = None
    presentation_time_us: int | None = None
    presentation_time: str | None = None
    boundary_pts: int | None = None
    start_frame_index: int | None = None
    start_pts: int | None = None
    start_time_us: int | None = None
    start_time: str | None = None
    end_frame_index: int | None = None
    end_pts: int | None = None
    end_time_us: int | None = None
    end_time: str | None = None
    end_boundary_mode: Literal["BOUNDARY_FRAME", "LAST_INCLUDED_FRAME"] | None = None
    time_base_num: Annotated[int, Field(gt=0)]
    time_base_den: Annotated[int, Field(gt=0)]
    confidence: Annotated[float, Field(ge=0.0, le=1.0)] | None = None
    annotator_certainty: Literal["CERTAIN", "PROBABLE", "UNCERTAIN"] | None = None
    evidence_notes: str = Field(min_length=1, max_length=2000)
    created_at_utc: datetime
    updated_at_utc: datetime

    @model_validator(mode="after")
    def validate_boundary_shape(self) -> AnnotationRecord:
        if self.annotation_status == "NOT_STARTED":
            if any(
                value is not None
                for value in (
                    self.boundary_type,
                    self.frame_index,
                    self.pts,
                    self.presentation_time_us,
                    self.presentation_time,
                    self.boundary_pts,
                    self.start_frame_index,
                    self.start_pts,
                    self.start_time_us,
                    self.start_time,
                    self.end_frame_index,
                    self.end_pts,
                    self.end_time_us,
                    self.end_time,
                    self.end_boundary_mode,
                )
            ):
                raise ValueError("NOT_STARTED template rows contain no boundary values")
            return self
        if self.boundary_type is None:
            raise ValueError("Started annotations require boundary_type")
        if self.boundary_type == "HARD_CUT":
            if self.boundary_pts is None or self.start_pts is not None or self.end_pts is not None:
                raise ValueError("HARD_CUT uses boundary_pts only")
        elif self.boundary_type in {
            "FADE_IN",
            "FADE_OUT",
            "DISSOLVE",
            "WIPE",
            "OTHER_GRADUAL",
        }:
            if (
                self.boundary_pts is not None
                or self.start_pts is None
                or self.end_pts is None
                or self.start_pts >= self.end_pts
            ):
                raise ValueError("Gradual annotations require boundary-free [start_pts, end_pts)")
        else:
            if self.boundary_pts is not None:
                raise ValueError("Negative, continuous, or uncertain annotations do not set a cut")
            if (
                self.start_pts is not None
                and self.end_pts is not None
                and self.start_pts >= self.end_pts
            ):
                raise ValueError("Optional negative windows must be non-empty")
        if self.annotation_version.startswith("shot-annotation/v1.1"):
            if self.frame_identity_version is None:
                raise ValueError("v1.1 annotations require a frame identity version")
            if self.boundary_type == "HARD_CUT":
                if (
                    self.frame_index is None
                    or self.pts is None
                    or self.presentation_time_us is None
                    or self.presentation_time is None
                    or self.pts != self.boundary_pts
                ):
                    raise ValueError("v1.1 hard cuts require an exact frame identity")
            elif self.boundary_type in {
                "FADE_IN",
                "FADE_OUT",
                "DISSOLVE",
                "WIPE",
                "OTHER_GRADUAL",
            }:
                if (
                    self.start_frame_index is None
                    or self.start_pts is None
                    or self.start_time_us is None
                    or self.start_time is None
                    or self.end_frame_index is None
                    or self.end_pts is None
                    or self.end_time_us is None
                    or self.end_time is None
                    or self.end_boundary_mode is None
                ):
                    raise ValueError("v1.1 gradual annotations require exact interval frames")
            elif self.start_pts is not None and (
                self.start_frame_index is None
                or self.start_time_us is None
                or self.start_time is None
                or self.end_frame_index is None
                or self.end_pts is None
                or self.end_time_us is None
                or self.end_time is None
                or self.end_boundary_mode is None
            ):
                raise ValueError("v1.1 interval annotations require exact interval frames")
            if (
                self.annotation_status in {"IN_PROGRESS", "COMPLETE", "NEEDS_ARBITRATION"}
                and self.annotator_certainty is None
            ):
                raise ValueError("Started v1.1 annotations require explicit annotator certainty")
            if self.boundary_type == "UNCERTAIN" and self.annotator_certainty != "UNCERTAIN":
                raise ValueError("UNCERTAIN boundary observations require UNCERTAIN certainty")
        return self


class AnnotationWorkItem(StrictModel):
    asset_id: str
    source_work_id: str
    split: SplitName
    duration_us: int | None
    time_base_num: int
    time_base_den: int
    frame_rate: str
    cadence: Literal["CFR", "VFR", "UNKNOWN"]
    contact_sheet: str | None
    status: AnnotationStatus


class AnnotationWorkpacket(StrictModel):
    schema_version: Literal["coframe.shot-annotation-workpacket/v1"]
    annotation_version: str
    generated_at_utc: datetime
    annotator_slots: list[str]
    items: list[AnnotationWorkItem]
    complete_count: Annotated[int, Field(ge=0)]
    total_count: Annotated[int, Field(ge=0)]
    completion_ratio: Annotated[float, Field(ge=0.0, le=1.0)]


class AssetCompletionDeclaration(StrictModel):
    """Human attestation and digest binding for one independently reviewed asset."""

    asset_id: str
    status: AssetAnnotationStatus
    fully_viewed_confirmed: bool
    all_suspected_boundaries_checked: bool
    complete_observation_declared: bool
    no_boundary_observed: bool
    annotation_ids: list[str]
    uncertain_annotation_ids: list[str]
    source_work_id: str
    source_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    frame_index_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    human_attestation: str | None = Field(default=None, max_length=4000)
    declared_at_utc: datetime | None = None

    @model_validator(mode="after")
    def validate_completion_semantics(self) -> AssetCompletionDeclaration:
        ids = self.annotation_ids
        uncertain = self.uncertain_annotation_ids
        if len(ids) != len(set(ids)):
            raise ValueError("Asset completion declaration contains duplicate annotation IDs")
        if len(uncertain) != len(set(uncertain)) or not set(uncertain).issubset(ids):
            raise ValueError("Uncertain annotation IDs must be a unique subset of asset records")
        if self.status == "COMPLETE":
            if not (
                self.fully_viewed_confirmed
                and self.all_suspected_boundaries_checked
                and self.complete_observation_declared
            ):
                raise ValueError("COMPLETE assets require all three human confirmations")
            if uncertain:
                raise ValueError("Assets with uncertain observations require arbitration")
            if self.declared_at_utc is None or not (self.human_attestation or "").strip():
                raise ValueError("COMPLETE assets require a dated human attestation")
        if self.status == "NEEDS_ARBITRATION":
            if not (
                self.fully_viewed_confirmed
                and self.all_suspected_boundaries_checked
                and self.complete_observation_declared
            ):
                raise ValueError("Arbitration assets require completed human review")
            if not uncertain:
                raise ValueError("NEEDS_ARBITRATION requires at least one uncertain observation")
        if self.no_boundary_observed and uncertain:
            raise ValueError("An explicit no-boundary declaration cannot contain uncertainty")
        if self.no_boundary_observed and any(
            annotation_id not in ids for annotation_id in uncertain
        ):
            raise ValueError("No-boundary declarations cannot reference unknown uncertainty")
        return self


class AnnotationCompletionBundle(StrictModel):
    """Digest-bound asset-level completion package accompanying an annotation JSONL."""

    schema_version: Literal["coframe.shot-annotation-completion/v1"]
    annotator_id: Literal["ANNOTATOR_A", "ANNOTATOR_B"]
    pilot_id: str
    packet_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    annotation_sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    status: Literal["IN_PROGRESS", "COMPLETE", "COMPLETE_WITH_ARBITRATION_REQUIRED"]
    created_at_utc: datetime
    assets: list[AssetCompletionDeclaration] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_bundle_status(self) -> AnnotationCompletionBundle:
        ids = [item.asset_id for item in self.assets]
        if len(ids) != len(set(ids)):
            raise ValueError("Completion bundle contains duplicate assets")
        statuses = {item.status for item in self.assets}
        if self.status == "COMPLETE" and statuses != {"COMPLETE"}:
            raise ValueError("Complete bundle requires every asset to be COMPLETE")
        if self.status == "COMPLETE_WITH_ARBITRATION_REQUIRED" and (
            "IN_PROGRESS" in statuses or "NEEDS_ARBITRATION" not in statuses
        ):
            raise ValueError("Arbitration bundle requires completed work and uncertainty")
        return self


class SplitAsset(StrictModel):
    asset_id: str
    source_work_id: str
    source_group: str
    sha256: str = Field(pattern=SHA256_PATTERN.pattern)
    split: SplitName
    sample_class: SampleClass


class SplitManifest(StrictModel):
    schema_version: Literal["coframe.shot-split/v1"] = "coframe.shot-split/v1"
    dataset_version: str
    frozen_at_utc: datetime
    random_seed: int
    target_ratios: dict[str, float]
    assets: list[SplitAsset]

    @model_validator(mode="after")
    def validate_asset_identity(self) -> SplitManifest:
        asset_ids = [item.asset_id for item in self.assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("split asset_id values must be unique")
        for name, ratio in self.target_ratios.items():
            if name not in {"train", "validation", "blind_test", "quarantine"}:
                raise ValueError(f"Unknown split target: {name}")
            if ratio < 0:
                raise ValueError("Split ratios cannot be negative")
        return self


class DatasetStatistics(StrictModel):
    schema_version: Literal["coframe.shot-dataset-statistics/v1"]
    dataset_version: str
    generated_at_utc: datetime
    real_assets: Annotated[int, Field(ge=0)]
    public_assets: Annotated[int, Field(ge=0)]
    authorized_self_assets: Annotated[int, Field(ge=0)]
    independent_real_sources: Annotated[int, Field(ge=0)]
    synthetic_assets: Annotated[int, Field(ge=0)]
    real_duration_us: Annotated[int, Field(ge=0)]
    synthetic_duration_us: Annotated[int, Field(ge=0)]
    vfr_assets: Annotated[int, Field(ge=0)]
    portrait_assets: Annotated[int, Field(ge=0)]
    audio_assets: Annotated[int, Field(ge=0)]
    real_hard_cuts_annotated: Annotated[int, Field(ge=0)]
    real_gradual_intervals_annotated: Annotated[int, Field(ge=0)]
    real_hard_negative_windows_annotated: Annotated[int, Field(ge=0)]
    synthetic_hard_cuts: Annotated[int, Field(ge=0)]
    synthetic_gradual_intervals: Annotated[int, Field(ge=0)]
    rights_status_counts: dict[str, int]
    target_status: Literal["MET", "PARTIAL", "BLOCKED"]
    target_gaps: list[str]


class ValidationCheck(StrictModel):
    name: str
    status: Literal["PASS", "FAIL", "NOT_RUN"]
    detail: str
    sample_count: Annotated[int, Field(ge=0)] = 0


class ValidationReport(StrictModel):
    schema_version: Literal["coframe.shot-validation-report/v1"]
    generated_at_utc: datetime
    status: Literal["PASS", "FAIL", "PARTIAL"]
    checks: list[ValidationCheck]
