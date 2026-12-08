"""Compare frozen B1/B2 on independent fixtures and inspect selected synthetic failures."""

import argparse
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import cv2
import numpy as np

from coframe_evaluation.shot_baselines.b1_runner import read_frozen_config as read_b1
from coframe_evaluation.shot_baselines.b2_runner import read_frozen_config as read_b2
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import Dataset
from coframe_evaluation.shot_baselines.preprocess import image_setup
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.b1_grayscale_diff import B1Detector
from shot_baselines.b2_hsv_histogram import (
    B2Detector,
    bgr_to_hsv,
    bhattacharyya_distance,
    histogram_counts,
    normalize_l1,
)
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample

RED = (0, 0, 255)
BLUE = (255, 0, 0)
YELLOW = (0, 255, 255)
WHITE = (255, 255, 255)
GRAY = (173, 173, 173)


def color(value):
    return [value] * 16


def fixtures():
    return [
        ("ordinary_hard_cut", [color((10, 10, 10)), color(GRAY)], [1]),
        ("low_light_different_hue", [color((0, 0, 24)), color((24, 0, 0))], [1]),
        ("high_light_hard_cut", [color((200, 200, 200)), color((0, 255, 255))], [1]),
        ("equal_gray_different_hue", [color((0, 0, 97)), color(BLUE)], [1]),
        ("flash", [color(RED), color(WHITE), color(RED)], []),
        ("motion_same_histogram", [[RED, BLUE] * 8, [BLUE, RED] * 8], []),
        ("occlusion", [color(RED), color((0, 0, 0)), color(RED)], []),
        ("gradual_exposure", [color((0, 0, v)) for v in (40, 41, 42, 43, 44, 45)], []),
        (
            "same_colors_different_layout",
            [[YELLOW] * 8 + [BLUE] * 8, [BLUE] * 8 + [YELLOW] * 8],
            [1],
        ),
        ("continuous_shot_changes_color", [color(RED), color((0, 255, 0))], []),
    ]


def _frame(case, index, pixels):
    image = image_setup({"width": 4, "height": 4, "pix_fmt": "yuv420p"}, 256, synthetic=True).image
    identity = FrameIdentity(
        asset_id=case,
        source_sha256="b" * 64,
        source_stream_index=0,
        frame_index=index,
        pts=index,
        first_pts=0,
        source_time_us=index * 40_000,
        relative_time_us=index * 40_000,
        time_base_num=1,
        time_base_den=25,
    )
    return FrameSample(
        FrameMetadata(identity=identity, image=image),
        bytes(component for pixel in pixels for component in pixel),
    )


def _analyze_normalization(dataset, tools, config):
    tolerance = 1e-6
    maximum = {"opencv_raw": 0.0, "opencv_l1": 0.0, "opencv_l2": 0.0}
    disagreement = dict.fromkeys(maximum, 0)
    count = 0
    sources = ["syn-hard-cut-rapid", "syn-low-light"]
    for key in sources:
        asset = dataset.open_asset(key, frozenset({"train"}), allow_public=False)
        previous = None
        with closing(decode_asset(asset, tools, DecodeSettings(), DecodeTiming())) as frames:
            for frame in frames:
                raw = histogram_counts(bgr_to_hsv(frame), config)
                probability = normalize_l1(raw)
                matrices = (
                    np.sqrt(probability),
                    raw.astype(np.float32),
                    probability.astype(np.float32),
                    (raw / np.linalg.norm(raw)).astype(np.float32),
                )
                if previous is not None:
                    score = bhattacharyya_distance(previous[0], matrices[0])
                    for i, mode in enumerate(maximum, 1):
                        value = cv2.compareHist(previous[i], matrices[i], cv2.HISTCMP_BHATTACHARYYA)
                        maximum[mode] = max(maximum[mode], abs(score - value))
                        disagreement[mode] += int(
                            (score >= config.threshold) != (value >= config.threshold)
                        )
                    count += 1
                previous = matrices
    return {
        "train_assets": sources,
        "adjacent_pairs": count,
        "implementation": "L1_FLOAT64",
        "opencv_reference": "HISTCMP_BHATTACHARYYA_FLOAT32",
        "max_absolute_score_difference": maximum,
        "decision_disagreement": disagreement,
        "within_illustrative_tolerance": all(error <= tolerance for error in maximum.values()),
        "used_for_parameter_selection": False,
    }


def _failure_sheet(dataset, tools, config, output):
    cases = (
        ("train", "syn-flash-single", [89, 90, 93, 94]),
        ("train", "syn-mixed-transitions", [239, 240, 254, 255]),
        ("validation", "syn-exposure-ramp", [19, 20, 55, 56]),
    )
    sheet = np.full((len(cases) * 175, 4 * 256, 3), 30, dtype=np.uint8)
    reports = []

    def inspect(stream: Iterator[FrameSample], requested, captured) -> Iterator[FrameSample]:
        for frame in stream:
            index = frame.metadata.identity.frame_index
            if index in requested:
                image = frame.metadata.image
                captured[index] = np.frombuffer(frame.pixels, dtype=np.uint8).reshape(
                    image.height, image.width, 3
                )
            yield frame

    for row, (split, key, ordinals) in enumerate(cases):
        asset = dataset.open_asset(key, frozenset({split}), allow_public=False)
        images = {}
        details = []
        with closing(decode_asset(asset, tools, DecodeSettings(), DecodeTiming())) as stream:
            for event in B2Detector().detect(
                inspect(stream, ordinals, images), {**config.as_parameters(), "threshold": 0.0}
            ):
                index = event.start.frame_index
                if index not in ordinals:
                    continue
                col = ordinals.index(index)
                x, y = col * 256, row * 175
                height, width = images[index].shape[:2]
                sheet[y : y + height, x : x + width] = images[index]
                cv2.putText(
                    sheet,
                    f"{index}  PTS {event.start.pts}  s={event.score:.3f}",
                    (x + 5, y + 162),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    (240, 240, 240),
                    1,
                )
                details.append(
                    {
                        "frame": event.start.model_dump(mode="json"),
                        "score": event.score,
                        "passes_frozen_threshold": event.score >= config.threshold,
                    }
                )
        if len(details) != len(ordinals):
            raise ValueError("Failure inspection missed selected frames")
        reports.append({"split": split, "asset_id": key, "frames": details})
    if not cv2.imwrite(str(output / "synthetic-failure-contact-sheet.png"), sheet):
        raise OSError("Could not write contact sheet")
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    repo = Path.cwd()
    b1, b1_hash = read_b1(repo)
    _, b2, b2_hash = read_b2(repo)
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    groups = []
    for case, pixels, expected in fixtures():
        frames = [_frame(case, i, colors) for i, colors in enumerate(pixels)]
        response = {"case": case, "known_hard_cut_display_indices": expected}
        for key, detector, config in (("b1", B1Detector(), b1), ("b2", B2Detector(), b2)):
            diagnostics = detector.detect(frames, {**config.as_parameters(), "threshold": 0.0})
            response[key] = [
                {
                    "frame_index": event.start.frame_index,
                    "score": event.score,
                    "would_detect": event.score >= config.threshold,
                }
                for event in diagnostics
            ]
        groups.append(response)
    dataset = Dataset(DatasetPaths.from_repo(repo))
    tools = MediaToolchain.load(repo)
    write_json(
        args.output / "paired-independent-fixtures.json",
        {
            "b1_frozen_config_sha256": b1_hash,
            "b2_frozen_config_sha256": b2_hash,
            "cases": groups,
        },
    )
    write_json(args.output / "normalization-check.json", _analyze_normalization(dataset, tools, b2))
    write_json(
        args.output / "failure-evidence.json",
        {
            "b2_frozen_config_sha256": b2_hash,
            "diagnostic_only": True,
            "cases": _failure_sheet(dataset, tools, b2, args.output),
        },
    )
    print("Wrote 10 paired fixtures, train normalization comparison, and frozen failure evidence")


if __name__ == "__main__":
    main()
