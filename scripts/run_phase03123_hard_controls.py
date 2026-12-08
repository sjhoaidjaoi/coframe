"""Run CoShot v0.2.2 and selected ablations on the Phase 03.1.2.3 hard controls."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.experiment import base_config, run_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain.fusion import FusionConfig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    tools = MediaToolchain.load(ROOT)
    rows = load_split(args.dataset, "train")
    variants = {
        "full": {},
        "no-motion-compensation": {"motion_model": "none"},
        "affine-only": {"motion_model": "affine"},
        "remove-occlusion": {"occlusion": False},
        "remove-flash": {"flash": False},
        "remove-transition": {"transition": False},
        "no-competition": {"fusion": False},
    }
    results = {}
    for name, change in variants.items():
        audits = []
        for row in rows:
            audit = run_asset(
                row,
                args.dataset,
                args.output / name,
                tools,
                base_config(),
                FusionConfig().model_copy(update=change),
                "competition",
            )
            decisions = [
                json.loads(line)
                for line in (args.output / name / row.asset_id / "decisions.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            audits.append(
                {
                    "asset_id": row.asset_id,
                    "status": audit["status"],
                    "scores": audit["scores"],
                    "selected": [
                        {
                            "anchor_frame": decision["anchor"]["frame_index"],
                            "category": decision["category"],
                            "kind": decision["selected"]["kind"],
                            "reason": decision["reason"],
                            "end_frame": (
                                decision["selected"]["end_frame"]["frame_index"]
                                if decision["selected"]["end_frame"]
                                else None
                            ),
                        }
                        for decision in decisions
                        if decision["continuation_of"] is None
                    ],
                }
            )
        results[name] = {
            "assets": audits,
            "category_counts": dict(
                Counter(item["kind"] for audit in audits for item in audit["selected"])
            ),
            "scored_assets": sum(audit["scores"] is not None for audit in audits),
        }
    freeze = read_json(Path(".tools/phase-03-1-2-2/v020-frozen.json"))
    write_json(
        args.output / "results.json",
        {
            "schema_version": "coframe.phase03123-hard-controls/v1",
            "algorithm_version": "coframe.coshot/v0.2.2",
            "predecessor_config_sha256": freeze["config_sha256"],
            "dataset": str(args.dataset.resolve()),
            "variants": results,
            "note": (
                "Hard controls are development evidence constructed after the v0.2.1 "
                "holdout. They do not replace the historical frozen metrics."
            ),
        },
        overwrite=False,
    )
    print(json.dumps({name: value["category_counts"] for name, value in results.items()}))


if __name__ == "__main__":
    main()
