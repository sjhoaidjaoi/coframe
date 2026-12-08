"""Run v0.2.2 holdout, hard-case, natural and candidate-quality experiments."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.experiment import base_config, run_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot_explain.fusion import FusionConfig

HOLDOUT = ROOT / ".tools/phase-03-1-2-3/holdout-recreated-final"
HARD_VALIDATION = ROOT / ".tools/phase-03-1-2-3/hard-controls-validation"
NATURAL_ROOTS = (
    ROOT / ".tools/phase-03-1-2-1/public-final",
    ROOT / ".tools/phase-03-1-2-2/public-new",
)
PREDECESSOR_RESULTS = ROOT / ".tools/phase-03-1-2-2/holdout/results.json"

VARIANTS = {
    "full": {},
    "no-flash": {"flash": False},
    "no-occlusion": {"occlusion": False},
    "no-motion": {"motion_model": "none"},
    "no-transition": {"transition": False},
    "no-competition": {"fusion": False},
    "affine": {"motion_model": "affine"},
    "short-window": {"lookahead_ms": 460},
    "long-window": {"lookahead_ms": 1050},
}


def _decisions(output: Path, asset_id: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (output / asset_id / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _aggregate(
    audits: list[dict[str, Any]], decisions: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    scored = [audit["scores"] for audit in audits if audit["scores"] is not None]
    primary = {
        asset_id: [row for row in rows if row["continuation_of"] is None]
        for asset_id, rows in decisions.items()
    }
    category_counts = Counter(row["category"] for rows in primary.values() for row in rows)
    totals = {
        key: sum(int(score["metrics"][key] or 0) for score in scored) for key in ("tp", "fp", "fn")
    }
    candidate_totals = {
        key: sum(int(score["candidate_metrics"][key] or 0) for score in scored)
        for key in ("tp", "fp", "fn")
    }
    durations = sum(float(score["duration_seconds"]) for score in scored)
    references = candidate_totals["tp"] + candidate_totals["fn"]
    candidate_count = sum(len(rows) for rows in primary.values())
    uncertain_count = category_counts["UNCERTAIN"]
    return {
        "assets": len(audits),
        "failed_assets": sum(audit["status"] != "PASS" for audit in audits),
        "duration_seconds": durations,
        "candidate_count": candidate_count,
        "category_counts": dict(category_counts),
        "final_metrics": {
            **totals,
            "precision": totals["tp"] / (totals["tp"] + totals["fp"])
            if totals["tp"] + totals["fp"]
            else None,
            "recall": totals["tp"] / (totals["tp"] + totals["fn"])
            if totals["tp"] + totals["fn"]
            else None,
            "f1": 2 * totals["tp"] / (2 * totals["tp"] + totals["fp"] + totals["fn"])
            if totals["tp"] + totals["fp"] + totals["fn"]
            else None,
        },
        "candidate_metrics": {
            **candidate_totals,
            "precision": candidate_totals["tp"] / (candidate_totals["tp"] + candidate_totals["fp"])
            if candidate_totals["tp"] + candidate_totals["fp"]
            else None,
            "recall": candidate_totals["tp"] / (candidate_totals["tp"] + candidate_totals["fn"])
            if candidate_totals["tp"] + candidate_totals["fn"]
            else None,
            "f1": 2
            * candidate_totals["tp"]
            / (2 * candidate_totals["tp"] + candidate_totals["fp"] + candidate_totals["fn"])
            if candidate_totals["tp"] + candidate_totals["fp"] + candidate_totals["fn"]
            else None,
        },
        "final_classification_coverage": totals["tp"] / references if references else None,
        "uncertain_rate": uncertain_count / candidate_count if candidate_count else None,
        "extra_candidates_per_minute": (
            candidate_totals["fp"] * 60 / durations if durations and scored else None
        ),
        "false_alarms_per_minute": (
            totals["fp"] * 60 / durations if durations and scored else None
        ),
        "by_asset": {
            asset_id: {
                "categories": dict(Counter(row["category"] for row in primary[asset_id])),
                "candidates": len(primary[asset_id]),
                "scores": next(
                    (audit["scores"] for audit in audits if audit["asset_id"] == asset_id),
                    None,
                ),
            }
            for asset_id, rows in decisions.items()
        },
    }


def _run_scored(
    dataset: Path,
    split: str,
    output: Path,
    tools: MediaToolchain,
    variants: dict[str, dict[str, object]],
) -> dict[str, Any]:
    rows = load_split(dataset, split)
    result = {}
    for name, change in variants.items():
        audits = [
            run_asset(
                row,
                dataset,
                output / name,
                tools,
                base_config(),
                FusionConfig().model_copy(update=change),
                "competition",
            )
            for row in rows
        ]
        decisions = {row.asset_id: _decisions(output / name, row.asset_id) for row in rows}
        result[name] = _aggregate(audits, decisions)
    return result


def _run_natural(output: Path, tools: MediaToolchain) -> dict[str, Any]:
    audits = []
    decisions = {}
    duration = 0.0
    for root in NATURAL_ROOTS:
        for split in ("train", "validation"):
            for row in load_split(root, split):
                duration += float(
                    (row.index.last_pts - row.index.first_pts)
                    * row.index.time_base_num
                    / row.index.time_base_den
                )
                audit = run_asset(
                    row,
                    root,
                    output / "full",
                    tools,
                    base_config(),
                    FusionConfig(),
                    "public",
                )
                audits.append(audit)
                decisions[row.asset_id] = _decisions(output / "full", row.asset_id)
    result = _aggregate(audits, decisions)
    result["duration_seconds"] = duration
    result["candidates_per_minute"] = (
        result["candidate_count"] * 60 / duration if duration else None
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    tools = MediaToolchain.load(ROOT)
    predecessor = read_json(PREDECESSOR_RESULTS)
    holdout = _run_scored(HOLDOUT, "validation", args.output / "holdout", tools, VARIANTS)
    hard = _run_scored(
        HARD_VALIDATION,
        "validation",
        args.output / "hard-validation",
        tools,
        VARIANTS,
    )
    natural = _run_natural(args.output, tools)
    predecessor_full = predecessor["variants"]["full"]["metrics"]
    report = {
        "schema_version": "coframe.phase03123-experiments/v1",
        "algorithm_version": "coframe.coshot/v0.2.2",
        "predecessor": {
            "algorithm_version": "coframe.coshot/v0.2.1",
            "results_sha256": sha256_file(PREDECESSOR_RESULTS),
            "holdout_metrics": predecessor_full,
        },
        "holdout": holdout,
        "hard_validation": hard,
        "natural_provisional": natural,
        "comparison": {
            "holdout_full_f1_v021": predecessor_full["f1"],
            "holdout_full_f1_v022": holdout["full"]["final_metrics"]["f1"],
            "hard_validation_full_f1": hard["full"]["final_metrics"]["f1"],
            "natural_complete_reference_metrics": None,
            "natural_metrics_reason": (
                "No complete SINGLE_ANNOTATOR_REVIEWED interval set exists; only "
                "provisional candidate counts and uncertainty diagnostics are valid."
            ),
        },
    }
    write_json(args.output / "results.json", report, overwrite=False)
    print(
        json.dumps(
            {
                "holdout_f1": report["comparison"]["holdout_full_f1_v022"],
                "hard_validation_f1": report["comparison"]["hard_validation_full_f1"],
                "natural_candidates": natural["candidate_count"],
                "natural_uncertain_rate": natural["uncertain_rate"],
            }
        )
    )


if __name__ == "__main__":
    main()
