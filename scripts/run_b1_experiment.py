"""Run the registered B1 train grid, freeze its winner and score validation separately."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from coframe_evaluation.shot_baselines.b1_runner import (
    CONFIG_PATH,
    CONFIG_SCHEMA,
    RUN_ROOT,
    SELECTION_ORDER,
    read_frozen_config,
    read_search,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.b1_grayscale_diff import ALGORITHM_VERSION

DETECT = "coframe_evaluation.shot_baselines.b1_runner"
SCORE = "coframe_evaluation.shot_baselines.b1_evaluation"
EVIDENCE_FOLDER = Path(".tools/phase-03-1-1-2-acceptance")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default=None, help="Unique run ID suffix for evidence")
    args = parser.parse_args()
    unique = args.name or uuid4().hex[:12]
    if not unique.isascii() or not unique.isalnum() or len(unique) > 20:
        parser.error("--name requires 1 to 20 ASCII letters or digits")
    root = Path.cwd()
    evidence = root / EVIDENCE_FOLDER
    evidence.mkdir(parents=True, exist_ok=True)
    options, search_hash = read_search(root)
    operations: list[dict[str, Any]] = []

    def command(module: str, *arguments: str) -> None:
        started = time.perf_counter()
        invocation = ["-B", "-m", module, *arguments]
        child = subprocess.run(  # noqa: S603
            [sys.executable, *invocation],
            text=True,
            capture_output=True,
            timeout=180,
        )
        operations.append(
            {
                "argv_after_python": invocation,
                "exit": child.returncode,
                "seconds": time.perf_counter() - started,
                "stdout": child.stdout,
                "stderr": child.stderr,
            }
        )
        write_json(evidence / "experiment-commands.json", operations)
        child.check_returncode()

    def run(split: str, run_id: str, *arguments: str) -> dict[str, Any]:
        command(DETECT, "--split", split, "--run-id", run_id, *arguments)
        command(SCORE, "--split", split, "--run-id", run_id)
        result: dict[str, Any] = read_json(root / RUN_ROOT / run_id / "evaluation.json")
        return result

    rows = []
    for index, parameters in enumerate(options):
        run_id = f"b1-{unique}-grid-{index + 1:02d}"
        result = run("train", run_id, "--train-candidate", str(parameters.threshold))
        rows.append(
            {
                "threshold": parameters.threshold,
                "config_sha256": parameters.sha256,
                "run_id": run_id,
                "hard_cut": result["hard_cut"],
                "difficult_negative_at_100_ms": result["difficult_negative_at_100_ms"],
                "processed_frames": sum(asset["processed_frames"] for asset in result["assets"]),
                "detection_count": sum(asset["detection_count"] for asset in result["assets"]),
            }
        )
    ranked = sorted(
        rows,
        key=lambda row: (
            -row["hard_cut"]["100"]["f1"],
            row["difficult_negative_at_100_ms"]["all"]["false_positives_per_minute"],
            row["threshold"],
        ),
    )
    chosen = ranked[0]
    winner = next(parameter for parameter in options if parameter.threshold == chosen["threshold"])
    write_json(
        evidence / "threshold-sensitivity.json",
        {
            "schema_version": "coframe.b1-threshold-results/v1",
            "search_sha256": search_hash,
            "split": "train",
            "selection_rule": SELECTION_ORDER,
            "selected_threshold": winner.threshold,
            "selected_config_sha256": winner.sha256,
            "selected_grid_run": chosen["run_id"],
            "rows": rows,
        },
    )
    frozen = {
        "schema_version": CONFIG_SCHEMA,
        "algorithm_version": ALGORITHM_VERSION,
        "selected_on": "train",
        "search_sha256": search_hash,
        "config_sha256": winner.sha256,
        "parameters": winner.as_parameters(),
    }
    config_path = root / CONFIG_PATH
    if config_path.exists():
        if read_json(config_path) != frozen:
            raise ValueError("Existing frozen B1 configuration differs from the train selection")
    else:
        write_json(config_path, frozen, overwrite=False)
    assert read_frozen_config(root)[0] == winner
    config_file_sha256 = sha256_file(config_path)
    train = run("train", f"b1-{unique}-train")
    validation = run("validation", f"b1-{unique}-validation")
    command(DETECT, "--split", "train", "--run-id", f"b1-{unique}-repeat")
    grid_matches = root / RUN_ROOT / chosen["run_id"] / "detections.jsonl"
    repeat_matches = root / RUN_ROOT / f"b1-{unique}-repeat" / "detections.jsonl"
    assert (
        train["run"]["detections_sha256"]
        == sha256_file(grid_matches)
        == sha256_file(repeat_matches)
    )
    assert sha256_file(config_path) == config_file_sha256
    assert validation["run"]["algorithm"]["profile_sha256"] == config_file_sha256
    write_json(evidence / "train-experiment.json", train)
    write_json(evidence / "validation-experiment.json", validation)
    write_jsonl(evidence / "per-asset-results.jsonl", [*train["assets"], *validation["assets"]])
    write_json(
        evidence / "repeatability.json",
        {
            "train_grid_winner_run": chosen["run_id"],
            "frozen_train_run": train["run"]["run_id"],
            "frozen_train_repeat_run": f"b1-{unique}-repeat",
            "train_detections_sha256": train["run"]["detections_sha256"],
            "validation_run": validation["run"]["run_id"],
            "frozen_config_file_sha256": config_file_sha256,
        },
    )
    print(
        json.dumps(
            {
                "selected_threshold": winner.threshold,
                "train_run": train["run"]["run_id"],
                "validation_run": validation["run"]["run_id"],
                "repeated_train_detections_match": True,
            }
        )
    )


if __name__ == "__main__":
    main()
