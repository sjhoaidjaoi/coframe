"""Versioned media import and probe contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MEDIA_PROBE_SCHEMA_VERSION = "coframe.media-probe/v1"
MEDIA_API_SCHEMA_VERSION = "coframe.media-api/v1"

SampleClass = Literal["AUTHORIZED_REAL", "SYNTHETIC", "DERIVED"]
HdrStatus = Literal["HDR", "SDR", "UNKNOWN"]
CadenceStatus = Literal[
    "CFR",
    "CFR_NOMINAL_WITH_STARTUP_ANOMALY",
    "VFR",
    "UNKNOWN",
]
ValidationStatus = Literal[
    "NOT_VALIDATED",
    "STRUCTURE_VALID",
    "STREAMS_DECODED",
    "FULLY_VALIDATED",
    "FAILED",
]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MediaRational(ContractModel):
    numerator: int
    denominator: int = Field(gt=0)


class MediaTimeBase(ContractModel):
    numerator: int = Field(gt=0)
    denominator: int = Field(gt=0)


class CadenceSummary(ContractModel):
    status: CadenceStatus
    sampled_full_sequence: bool
    frame_count: int = Field(ge=0)
    first_pts: int | None
    last_pts: int | None
    median_interval_us: int | None
    min_interval_us: int | None
    max_interval_us: int | None
    anomalous_interval_count: int = Field(ge=0)
    detail: str


class PacketTimingSummary(ContractModel):
    packet_count: int = Field(ge=0)
    first_pts: int | None = None
    first_dts: int | None = None
    last_pts: int | None = None
    last_dts: int | None = None
    first_pts_us: int | None
    first_dts_us: int | None
    last_pts_us: int | None
    last_dts_us: int | None


class VideoStreamProbe(ContractModel):
    stream_index: int = Field(ge=0)
    attached_picture: bool
    codec_name: str
    codec_profile: str | None
    coded_width: int = Field(gt=0)
    coded_height: int = Field(gt=0)
    display_width: int = Field(gt=0)
    display_height: int = Field(gt=0)
    sample_aspect_ratio: MediaRational | None
    display_aspect_ratio: MediaRational | None
    rotation_degrees: int
    display_matrix: list[dict[str, Any]]
    pixel_format: str | None
    bit_depth: int | None = Field(default=None, ge=1)
    average_frame_rate: MediaRational | None
    nominal_frame_rate: MediaRational | None
    time_base: MediaTimeBase | None
    start_pts: int | None
    start_time_us: int | None
    duration_us: int | None
    frame_count: int | None = Field(default=None, ge=0)
    packet_timing: PacketTimingSummary | None
    color_space: str | None
    color_transfer: str | None
    color_primaries: str | None
    color_range: str | None
    hdr_status: HdrStatus
    cadence: CadenceSummary


class AudioStreamProbe(ContractModel):
    stream_index: int = Field(ge=0)
    codec_name: str
    sample_rate_hz: int | None = Field(default=None, gt=0)
    channels: int | None = Field(default=None, ge=0)
    channel_layout: str | None
    time_base: MediaTimeBase | None
    start_pts: int | None
    start_time_us: int | None
    duration_us: int | None


class MediaFileProbe(ContractModel):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    container_format: Literal["MP4", "MOV"]
    container_brand: str | None
    duration_us: int | None
    start_time_us: int | None
    stream_count: int = Field(ge=0)
    probed_at: datetime
    probe_version: str


class MediaProbeResult(ContractModel):
    schema_version: Literal["coframe.media-probe/v1"] = "coframe.media-probe/v1"
    file: MediaFileProbe
    video_streams: list[VideoStreamProbe]
    audio_streams: list[AudioStreamProbe]
    selected_video_stream_index: int
    warnings: list[str]


class StreamDecodeResult(ContractModel):
    stream_type: Literal["VIDEO", "AUDIO"]
    stream_index: int
    exit_code: int
    duration_ms: int = Field(ge=0)
    timed_out: bool
    stderr_summary: str


class MediaValidationResult(ContractModel):
    status: ValidationStatus
    video_decoded: bool
    audio_decoded: bool
    streams: list[StreamDecodeResult]
    total_duration_ms: int = Field(ge=0)
    errors: list[str]


class MediaAssetSummary(ContractModel):
    schema_version: Literal["coframe.media-api/v1"] = "coframe.media-api/v1"
    id: UUID
    kind: Literal["VIDEO"]
    source_class: SampleClass
    status: Literal["READY", "QUARANTINED"]
    validation_status: ValidationStatus
    sha256: str
    size_bytes: int = Field(ge=0)
    container_format: Literal["MP4", "MOV"]
    created_at: datetime


class MediaAssetDetail(ContractModel):
    asset: MediaAssetSummary
    metadata: MediaProbeResult
    validation: MediaValidationResult


class MediaListResponse(ContractModel):
    schema_version: Literal["coframe.media-api/v1"] = "coframe.media-api/v1"
    items: list[MediaAssetSummary]
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    total: int = Field(ge=0)
