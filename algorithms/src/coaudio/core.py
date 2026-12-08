"""Streaming CoAudio analysis over exact, independently anchored PCM runs."""

from __future__ import annotations

import hashlib
import math
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fractions import Fraction
from statistics import median
from typing import Literal

import numpy as np

from coaudio.contracts import (
    ALGORITHM_VERSION,
    AudioAnalysisResult,
    AudioFeatureConfig,
    AudioQuality,
    AudioStreamMetadata,
    PcmClockRun,
    RationalTimeBase,
    RunBoundary,
)
from coaudio.features import FrameFeatures, PcmChunk, analyze_window
from coaudio.fingerprint import TimedPeak, build_fingerprint
from coframe_contracts.time import TimeBase, ticks_to_us

MAX_DECODED_SAMPLES = 16_000 * 3600


class CoAudioCancelled(RuntimeError):
    """Raised when a caller cancels a decoding or analysis stream."""


@dataclass(frozen=True, slots=True)
class AudioAnalysis:
    result: AudioAnalysisResult
    energy_times_us: tuple[int, ...]
    energy_rms_db: tuple[float, ...]
    band_energy_db: tuple[tuple[float, ...], ...]


def _stable_id(prefix: str, payload: str) -> str:
    return hashlib.sha256(f"{prefix}:{payload}".encode()).hexdigest()


def _fraction_to_us(value: Fraction) -> int:
    return ticks_to_us(value.numerator, TimeBase(1, value.denominator))


def _db_median(values: list[float]) -> float | None:
    return float(median(values)) if values else None


def _clean_db(value: float) -> float:
    return max(-140.0, min(20.0, float(value)))


@dataclass(slots=True)
class _RunAccumulator:
    run_id: str
    start_pts: int
    time_base: Fraction
    first_sample_index: int
    first_seconds: Fraction
    boundary_before: RunBoundary
    buffer: list[np.ndarray] = field(default_factory=list)
    buffered_samples: int = 0
    buffer_first_sample_index: int = 0
    last_pts: int = 0
    last_start_pts: int = 0
    sample_count: int = 0
    previous_power: np.ndarray | None = None
    peaks: list[TimedPeak] = field(default_factory=list)
    active_ranges: list[tuple[int, int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.buffer_first_sample_index = self.first_sample_index
        self.last_pts = self.start_pts
        self.last_start_pts = self.start_pts

    def append(self, chunk: PcmChunk) -> None:
        if (
            chunk.start_pts != self.last_pts
            or Fraction(chunk.time_base_num, chunk.time_base_den) != self.time_base
        ):
            raise ValueError("CoAudio contiguous PCM run changed PTS or time base")
        if chunk.decoded_sample_index != self.first_sample_index + self.sample_count:
            raise ValueError("CoAudio decoded sample index is not contiguous within a run")
        self.buffer.append(chunk.samples.copy())
        self.buffered_samples += chunk.sample_count
        self.sample_count += chunk.sample_count
        self.last_pts = chunk.end_pts
        self.last_start_pts = chunk.start_pts

    def boundary_at(self, start_pts: int) -> RunBoundary:
        if start_pts > self.last_pts:
            return "FORWARD_GAP"
        if start_pts == self.last_start_pts:
            return "DUPLICATE_PTS"
        if start_pts < self.last_start_pts:
            return "BACKWARD_PTS"
        return "OVERLAP_PTS"

    def peek(self, count: int) -> np.ndarray:
        available = np.concatenate(self.buffer) if len(self.buffer) > 1 else self.buffer[0]
        return available[:count].copy()

    def drop(self, count: int) -> None:
        available = np.concatenate(self.buffer) if len(self.buffer) > 1 else self.buffer[0]
        remainder = available[count:].copy()
        self.buffer = [remainder] if remainder.size else []
        self.buffered_samples = int(remainder.size)
        self.buffer_first_sample_index += count

    def compact(self) -> None:
        if len(self.buffer) > 1:
            combined = np.concatenate(self.buffer)
            self.buffer = [combined] if combined.size else []


class CoAudio:
    """Extract local audio evidence without assuming every stream starts at zero."""

    def run(
        self,
        chunks: Iterable[PcmChunk],
        stream: AudioStreamMetadata,
        config: AudioFeatureConfig,
        *,
        cancel: Callable[[], bool] | None = None,
    ) -> AudioAnalysis:
        started = time.perf_counter()
        if stream.output_rate_hz != config.rate_hz:
            raise ValueError("CoAudio stream rate does not match the frozen analysis rate")
        if stream.video_first_time_us != stream.canonical_video_first_time_us:
            raise ValueError("CoAudio video origin does not match its rational timestamp")
        video_origin = Fraction(
            stream.video_first_pts * stream.video_time_base.num, stream.video_time_base.den
        )
        window = np.hanning(config.window_samples).astype(np.float64)
        runs: list[PcmClockRun] = []
        frames: list[FrameFeatures] = []
        all_peaks: list[TimedPeak] = []
        activity_by_run: dict[str, list[tuple[int, int]]] = {}
        energy_times: list[int] = []
        energy_rms: list[float] = []
        band_energy: list[tuple[float, ...]] = []
        current: _RunAccumulator | None = None
        decoded_samples = 0
        peak_buffer_samples = 0

        def check_cancel() -> None:
            if cancel is not None and cancel():
                raise CoAudioCancelled("CoAudio analysis cancelled")

        def relative_us(value: Fraction) -> int:
            return _fraction_to_us(value - video_origin)

        def emit_frame(run: _RunAccumulator, *, final: bool = False) -> None:
            nonlocal peak_buffer_samples
            minimum = config.minimum_short_window_samples if final else config.window_samples
            if run.buffered_samples < minimum:
                return
            valid_count = min(config.window_samples, run.buffered_samples)
            sample_start = run.buffer_first_sample_index
            raw = run.peek(valid_count)
            if raw.size < config.window_samples:
                raw = np.pad(raw, (0, config.window_samples - raw.size))
            sample_seconds = run.first_seconds + Fraction(
                sample_start - run.first_sample_index, config.rate_hz
            )
            features, run.previous_power = analyze_window(
                raw,
                window=window,
                rate_hz=config.rate_hz,
                start_sample_index=sample_start,
                start_offset_seconds=sample_seconds,
                previous_power=run.previous_power,
                config=config,
                valid_sample_count=valid_count,
            )
            frames.append(features)
            if features.active:
                run.active_ranges.append(
                    (
                        relative_us(features.start_offset_seconds),
                        relative_us(features.end_offset_seconds),
                    )
                )
            energy_times.append(relative_us(features.start_offset_seconds))
            energy_rms.append(_clean_db(features.rms_dbfs))
            band_energy.append(features.band_energy_dbfs)
            for peak in features.peaks:
                run.peaks.append(
                    TimedPeak(
                        clock_run_id=run.run_id,
                        sample_index=peak.local_sample_index,
                        time_us=relative_us(peak.time_offset_seconds),
                        frequency_bin=peak.frequency_bin,
                        frequency_hz=peak.frequency_hz,
                        band_index=peak.band_index,
                        prominence_db=peak.prominence_db,
                        reliability_score=peak.reliability_score,
                    )
                )
            peak_buffer_samples = max(peak_buffer_samples, run.buffered_samples)
            run.drop(valid_count if final else config.hop_samples)

        def close_run(run: _RunAccumulator) -> None:
            if run.buffered_samples >= config.minimum_short_window_samples:
                emit_frame(run, final=True)
            end_seconds = run.first_seconds + Fraction(run.sample_count, config.rate_hz)
            runs.append(
                PcmClockRun(
                    clock_run_id=run.run_id,
                    pcm_start_pts=str(run.start_pts),
                    pcm_time_base=RationalTimeBase(
                        num=run.time_base.numerator,
                        den=run.time_base.denominator,
                    ),
                    first_decoded_sample_index=str(run.first_sample_index),
                    end_decoded_sample_index_exclusive=str(
                        run.first_sample_index + run.sample_count
                    ),
                    first_sample_relative_time_us=relative_us(run.first_seconds),
                    end_relative_time_us=relative_us(end_seconds),
                    sample_count=run.sample_count,
                    discontinuity_before=run.boundary_before != "START",
                    boundary_before=run.boundary_before,
                    time_reliable=run.boundary_before in {"START", "FORWARD_GAP"},
                )
            )
            all_peaks.extend(run.peaks)
            activity_by_run[run.run_id] = run.active_ranges

        for chunk in chunks:
            check_cancel()
            if not isinstance(chunk, PcmChunk):
                raise TypeError("CoAudio input stream must yield PcmChunk values")
            if chunk.decoded_sample_index != decoded_samples:
                raise ValueError("CoAudio global decoded sample index is not contiguous")
            if decoded_samples + chunk.sample_count > MAX_DECODED_SAMPLES:
                raise ValueError("CoAudio decoded sample budget exceeded")
            if Fraction(chunk.time_base_num, chunk.time_base_den) != Fraction(1, config.rate_hz):
                raise ValueError("CoAudio PCM time base does not match the frozen output rate")
            expected_pts = current.last_pts if current is not None else None
            if current is None or chunk.start_pts != expected_pts:
                boundary = current.boundary_at(chunk.start_pts) if current is not None else "START"
                if current is not None:
                    close_run(current)
                run_seconds = Fraction(chunk.start_pts * chunk.time_base_num, chunk.time_base_den)
                current = _RunAccumulator(
                    run_id=_stable_id(
                        "audio-clock-run",
                        (
                            f"{stream.asset_id}:"
                            f"{stream.audio_stream_index}:{len(runs)}:{chunk.start_pts}:"
                            f"{chunk.time_base_num}/{chunk.time_base_den}"
                        ),
                    ),
                    start_pts=chunk.start_pts,
                    time_base=Fraction(chunk.time_base_num, chunk.time_base_den),
                    first_sample_index=chunk.decoded_sample_index,
                    first_seconds=run_seconds,
                    boundary_before=boundary,
                )
            current.append(chunk)
            decoded_samples += chunk.sample_count
            current.compact()
            while current.buffered_samples >= config.window_samples:
                check_cancel()
                before = current.buffered_samples
                emit_frame(current)
                if current.buffered_samples == before:
                    raise RuntimeError("CoAudio streaming window did not advance")
        check_cancel()
        if current is not None:
            close_run(current)
        if not runs:
            raise ValueError("CoAudio PCM stream was empty")

        runs = _exclude_clock_conflicts(runs)
        trusted_runs = {run.clock_run_id: run for run in runs if run.time_reliable}
        span_us = max(run.end_relative_time_us for run in runs) - min(
            run.first_sample_relative_time_us for run in runs
        )
        time_mapping_id = _stable_id(
            "audio-time-map",
            f"{stream.source_sha256}:{stream.video_origin_kind}:{stream.video_index_sha256}:"
            f"{video_origin}|"
            + "|".join(
                f"{row.clock_run_id}:{row.pcm_start_pts}:{row.first_sample_relative_time_us}:"
                f"{row.end_relative_time_us}:{row.sample_count}:{row.boundary_before}:"
                f"{row.time_reliable}"
                for row in runs
            ),
        )
        valid_ranges = _merge_ranges(
            interval for run_id in trusted_runs for interval in activity_by_run[run_id]
        )
        silent_count = sum(frame.silent for frame in frames)
        silence_ratio = silent_count / len(frames) if frames else 1.0
        clipping_ratio = (
            sum(
                math.pow(10, min(0, frame.peak_dbfs) / 20) >= config.clipping_level
                for frame in frames
            )
            / len(frames)
            if frames
            else 0.0
        )
        reason_codes: list[str] = []
        if not any(frame.active for frame in frames):
            reason_codes.append("DIGITAL_SILENCE")
        elif silence_ratio >= 0.98:
            reason_codes.append("SILENCE")
        if clipping_ratio >= 0.01:
            reason_codes.append("CLIPPING_OBSERVED")
        if len(trusted_runs) != len(runs):
            reason_codes.append("UNRELIABLE_PCM_TIME")
        information_values = [frame.information_score for frame in frames]
        information_score = float(median(information_values)) if information_values else None
        if information_score is not None and information_score < 0.08:
            reason_codes.append("LOW_INFORMATION")
        reason_codes.append("LOW_VOLUME_IS_NOT_INVALID")
        quality_risks = {
            "DIGITAL_SILENCE",
            "SILENCE",
            "CLIPPING_OBSERVED",
            "LOW_INFORMATION",
            "UNRELIABLE_PCM_TIME",
        }
        quality_state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN"] = (
            "UNKNOWN"
            if not frames or not any(frame.active for frame in frames)
            else ("PARTIAL" if quality_risks.intersection(reason_codes) else "AVAILABLE")
        )
        band_count = config.spectral_band_count
        band_medians = tuple(
            float(median(frame.band_energy_dbfs[index] for frame in frames)) if frames else -140.0
            for index in range(band_count)
        )
        quality = AudioQuality(
            state=quality_state,
            rms_dbfs_median=_db_median([frame.rms_dbfs for frame in frames]),
            peak_dbfs=max((frame.peak_dbfs for frame in frames), default=None),
            silence_ratio=silence_ratio,
            clipping_ratio=clipping_ratio,
            zero_crossing_rate_median=(
                float(median(frame.zero_crossing_rate for frame in frames)) if frames else None
            ),
            spectral_centroid_hz_median=(
                float(median(frame.spectral_centroid_hz for frame in frames)) if frames else None
            ),
            spectral_bandwidth_hz_median=(
                float(median(frame.spectral_bandwidth_hz for frame in frames)) if frames else None
            ),
            spectral_flux_median=(
                float(median(frame.spectral_flux for frame in frames)) if frames else None
            ),
            spectral_flatness_median=(
                float(median(frame.spectral_flatness for frame in frames)) if frames else None
            ),
            band_energy_dbfs={
                f"band_{index}": _clean_db(value) for index, value in enumerate(band_medians)
            },
            information_score=information_score,
            reason_codes=tuple(dict.fromkeys(reason_codes)),
        )
        fingerprint_reason = (
            "DIGITAL_SILENCE"
            if not any(frame.active for frame in frames)
            else ("SILENCE" if silence_ratio >= 0.98 else None)
        )
        fingerprint = build_fingerprint(
            [peak for peak in all_peaks if peak.clock_run_id in trusted_runs],
            asset_id=stream.asset_id,
            source_sha256=stream.source_sha256,
            audio_stream_index=stream.audio_stream_index,
            time_mapping_id=time_mapping_id,
            decoded_sample_count=decoded_samples,
            trusted_ranges=tuple(
                (row.first_sample_relative_time_us, row.end_relative_time_us)
                for row in trusted_runs.values()
            ),
            config=config,
            reason_code=fingerprint_reason or ("UNRELIABLE_PCM_TIME" if not trusted_runs else None),
            check_cancel=check_cancel,
        )
        if not any(frame.active for frame in frames):
            result_state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE", "FAILED"] = (
                "UNKNOWN"
            )
            reason_code = "SILENCE"
        elif fingerprint.state == "AVAILABLE":
            result_state = "AVAILABLE" if quality_state == "AVAILABLE" else "PARTIAL"
            reason_code = None
        else:
            result_state = "PARTIAL"
            reason_code = fingerprint.reason_code
        entry_bytes = 128
        peak_bytes = 96
        memory_estimate = (
            config.window_samples * 16
            + peak_buffer_samples * 2
            + len(all_peaks) * peak_bytes
            + len(fingerprint.entries) * entry_bytes
            + 4096
        )
        result = AudioAnalysisResult(
            config_sha256=config.sha256,
            asset_id=stream.asset_id,
            source_sha256=stream.source_sha256,
            state=result_state,
            reason_code=reason_code,
            stream=stream,
            first_real_decoded_sample_pts=str(int(runs[0].pcm_start_pts)),
            first_real_decoded_sample_relative_time_us=runs[0].first_sample_relative_time_us,
            time_mapping_id=time_mapping_id,
            clock_runs=tuple(runs),
            valid_ranges=valid_ranges,
            quality=quality,
            fingerprint=fingerprint,
            decoded_sample_count=decoded_samples,
            analysis_frames=len(frames),
            effective_audio_duration_us=sum(end - start for start, end in valid_ranges),
            decoded_pcm_duration_us=_fraction_to_us(Fraction(decoded_samples, config.rate_hz)),
            media_time_span_us=span_us,
            peak_memory_bytes_estimate=memory_estimate,
            processed_seconds=time.perf_counter() - started,
            resource_released=True,
        )
        return AudioAnalysis(
            result=result,
            energy_times_us=tuple(energy_times),
            energy_rms_db=tuple(energy_rms),
            band_energy_db=tuple(band_energy),
        )

    @staticmethod
    def no_audio(
        *,
        asset_id: str,
        source_sha256: str,
        config: AudioFeatureConfig,
        reason_code: str = "NO_AUDIO",
    ) -> AudioAnalysisResult:
        return AudioAnalysisResult(
            config_sha256=config.sha256,
            asset_id=asset_id,
            source_sha256=source_sha256,
            state="UNAVAILABLE",
            reason_code=reason_code,
            decoded_sample_count=0,
            analysis_frames=0,
            effective_audio_duration_us=0,
            peak_memory_bytes_estimate=0,
            processed_seconds=0,
        )


def _merge_ranges(ranges: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    ordered = sorted((start, end) for start, end in ranges if end > start)
    merged: list[tuple[int, int]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _exclude_clock_conflicts(runs: list[PcmClockRun]) -> list[PcmClockRun]:
    """Invalidate every run whose order or interval conflicts with another run."""

    starts = [int(run.pcm_start_pts) for run in runs]
    ends = [start + run.sample_count for start, run in zip(starts, runs, strict=True)]
    conflicting: set[int] = set()
    max_end = ends[0]
    for index in range(1, len(runs)):
        if starts[index] < max_end:
            conflicting.add(index)
        max_end = max(max_end, ends[index])
    min_start = starts[-1]
    for index in range(len(runs) - 2, -1, -1):
        if ends[index] > min_start:
            conflicting.add(index)
        min_start = min(min_start, starts[index])
    return [
        run.model_copy(update={"time_reliable": False}) if index in conflicting else run
        for index, run in enumerate(runs)
    ]


__all__ = ["ALGORITHM_VERSION", "AudioAnalysis", "CoAudio", "CoAudioCancelled"]
