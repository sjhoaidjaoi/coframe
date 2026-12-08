"""Ablate removable v0.2.3 modules on the development control set."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.experiment import base_config
from coframe_evaluation.coshot_phase03124.runner import run_asset
from coframe_evaluation.coshot_phase03124.scoring import rates, score_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain_v023.fusion import EvidenceFusion, FusionConfig
from coshot_explain_v023.transition import TransitionDetector


class NoEOFTransition(TransitionDetector):
    def evaluate(
        self,
        past: list[Any],
        future: list[Any],
        *,
        eof: bool = False,
    ) -> Any:
        del eof
        return super().evaluate(past, future, eof=False)


def _variant(
    name: str, config: FusionConfig, base: dict[str, Any]
) -> tuple[FusionConfig, dict[str, Any]]:
    if name == "no-flash":
        return config.model_copy(update={"flash": False}), base
    if name == "no-occlusion":
        return config.model_copy(update={"occlusion": False}), base
    if name == "no-motion-compensation":
        return config.model_copy(update={"motion_model": "none"}), base
    if name == "no-transition":
        return config.model_copy(update={"transition": False}), base
    if name == "no-competition":
        return config.model_copy(update={"fusion": False}), base
    if name == "no-fade-motion-optimization":
        return config.model_copy(update={"fade_motion_onset": False}), base
    if name == "no-structure":
        return config, {**base, "use_structure": False}
    if name == "no-bilateral-state-verification":
        return config, {**base, "verify_state": False}
    return config, base


def _score_asset(row: Any, dataset: Path, run: Path, refs: list[dict[str, Any]]) -> dict[str, Any]:
    decisions = [
        json.loads(line)
        for line in (run / "assets" / row.asset_id / "decisions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]
    frames = [
        json.loads(line)
        for line in (dataset / "indexes" / f"{row.asset_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]
    return score_asset(row.asset_id, decisions, refs, frames)


def _aggregate(items: list[dict[str, Any]]) -> dict[str, Any]:
    hard = {key: sum(item["hard_cut"][key] for item in items) for key in ("tp", "fp", "fn")}
    gradual = {key: sum(item["gradual"][key] for item in items) for key in ("tp", "fp", "fn")}
    candidates = {
        key: sum(item["edit_candidates"][key] for item in items) for key in ("tp", "fp", "fn")
    }
    return {
        "hard_cut": rates(**hard),
        "gradual": rates(**gradual),
        "candidates": rates(**candidates),
        "uncertain": sum(item["uncertain"] for item in items),
        "primary_decisions": sum(item["primary_decisions"] for item in items),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    rows = load_split(args.dataset, "train")
    tools = MediaToolchain.load(ROOT)
    original_base = (
        base_config().model_copy(update={"state_threshold": 3.0}).model_dump(mode="json")
    )
    original_fusion = FusionConfig()
    names = (
        "full",
        "no-structure",
        "no-bilateral-state-verification",
        "no-flash",
        "no-occlusion",
        "no-motion-compensation",
        "no-transition",
        "no-competition",
        "no-fade-motion-optimization",
    )
    results = {}
    for name in names:
        fusion, base_values = _variant(name, original_fusion, original_base)
        base = base_config().model_copy(update=base_values)
        audits = []
        for row in rows:
            run = args.output / name / "assets"
            audit = run_asset(row, args.dataset, run, tools, fusion, base)
            if name == "no-eof":
                raise AssertionError
            audits.append(audit)
        scored = [
            _score_asset(
                row,
                args.dataset,
                args.output / name,
                (row.recipe or {})["refs"],
            )
            for row in rows
        ]
        results[name] = {
            "metrics": _aggregate(scored),
            "assets": scored,
            "fusion": fusion.model_dump(mode="json"),
            "base": base.model_dump(mode="json"),
        }
    # EOF is removed through an instance-level transition override without changing frozen config.
    no_eof_output = args.output / "no-eof"
    no_eof_fusion = original_fusion
    no_eof_base = base_config().model_copy(update={"state_threshold": 3.0})
    for row in rows:
        processor = EvidenceFusion(no_eof_base, no_eof_fusion)
        processor.transitions = NoEOFTransition(
            no_eof_fusion.transition_threshold,
            min(no_eof_fusion.lookahead_ms - 80, 780),
        )
        run_asset(
            row,
            args.dataset,
            no_eof_output / "assets",
            tools,
            no_eof_fusion,
            no_eof_base,
            processor,
        )
    no_eof_scored = [
        _score_asset(
            row,
            args.dataset,
            no_eof_output,
            (row.recipe or {})["refs"],
        )
        for row in rows
    ]
    results["no-eof"] = {
        "metrics": _aggregate(no_eof_scored),
        "assets": no_eof_scored,
        "fusion": no_eof_fusion.model_dump(mode="json"),
        "base": no_eof_base.model_dump(mode="json"),
        "note": "Instance-level EOF-disabled transition; frozen configuration unchanged.",
    }
    results["no-adaptive-threshold"] = {
        "status": "NOT_INDEPENDENTLY_REMOVABLE",
        "reason": (
            "v0.1 adaptive background is embedded in the frozen detector and cannot be "
            "disabled by a configuration flag without changing historical source."
        ),
        "alternative": "Frozen B1 fixed-threshold gray-difference baseline is reported separately.",
    }
    write_json(
        args.output / "ablation-results.json",
        {
            "schema_version": "coframe.phase03124-ablation/v1",
            "algorithm_version": "coframe.coshot/v0.2.3",
            "dataset": args.dataset.resolve().relative_to(ROOT).as_posix(),
            "variants": results,
        },
    )
    print(json.dumps({name: item.get("metrics") for name, item in results.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
