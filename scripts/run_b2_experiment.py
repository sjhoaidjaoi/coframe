"""Run the B2 train grid, freeze the HSV winner and verify validation and repeatability."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from coframe_evaluation.shot_baselines.b2_runner import (
    CONFIG_PATH,
    CONFIG_SCHEMA,
    RUN_ROOT,
    SELECTION,
    read_frozen_config,
    read_search,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b2_hsv_histogram import ALGORITHM_VERSION

DETECT = "coframe_evaluation.shot_baselines.b2_runner"
SCORE = "coframe_evaluation.shot_baselines.b2_evaluation"


def _baseline_comparison(root: Path, comparison: dict[str, Any]) -> dict[str, Any]:
    split = comparison["split"]
    path = root / ".tools/phase-03-1-1-2-acceptance" / f"{split}-experiment.json"
    b1 = read_json(path)
    if any(
        b1[key] != comparison[key]
        for key in (
            "dataset_version",
            "reference_sha256",
            "protocol_version",
            "frozen_sha256",
            "main_tolerance_ms",
        )
    ):
        raise ValueError("B1 and B2 scoring inputs differ")
    b1_assets = {row["asset_id"]: row for row in b1["assets"]}
    if b1_assets.keys() != {row["asset_id"] for row in comparison["assets"]}:
        raise ValueError("B1 and B2 do not cover the same synthetic assets")
    return {
        "accepted_b1_experiment_sha256": sha256_file(path),
        "b1_hard_cut": b1["hard_cut"],
        "b2_hard_cut": comparison["hard_cut"],
        "b1_difficult_negative": b1["difficult_negative_at_100_ms"],
        "b2_difficult_negative": comparison["difficult_negative_at_100_ms"],
        "paired_assets": [
            {
                "asset_id": row["asset_id"],
                "reference_types": row["reference_types"],
                "b1": b1_assets[row["asset_id"]]["tolerances"]["100"],
                "b2": row["tolerances"]["100"],
            }
            for row in comparison["assets"]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name")
    args = parser.parse_args()
    name = args.name or uuid4().hex[:12]
    if not name.isascii() or not name.isalnum() or len(name) > 20:
        parser.error("--name requires 1 to 20 ASCII letters or digits")
    root = Path.cwd()
    evidence = root / ".tools/phase-03-1-1-3-acceptance"
    evidence.mkdir(parents=True, exist_ok=True)
    grid, search_digest = read_search(root)
    commands: list[dict[str, Any]] = []

    def command(module: str, *arguments: str) -> None:
        argv = ["-B", "-m", module, *arguments]
        start = time.perf_counter()
        result = subprocess.run(  # noqa: S603
            [sys.executable, *argv],
            capture_output=True,
            text=True,
            timeout=180,
        )
        commands.append(
            {
                "argv_after_python": argv,
                "exit": result.returncode,
                "seconds": time.perf_counter() - start,
                "stdout": result.stdout,
                "stderr": result.stderr,
            }
        )
        write_json(evidence / "experiment-commands.json", commands)
        result.check_returncode()

    def run(split: str, run_id: str, *options: str) -> dict[str, Any]:
        command(DETECT, "--split", split, "--run-id", run_id, *options)
        command(SCORE, "--split", split, "--run-id", run_id)
        result: dict[str, Any] = read_json(root / RUN_ROOT / run_id / "evaluation.json")
        return result

    rows = []
    for identifier, config in grid.items():
        run_id = f"b2-{name}-{identifier}"
        result = run("train", run_id, "--train-candidate", identifier)
        rows.append(
            {
                "candidate_id": identifier,
                "run_id": run_id,
                "config_sha256": config.sha256,
                "parameters": config.as_parameters(),
                "selection_eligible": config.channels == "HSV",
                "hard_cut": result["hard_cut"],
                "difficult_negative_at_100_ms": result["difficult_negative_at_100_ms"],
                "processed_frames": sum(asset["processed_frames"] for asset in result["assets"]),
            }
        )
    winner = min(
        (row for row in rows if row["selection_eligible"]),
        key=lambda row: (
            -row["hard_cut"]["100"]["f1"],
            row["difficult_negative_at_100_ms"]["all"]["false_positives_per_minute"],
            row["candidate_id"],
        ),
    )
    identifier = winner["candidate_id"]
    parameters = grid[identifier]
    frozen = {
        "schema_version": CONFIG_SCHEMA,
        "algorithm_version": ALGORITHM_VERSION,
        "selected_on": "train",
        "candidate_id": identifier,
        "search_sha256": search_digest,
        "parameters": parameters.as_parameters(),
        "config_sha256": parameters.sha256,
    }
    config_path = root / CONFIG_PATH
    if config_path.exists():
        if read_json(config_path) != frozen:
            raise ValueError(
                "Existing frozen B2 configuration differs from the registered train winner"
            )
    else:
        write_json(config_path, frozen, overwrite=False)
    _, _, frozen_file_digest = read_frozen_config(root)
    write_json(
        evidence / "parameter-search.json",
        {
            "schema_version": "coframe.b2-search-results/v1",
            "split": "train",
            "search_sha256": search_digest,
            "selection_order": SELECTION,
            "selected_candidate": identifier,
            "config_sha256": parameters.sha256,
            "rows": rows,
        },
    )
    train = run("train", f"b2-{name}-train")
    validation = run("validation", f"b2-{name}-validation")
    repeat_id = f"b2-{name}-repeat"
    command(DETECT, "--split", "train", "--run-id", repeat_id)
    expected_detections = train["run"]["detections_sha256"]
    for run_id in (winner["run_id"], repeat_id):
        if sha256_file(root / RUN_ROOT / run_id / "detections.jsonl") != expected_detections:
            raise ValueError("B2 train predictions were not repeatable")
    if (
        sha256_file(config_path) != frozen_file_digest
        or validation["run"]["algorithm"]["profile_sha256"] != frozen_file_digest
    ):
        raise ValueError("Frozen B2 parameters changed during validation")
    write_json(evidence / "train-experiment.json", train)
    write_json(evidence / "validation-experiment.json", validation)
    write_jsonl(evidence / "per-asset-results.jsonl", [*train["assets"], *validation["assets"]])
    write_json(
        evidence / "b1-b2-comparison.json",
        {split["split"]: _baseline_comparison(root, split) for split in (train, validation)},
    )
    write_json(
        evidence / "repeatability.json",
        {
            "grid_winner_run": winner["run_id"],
            "train_run": train["run"]["run_id"],
            "train_repeat_run": repeat_id,
            "validation_run": validation["run"]["run_id"],
            "train_detections_sha256": expected_detections,
            "frozen_config_sha256": frozen_file_digest,
        },
    )
    print(
        json.dumps(
            {
                "candidate": identifier,
                "train": train["run"]["run_id"],
                "validation": validation["run"]["run_id"],
                "repeatability": "PASS",
            }
        )
    )


if __name__ == "__main__":
    main()
