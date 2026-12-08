"""Measure selected train frame features for Phase 03.1.2.0 without scoring detections."""

from __future__ import annotations

import argparse
import json
import platform
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import Dataset
from coframe_evaluation.shot_dataset.frames import FrameAsset, probe_frame_records
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from shot_baselines.contracts import FrameIdentity

ROOT = Path(__file__).resolve().parents[1]
TRAIN = frozenset({"train"})
PUBLIC_TRAIN = "pub-nasa-artemis-ii-rollout"
PUBLIC_ACQUISITION = "coshot-train-mexico-city-ollie-030"
ACQUIRED_HASH = "440c6545b4b4f3a143f72553c63e8c7fd745833692b63c978a4b8fe255de50a8"
Frame = NDArray[np.uint8]


@dataclass(frozen=True)
class Sample:
    identity: FrameIdentity
    bgr: Frame


def capture(
    dataset: Dataset, tools: MediaToolchain, asset_id: str, indices: Iterable[int]
) -> dict[int, Sample]:
    wanted = frozenset(indices)
    asset = dataset.open_asset(asset_id, TRAIN, allow_public=asset_id == PUBLIC_TRAIN)
    captured = {}
    for sample in decode_asset(asset, tools, DecodeSettings(), DecodeTiming()):
        identity = sample.metadata.identity
        if identity.frame_index in wanted:
            image = sample.metadata.image
            pixels = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(
                image.height, image.width, 3
            )
            captured[identity.frame_index] = Sample(identity, pixels)
    if captured.keys() != wanted:
        raise ValueError(f"Missing train frames for {asset_id}")
    return captured


def gray(bgr: Frame) -> Frame:
    return np.asarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), dtype=np.uint8)


def mirror(sample: Sample) -> Sample:
    return Sample(sample.identity, np.ascontiguousarray(sample.bgr[:, ::-1]))


def histogram(hsv: Frame, bins: tuple[int, ...]) -> NDArray[np.float32]:
    channels = list(range(len(bins)))
    ranges = [0, 180, 0, 256, 0, 256][: 2 * len(bins)]
    counts = cv2.calcHist([hsv], channels, None, list(bins), ranges).flatten()
    return np.sqrt(counts / counts.sum())


def hellinger(left: Frame, right: Frame, bins: tuple[int, ...]) -> float:
    a, b = histogram(left, bins), histogram(right, bins)
    return float(np.linalg.norm(a - b) / np.sqrt(2))


def gray_distance(left: Frame, right: Frame) -> float:
    return float(cv2.absdiff(left, right).mean() / 255)


def structural_distance(left: Frame, right: Frame) -> float | None:
    a, b = left.astype(np.float64) - left.mean(), right.astype(np.float64) - right.mean()
    if min(a.std(), b.std()) < 1:
        return None
    correlation = float(np.vdot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    return (1 - max(-1.0, min(1.0, correlation))) / 2


def compare(left: Frame, right: Frame) -> dict[str, object]:
    a, b = gray(left), gray(right)
    ha, hb = (
        np.asarray(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), dtype=np.uint8)
        for frame in (left, right)
    )
    tile_luma, tile_hs = [], []
    for ys in np.array_split(np.arange(a.shape[0]), 4):
        for xs in np.array_split(np.arange(a.shape[1]), 4):
            tile = np.s_[ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1]
            tile_luma.append(round(gray_distance(a[tile], b[tile]), 6))
            tile_hs.append(round(hellinger(ha[tile], hb[tile], (12, 6)), 6))
    return {
        "gray_mae_255": gray_distance(a, b),
        "gray_mean_left": float(a.mean()),
        "gray_mean_right": float(b.mean()),
        "saturated_white_delta": float((b >= 250).mean() - (a >= 250).mean()),
        "global_hsv_hellinger": hellinger(ha, hb, (12, 6, 6)),
        "mean_hsv_pixel_delta": float(cv2.absdiff(ha, hb).mean()),
        "gray_structure_distance": structural_distance(a, b),
        "tile_gray_mae_255_row_major_4x4": tile_luma,
        "tile_hs_hellinger_row_major_4x4": tile_hs,
    }


def translation(left: Frame, right: Frame) -> dict[str, object]:
    a, b = gray(left), gray(right)
    height, width = a.shape
    window = cv2.createHanningWindow((width, height), cv2.CV_32F)
    shift, response = cv2.phaseCorrelate(a.astype(np.float32), b.astype(np.float32), window)
    dx, dy = map(round, shift)
    x0, x1 = max(0, -dx), min(width, width - dx)
    y0, y1 = max(0, -dy), min(height, height - dy)
    if x0 >= x1 or y0 >= y1:
        return {"shift_xy": [dx, dy], "response": response, "overlap_fraction": 0}
    aa, bb = a[y0:y1, x0:x1], b[y0 + dy : y1 + dy, x0 + dx : x1 + dx]
    return {
        "shift_xy": [dx, dy],
        "response": response,
        "overlap_fraction": aa.size / a.size,
        "before_gray_mae_255": gray_distance(a[y0:y1, x0:x1], b[y0:y1, x0:x1]),
        "after_gray_mae_255": gray_distance(aa, bb),
    }


def observation(name: str, left: Sample, right: Sample) -> dict[str, object]:
    return {
        "case": name,
        "left": left.identity.model_dump(mode="json"),
        "right": right.identity.model_dump(mode="json"),
        "features": compare(left.bgr, right.bgr),
        "translation_diagnostic": translation(left.bgr, right.bgr),
    }


def gradual_traces(dataset: Dataset, tools: MediaToolchain) -> list[dict[str, object]]:
    traces: list[dict[str, object]] = []
    for asset_id, indices in (
        ("syn-fade-in-out", (0, 6, 12, 18, 24, 30, 150, 156, 162, 168, 174, 179)),
        ("syn-dissolve-04s", (68, 69, 72, 75, 78, 81, 82)),
        ("syn-mixed-transitions", (134, 135, 141, 147, 153, 159, 165, 166)),
    ):
        frames = capture(dataset, tools, asset_id, indices)
        row: dict[str, object] = {
            "asset_id": asset_id,
            "frames": [
                {
                    "identity": sample.identity.model_dump(mode="json"),
                    "gray_mean": float(gray(sample.bgr).mean()),
                    "gray_std": float(gray(sample.bgr).std()),
                    "gray_column_means": [
                        float(column.mean())
                        for column in np.array_split(gray(sample.bgr), 4, axis=1)
                    ],
                }
                for sample in frames.values()
            ],
        }
        traces.append(row)
    return traces


def acquired_index(tools: MediaToolchain) -> dict[str, object]:
    path = ROOT / ".tools/coshot-phase-03-1-2-0/mexico-city-ollie-030.webm"
    if (
        path.resolve() != path
        or path.stat().st_size != 335_186
        or sha256_file(path) != ACQUIRED_HASH
    ):
        raise ValueError("The fixed public acquisition failed integrity verification")
    with path.open("rb") as stream:
        if stream.read(4) != bytes.fromhex("1a45dfa3"):
            raise ValueError("The public acquisition must have an EBML header")
    rows = probe_frame_records(FrameAsset(PUBLIC_ACQUISITION, ACQUIRED_HASH, path), tools)
    return {
        "role": "TRAIN_TIMING_CONTROL_ONLY_MISSING_COLOUR_TAGS",
        "status": "INDEXED_WITH_FFPROBE_NOT_DECODED_TO_FRAMESAMPLE",
        "bytes": path.stat().st_size,
        "source_sha256": ACQUIRED_HASH,
        "frames": [row.model_dump(mode="json") for row in rows],
    }


def study() -> dict[str, object]:
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    dataset = Dataset(DatasetPaths.from_repo(ROOT))
    tools = MediaToolchain.load(ROOT)
    observations: list[dict[str, object]] = []
    for asset_id, pairs in (
        ("syn-mixed-transitions", ((239, 240), (253, 254), (254, 255), (250, 259))),
        ("syn-flash-single", ((89, 90), (93, 94), (89, 94))),
        ("syn-flash-burst", ((59, 60), (62, 63), (59, 63))),
        ("syn-occlusion-pass", ((59, 60), (126, 127), (59, 127))),
        ("syn-hard-cut-rapid", ((73, 74), (74, 75), (75, 76), (70, 80))),
        (PUBLIC_TRAIN, ((60, 61), (61, 62), (72, 73), (120, 121))),
    ):
        frames = capture(dataset, tools, asset_id, (index for pair in pairs for index in pair))
        observations.extend(observation(asset_id, frames[a], frames[b]) for a, b in pairs)

    motion = capture(dataset, tools, "syn-fast-motion", range(31))
    gray_scores = [
        gray_distance(gray(motion[i - 1].bgr), gray(motion[i].bgr)) for i in range(1, 31)
    ]
    peak = int(np.argmax(gray_scores)) + 1
    motion_case = observation("syn-fast-motion", motion[peak - 1], motion[peak])
    motion_case["gray_mae_distribution_frames_1_to_30"] = dict(
        zip(
            ("min", "median", "p95", "max"),
            map(float, np.percentile(gray_scores, [0, 50, 95, 100])),
            strict=True,
        )
    )
    observations.append(motion_case)

    hard = capture(dataset, tools, "syn-hard-cut-rapid", (73, 74, 75, 76))
    dimmed = {
        i: Sample(
            s.identity,
            np.repeat((100 + gray(s.bgr) * 0.09).astype(np.uint8)[..., None], 3, axis=2),
        )
        for i, s in hard.items()
    }
    for a, b in ((73, 74), (74, 75), (75, 76)):
        observations.append(observation("train-contrast-compression", dimmed[a], dimmed[b]))

    public = capture(dataset, tools, PUBLIC_TRAIN, (60, 61, 62))
    for a, b in ((60, 61), (61, 62)):
        observations.append(observation("train-public-hard-reframe", public[a], mirror(public[b])))
    for i in public:
        observations.append(observation("same-bins-reordered-pixels", public[i], mirror(public[i])))

    return {
        "schema_version": "coframe.coshot-feature-study/v1",
        "purpose": (
            "Feature diagnosis. Derived rows retain parent identities only. No detection metrics."
        ),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "ffmpeg": "9.1",
        "long_edge": 256,
        "threads": 1,
        "observations": observations,
        "train_gradual_traces": gradual_traces(dataset, tools),
        "acquired_public_index": acquired_index(tools),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = json.dumps(study(), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    args.output.write_bytes(payload.encode("utf-8"))


if __name__ == "__main__":
    main()
