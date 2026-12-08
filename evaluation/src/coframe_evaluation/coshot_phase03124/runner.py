"""Run the stable v0.2.3 candidate and score exact control datasets."""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_phase03124.config import load_final_config
from coframe_evaluation.coshot_phase03124.scoring import rates, score_asset
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT, IndexedAsset
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot import Config
from coshot_explain_v023.fusion import (
    Decision,
    EvidenceFusion,
    FusionConfig,
)

SETTINGS = DecodeSettings(long_edge=128, timeout_seconds=180, threads=1)


def run_asset(
    row: IndexedAsset,
    root: Path,
    output: Path,
    tools: MediaToolchain,
    config: FusionConfig,
    base: Config | None = None,
    processor: EvidenceFusion | None = None,
) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    target = output / row.asset_id
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=output) as scratch:
        temp = Path(scratch) / "result"
        temp.mkdir()
        selected_base = base or load_final_config()[0]
        selected_processor = processor or EvidenceFusion(selected_base, config)
        decisions: list[Decision] = []
        started_cpu, started_wall = time.process_time(), time.perf_counter()
        asset = row.open(root, row.split)
        with (
            closing(decode_asset(asset, tools, SETTINGS, DecodeTiming())) as decoded,
            (temp / "decisions.jsonl").open("x", encoding="utf-8", newline="\n") as stream,
        ):

            def emit(decision: Decision) -> None:
                decisions.append(decision)
                stream.write(decision.model_dump_json() + "\n")

            selected_processor.scan(decoded, emit)
        if selected_processor.frames_processed != row.index.frame_count:
            raise ValueError(f"Frame count differs from frozen index: {row.asset_id}")
        frames = list(asset.index.records())
        metrics = score_asset(
            row.asset_id,
            [decision.model_dump(mode="json") for decision in decisions],
            (row.recipe or {})["refs"],
            [frame.model_dump(mode="json") for frame in frames],
        )
        metrics["duration_seconds"] = metrics["duration_us"] / 1_000_000
        audit = {
            "schema_version": "coframe.phase03124-asset-audit/v1",
            "asset_id": row.asset_id,
            "split": row.split,
            "status": "PASS",
            "source_sha256": row.index.source_sha256,
            "index_sha256": row.index.index_sha256,
            "processed": selected_processor.frames_processed,
            "cache_peak_frames": selected_processor.peak_cache,
            "motion_attempts": selected_processor.motion_attempts,
            "counts": dict(Counter(decision.category for decision in decisions)),
            "python_cpu_seconds": time.process_time() - started_cpu,
            "wall_seconds": time.perf_counter() - started_wall,
            "fusion_config": config.model_dump(mode="json"),
            "fusion_config_sha256": config.sha256,
            "base_config": selected_base.model_dump(mode="json"),
            "base_config_sha256": selected_base.sha256,
            "scores": metrics,
        }
        write_json(temp / "audit.json", audit)
        temp.rename(target)
    return audit


def aggregate(audits: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [row["scores"] for row in audits if row["scores"] is not None]

    def totals(name: str) -> dict[str, int]:
        return {
            key: sum(int(score[name][key] or 0) for score in scored) for key in ("tp", "fp", "fn")
        }

    hard = totals("hard_cut")
    gradual = totals("gradual")
    edit = {key: hard[key] + gradual[key] for key in ("tp", "fp", "fn")}
    candidate = totals("edit_candidates")
    primary = sum(int(score["uncertain"]) for score in scored)
    decisions = sum(int(score["primary_decisions"]) for score in scored)
    duration = sum(float(score["duration_seconds"]) for score in scored)
    gradual_matches = [match for score in scored for match in score["gradual"]["matches"]]
    exact_kind_matches = sum(
        match["expected_kind"] == match["predicted_kind"] for match in gradual_matches
    )

    return {
        "assets": len(audits),
        "processed_frames": sum(audit["processed"] for audit in audits),
        "duration_seconds": duration,
        "hard_cut": rates(**hard),
        "gradual": {
            **rates(**gradual),
            "classification_accuracy": (
                exact_kind_matches / len(gradual_matches) if gradual_matches else None
            ),
        },
        "edit_metrics": rates(**edit),
        "final_metrics": rates(**edit),
        "final_metrics_definition": (
            "Primary confirmed HARD_CUT plus gradual interval decisions after continuation merge"
        ),
        "candidate_metrics": rates(**candidate),
        "candidate_metrics_definition": (
            "All HARD_CUT and gradual candidate decisions before final confirmation"
        ),
        "uncertain_rate": primary / decisions if decisions else None,
        "non_edit_false_alarms": sum(int(score["non_edit_false_alarms"]) for score in scored),
        "non_edit_false_alarms_per_minute": (
            sum(int(score["non_edit_false_alarms"]) for score in scored) * 60 / duration
            if duration
            else None
        ),
        "by_asset": {audit["asset_id"]: audit for audit in audits},
    }


def evaluate(
    dataset: Path,
    split: Literal["train", "validation"],
    output: Path,
    *,
    base: Config | None = None,
) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    frozen_base, config = load_final_config()
    selected_base = base or frozen_base
    rows = load_split(dataset, split)
    audits = [
        run_asset(row, dataset, output / "assets", tools, config, selected_base) for row in rows
    ]
    result: dict[str, Any] = {
        "schema_version": "coframe.phase03124-controls-result/v1",
        "algorithm_version": "coframe.coshot/v0.2.3",
        "dataset": dataset.resolve().relative_to(ROOT).as_posix(),
        "split": split,
        "config": config.model_dump(mode="json"),
        "config_sha256": config.sha256,
        "base_config": selected_base.model_dump(mode="json"),
        "base_config_sha256": selected_base.sha256,
        "metrics": aggregate(audits),
    }
    write_json(output / "results.json", result)
    print(
        json.dumps(
            {
                "split": split,
                "final": result["metrics"]["final_metrics"],
                "candidate": result["metrics"]["candidate_metrics"],
            }
        )
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("split", choices=("train", "validation"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    evaluate(args.dataset, args.split, args.output)
