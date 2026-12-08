"""Assemble data-purpose, exposure and source/license manifests for Phase 03.1.2.4."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file

CONTROLS = ROOT / ".tools/phase-03-1-2-4/independent-controls-r3"
NATURAL_SUMMARY = ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/source-and-license-summary.json"
SUPPLEMENTAL_LICENSE = (
    ROOT / "datasets/shot_detection/supplemental_validation/license_manifest.json"
)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    control_rows = [row for split in ("train", "validation") for row in load_split(CONTROLS, split)]
    natural = json.loads(NATURAL_SUMMARY.read_text(encoding="utf-8"))
    supplemental = json.loads(SUPPLEMENTAL_LICENSE.read_text(encoding="utf-8"))
    manifest = {
        "schema_version": "coframe.phase03124-dataset-manifest/v1",
        "independent_controls": {
            "root": CONTROLS.relative_to(ROOT).as_posix(),
            "preregistration_sha256": sha256_file(CONTROLS / "preregistration.json"),
            "train_manifest_sha256": sha256_file(CONTROLS / "train.json"),
            "validation_manifest_sha256": sha256_file(CONTROLS / "validation.json"),
            "assets": [
                {
                    "asset_id": row.asset_id,
                    "split": row.split,
                    "source_sha256": row.index.source_sha256,
                    "index_sha256": row.index.index_sha256,
                    "frame_count": row.index.frame_count,
                    "reference_state": row.reference_state,
                    "recipe": row.recipe,
                }
                for row in control_rows
            ],
        },
        "natural_ai_reference": {
            "reference_path": (
                ".tools/phase-03-1-2-3/ai-review-codex-r2/natural/AI-REVIEWED-reference.jsonl"
            ),
            "human_ground_truth": "NOT_RUN",
            "source_count": len(natural["assets"]),
        },
        "real_supplemental_validation": {
            "dataset_version": supplemental.get("dataset_version"),
            "license_manifest_sha256": sha256_file(SUPPLEMENTAL_LICENSE),
        },
        "performance": {
            "short_fixtures": ".tools/phase-03-1-2-3/performance-fixtures",
            "long_fixtures": ".tools/phase-03-1-2-4/performance-long",
            "real_public": [
                ".tools/phase-03-1-2-1/public-final/collier-graduation.mp4",
                ".tools/phase-03-1-2-2/public-new/japan-rain.webm",
            ],
        },
        "blind_test_access": "NOT_ACCESSED",
    }
    write_json(args.output / "dataset-manifest.json", manifest)
    exposure = {
        "schema_version": "coframe.phase03124-dataset-exposure-audit/v1",
        "records": [
            {
                "scope": "syn03123 hard validation",
                "purpose": "HISTORICAL_DIAGNOSTIC_AND_REGRESSION",
                "exposed_before_final_candidate": True,
                "eligible_as_fresh_holdout": False,
            },
            {
                "scope": "fade-motion",
                "purpose": "DEVELOPMENT_FAILURE_CASE",
                "exposed_before_final_candidate": True,
                "eligible_as_fresh_holdout": False,
            },
            {
                "scope": "independent-controls-r1",
                "purpose": "FIRST_POST_TUNING_VALIDATION_ATTEMPT",
                "exposed_before_final_candidate": True,
                "eligible_as_fresh_holdout": False,
                "reason": (
                    "Review revealed a non-discontinuous hard-similar construction "
                    "and led to a revised generator."
                ),
            },
            {
                "scope": "independent-controls-r2/validation",
                "purpose": "EXPOSED_DIAGNOSTIC_ATTEMPT",
                "exposed_before_final_candidate": True,
                "eligible_as_fresh_holdout": False,
                "reason": (
                    "Used to inspect one candidate threshold after a "
                    "control-construction correction; replaced by a new seed set."
                ),
            },
            {
                "scope": "independent-controls-r3/train",
                "purpose": "DEVELOPMENT_PARAMETER_SELECTION",
                "exposed_before_final_candidate": True,
                "eligible_as_fresh_holdout": False,
            },
            {
                "scope": "independent-controls-r3/validation",
                "purpose": "FINAL_INDEPENDENT_VALIDATION",
                "exposed_before_final_candidate": False,
                "registered_before_run": True,
                "eligible_as_fresh_holdout": True,
            },
            {
                "scope": "R2 AI-REVIEWED-reference",
                "purpose": "OWNER_AUTHORIZED_AI_REFERENCE_EVALUATION",
                "human_ground_truth": False,
                "natural_precision_recall_f1": "NOT_APPLICABLE",
            },
        ],
        "old_train_validation_split_modified": False,
        "blind_test_access": "NOT_ACCESSED",
    }
    write_json(args.output / "dataset-exposure-audit.json", exposure)
    sources = {
        "schema_version": "coframe.phase03124-source-license-manifest/v1",
        "synthetic_controls": {
            "license_class": "TEAM_GENERATED_CONTROLLED_DATA",
            "authorship": "CoFrame procedural generator",
            "redistribution": "Controlled synthetic pixels; no third-party media embedded.",
        },
        "natural_public_sources": natural["assets"],
        "supplemental_public_validation": supplemental,
        "notes": [
            "No private or unlicensed media was read.",
            "No raw audio was analyzed or transmitted.",
            "No blind-test media or labels were accessed.",
        ],
    }
    write_json(args.output / "source-license-manifest.json", sources)
    print(
        json.dumps(
            {
                "control_assets": len(control_rows),
                "natural_sources": len(natural["assets"]),
                "blind_test": "NOT_ACCESSED",
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
