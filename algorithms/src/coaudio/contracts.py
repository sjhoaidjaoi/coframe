"""Versioned pure-data contracts for CoAudio."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from coframe_contracts.time import TimeBase, ticks_to_us
from shot_baselines.contracts import Contract

AudioVersion = Literal["coframe.coaudio/v0.1", "coframe.coaudio/v0.1.1"]
ALGORITHM_VERSION: Literal["coframe.coaudio/v0.1.1"] = "coframe.coaudio/v0.1.1"
RunBoundary = Literal["START", "FORWARD_GAP", "DUPLICATE_PTS", "BACKWARD_PTS", "OVERLAP_PTS"]
FeatureState = Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE", "FAILED"]
FingerprintState = Literal["AVAILABLE", "PARTIAL", "UNAVAILABLE", "UNKNOWN"]
MatchState = Literal[
    "MATCHED",
    "AMBIGUOUS",
    "NO_MATCH",
    "INCOMPATIBLE",
    "NO_FINGERPRINT",
    "EXPERIMENTAL",
]


class RationalTimeBase(Contract):
    num: int = Field(gt=0)
    den: int = Field(gt=0)


class AudioFeatureConfig(Contract):
    schema_version: Literal["coframe.coaudio-config/v1"] = "coframe.coaudio-config/v1"
    rate_hz: Literal[16000] = 16000
    window_samples: int = Field(default=1024, ge=256, le=4096)
    hop_samples: int = Field(default=256, ge=64, le=2048)
    fft_threads: int = Field(default=2, ge=1, le=2)
    spectral_band_count: int = Field(default=8, ge=4, le=16)
    peak_neighborhood_bins: int = Field(default=12, ge=4, le=64)
    peak_prominence_db: float = Field(default=6.0, ge=0, le=40)
    max_peaks_per_band: int = Field(default=2, ge=1, le=8)
    adaptive_noise_floor_enabled: bool = True
    band_density_limit_enabled: bool = True
    ambiguity_rejection_enabled: bool = True
    duplicate_suppression_enabled: bool = True
    fingerprint_max_per_second: int = Field(default=60, ge=1, le=60)
    anchor_min_delay_ms: int = Field(default=200, ge=20, le=2000)
    anchor_max_delay_ms: int = Field(default=1600, ge=100, le=4000)
    targets_per_anchor: int = Field(default=3, ge=1, le=8)
    duplicate_hash_limit: int = Field(default=4, ge=1, le=32)
    match_bin_us: int = Field(default=20_000, ge=2_000, le=100_000)
    match_min_votes: int = Field(default=8, ge=2, le=1000)
    match_min_unique_anchors: int = Field(default=3, ge=1, le=1000)
    match_min_time_coverage: float = Field(default=0.01, ge=0, le=1)
    ambiguity_ratio: float = Field(default=0.72, ge=0.1, le=1)
    maximum_hash_comparisons: int = Field(default=1_000_000, ge=1000, le=50_000_000)
    silence_dbfs: float = Field(default=-60.0, ge=-100, le=-10)
    activity_peak: float = Field(default=0.0001, ge=0, le=0.1)
    clipping_level: float = Field(default=0.98, ge=0.5, lt=1)
    minimum_short_window_samples: int = Field(default=256, ge=64, le=4096)
    bounded_frame_cache: int = Field(default=16, ge=2, le=128)

    @model_validator(mode="after")
    def validate_timing(self) -> AudioFeatureConfig:
        if self.hop_samples > self.window_samples:
            raise ValueError("CoAudio hop must not exceed window")
        if self.anchor_max_delay_ms <= self.anchor_min_delay_ms:
            raise ValueError("CoAudio fingerprint delay range is invalid")
        if self.fingerprint_max_per_second > 60:
            raise ValueError("CoAudio fingerprint density exceeds the contract ceiling")
        if self.minimum_short_window_samples > self.window_samples:
            raise ValueError("CoAudio short-window minimum exceeds a full window")
        return self

    @property
    def sha256(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


class AudioStreamMetadata(Contract):
    asset_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    audio_stream_index: int = Field(ge=0)
    source_codec: str = Field(min_length=1)
    source_sample_rate_hz: int = Field(gt=0)
    source_channels: int = Field(ge=1, le=32)
    source_channel_layout: str | None = None
    source_stream_start_pts: int | None = None
    source_stream_time_base: RationalTimeBase | None = None
    source_stream_start_time_us: int | None = None
    source_duration_us: int | None = None
    first_audio_packet_pts: int | None = None
    first_audio_packet_dts: int | None = None
    audio_packet_time_base: RationalTimeBase | None = None
    container_start_time_us: int | None = None
    video_first_pts: int
    video_time_base: RationalTimeBase
    video_first_time_us: int
    video_origin_kind: Literal[
        "SUPPLIED", "VERIFIED_FRAME_INDEX", "VERIFIED_FIRST_FRAME", "AUDIO_ONLY_ZERO"
    ] = "SUPPLIED"
    video_index_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    output_rate_hz: Literal[16000] = 16000
    output_channels: Literal[1] = 1
    output_sample_format: Literal["s16le"] = "s16le"
    resample_method: Literal["ffmpeg-swr-aresample/v1"] = "ffmpeg-swr-aresample/v1"
    downmix_method: Literal[
        "identity-mono/v1",
        "equal-weight-stereo/v1",
    ]
    aac_priming_evidence: Literal["NOT_APPLICABLE", "OBSERVED", "NOT_OBSERVED"] = "NOT_APPLICABLE"
    edit_list_evidence: Literal["NOT_INSPECTED", "CONTAINER_REPORTED", "NOT_OBSERVED"] = (
        "NOT_INSPECTED"
    )
    authorization_reference: str = Field(min_length=1)

    @property
    def canonical_video_first_time_us(self) -> int:
        return ticks_to_us(
            self.video_first_pts, TimeBase(self.video_time_base.num, self.video_time_base.den)
        )


class PcmClockRun(Contract):
    clock_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    pcm_start_pts: str = Field(pattern=r"^-?[0-9]+$")
    pcm_time_base: RationalTimeBase
    first_decoded_sample_index: str = Field(pattern=r"^[0-9]+$")
    end_decoded_sample_index_exclusive: str = Field(pattern=r"^[0-9]+$")
    first_sample_relative_time_us: int
    end_relative_time_us: int
    sample_count: int = Field(ge=1)
    state: Literal["CONTIGUOUS"] = "CONTIGUOUS"
    discontinuity_before: bool = False
    boundary_before: RunBoundary | None = None
    time_reliable: bool | None = None

    @model_validator(mode="after")
    def validate_run(self) -> PcmClockRun:
        first = int(self.first_decoded_sample_index)
        end = int(self.end_decoded_sample_index_exclusive)
        if end - first != self.sample_count:
            raise ValueError("CoAudio clock run sample indexes do not match sample count")
        if self.end_relative_time_us <= self.first_sample_relative_time_us:
            raise ValueError("CoAudio clock run has an invalid relative time interval")
        return self


class AudioQuality(Contract):
    state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN"]
    rms_dbfs_median: float | None = None
    peak_dbfs: float | None = None
    silence_ratio: float = Field(ge=0, le=1)
    clipping_ratio: float = Field(ge=0, le=1)
    zero_crossing_rate_median: float | None = Field(default=None, ge=0, le=1)
    spectral_centroid_hz_median: float | None = Field(default=None, ge=0)
    spectral_bandwidth_hz_median: float | None = Field(default=None, ge=0)
    spectral_flux_median: float | None = Field(default=None, ge=0)
    spectral_flatness_median: float | None = Field(default=None, ge=0, le=1)
    band_energy_dbfs: dict[str, float] = Field(default_factory=dict)
    information_score: float | None = Field(default=None, ge=0, le=1)
    reason_codes: tuple[str, ...] = ()


class AudioPeakRecord(Contract):
    peak_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    clock_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    sample_index: str = Field(pattern=r"^[0-9]+$")
    time_us: int
    frequency_bin: int = Field(ge=0)
    frequency_hz: float = Field(ge=0)
    band_index: int = Field(ge=0)
    prominence_db: float
    reliability_score: float = Field(ge=0, le=1)


class FingerprintEntry(Contract):
    fingerprint_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    hash_value: str = Field(pattern=r"^[0-9a-f]{16}$")
    clock_run_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    anchor_sample_index: str = Field(pattern=r"^[0-9]+$")
    anchor_time_us: int
    target_sample_index: str | None = Field(default=None, pattern=r"^[0-9]+$")
    target_time_us: int | None = None
    anchor_frequency_bin: int | None = Field(default=None, ge=0)
    target_frequency_bin: int | None = Field(default=None, ge=0)
    anchor_frequency_quantized: int
    target_frequency_quantized: int
    time_delta_quantized: int
    anchor_band: int = Field(ge=0)
    target_band: int = Field(ge=0)
    reliability_score: float = Field(ge=0, le=1)


class AudioFingerprintObject(Contract):
    schema_version: Literal["coframe.audio-fingerprint/v1", "coframe.audio-fingerprint/v2"] = (
        "coframe.audio-fingerprint/v2"
    )
    fingerprint_object_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    algorithm_version: AudioVersion = ALGORITHM_VERSION
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    asset_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    audio_stream_index: int = Field(ge=0)
    time_mapping_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: FingerprintState
    reason_code: str | None = None
    peaks: tuple[AudioPeakRecord, ...] = ()
    entries: tuple[FingerprintEntry, ...] = ()
    peak_count: int = Field(ge=0)
    fingerprint_count: int = Field(ge=0)
    fingerprint_density_per_second: float = Field(ge=0, le=60)
    duplicate_suppressed_count: int = Field(ge=0)
    periodic_hash_ratio: float = Field(ge=0, le=1)
    trusted_ranges: tuple[tuple[int, int], ...] = ()

    @model_validator(mode="after")
    def validate_counts(self) -> AudioFingerprintObject:
        if self.peak_count != len(self.peaks):
            raise ValueError("CoAudio peak count does not match peak records")
        if self.fingerprint_count != len(self.entries):
            raise ValueError("CoAudio fingerprint count does not match entries")
        if self.state in {"UNAVAILABLE", "UNKNOWN"} and self.entries:
            raise ValueError("Unavailable or unknown fingerprint state cannot expose entries")
        if self.schema_version.endswith("/v2"):
            if len({row.fingerprint_id for row in self.entries}) != len(self.entries):
                raise ValueError("CoAudio fingerprint IDs must be unique")
            if any(
                row.target_sample_index is None
                or row.target_time_us is None
                or row.anchor_frequency_bin is None
                or row.target_frequency_bin is None
                for row in self.entries
            ):
                raise ValueError("CoAudio v2 fingerprints require traceable target and peak bins")
            if any(start >= end for start, end in self.trusted_ranges) or any(
                left[1] > right[0]
                for left, right in zip(self.trusted_ranges, self.trusted_ranges[1:], strict=False)
            ):
                raise ValueError("CoAudio trusted ranges must be nonempty and ordered")
        return self


class AudioMatchCandidate(Contract):
    offset_us: int
    vote_count: int = Field(ge=1)
    vote_share: float = Field(gt=0, le=1)
    unique_anchor_count: int = Field(ge=1)
    effective_overlap_us: int = Field(ge=0)
    time_coverage: float = Field(ge=0, le=1)
    reliability_score: float = Field(ge=0, le=1)
    unique_left_anchor_count: int | None = Field(default=None, ge=1)
    unique_right_anchor_count: int | None = Field(default=None, ge=1)
    theoretical_overlap_us: int | None = Field(default=None, ge=0)
    matched_support_us: int | None = Field(default=None, ge=0)


class AudioMatchDiagnostics(Contract):
    schema_version: Literal["coframe.audio-match/v1", "coframe.audio-match/v2"] = (
        "coframe.audio-match/v2"
    )
    algorithm_version: AudioVersion = ALGORITHM_VERSION
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    left_asset_id: str
    right_asset_id: str
    left_fingerprint_id: str | None = None
    right_fingerprint_id: str | None = None
    state: MatchState
    reason_code: str
    selected_offset_us: int | None = None
    candidates: tuple[AudioMatchCandidate, ...] = ()
    main_secondary_margin: float | None = Field(default=None, ge=0, le=1)
    ambiguities: tuple[str, ...] = ()
    experimental: bool = False
    comparisons: int = Field(default=0, ge=0)
    event_relationship_claim: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"


class AudioAnalysisResult(Contract):
    schema_version: Literal["coframe.audio-feature/v1", "coframe.audio-feature/v2"] = (
        "coframe.audio-feature/v2"
    )
    algorithm_version: AudioVersion = ALGORITHM_VERSION
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    asset_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    state: FeatureState
    reason_code: str | None = None
    stream: AudioStreamMetadata | None = None
    first_real_decoded_sample_pts: str | None = None
    first_real_decoded_sample_relative_time_us: int | None = None
    time_mapping_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    clock_runs: tuple[PcmClockRun, ...] = ()
    valid_ranges: tuple[tuple[int, int], ...] = ()
    quality: AudioQuality | None = None
    fingerprint: AudioFingerprintObject | None = None
    decoded_sample_count: int = Field(ge=0)
    analysis_frames: int = Field(ge=0)
    effective_audio_duration_us: int = Field(ge=0)
    decoded_pcm_duration_us: int = Field(default=0, ge=0)
    media_time_span_us: int = Field(default=0, ge=0)
    peak_memory_bytes_estimate: int = Field(ge=0)
    processed_seconds: float = Field(ge=0)
    resource_released: bool = True

    @model_validator(mode="after")
    def validate_audio_result(self) -> AudioAnalysisResult:
        if self.state == "AVAILABLE" and self.stream is None:
            raise ValueError("Available CoAudio result requires stream metadata")
        if self.reason_code == "NO_AUDIO" and self.fingerprint is not None:
            raise ValueError("No-audio result cannot carry a fingerprint object")
        for start_us, end_us in self.valid_ranges:
            if end_us <= start_us:
                raise ValueError("CoAudio valid ranges must be non-empty and half-open")
        if self.schema_version.endswith("/v2"):
            expected_index = 0
            for run in self.clock_runs:
                if int(run.first_decoded_sample_index) != expected_index:
                    raise ValueError("CoAudio global decoded sample indexes must be contiguous")
                expected_index = int(run.end_decoded_sample_index_exclusive)
            if expected_index != self.decoded_sample_count:
                raise ValueError("CoAudio decoded sample count does not match its clock runs")
        return self
