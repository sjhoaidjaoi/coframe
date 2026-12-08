"""PySceneDetect ContentDetector adapter over CoFrame exact display frames."""

import hashlib
import json
import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from fractions import Fraction

import numpy as np
from numpy.typing import NDArray
from scenedetect import ContentDetector
from scenedetect.common import FrameTimecode, Timecode
from scenedetect.stats_manager import StatsManager

from .contracts import Detection, FrameIdentity, FrameSample

ALGORITHM_VERSION = "b3-pyscenedetect-content/v1"
DETECTOR_VERSION = "scenedetect-0.7.3"
DETECTOR_CLASS = "ContentDetector"
ADAPTER_VERSION = "b3-exact-pts-timecode-adapter/v1"
FILTER_MODE = "MERGE"
_PARAMETER_KEYS = frozenset(
    {
        "threshold",
        "min_scene_len_seconds",
        "delta_hue",
        "delta_sat",
        "delta_lum",
        "delta_edges",
        "luma_only",
        "kernel_size",
        "filter_mode",
    }
)


class B3InputError(ValueError):
    """The frame sequence or adapter configuration is invalid."""


def _numeric(value: object, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"B3 parameter {name} must be numeric")
    return float(value)


@dataclass(frozen=True, slots=True)
class B3Parameters:
    threshold: float
    min_scene_len_seconds: float
    delta_hue: float
    delta_sat: float
    delta_lum: float
    delta_edges: float
    luma_only: bool
    kernel_size: int | None
    filter_mode: str = "MERGE"

    @classmethod
    def from_mapping(cls, parameters: Mapping[str, object]) -> "B3Parameters":
        if parameters.keys() != _PARAMETER_KEYS:
            raise ValueError("B3 requires the complete frozen ContentDetector parameter set")
        threshold = parameters["threshold"]
        min_scene_len_seconds = parameters["min_scene_len_seconds"]
        delta_hue = parameters["delta_hue"]
        delta_sat = parameters["delta_sat"]
        delta_lum = parameters["delta_lum"]
        delta_edges = parameters["delta_edges"]
        luma_only = parameters["luma_only"]
        kernel_size = parameters["kernel_size"]
        filter_mode = parameters["filter_mode"]
        if (
            not isinstance(luma_only, bool)
            or (kernel_size is not None and type(kernel_size) is not int)
            or filter_mode not in {"MERGE", "SUPPRESS"}
        ):
            raise ValueError("Invalid B3 luma, kernel or filter configuration")
        return cls(
            threshold=_numeric(threshold, "threshold"),
            min_scene_len_seconds=_numeric(min_scene_len_seconds, "min_scene_len_seconds"),
            delta_hue=_numeric(delta_hue, "delta_hue"),
            delta_sat=_numeric(delta_sat, "delta_sat"),
            delta_lum=_numeric(delta_lum, "delta_lum"),
            delta_edges=_numeric(delta_edges, "delta_edges"),
            luma_only=luma_only,
            kernel_size=kernel_size,
            filter_mode=filter_mode,
        )

    def __post_init__(self) -> None:
        values = (
            self.threshold,
            self.min_scene_len_seconds,
            self.delta_hue,
            self.delta_sat,
            self.delta_lum,
            self.delta_edges,
        )
        if (
            not self.filter_mode == "MERGE"
            or any(not math.isfinite(value) for value in values)
            or not 0.0 <= self.threshold <= 255.0
            or self.min_scene_len_seconds < 0.0
            or any(
                weight < 0.0
                for weight in (
                    self.delta_hue,
                    self.delta_sat,
                    self.delta_lum,
                    self.delta_edges,
                )
            )
            or self.delta_hue + self.delta_sat + self.delta_lum + self.delta_edges <= 0.0
            or not isinstance(self.luma_only, bool)
            or (
                self.kernel_size is not None and (self.kernel_size < 3 or self.kernel_size % 2 == 0)
            )
        ):
            raise ValueError("Invalid PySceneDetect ContentDetector parameters")

    def as_parameters(self) -> dict[str, object]:
        return {
            "threshold": self.threshold,
            "min_scene_len_seconds": self.min_scene_len_seconds,
            "delta_hue": self.delta_hue,
            "delta_sat": self.delta_sat,
            "delta_lum": self.delta_lum,
            "delta_edges": self.delta_edges,
            "luma_only": self.luma_only,
            "kernel_size": self.kernel_size,
            "filter_mode": self.filter_mode,
        }

    @property
    def sha256(self) -> str:
        payload = {
            "algorithm_version": ALGORITHM_VERSION,
            "detector_class": DETECTOR_CLASS,
            "detector_version": DETECTOR_VERSION,
            "adapter_version": ADAPTER_VERSION,
            "parameters": self.as_parameters(),
        }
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


def _timecode_key(timecode: FrameTimecode) -> tuple[int, int, int]:
    base = timecode.time_base
    return timecode.pts, base.numerator, base.denominator


def _bgr(frame: FrameSample) -> NDArray[np.uint8]:
    if not isinstance(frame, FrameSample):
        raise B3InputError("B3_FRAME_TYPE_INVALID")
    image = frame.metadata.image
    if image.pixel_format != "BGR8" or len(frame.pixels) != image.width * image.height * 3:
        raise B3InputError("B3_INVALID_BGR8")
    return np.frombuffer(frame.pixels, dtype=np.uint8).reshape(image.height, image.width, 3)


class B3Detector:
    """Run upstream ContentDetector without a second decoder or approximate VFR mapping."""

    def detect(
        self, frames: Iterable[FrameSample], parameters: Mapping[str, object]
    ) -> Iterator[Detection]:
        config = B3Parameters.from_mapping(parameters)
        config_sha256 = config.sha256
        stats = StatsManager()
        detector = ContentDetector(
            threshold=config.threshold,
            min_scene_len=config.min_scene_len_seconds,
            weights=ContentDetector.Components(
                delta_hue=config.delta_hue,
                delta_sat=config.delta_sat,
                delta_lum=config.delta_lum,
                delta_edges=config.delta_edges,
            ),
            luma_only=config.luma_only,
            kernel_size=config.kernel_size,
        )
        detector.stats_manager = stats
        stream = iter(frames)
        try:
            first = next(stream)
        except StopIteration:
            return
        if not isinstance(first, FrameSample):
            raise B3InputError("B3_FRAME_TYPE_INVALID")
        first_identity = first.metadata.identity
        if first_identity.frame_index != 0:
            raise B3InputError("B3_FIRST_FRAME_NOT_ZERO")
        source = _source_key(first_identity)
        image = first.metadata.image
        previous = first_identity
        identities: dict[tuple[int, int, int], FrameIdentity] = {}
        emitted: set[tuple[int, int, int]] = set()
        last_timecode: FrameTimecode | None = None

        def process(
            frame: FrameSample, call_frame_index: int, *, first_frame: bool = False
        ) -> Iterator[Detection]:
            nonlocal previous, last_timecode
            identity = frame.metadata.identity
            if _source_key(identity) != source:
                raise B3InputError("B3_SOURCE_CHANGED")
            if not first_frame and (
                identity.frame_index != previous.frame_index + 1 or identity.pts <= previous.pts
            ):
                raise B3InputError("B3_DISPLAY_ORDER_INVALID")
            if frame.metadata.image != image:
                raise B3InputError("B3_IMAGE_GEOMETRY_OR_PREPROCESSING_CHANGED")
            relative_pts = identity.pts - identity.first_pts
            time_base = Fraction(identity.time_base_num, identity.time_base_den)
            timecode = FrameTimecode(
                Timecode(relative_pts, time_base),
                # Required by the API. It is not used to recover a display frame.
                fps=Fraction(1, 1),
            )
            key = _timecode_key(timecode)
            if key in identities:
                raise B3InputError("B3_DUPLICATE_TIMECODE")
            identities[key] = identity
            cuts = detector.process_frame(timecode, _bgr(frame))
            last_timecode = timecode
            previous = identity
            for cut in cuts:
                cut_key = _timecode_key(cut)
                if cut_key in emitted or cut_key not in identities:
                    raise B3InputError("B3_UPSTREAM_CUT_MAPPING_INVALID")
                score_values = stats.get_metrics(cut, [ContentDetector.FRAME_SCORE_KEY])
                score = score_values[0]
                if (
                    not isinstance(score, (int, float))
                    or isinstance(score, bool)
                    or not math.isfinite(float(score))
                ):
                    raise B3InputError("B3_UPSTREAM_SCORE_UNAVAILABLE")
                emitted.add(cut_key)
                mapped = identities[cut_key]
                fingerprint = json.dumps(
                    (
                        ALGORITHM_VERSION,
                        config_sha256,
                        *source,
                        mapped.frame_index,
                        mapped.pts,
                    ),
                    ensure_ascii=True,
                    separators=(",", ":"),
                )
                yield Detection(
                    detection_id="b3-" + hashlib.sha256(fingerprint.encode()).hexdigest(),
                    algorithm_version=ALGORITHM_VERSION,
                    config_sha256=config_sha256,
                    kind="HARD_CUT",
                    start=mapped,
                    score=float(score),
                    evidence={
                        "detector_version": DETECTOR_VERSION,
                        "detector_class": DETECTOR_CLASS,
                        "adapter_version": ADAPTER_VERSION,
                        "filter_mode": config.filter_mode,
                        "content_val": float(score),
                        "threshold": config.threshold,
                        "min_scene_len_seconds": config.min_scene_len_seconds,
                        "delta_hue": config.delta_hue,
                        "delta_sat": config.delta_sat,
                        "delta_lum": config.delta_lum,
                        "delta_edges": config.delta_edges,
                        "luma_only": config.luma_only,
                        "kernel_size": "AUTO" if config.kernel_size is None else config.kernel_size,
                        "mapping": "EXACT_RELATIVE_PTS_AND_TIME_BASE",
                        "cut_returned_during_frame_index": call_frame_index,
                    },
                )

        yielded: Iterator[Detection] = process(first, 0, first_frame=True)
        yield from yielded
        for frame in stream:
            yield from process(frame, frame.metadata.identity.frame_index)
        if last_timecode is not None:
            for cut in detector.post_process(last_timecode):
                cut_key = _timecode_key(cut)
                if cut_key in emitted or cut_key not in identities:
                    raise B3InputError("B3_UPSTREAM_POST_PROCESS_MAPPING_INVALID")
                score_values = stats.get_metrics(cut, [ContentDetector.FRAME_SCORE_KEY])
                score = score_values[0]
                if (
                    not isinstance(score, (int, float))
                    or isinstance(score, bool)
                    or not math.isfinite(float(score))
                ):
                    raise B3InputError("B3_UPSTREAM_POST_PROCESS_SCORE_UNAVAILABLE")
                mapped = identities[cut_key]
                yield Detection(
                    detection_id="b3-"
                    + hashlib.sha256(
                        json.dumps(
                            (
                                ALGORITHM_VERSION,
                                config_sha256,
                                *source,
                                mapped.frame_index,
                                mapped.pts,
                            ),
                            ensure_ascii=True,
                            separators=(",", ":"),
                        ).encode()
                    ).hexdigest(),
                    algorithm_version=ALGORITHM_VERSION,
                    config_sha256=config_sha256,
                    kind="HARD_CUT",
                    start=mapped,
                    score=float(score),
                    evidence={
                        "detector_version": DETECTOR_VERSION,
                        "detector_class": DETECTOR_CLASS,
                        "adapter_version": ADAPTER_VERSION,
                        "filter_mode": config.filter_mode,
                        "content_val": float(score),
                        "threshold": config.threshold,
                        "min_scene_len_seconds": config.min_scene_len_seconds,
                        "delta_hue": config.delta_hue,
                        "delta_sat": config.delta_sat,
                        "delta_lum": config.delta_lum,
                        "delta_edges": config.delta_edges,
                        "luma_only": config.luma_only,
                        "kernel_size": "AUTO" if config.kernel_size is None else config.kernel_size,
                        "mapping": "EXACT_RELATIVE_PTS_AND_TIME_BASE",
                        "cut_returned_during_frame_index": mapped.frame_index,
                        "upstream_phase": "POST_PROCESS",
                    },
                )
