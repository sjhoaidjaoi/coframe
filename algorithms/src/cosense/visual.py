"""Extract display-space visual features and compare local evidence."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Literal

import cv2
import numpy as np
from pydantic import Field

from cokey.contracts import FormalQualityReference, Keyframe
from cosense import VERSION
from cosense.contracts import VisualFeature
from shot_baselines.contracts import Contract, FrameSample


class VisualConfig(Contract):
    schema_version: Literal["coframe.cosense-visual-config/v1"] = "coframe.cosense-visual-config/v1"
    maximum_edge: int = Field(default=480, ge=64, le=640)
    maximum_orb: int = Field(default=500, ge=1, le=500)
    ratio: float = Field(default=0.77, gt=0, lt=1)
    geometry_tolerance: float = Field(default=0.012, gt=0, le=0.04)
    inlier_minimum: int = Field(default=12, ge=8, le=200)
    inlier_ratio_minimum: float = Field(default=0.52, gt=0, le=1)
    spread_minimum: float = Field(default=0.06, gt=0, le=1)
    overlap_minimum: float = Field(default=0.22, gt=0, le=1)
    near_hamming: int = Field(default=11, ge=0, le=24)
    near_color: float = Field(default=0.66, ge=0, le=1)
    similar_hamming: int = Field(default=18, ge=0, le=32)
    similar_color: float = Field(default=0.80, ge=0, le=1)

    @property
    def sha256(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(f"{VERSION}:{cv2.__version__}:{payload}".encode()).hexdigest()


def extract_visual(
    keyframe: Keyframe,
    sample: FrameSample,
    config: VisualConfig,
) -> VisualFeature:
    if keyframe.frame != sample.metadata.identity:
        raise ValueError("CoSense frame identity or source PTS does not match CoKey")
    return _describe_display(
        sample, config, keyframe.keyframe_id, keyframe.formal_quality, keyframe.uncertainty_flags
    )


def describe_stereo_reference(sample: FrameSample, config: VisualConfig) -> VisualFeature:
    """Describe a static research image with explicit no-video provenance."""

    return _describe_display(
        sample, config, sample.metadata.identity.source_sha256, None, ("STATIC_STEREO_REFERENCE",)
    )


def _describe_display(
    sample: FrameSample,
    config: VisualConfig,
    frame_id: str,
    quality: FormalQualityReference | None,
    initial_uncertainty: tuple[str, ...],
) -> VisualFeature:
    image = sample.metadata.image
    if image.width * image.height > 2_073_600:
        raise ValueError("CoSense decoded frame pixel budget exceeded")
    bgr: np.ndarray = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(
        image.height, image.width, 3
    )
    scale = min(1.0, config.maximum_edge / max(image.width, image.height))
    if scale < 1:
        shape = max(1, round(image.width * scale)), max(1, round(image.height * scale))
        bgr = cv2.resize(bgr, shape, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    # H is ignored for low saturation, where interpolation makes hue unstable.
    hsv[:, :, 0][hsv[:, :, 1] < 32] = 0
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [16, 4, 4], [0, 180, 0, 256, 0, 256])
    hist = hist.ravel().astype(np.float32) / (bgr.shape[0] * bgr.shape[1])
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA)
    dct = cv2.dct(small.astype(np.float32))[:8, :8].ravel()[1:]
    phash = 0
    for bit in dct > np.median(dct):
        phash = (phash << 1) | int(bit)
    sobel_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    sobel_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    edges = np.minimum(cv2.magnitude(sobel_x, sobel_y) / 1020, 1)
    points, descriptors = cv2.ORB.create(nfeatures=config.maximum_orb).detectAndCompute(gray, None)
    positions: tuple[tuple[float, float], ...] = ()
    encoded: tuple[str, ...] = ()
    if descriptors is not None:
        if (
            descriptors.dtype != np.uint8
            or descriptors.ndim != 2
            or descriptors.shape != (len(points), 32)
        ):
            raise ValueError("Unexpected ORB descriptor type or shape")
        indices = sorted(
            range(len(points)),
            key=lambda i: (-points[i].response, points[i].pt, descriptors[i].tobytes()),
        )[: config.maximum_orb]
        positions = tuple(
            (points[i].pt[0] / gray.shape[1], points[i].pt[1] / gray.shape[0]) for i in indices
        )
        encoded = tuple(descriptors[i].tobytes().hex() for i in indices)
    reasons: list[str] = list(initial_uncertainty)
    if quality is None:
        reasons.append("FORMAL_QUALITY_MISSING")
    else:
        if (
            not quality.window_start_us
            <= sample.metadata.identity.relative_time_us
            < quality.window_end_us
        ):
            raise ValueError("CoSense keyframe clock falls outside associated quality window")
        reasons.extend(quality.risk_flags)
        reasons.extend(quality.final_risk_reasons)
        reasons.extend(quality.quality_uncertainty_flags)
        if quality.state != "AVAILABLE":
            reasons.append("QUALITY_EVIDENCE_PARTIAL")
    if not encoded:
        reasons.append("ORB_UNAVAILABLE")
    transform = hashlib.sha256(
        f"normalized-display/v1:{image.model_dump_json()}".encode()
    ).hexdigest()
    pixel_hash = hashlib.sha256(f"BGR8:{image.width}:{image.height}:".encode())
    pixel_hash.update(sample.pixels)
    return VisualFeature(
        keyframe_id=frame_id,
        frame=sample.metadata.identity,
        coordinate_transform_id=transform,
        image=image,
        state="PARTIAL" if reasons else "AVAILABLE",
        config_sha256=config.sha256,
        quality=quality,
        uncertainty=tuple(dict.fromkeys(reasons)),
        pixel_sha256=pixel_hash.hexdigest(),
        phash=f"{phash:016x}",
        hsv_histogram=tuple(hist.tolist()),
        luma_mean=float(gray.mean() / 255),
        luma_std=float(gray.std() / 255),
        edge_mean=float(edges.mean()),
        orb_points=positions,
        orb_descriptors=encoded,
    )


MatchKind = Literal[
    "NEAR_DUPLICATE",
    "POSSIBLE_SHARED_CONTENT",
    "SCENE_SIMILAR",
    "INSUFFICIENT_EVIDENCE",
    "CONFLICTING_EVIDENCE",
]


class VisualMatch(Contract):
    schema_version: Literal["coframe.cosense-visual-match/v1"] = "coframe.cosense-visual-match/v1"
    left_keyframe_id: str
    right_keyframe_id: str
    kind: MatchKind
    reason: str
    phash_hamming: int = Field(ge=0, le=64)
    color_intersection: float = Field(ge=0, le=1)
    reciprocal_matches: int = Field(ge=0, le=500)
    geometry_inliers: int = Field(ge=0, le=500)
    left_spread: float = Field(ge=0, le=1)
    right_spread: float = Field(ge=0, le=1)
    projected_overlap: float = Field(ge=0, le=1)
    rank_score: float = Field(ge=0, le=1)
    uncertainty: tuple[str, ...]
    time_or_event_claim: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"


def _ratio_matches(first: np.ndarray, second: np.ndarray, ratio: float) -> dict[int, int]:
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    return {
        nearest.queryIdx: nearest.trainIdx
        for choices in matcher.knnMatch(first, second, k=2)
        if len(choices) == 2
        for nearest, alternative in (choices,)
        if nearest.distance < ratio * alternative.distance
    }


def reciprocal_pairs(
    left: VisualFeature,
    right: VisualFeature,
    config: VisualConfig,
) -> tuple[tuple[int, int], ...]:
    if min(len(left.orb_descriptors), len(right.orb_descriptors)) < 2:
        return ()
    first, second = (
        np.frombuffer(bytes.fromhex("".join(item.orb_descriptors)), dtype=np.uint8).reshape(-1, 32)
        for item in (left, right)
    )
    forward = _ratio_matches(first, second, config.ratio)
    reverse = _ratio_matches(second, first, config.ratio)
    return tuple((i, j) for i, j in sorted(forward.items()) if reverse.get(j) == i)


def _geometry(
    left: VisualFeature,
    right: VisualFeature,
    pairs: tuple[tuple[int, int], ...],
    config: VisualConfig,
) -> tuple[int, float, float, float]:
    if len(pairs) < 4:
        return 0, 0.0, 0.0, 0.0
    source = np.asarray([left.orb_points[i] for i, _ in pairs], dtype=np.float64)
    target = np.asarray([right.orb_points[j] for _, j in pairs], dtype=np.float64)
    matrix, _ = cv2.findHomography(
        source, target, cv2.RANSAC, config.geometry_tolerance, maxIters=800
    )
    if matrix is None or not np.isfinite(matrix).all() or np.linalg.cond(matrix) > 1000:
        return 0, 0.0, 0.0, 0.0
    backward = np.linalg.inv(matrix)
    project = cv2.perspectiveTransform
    f = project(source[None], matrix)[0]
    b = project(target[None], backward)[0]
    mask = (np.linalg.norm(f - target, axis=1) <= config.geometry_tolerance) & (
        np.linalg.norm(b - source, axis=1) <= config.geometry_tolerance
    )
    count = int(mask.sum())
    if count < 4:
        return count, 0.0, 0.0, 0.0
    a, b = (
        float(cv2.contourArea(cv2.convexHull(points[mask].astype(np.float32))))
        for points in (source, target)
    )
    viewport = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
    polygon = project(viewport[None], matrix)[0]
    if not np.isfinite(polygon).all() or not cv2.isContourConvex(polygon):
        return count, a, b, 0.0
    denominator = matrix[2, 0] * viewport[:, 0] + matrix[2, 1] * viewport[:, 1] + matrix[2, 2]
    if np.min(denominator) * np.max(denominator) <= 0:
        return count, a, b, 0.0
    intersection, _ = cv2.intersectConvexConvex(polygon, viewport)
    union = 1 + cv2.contourArea(polygon) - intersection
    overlap = max(0.0, min(1.0, intersection / union)) if union > 0 else 0.0
    return count, a, b, overlap


def compare_visual(
    left: VisualFeature,
    right: VisualFeature,
    config: VisualConfig,
    *,
    check_cancel: Callable[[], None] | None = None,
) -> VisualMatch:
    if left.config_sha256 != config.sha256 or right.config_sha256 != config.sha256:
        raise ValueError("Visual features use incompatible configurations")
    if check_cancel:
        check_cancel()
    hamming = (int(left.phash, 16) ^ int(right.phash, 16)).bit_count()
    color = min(
        1.0, sum(min(a, b) for a, b in zip(left.hsv_histogram, right.hsv_histogram, strict=True))
    )
    pairs = reciprocal_pairs(left, right, config)
    if check_cancel:
        check_cancel()
    inliers, a, b, overlap = _geometry(left, right, pairs, config)
    ratio = inliers / max(1, len(pairs))
    uncertainty = tuple(dict.fromkeys((*left.uncertainty, *right.uncertainty)))
    qualities = [row.quality for row in (left, right) if row.quality is not None]
    weak = (
        any(
            quality.selection_status != "RELIABLE_AVAILABLE"
            or quality.state == "UNKNOWN"
            or (
                quality.technical_quality_score is not None
                and quality.technical_quality_score < 0.30
            )
            for quality in qualities
        )
        or min(left.luma_std, right.luma_std) < 0.025
    )
    geometric = (
        inliers >= config.inlier_minimum
        and ratio >= config.inlier_ratio_minimum
        and min(a, b) >= config.spread_minimum
        and overlap >= config.overlap_minimum
    )
    kind: MatchKind
    shared_source = left.frame.source_sha256 == right.frame.source_sha256
    if weak:
        kind, reason = "INSUFFICIENT_EVIDENCE", "LOW_TEXTURE_OR_UPSTREAM_QUALITY_RISK"
    elif left.pixel_sha256 == right.pixel_sha256:
        kind = "NEAR_DUPLICATE" if shared_source else "POSSIBLE_SHARED_CONTENT"
        reason = "IDENTICAL_DISPLAY_PIXELS"
    elif (
        geometric
        and shared_source
        and hamming <= config.near_hamming
        and color >= config.near_color
    ):
        kind, reason = "NEAR_DUPLICATE", "GLOBAL_AND_GEOMETRIC_AGREEMENT"
    elif geometric:
        kind, reason = "POSSIBLE_SHARED_CONTENT", "RECIPROCAL_WIDESPREAD_GEOMETRY"
    elif len(pairs) >= config.inlier_minimum * 2:
        kind, reason = "CONFLICTING_EVIDENCE", "LOCAL_MATCHES_FAIL_GEOMETRY_OR_SPREAD"
    elif hamming <= config.similar_hamming and color >= config.similar_color:
        kind, reason = "SCENE_SIMILAR", "GLOBAL_SIMILARITY_WITHOUT_SPATIAL_PROOF"
    else:
        kind, reason = "INSUFFICIENT_EVIDENCE", "INSUFFICIENT_GLOBAL_OR_LOCAL_EVIDENCE"
    score = 0.20 * (1 - hamming / 64) + 0.15 * color
    if geometric:
        score += 0.65 * min(1.0, (ratio + min(a, b) + overlap) / 2)
    if weak:
        score *= 0.5
    return VisualMatch(
        left_keyframe_id=left.keyframe_id,
        right_keyframe_id=right.keyframe_id,
        kind=kind,
        reason=reason,
        phash_hamming=hamming,
        color_intersection=color,
        reciprocal_matches=len(pairs),
        geometry_inliers=inliers,
        left_spread=min(a, 1.0),
        right_spread=min(b, 1.0),
        projected_overlap=overlap,
        rank_score=1.0 if reason == "IDENTICAL_DISPLAY_PIXELS" else score,
        uncertainty=uncertainty,
    )
