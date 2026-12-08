"""Motion-aware fade onset on top of the frozen v0.2.2 transition templates."""

from __future__ import annotations

import cv2
import numpy as np
from numpy.typing import NDArray

from coshot_explain.signals import Explanation, Observation, blocks, shape_correlation
from coshot_explain.transition import TransitionDetector as BaseTransitionDetector


class TransitionDetector(BaseTransitionDetector):
    """Allow a fade onset when a moving foreground only perturbs local tiles."""

    def __init__(
        self,
        still_threshold: float = 0.0038,
        maximum_ms: int = 700,
        *,
        motion_onset: bool = True,
        minimum_block_drop: float = 0.008,
        minimum_negative_fraction: float = 0.55,
        maximum_previous_step: float = 0.035,
        minimum_structure_correlation: float = 0.82,
    ) -> None:
        super().__init__(still_threshold, maximum_ms)
        self.motion_onset = motion_onset
        self.minimum_block_drop = minimum_block_drop
        self.minimum_negative_fraction = minimum_negative_fraction
        self.maximum_previous_step = maximum_previous_step
        self.minimum_structure_correlation = minimum_structure_correlation
        self.last_onset: dict[str, float | str | bool] = {}

    def _possible_fade_onset(
        self, earlier: Observation, before: Observation, start: Observation
    ) -> bool:
        base = super()._possible_fade_onset(earlier, before, start)
        previous_step = float(np.mean(np.abs(earlier.grey - before.grey)))
        correlation = shape_correlation(before, start)
        aligned, shift, response = self._align(before, start)
        aligned_blocks = blocks(aligned)
        deltas = (start.blocks - aligned_blocks).mean(axis=1)
        luminance_change = start.luminance - before.luminance
        direction = 1 if luminance_change >= 0 else -1
        block_change = abs(float(np.median(deltas)))
        directional_fraction = float(np.mean(deltas * direction >= 0.001))
        robust = (
            self.motion_onset
            and abs(luminance_change) >= self.minimum_block_drop
            and block_change >= self.minimum_block_drop
            and directional_fraction >= self.minimum_negative_fraction
            and previous_step <= self.maximum_previous_step
            and correlation >= self.minimum_structure_correlation
        )
        fade_amplitude_present = abs(luminance_change) >= self.minimum_block_drop
        accepted = base or robust
        self.last_onset = {
            "base_gate": base,
            "motion_aware_gate": robust,
            "fade_amplitude_present": fade_amplitude_present,
            "selected_gate": ("BASE" if base else ("MOTION_AWARE" if robust else "REJECTED")),
            "luminance_change": luminance_change,
            "block_change": block_change,
            "directional_block_fraction": directional_fraction,
            "previous_step_mae": previous_step,
            "structure_correlation": correlation,
            "phase_response": float(response),
            "phase_shift_x": float(shift[0]),
            "phase_shift_y": float(shift[1]),
        }
        return accepted

    def evaluate(
        self,
        past: list[Observation],
        future: list[Observation],
        *,
        eof: bool = False,
    ) -> Explanation | None:
        self.last_onset = {}
        result = super().evaluate(past, future, eof=eof)
        if result is None:
            return None
        if result.kind in {"FADE_IN", "FADE_OUT"}:
            before = past[-1]
            end = result.end_frame
            if end is None:
                return None
            end_index = next(
                index
                for index, frame in enumerate(future)
                if frame.frame.frame_index == end.frame_index
            )
            after = future[end_index]
            active = future[:end_index]
            if not active:
                return None
            vector = after.rgb - before.rgb
            rgb = np.stack([frame.rgb for frame in active])
            denominator = float(np.mean(vector**2))
            if denominator <= 1e-8:
                return None
            alpha = np.mean((rgb - before.rgb) * vector, axis=(1, 2, 3)) / denominator
            if float(alpha[0]) < 0.03:
                return None
        return result.model_copy(
            update={
                "evidence": {
                    **result.evidence,
                    **self.last_onset,
                    "onset_registration": "PHASE_CORRELATION_WHEN_RELIABLE",
                }
            }
        )

    @staticmethod
    def _align(
        before: Observation, start: Observation
    ) -> tuple[NDArray[np.float32], tuple[float, float], float]:
        shift, response = cv2.phaseCorrelate(before.grey, start.grey)
        limit = min(before.grey.shape) / 10
        if (
            np.all(np.isfinite(shift))
            and np.isfinite(response)
            and response >= 0.35
            and np.linalg.norm(shift) <= limit
        ):
            matrix = np.array([[1, 0, shift[0]], [0, 1, shift[1]]], dtype=np.float64)
            aligned = cv2.warpAffine(
                before.grey,
                matrix,
                (before.grey.shape[1], before.grey.shape[0]),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REFLECT,
            )
            return aligned.astype(np.float32), (float(shift[0]), float(shift[1])), float(response)
        return before.grey, (0.0, 0.0), float(response) if np.isfinite(response) else 0.0


__all__ = ["TransitionDetector"]
