"""Run controlled degradation, baselines and ablations for CoQuality."""

from __future__ import annotations

import argparse
import itertools
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.coquality.config import load_frozen
from coframe_evaluation.coquality.metrics import (
    intervals_for_reason,
    match_interval_metrics,
    summarize_quality,
)
from coframe_evaluation.shot_dataset.jsonio import write_json
from coquality import CoQuality, CoQualityConfig, CoQualityResult
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample, ImageInfo

WIDTH = 128
HEIGHT = 72
FPS = 25
FRAME_COUNT = 100
STEP_MS = 1000 // FPS
SOURCE = "c" * 64
IMAGE = ImageInfo(
    source_width=WIDTH,
    source_height=HEIGHT,
    display_width=WIDTH,
    display_height=HEIGHT,
    width=WIDTH,
    height=HEIGHT,
    sar_num=1,
    sar_den=1,
    rotation_degrees=0,
    source_pixel_format="bgr24",
    source_colour_space="bt709",
    source_colour_range="pc",
    source_colour_transfer="bt709",
    source_colour_primaries="bt709",
    normalization="controlled-bgr",
)


def working_set() -> int | None:
    executable = shutil.which("powershell") or shutil.which("pwsh")
    if executable is None:
        return None
    completed = subprocess.run(  # noqa: S603
        [
            executable,
            "-NoProfile",
            "-Command",
            f"[int64](Get-Process -Id {os.getpid()}).WorkingSet64",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return int(completed.stdout.strip())


def texture(index: int, seed: int = 0, shift: int = 0) -> np.ndarray:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    value = (x * 7 + y * 5 + (x // 4) * 23 + (y // 6) * 31 + seed + index * 2) % 256
    grey = np.roll(value.astype(np.uint8), shift, axis=1)
    return np.stack((grey, np.roll(grey, 5, axis=0), 255 - grey), axis=2)


def frame(index: int) -> FrameSample:
    pts = index * STEP_MS
    base = TimeBase(1, 1000)
    identity = FrameIdentity(
        asset_id="controlled-quality",
        source_sha256=SOURCE,
        source_stream_index=0,
        frame_index=index,
        pts=pts,
        time_base_num=1,
        time_base_den=1000,
        first_pts=0,
        source_time_us=ticks_to_us(pts, base),
        relative_time_us=ticks_to_us(pts, base),
    )
    return FrameSample(
        FrameMetadata(identity=identity, image=IMAGE),
        scene(index).tobytes(),
    )


SCENE = "normal"


def scene(index: int) -> np.ndarray:
    if SCENE == "normal":
        return texture(index, seed=index % 5)
    if SCENE == "blur":
        image = texture(index, seed=index % 4)
        sigma = 0.0 if index < 25 or index >= 63 else 4.5
        return image if sigma == 0 else cv2.GaussianBlur(image, (0, 0), sigmaX=sigma, sigmaY=sigma)
    if SCENE == "dark":
        image = texture(index, seed=index % 4).astype(np.float32)
        return np.clip(image * (0.035 if 25 <= index < 63 else 1), 0, 255).astype(np.uint8)
    if SCENE == "bright":
        image = texture(index, seed=index % 4).astype(np.float32)
        multiplier = 2.5 if 25 <= index < 63 else 1
        offset = 140 if 25 <= index < 63 else 0
        return np.clip(image * multiplier + offset, 0, 255).astype(np.uint8)
    if SCENE == "jitter":
        shifts = [0, 18, -16, 20, -18] if 25 <= index < 63 else [0]
        return texture(index, seed=1, shift=shifts[index % len(shifts)])
    if SCENE == "pan":
        return texture(index, seed=1, shift=index * 2)
    if SCENE == "freeze":
        return texture(12, seed=1) if 13 <= index < 68 else texture(index, seed=1)
    if SCENE == "static":
        return texture(0, seed=index % 2)
    if SCENE == "black":
        return (
            np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            if 25 <= index < 63
            else texture(index, seed=1)
        )
    if SCENE == "occlusion":
        if not 25 <= index < 63:
            return texture(index, seed=1)
        image = np.full((HEIGHT, WIDTH, 3), 24, dtype=np.uint8)
        image[:6, :8] = texture(index, seed=1)[:6, :8]
        return image
    if SCENE == "flash":
        if index == 37:
            return np.full((HEIGHT, WIDTH, 3), 255, dtype=np.uint8)
        return texture(index, seed=index % 4)
    if SCENE == "night":
        image = texture(index, seed=index % 4).astype(np.float32) * 0.22
        for x, y in ((24, 18), (80, 42), (108, 19)):
            cv2.circle(image, (x, y), 3, (255, 245, 220), -1)
        return np.clip(image, 0, 255).astype(np.uint8)
    if SCENE == "low-texture":
        y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
        value = (110 + x // 8 + y // 12).astype(np.uint8)
        return np.stack((value, value, value + 5), axis=2).clip(0, 255).astype(np.uint8)
    raise ValueError(SCENE)


def shot():
    from cokey import CokeyShot

    return CokeyShot(
        interval_id="controlled-shot",
        asset_id="controlled-quality",
        source_sha256=SOURCE,
        source_stream_index=0,
        detector_version="controlled-labels/v1",
        detector_config_sha256="d" * 64,
        interval_kind="SHOT",
        start_frame_index=0,
        end_frame_index_exclusive=FRAME_COUNT,
        start_pts=0,
        end_pts=FRAME_COUNT * STEP_MS,
        time_base_num=1,
        time_base_den=1000,
        start_relative_time_us=0,
        end_relative_time_us=FRAME_COUNT * STEP_MS * 1000,
    )


def run_scene(name: str, config: CoQualityConfig) -> CoQualityResult:
    global SCENE
    SCENE = name
    return CoQuality().run((frame(index) for index in range(FRAME_COUNT)), [shot()], config)


def windows_below(
    result: CoQualityResult, component: str, threshold: float
) -> list[tuple[int, int]]:
    intervals: list[tuple[int, int]] = []
    active: tuple[int, int] | None = None
    for window in result.windows:
        value = window.components[component].normalized  # type: ignore[index]
        if value is not None and value < threshold:
            active = (
                (
                    window.start_us,
                    window.end_us,
                )
                if active is None
                else (active[0], window.end_us)
            )
        elif active is not None:
            intervals.append(active)
            active = None
    if active is not None:
        intervals.append(active)
    return intervals


def fixed_fusion(result: CoQualityResult, threshold: float = 0.43) -> list[tuple[int, int]]:
    intervals: list[tuple[int, int]] = []
    active: tuple[int, int] | None = None
    for window in result.windows:
        value = window.technical_quality_score
        if value is not None and value < threshold:
            active = (
                (
                    window.start_us,
                    window.end_us,
                )
                if active is None
                else (active[0], window.end_us)
            )
        elif active is not None:
            intervals.append(active)
            active = None
    if active is not None:
        intervals.append(active)
    return intervals


def run_controlled(base: CoQualityConfig) -> dict[str, Any]:
    start_us = int(1.0 * 1_000_000)
    end_us = int(2.52 * 1_000_000)
    freeze_start_us = int(0.52 * 1_000_000)
    freeze_end_us = int(2.72 * 1_000_000)
    scenarios = {
        "normal": (None, []),
        "blur": ("BLUR_SUSPECTED", [(start_us, end_us)]),
        "dark": ("BLACK_SCREEN", [(start_us, end_us)]),
        "bright": ("OVER_EXPOSED", [(start_us, end_us)]),
        "jitter": ("MOTION_UNSTABLE", [(start_us, end_us)]),
        "pan": (None, []),
        "freeze": ("FREEZE_SUSPECTED", [(freeze_start_us, freeze_end_us)]),
        "static": (None, []),
        "black": ("BLACK_SCREEN", [(start_us, end_us)]),
        "occlusion": ("OCCLUSION_SUSPECTED", [(start_us, end_us)]),
        "flash": (None, []),
        "night": (None, []),
        "low-texture": (None, []),
    }
    no_hysteresis = base.model_copy(
        update={
            "min_risk_duration_ms": 0,
            "risk_exit_windows": 1,
            "merge_gap_ms": 0,
        }
    )
    no_motion = base.model_copy(update={"motion_enabled": False})
    no_availability = base.model_copy(update={"missing_component_policy": "NEUTRAL_0_5"})
    variants: dict[str, CoQualityConfig] = {
        "coquality": base,
        "no-hysteresis": no_hysteresis,
        "no-motion-evidence": no_motion,
        "neutral-missing-components": no_availability,
    }
    rows: dict[str, dict[str, Any]] = {}
    for name, (reference_reason, reference) in scenarios.items():
        rows[name] = {}
        run = run_scene(name, base)
        for variant, config in variants.items():
            result = run if variant == "coquality" else run_scene(name, config)
            if reference_reason in (
                "BLACK_SCREEN",
                "OVER_EXPOSED",
                "MOTION_UNSTABLE",
                "FREEZE_SUSPECTED",
                "OCCLUSION_SUSPECTED",
            ):
                predicted = intervals_for_reason(result.invalid_intervals, reference_reason)
            else:
                predicted = [
                    (row.start_us, row.end_us)
                    for row in result.invalid_intervals
                    if row.reason
                    not in {
                        "UNDER_EXPOSED",
                        "TRANSITION_RISK",
                        "LOW_INFORMATION",
                    }
                ]
            rows[name][variant] = {
                **summarize_quality(result),
                "interval_metrics": match_interval_metrics(predicted, reference),
            }
        sharpness_result = run if name == "blur" else run_scene("blur", base)
        exposure_result = run if name == "dark" else run_scene("dark", base)
        rows[name]["baseline_sharpness_threshold"] = {
            "interval_metrics": match_interval_metrics(
                windows_below(sharpness_result, "sharpness", 0.42),
                scenarios["blur"][1],
            )
        }
        rows[name]["baseline_exposure_threshold"] = {
            "interval_metrics": match_interval_metrics(
                windows_below(exposure_result, "exposure", 0.35),
                scenarios["dark"][1],
            )
        }
        rows[name]["baseline_fixed_fusion"] = {
            "interval_metrics": match_interval_metrics(
                fixed_fusion(run),
                reference,
            )
        }
        rows[name]["truth_scope"] = "CONTROLLED_DEGRADATION_NOT_NATURAL_LABEL"
    return {
        "schema_version": "coframe.coquality-controlled/v1",
        "scope": "CONTROLLED_DEGRADATION_ONLY_NOT_NATURAL_GROUND_TRUTH",
        "frame_count": FRAME_COUNT,
        "fps": FPS,
        "scenarios": rows,
    }


def monotonicity(base: CoQualityConfig) -> dict[str, Any]:
    global SCENE
    blur_rows = []
    for sigma in (0.0, 1.0, 2.0, 3.5, 5.0, 7.0):
        identities = []
        for index in range(25):
            pts = index * STEP_MS
            identities.append(
                FrameSample(
                    FrameMetadata(
                        identity=FrameIdentity(
                            asset_id="controlled-quality",
                            source_sha256=SOURCE,
                            source_stream_index=0,
                            frame_index=index,
                            pts=pts,
                            time_base_num=1,
                            time_base_den=1000,
                            first_pts=0,
                            source_time_us=pts * 1000,
                            relative_time_us=pts * 1000,
                        ),
                        image=IMAGE,
                    ),
                    (
                        texture(index, seed=index % 4)
                        if sigma == 0
                        else cv2.GaussianBlur(
                            texture(index, seed=index % 4),
                            (0, 0),
                            sigmaX=sigma,
                            sigmaY=sigma,
                        )
                    ).tobytes(),
                )
            )
        short = shot().model_copy(
            update={
                "end_frame_index_exclusive": 25,
                "end_pts": 25 * STEP_MS,
                "end_relative_time_us": 25 * STEP_MS * 1000,
            }
        )
        result = CoQuality().run(identities, [short], base)
        values = [
            row.components["sharpness"].normalized
            for row in result.windows
            if row.components["sharpness"].normalized is not None
        ]
        blur_rows.append(
            {
                "sigma": sigma,
                "mean_sharpness": sum(values) / len(values) if values else None,
            }
        )
    levels = []
    for multiplier in (0.02, 0.05, 0.10, 0.25, 0.50, 1.0):
        SCENE = "normal"
        samples = []
        for index in range(25):
            pts = index * STEP_MS
            image = np.clip(
                texture(index, seed=index % 4).astype(np.float32) * multiplier,
                0,
                255,
            ).astype(np.uint8)
            samples.append(
                FrameSample(
                    FrameMetadata(
                        identity=FrameIdentity(
                            asset_id="controlled-quality",
                            source_sha256=SOURCE,
                            source_stream_index=0,
                            frame_index=index,
                            pts=pts,
                            time_base_num=1,
                            time_base_den=1000,
                            first_pts=0,
                            source_time_us=pts * 1000,
                            relative_time_us=pts * 1000,
                        ),
                        image=IMAGE,
                    ),
                    image.tobytes(),
                )
            )
        short = shot().model_copy(
            update={
                "end_frame_index_exclusive": 25,
                "end_pts": 25 * STEP_MS,
                "end_relative_time_us": 25 * STEP_MS * 1000,
            }
        )
        result = CoQuality().run(samples, [short], base)
        values = [
            row.components["exposure"].normalized
            for row in result.windows
            if row.components["exposure"].normalized is not None
        ]
        levels.append(
            {
                "luma_multiplier": multiplier,
                "mean_exposure": sum(values) / len(values) if values else None,
            }
        )
    return {
        "blur": blur_rows,
        "blur_nonincreasing": all(
            left["mean_sharpness"] is None
            or right["mean_sharpness"] is None
            or left["mean_sharpness"] >= right["mean_sharpness"]
            for left, right in itertools.pairwise(blur_rows)
        ),
        "darkness": levels,
        "darkness_nonincreasing_to_normal": all(
            left["mean_exposure"] is None
            or right["mean_exposure"] is None
            or left["mean_exposure"] <= right["mean_exposure"]
            for left, right in itertools.pairwise(levels)
        ),
        "scope": "CONTROLLED_MONOTONICITY_NOT_HUMAN_RANK_CORRELATION",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    frozen, config = load_frozen()
    started = time.perf_counter()
    memory_start = working_set()
    controlled = run_controlled(config)
    monotonic = monotonicity(config)
    memory_end = working_set()
    document = {
        **controlled,
        "algorithm_version": frozen["algorithm_version"],
        "config_sha256": config.sha256,
        "algorithm_source_sha256": frozen["source_sha256"],
        "monotonicity": monotonic,
        "resource_observation": {
            "working_set_start_bytes": memory_start,
            "working_set_end_bytes": memory_end,
            "wall_seconds": time.perf_counter() - started,
            "scope": "CURRENT_PROCESS_ONLY_CONTROLLED_SCENARIOS",
        },
        "human_ground_truth": "NOT_APPLICABLE",
        "natural_video_accuracy": "NOT_MEASURED_IN_CONTROLLED_REPORT",
    }
    write_json(output / "controlled-results.json", document)
    print(json.dumps({"output": str(output), "scenarios": len(controlled["scenarios"])}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
