"""Fair hard-cut comparison on the frozen supplemental real validation set."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from pathlib import Path
from typing import Any

from coframe_evaluation.coshot_phase03124.config import load_final_config
from coframe_evaluation.shot_baselines.b4_evaluation import score_covered_predictions
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import (
    SupplementalDataset,
    decode_supplemental_asset,
)
from coframe_evaluation.shot_baselines.supplemental_scoring import SupplementalScoringDataset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain_v023.fusion import EvidenceFusion
from shot_baselines.contracts import Detection

EVIDENCE = ROOT / ".tools/phase-03-1-1-5-r1-acceptance"
REFERENCE = EVIDENCE / "corrected-ground-truth-manifest.jsonl"
COVERAGE = EVIDENCE / "scoring-coverage-manifest.json"
RESULTS = EVIDENCE / "corrected-supplemental-validation-results.json"
PARTITION = "supplemental_validation"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    created = not args.output.exists()
    args.output.mkdir(parents=True, exist_ok=True)
    media = SupplementalDataset(ROOT)
    scoring = SupplementalScoringDataset(media, REFERENCE, COVERAGE)
    refs, frames = scoring.partition(PARTITION)
    tools = MediaToolchain.load(ROOT)
    base, fusion = load_final_config()
    detections_path = args.output / "coshot-v023-hard-cuts.jsonl"
    if created:
        predictions: dict[str, list[Detection]] = {}
        audits = []
        for asset_id in media.select(PARTITION):
            asset = media.open_asset(asset_id, PARTITION)
            processor = EvidenceFusion(base, fusion)
            selected: list[Detection] = []
            with closing(
                decode_supplemental_asset(
                    asset,
                    tools,
                    DecodeSettings(256, timeout_seconds=300, threads=1),
                    DecodeTiming(),
                )
            ) as decoded:

                def emit(
                    decision: Any,
                    sink: list[Detection] = selected,
                ) -> None:
                    if decision.selected.kind == "HARD_CUT":
                        sink.append(
                            Detection(
                                detection_id=decision.decision_id,
                                algorithm_version="coframe.coshot/v0.2.3",
                                config_sha256=fusion.sha256,
                                kind="HARD_CUT",
                                start=decision.selected.start_frame,
                                score=decision.selected.score,
                                evidence={
                                    "reason": decision.selected.reason,
                                    "base_config_sha256": base.sha256,
                                },
                            )
                        )

                processor.scan(decoded, emit)
            predictions[asset_id] = selected
            audits.append(
                {
                    "asset_id": asset_id,
                    "processed": processor.frames_processed,
                    "expected": len(frames[asset_id]),
                    "hard_cuts": len(selected),
                    "cache_peak": processor.peak_cache,
                    "motion_attempts": processor.motion_attempts,
                }
            )
        write_jsonl(
            detections_path,
            (row.model_dump(mode="json") for rows in predictions.values() for row in rows),
        )
    else:
        if not detections_path.is_file():
            raise ValueError("Existing output has no recoverable predictions")
        rows = [
            Detection.model_validate_json(line)
            for line in detections_path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        predictions = {asset_id: [] for asset_id in media.select(PARTITION)}
        for row in rows:
            predictions[row.start.asset_id].append(row)
        audits = [
            {
                "asset_id": asset_id,
                "hard_cuts": len(predictions[asset_id]),
                "recovered_from_completed_prediction_file": True,
            }
            for asset_id in predictions
        ]
    metrics = score_covered_predictions(predictions, refs, frames)
    archived = json.loads(RESULTS.read_text(encoding="utf-8"))
    baselines = {}
    for method in ("b1", "b2", "b3", "b4"):
        item = archived["methods"][method]["metrics"]
        baselines[method] = {
            "tolerance_100ms": {
                "known_positive_recall": item["tolerances"]["100"]["known_positive_recall"],
                "prediction_disposition_counts": item["tolerances"]["100"][
                    "prediction_disposition_counts"
                ],
                "fully_annotated_intervals": item["tolerances"]["100"]["fully_annotated_intervals"],
            },
            "known_positive_boundaries": sum(
                row["tolerances"]["100"]["known_positive_recall"]["reference_count"]
                for row in item["assets"]
            ),
        }
    result: dict[str, Any] = {
        "schema_version": "coframe.phase03124-baseline-comparison/v1",
        "partition": PARTITION,
        "reference_path": REFERENCE.relative_to(ROOT).as_posix(),
        "coverage_path": COVERAGE.relative_to(ROOT).as_posix(),
        "shared_task": "HARD_CUT_ONLY",
        "coshot": {
            "algorithm_version": "coframe.coshot/v0.2.3",
            "config_sha256": fusion.sha256,
            "base_config_sha256": base.sha256,
            "tolerance_100ms": metrics["tolerances"]["100"]["known_positive_recall"],
            "negative_windows": metrics["verified_negative_windows"],
            "assets": audits,
        },
        "baselines": baselines,
        "not_supported_by_baselines": [
            "GRADUAL_TYPE_CLASSIFICATION",
            "FLASH_EXPLANATION",
            "OCCLUSION_EXPLANATION",
            "UNCERTAINTY_REASONING",
        ],
        "note": (
            "Only hard-cut positive recall and verified negative windows are compared. "
            "Baseline capabilities unavailable by design are marked NOT_SUPPORTED."
        ),
    }
    write_json(args.output / "baseline-comparison.json", result)
    print(
        json.dumps(
            {
                "coshot": result["coshot"]["tolerance_100ms"],
                "baselines": {
                    key: value["tolerance_100ms"]["known_positive_recall"]["recall"]
                    for key, value in baselines.items()
                },
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
