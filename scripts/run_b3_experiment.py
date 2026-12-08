"""Run the B3 train grid, freeze its winner, and score validation separately."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from coframe_evaluation.shot_baselines.b3_runner import (
    CONFIG_PATH,
    CONFIG_SCHEMA,
    RUN_ROOT,
    SELECTION,
    read_frozen_config,
    read_search,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b3_pyscenedetect import (
    ADAPTER_VERSION,
    ALGORITHM_VERSION,
    DETECTOR_CLASS,
    DETECTOR_VERSION,
)

DETECT = "coframe_evaluation.shot_baselines.b3_runner"
SCORE = "coframe_evaluation.shot_baselines.b3_evaluation"
EVIDENCE = Path(".tools/phase-03-1-1-4-acceptance")


def _baseline(path: Path, comparison: dict[str, Any], name: str) -> dict[str, Any]:
    result = read_json(path)
    if any(
        result[key] != comparison[key]
        for key in (
            "dataset_version",
            "reference_sha256",
            "protocol_version",
            "frozen_sha256",
            "main_tolerance_ms",
        )
    ):
        raise ValueError(f"{name} and B3 scoring inputs differ")
    assets = {row["asset_id"]: row for row in result["assets"]}
    if assets.keys() != {row["asset_id"] for row in comparison["assets"]}:
        raise ValueError(f"{name} and B3 do not cover the same synthetic assets")
    return {
        "experiment_sha256": sha256_file(path),
        "hard_cut": result["hard_cut"],
        "difficult_negative_at_100_ms": result["difficult_negative_at_100_ms"],
        "assets": {
            row["asset_id"]: {
                "reference_types": row["reference_types"],
                "tolerance_100_ms": row["tolerances"]["100"],
                "detection_count": row["detection_count"],
            }
            for row in result["assets"]
        },
    }


def _comparison(root: Path, split: str, b3: dict[str, Any]) -> dict[str, Any]:
    if split == "train":
        b1_path = root / ".tools/phase-03-1-1-2-acceptance/train-experiment.json"
        b2_path = root / ".tools/phase-03-1-1-3-acceptance/train-experiment.json"
    else:
        b1_path = root / ".tools/phase-03-1-1-2-acceptance/validation-experiment.json"
        b2_path = root / ".tools/phase-03-1-1-3-acceptance/validation-experiment.json"
    return {
        "split": split,
        "b1": _baseline(b1_path, b3, "B1"),
        "b2": _baseline(b2_path, b3, "B2"),
        "b3": {
            "hard_cut": b3["hard_cut"],
            "difficult_negative_at_100_ms": b3["difficult_negative_at_100_ms"],
            "assets": {
                row["asset_id"]: {
                    "reference_types": row["reference_types"],
                    "tolerance_100_ms": row["tolerances"]["100"],
                    "detection_count": row["detection_count"],
                    "detections": row["detections"],
                }
                for row in b3["assets"]
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name")
    args = parser.parse_args()
    name = args.name or uuid4().hex[:12]
    if not name.isascii() or not name.isalnum() or len(name) > 20:
        parser.error("--name requires 1 to 20 ASCII letters or digits")
    root = Path.cwd()
    evidence = root / EVIDENCE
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
            timeout=300,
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
        run_id = f"b3-{name}-{identifier}"
        result = run("train", run_id, "--train-candidate", identifier)
        rows.append(
            {
                "candidate_id": identifier,
                "run_id": run_id,
                "config_sha256": config.sha256,
                "parameters": config.as_parameters(),
                "hard_cut": result["hard_cut"],
                "difficult_negative_at_100_ms": result["difficult_negative_at_100_ms"],
                "processed_frames": sum(asset["processed_frames"] for asset in result["assets"]),
                "assets": result["assets"],
            }
        )
    winner = min(
        rows,
        key=lambda row: (
            -row["hard_cut"]["100"]["f1"],
            row["difficult_negative_at_100_ms"]["all"]["false_positives_per_minute"],
            row["parameters"]["threshold"],
        ),
    )
    identifier = winner["candidate_id"]
    parameters = grid[identifier]
    frozen = {
        "schema_version": CONFIG_SCHEMA,
        "algorithm_version": ALGORITHM_VERSION,
        "detector_class": DETECTOR_CLASS,
        "detector_version": DETECTOR_VERSION,
        "adapter_version": ADAPTER_VERSION,
        "selected_on": "train",
        "candidate_id": identifier,
        "search_sha256": search_digest,
        "parameters": parameters.as_parameters(),
        "config_sha256": parameters.sha256,
    }
    config_path = root / CONFIG_PATH
    if config_path.exists():
        if read_json(config_path) != frozen:
            raise ValueError("Existing frozen B3 configuration differs from the train winner")
    else:
        write_json(config_path, frozen, overwrite=False)
    _, frozen_parameters, frozen_digest = read_frozen_config(root)
    write_json(
        evidence / "parameter-search.json",
        {
            "schema_version": "coframe.b3-search-results/v1",
            "split": "train",
            "search_sha256": search_digest,
            "selection_order": SELECTION,
            "selected_candidate": identifier,
            "config_sha256": parameters.sha256,
            "rows": rows,
        },
    )
    train = run("train", f"b3-{name}-train")
    validation = run("validation", f"b3-{name}-validation")
    repeat_id = f"b3-{name}-repeat"
    command(DETECT, "--split", "train", "--run-id", repeat_id)
    expected = train["run"]["detections_sha256"]
    for run_id in (winner["run_id"], repeat_id):
        if sha256_file(root / RUN_ROOT / run_id / "detections.jsonl") != expected:
            raise ValueError("B3 train predictions were not repeatable")
    if (
        train["run"]["algorithm"]["parameters"] != frozen_parameters.as_parameters()
        or validation["run"]["algorithm"]["parameters"] != frozen_parameters.as_parameters()
        or validation["run"]["algorithm"]["profile_sha256"] != frozen_digest
    ):
        raise ValueError("Frozen B3 parameters changed during validation")
    write_json(evidence / "train-experiment.json", train)
    write_json(evidence / "validation-experiment.json", validation)
    write_jsonl(evidence / "per-asset-results.jsonl", [*train["assets"], *validation["assets"]])
    write_json(
        evidence / "b1-b2-b3-comparison.json",
        {
            split: _comparison(root, split, result)
            for split, result in (("train", train), ("validation", validation))
        },
    )
    write_json(
        evidence / "repeatability.json",
        {
            "grid_winner_run": winner["run_id"],
            "train_run": train["run"]["run_id"],
            "train_repeat_run": repeat_id,
            "validation_run": validation["run"]["run_id"],
            "train_detections_sha256": expected,
            "frozen_config_sha256": frozen_digest,
            "selected_threshold": frozen_parameters.threshold,
        },
    )
    print(
        json.dumps(
            {
                "selected_threshold": frozen_parameters.threshold,
                "train": train["run"]["run_id"],
                "validation": validation["run"]["run_id"],
                "repeatability": "PASS",
            }
        )
    )


if __name__ == "__main__":
    main()
