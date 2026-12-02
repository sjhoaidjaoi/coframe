"""Versioned bounded derivative profiles."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from coframe_contracts.media import AudioStreamProbe, ContractModel, HdrStatus, MediaTimeBase


class DerivativeProfile(ContractModel):
    schema_version: Literal["coframe.derivative-profile/v1"] = "coframe.derivative-profile/v1"
    kind: Literal["thumbnail", "proxy"]
    long_edge: int = Field(ge=2, le=1920)
    quality: int = Field(ge=1, le=40)
    threads: int = Field(default=2, ge=1, le=8)
    time_us: int | None = Field(default=None, ge=0, le=2**63 - 1)
    max_pixels: int = Field(default=1920 * 1080, ge=4, le=1920 * 1080)

    @model_validator(mode="after")
    def check_profile(self) -> "DerivativeProfile":
        if self.kind == "proxy" and self.time_us is not None:
            raise ValueError("Proxy covers the full original")
        if self.kind == "thumbnail" and self.quality > 31:
            raise ValueError("JPEG qscale exceeds 31")
        return self


class RelativeDisplayMapping(ContractModel):
    version: Literal["relative-display/v1"]
    source_first_pts: int
    proxy_first_pts: int
    source_time_base: MediaTimeBase
    proxy_time_base: MediaTimeBase
    policy: Literal["VFR_PASSTHROUGH"]
    input_duration_us: int
    output_duration_us: int
    duration_delta_us: int
    frame_count: int
    first_error_us: int
    middle_error_us: int
    last_error_us: int
    max_error_us: int
    audio_start_error_us: int | None = None
    audio_end_error_us: int | None = None


class VerifiedDerivative(ContractModel):
    schema_version: Literal["coframe.derivative/v1"]
    width: int
    height: int
    color_status: HdrStatus
    encode_ms: int
    validation_ms: int
    integrity: Literal["FULLY_VALIDATED"]


class ThumbnailResult(VerifiedDerivative):
    request_us: int
    actual_us: int
    error_us: int
    frame_pts: int
    first_pts: int
    source_time_base: MediaTimeBase


class ProxyResult(VerifiedDerivative):
    mapping: RelativeDisplayMapping
    audio: list[AudioStreamProbe]
    video_codec: Literal["h264"]
    pixel_format: Literal["yuv420p"]
    rotation: Literal[0]
    decode_ms: int


class DerivativeRecord(ContractModel):
    schema_version: Literal["coframe.derivative/v1"]
    id: UUID
    media_id: UUID
    kind: Literal["thumbnail", "proxy"]
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(gt=0)
    profile: DerivativeProfile
    result: ThumbnailResult | ProxyResult

    @model_validator(mode="after")
    def check_kind_consistency(self) -> "DerivativeRecord":
        if self.profile.kind != self.kind:
            raise ValueError("Derivative record and profile kinds differ")
        if self.kind == "thumbnail":
            if not isinstance(self.result, ThumbnailResult):
                raise ValueError("Thumbnail record requires thumbnail result")
            if self.profile.time_us is not None and self.profile.time_us != self.result.request_us:
                raise ValueError("Thumbnail profile and result request times differ")
        elif not isinstance(self.result, ProxyResult):
            raise ValueError("Proxy record requires proxy result")
        return self
