"""CoShot v0.2.3 local change scoring on exact PTS and compact robust statistics."""

from __future__ import annotations

from bisect import bisect_left
from collections import deque
from collections.abc import Sequence
from fractions import Fraction
from typing import cast

import numpy as np

from coshot import CoShot
from coshot.detector import _Background, _compare, _normalize, _reduce, _Signal
from coshot.features import CHANNELS, TILES, FloatArray, FrameFeatures


def _background(values: Sequence[FloatArray]) -> _Background:
    floors = np.array([0.022, 0.065, 0.085], dtype=np.float32)[:, None]
    if len(values) < 4:
        return _Background(np.zeros((len(CHANNELS), TILES), np.float32), floors, len(values))
    stack = np.stack(values, axis=-1)
    counts = np.count_nonzero(~np.isnan(stack), axis=-1)
    middle = np.stack((np.maximum(counts - 1, 0) // 2, counts // 2), axis=-1)

    def median_of_columns(samples: FloatArray) -> FloatArray:
        ordered = np.sort(samples, axis=-1)
        return np.take_along_axis(ordered, middle, axis=-1).mean(axis=-1)

    # NaNs sort last, and subtracting a finite median preserves the missing-data mask.
    median = median_of_columns(stack)
    mad = median_of_columns(np.abs(stack - median[..., None]))
    center = np.nan_to_num(median)
    scale = np.maximum(1.4826 * np.nan_to_num(mad), floors)
    return _Background(center, scale, len(values))


def _nearest_anchor(
    frames: deque[FrameFeatures], target: int, units_per_tick: int
) -> FrameFeatures:
    # PTS is strictly increasing. Search for the first tick at or above the exact target.
    right = bisect_left(frames, -(-target // units_per_tick), key=lambda frame: frame.frame.pts)
    if right == 0:
        return frames[0]
    if right == len(frames):
        return frames[-1]
    earlier, later = frames[right - 1], frames[right]
    if target - earlier.frame.pts * units_per_tick < later.frame.pts * units_per_tick - target:
        return earlier
    return later  # Match the original newest-first scan on ties.


class OptimizedCoShot(CoShot):
    """Reuse the frozen detector lifecycle and validation with faster live scores."""

    def _signal(
        self,
        current: FrameFeatures,
        frames: deque[FrameFeatures],
        history: dict[tuple[int, int], deque[tuple[Fraction, FloatArray]]],
    ) -> _Signal:
        # The inherited analyzer creates an empty mapping and delegates all access here.
        scaled_history = cast(dict[tuple[int, int], deque[tuple[int, FloatArray]]], history)
        cfg = self.config
        # A verified stream shares one time base. Scale PTS and millisecond offsets
        # into the same integer units so VFR and sub-tick targets stay exact.
        units_per_tick = current.frame.time_base_num * 1000
        units_per_ms = current.frame.time_base_den
        now = current.frame.pts * units_per_tick
        previous = frames[-1]
        age = now - previous.frame.pts * units_per_tick
        oldest = now - cfg.background_ms * units_per_ms
        newest = now - cfg.guard_ms * units_per_ms
        buckets = (0, 40, 80, 150, 500)

        def score(anchor: FrameFeatures, scale: int) -> tuple[float, _Background]:
            gap = now - anchor.frame.pts * units_per_tick
            bucket = sum(gap > limit * units_per_ms for limit in buckets)
            samples = scaled_history.setdefault(
                (scale, bucket), deque(maxlen=cfg.background_frames)
            )
            background = _background([value for at, value in samples if oldest <= at <= newest])
            observation = _compare(anchor, current, cfg)
            z, _ = _reduce(_normalize(observation, background))
            # Seed a quiet history conservatively. Once seeded, retain the observed local noise.
            if z < cfg.peak_threshold * 2 or background.count < 4:
                samples.append((now, observation))
            return z, background

        neighbor, background = score(previous, 0)
        anchors = {}
        if cfg.use_scales:
            for scale in (100, 250, 500):
                target = now - scale * units_per_ms
                anchor = _nearest_anchor(frames, target, units_per_tick)
                distance = abs(anchor.frame.pts * units_per_tick - target)
                if distance <= min(55, scale // 2) * units_per_ms:
                    anchors[str(scale)] = score(anchor, scale)[0]
        if age > cfg.gap_ms * units_per_ms:
            anchors["gap"] = float(Fraction(age, 1000 * units_per_ms))
        return _Signal(current, neighbor, anchors, background)
