"""Versioned edit-plan, render, and traceability contracts."""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from coframe_contracts.media import ContractModel, HdrStatus, MediaTimeBase

EDIT_PLAN_SCHEMA_VERSION: Literal["coframe.edit-plan/v1"] = "coframe.edit-plan/v1"
RENDER_SCHEMA_VERSION: Literal["coframe.render/v1"] = "coframe.render/v1"

OutputProfileName = Literal[
    "LANDSCAPE_720",
    "PORTRAIT_720",
    "LANDSCAPE_1080",
    "PORTRAIT_1080",
]
AudioPolicy = Literal["PRESERVE_WITH_SILENCE", "NONE"]
RenderStatus = Literal["RUNNING", "SUCCEEDED", "FAILED"]


class OutputProfile(ContractModel):
    schema_version: Literal["coframe.output-profile/v1"] = "coframe.output-profile/v1"
    name: OutputProfileName
    width: int = Field(gt=0, le=1920)
    height: int = Field(gt=0, le=1920)
    fps_numerator: int = Field(default=30, gt=0, le=240)
    fps_denominator: int = Field(default=1, gt=0, le=1001)
    fill_mode: Literal["FIT"] = "FIT"
    fit_color: Literal["black"] = "black"
    video_codec: Literal["h264"] = "h264"
    pixel_format: Literal["yuv420p"] = "yuv420p"
    audio_codec: Literal["aac"] = "aac"
    audio_sample_rate_hz: Literal[48000] = 48000
    audio_channels: Literal[2] = 2
    threads: int = Field(default=2, ge=1, le=16)
    quality: int = Field(default=20, ge=1, le=40)

    @model_validator(mode="after")
    def validate_supported_profile(self) -> OutputProfile:
        expected = {
            "LANDSCAPE_720": (1280, 720),
            "PORTRAIT_720": (720, 1280),
            "LANDSCAPE_1080": (1920, 1080),
            "PORTRAIT_1080": (1080, 1920),
        }
        if (self.width, self.height) != expected[self.name]:
            raise ValueError("Output dimensions do not match the selected profile")
        if Fraction(self.fps_numerator, self.fps_denominator) not in {
            Fraction(24),
            Fraction(25),
            Fraction(30),
            Fraction(30000, 1001),
        }:
            raise ValueError("Output frame rate is unsupported")
        return self

    @property
    def frame_duration_us(self) -> int:
        return round(self.fps_denominator * 1_000_000 / self.fps_numerator)


class SourceTimeRange(ContractModel):
    schema_version: Literal["coframe.source-time-range/v1"] = "coframe.source-time-range/v1"
    start_us: int = Field(ge=0, le=2**63 - 1)
    end_us: int = Field(gt=0, le=2**63 - 1)

    @model_validator(mode="after")
    def validate_interval(self) -> SourceTimeRange:
        if self.end_us <= self.start_us:
            raise ValueError("Source time ranges are left-closed and right-open")
        return self

    @property
    def duration_us(self) -> int:
        return self.end_us - self.start_us


class ClipSpecification(ContractModel):
    schema_version: Literal["coframe.clip-specification/v1"] = "coframe.clip-specification/v1"
    clip_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    asset_id: UUID
    video_stream_index: int = Field(ge=0, le=31)
    audio_stream_index: int | None = Field(default=None, ge=0, le=31)
    source_range: SourceTimeRange
    ordinal: int = Field(ge=0)
    preserve_original_audio: bool = True
    volume_millibels: int = Field(default=0, ge=-6000, le=12000)

    @property
    def duration_us(self) -> int:
        return self.source_range.duration_us


class EditPlan(ContractModel):
    schema_version: Literal["coframe.edit-plan/v1"] = EDIT_PLAN_SCHEMA_VERSION
    plan_id: UUID
    plan_version: int = Field(ge=1, le=2**31 - 1)
    media_scope: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    clips: list[ClipSpecification] = Field(min_length=1, max_length=100)
    output: OutputProfile
    audio_policy: AudioPolicy = "PRESERVE_WITH_SILENCE"
    total_duration_us: int = Field(gt=0, le=2**63 - 1)
    source_authorization_refs: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_plan(self) -> EditPlan:
        ids = [clip.clip_id for clip in self.clips]
        if len(ids) != len(set(ids)):
            raise ValueError("Clip IDs must be unique")
        ordinals = [clip.ordinal for clip in self.clips]
        if ordinals != list(range(len(self.clips))):
            raise ValueError("Clip ordinals must be contiguous and ordered")
        expected = sum(clip.duration_us for clip in self.clips)
        if expected != self.total_duration_us:
            raise ValueError("Plan duration must equal the sum of clip durations")
        return self


class ValidationIssue(ContractModel):
    code: str
    message: str
    clip_id: str | None = None
    asset_id: UUID | None = None
    severity: Literal["ERROR", "WARNING"] = "ERROR"


class EditPlanValidation(ContractModel):
    schema_version: Literal["coframe.edit-plan-validation/v1"] = "coframe.edit-plan-validation/v1"
    status: Literal["VALID", "INVALID"]
    issues: list[ValidationIssue]
    plan_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_count: int = Field(ge=0)
    clip_count: int = Field(ge=0)
    total_duration_us: int = Field(gt=0)
    estimated_output_bytes: int = Field(ge=0)


class SourceFrameSelection(ContractModel):
    requested_start_us: int = Field(ge=0)
    requested_end_us: int = Field(gt=0)
    actual_start_us: int = Field(ge=0)
    actual_end_us: int = Field(ge=0)
    first_source_frame_index: int = Field(ge=0)
    last_source_frame_index: int = Field(ge=0)
    first_source_pts: int
    last_source_pts: int
    source_time_base: MediaTimeBase
    start_error_us: int
    end_error_us: int


class ClipRenderMapping(ContractModel):
    schema_version: Literal["coframe.clip-render-mapping/v1"] = "coframe.clip-render-mapping/v1"
    clip_id: str
    ordinal: int = Field(ge=0)
    original_asset_id: UUID
    original_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    selection: SourceFrameSelection
    planned_output_start_us: int = Field(ge=0)
    planned_output_end_us: int = Field(gt=0)
    output_start_frame: int = Field(ge=0)
    output_end_frame: int = Field(gt=0)
    output_frame_count: int = Field(gt=0)
    audio_mode: Literal["SOURCE_ORIGINAL", "SILENCE_MISSING", "SILENCE_DISABLED", "NONE"]
    audio_offset_us: int = 0
    video_transform: str
    render_config: str
    limitation: str


class RenderValidation(ContractModel):
    schema_version: Literal["coframe.render-validation/v1"] = "coframe.render-validation/v1"
    status: Literal["FULLY_VALIDATED", "FAILED"]
    file_exists: bool
    file_size_valid: bool
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    full_video_decode: bool
    full_audio_decode: bool
    output_width: int = Field(ge=0)
    output_height: int = Field(ge=0)
    output_frame_count: int = Field(ge=0)
    expected_frame_count: int = Field(ge=0)
    output_duration_us: int = Field(ge=0)
    video_codec: str
    pixel_format: str
    audio_codec: str | None
    audio_sample_rate_hz: int | None
    audio_channels: int | None
    audio_sample_count: int | None
    expected_audio_sample_count: int | None
    errors: list[str]


class ExportArtifact(ContractModel):
    schema_version: Literal["coframe.export-artifact/v1"] = "coframe.export-artifact/v1"
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(gt=0)
    container: Literal["mp4"] = "mp4"
    video_codec: Literal["h264"] = "h264"
    audio_codec: Literal["aac"] | None


class RenderResult(ContractModel):
    schema_version: Literal["coframe.render/v1"] = RENDER_SCHEMA_VERSION
    id: UUID
    plan_id: UUID
    plan_version: int = Field(ge=1)
    media_scope: str
    status: RenderStatus
    profile: OutputProfile
    plan_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    cache_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    color_status: HdrStatus
    color_assumption: str
    artifact: ExportArtifact | None
    validation: RenderValidation | None
    mappings: list[ClipRenderMapping]
    timings: dict[str, int] = Field(default_factory=dict)
    error_code: str | None
    created_at: datetime
    completed_at: datetime | None
    cache_hit: bool = False


class RenderListResponse(ContractModel):
    schema_version: Literal["coframe.render-list/v1"] = "coframe.render-list/v1"
    items: list[RenderResult]
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    total: int = Field(ge=0)
