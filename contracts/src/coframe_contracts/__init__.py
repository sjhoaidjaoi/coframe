"""Shared, framework-independent CoFrame data contract metadata."""

from coframe_contracts.derivative import (
    DerivativeProfile,
    DerivativeRecord,
    ProxyResult,
    RelativeDisplayMapping,
    ThumbnailResult,
    VerifiedDerivative,
)
from coframe_contracts.media import (
    AudioStreamProbe,
    CadenceSummary,
    MediaAssetDetail,
    MediaAssetSummary,
    MediaFileProbe,
    MediaListResponse,
    MediaProbeResult,
    MediaRational,
    MediaTimeBase,
    MediaValidationResult,
    PacketTimingSummary,
    StreamDecodeResult,
    VideoStreamProbe,
)
from coframe_contracts.time import (
    INT64_MAX,
    INT64_MIN,
    TimeBase,
    TimeConversionError,
    add_us,
    round_ratio_half_away,
    seconds_to_us,
    ticks_to_us,
)

CONTRACT_VERSION = "coframe.contracts/v1"
API_VERSION = "v1"

__all__ = [
    "API_VERSION",
    "CONTRACT_VERSION",
    "INT64_MAX",
    "INT64_MIN",
    "AudioStreamProbe",
    "CadenceSummary",
    "DerivativeProfile",
    "DerivativeRecord",
    "MediaAssetDetail",
    "MediaAssetSummary",
    "MediaFileProbe",
    "MediaListResponse",
    "MediaProbeResult",
    "MediaRational",
    "MediaTimeBase",
    "MediaValidationResult",
    "PacketTimingSummary",
    "ProxyResult",
    "RelativeDisplayMapping",
    "StreamDecodeResult",
    "ThumbnailResult",
    "TimeBase",
    "TimeConversionError",
    "VerifiedDerivative",
    "VideoStreamProbe",
    "add_us",
    "round_ratio_half_away",
    "seconds_to_us",
    "ticks_to_us",
]
