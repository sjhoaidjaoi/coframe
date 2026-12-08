"""B2 joint HSV L1 histogram distance for consecutive display frames."""

import hashlib
import json
import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np
from numpy.typing import NDArray

from .contracts import Detection, FrameIdentity, FrameSample

ALGORITHM_VERSION = "b2-hsv-histogram/v1"
HSV_RANGES = (180, 256, 256)
Histogram = NDArray[np.float64]


class B2InputError(ValueError):
    """Frames cannot be compared as consecutive displays of the same asset."""


@dataclass(frozen=True, slots=True)
class B2Parameters:
    bins: tuple[int, ...]
    threshold: float
    channels: Literal["HSV", "HS"] = "HSV"

    def __post_init__(self) -> None:
        if (
            self.channels not in ("HSV", "HS")
            or len(self.bins) != len(self.channels)
            or any(
                type(value) is not int or not 1 <= value <= span
                for value, span in zip(self.bins, HSV_RANGES, strict=False)
            )
            or math.prod(self.bins) > 65_536
            or not isinstance(self.threshold, (int, float))
            or isinstance(self.threshold, bool)
            or not 0 <= self.threshold <= 1
        ):
            raise ValueError("Invalid B2 channels, bin counts or fixed threshold")

    @classmethod
    def from_mapping(cls, parameters: Mapping[str, object]) -> "B2Parameters":
        channels = parameters.get("channels")
        bins = parameters.get("bins")
        threshold = parameters.get("threshold")
        if (
            parameters.keys() != {"channels", "bins", "threshold"}
            or channels not in ("HSV", "HS")
            or not isinstance(bins, (tuple, list))
            or any(type(value) is not int for value in bins)
            or not isinstance(threshold, (int, float))
        ):
            raise ValueError("Invalid B2 configuration")
        return cls(tuple(bins), threshold, "HSV" if channels == "HSV" else "HS")

    def as_parameters(self) -> dict[str, object]:
        return {
            "channels": self.channels,
            "bins": list(self.bins),
            "threshold": float(self.threshold) or 0.0,
        }

    @property
    def sha256(self) -> str:
        data = {
            "algorithm_version": ALGORITHM_VERSION,
            "normalization": "L1",
            "distance": "bhattacharyya",
            **self.as_parameters(),
        }
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


def bgr_to_hsv(frame: FrameSample) -> NDArray[np.uint8]:
    if not isinstance(frame, FrameSample):
        raise B2InputError("B2_FRAME_TYPE_INVALID")
    image = frame.metadata.image
    if image.pixel_format != "BGR8" or len(frame.pixels) != image.width * image.height * 3:
        raise B2InputError("B2_INVALID_BGR8")
    pixels = np.frombuffer(frame.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)
    return np.asarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2HSV), dtype=np.uint8)


def histogram_counts(hsv: NDArray[np.uint8], parameters: B2Parameters) -> Histogram:
    dimensions = len(parameters.bins)
    ranges = [bound for span in HSV_RANGES[:dimensions] for bound in (0, span)]
    counts = cv2.calcHist([hsv], list(range(dimensions)), None, list(parameters.bins), ranges)
    return np.asarray(counts, dtype=np.float64).reshape(-1)


def normalize_l1(counts: Histogram) -> Histogram:
    mass = float(np.sum(counts, dtype=np.float64))
    if not math.isfinite(mass) or mass <= 0 or np.any(counts < 0):
        raise B2InputError("B2_HISTOGRAM_MASS_INVALID")
    return counts / mass


def bhattacharyya_distance(previous_root: Histogram, current_root: Histogram) -> float:
    """Use square roots of two L1-normalized histograms of the same dimensions."""
    if np.array_equal(previous_root, current_root):
        return 0.0
    coefficient = min(1.0, max(0.0, float(np.dot(previous_root, current_root))))
    return math.sqrt(1.0 - coefficient)


def _source(frame: FrameIdentity) -> tuple[str, str, int, int, int, int]:
    return (
        frame.asset_id,
        frame.source_sha256,
        frame.source_stream_index,
        frame.first_pts,
        frame.time_base_num,
        frame.time_base_den,
    )


class B2Detector:
    def detect(
        self, frames: Iterable[FrameSample], parameters: Mapping[str, object]
    ) -> Iterator[Detection]:
        config = B2Parameters.from_mapping(parameters)
        config_digest = config.sha256
        stream = iter(frames)
        try:
            first = next(stream)
        except StopIteration:
            return
        previous_root = np.sqrt(normalize_l1(histogram_counts(bgr_to_hsv(first), config)))
        previous = first.metadata.identity
        if previous.frame_index != 0:
            raise B2InputError("B2_FIRST_FRAME_NOT_ZERO")
        source = _source(previous)
        image = first.metadata.image
        del first
        for frame in stream:
            if not isinstance(frame, FrameSample):
                raise B2InputError("B2_FRAME_TYPE_INVALID")
            current = frame.metadata.identity
            if _source(current) != source:
                raise B2InputError("B2_SOURCE_CHANGED")
            if current.frame_index != previous.frame_index + 1 or current.pts <= previous.pts:
                raise B2InputError("B2_DISPLAY_ORDER_INVALID")
            if frame.metadata.image != image:
                raise B2InputError("B2_IMAGE_GEOMETRY_OR_PREPROCESSING_CHANGED")
            current_root = np.sqrt(normalize_l1(histogram_counts(bgr_to_hsv(frame), config)))
            score = bhattacharyya_distance(previous_root, current_root)
            if score >= config.threshold:
                fingerprint = json.dumps(
                    (ALGORITHM_VERSION, config_digest, *source, current.frame_index, current.pts),
                    ensure_ascii=True,
                    separators=(",", ":"),
                )
                yield Detection(
                    detection_id="b2-" + hashlib.sha256(fingerprint.encode()).hexdigest(),
                    algorithm_version=ALGORITHM_VERSION,
                    config_sha256=config_digest,
                    kind="HARD_CUT",
                    start=current,
                    score=score,
                    evidence={
                        "threshold": config.threshold,
                        "channels": config.channels,
                        "bins": "x".join(map(str, config.bins)),
                        "normalization": "L1",
                        "bhattacharyya_coefficient": 1.0 - score * score,
                        "previous_frame_index": previous.frame_index,
                        "previous_pts": str(previous.pts),
                    },
                )
            previous, previous_root = current, current_root
