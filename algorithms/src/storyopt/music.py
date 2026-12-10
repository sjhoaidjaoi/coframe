"""Lightweight deterministic music tempo, beat and energy analysis."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from storyopt.contracts import clamp


@dataclass(frozen=True, slots=True)
class MusicAnalysis:
    tempo_bpm: float
    beat_confidence: float
    beat_positions_us: tuple[int, ...]
    downbeat_positions_us: tuple[int, ...]
    energy_curve: tuple[float, ...]
    mood: tuple[str, ...]


def analyze_music_samples(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    minimum_bpm: float = 60.0,
    maximum_bpm: float = 180.0,
) -> MusicAnalysis:
    values = np.asarray(samples, dtype=np.float64)
    if values.ndim > 1:
        values = values.mean(axis=1)
    if values.size < sample_rate_hz:
        raise ValueError("Music analysis requires at least one second of audio")
    values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    peak = float(np.max(np.abs(values)))
    if peak > 1.0:
        values = values / peak
    frame = 1024
    hop = 512
    if values.size < frame:
        raise ValueError("Music analysis input is too short")
    windows = np.lib.stride_tricks.sliding_window_view(values, frame)[::hop]
    energy = np.sqrt(np.mean(windows**2, axis=1))
    lowpassed = np.convolve(
        values,
        np.ones(max(3, round(sample_rate_hz / 200)), dtype=np.float64)
        / max(3, round(sample_rate_hz / 200)),
        mode="same",
    )
    low_windows = np.lib.stride_tricks.sliding_window_view(lowpassed, frame)[::hop]
    low_energy = np.sqrt(np.mean(low_windows**2, axis=1))
    onset = 0.65 * np.maximum(
        0.0,
        np.diff(energy, prepend=energy[0]),
    ) + 0.35 * np.maximum(
        0.0,
        np.diff(low_energy, prepend=low_energy[0]),
    )
    if not np.any(onset > 0):
        return MusicAnalysis(
            tempo_bpm=0.0,
            beat_confidence=0.0,
            beat_positions_us=(),
            downbeat_positions_us=(),
            energy_curve=tuple(
                round(float(value), 6) for value in energy[:: max(1, sample_rate_hz // hop // 4)]
            ),
            mood=("LOW_ENERGY",),
        )
    onset = (onset - float(np.mean(onset))) / max(float(np.std(onset)), 1e-9)
    onset = np.maximum(0.0, onset)
    hop_seconds = hop / sample_rate_hz
    minimum_lag = max(1, round(60.0 / maximum_bpm / hop_seconds))
    maximum_lag = min(
        len(onset) - 1,
        round(60.0 / minimum_bpm / hop_seconds),
    )
    if maximum_lag <= minimum_lag:
        raise ValueError("Music analysis does not have enough frames for tempo search")
    best_lag = minimum_lag
    best_score = -1.0
    scores: list[float] = []
    for lag in range(minimum_lag, maximum_lag + 1):
        left = onset[:-lag]
        right = onset[lag:]
        denominator = float(np.sqrt(np.sum(left**2) * np.sum(right**2)))
        score = float(np.sum(left * right) / denominator) if denominator else 0.0
        scores.append(score)
        if score > best_score:
            best_score, best_lag = score, lag
    tempo_bpm = 60.0 / (best_lag * hop_seconds)
    confidence = clamp((best_score + 1.0) / 2.0)
    period_frames = best_lag
    phase_scores = [float(np.sum(onset[phase::period_frames])) for phase in range(period_frames)]
    phase = int(np.argmax(phase_scores))
    duration_seconds = values.size / sample_rate_hz
    beat_seconds = 60.0 / tempo_bpm
    beat_positions: list[int] = []
    current = phase * hop_seconds
    while current < duration_seconds:
        beat_positions.append(round(current * 1_000_000))
        current += beat_seconds
    downbeats = tuple(beat_positions[::4])
    section_hop = max(1, sample_rate_hz * 4)
    energy_curve = tuple(
        round(float(np.sqrt(np.mean(values[start : start + section_hop] ** 2))), 6)
        for start in range(0, values.size, section_hop)
        if values[start : start + section_hop].size
    )
    mean_energy = float(np.mean(energy_curve)) if energy_curve else 0.0
    mood = (
        ("LIGHT", "ENERGETIC", "TRAVEL")
        if tempo_bpm >= 100 and mean_energy >= 0.035
        else ("CALM", "CINEMATIC", "REFLECTIVE")
    )
    return MusicAnalysis(
        tempo_bpm=round(tempo_bpm, 3),
        beat_confidence=round(confidence, 6),
        beat_positions_us=tuple(beat_positions),
        downbeat_positions_us=downbeats,
        energy_curve=energy_curve,
        mood=mood,
    )


__all__ = ["MusicAnalysis", "analyze_music_samples"]
