"""Bounded geometric compensation with bidirectional tracks and joint ROI error."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, cast

import cv2
import numpy as np
from numpy.typing import NDArray

from coshot_explain.signals import Explanation, Float, Observation, blocks, explain, mae

MotionModel = Literal["none", "affine", "homography"]


@dataclass(frozen=True, slots=True)
class MotionFit:
    model: str
    tracks: int
    inliers: int
    quadrants: int
    overlap: float
    raw_residual: float
    compensated_residual: float
    improvement: float
    corner_rms: float
    reliable: bool
    reason: str
    matrix: tuple[float, ...] = ()


class MotionEstimator:
    def __init__(self, model: MotionModel = "affine", minimum_overlap: float = 0.68) -> None:
        self.model = model
        self.minimum_overlap = minimum_overlap

    def evaluate(self, before: Observation, after: Observation) -> tuple[MotionFit, ...]:
        raw = mae(before.grey, after.grey)
        absent = MotionFit("none", 0, 0, 0, 1.0, raw, raw, 0, 0, False, "NO_RELIABLE_MODEL")
        if self.model == "none" or raw < 0.022 or after.time - before.time > Fraction(1, 8):
            return (absent,)
        points = cv2.goodFeaturesToTrack(before.grey8, 96, 0.015, 4, blockSize=3)
        if points is None or len(points) < 12:
            return (absent,)
        shift, response = cv2.phaseCorrelate(before.grey, after.grey)
        if response >= 0.30 and np.linalg.norm(shift) < min(before.grey.shape) / 3:
            initial = points + np.array(shift, dtype=np.float32)
            targets, forward, _ = cv2.calcOpticalFlowPyrLK(
                before.grey8,
                after.grey8,
                points,
                initial,
                flags=cv2.OPTFLOW_USE_INITIAL_FLOW,
                winSize=(17, 17),
                maxLevel=2,
            )
        else:
            targets, forward, _ = cv2.calcOpticalFlowPyrLK(
                before.grey8, after.grey8, points, None, winSize=(17, 17), maxLevel=2
            )
        if targets is None or forward is None:
            return (absent,)
        back, backward, _ = cv2.calcOpticalFlowPyrLK(
            after.grey8,
            before.grey8,
            targets,
            points.copy(),
            flags=cv2.OPTFLOW_USE_INITIAL_FLOW,
            winSize=(17, 17),
            maxLevel=2,
        )
        if back is None or backward is None:
            return (absent,)
        keep = (
            (forward.ravel() == 1)
            & (backward.ravel() == 1)
            & (np.linalg.norm(back - points, axis=2).ravel() <= 1.2)
        )
        source, target = points[keep, 0], targets[keep, 0]
        if len(source) < 10:
            return (absent,)
        affine, mask = cv2.estimateAffinePartial2D(
            source,
            target,
            method=cv2.RANSAC,
            ransacReprojThreshold=1.6,
            maxIters=180,
            confidence=0.98,
        )
        results = [absent]
        if affine is not None and mask is not None:
            matrix = np.vstack((affine, np.array([0, 0, 1], dtype=affine.dtype)))
            results.append(
                self._fit(
                    "affine",
                    before,
                    after,
                    cast(Float, source),
                    cast(NDArray[np.float64], matrix),
                    cast(NDArray[np.uint8], mask.ravel()),
                )
            )
        if self.model == "homography" and len(source) >= 16:
            homography, mask = cv2.findHomography(
                source, target, cv2.RANSAC, 1.6, maxIters=180, confidence=0.98
            )
            if homography is not None and mask is not None:
                results.append(
                    self._fit(
                        "homography",
                        before,
                        after,
                        cast(Float, source),
                        cast(NDArray[np.float64], homography),
                        cast(NDArray[np.uint8], mask.ravel()),
                    )
                )
        return tuple(results)

    def _fit(
        self,
        model: str,
        before: Observation,
        after: Observation,
        points: Float,
        matrix: NDArray[np.float64],
        mask: NDArray[np.uint8],
    ) -> MotionFit:
        h, w = before.grey.shape
        inliers = points[mask.astype(bool)]
        quadrants = len({(x >= w / 2, y >= h / 2) for x, y in inliers})
        corners = np.array([[2, 2], [w - 3, 2], [w - 3, h - 3], [2, h - 3]], dtype=np.float32)[
            None, :, :
        ]
        mapped = cv2.perspectiveTransform(corners, matrix)
        movement = float(np.sqrt(np.square(mapped - corners).sum(axis=2).mean()))
        contour = mapped.reshape(-1, 2)
        area_ratio = float(cv2.contourArea(contour, oriented=True)) / ((w - 5) * (h - 5))
        if not (
            0.64 <= area_ratio <= 1.52
            and 1.3 <= movement <= w * 0.35
            and cv2.isContourConvex(contour)
        ):
            return MotionFit(
                model,
                len(points),
                len(inliers),
                quadrants,
                0,
                0,
                0,
                0,
                movement,
                False,
                "IMPLAUSIBLE_GEOMETRY",
            )
        expected = cv2.warpPerspective(before.grey, matrix, (w, h), flags=cv2.INTER_LINEAR)
        support = np.ones((h, w), np.float32)
        overlap = cv2.warpPerspective(support, matrix, (w, h), flags=cv2.INTER_LINEAR) > 0.999
        fraction = float(overlap.mean())
        raw = mae(before.grey[overlap], after.grey[overlap]) if fraction else 0.0
        compensated = mae(cast(Float, expected)[overlap], after.grey[overlap]) if fraction else 0.0
        improvement = (raw - compensated) / max(raw, 0.001)
        good = (
            fraction >= self.minimum_overlap
            and quadrants >= 3
            and len(inliers) >= 10
            and len(inliers) / len(points) >= 0.57
            and improvement >= 0.40
            and compensated <= 0.055
        )
        return MotionFit(
            model,
            len(points),
            len(inliers),
            quadrants,
            fraction,
            raw,
            compensated,
            improvement,
            movement,
            good,
            "GEOMETRY_AND_RESIDUAL_AGREE" if good else "INSUFFICIENT_JOINT_SUPPORT",
            tuple(float(x) for x in matrix.ravel()),
        )

    @staticmethod
    def select(fits: tuple[MotionFit, ...]) -> MotionFit | None:
        good = {fit.model: fit for fit in fits if fit.reliable}
        affine, homography = good.get("affine"), good.get("homography")
        if homography and (
            affine is None
            or (
                homography.compensated_residual < affine.compensated_residual - 0.012
                and homography.overlap >= affine.overlap - 0.02
            )
        ):
            return homography
        return affine

    @staticmethod
    def explanation(before: Observation, current: Observation, fit: MotionFit) -> Explanation:
        return explain(
            "CAMERA_MOTION",
            current,
            None,
            0.86 if fit.improvement >= 0.62 else 0.72,
            fit.reason,
            {"before": [before], "after": [current]},
            model=fit.model,
            overlap=fit.overlap,
            inliers=fit.inliers,
            inlier_fraction=fit.inliers / fit.tracks,
            quadrants=fit.quadrants,
            raw_residual=fit.raw_residual,
            compensated_residual=fit.compensated_residual,
            relative_improvement=fit.improvement,
        )

    @staticmethod
    def persistent_change(
        before: Observation,
        future: list[Observation],
        fit: MotionFit,
    ) -> Explanation | None:
        """Keep independently verified cuts when geometry leaves a localized new state."""
        if len(future) < 3:
            return None
        right = future[:3]
        if max(mae(right[0].grey, frame.grey) for frame in right[1:]) > 0.025:
            return None
        h, w = before.grey.shape
        matrix = np.array(fit.matrix).reshape(3, 3)
        warped = cast(Float, cv2.warpPerspective(before.grey, matrix, (w, h)))
        coverage = cv2.warpPerspective(np.ones((h, w), np.float32), matrix, (w, h)) > 0.999
        weights = blocks(coverage.astype(np.float32)).mean(axis=1)
        distances = np.stack(
            [
                blocks(np.abs(warped - frame.grey) * coverage).mean(axis=1)
                / np.maximum(weights, 0.001)
                for frame in right
            ]
        )
        persistent = np.flatnonzero((weights >= 0.72) & (distances.min(axis=0) >= 0.055))
        if len(persistent) < 2:
            return None
        return explain(
            "HARD_CUT",
            right[0],
            None,
            0.93,
            "PERSISTENT_LOCAL_STATE_AFTER_COMPENSATION",
            {"before": [before], "new_state": right},
            model=fit.model,
            overlap=fit.overlap,
            persistent_tile_count=len(persistent),
            persistent_tiles=",".join(map(str, persistent)),
            max_persistent_residual=float(distances.min(axis=0).max()),
        )
