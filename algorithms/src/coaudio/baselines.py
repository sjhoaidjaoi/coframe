"""Fair local-audio baselines for CoAudio engineering comparison."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coaudio.contracts import AudioFingerprintObject, FingerprintEntry
from coaudio.core import AudioAnalysis


@dataclass(frozen=True, slots=True)
class BaselineMatch:
    state: str
    offset_us: int | None
    score: float
    second_score: float
    reason_code: str


def _resample_track(
    times_us: tuple[int, ...],
    values: np.ndarray,
    *,
    step_us: int,
) -> tuple[np.ndarray, np.ndarray]:
    if len(times_us) < 2:
        return np.zeros(0, dtype=np.float64), np.zeros(0, dtype=np.float64)
    times = np.asarray(times_us, dtype=np.float64)
    grid = np.arange(times[0], times[-1] + step_us, step_us, dtype=np.float64)
    return grid, np.interp(grid, times, values)


def _resample_matrix(
    times_us: tuple[int, ...],
    values: np.ndarray,
    *,
    step_us: int,
) -> tuple[np.ndarray, np.ndarray]:
    if len(times_us) < 2 or values.shape[0] != len(times_us):
        return np.zeros(0, dtype=np.float64), np.zeros((0, values.shape[1]), dtype=np.float64)
    times = np.asarray(times_us, dtype=np.float64)
    grid = np.arange(times[0], times[-1] + step_us, step_us, dtype=np.float64)
    columns = [np.interp(grid, times, values[:, index]) for index in range(values.shape[1])]
    return grid, np.column_stack(columns)


def energy_correlation_match(
    left: AudioAnalysis,
    right: AudioAnalysis,
    *,
    max_offset_us: int = 5_000_000,
    step_us: int = 50_000,
) -> BaselineMatch:
    left_times, left_values = _resample_track(
        left.energy_times_us,
        np.asarray(left.energy_rms_db, dtype=np.float64),
        step_us=step_us,
    )
    right_times, right_values = _resample_track(
        right.energy_times_us,
        np.asarray(right.energy_rms_db, dtype=np.float64),
        step_us=step_us,
    )
    if min(left_values.size, right_values.size) < 4:
        return BaselineMatch("UNKNOWN", None, 0.0, 0.0, "INSUFFICIENT_ENERGY_TRACK")
    scores: list[tuple[float, int]] = []
    max_steps = max_offset_us // step_us
    right_origin = right_times[0]
    for lag_steps in range(-max_steps, max_steps + 1):
        lag_us = lag_steps * step_us
        target_start = left_times[0] + lag_us
        target_end = left_times[-1] + lag_us
        mask = (right_times >= target_start) & (right_times <= target_end)
        if int(mask.sum()) < 4:
            continue
        target_times = right_times[mask]
        left_index = np.clip(
            np.round((target_times - lag_us - left_times[0]) / step_us).astype(np.int64),
            0,
            left_values.size - 1,
        )
        candidate = right_values[mask]
        reference = left_values[left_index]
        if np.std(candidate) <= 1e-9 or np.std(reference) <= 1e-9:
            continue
        score = float(np.corrcoef(candidate, reference)[0, 1])
        offset = round(target_start - right_origin)
        scores.append((score, offset))
    if not scores:
        return BaselineMatch("NO_MATCH", None, 0.0, 0.0, "NO_ENERGY_OVERLAP")
    scores.sort(key=lambda item: (-item[0], item[1]))
    best_score, best_offset = scores[0]
    second = next(
        (score for score, offset in scores[1:] if abs(offset - best_offset) > max(step_us * 2, 1)),
        -1.0,
    )
    state = "MATCHED" if best_score >= 0.65 and best_score - second >= 0.08 else "AMBIGUOUS"
    return BaselineMatch(state, best_offset, best_score, second, "ENERGY_CORRELATION")


def spectral_feature_match(
    left: AudioAnalysis,
    right: AudioAnalysis,
    *,
    max_offset_us: int = 5_000_000,
    step_us: int = 50_000,
) -> BaselineMatch:
    if not left.band_energy_db or not right.band_energy_db:
        return BaselineMatch("UNKNOWN", None, 0.0, 0.0, "NO_SPECTRAL_FEATURES")
    left_values = np.asarray(left.band_energy_db, dtype=np.float64)
    right_values = np.asarray(right.band_energy_db, dtype=np.float64)
    left_values -= np.median(left_values, axis=0, keepdims=True)
    right_values -= np.median(right_values, axis=0, keepdims=True)
    left_times, left_values = _resample_matrix(
        left.energy_times_us,
        left_values,
        step_us=step_us,
    )
    right_times, right_values = _resample_matrix(
        right.energy_times_us,
        right_values,
        step_us=step_us,
    )
    if min(left_values.shape[0], right_values.shape[0]) < 4:
        return BaselineMatch("UNKNOWN", None, 0.0, 0.0, "INSUFFICIENT_SPECTRAL_TRACK")
    scores: list[tuple[float, int]] = []
    for lag_us in range(-max_offset_us, max_offset_us + 1, step_us):
        target_start = left_times[0] + lag_us
        target_end = left_times[-1] + lag_us
        mask = (right_times >= target_start) & (right_times <= target_end)
        if int(mask.sum()) < 4:
            continue
        indices = np.clip(
            np.round((right_times[mask] - lag_us - left_times[0]) / step_us).astype(np.int64),
            0,
            left_values.shape[0] - 1,
        )
        reference = left_values[indices]
        candidate = right_values[mask]
        numerator = float(np.sum(reference * candidate))
        denominator = float(np.sqrt(np.sum(reference * reference) * np.sum(candidate * candidate)))
        if denominator <= 1e-9:
            continue
        scores.append((numerator / denominator, lag_us))
    if not scores:
        return BaselineMatch("NO_MATCH", None, 0.0, 0.0, "NO_SPECTRAL_OVERLAP")
    scores.sort(key=lambda item: (-item[0], item[1]))
    best, best_offset = scores[0]
    second = next(
        (score for score, offset in scores[1:] if abs(offset - best_offset) > step_us * 2),
        -1.0,
    )
    state = "MATCHED" if best >= 0.80 and best - second >= 0.05 else "AMBIGUOUS"
    return BaselineMatch(state, best_offset, best, second, "BAND_ENERGY_COSINE")


def fixed_threshold_peak_match(
    left: AudioFingerprintObject,
    right: AudioFingerprintObject,
    *,
    prominence_db: float = 9.0,
    bin_us: int = 20_000,
) -> BaselineMatch:
    """Use a single fixed absolute peak threshold with the same local pair encoding."""

    left_peaks = {(row.clock_run_id, row.sample_index, row.band_index): row for row in left.peaks}
    right_peaks = {(row.clock_run_id, row.sample_index, row.band_index): row for row in right.peaks}
    left_by_hash: dict[str, list[FingerprintEntry]] = {}
    right_by_hash: dict[str, list[FingerprintEntry]] = {}
    for row in left.entries:
        peak = left_peaks.get((row.clock_run_id, row.anchor_sample_index, row.anchor_band))
        if peak is not None and peak.prominence_db >= prominence_db:
            left_by_hash.setdefault(row.hash_value, []).append(row)
    for row in right.entries:
        peak = right_peaks.get((row.clock_run_id, row.anchor_sample_index, row.anchor_band))
        if peak is not None and peak.prominence_db >= prominence_db:
            right_by_hash.setdefault(row.hash_value, []).append(row)
    votes: dict[int, int] = {}
    comparisons = 0
    for hash_value in sorted(left_by_hash.keys() & right_by_hash.keys()):
        for left_row in left_by_hash[hash_value]:
            for right_row in right_by_hash[hash_value]:
                comparisons += 1
                if comparisons > 250_000:
                    break
                bin_index = (right_row.anchor_time_us - left_row.anchor_time_us) // bin_us
                votes[bin_index] = votes.get(bin_index, 0) + 1
            if comparisons > 250_000:
                break
        if comparisons > 250_000:
            break
    if not votes:
        return BaselineMatch("NO_MATCH", None, 0.0, 0.0, "NO_FIXED_PEAK_PAIRS")
    ordered = sorted(votes.items(), key=lambda item: (-item[1], item[0]))
    best_bin, best_count = ordered[0]
    second = ordered[1][1] if len(ordered) > 1 else 0
    score = best_count / max(sum(votes.values()), 1)
    state = "MATCHED" if best_count >= 8 and best_count >= second * 1.4 else "AMBIGUOUS"
    return BaselineMatch(
        state,
        best_bin * bin_us + bin_us // 2,
        score,
        second / max(sum(votes.values()), 1),
        "FIXED_THRESHOLD_PEAK_PAIRING",
    )


__all__ = [
    "BaselineMatch",
    "energy_correlation_match",
    "fixed_threshold_peak_match",
    "spectral_feature_match",
]
