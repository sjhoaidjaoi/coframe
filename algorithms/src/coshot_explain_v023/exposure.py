"""Distinguish abrupt exposure changes from structural shot changes."""

from __future__ import annotations

import numpy as np

from coshot_explain.signals import Explanation, Observation, explain, mae


class ExposureDetector:
    def __init__(self, minimum_luma_change: float = 0.045, maximum_fit_residual: float = 0.022):
        self.minimum_luma_change = minimum_luma_change
        self.maximum_fit_residual = maximum_fit_residual

    def evaluate(self, before: Observation, after: Observation) -> Explanation | None:
        change = after.luminance - before.luminance
        if abs(change) < self.minimum_luma_change or before.texture < 0.025:
            return None
        ratio = after.texture / max(before.texture, 1e-8)
        if not 0.55 <= ratio <= 1.65:
            return None
        design = np.stack((before.grey.ravel(), np.ones(before.grey.size, np.float32)), axis=1)
        gain, offset = np.linalg.lstsq(design, after.grey.ravel(), rcond=None)[0]
        if not 0.42 <= gain <= 1.85:
            return None
        predicted = np.clip(before.grey * gain + offset, 0, 1)
        residual = float(np.abs(predicted - after.grey).mean())
        if residual > self.maximum_fit_residual:
            return None
        return explain(
            "EXPOSURE_CHANGE",
            after,
            None,
            0.88,
            "ABRUPT_GLOBAL_INTENSITY_MAP_WITH_STRUCTURE_PRESERVED",
            {"before": [before], "after": [after]},
            luminance_change=change,
            intensity_gain=float(gain),
            intensity_offset=float(offset),
            normalized_rgb_error=mae(predicted, after.grey),
            residual=residual,
            texture_ratio=ratio,
        )


__all__ = ["ExposureDetector"]
