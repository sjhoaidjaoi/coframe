"""B1 fixed-threshold mean absolute grayscale frame difference."""

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from .contracts import Detection, FrameIdentity, FrameSample

ALGORITHM_VERSION = "b1-grayscale-diff/v1"


class B1InputError(ValueError):
    """The sequence is unsuitable for a consecutive display frame comparison."""


@dataclass(frozen=True, slots=True)
class B1Parameters:
    threshold: float
    changed_pixel_delta: int

    @classmethod
    def from_mapping(cls, parameters: Mapping[str, object]) -> "B1Parameters":
        threshold = parameters.get("threshold")
        delta = parameters.get("changed_pixel_delta")
        if (
            parameters.keys() != {"threshold", "changed_pixel_delta"}
            or not isinstance(threshold, (int, float))
            or isinstance(threshold, bool)
            or type(delta) is not int
        ):
            raise ValueError("B1 requires a numeric threshold and integer changed-pixel delta")
        return cls(threshold, delta)

    def __post_init__(self) -> None:
        if (
            isinstance(self.threshold, bool)
            or not 0 <= self.threshold <= 1
            or type(self.changed_pixel_delta) is not int
            or not 1 <= self.changed_pixel_delta <= 255
        ):
            raise ValueError("Invalid B1 threshold or changed pixel delta")

    def as_parameters(self) -> dict[str, object]:
        return {
            "threshold": float(self.threshold) or 0.0,
            "changed_pixel_delta": self.changed_pixel_delta,
        }

    @property
    def sha256(self) -> str:
        payload = {"algorithm_version": ALGORITHM_VERSION, **self.as_parameters()}
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


def _source_key(frame: FrameIdentity) -> tuple[str, str, int, int, int, int]:
    return (
        frame.asset_id,
        frame.source_sha256,
        frame.source_stream_index,
        frame.first_pts,
        frame.time_base_num,
        frame.time_base_den,
    )


def _grayscale(frame: FrameSample) -> NDArray[np.uint8]:
    if not isinstance(frame, FrameSample):
        raise B1InputError("B1_FRAME_TYPE_INVALID")
    image = frame.metadata.image
    if image.pixel_format != "BGR8" or len(frame.pixels) != image.width * image.height * 3:
        raise B1InputError("B1_INVALID_BGR8")
    pixels = np.frombuffer(frame.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)
    return np.asarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY), dtype=np.uint8)


class B1Detector:
    """Consume one display-ordered asset and emit provisional hard-cut candidates."""

    def detect(
        self, frames: Iterable[FrameSample], parameters: Mapping[str, object]
    ) -> Iterator[Detection]:
        config = B1Parameters.from_mapping(parameters)
        config_sha256 = config.sha256
        stream = iter(frames)
        try:
            first = next(stream)
        except StopIteration:
            return
        previous_gray = _grayscale(first)
        previous = first.metadata.identity
        if previous.frame_index != 0:
            raise B1InputError("B1_FIRST_FRAME_NOT_ZERO")
        source_key = _source_key(previous)
        image = first.metadata.image
        del first
        for frame in stream:
            if not isinstance(frame, FrameSample):
                raise B1InputError("B1_FRAME_TYPE_INVALID")
            current = frame.metadata.identity
            if _source_key(current) != source_key:
                raise B1InputError("B1_SOURCE_CHANGED")
            if current.frame_index != previous.frame_index + 1 or current.pts <= previous.pts:
                raise B1InputError("B1_DISPLAY_ORDER_INVALID")
            if frame.metadata.image != image:
                raise B1InputError("B1_IMAGE_GEOMETRY_OR_PREPROCESSING_CHANGED")
            current_gray = _grayscale(frame)
            difference = cv2.absdiff(previous_gray, current_gray)
            mean = float(np.sum(difference, dtype=np.uint64)) / difference.size
            score = mean / 255.0
            if score >= config.threshold:
                changed = np.count_nonzero(difference >= config.changed_pixel_delta)
                key = (
                    ALGORITHM_VERSION,
                    config_sha256,
                    *source_key,
                    current.frame_index,
                    current.pts,
                )
                yield Detection(
                    detection_id="b1-"
                    + hashlib.sha256(
                        json.dumps(key, ensure_ascii=True, separators=(",", ":")).encode()
                    ).hexdigest(),
                    algorithm_version=ALGORITHM_VERSION,
                    config_sha256=config_sha256,
                    kind="HARD_CUT",
                    start=current,
                    score=score,
                    evidence={
                        "mean_absolute_difference": mean,
                        "normalized_difference_score": score,
                        "changed_pixel_ratio": changed / difference.size,
                        "changed_pixel_delta": config.changed_pixel_delta,
                        "threshold": config.threshold,
                        "previous_frame_index": previous.frame_index,
                        "previous_pts": str(previous.pts),
                    },
                )
            previous, previous_gray = current, current_gray
