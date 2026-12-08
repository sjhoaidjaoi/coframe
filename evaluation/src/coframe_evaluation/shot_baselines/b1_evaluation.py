"""Score completed B1 runs against the isolated synthetic development reference."""

import argparse
import hashlib
import json
import random
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from statistics import mean, median
from typing import Any

from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.models import AnnotationRecord, FrameIndexSummary
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b1_grayscale_diff import ALGORITHM_VERSION, B1Parameters
from shot_baselines.contracts import Detection, FrameIdentity

from .b1_matching import Cut, match_cuts
from .b1_runner import RUN_ROOT, read_frozen_config, read_search
from .batch import SAFE_RUN_ID
from .inputs import (
    DATASET_VERSION,
    DEVELOPMENT_SPLITS,
    FROZEN_DIGESTS,
    Dataset,
    FrozenIndex,
    InputError,
)

REFERENCE_SHA256 = "c3c525a5998ee8a3c2fb040a1383d154e062c3635fb6b867515c66199a894e18"
PROTOCOL_VERSION = "shot-eval-v1.0.0"
TOLERANCES_MS = (50, 100, 250)
MAX_METADATA_BYTES = 128 * 1024
MAX_DETECTION_ROW_BYTES = 8192
NEGATIVE_KINDS = frozenset(
    {
        "CONTINUOUS",
        "EXPOSURE_NEGATIVE",
        "FLASH_NEGATIVE",
        "MOTION_NEGATIVE",
        "OCCLUSION_NEGATIVE",
    }
)


def read_development_reference(dataset: Dataset) -> dict[str, list[AnnotationRecord]]:
    """This scorer is the only runtime module that opens the development labels."""
    path = dataset.paths.annotations / "synthetic_development_reference.jsonl"
    if path.resolve() != path:
        raise ValueError("Synthetic development reference is redirected")
    with path.open("rb") as handle:
        payload = handle.read(256 * 1024 + 1)
    if hashlib.sha256(payload).hexdigest() != REFERENCE_SHA256:
        raise ValueError("Frozen synthetic development reference digest mismatch")
    approved = set(dataset.select(DEVELOPMENT_SPLITS, allow_public=False))
    references: dict[str, list[AnnotationRecord]] = defaultdict(list)
    ids = set()
    for line in payload.splitlines():
        row = AnnotationRecord.model_validate_json(line)
        if (
            row.asset_id not in approved
            or row.source_work_id != dataset.memberships[row.asset_id].source_work_id
            or row.annotation_status != "COMPLETE"
            or row.annotation_role != "SYNTHETIC_REFERENCE"
            or row.annotation_version != "shot-annotation/v1.1"
            or row.annotation_id in ids
        ):
            raise ValueError("Reference exceeds approved complete synthetic development coverage")
        ids.add(row.annotation_id)
        references[row.asset_id].append(row)
    if references.keys() != approved:
        raise ValueError("Synthetic development reference coverage is incomplete")
    return dict(references)


@dataclass(frozen=True, slots=True)
class Counts:
    tp: int
    fp: int
    fn: int

    def __add__(self, other: "Counts") -> "Counts":
        return Counts(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)

    def metrics(self) -> dict[str, int | float | str | None]:
        positives = self.tp + self.fn
        predictions = self.tp + self.fp
        return {
            **asdict(self),
            "reference_count": positives,
            "prediction_count": predictions,
            "precision": self.tp / predictions if positives and predictions else None,
            "recall": self.tp / positives if positives else None,
            "f1": 2 * self.tp / (2 * self.tp + self.fp + self.fn) if positives else None,
            "precision_recall_f1_status": (
                "NOT_APPLICABLE_NO_HARD_CUT_REFERENCE"
                if not positives
                else ("NO_PREDICTIONS_PRECISION_UNDEFINED" if not predictions else "AVAILABLE")
            ),
        }


@dataclass(frozen=True, slots=True)
class Window:
    kind: str
    begin: Fraction
    end: Fraction

    def covers(self, timestamp: Fraction) -> bool:
        return self.begin <= timestamp < self.end


def negative_window_metrics(windows: list[Window], false_positives: list[Cut]) -> dict[str, Any]:
    ordered = sorted((window.begin, window.end) for window in windows)
    union: list[tuple[Fraction, Fraction]] = []
    for begin, end in ordered:
        if union and begin <= union[-1][1]:
            union[-1] = (union[-1][0], max(union[-1][1], end))
        else:
            union.append((begin, end))
    duration = sum((end - begin for begin, end in union), Fraction(0))
    hits = sum(any(window.covers(cut.time) for window in windows) for cut in false_positives)
    affected = sum(any(window.covers(cut.time) for cut in false_positives) for window in windows)
    return {
        "windows": len(windows),
        "windows_with_false_positives": affected,
        "window_false_positive_rate": affected / len(windows) if windows else None,
        "coverage_seconds_exact": str(duration),
        "false_positives": hits,
        "false_positives_per_minute": float(60 * hits / duration) if duration else None,
    }


def percentile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * probability
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def _timing_errors(errors: list[Fraction]) -> dict[str, float | str | None]:
    milliseconds = [float(error * 1000) for error in errors]
    return {
        "mean_absolute_boundary_error_ms": mean(milliseconds) if milliseconds else None,
        "median_absolute_boundary_error_ms": median(milliseconds) if milliseconds else None,
        "p95_absolute_boundary_error_ms": percentile(milliseconds, 0.95),
        "boundary_error_status": "AVAILABLE" if milliseconds else "NOT_APPLICABLE_NO_MATCHES",
    }


def _read_index(dataset: Dataset, asset_id: str) -> tuple[FrozenIndex, list[FrameIdentity]]:
    summary = FrameIndexSummary.model_validate(dataset.indexes[asset_id])
    if (
        summary.source_sha256 != dataset.memberships[asset_id].sha256
        or summary.asset_id != asset_id
    ):
        raise ValueError("Unexpected frozen frame index identity")
    path = dataset.paths.frame_indexes / f"{asset_id}.jsonl"
    if path.resolve() != path:
        raise ValueError("Frozen frame index is redirected")
    index = FrozenIndex(path, summary)
    return index, list(index.records())


def _checked_cuts(
    annotations: list[AnnotationRecord], frames: list[FrameIdentity]
) -> tuple[list[Cut], list[Window], list[Window], dict[str, FrameIdentity]]:
    if not frames:
        raise ValueError("A frozen reference needs a complete frame index")
    first, last = frames[0], frames[-1]
    hard = []
    negative: list[Window] = []
    gradual: list[Window] = []
    identities = {}
    for row in annotations:
        if (row.time_base_num, row.time_base_den) != (first.time_base_num, first.time_base_den):
            raise ValueError("Reference time base differs from source")
        base = Fraction(row.time_base_num, row.time_base_den)
        if row.boundary_type == "HARD_CUT":
            ordinal = row.frame_index
            if ordinal is None or not 0 <= ordinal < len(frames):
                raise ValueError("Reference HARD_CUT frame index is invalid")
            frame = frames[ordinal]
            if frame.pts != row.boundary_pts or frame.source_time_us != row.presentation_time_us:
                raise ValueError("Reference HARD_CUT did not match the frozen frame")
            hard.append(Cut(row.annotation_id, frame.source_time))
            identities[row.annotation_id] = frame
            continue
        if row.start_pts is None or row.end_pts is None or row.boundary_type is None:
            raise ValueError("Frozen synthetic window lacks endpoints")
        begin, end = row.start_pts * base, row.end_pts * base
        if (
            first.source_time > begin
            or last.duration_pts is None
            or (end > last.source_time + last.duration_pts * base)
        ):
            raise ValueError("Frozen synthetic window exceeds confirmed source coverage")
        window = Window(row.boundary_type, begin, end)
        (negative if window.kind in NEGATIVE_KINDS else gradual).append(window)
    return hard, negative, gradual, identities


def _aggregate_negative(metrics: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(metrics)
    windows = sum(row["windows"] for row in rows)
    affected = sum(row["windows_with_false_positives"] for row in rows)
    fp = sum(row["false_positives"] for row in rows)
    duration = sum((Fraction(row["coverage_seconds_exact"]) for row in rows), Fraction(0))
    return {
        "windows": windows,
        "windows_with_false_positives": affected,
        "window_false_positive_rate": affected / windows if windows else None,
        "coverage_seconds_exact": str(duration),
        "false_positives": fp,
        "false_positives_per_minute": float(60 * fp / duration) if duration else None,
    }


def _bootstrap(groups: dict[str, Counts], seed: int) -> dict[str, Any]:
    ordered = [groups[key] for key in sorted(groups)]
    rng = random.Random(seed)  # noqa: S311 - reproducible statistical resampling
    scores: dict[str, list[float]] = {key: [] for key in ("precision", "recall", "f1")}
    for _ in range(1000):
        total = sum(rng.choices(ordered, k=len(ordered)), Counts(0, 0, 0))
        values = total.metrics()
        for key in scores:
            score = values[key]
            if isinstance(score, float):
                scores[key].append(score)
    return {
        "seed": seed,
        "iterations": 1000,
        "source_groups": len(groups),
        **{
            key: {
                "defined_replicates": len(values),
                "95_percent_interval": [percentile(values, 0.025), percentile(values, 0.975)]
                if values
                else None,
            }
            for key, values in scores.items()
        },
    }


def _bounded_metadata(path: Path) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(MAX_METADATA_BYTES + 1)
    if len(data) > MAX_METADATA_BYTES:
        raise ValueError("B1 run metadata exceeds its size limit")
    return data


def _load_run(
    run: Path, split: str, dataset: Dataset
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, list[Detection]]]:
    selected = dataset.select(frozenset({split}), allow_public=False)
    manifest: dict[str, Any] = json.loads(_bounded_metadata(run / "run-manifest.json"))
    if (
        manifest["dataset_version"] != DATASET_VERSION
        or manifest["frozen_sha256"] != FROZEN_DIGESTS
        or manifest["split_policy"] != [split]
        or manifest["selected_assets"] != selected
        or manifest["consumer"] != ALGORITHM_VERSION
        or manifest["detection_status"] != "COMPLETE"
        or manifest["settings"]["long_edge"] != 256
    ):
        raise ValueError("Evaluation requires a complete frozen development split at long_edge=256")
    profile = manifest["algorithm"]
    parameters = B1Parameters.from_mapping(profile["parameters"])
    if profile["version"] != ALGORITHM_VERSION or parameters.sha256 != profile["config_sha256"]:
        raise ValueError("B1 run configuration mismatch")
    repo = dataset.paths.repo_root
    if profile["profile"] == "train-grid" and split == "train":
        options, digest = read_search(repo)
    elif profile["profile"] == "frozen":
        frozen, digest = read_frozen_config(repo)
        options = [frozen]
    else:
        raise ValueError("Run profile is forbidden for this split")
    if parameters not in options or digest != profile["profile_sha256"]:
        raise ValueError("Run profile digest mismatch")
    detected = run / "detections.jsonl"
    asset_results = run / "asset-results.jsonl"
    if (
        sha256_file(detected) != manifest["detections_sha256"]
        or sha256_file(asset_results) != manifest["asset_results_sha256"]
    ):
        raise ValueError("Run result digest mismatch")
    results = [json.loads(line) for line in _bounded_metadata(asset_results).splitlines()]
    if [row["asset_id"] for row in results] != selected or any(
        row["status"] != "DECODE_SUCCESS" for row in results
    ):
        raise ValueError("Some assets have no successful detector run")
    predictions: dict[str, list[Detection]] = {key: [] for key in selected}
    frame_counts = {
        key: FrameIndexSummary.model_validate(dataset.indexes[key]).frame_count for key in selected
    }
    seen = set()
    with detected.open("rb") as handle:
        while line := handle.readline(MAX_DETECTION_ROW_BYTES + 1):
            if len(line) > MAX_DETECTION_ROW_BYTES:
                raise ValueError("B1 detection row exceeds its size limit")
            event = Detection.model_validate_json(line)
            asset_id = event.start.asset_id
            if (
                asset_id not in predictions
                or len(predictions[asset_id]) >= frame_counts[asset_id] - 1
                or event.kind != "HARD_CUT"
                or event.algorithm_version != ALGORITHM_VERSION
                or event.config_sha256 != parameters.sha256
                or event.detection_id in seen
                or event.evidence.get("threshold") != parameters.threshold
                or not parameters.threshold <= event.score <= 1
            ):
                raise ValueError("Unexpected B1 detection row")
            seen.add(event.detection_id)
            predictions[asset_id].append(event)
    return manifest, {row["asset_id"]: row for row in results}, predictions


def evaluate(dataset: Dataset, run: Path, split: str) -> dict[str, Any]:
    if split not in DEVELOPMENT_SPLITS:
        raise InputError("SPLIT_FORBIDDEN")
    manifest, results, predictions = _load_run(run, split, dataset)
    reference = read_development_reference(dataset)
    assets: dict[str, Any] = {}
    grouped_metrics: dict[int, dict[str, Counts]] = {
        tolerance: defaultdict(lambda: Counts(0, 0, 0)) for tolerance in TOLERANCES_MS
    }
    errors: dict[int, list[Fraction]] = {tolerance: [] for tolerance in TOLERANCES_MS}
    for key, events in predictions.items():
        index, frames = _read_index(dataset, key)
        result = results[key]
        if (
            result["detection_count"] != len(events)
            or result["processed_frames"] != len(frames)
            or result["frame_index_sha256"] != index.summary.index_sha256
            or result["input_sha256"] != index.summary.source_sha256
            or any(
                event.start.frame_index >= len(frames)
                or event.start != frames[event.start.frame_index]
                for event in events
            )
        ):
            raise ValueError("Prediction failed frozen frame index verification")
        cuts, negative, gradual, sources = _checked_cuts(reference[key], frames)
        detected = [Cut(event.detection_id, event.start.source_time) for event in events]
        group = dataset.memberships[key].source_group
        asset_metrics: dict[str, Any] = {
            "asset_id": key,
            "source_group": group,
            "split": split,
            "processed_frames": len(frames),
            "detection_count": len(detected),
            "reference_types": sorted(
                {row.boundary_type for row in reference[key] if row.boundary_type}
            ),
            "timing_seconds": result["elapsed_seconds"],
            "tolerances": {},
        }
        assets[key] = asset_metrics
        for tolerance in TOLERANCES_MS:
            pairs = match_cuts(detected, cuts, Fraction(tolerance, 1000))
            misses = {ref.key for ref in cuts} - {ref.key for _, ref in pairs}
            unmatched = {cut.key for cut in detected} - {cut.key for cut, _ in pairs}
            counts = Counts(len(pairs), len(unmatched), len(misses))
            residuals = [abs(p.time - r.time) for p, r in pairs]
            grouped_metrics[tolerance][group] += counts
            errors[tolerance].extend(residuals)
            by_tolerance = {
                **counts.metrics(),
                **_timing_errors(residuals),
                "matches": [
                    {
                        "prediction_id": p.key,
                        "reference_id": r.key,
                        "absolute_error_seconds_exact": str(abs(p.time - r.time)),
                    }
                    for p, r in pairs
                ],
                "false_positive_ids": sorted(unmatched),
                "false_negative_ids": sorted(misses),
            }
            asset_metrics["tolerances"][str(tolerance)] = by_tolerance
            if tolerance != 100:
                continue
            false_vertices = [cut for cut in detected if cut.key in unmatched]
            asset_metrics["difficult_negative"] = {
                "all": negative_window_metrics(negative, false_vertices),
                **{
                    kind: negative_window_metrics(
                        [window for window in negative if window.kind == kind], false_vertices
                    )
                    for kind in sorted(NEGATIVE_KINDS)
                },
            }
            asset_metrics["false_positives_at_100_ms"] = [
                {
                    "prediction": event.model_dump(mode="json"),
                    "overlapping_reference_windows": [
                        window.kind
                        for window in (*negative, *gradual)
                        if window.covers(event.start.source_time)
                    ],
                }
                for event in events
                if event.detection_id in unmatched
            ]
            asset_metrics["false_negatives_at_100_ms"] = [
                {"reference_id": key, "frame": sources[key].model_dump(mode="json")}
                for key in sorted(misses)
            ]
    aggregates = {}
    for tolerance, groups in grouped_metrics.items():
        categories = {group: counts.metrics() for group, counts in sorted(groups.items())}
        macro = {}
        for name in ("precision", "recall", "f1"):
            values = [
                value for item in categories.values() if isinstance(value := item[name], float)
            ]
            macro[name] = mean(values) if values else None
            macro[f"{name}_defined_groups"] = len(values)
        total = sum(groups.values(), Counts(0, 0, 0))
        aggregates[str(tolerance)] = {
            **total.metrics(),
            **_timing_errors(errors[tolerance]),
            "source_groups": categories,
            "macro_source_group": macro,
            "bootstrap": _bootstrap(groups, dataset.seed),
        }
    return {
        "schema_version": "coframe.b1-hard-cut-evaluation/v1",
        "dataset_version": DATASET_VERSION,
        "split": split,
        "frozen_sha256": FROZEN_DIGESTS,
        "reference_sha256": REFERENCE_SHA256,
        "protocol_version": PROTOCOL_VERSION,
        "run": manifest,
        "main_tolerance_ms": 100,
        "assets": list(assets.values()),
        "hard_cut": aggregates,
        "difficult_negative_at_100_ms": {
            kind: _aggregate_negative(row["difficult_negative"][kind] for row in assets.values())
            for kind in ("all", *sorted(NEGATIVE_KINDS))
        },
        "gradual_metrics": "NOT_APPLICABLE_B1_HARD_CUT_ONLY",
        "real_footage_metrics": "NOT_RUN",
        "blind_test_scoring": "NOT_RUN",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--split", choices=sorted(DEVELOPMENT_SPLITS), required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    try:
        if SAFE_RUN_ID.fullmatch(args.run_id) is None:
            raise InputError("RUN_ID_INVALID")
        repo = args.repo.resolve()
        run = repo / RUN_ROOT / args.run_id
        if run.resolve() != run:
            raise InputError("RUN_ROOT_REDIRECTED")
        dataset = Dataset(DatasetPaths.from_repo(repo))
        outcome = evaluate(dataset, run, args.split)
        write_json(run / "evaluation.json", outcome, overwrite=False)
    except (InputError, KeyError, OSError, ValueError) as exc:
        print(f"B1_EVALUATION_ERROR ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 2
    print((run / "evaluation.json").relative_to(repo).as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
