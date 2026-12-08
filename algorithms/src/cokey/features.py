"""Bounded CPU-only visual descriptors and provisional frame quality."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

from cokey.contracts import CokeyShot, FormalQualityReference, KeyframeQuality
from shot_baselines.contracts import FrameIdentity, FrameSample

FloatArray = NDArray[np.float32]
UInt8Array = NDArray[np.uint8]
GREY_EDGE = 32
EDGE_GRID = 4
HUE_BINS = 8
SAT_BINS = 3


@dataclass(frozen=True, slots=True)
class CandidateFeature:
    frame: FrameIdentity
    shot_interval_id: str
    relative_position: float
    grey: UInt8Array
    histogram: FloatArray
    edge_grid: FloatArray
    perceptual_hash: int
    quality: KeyframeQuality | None
    valid: bool
    formal_quality: FormalQualityReference | None = None

    @property
    def estimate_bytes(self) -> int:
        return self.grey.nbytes + self.histogram.nbytes + self.edge_grid.nbytes + 128


def _unit_histogram(hue: UInt8Array, saturation: UInt8Array) -> FloatArray:
    bins = np.zeros((HUE_BINS, SAT_BINS), dtype=np.float32)
    h_index = np.minimum((hue.astype(np.intp) * HUE_BINS) // 180, HUE_BINS - 1)
    s_index = np.minimum((saturation.astype(np.intp) * SAT_BINS) // 256, SAT_BINS - 1)
    weight = saturation.astype(np.float32) / 255
    np.add.at(bins, (h_index.ravel(), s_index.ravel()), weight.ravel())
    total = float(bins.sum())
    if total <= 1e-8:
        bins.fill(1 / bins.size)
    else:
        bins /= total
    return np.sqrt(bins).reshape(-1).astype(np.float32)


def _phash(grey: UInt8Array) -> int:
    reduced = cv2.resize(grey, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    coefficients = cv2.dct(reduced)[:8, :8].reshape(-1)
    median = float(np.median(coefficients[1:]))
    bits = coefficients > median
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def _quality(
    grey: UInt8Array,
    shot: CokeyShot,
    frame: FrameIdentity,
) -> tuple[KeyframeQuality, bool, dict[str, float]]:
    grey_float = grey.astype(np.float32) / 255
    lap_variance = float(cv2.Laplacian(grey_float, cv2.CV_32F).var())
    edges = cast(
        FloatArray,
        cv2.Sobel(grey_float, cv2.CV_32F, 1, 0, ksize=3)
        + cv2.Sobel(grey_float, cv2.CV_32F, 0, 1, ksize=3),
    )
    edge_strength = float(np.mean(np.abs(edges)))
    dark_fraction = float(np.mean(grey < 12))
    bright_fraction = float(np.mean(grey > 243))
    mean_luma = float(grey_float.mean())
    blur_score = 1 - np.exp(-lap_variance / 0.0015)
    exposure_score = float(
        np.exp(-(((mean_luma - 0.48) / 0.30) ** 2))
        * max(0.0, 1 - 0.85 * (dark_fraction + bright_fraction))
    )
    validity_score = float(
        np.clip(edge_strength / 0.025, 0, 1) * np.clip(float(grey_float.std()) / 0.055, 0, 1)
    )
    duration = shot.end_relative_time_us - shot.start_relative_time_us
    edge_distance = min(
        frame.relative_time_us - shot.start_relative_time_us,
        shot.end_relative_time_us - frame.relative_time_us,
    )
    edge_risk = float(np.clip(1 - edge_distance / 180_000, 0, 1))
    if shot.interval_kind == "TRANSITION":
        edge_risk = max(edge_risk, 0.6)
    combined = float(
        np.clip(
            0.45 * blur_score
            + 0.25 * exposure_score
            + 0.20 * validity_score
            + 0.10 * (1 - edge_risk),
            0,
            1,
        )
    )
    valid = validity_score > 0.02 and (dark_fraction < 0.995) and (bright_fraction < 0.995)
    return (
        KeyframeQuality(
            state="PROVISIONAL" if valid else "UNKNOWN",
            blur_score=float(np.clip(blur_score, 0, 1)),
            exposure_score=float(np.clip(exposure_score, 0, 1)),
            validity_score=float(np.clip(validity_score, 0, 1)),
            boundary_risk=edge_risk,
            combined_score=combined,
        ),
        valid,
        {
            "laplacian_variance": lap_variance,
            "edge_strength": edge_strength,
            "dark_fraction": dark_fraction,
            "bright_fraction": bright_fraction,
            "duration_us": float(duration),
        },
    )


def extract_candidate(sample: FrameSample, shot: CokeyShot) -> CandidateFeature:
    frame = sample.metadata.identity
    if not (shot.start_frame_index <= frame.frame_index < shot.end_frame_index_exclusive):
        raise ValueError("Candidate frame lies outside its shot")
    if not shot.start_relative_time_us <= frame.relative_time_us < shot.end_relative_time_us:
        raise ValueError("Candidate relative time lies outside its shot")
    image = sample.metadata.image
    source = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)
    reduced = cv2.resize(source, (GREY_EDGE, GREY_EDGE), interpolation=cv2.INTER_AREA)
    grey = cast(UInt8Array, cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY))
    hsv = cast(UInt8Array, cv2.cvtColor(source, cv2.COLOR_BGR2HSV))
    histogram = _unit_histogram(hsv[:, :, 0], hsv[:, :, 1])
    grey_float = grey.astype(np.float32) / 255
    gx = np.abs(cv2.Sobel(grey_float, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(grey_float, cv2.CV_32F, 0, 1, ksize=3))
    edge = gx + gy
    height = GREY_EDGE // EDGE_GRID
    width = GREY_EDGE // EDGE_GRID
    raw_edge_grid = cast(
        FloatArray,
        edge.reshape(EDGE_GRID, height, EDGE_GRID, width).mean(axis=(1, 3)).astype(np.float32),
    )
    edge_grid = cast(
        FloatArray,
        (raw_edge_grid / max(float(raw_edge_grid.max()), 1e-8)).reshape(-1).astype(np.float32),
    )
    quality, valid, _ = _quality(grey, shot, frame)
    duration = shot.end_relative_time_us - shot.start_relative_time_us
    return CandidateFeature(
        frame=frame,
        shot_interval_id=shot.interval_id,
        relative_position=float(
            np.clip((frame.relative_time_us - shot.start_relative_time_us) / duration, 0, 1)
        ),
        grey=grey,
        histogram=histogram,
        edge_grid=edge_grid,
        perceptual_hash=_phash(grey),
        quality=quality,
        valid=valid,
    )


def feature_similarity(left: CandidateFeature, right: CandidateFeature, scale: float) -> float:
    grey_distance = (
        float(np.mean(np.abs(left.grey.astype(np.float32) - right.grey.astype(np.float32)))) / 255
    )
    histogram_distance = 0.5 * float(np.abs(left.histogram - right.histogram).sum())
    edge_distance = float(np.mean(np.abs(left.edge_grid - right.edge_grid)))
    hamming = (left.perceptual_hash ^ right.perceptual_hash).bit_count() / 64
    distance = (
        0.45 * grey_distance + 0.20 * histogram_distance + 0.20 * edge_distance + 0.15 * hamming
    )
    return float(np.exp(-distance / scale))


def similarity_matrix(
    candidates: list[CandidateFeature],
    scale: float,
) -> FloatArray:
    count = len(candidates)
    matrix = np.eye(count, dtype=np.float32)
    for left in range(count):
        for right in range(left + 1, count):
            value = feature_similarity(candidates[left], candidates[right], scale)
            matrix[left, right] = matrix[right, left] = value
    return matrix


def temporal_weights(candidates: list[CandidateFeature], shot: CokeyShot) -> FloatArray:
    if not candidates:
        return np.empty(0, dtype=np.float32)
    times = [candidate.frame.relative_time_us for candidate in candidates]
    boundaries = [shot.start_relative_time_us]
    boundaries.extend((left + right) // 2 for left, right in pairwise(times))
    boundaries.append(shot.end_relative_time_us)
    raw = np.asarray(
        [boundaries[index + 1] - boundaries[index] for index in range(len(times))],
        dtype=np.float32,
    )
    return raw / raw.sum()


def visual_complexity(
    candidates: list[CandidateFeature],
    matrix: FloatArray,
) -> float:
    if len(candidates) <= 1:
        return 0.0
    values = matrix[np.triu_indices(len(candidates), 1)]
    return float(np.clip(1 - np.mean(values), 0, 1)) if values.size else 0.0


__all__ = [
    "CandidateFeature",
    "extract_candidate",
    "feature_similarity",
    "similarity_matrix",
    "temporal_weights",
    "visual_complexity",
]
