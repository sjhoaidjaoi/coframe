"""Score the two supplemental partitions against the versioned R1 reference."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from shutil import copyfile
from typing import Any

from build_phase03115_r1_reference import COVERAGE_NAME, EVIDENCE, REFERENCE_NAME, ROOT

from coframe_evaluation.shot_baselines.b4_evaluation import score_covered_predictions
from coframe_evaluation.shot_baselines.b4_predictions import (
    BASELINES,
    detections_by_asset,
    fuse_predictions,
    read_detections,
)
from coframe_evaluation.shot_baselines.supplemental import SupplementalDataset
from coframe_evaluation.shot_baselines.supplemental_scoring import SupplementalScoringDataset
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b4_evidence_fusion import B4Parameters

HISTORICAL = ROOT / ".tools/phase-03-1-1-5-acceptance"
B4_CONFIG = ROOT / "evaluation/configs/b4_evidence_fusion.yaml"
RUNS = {
    "supplemental_validation": ("real", "p03115-real-c"),
    "synthetic_validation": ("synthetic", "p03115-synth-b"),
}


def _score_partition(
    dataset: SupplementalScoringDataset, partition: str, output: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    key, original_run = RUNS[partition]
    archived = HISTORICAL / "review-materials/runs" / key
    evidence = output / "predictions" / partition
    evidence.mkdir(parents=True, exist_ok=True)
    refs, frames = dataset.partition(partition)
    asset_ids = sorted(frames)
    historical_hashes = {
        row["relative_path"]: row["sha256"]
        for row in read_json(HISTORICAL / "end-worktree.json")["files"]
    }
    archive_hashes = {
        name: digest
        for line in (HISTORICAL / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
        if line
        for digest, name in [line.split("  ", 1)]
    }
    predictions = {}
    metadata = {}
    for method in BASELINES:
        summary = read_json(archived / f"{method}-run.json")
        if (
            summary["dataset_manifest_sha256"] != dataset.media.manifest_sha256
            or summary["selected_assets"] != asset_ids
            or summary["partition"] != partition
        ):
            raise ValueError(f"Frozen {method} run metadata mismatch for {partition}")
        for suffix in ("detections.jsonl", "asset-results.jsonl", "run.json"):
            filename = f"{method}-{suffix}"
            file = archived / filename
            provenance = f".tools/phase-03-1-1-5-runs/{original_run}/{filename}"
            expected = (
                archive_hashes[f"runs/{key}/{filename}"]
                if suffix == "run.json"
                else historical_hashes[provenance]
            )
            if sha256_file(file) != expected:
                raise ValueError(f"Archived prediction input does not match original: {filename}")
            copyfile(file, evidence / filename)
        raw = evidence / f"{method}-detections.jsonl"
        rows = read_jsonl(evidence / f"{method}-asset-results.jsonl")
        predictions[method] = detections_by_asset(read_detections(raw), asset_ids)
        if (
            sha256_file(raw) != summary["detections_sha256"]
            or sum(map(len, predictions[method].values())) != summary["detection_count"]
            or [row["asset_id"] for row in rows] != asset_ids
            or any(
                row["status"] != "DECODE_SUCCESS"
                or row["processed_frames"] != len(frames[row["asset_id"]])
                or row["detection_count"] != len(predictions[method][row["asset_id"]])
                for row in rows
            )
        ):
            raise ValueError(f"Frozen {method} prediction count, frames or asset status mismatch")
        metadata[method] = {
            "detections_sha256": sha256_file(raw),
            "original_path": f".tools/phase-03-1-1-5-runs/{original_run}/{raw.name}",
            "copied_from": (archived / raw.name).relative_to(ROOT).as_posix(),
            "archived_prediction_sha256_verified": True,
        }
    config = read_json(B4_CONFIG)
    parameters = B4Parameters.from_mapping(config["parameters"])
    if (
        config != read_json(HISTORICAL / "algorithm-config.yaml")
        or config["config_sha256"] != parameters.sha256
        or parameters.vote_threshold != 3
        or parameters.alignment_tolerance_us != 0
    ):
        raise ValueError("FROZEN_B4_CONFIGURATION_MISMATCH")
    predictions["b4"] = fuse_predictions(predictions, asset_ids, parameters)
    for asset_id in asset_ids:
        exact = set.intersection(
            *[
                {event.start.frame_index for event in predictions[method][asset_id]}
                for method in BASELINES
            ]
        )
        if exact != {event.start.frame_index for event in predictions["b4"][asset_id]}:
            raise ValueError(
                f"B4 differs from independent exact three-way frame intersection: {asset_id}"
            )
    b4_path = output / f"{partition}-b4-detections.jsonl"
    write_jsonl(
        b4_path,
        (
            event.model_dump(mode="json")
            for asset_id in asset_ids
            for event in predictions["b4"][asset_id]
        ),
    )
    historical_b4 = read_detections(HISTORICAL / b4_path.name)
    old_ids = {row.detection_id for row in historical_b4}
    all_b4 = [event for asset_id in asset_ids for event in predictions["b4"][asset_id]]
    if [row for row in all_b4 if row.detection_id in old_ids] != historical_b4:
        raise ValueError("R1 B4 output differs on previously included detections")
    metadata["b4"] = {
        "frozen_config": config,
        "frozen_config_file_sha256": sha256_file(B4_CONFIG),
        "detections_sha256": sha256_file(b4_path),
        "independent_exact_frame_intersection": "PASS",
        "historical_detection_rows_identical": len(historical_b4),
        "previously_omitted_candidates": len(all_b4) - len(historical_b4),
    }
    methods = {}
    audit = []
    for method, candidates in predictions.items():
        metrics = score_covered_predictions(candidates, refs, frames)
        if partition == "synthetic_validation":
            metrics["challenging_assets_at_100_ms"] = {
                row["asset_id"]: {
                    "fully_annotated_false_positives": row["tolerances"]["100"][
                        "fully_annotated_intervals"
                    ]["fp"],
                    "verified_negative_window_false_positives": (
                        row["verified_negative_windows"]["all"]["false_positives"]
                    ),
                    "ignored_source_discontinuity_predictions": sum(
                        reason == "UNCERTAIN_INTERVAL"
                        for reason in row["tolerances"]["100"]["ignored_predictions"].values()
                    ),
                }
                for row in metrics["assets"]
                if row["asset_id"].endswith("-negative")
            }
        methods[method] = {**metadata[method], "metrics": metrics}
        for row in metrics["assets"]:
            audit.append({"partition": partition, "method": method, **row})
    return (
        {
            "schema_version": "coframe.phase03115-validation-results-r1/v1",
            "partition": partition,
            "dataset_version": dataset.media.dataset_version,
            "reference_version": dataset.manifest["reference_version"],
            "coverage": {
                "assets_acquired": len(asset_ids),
                "assets_with_predictions_evaluated_for_disposition": len(asset_ids),
                "assets_participating_in_metrics": sum(
                    bool(item.cuts or item.negative or item.complete) for item in refs.values()
                ),
                "fully_annotated_intervals": sum(len(item.complete) for item in refs.values()),
                "known_positive_boundaries": sum(len(item.cuts) for item in refs.values()),
                "verified_negative_windows": sum(len(item.negative) for item in refs.values()),
                "uncertain_intervals": sum(len(item.uncertain) for item in refs.values()),
                "frozen_reference_sha256": dataset.manifest["frozen_reference_sha256"],
                "corrected_reference_sha256": dataset.manifest["corrected_reference_sha256"],
                "normalization_policy": "BT601_LIMITED_FALLBACK_ASSUMED on affected WebM/AV1",
            },
            "methods": methods,
        },
        audit,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EVIDENCE)
    parser.add_argument("--reference", type=Path, default=EVIDENCE / REFERENCE_NAME)
    parser.add_argument("--coverage", type=Path, default=EVIDENCE / COVERAGE_NAME)
    args = parser.parse_args()
    dataset = SupplementalScoringDataset(SupplementalDataset(ROOT), args.reference, args.coverage)
    audit = []
    documents = {}
    for partition in RUNS:
        document, rows = _score_partition(dataset, partition, args.output)
        filename = f"corrected-{partition.replace('_', '-')}-results.json"
        write_json(args.output / filename, document)
        audit.extend(rows)
        documents[partition] = document
    write_jsonl(args.output / "per-asset-scoring.jsonl", audit)
    historical_false_positives = {
        (partition, method, asset["asset_id"], int(tolerance), prediction_id)
        for partition in RUNS
        for method, result in read_json(HISTORICAL / f"{partition.replace('_', '-')}-results.json")[
            "methods"
        ].items()
        for asset in result["metrics"]["assets"]
        for tolerance, scoring in asset["tolerances"].items()
        for prediction_id in scoring["false_positive_ids"]
    }
    ignored = []
    matches = []
    for row in audit:
        partition = row["partition"]
        method = row["method"]
        asset_id = row["asset_id"]
        path = (
            args.output / f"{partition}-b4-detections.jsonl"
            if method == "b4"
            else args.output / "predictions" / partition / f"{method}-detections.jsonl"
        )
        for tolerance, scoring in row["tolerances"].items():
            scope = {
                "partition": partition,
                "method": method,
                "asset_id": asset_id,
                "tolerance_ms": int(tolerance),
            }
            ignored.extend(
                {
                    **scope,
                    "prediction_id": prediction_id,
                    "reason": reason,
                    "predictions_path": path.relative_to(args.output).as_posix(),
                    "historically_counted_as_false_positive": (
                        partition,
                        method,
                        asset_id,
                        int(tolerance),
                        prediction_id,
                    )
                    in historical_false_positives,
                }
                for prediction_id, reason in scoring["ignored_predictions"].items()
            )
            for kind in ("known_positive_recall", "fully_annotated_intervals"):
                matches.extend(
                    {**scope, "scope": kind, **match} for match in scoring[kind]["matches"]
                )
    write_jsonl(args.output / "ignored-predictions.jsonl", ignored)
    write_jsonl(args.output / "matches.jsonl", matches)
    print(
        json.dumps(
            {
                name: {
                    "coverage": document["coverage"],
                    "methods_at_100_ms": {
                        key: value["metrics"]["tolerances"]["100"]
                        for key, value in document["methods"].items()
                    },
                }
                for name, document in documents.items()
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, KeyError, ValueError) as exc:
        print(f"VALIDATION_SCORING_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
