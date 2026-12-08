"""Separate edit, gradual, candidate, non-edit and uncertainty scoring."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.shot_baselines.b1_matching import Cut, match_cuts
from coframe_evaluation.shot_dataset.exact_matching import Candidate, match_candidates
from coframe_evaluation.shot_dataset.jsonio import write_json

HARD = "HARD_CUT"
GRADUAL = {"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"}
TOLERANCE = Fraction(100, 1000)
IOU_THRESHOLD = Fraction(1, 2)


def _load_decisions(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _prediction_interval(prediction: dict[str, Any]) -> tuple[int, int]:
    end_frame = prediction["selected"]["end_frame"]
    if not isinstance(end_frame, dict):
        raise ValueError("Gradual prediction requires an exclusive end frame")
    start_us = int(prediction["anchor"]["relative_time_us"])
    end_us = int(end_frame["relative_time_us"])
    if end_us <= start_us:
        raise ValueError("Gradual prediction interval must be non-empty and left-closed")
    return start_us, end_us


def _reference_interval(reference: dict[str, Any], times_us: list[int]) -> tuple[int, int]:
    start_frame = int(reference["start_frame"])
    end_frame = int(reference["end_frame"])
    if start_frame < 0 or end_frame <= start_frame or end_frame >= len(times_us):
        raise ValueError("Gradual reference interval is outside its exact frame timing")
    start_us, end_us = times_us[start_frame], times_us[end_frame]
    if end_us <= start_us:
        raise ValueError("Gradual reference interval must have positive exact duration")
    return start_us, end_us


def _iou(prediction: dict[str, Any], reference: dict[str, Any], times_us: list[int]) -> Fraction:
    a0, a1 = _prediction_interval(prediction)
    b0, b1 = _reference_interval(reference, times_us)
    intersection = max(0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    return Fraction(intersection, union) if union else Fraction(0)


def _match_intervals(
    predictions: list[dict[str, Any]],
    references: list[dict[str, Any]],
    times_us: list[int],
) -> list[tuple[dict[str, Any], dict[str, Any], Fraction]]:
    candidates = [
        Candidate(index, ref_index, -overlap)
        for index, prediction in enumerate(predictions)
        for ref_index, reference in enumerate(references)
        if (overlap := _iou(prediction, reference, times_us)) >= IOU_THRESHOLD
    ]
    return [
        (predictions[match.left], references[match.right], -match.cost)
        for match in match_candidates(len(predictions), len(references), candidates)
    ]


def _frame_timing(frames: list[dict[str, Any]]) -> tuple[list[int], int]:
    if not frames:
        raise ValueError("Scoring requires at least one exact display frame")
    times_us = [int(frame["relative_time_us"]) for frame in frames]
    if any(right <= left for left, right in pairwise(times_us)):
        raise ValueError("Display-frame relative times must be strictly increasing")
    last = frames[-1]
    duration_us = max(0, int(last.get("duration_us") or 0))
    if duration_us:
        media_duration_us = times_us[-1] + duration_us
    else:
        duration_pts = int(last.get("duration_pts") or 0)
        if duration_pts <= 0:
            raise ValueError("The final display frame requires a positive exact duration")
        numerator = int(last.get("time_base_num") or 0)
        denominator = int(last.get("time_base_den") or 0)
        if numerator <= 0 or denominator <= 0:
            raise ValueError("The final display frame requires an exact rational time base")
        media_duration_us = times_us[-1] + round(duration_pts * numerator * 1_000_000 / denominator)
    if media_duration_us <= 0:
        raise ValueError("Media duration must be positive")
    return times_us, media_duration_us


def score_asset(
    asset_id: str,
    decisions: list[dict[str, Any]],
    refs: list[dict[str, Any]],
    frames: list[dict[str, Any]],
) -> dict[str, Any]:
    times_us, duration_us = _frame_timing(frames)
    primary = [row for row in decisions if row["continuation_of"] is None]
    hard_predictions = [row for row in primary if row["selected"]["kind"] == HARD]
    gradual_predictions = [row for row in primary if row["selected"]["kind"] in GRADUAL]
    hard_candidates = [row for row in decisions if row["selected"]["kind"] == HARD]
    gradual_candidates = [row for row in decisions if row["selected"]["kind"] in GRADUAL]
    hard_refs = [row for row in refs if row["kind"] == HARD]
    gradual_refs = [row for row in refs if row["kind"] in GRADUAL]
    flash_refs = [row for row in refs if row["kind"] == "FLASH"]
    hard_matches = match_cuts(
        [
            Cut(str(index), Fraction(int(row["anchor"]["relative_time_us"]), 1_000_000))
            for index, row in enumerate(hard_predictions)
        ],
        [
            Cut(
                str(index),
                Fraction(times_us[int(row["start_frame"])], 1_000_000),
            )
            for index, row in enumerate(hard_refs)
        ],
        TOLERANCE,
    )
    gradual_matches = _match_intervals(gradual_predictions, gradual_refs, times_us)
    hard_errors = [
        abs(
            Fraction(
                int(hard_predictions[int(predicted.key)]["anchor"]["relative_time_us"]), 1_000_000
            )
            - Fraction(
                times_us[int(hard_refs[int(reference.key)]["start_frame"])],
                1_000_000,
            )
        )
        * 1000
        for predicted, reference in hard_matches
    ]
    interval_errors = []
    for prediction, reference, overlap in gradual_matches:
        start_ms = (
            Fraction(int(prediction["anchor"]["relative_time_us"]), 1_000_000)
            - Fraction(times_us[int(reference["start_frame"])], 1_000_000)
        ) * 1000
        end_ms = (
            Fraction(int(prediction["selected"]["end_frame"]["relative_time_us"]), 1_000_000)
            - Fraction(times_us[int(reference["end_frame"])], 1_000_000)
        ) * 1000
        interval_errors.append(
            {
                "iou": float(overlap),
                "start_ms_error": float(start_ms),
                "end_ms_error": float(end_ms),
                "expected_kind": reference["kind"],
                "predicted_kind": prediction["selected"]["kind"],
            }
        )
    edit_predictions = hard_predictions + gradual_predictions
    edit_refs = hard_refs + gradual_refs
    edit_hits = len(hard_matches) + len(gradual_matches)
    edit_extras = len(edit_predictions) - edit_hits
    flash_hits = 0
    for reference in flash_refs:
        start = Fraction(times_us[int(reference["start_frame"])], 1_000_000)
        if any(
            row["selected"]["kind"] == "FLASH"
            and abs(Fraction(int(row["anchor"]["relative_time_us"]), 1_000_000) - start)
            <= TOLERANCE
            for row in primary
        ):
            flash_hits += 1
    candidate_hard_matches = match_cuts(
        [
            Cut(str(index), Fraction(int(row["anchor"]["relative_time_us"]), 1_000_000))
            for index, row in enumerate(hard_candidates)
        ],
        [
            Cut(str(index), Fraction(times_us[int(row["start_frame"])], 1_000_000))
            for index, row in enumerate(hard_refs)
        ],
        TOLERANCE,
    )
    candidate_gradual_matches = _match_intervals(
        gradual_candidates,
        gradual_refs,
        times_us,
    )
    candidate_hits = len(candidate_hard_matches) + len(candidate_gradual_matches)
    candidate_predictions = len(hard_candidates) + len(gradual_candidates)
    uncertain = sum(row["category"] == "UNCERTAIN" for row in primary)
    exact_kind_matches = sum(
        match["expected_kind"] == match["predicted_kind"] for match in interval_errors
    )
    return {
        "asset_id": asset_id,
        "reference_edits": edit_refs,
        "primary_decisions": len(primary),
        "hard_cut": {
            "tp": len(hard_matches),
            "fp": len(hard_predictions) - len(hard_matches),
            "fn": len(hard_refs) - len(hard_matches),
            "errors_ms": [float(value) for value in hard_errors],
        },
        "gradual": {
            "tp": len(gradual_matches),
            "fp": len(gradual_predictions) - len(gradual_matches),
            "fn": len(gradual_refs) - len(gradual_matches),
            "matches": interval_errors,
            "classification_accuracy": (
                exact_kind_matches / len(interval_errors) if interval_errors else None
            ),
        },
        "edit_candidates": {
            "tp": candidate_hits,
            "fp": candidate_predictions - candidate_hits,
            "fn": len(edit_refs) - candidate_hits,
            "coverage": candidate_hits / len(edit_refs) if edit_refs else None,
            "definition": "All HARD_CUT and gradual candidate decisions; one-to-one matches",
        },
        "final_metrics_definition": (
            "Primary HARD_CUT and gradual decisions after continuation merge"
        ),
        "flash": {
            "references": len(flash_refs),
            "matched": flash_hits,
        },
        "non_edit_false_alarms": edit_extras if not edit_refs else 0,
        "uncertain": uncertain,
        "uncertain_rate": uncertain / len(primary) if primary else None,
        "counts": dict(Counter(row["category"] for row in primary)),
        "duration_us": duration_us,
    }


def rates(tp: int, fp: int, fn: int) -> dict[str, float | int | None]:
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("split", choices=("train", "validation"))
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = load_split(args.dataset, args.split)
    results = []
    for row in rows:
        decisions = _load_decisions(args.run / "assets" / row.asset_id / "decisions.jsonl")
        with (args.dataset / "indexes" / f"{row.asset_id}.jsonl").open(encoding="utf-8") as stream:
            frames = [json.loads(line) for line in stream if line.strip()]
        results.append(
            score_asset(
                row.asset_id,
                decisions,
                (row.recipe or {})["refs"],
                frames,
            )
        )
    hard_totals = {
        key: sum(item["hard_cut"][key] for item in results) for key in ("tp", "fp", "fn")
    }
    gradual_totals = {
        key: sum(item["gradual"][key] for item in results) for key in ("tp", "fp", "fn")
    }
    candidate_totals = {
        key: sum(item["edit_candidates"][key] for item in results) for key in ("tp", "fp", "fn")
    }
    duration_seconds = sum(item["duration_us"] for item in results) / 1_000_000
    document = {
        "schema_version": "coframe.phase03124-scoring/v1",
        "algorithm_version": "coframe.coshot/v0.2.3",
        "split": args.split,
        "assets": results,
        "hard_cut": {
            **rates(**hard_totals),
            "errors_ms": [error for item in results for error in item["hard_cut"]["errors_ms"]],
        },
        "gradual": {
            **rates(**gradual_totals),
            "interval_matches": [match for item in results for match in item["gradual"]["matches"]],
        },
        "candidates": rates(**candidate_totals),
        "classification_coverage": (
            (hard_totals["tp"] + gradual_totals["tp"])
            / (hard_totals["tp"] + hard_totals["fn"] + gradual_totals["tp"] + gradual_totals["fn"])
            if any(
                (hard_totals["tp"], hard_totals["fn"], gradual_totals["tp"], gradual_totals["fn"])
            )
            else None
        ),
        "uncertain_rate": (
            sum(item["uncertain"] for item in results)
            / sum(item["primary_decisions"] for item in results)
            if sum(item["primary_decisions"] for item in results)
            else None
        ),
        "non_edit_false_alarms": sum(item["non_edit_false_alarms"] for item in results),
        "non_edit_false_alarms_per_minute": (
            sum(item["non_edit_false_alarms"] for item in results) * 60 / duration_seconds
            if duration_seconds
            else None
        ),
        "duration_seconds": duration_seconds,
        "duration_source": "EXACT_PTS_LAST_FRAME_PLUS_DURATION",
    }
    write_json(args.output, document)
    print(json.dumps({key: document[key] for key in ("hard_cut", "gradual", "candidates")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
