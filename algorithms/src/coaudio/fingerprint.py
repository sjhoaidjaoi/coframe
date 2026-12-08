"""Deterministic local constellation fingerprints with density and repetition controls."""

from __future__ import annotations

import hashlib
import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby

from coaudio.contracts import (
    ALGORITHM_VERSION,
    AudioFeatureConfig,
    AudioFingerprintObject,
    AudioPeakRecord,
    FingerprintEntry,
)

MAX_CANDIDATE_PAIRS = 2_000_000


@dataclass(frozen=True, slots=True)
class TimedPeak:
    clock_run_id: str
    sample_index: int
    time_us: int
    frequency_bin: int
    frequency_hz: float
    band_index: int
    prominence_db: float
    reliability_score: float


@dataclass(frozen=True, slots=True)
class _PairCandidate:
    clock_run_id: str
    anchor_sample_index: int
    target_sample_index: int
    anchor_time_us: int
    target_time_us: int
    anchor_frequency_bin: int
    target_frequency_bin: int
    hash_value: str
    anchor_frequency_quantized: int
    target_frequency_quantized: int
    time_delta_quantized: int
    anchor_band: int
    target_band: int
    reliability_score: float


def _stable_id(prefix: str, payload: str) -> str:
    return hashlib.sha256(f"{prefix}:{payload}".encode()).hexdigest()


def _quantized_frequency(frequency_hz: float) -> int:
    return max(0, round(32 * math.log2(max(frequency_hz, 100.0) / 100.0)))


def _quantized_delta(sample_delta: int, hop_samples: int) -> int:
    return max(1, round(Fraction(sample_delta, hop_samples)))


def _hash_value(
    anchor_frequency: int,
    target_frequency: int,
    delta: int,
    anchor_band: int,
    target_band: int,
) -> str:
    payload = (
        f"{ALGORITHM_VERSION}:qa={anchor_frequency}:qb={target_frequency}:dt={delta}:"
        f"ba={anchor_band}:bb={target_band}"
    ).encode()
    return hashlib.sha256(payload).digest()[:8].hex()


def build_fingerprint(
    peaks: list[TimedPeak],
    *,
    asset_id: str,
    source_sha256: str,
    audio_stream_index: int,
    time_mapping_id: str,
    decoded_sample_count: int,
    trusted_ranges: tuple[tuple[int, int], ...],
    config: AudioFeatureConfig,
    reason_code: str | None = None,
    check_cancel: Callable[[], None],
) -> AudioFingerprintObject:
    peak_records = tuple(
        AudioPeakRecord(
            peak_id=_stable_id(
                "audio-peak",
                (
                    f"{asset_id}:{audio_stream_index}:{peak.clock_run_id}:"
                    f"{peak.sample_index}:{peak.frequency_bin}"
                ),
            ),
            clock_run_id=peak.clock_run_id,
            sample_index=str(peak.sample_index),
            time_us=peak.time_us,
            frequency_bin=peak.frequency_bin,
            frequency_hz=peak.frequency_hz,
            band_index=peak.band_index,
            prominence_db=peak.prominence_db,
            reliability_score=peak.reliability_score,
        )
        for peak in peaks
    )
    fingerprint_object_id = _stable_id(
        "audio-fingerprint-object",
        f"{ALGORITHM_VERSION}:{asset_id}:{source_sha256}:{audio_stream_index}:"
        f"{time_mapping_id}:{config.sha256}",
    )
    if not peaks or decoded_sample_count <= 0:
        return AudioFingerprintObject(
            fingerprint_object_id=fingerprint_object_id,
            config_sha256=config.sha256,
            asset_id=asset_id,
            source_sha256=source_sha256,
            audio_stream_index=audio_stream_index,
            time_mapping_id=time_mapping_id,
            state="UNAVAILABLE",
            reason_code=reason_code or "NO_LOCAL_PEAKS",
            peaks=peak_records,
            entries=(),
            peak_count=len(peak_records),
            fingerprint_count=0,
            fingerprint_density_per_second=0,
            duplicate_suppressed_count=0,
            periodic_hash_ratio=0,
            trusted_ranges=trusted_ranges,
        )

    min_delay = config.anchor_min_delay_ms * config.rate_hz // 1000
    max_delay = config.anchor_max_delay_ms * config.rate_hz // 1000
    hard_total = decoded_sample_count * config.fingerprint_max_per_second // config.rate_hz
    per_second_limit = config.fingerprint_max_per_second
    hash_counts: dict[str, int] = {}
    all_hash_counts: dict[str, int] = {}
    sampled: list[_PairCandidate] = []
    ordered = sorted(peaks, key=lambda row: (row.time_us, row.frequency_bin, row.sample_index))
    by_run: dict[str, list[TimedPeak]] = {}
    for peak in ordered:
        by_run.setdefault(peak.clock_run_id, []).append(peak)
    run_samples = {key: [row.sample_index for row in rows] for key, rows in by_run.items()}
    considered = 0
    for _, anchors in groupby(ordered, key=lambda row: row.time_us // 1_000_000):
        check_cancel()
        bucket: list[_PairCandidate] = []
        for anchor in anchors:
            positions = run_samples[anchor.clock_run_id]
            first = bisect_left(positions, anchor.sample_index + min_delay)
            end = bisect_right(positions, anchor.sample_index + max_delay, lo=first)
            targets = by_run[anchor.clock_run_id][
                first : min(end, first + config.targets_per_anchor)
            ]
            anchor_q = _quantized_frequency(anchor.frequency_hz)
            for target in targets:
                considered += 1
                if considered > MAX_CANDIDATE_PAIRS:
                    raise ValueError("CoAudio fingerprint candidate budget exceeded")
                target_q = _quantized_frequency(target.frequency_hz)
                delta_q = _quantized_delta(
                    target.sample_index - anchor.sample_index, config.hop_samples
                )
                hash_value = _hash_value(
                    anchor_q, target_q, delta_q, anchor.band_index, target.band_index
                )
                all_hash_counts[hash_value] = all_hash_counts.get(hash_value, 0) + 1
                bucket.append(
                    _PairCandidate(
                        clock_run_id=anchor.clock_run_id,
                        anchor_sample_index=anchor.sample_index,
                        target_sample_index=target.sample_index,
                        anchor_time_us=anchor.time_us,
                        target_time_us=target.time_us,
                        anchor_frequency_bin=anchor.frequency_bin,
                        target_frequency_bin=target.frequency_bin,
                        hash_value=hash_value,
                        anchor_frequency_quantized=anchor_q,
                        target_frequency_quantized=target_q,
                        time_delta_quantized=delta_q,
                        anchor_band=anchor.band_index,
                        target_band=target.band_index,
                        reliability_score=min(anchor.reliability_score, target.reliability_score),
                    )
                )
        if len(bucket) > per_second_limit:
            step = Fraction(len(bucket) - 1, max(1, per_second_limit - 1))
            bucket = [bucket[round(index * step)] for index in range(per_second_limit)]
        sampled.extend(bucket[: max(0, hard_total - len(sampled))])
    entries: list[FingerprintEntry] = []
    seen: set[str] = set()
    duplicate_suppressed = 0
    for candidate in sampled:
        if len(entries) % 256 == 0:
            check_cancel()
        if (
            config.duplicate_suppression_enabled
            and hash_counts.get(candidate.hash_value, 0) >= config.duplicate_hash_limit
        ):
            duplicate_suppressed += 1
            continue
        payload = (
            f"{asset_id}:{audio_stream_index}:{candidate.clock_run_id}:{candidate.anchor_sample_index}:"
            f"{candidate.target_sample_index}:{candidate.hash_value}:"
            f"{candidate.anchor_frequency_bin}:{candidate.target_frequency_bin}"
        )
        fingerprint_id = _stable_id("audio-fingerprint", payload)
        if fingerprint_id in seen:
            duplicate_suppressed += 1
            continue
        seen.add(fingerprint_id)
        entries.append(
            FingerprintEntry(
                fingerprint_id=fingerprint_id,
                hash_value=candidate.hash_value,
                clock_run_id=candidate.clock_run_id,
                anchor_sample_index=str(candidate.anchor_sample_index),
                anchor_time_us=candidate.anchor_time_us,
                target_sample_index=str(candidate.target_sample_index),
                target_time_us=candidate.target_time_us,
                anchor_frequency_bin=candidate.anchor_frequency_bin,
                target_frequency_bin=candidate.target_frequency_bin,
                anchor_frequency_quantized=candidate.anchor_frequency_quantized,
                target_frequency_quantized=candidate.target_frequency_quantized,
                time_delta_quantized=candidate.time_delta_quantized,
                anchor_band=candidate.anchor_band,
                target_band=candidate.target_band,
                reliability_score=float(candidate.reliability_score),
            )
        )
        hash_counts[candidate.hash_value] = hash_counts.get(candidate.hash_value, 0) + 1
    density = (len(entries) * config.rate_hz) / decoded_sample_count
    repeated = sum(max(0, count - 1) for count in all_hash_counts.values())
    periodic_ratio = repeated / max(sum(all_hash_counts.values()), 1)
    return AudioFingerprintObject(
        fingerprint_object_id=fingerprint_object_id,
        config_sha256=config.sha256,
        asset_id=asset_id,
        source_sha256=source_sha256,
        audio_stream_index=audio_stream_index,
        time_mapping_id=time_mapping_id,
        state="AVAILABLE" if entries else "UNAVAILABLE",
        reason_code=None if entries else (reason_code or "NO_FINGERPRINTS"),
        peaks=peak_records,
        entries=tuple(entries),
        peak_count=len(peak_records),
        fingerprint_count=len(entries),
        fingerprint_density_per_second=density,
        duplicate_suppressed_count=duplicate_suppressed,
        periodic_hash_ratio=periodic_ratio,
        trusted_ranges=trusted_ranges,
    )


__all__ = ["TimedPeak", "build_fingerprint"]
