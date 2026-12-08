"""Search B4 on train, freeze it, and evaluate the original validation once."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from coframe_evaluation.shot_baselines.b1_evaluation import _read_index
from coframe_evaluation.shot_baselines.b4_evaluation import (
    detections_by_asset,
    original_references,
    read_detections,
    score_predictions,
    search_original_train,
)
from coframe_evaluation.shot_baselines.inputs import Dataset
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b4_evidence_fusion import B4Parameters, fuse_asset

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".tools/phase-03-1-1-5-acceptance"
SEARCH = ROOT / "evaluation/configs/b4_evidence_fusion_search.yaml"
CONFIG = ROOT / "evaluation/configs/b4_evidence_fusion.yaml"
EXPERIMENTS = {
    "b1": (
        Path(".tools/phase-03-1-1-2-acceptance/train-experiment.json"),
        Path(".tools/phase-03-1-1-2-acceptance/validation-experiment.json"),
    ),
    "b2": (
        Path(".tools/phase-03-1-1-3-acceptance/train-experiment.json"),
        Path(".tools/phase-03-1-1-3-acceptance/validation-experiment.json"),
    ),
    "b3": (
        Path(".tools/phase-03-1-1-4-acceptance/train-experiment.json"),
        Path(".tools/phase-03-1-1-4-acceptance/validation-experiment.json"),
    ),
}


def _search_parameters() -> list[B4Parameters]:
    data = json.loads(SEARCH.read_text(encoding="utf-8"))
    if (
        data["schema_version"] != "coframe.b4-search/v1"
        or data["selection_split"] != "train"
        or data["input_algorithms"] != ["b1", "b2", "b3"]
    ):
        raise ValueError("Invalid B4 search protocol")
    return [
        B4Parameters(vote, tolerance, strategy, doublet)
        for vote in data["vote_thresholds"]
        for tolerance in data["alignment_tolerances_us"]
        for strategy in data["representative_strategies"]
        for doublet in data["doublet_suppression_max_frames"]
    ]


def _detector_paths(split: str, asset_ids: list[str]) -> dict[str, dict[str, list[Any]]]:
    index = 0 if split == "train" else 1
    result = {}
    for detector, paths in EXPERIMENTS.items():
        experiment_path = ROOT / paths[index]
        experiment = read_json(experiment_path)
        run_id = experiment["run"]["run_id"]
        detections = read_detections(
            experiment_path.parent / "review-materials" / "runs" / run_id / "detections.jsonl"
        )
        result[detector] = detections_by_asset(detections, asset_ids)
    return result


def _fuse_split(
    dataset: Dataset, split: str, parameters: B4Parameters
) -> tuple[dict[str, list[Any]], dict[str, dict[str, list[Any]]]]:
    asset_ids = dataset.select(frozenset({split}), allow_public=False)
    inputs = _detector_paths(split, asset_ids)
    predictions = {}
    for asset_id in asset_ids:
        candidates = [
            event for detector in ("b1", "b2", "b3") for event in inputs[detector][asset_id]
        ]
        predictions[asset_id] = fuse_asset(candidates, parameters.as_parameters())
    return predictions, inputs


def _scored(dataset: Dataset, split: str, predictions: dict[str, list[Any]]) -> dict[str, Any]:
    references = original_references(dataset, split)
    frames = {asset_id: list(_read_index(dataset, asset_id)[1]) for asset_id in predictions}
    groups = {asset_id: dataset.memberships[asset_id].source_group for asset_id in predictions}
    return score_predictions(
        dataset_id="phase-03-1-0-20261203",
        partition=split,
        predictions=predictions,
        references=references,
        frames=frames,
        source_groups=groups,
        timing_by_asset={},
        seed=dataset.seed,
    )


def _baseline_summary(detector: str, split: str) -> dict[str, Any]:
    experiments = EXPERIMENTS[detector]
    result = read_json(ROOT / experiments[0 if split == "train" else 1])
    return {
        "experiment_path": (experiments[0 if split == "train" else 1].as_posix()),
        "experiment_sha256": sha256_file(ROOT / experiments[0 if split == "train" else 1]),
        "hard_cut": result["hard_cut"],
        "difficult_negative_at_100_ms": result["difficult_negative_at_100_ms"],
        "assets": result["assets"],
    }


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    dataset = Dataset(DatasetPaths.from_repo(ROOT))
    search = _search_parameters()
    train_assets = dataset.select(frozenset({"train"}), allow_public=False)
    train_inputs = _detector_paths("train", train_assets)
    rows = search_original_train(dataset, train_inputs, search)
    winner = min(
        rows,
        key=lambda row: (
            -row["hard_cut"]["100"]["f1"],
            row["difficult_negative_at_100_ms"]["all"]["false_positives_per_minute"],
            row["parameters"]["vote_threshold"],
            row["parameters"]["alignment_tolerance_us"],
            row["candidate_id"],
        ),
    )
    parameters = B4Parameters.from_mapping(winner["parameters"])
    frozen = {
        "schema_version": "coframe.b4-config/v1",
        "algorithm_version": "b4-multi-baseline-fusion/v1",
        "selected_on": "train",
        "search_sha256": sha256_file(SEARCH),
        "candidate_id": winner["candidate_id"],
        "parameters": parameters.as_parameters(),
        "config_sha256": parameters.sha256,
    }
    if CONFIG.exists():
        if read_json(CONFIG) != frozen:
            raise ValueError("Existing frozen B4 configuration differs from train winner")
    else:
        write_json(CONFIG, frozen, overwrite=False)
    write_json(
        EVIDENCE / "parameter-search.json",
        {
            "schema_version": "coframe.b4-parameter-search/v1",
            "search_sha256": sha256_file(SEARCH),
            "selection_split": "train",
            "selected_candidate": winner["candidate_id"],
            "config_sha256": parameters.sha256,
            "rows": rows,
        },
    )
    train_predictions, _ = _fuse_split(dataset, "train", parameters)
    train = _scored(dataset, "train", train_predictions)
    validation_predictions, _ = _fuse_split(dataset, "validation", parameters)
    validation = _scored(dataset, "validation", validation_predictions)
    train_document = {
        **train,
        "algorithm_parameters": parameters.as_parameters(),
        "frozen_config_sha256": sha256_file(CONFIG),
        "inputs": {
            detector: {asset_id: len(events) for asset_id, events in rows.items()}
            for detector, rows in train_inputs.items()
        },
    }
    validation_document = {
        **validation,
        "algorithm_parameters": parameters.as_parameters(),
        "frozen_config_sha256": sha256_file(CONFIG),
    }
    write_json(EVIDENCE / "train-experiment.json", train_document)
    write_json(EVIDENCE / "validation-experiment.json", validation_document)
    write_jsonl(
        EVIDENCE / "b4-train-detections.jsonl",
        [
            event.model_dump(mode="json")
            for asset_id in sorted(train_predictions)
            for event in train_predictions[asset_id]
        ],
    )
    write_jsonl(
        EVIDENCE / "b4-validation-detections.jsonl",
        [
            event.model_dump(mode="json")
            for asset_id in sorted(validation_predictions)
            for event in validation_predictions[asset_id]
        ],
    )
    write_jsonl(
        EVIDENCE / "per-asset-results.jsonl",
        [
            *[
                {"partition": "original_train", "method": "b4", **row}
                for row in train_document["assets"]
            ],
            *[
                {"partition": "original_validation", "method": "b4", **row}
                for row in validation_document["assets"]
            ],
        ],
    )
    comparison = {}
    for split, result in (("train", train_document), ("validation", validation_document)):
        comparison[split] = {
            "b1": _baseline_summary("b1", split),
            "b2": _baseline_summary("b2", split),
            "b3": _baseline_summary("b3", split),
            "b4": {
                "hard_cut": result["hard_cut"],
                "difficult_negative_at_100_ms": result["difficult_negative_at_100_ms"],
                "assets": result["assets"],
            },
        }
    write_json(EVIDENCE / "b1-b2-b3-b4-comparison.json", comparison)
    write_json(
        EVIDENCE / "algorithm-config.yaml",
        frozen,
    )
    print(
        json.dumps(
            {
                "selected": winner["candidate_id"],
                "train_f1": winner["hard_cut"]["100"]["f1"],
                "train_fppm": winner["difficult_negative_at_100_ms"]["all"][
                    "false_positives_per_minute"
                ],
                "validation_positives": validation["hard_cut"]["100"]["reference_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, KeyError, ValueError) as exc:
        print(f"B4_EXPERIMENT_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
