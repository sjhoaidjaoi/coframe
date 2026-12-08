"""Track a localized foreground mask against a still-visible reference background."""

from fractions import Fraction

import cv2
import numpy as np

from coshot_explain.signals import Explanation, Observation, explain, mae


class OcclusionDetector:
    def __init__(self, tile_threshold: float = 0.083) -> None:
        self.threshold = tile_threshold

    def evaluate(self, past: list[Observation], future: list[Observation]) -> Explanation | None:
        if len(past) < 2 or len(future) < 3:
            return None
        before, start = past[-1], future[0]
        if mae(past[-2].grey, before.grey) > 0.03:
            return None
        initial = np.abs(start.blocks - before.blocks).mean(axis=1)
        coverage = float((initial >= self.threshold).mean())
        if coverage >= 0.82 and start.texture < max(0.024, 0.35 * before.texture):
            recovered = any(mae(before.grey, row.grey) < 0.03 for row in future[1:])
            return explain(
                "UNCERTAIN",
                start,
                None,
                0.72,
                "FULL_VIEW_LOSS_OR_DARK_CUT",
                {"before": [before], "blocked": [start]},
                coverage=coverage,
                background_recovery_observed=recovered,
            )
        if before.texture < 0.035 or not 0.09 <= coverage <= 0.77:
            return None
        masks: list[int] = []
        coverage_track: list[float] = []
        visible_track: list[float] = []
        centres: list[tuple[float, float]] = []
        for i, frame in enumerate(future):
            if frame.time - start.time > Fraction(3, 4):
                break
            residuals = np.abs(frame.blocks - before.blocks).mean(axis=1)
            changed = residuals >= self.threshold
            area = float(changed.mean())
            if i >= 2 and area <= 0.04 and mae(before.grey, frame.grey) < 0.035:
                if i + 1 >= len(future) or mae(before.grey, future[i + 1].grey) >= 0.038:
                    return None
                span = max(coverage_track) - min(coverage_track)
                movement = float(np.ptp(np.stack(centres), axis=0).max())
                if len(masks) < 3 or max(coverage_track) < 0.22 or (span < 0.10 and movement < 0.8):
                    return None
                return explain(
                    "OCCLUSION",
                    start,
                    frame,
                    0.87,
                    "CONNECTED_MASK_WITH_BACKGROUND_CONTINUITY",
                    {"before": [before], "occluded": future[:i], "after": [frame, future[i + 1]]},
                    initial_coverage=coverage,
                    maximum_coverage=max(coverage_track),
                    minimum_visible_fraction=1 - max(coverage_track),
                    worst_visible_residual=max(visible_track),
                    background_recovery=mae(before.grey, frame.grey),
                    area_range=span,
                    centroid_motion_tiles=movement,
                    tile_masks=";".join(f"{mask:016x}" for mask in masks),
                )
            if not 0.06 <= area <= 0.78:
                return None
            _, _, stats, _ = cv2.connectedComponentsWithStats(
                changed.reshape(8, 8).astype(np.uint8), connectivity=4
            )
            if float(max(stats[1:, cv2.CC_STAT_AREA])) < 0.72 * int(changed.sum()):
                return None
            visible_error = float(residuals[~changed].mean())
            if visible_error > 0.052:
                return None
            tiles = np.flatnonzero(changed)
            masks.append(sum(1 << int(tile) for tile in tiles))
            coverage_track.append(area)
            visible_track.append(visible_error)
            centres.append((float((tiles // 8).mean()), float((tiles % 8).mean())))
        return None
