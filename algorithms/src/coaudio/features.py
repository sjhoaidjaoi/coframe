"""Bounded streaming PCM features and local time-frequency peaks."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

import numpy as np

from coaudio.contracts import AudioFeatureConfig

EPSILON = 1e-12


@dataclass(frozen=True, slots=True)
class PcmChunk:
    samples: np.ndarray
    start_pts: int
    time_base_num: int
    time_base_den: int
    decoded_sample_index: int

    def __post_init__(self) -> None:
        if self.samples.dtype != np.int16 or self.samples.ndim != 1 or self.samples.size == 0:
            raise ValueError("CoAudio PCM chunks must be non-empty mono int16 arrays")
        if self.time_base_num <= 0 or self.time_base_den <= 0:
            raise ValueError("CoAudio PCM time base must be positive")
        if self.decoded_sample_index < 0:
            raise ValueError("CoAudio decoded sample index must be non-negative")

    @property
    def sample_count(self) -> int:
        return int(self.samples.size)

    @property
    def end_pts(self) -> int:
        return self.start_pts + self.sample_count

    def sample_offset_seconds(self, offset: int) -> Fraction:
        return Fraction((self.start_pts + offset) * self.time_base_num, self.time_base_den)


@dataclass(frozen=True, slots=True)
class PeakCandidate:
    local_sample_index: int
    time_offset_seconds: Fraction
    frequency_bin: int
    frequency_hz: float
    band_index: int
    prominence_db: float
    reliability_score: float


@dataclass(frozen=True, slots=True)
class FrameFeatures:
    start_sample_index: int
    sample_count: int
    start_offset_seconds: Fraction
    end_offset_seconds: Fraction
    rms_dbfs: float
    peak_dbfs: float
    zero_crossing_rate: float
    spectral_centroid_hz: float
    spectral_bandwidth_hz: float
    spectral_flux: float
    spectral_flatness: float
    band_energy_dbfs: tuple[float, ...]
    information_score: float
    silent: bool
    active: bool
    peaks: tuple[PeakCandidate, ...]


def _safe_db(value: float) -> float:
    return max(-140.0, 20 * math.log10(max(value, EPSILON)))


def _band_ranges(rate_hz: int, bin_count: int, band_count: int) -> tuple[tuple[int, int], ...]:
    usable = np.geomspace(80.0, min(7600.0, rate_hz / 2), band_count + 1)
    bins = np.unique(
        np.clip(np.round(usable * 2 * (bin_count - 1) / rate_hz).astype(np.int64), 1, bin_count)
    )
    if len(bins) < band_count + 1:
        linear = np.linspace(1, bin_count, band_count + 1, dtype=np.int64)
        bins = np.unique(np.concatenate((bins, linear)))
    return tuple((int(left), int(right)) for left, right in pairwise(bins) if right > left)


def select_local_peaks(
    power: np.ndarray,
    *,
    rate_hz: int,
    window_start: Fraction,
    sample_offset: int,
    config: AudioFeatureConfig,
) -> tuple[PeakCandidate, ...]:
    """Select deterministic local maxima subject to adaptive floor and band quotas."""

    if power.size < 8:
        return ()
    log_power = 10 * np.log10(np.maximum(power, EPSILON))
    radius = config.peak_neighborhood_bins
    padded = np.pad(log_power, (radius, radius), mode="edge")
    local_floor = (
        np.median(
            np.lib.stride_tricks.sliding_window_view(padded, 2 * radius + 1),
            axis=1,
        )
        if config.adaptive_noise_floor_enabled
        else np.full(log_power.shape, float(np.median(log_power)), dtype=np.float64)
    )
    prominence = log_power - local_floor
    local_maximum = np.zeros(log_power.shape, dtype=bool)
    local_maximum[2:-2] = (
        (log_power[2:-2] > log_power[1:-3])
        & (log_power[2:-2] >= log_power[3:-1])
        & (log_power[2:-2] > local_floor[2:-2] + config.peak_prominence_db)
    )
    bands = _band_ranges(rate_hz, power.size, config.spectral_band_count)
    selected: list[PeakCandidate] = []
    for band_index, (left, right) in enumerate(bands):
        candidates = np.flatnonzero(local_maximum[left:right]) + left
        if not candidates.size:
            continue
        ordered = sorted(
            (int(index) for index in candidates),
            key=lambda index: (-float(prominence[index]), int(index)),
        )
        if config.band_density_limit_enabled:
            ordered = ordered[: config.max_peaks_per_band]
        for index in ordered:
            score = float(np.clip((prominence[index] - config.peak_prominence_db) / 24, 0, 1))
            selected.append(
                PeakCandidate(
                    local_sample_index=sample_offset,
                    time_offset_seconds=window_start,
                    frequency_bin=index,
                    frequency_hz=index * rate_hz / (2 * (power.size - 1)),
                    band_index=band_index,
                    prominence_db=float(prominence[index]),
                    reliability_score=score,
                )
            )
    return tuple(sorted(selected, key=lambda row: (row.local_sample_index, row.frequency_bin)))


def analyze_window(
    samples: np.ndarray,
    *,
    window: np.ndarray,
    rate_hz: int,
    start_sample_index: int,
    start_offset_seconds: Fraction,
    previous_power: np.ndarray | None,
    config: AudioFeatureConfig,
    valid_sample_count: int | None = None,
) -> tuple[FrameFeatures, np.ndarray]:
    valid_count = samples.size if valid_sample_count is None else valid_sample_count
    if not 1 <= valid_count <= samples.size:
        raise ValueError("CoAudio valid window sample count is outside the padded window")
    normalized = samples[:valid_count].astype(np.float64) / 32768.0
    rms = float(np.sqrt(np.mean(normalized * normalized)))
    peak = float(np.max(np.abs(normalized), initial=0.0))
    signs = normalized >= 0
    zero_crossing_rate = float(np.mean(signs[1:] != signs[:-1])) if normalized.size > 1 else 0.0
    spectrum = np.fft.rfft(samples.astype(np.float64) / 32768.0 * window)
    power = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag).astype(np.float64)
    frequencies = np.fft.rfftfreq(samples.size, d=1 / rate_hz)
    total = float(power.sum())
    if total <= EPSILON:
        centroid = 0.0
        bandwidth = 0.0
        flatness = 0.0
    else:
        distribution = power / total
        centroid = float(np.dot(frequencies, distribution))
        bandwidth = float(np.sqrt(np.dot((frequencies - centroid) ** 2, distribution)))
        flatness = float(
            np.clip(
                np.exp(np.mean(np.log(power + EPSILON))) / max(float(np.mean(power)), EPSILON),
                0,
                1,
            )
        )
    if previous_power is None or previous_power.shape != power.shape:
        flux = 0.0
    else:
        positive = np.maximum(power - previous_power, 0)
        flux = float(np.sqrt(np.mean(positive * positive)) / max(float(np.mean(power)), EPSILON))
        flux = min(flux, 1.0)
    bands = _band_ranges(rate_hz, power.size, config.spectral_band_count)
    band_energy = tuple(
        10
        * math.log10(
            max(float(np.mean(power[left:right])) / max((samples.size / 2) ** 2, 1), EPSILON)
        )
        for left, right in bands
    )
    rms_dbfs = _safe_db(rms)
    silent = rms_dbfs <= config.silence_dbfs
    active = peak > config.activity_peak
    information = float(
        np.clip(
            0.45 * (1 - flatness)
            + 0.30 * np.clip(flux / 0.05, 0, 1)
            + 0.25 * np.clip(bandwidth / max(rate_hz / 2, 1), 0, 1),
            0,
            1,
        )
    )
    peaks = (
        select_local_peaks(
            power,
            rate_hz=rate_hz,
            window_start=start_offset_seconds,
            sample_offset=start_sample_index,
            config=config,
        )
        if active and not silent
        else ()
    )
    end_seconds = start_offset_seconds + Fraction(valid_count, rate_hz)
    return (
        FrameFeatures(
            start_sample_index=start_sample_index,
            sample_count=valid_count,
            start_offset_seconds=start_offset_seconds,
            end_offset_seconds=end_seconds,
            rms_dbfs=rms_dbfs,
            peak_dbfs=_safe_db(peak),
            zero_crossing_rate=zero_crossing_rate,
            spectral_centroid_hz=centroid,
            spectral_bandwidth_hz=bandwidth,
            spectral_flux=flux,
            spectral_flatness=flatness,
            band_energy_dbfs=band_energy,
            information_score=information,
            silent=silent,
            active=active,
            peaks=peaks,
        ),
        power,
    )


__all__ = ["FrameFeatures", "PcmChunk", "PeakCandidate", "analyze_window"]
