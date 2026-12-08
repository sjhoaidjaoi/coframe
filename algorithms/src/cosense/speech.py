"""Map authorized speech hypotheses through exact CoAudio PCM clock runs."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from coaudio import VERSION as COAUDIO_VERSION
from coaudio.contracts import AudioAnalysisResult, PcmClockRun
from coaudio.features import PcmChunk
from coframe_contracts.time import TimeBase, ticks_to_us
from cosense.contracts import TranscriptSegment

RATE = 16_000
CORE_SAMPLES = 12 * RATE
CONTEXT_SAMPLES = RATE


@dataclass(frozen=True, slots=True)
class SpeechGrant:
    asset_id: str
    source_sha256: str
    reference: str
    purpose: str
    active: bool

    def allows(self, asset_id: str, source_sha256: str) -> bool:
        return (
            self.active
            and self.purpose == "LOCAL_ASR"
            and bool(self.reference.strip())
            and self.asset_id == asset_id
            and self.source_sha256 == source_sha256
        )


@dataclass(frozen=True, slots=True)
class SpeechWindow:
    clock_run_id: str
    exact_start: Fraction
    core_start_offset: int
    core_end_offset: int
    samples: np.ndarray

    def source_time(self, window_us: int) -> int:
        value = self.exact_start + Fraction(window_us, 1_000_000)
        return ticks_to_us(value.numerator, TimeBase(1, value.denominator))

    @property
    def duration_us(self) -> int:
        return self.samples.size * 1_000_000 // RATE


@dataclass(frozen=True, slots=True)
class SpeechHypothesis:
    start_us: int
    end_us: int
    text: str


def speech_windows(
    analysis: AudioAnalysisResult,
    chunks: Iterable[PcmChunk],
    grant: SpeechGrant,
    check_cancel: Callable[[], None] | None = None,
) -> Iterator[SpeechWindow]:
    if not grant.allows(analysis.asset_id, analysis.source_sha256):
        raise PermissionError("ASR_PURPOSE_NOT_AUTHORIZED")
    if analysis.algorithm_version != COAUDIO_VERSION or analysis.stream is None:
        return
    if not analysis.valid_ranges:
        return
    metadata = analysis.stream
    origin = Fraction(
        metadata.video_first_pts * metadata.video_time_base.num, metadata.video_time_base.den
    )
    iterator = iter(chunks)
    for run in analysis.clock_runs:
        yield from _run_windows(run, iterator, analysis.valid_ranges, origin, check_cancel)
    if next(iterator, None) is not None:
        raise ValueError("PCM_REPLAY_HAS_EXTRA_SAMPLES")


def _run_windows(
    run: PcmClockRun,
    chunks: Iterator[PcmChunk],
    valid_ranges: tuple[tuple[int, int], ...],
    origin: Fraction,
    check_cancel: Callable[[], None] | None,
) -> Iterator[SpeechWindow]:
    trusted = bool(run.time_reliable) and any(
        start < run.end_relative_time_us and run.first_sample_relative_time_us < end
        for start, end in valid_ranges
    )
    first = int(run.first_decoded_sample_index)
    start_pts = int(run.pcm_start_pts)
    run_samples = run.sample_count
    pos = base = core = 0
    buffer = np.empty(0, dtype=np.int16)
    while pos < run_samples:
        if check_cancel:
            check_cancel()
        chunk = next(chunks, None)
        if (
            chunk is None
            or chunk.decoded_sample_index != first + pos
            or chunk.start_pts != start_pts + pos
            or Fraction(chunk.time_base_num, chunk.time_base_den) != Fraction(1, RATE)
            or chunk.sample_count > min(65536, run_samples - pos)
        ):
            raise ValueError("PCM_REPLAY_CLOCK_MISMATCH")
        pos += chunk.sample_count
        if not trusted:
            continue
        buffer = np.concatenate((buffer, chunk.samples))
        while core < run_samples:
            core_end = min(core + CORE_SAMPLES, run_samples)
            right = min(core_end + CONTEXT_SAMPLES, run_samples)
            if pos < right:
                break
            left = max(0, core - CONTEXT_SAMPLES)
            samples = buffer[left - base : right - base].copy()
            window = SpeechWindow(
                run.clock_run_id,
                Fraction(start_pts + left, RATE) - origin,
                core - left,
                core_end - left,
                samples,
            )
            # CoAudio supplies the active ranges and the local gate handles silent windows
            # within a longer active run.
            if (
                samples.size
                and np.max(np.abs(samples.astype(np.int32))) >= 4
                and any(
                    a < window.source_time(window.duration_us) and window.source_time(0) < b
                    for a, b in valid_ranges
                )
            ):
                yield window
            core = core_end
            next_left = max(0, core - CONTEXT_SAMPLES)
            buffer = buffer[next_left - base :].copy()
            base = next_left


def map_segments(
    window: SpeechWindow, hypotheses: Iterable[SpeechHypothesis]
) -> tuple[tuple[TranscriptSegment, ...], int]:
    segments: list[TranscriptSegment] = []
    rejected = 0
    for row in hypotheses:
        text = row.text.strip()
        if not text or not 0 <= row.start_us < row.end_us <= window.duration_us:
            rejected += 1
            continue
        midpoint = Fraction((row.start_us + row.end_us) * RATE, 2_000_000)
        if not window.core_start_offset <= midpoint < window.core_end_offset:
            continue
        start, end = window.source_time(row.start_us), window.source_time(row.end_us)
        if segments and start < segments[-1].end_us:
            rejected += 1
            continue
        segments.append(
            TranscriptSegment(
                clock_run_id=window.clock_run_id,
                start_us=start,
                end_us=end,
                text=text,
                timestamp_granularity="SEGMENT",
            )
        )
    return tuple(segments), rejected
