"""Analyze the exposed fade-motion failure with exact frame evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path

import cv2
import numpy as np

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.experiment import base_config
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.fusion import FusionConfig
from coshot_explain.motion import MotionEstimator
from coshot_explain.signals import Observation, mae, observe, shape_correlation
from coshot_explain.transition import TransitionDetector

DATASET = ROOT / ".tools/phase-03-1-2-3/hard-controls-validation"
ASSET = "syn03123-validation-fade-motion"


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sheet(rows: list[tuple[int, Observation]], target: Path) -> None:
    tiles = []
    for index, observation in rows:
        tile = np.array(observation.grey8, copy=True)
        tile = cv2.resize(tile, (320, 240), interpolation=cv2.INTER_NEAREST)
        tile = cv2.cvtColor(tile, cv2.COLOR_GRAY2BGR)
        cv2.putText(
            tile,
            f"{index} Y={observation.luminance:.3f}",
            (8, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    rows_out = [np.hstack(tiles[start : start + 4]) for start in range(0, len(tiles), 4)]
    target.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(target), np.vstack(rows_out)):
        raise OSError(f"Could not write {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    tools = MediaToolchain.load(ROOT)
    row = next(item for item in load_split(DATASET, "validation") if item.asset_id == ASSET)
    settings = DecodeSettings(long_edge=128, threads=1, timeout_seconds=120)
    asset = row.open(DATASET, "validation")
    with closing(decode_asset(asset, tools, settings, DecodeTiming())) as decoded:
        observations = [observe(sample) for sample in decoded]
    if len(observations) != row.index.frame_count:
        raise ValueError("Decoded count differs from frozen index")
    transition = TransitionDetector(
        FusionConfig().transition_threshold,
        min(FusionConfig().lookahead_ms - 80, 780),
    )
    motion = MotionEstimator(FusionConfig().motion_model, FusionConfig().minimum_overlap)
    trajectory = []
    previous = None
    for frame in observations:
        trajectory.append(
            {
                "frame": frame.frame.frame_index,
                "pts": frame.frame.pts,
                "relative_time_us": frame.frame.relative_time_us,
                "luminance": frame.luminance,
                "texture": frame.texture,
                "adjacent_mae": None if previous is None else mae(previous.grey, frame.grey),
            }
        )
        previous = frame
    evaluations = []
    for start in range(34, 54):
        past = observations[max(0, start - 6) : start]
        future = observations[start:]
        if len(past) < 2:
            continue
        evaluation = transition.evaluate(past, future, eof=False)
        before, previous_frame, current = past[-1], past[-2], future[0]
        fits = motion.evaluate(before, current)
        evaluations.append(
            {
                "start_frame": start,
                "before_frame": before.frame.frame_index,
                "previous_step_mae": mae(previous_frame.grey, before.grey),
                "onset_mae": mae(before.grey, current.grey),
                "luminance_delta": current.luminance - before.luminance,
                "structure_correlation": shape_correlation(before, current),
                "possible_fade_onset": transition._possible_fade_onset(
                    previous_frame, before, current
                ),
                "transition": None
                if evaluation is None
                else {
                    "kind": evaluation.kind,
                    "start": evaluation.start_frame.frame_index,
                    "end": (
                        evaluation.end_frame.frame_index
                        if evaluation.end_frame is not None
                        else None
                    ),
                    "reason": evaluation.reason,
                    "evidence": evaluation.evidence,
                },
                "motion": [
                    {
                        "model": fit.model,
                        "reliable": fit.reliable,
                        "reason": fit.reason,
                        "overlap": fit.overlap,
                        "improvement": fit.improvement,
                        "raw_residual": fit.raw_residual,
                        "compensated_residual": fit.compensated_residual,
                    }
                    for fit in fits
                ],
            }
        )
    _sheet(
        [(index, observations[index]) for index in range(35, 55)],
        args.output / "fade-motion-contact-sheet.png",
    )
    result = {
        "schema_version": "coframe.phase03124-fade-motion-analysis/v1",
        "asset_id": ASSET,
        "source_sha256": row.index.source_sha256,
        "index_sha256": row.index.index_sha256,
        "configuration": {
            "transition": FusionConfig().model_dump(mode="json"),
            "base": base_config().model_dump(mode="json"),
        },
        "reference": row.recipe["refs"],
        "trajectory": trajectory,
        "evaluations": evaluations,
        "contact_sheet_sha256": _digest(args.output / "fade-motion-contact-sheet.png"),
        "finding": (
            "The moving foreground makes the previous-step change exceed the v0.2.2 "
            "stationary-onset gate even though luminance decays monotonically toward black."
        ),
    }
    write_json(args.output / "fade-motion-analysis.json", result)
    print(
        json.dumps(
            {
                "possible_onsets": [
                    item["start_frame"] for item in evaluations if item["possible_fade_onset"]
                ],
                "transitions": [
                    item["transition"] for item in evaluations if item["transition"] is not None
                ],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
