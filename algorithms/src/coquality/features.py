"""Bounded CPU-only visual evidence for CoQuality."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import cv2
import numpy as np

from coquality.contracts import CoQualityConfig
from shot_baselines.contracts import FrameIdentity, FrameSample


@dataclass(frozen=True, slots=True)
class FrameQualitySignal:
    identity: FrameIdentity
    sharpness: float | None
    sharpness_raw: float
    exposure: float | None
    exposure_raw: float
    mean_luma: float
    dark_fraction: float
    bright_fraction: float
    clipped_fraction: float
    dynamic_range: float
    texture_evidence: float
    visual_information: float
    dominant_flat_fraction: float
    repeat_delta: float | None
    exact_repeat: bool
    motion_stability: float | None
    motion_residual: float | None
    motion_inlier_fraction: float | None
    motion_dx_fraction: float
    motion_dy_fraction: float
    motion_rotation_degrees: float
    motion_scale_change: float
    motion_fast: bool
    motion_unknown_reason: str | None
    occlusion_onset: bool

    @property
    def severe_black(self) -> bool:
        return self.mean_luma <= 0.035 and self.dark_fraction >= 0.985

    @property
    def severe_dark(self) -> bool:
        return self.dark_fraction >= 0.985 and self.visual_information <= 0.08

    @property
    def severe_bright(self) -> bool:
        return self.bright_fraction >= 0.985 and self.clipped_fraction >= 0.92


class FrameQualityAnalyzer:
    """Stateful stream analyzer retaining only bounded scalar and small-image evidence."""

    def __init__(self, config: CoQualityConfig) -> None:
        self.config = config
        self._previous_grey: np.ndarray | None = None
        self._previous_motion_grey: np.ndarray | None = None
        self._previous_points: np.ndarray | None = None
        self._previous_flat_fraction: float | None = None

    @staticmethod
    def _resize_long_edge(grey: np.ndarray, long_edge: int) -> np.ndarray:
        height, width = grey.shape
        scale = long_edge / max(height, width)
        if scale >= 1:
            return grey
        return cv2.resize(
            grey,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )

    def _motion(
        self, grey: np.ndarray, config: CoQualityConfig
    ) -> tuple[
        float | None,
        float | None,
        float | None,
        float,
        float,
        float,
        float,
        bool,
        str | None,
    ]:
        reduced = self._resize_long_edge(grey, config.motion_long_edge)
        points: np.ndarray | None = cast(
            np.ndarray | None,
            cv2.goodFeaturesToTrack(
                reduced,
                maxCorners=config.max_motion_corners,
                qualityLevel=0.01,
                minDistance=3,
                blockSize=7,
            ),
        )
        if points is None or len(points) < config.min_motion_inliers:
            points = None
        previous_grey = self._previous_motion_grey
        previous_points = self._previous_points
        result: tuple[
            float | None,
            float | None,
            float | None,
            float,
            float,
            float,
            float,
            bool,
            str | None,
        ] = (None, None, None, 0.0, 0.0, 0.0, 0.0, False, "OPTICAL_FLOW_INSUFFICIENT")
        if previous_grey is not None and previous_points is not None and points is not None:
            forward, forward_mask, _ = cv2.calcOpticalFlowPyrLK(
                previous_grey,
                reduced,
                previous_points,
                None,
                winSize=(21, 21),
                maxLevel=3,
                criteria=(
                    cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT,
                    20,
                    0.01,
                ),
            )
            if forward is not None:
                backward, backward_mask, _ = cv2.calcOpticalFlowPyrLK(
                    reduced,
                    previous_grey,
                    forward,
                    None,
                    winSize=(21, 21),
                    maxLevel=3,
                    criteria=(
                        cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT,
                        20,
                        0.01,
                    ),
                )
                if backward is not None:
                    forward = forward.reshape(-1, 2)
                    backward = backward.reshape(-1, 2)
                    source = previous_points.reshape(-1, 2)
                    valid = forward_mask.reshape(-1).astype(bool) & backward_mask.reshape(
                        -1
                    ).astype(bool)
                    back_error = np.linalg.norm(backward - source, axis=1)
                    valid &= back_error <= 1.5
                    source = source[valid]
                    target = forward[valid]
                    if len(source) >= config.min_motion_inliers:
                        transform, inliers = cv2.estimateAffinePartial2D(
                            source,
                            target,
                            method=cv2.RANSAC,
                            ransacReprojThreshold=2.5,
                            maxIters=100,
                            confidence=0.99,
                            refineIters=10,
                        )
                        if transform is not None and inliers is not None:
                            mask = inliers.reshape(-1).astype(bool)
                            inlier_count = int(mask.sum())
                            inlier_fraction = inlier_count / len(source)
                            if inlier_count >= config.min_motion_inliers:
                                projected = (
                                    np.column_stack((source, np.ones(len(source)))) @ transform.T
                                )
                                residual_px = float(
                                    np.median(
                                        np.linalg.norm(projected[mask] - target[mask], axis=1)
                                    )
                                )
                                height, width = reduced.shape
                                diagonal = max(float(np.hypot(height, width)), 1.0)
                                residual_fraction = residual_px / diagonal
                                dx = float(transform[0, 2] / max(width, 1))
                                dy = float(transform[1, 2] / max(height, 1))
                                rotation = float(
                                    np.degrees(np.arctan2(transform[1, 0], transform[0, 0]))
                                )
                                scale_change = float(np.hypot(transform[0, 0], transform[1, 0]) - 1)
                                displacement = float(np.hypot(dx, dy))
                                fast = displacement >= config.fast_motion_fraction
                                reliability = inlier_fraction * np.exp(-residual_fraction / 0.0025)
                                if fast:
                                    result = (
                                        None,
                                        residual_px,
                                        inlier_fraction,
                                        dx,
                                        dy,
                                        rotation,
                                        scale_change,
                                        True,
                                        "FAST_MOTION_AMBIGUOUS",
                                    )
                                elif reliability < 0.28 and residual_fraction > 0.004:
                                    result = (
                                        None,
                                        residual_px,
                                        inlier_fraction,
                                        dx,
                                        dy,
                                        rotation,
                                        scale_change,
                                        False,
                                        "OPTICAL_FLOW_INSUFFICIENT",
                                    )
                                else:
                                    stability = float(
                                        np.clip(
                                            1.0
                                            - residual_fraction / 0.006
                                            + 0.20 * (reliability - 0.5),
                                            0,
                                            1,
                                        )
                                    )
                                    result = (
                                        stability,
                                        residual_px,
                                        inlier_fraction,
                                        dx,
                                        dy,
                                        rotation,
                                        scale_change,
                                        False,
                                        None,
                                    )
        self._previous_motion_grey = reduced
        self._previous_points = points
        return result

    def analyze(self, sample: FrameSample) -> FrameQualitySignal:
        image = sample.metadata.image
        source = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)
        grey = cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
        grey_float = grey.astype(np.float32) / 255
        mean_luma = float(grey_float.mean())
        dark_fraction = float(np.mean(grey <= 12))
        bright_fraction = float(np.mean(grey >= 243))
        clipped_fraction = float(np.mean((grey <= 6) | (grey >= 250)))
        p05, p95 = np.percentile(grey_float, (5, 95))
        dynamic_range = float(p95 - p05)

        lap_variance = float(cv2.Laplacian(grey_float, cv2.CV_32F).var())
        gx = cv2.Sobel(grey_float, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(grey_float, cv2.CV_32F, 0, 1, ksize=3)
        gradient = float(np.mean(np.hypot(gx, gy)))
        sharpness_raw = 0.65 * lap_variance + 0.35 * gradient
        sharpness_value = float(
            np.clip(
                0.72 * (1 - np.exp(-lap_variance / max(self.config.sharpness_scale, 1e-8)))
                + 0.28 * (1 - np.exp(-gradient / 0.035)),
                0,
                1,
            )
        )

        block = 8
        height = max(block, (grey.shape[0] // block) * block)
        width = max(block, (grey.shape[1] // block) * block)
        blocks = (
            grey_float[:height, :width]
            .reshape(height // block, block, width // block, block)
            .transpose(0, 2, 1, 3)
            .reshape(height // block, width // block, -1)
        )
        block_std = blocks.std(axis=2)
        flat_mask = block_std < 0.012
        texture_evidence = float(np.percentile(block_std, 75) / 0.06)
        dominant_flat_fraction = float(flat_mask.mean())
        visual_information = float(
            np.clip(
                0.55 * np.clip(gradient / 0.035, 0, 1)
                + 0.25 * np.clip(float(block_std.mean()) / 0.055, 0, 1)
                + 0.20 * np.clip(dynamic_range / 0.45, 0, 1),
                0,
                1,
            )
        )
        sharpness = (
            sharpness_value
            if texture_evidence >= self.config.low_texture_threshold * 2
            and dynamic_range >= self.config.low_texture_threshold
            else None
        )
        exposure_value = float(
            np.clip(
                0.62 * (1 - clipped_fraction) ** 1.25
                + 0.23 * np.clip(dynamic_range / 0.60, 0, 1)
                + 0.15
                * np.clip(
                    1
                    - abs(mean_luma - 0.46) / 0.58
                    - 0.35 * max(0.0, dark_fraction - 0.45)
                    - 0.35 * max(0.0, bright_fraction - 0.45),
                    0,
                    1,
                ),
                0,
                1,
            )
        )
        exposure = exposure_value if dynamic_range >= 0.005 or mean_luma > 0.01 else None

        repeat_delta: float | None = None
        exact_repeat = False
        if self._previous_grey is not None and self._previous_grey.shape == grey.shape:
            difference = np.abs(grey_float - self._previous_grey.astype(np.float32) / 255)
            repeat_delta = float(difference.mean())
            exact_repeat = (
                repeat_delta <= self.config.repeat_delta_threshold
                and float(np.percentile(difference, 95)) <= 0.022
            )
        self._previous_grey = grey.copy()

        (
            motion_stability,
            motion_residual,
            motion_inlier_fraction,
            motion_dx,
            motion_dy,
            motion_rotation,
            motion_scale,
            motion_fast,
            motion_unknown_reason,
        ) = self._motion(grey, self.config)
        dark_flat = dominant_flat_fraction >= self.config.dominant_flat_fraction and (
            mean_luma <= 0.16 or dark_fraction >= 0.75
        )
        bright_flat = dominant_flat_fraction >= self.config.dominant_flat_fraction and (
            mean_luma >= 0.86 or bright_fraction >= 0.75
        )
        occlusion_onset = bool(
            (dark_flat or bright_flat)
            and self._previous_flat_fraction is not None
            and dominant_flat_fraction - self._previous_flat_fraction >= 0.22
        )
        self._previous_flat_fraction = dominant_flat_fraction
        return FrameQualitySignal(
            identity=sample.metadata.identity,
            sharpness=sharpness,
            sharpness_raw=sharpness_raw,
            exposure=exposure,
            exposure_raw=exposure_value,
            mean_luma=mean_luma,
            dark_fraction=dark_fraction,
            bright_fraction=bright_fraction,
            clipped_fraction=clipped_fraction,
            dynamic_range=dynamic_range,
            texture_evidence=float(np.clip(texture_evidence, 0, 1)),
            visual_information=visual_information,
            dominant_flat_fraction=dominant_flat_fraction,
            repeat_delta=repeat_delta,
            exact_repeat=exact_repeat,
            motion_stability=motion_stability,
            motion_residual=motion_residual,
            motion_inlier_fraction=motion_inlier_fraction,
            motion_dx_fraction=motion_dx,
            motion_dy_fraction=motion_dy,
            motion_rotation_degrees=motion_rotation,
            motion_scale_change=motion_scale,
            motion_fast=motion_fast,
            motion_unknown_reason=motion_unknown_reason,
            occlusion_onset=occlusion_onset,
        )


__all__ = ["FrameQualityAnalyzer", "FrameQualitySignal"]
