"""Shared bounded image observations and exact event evidence."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, cast

import cv2
import numpy as np
from numpy.typing import NDArray

from shot_baselines.contracts import Contract, FrameIdentity, FrameSample

Float = NDArray[np.float32]
Image = NDArray[np.uint8]
Label = Literal[
    "HARD_CUT",
    "FLASH",
    "EXPOSURE_CHANGE",
    "OCCLUSION",
    "CAMERA_MOTION",
    "FADE_IN",
    "FADE_OUT",
    "DISSOLVE",
    "WIPE",
    "UNCERTAIN",
]
Scalar = str | float | int | bool


class Explanation(Contract):
    schema_version: Literal["coframe.coshot-explanation/v1"] = "coframe.coshot-explanation/v1"
    kind: Label
    start_frame: FrameIdentity
    end_frame: FrameIdentity | None = None
    score: float
    reason: str
    supports: dict[str, tuple[FrameIdentity, ...]]
    evidence: dict[str, Scalar]

    @property
    def interval(self) -> tuple[int, int]:
        start = self.start_frame.frame_index
        return start, self.end_frame.frame_index if self.end_frame else start + 1


@dataclass(frozen=True, slots=True)
class Observation:
    frame: FrameIdentity
    grey8: Image
    rgb: Float
    grey: Float
    blocks: Float
    luminance: float
    texture: float

    @property
    def time(self) -> Fraction:
        return self.frame.relative_time


def observe(sample: FrameSample) -> Observation:
    image = sample.metadata.image
    pixels = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)
    scale = min(1.0, 128 / max(image.width, image.height))
    width = max(8, round(image.width * scale / 8) * 8)
    height = max(8, round(image.height * scale / 8) * 8)
    proxy = cv2.resize(pixels, (width, height), interpolation=cv2.INTER_AREA)
    grey8 = cast(Image, cv2.cvtColor(proxy, cv2.COLOR_BGR2GRAY))
    grey = cast(Float, grey8.astype(np.float32) / 255)
    rgb = cast(Float, proxy.astype(np.float32) / 255)
    return Observation(
        sample.metadata.identity,
        grey8,
        rgb,
        grey,
        blocks(grey),
        float(grey.mean()),
        float(grey.std()),
    )


def blocks(image: Float) -> Float:
    height, width = image.shape
    return image.reshape(8, height // 8, 8, width // 8).transpose(0, 2, 1, 3).reshape(64, -1)


def mae(a: Float, b: Float) -> float:
    return float(np.abs(a - b).mean())


def shape_correlation(a: Observation, b: Observation) -> float:
    if min(a.texture, b.texture) < 0.006:
        return 0.0
    return float(np.mean((a.grey - a.luminance) * (b.grey - b.luminance)) / (a.texture * b.texture))


def explain(
    kind: Label,
    start: Observation,
    end: Observation | None,
    score: float,
    reason: str,
    supports: dict[str, list[Observation]],
    **details: Scalar,
) -> Explanation:
    return Explanation(
        kind=kind,
        start_frame=start.frame,
        end_frame=end.frame if end else None,
        score=float(np.clip(score, 0.0, 1.0)),
        reason=reason,
        supports={key: tuple(item.frame for item in rows) for key, rows in supports.items()},
        evidence=details,
    )
