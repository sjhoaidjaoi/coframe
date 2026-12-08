"""Score PySceneDetect ContentDetector predictions with the frozen shot protocol."""

import argparse
import json
import sys
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import mean
from typing import Any

from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b3_pyscenedetect import (
    ADAPTER_VERSION,
    ALGORITHM_VERSION,
    DETECTOR_CLASS,
    DETECTOR_VERSION,
)
from shot_baselines.contracts import Detection

from .b1_evaluation import (
    MAX_DETECTION_ROW_BYTES,
    NEGATIVE_KINDS,
    PROTOCOL_VERSION,
    REFERENCE_SHA256,
    TOLERANCES_MS,
    Counts,
    _aggregate_negative,
    _bootstrap,
    _bounded_metadata,
    _checked_cuts,
    _read_index,
    _timing_errors,
    negative_window_metrics,
    read_development_reference,
)
from .b1_matching import Cut, match_cuts
from .b3_runner import RUN_ROOT, resolve_profile
from .batch import SAFE_RUN_ID
from .inputs import DATASET_VERSION, DEVELOPMENT_SPLITS, FROZEN_DIGESTS, Dataset, InputError


def _read_run(
    dataset: Dataset, root: Path, split: str
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, list[Detection]]]:
    selected = dataset.select(frozenset({split}), allow_public=False)
    manifest = json.loads(_bounded_metadata(root / "run-manifest.json"))
    if (
        manifest["dataset_version"] != DATASET_VERSION
        or manifest["frozen_sha256"] != FROZEN_DIGESTS
        or manifest["split_policy"] != [split]
        or manifest["selected_assets"] != selected
        or manifest["consumer"] != ALGORITHM_VERSION
        or manifest["detection_status"] != "COMPLETE"
        or manifest["settings"]["long_edge"] != 256
    ):
        raise ValueError(
            "Scoring requires a complete B3 run on the requested split at long_edge=256"
        )
    profile = manifest["algorithm"]
    if profile["profile"] not in {"frozen", "train-grid"}:
        raise ValueError("Unregistered B3 result profile")
    candidate = profile["candidate_id"] if profile["profile"] == "train-grid" else None
    identifier, config, digest = resolve_profile(dataset.paths.repo_root, split, candidate)
    if (
        profile["version"] != ALGORITHM_VERSION
        or profile["candidate_id"] != identifier
        or profile["detector_class"] != DETECTOR_CLASS
        or profile["detector_version"] != DETECTOR_VERSION
        or profile["adapter_version"] != ADAPTER_VERSION
        or profile["parameters"] != config.as_parameters()
        or profile["config_sha256"] != config.sha256
        or profile["profile_sha256"] != digest
    ):
        raise ValueError("B3 run configuration mismatch")
    asset_path = root / "asset-results.jsonl"
    detected_path = root / "detections.jsonl"
    if (
        sha256_file(asset_path) != manifest["asset_results_sha256"]
        or sha256_file(detected_path) != manifest["detections_sha256"]
    ):
        raise ValueError("B3 run result digest mismatch")
    assets = [json.loads(row) for row in _bounded_metadata(asset_path).splitlines()]
    if [row["asset_id"] for row in assets] != selected or any(
        row["status"] != "DECODE_SUCCESS" for row in assets
    ):
        raise ValueError("Some synthetic assets have no complete B3 results")
    detections: dict[str, list[Detection]] = {key: [] for key in selected}
    limit = {key: dataset.indexes[key]["frame_count"] - 1 for key in selected}
    seen = set()
    with detected_path.open("rb") as stream:
        while raw := stream.readline(MAX_DETECTION_ROW_BYTES + 1):
            if len(raw) > MAX_DETECTION_ROW_BYTES:
                raise ValueError("B3 detection row exceeds its size limit")
            event = Detection.model_validate_json(raw)
            key = event.start.asset_id
            if (
                key not in detections
                or len(detections[key]) >= limit[key]
                or event.kind != "HARD_CUT"
                or event.algorithm_version != ALGORITHM_VERSION
                or event.config_sha256 != config.sha256
                or event.detection_id in seen
                or event.evidence.get("detector_version") != DETECTOR_VERSION
                or event.evidence.get("detector_class") != DETECTOR_CLASS
                or event.evidence.get("adapter_version") != ADAPTER_VERSION
                or event.evidence.get("threshold") != config.threshold
                or not config.threshold <= event.score <= 255.0
                or (
                    detections[key]
                    and event.start.frame_index <= detections[key][-1].start.frame_index
                )
            ):
                raise ValueError("Unexpected B3 detection row")
            seen.add(event.detection_id)
            detections[key].append(event)
    return manifest, assets, detections


def evaluate(dataset: Dataset, root: Path, split: str) -> dict[str, Any]:
    if split not in DEVELOPMENT_SPLITS:
        raise InputError("SPLIT_FORBIDDEN")
    manifest, run_rows, detections = _read_run(dataset, root, split)
    references = read_development_reference(dataset)
    per_asset = []
    groups: dict[int, dict[str, Counts]] = {
        tolerance: defaultdict(lambda: Counts(0, 0, 0)) for tolerance in TOLERANCES_MS
    }
    errors: dict[int, list[Fraction]] = {tolerance: [] for tolerance in TOLERANCES_MS}
    for row in run_rows:
        key = row["asset_id"]
        events = detections[key]
        index, frames = _read_index(dataset, key)
        if (
            row["processed_frames"] != len(frames)
            or row["detection_count"] != len(events)
            or row["input_sha256"] != index.summary.source_sha256
            or row["frame_index_sha256"] != index.summary.index_sha256
            or any(
                event.start.frame_index >= len(frames)
                or event.start != frames[event.start.frame_index]
                or not event.start.frame_index
                <= int(event.evidence["cut_returned_during_frame_index"])
                < len(frames)
                for event in events
            )
        ):
            raise ValueError("B3 predictions failed frozen frame and PTS verification")
        cuts, negative, gradual, identities = _checked_cuts(references[key], frames)
        predicted = [Cut(event.detection_id, event.start.source_time) for event in events]
        group = dataset.memberships[key].source_group
        summary: dict[str, Any] = {
            "asset_id": key,
            "split": split,
            "source_group": group,
            "processed_frames": len(frames),
            "detection_count": len(events),
            "reference_types": sorted(
                {
                    reference.boundary_type
                    for reference in references[key]
                    if reference.boundary_type
                }
            ),
            "timing_seconds": row["elapsed_seconds"],
            "detections": [
                {
                    "frame_index": event.start.frame_index,
                    "pts": event.start.pts,
                    "time_base_num": event.start.time_base_num,
                    "time_base_den": event.start.time_base_den,
                    "source_time_us": event.start.source_time_us,
                    "score": event.score,
                    "cut_returned_during_frame_index": event.evidence[
                        "cut_returned_during_frame_index"
                    ],
                }
                for event in events
            ],
            "tolerances": {},
        }
        per_asset.append(summary)
        for tolerance in TOLERANCES_MS:
            matches = match_cuts(predicted, cuts, Fraction(tolerance, 1000))
            false_positive_ids = {item.key for item in predicted} - {
                predicted_cut.key for predicted_cut, _ in matches
            }
            false_negative_ids = {item.key for item in cuts} - {
                reference_cut.key for _, reference_cut in matches
            }
            counts = Counts(len(matches), len(false_positive_ids), len(false_negative_ids))
            residuals = [
                abs(predicted_cut.time - reference_cut.time)
                for predicted_cut, reference_cut in matches
            ]
            groups[tolerance][group] += counts
            errors[tolerance].extend(residuals)
            summary["tolerances"][str(tolerance)] = {
                **counts.metrics(),
                **_timing_errors(residuals),
                "matches": [
                    {
                        "prediction_id": predicted_cut.key,
                        "reference_id": reference_cut.key,
                        "absolute_error_seconds_exact": str(
                            abs(predicted_cut.time - reference_cut.time)
                        ),
                    }
                    for predicted_cut, reference_cut in matches
                ],
                "false_positive_ids": sorted(false_positive_ids),
                "false_negative_ids": sorted(false_negative_ids),
            }
            if tolerance != 100:
                continue
            unmatched = [cut for cut in predicted if cut.key in false_positive_ids]
            summary["difficult_negative"] = {
                "all": negative_window_metrics(negative, unmatched),
                **{
                    kind: negative_window_metrics(
                        [window for window in negative if window.kind == kind], unmatched
                    )
                    for kind in sorted(NEGATIVE_KINDS)
                },
            }
            summary["false_positives_at_100_ms"] = [
                {
                    "prediction": event.model_dump(mode="json"),
                    "overlapping_reference_windows": [
                        window.kind
                        for window in (*negative, *gradual)
                        if window.covers(event.start.source_time)
                    ],
                }
                for event in events
                if event.detection_id in false_positive_ids
            ]
            summary["false_negatives_at_100_ms"] = [
                {
                    "reference_id": reference_id,
                    "frame": identities[reference_id].model_dump(mode="json"),
                }
                for reference_id in sorted(false_negative_ids)
            ]
    by_tolerance = {}
    for tolerance, counts_by_group in groups.items():
        group_metrics = {key: count.metrics() for key, count in sorted(counts_by_group.items())}
        macro: dict[str, float | int | None] = {}
        for metric in ("precision", "recall", "f1"):
            values = [
                value for row in group_metrics.values() if isinstance(value := row[metric], float)
            ]
            macro[metric] = mean(values) if values else None
            macro[f"{metric}_defined_groups"] = len(values)
        by_tolerance[str(tolerance)] = {
            **sum(counts_by_group.values(), Counts(0, 0, 0)).metrics(),
            **_timing_errors(errors[tolerance]),
            "source_groups": group_metrics,
            "macro_source_group": macro,
            "bootstrap": _bootstrap(counts_by_group, dataset.seed),
        }
    return {
        "schema_version": "coframe.b3-hard-cut-evaluation/v1",
        "dataset_version": DATASET_VERSION,
        "split": split,
        "frozen_sha256": FROZEN_DIGESTS,
        "reference_sha256": REFERENCE_SHA256,
        "protocol_version": PROTOCOL_VERSION,
        "run": manifest,
        "main_tolerance_ms": 100,
        "assets": per_asset,
        "hard_cut": by_tolerance,
        "difficult_negative_at_100_ms": {
            kind: _aggregate_negative(row["difficult_negative"][kind] for row in per_asset)
            for kind in ("all", *sorted(NEGATIVE_KINDS))
        },
        "gradual_metrics": "NOT_APPLICABLE_B3_HARD_CUT_ONLY",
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
            raise InputError("B3_RUN_PATH_UNAVAILABLE")
        result = evaluate(Dataset(DatasetPaths.from_repo(repo)), run, args.split)
        write_json(run / "evaluation.json", result, overwrite=False)
    except InputError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except (KeyError, OSError, ValueError) as exc:
        print(f"B3_EVALUATION_ERROR ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 2
    print((run / "evaluation.json").relative_to(repo).as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
