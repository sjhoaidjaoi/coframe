"""Exact source timing and immutable BGR input for shot algorithms."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated, Literal, Protocol

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    ValidationInfo,
    model_validator,
)

from coframe_contracts.time import INT64_MAX, INT64_MIN, TimeBase, ticks_to_us


def _integer(value: object, info: ValidationInfo) -> int:
    if type(value) is int and info.mode == "python":
        return value
    if isinstance(value, str):
        try:
            parsed = int(value)
        except ValueError:
            pass
        else:
            if str(parsed) == value:
                return parsed
    raise ValueError("Expected an integer or its canonical decimal string")


WireTime = Annotated[
    int,
    BeforeValidator(_integer),
    Field(ge=INT64_MIN, le=INT64_MAX),
    PlainSerializer(str, return_type=str, when_used="json"),
]
Positive = Annotated[int, Field(gt=0)]
NonNegative = Annotated[int, Field(ge=0)]
SHA256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
AssetID = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)


class FrameIdentity(Contract):
    asset_id: AssetID
    source_sha256: SHA256
    source_stream_index: NonNegative
    frame_index: NonNegative
    pts: WireTime
    time_base_num: Positive
    time_base_den: Positive
    first_pts: WireTime
    source_time_us: WireTime
    relative_time_us: WireTime
    duration_pts: WireTime | None = None
    duration_source: Literal["FROZEN_FRAME_INDEX", "UNKNOWN"] = "UNKNOWN"

    @property
    def source_time(self) -> Fraction:
        return Fraction(self.pts * self.time_base_num, self.time_base_den)

    @property
    def relative_time(self) -> Fraction:
        return Fraction((self.pts - self.first_pts) * self.time_base_num, self.time_base_den)

    @model_validator(mode="after")
    def validate_time(self) -> "FrameIdentity":
        base = TimeBase(self.time_base_num, self.time_base_den)
        if (
            self.source_time_us != ticks_to_us(self.pts, base)
            or self.relative_time_us != ticks_to_us(self.pts - self.first_pts, base)
            or self.pts < self.first_pts
            or (self.frame_index == 0) != (self.pts == self.first_pts)
        ):
            raise ValueError("Source and relative times must match their PTS")
        if (self.duration_pts is None) != (self.duration_source == "UNKNOWN"):
            raise ValueError("Duration and provenance must agree")
        if self.duration_pts is not None and self.duration_pts <= 0:
            raise ValueError("Frame duration must be positive when known")
        return self


class ImageInfo(Contract):
    source_width: Positive
    source_height: Positive
    display_width: Positive
    display_height: Positive
    width: Positive
    height: Positive
    sar_num: Positive
    sar_den: Positive
    rotation_degrees: Literal[-90, 0, 90, 180]
    source_pixel_format: str
    source_colour_space: str
    source_colour_range: str
    source_colour_transfer: str
    source_colour_primaries: str
    normalization: str
    pixel_format: Literal["BGR8"] = "BGR8"
    preprocessing_version: Literal["shot-bgr/v1"] = "shot-bgr/v1"


class FrameMetadata(Contract):
    schema_version: Literal["coframe.shot-frame-sample/v1"] = "coframe.shot-frame-sample/v1"
    identity: FrameIdentity
    image: ImageInfo


@dataclass(frozen=True, slots=True)
class FrameSample:
    """A packed, row-major display image. Only metadata crosses the JSONL boundary."""

    metadata: FrameMetadata
    pixels: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, FrameMetadata) or type(self.pixels) is not bytes:
            raise TypeError("FrameSample requires validated metadata and immutable pixel bytes")
        image = self.metadata.image
        if len(self.pixels) != image.width * image.height * 3:
            raise ValueError("BGR8 payload size does not match the image dimensions")


class Detection(Contract):
    """Reserved detection-row schema for future detector implementations."""

    schema_version: Literal["coframe.shot-detection/v1"] = "coframe.shot-detection/v1"
    detection_id: str = Field(min_length=1)
    algorithm_version: str = Field(min_length=1)
    config_sha256: SHA256
    kind: Literal["HARD_CUT", "FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"]
    start: FrameIdentity
    last_included: FrameIdentity | None = None
    end_pts: WireTime | None = None
    end_time_us: WireTime | None = None
    end_source: Literal["NEXT_DISPLAY_PTS", "FROZEN_FRAME_DURATION"] | None = None
    score: float
    evidence: dict[str, str | int | float | bool]

    @model_validator(mode="after")
    def validate_interval(self) -> "Detection":
        end = self.last_included
        if self.kind == "HARD_CUT":
            if any(
                value is not None
                for value in (end, self.end_pts, self.end_time_us, self.end_source)
            ):
                raise ValueError("A hard cut identifies only the new shot's first frame")
            return self
        start = self.start
        if (
            end is None
            or self.end_pts is None
            or self.end_source is None
            or (
                end.asset_id,
                end.source_sha256,
                end.source_stream_index,
                end.first_pts,
                end.time_base_num,
                end.time_base_den,
            )
            != (
                start.asset_id,
                start.source_sha256,
                start.source_stream_index,
                start.first_pts,
                start.time_base_num,
                start.time_base_den,
            )
            or end.frame_index < start.frame_index
            or end.pts < start.pts
            or self.end_pts <= end.pts
        ):
            raise ValueError("A gradual transition needs a valid half-open source interval")
        if self.end_source == "FROZEN_FRAME_DURATION" and (
            end.duration_pts is None or end.pts + end.duration_pts != self.end_pts
        ):
            raise ValueError("The right endpoint must match the known final frame duration")
        if self.end_time_us != ticks_to_us(
            self.end_pts, TimeBase(start.time_base_num, start.time_base_den)
        ):
            raise ValueError("Right-endpoint microseconds must match the source PTS")
        return self


class ShotDetector(Protocol):
    def detect(
        self, frames: Iterable[FrameSample], parameters: Mapping[str, object]
    ) -> Iterator[Detection]: ...
