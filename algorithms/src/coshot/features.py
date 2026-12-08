"""Compact luminance, normalized structure and soft hue/saturation tile histograms."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

from shot_baselines.contracts import FrameIdentity, FrameSample

FloatArray = NDArray[np.float32]
TILES = 16
CHANNELS = ("luminance", "structure", "colour")
HUE_BINS, SAT_BINS = 8, 3


@dataclass(frozen=True, slots=True)
class FrameFeatures:
    frame: FrameIdentity
    grey: FloatArray
    luminance: FloatArray
    structure: FloatArray
    texture: FloatArray
    colour: FloatArray
    saturation: FloatArray


def _tiles(values: FloatArray) -> FloatArray:
    height, width = values.shape
    return values.reshape(4, height // 4, 4, width // 4).transpose(0, 2, 1, 3).reshape(TILES, -1)


def _histogram(hue: FloatArray, saturation: FloatArray) -> FloatArray:
    h = hue * (HUE_BINS / 360)
    s = saturation * (SAT_BINS - 1)
    h_low = h.astype(np.intp)
    s_low = s.astype(np.intp)
    dh, ds = h - h_low, s - s_low
    bins = np.zeros((TILES, HUE_BINS, SAT_BINS), dtype=np.float32)
    tile = np.arange(TILES)[:, None]
    for hue_step, hue_weight in ((0, 1 - dh), (1, dh)):
        for sat_step, sat_weight in ((0, 1 - ds), (1, ds)):
            np.add.at(
                bins,
                (tile, (h_low + hue_step) % HUE_BINS, np.minimum(s_low + sat_step, SAT_BINS - 1)),
                hue_weight * sat_weight * saturation,
            )
    mass = bins.sum(axis=(1, 2), keepdims=True)
    bins /= np.maximum(mass, 1e-8)
    return np.sqrt(bins).reshape(TILES, -1)


def extract(sample: FrameSample, edge: int, texture_floor: float) -> FrameFeatures:
    image = sample.metadata.image
    bgr = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)
    # Round the two low-pass dimensions to a multiple of four for equal-area tiles.
    longest = max(image.width, image.height, edge)
    width = max(4, (edge * image.width + 2 * longest) // (4 * longest) * 4)
    height = max(4, (edge * image.height + 2 * longest) // (4 * longest) * 4)
    reduced = cv2.resize(bgr, (width, height), interpolation=cv2.INTER_AREA).astype(np.float32)
    reduced /= 255
    grey = _tiles(cast(FloatArray, cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY)))
    mean = grey.mean(axis=1)
    texture = grey.std(axis=1)
    shape = cast(FloatArray, (grey - mean[:, None]) / np.maximum(texture[:, None], texture_floor))
    hsv = cast(FloatArray, cv2.cvtColor(reduced, cv2.COLOR_BGR2HSV))
    saturation = _tiles(hsv[:, :, 1])
    colour = _histogram(_tiles(hsv[:, :, 0]), saturation)
    return FrameFeatures(
        sample.metadata.identity, grey, mean, shape, texture, colour, saturation.mean(axis=1)
    )


def distances(a: FrameFeatures, b: FrameFeatures, texture_floor: float) -> FloatArray:
    luminance = 0.7 * np.abs(a.luminance - b.luminance) + 0.3 * np.mean(
        np.abs(a.grey - b.grey), axis=1
    )
    correlation = np.mean(a.structure * b.structure, axis=1)
    texture = np.where(
        (a.texture >= texture_floor) & (b.texture >= texture_floor),
        np.clip((1 - correlation) * 0.5, 0, 1),
        np.nan,
    )
    colour_distance = np.linalg.norm(a.colour - b.colour, axis=1) * np.sqrt(0.5)
    colour = np.where(
        np.minimum(a.saturation, b.saturation) >= 0.035,
        colour_distance,
        np.where(
            np.maximum(a.saturation, b.saturation) >= 0.035,
            np.abs(a.saturation - b.saturation),
            np.nan,
        ),
    )
    return np.stack((luminance, texture, colour)).astype(np.float32)
