"""Compare the final CoShot candidate with the owner-authorized R2 AI reference."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import closing
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from coframe_evaluation.coshot.experiment import _decode_provisional_colour, load_split
from coframe_evaluation.coshot_phase03124.config import load_final_config
from coframe_evaluation.shot_baselines.b1_matching import Cut, match_cuts
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.exact_matching import Candidate, match_candidates
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain_v023.fusion import EvidenceFusion

REFERENCE = ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/natural/AI-REVIEWED-reference.jsonl"
NATURAL_ROOTS = (
    ROOT / ".tools/phase-03-1-2-1/public-final",
    ROOT / ".tools/phase-03-1-2-2/public-new",
)
HARD = "HARD_CUT"
GRADUAL = {"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"}
NON_EDIT_REFERENCE = {"MOTION_NEGATIVE", "OCCLUSION_NEGATIVE"}
TOLERANCE = Fraction(100, 1000)


def _rows() -> list[Any]:
    return [
        row
        for root in NATURAL_ROOTS
        for split in ("train", "validation")
        for row in load_split(root, split)
    ]


def _decisions(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _frame_records(row: Any) -> list[Any]:
    for root in NATURAL_ROOTS:
        if (root / row.file).is_file():
            return list(row.open(root, row.split).index.records())
    raise ValueError(f"Natural source is unavailable: {row.asset_id}")


def run(output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    base, fusion = load_final_config()
    audits = []
    all_decisions = {}
    for root in NATURAL_ROOTS:
        for split in ("train", "validation"):
            for row in load_split(root, split):
                target = output / "assets" / row.asset_id
                target.parent.mkdir(parents=True, exist_ok=True)
                with TemporaryDirectory(dir=target.parent) as scratch:
                    temp = Path(scratch) / "result"
                    temp.mkdir()
                    processor = EvidenceFusion(base, fusion)
                    decisions: list[dict[str, Any]] = []
                    with (
                        closing(
                            _decode_provisional_colour(
                                row.open(root, split),
                                tools,
                                DecodeSettings(128),
                                DecodeTiming(),
                            )
                        ) as frames,
                        (temp / "decisions.jsonl").open(
                            "x", encoding="utf-8", newline="\n"
                        ) as stream,
                    ):

                        def emit(
                            decision: Any,
                            sink: list[dict[str, Any]] = decisions,
                        ) -> None:
                            sink.append(decision.model_dump(mode="json"))
                            stream.write(decision.model_dump_json() + "\n")

                        processor.scan(frames, emit)
                    audit = {
                        "asset_id": row.asset_id,
                        "split": split,
                        "processed": processor.frames_processed,
                        "expected_frames": row.index.frame_count,
                        "cache_peak_frames": processor.peak_cache,
                        "motion_attempts": processor.motion_attempts,
                        "source_sha256": row.index.source_sha256,
                        "index_sha256": row.index.index_sha256,
                        "counts": dict(
                            Counter(
                                decision["category"]
                                for decision in decisions
                                if decision["continuation_of"] is None
                            )
                        ),
                    }
                    if processor.frames_processed != row.index.frame_count:
                        raise ValueError(f"Frame count mismatch: {row.asset_id}")
                    write_json(temp / "audit.json", audit)
                    temp.rename(target)
                audits.append(audit)
                all_decisions[row.asset_id] = decisions
    write_json(
        output / "run-summary.json",
        {
            "schema_version": "coframe.phase03124-natural-run/v1",
            "algorithm_version": "coframe.coshot/v0.2.3",
            "base_config": base.model_dump(mode="json"),
            "base_config_sha256": base.sha256,
            "fusion_config": fusion.model_dump(mode="json"),
            "fusion_config_sha256": fusion.sha256,
            "audits": audits,
        },
    )
    return compare(output)


def compare(run_dir: Path) -> dict[str, Any]:
    references = [
        json.loads(line) for line in REFERENCE.read_text(encoding="utf-8").splitlines() if line
    ]
    if len(references) != 45:
        raise ValueError("R2 reference count differs from 45")
    by_asset: dict[str, list[dict[str, Any]]] = {}
    for row in references:
        by_asset.setdefault(row["asset_id"], []).append(row)
    all_rows = _rows()
    asset_results = []
    unmatched = []
    total_refs = 0
    total_matches = 0
    for row in all_rows:
        decisions = _decisions(run_dir / "assets" / row.asset_id / "decisions.jsonl")
        primary = [decision for decision in decisions if decision["continuation_of"] is None]
        refs = by_asset.get(row.asset_id, [])
        total_refs += len(refs)
        hard_decisions = [item for item in primary if item["selected"]["kind"] == HARD]
        hard_refs = [item for item in refs if item["boundary_type"] == HARD]
        hard_matches = match_cuts(
            [
                Cut(
                    str(index),
                    Fraction(int(item["anchor"]["relative_time_us"]), 1_000_000),
                )
                for index, item in enumerate(hard_decisions)
            ],
            [
                Cut(
                    str(index),
                    Fraction(
                        (int(item["pts"]) - row.index.first_pts) * item["time_base_num"],
                        item["time_base_den"],
                    ),
                )
                for index, item in enumerate(hard_refs)
            ],
            TOLERANCE,
        )
        matched_ids = {id(hard_decisions[int(first.key)]) for first, _ in hard_matches}
        matched_ref_ids = {id(hard_refs[int(second.key)]) for _, second in hard_matches}
        edited = sum(item["selected"]["kind"] in {HARD, *GRADUAL} for item in primary)
        total_matches += len(hard_matches)
        gradual_refs = [item for item in refs if item["boundary_type"] in GRADUAL]
        gradual_predictions = [item for item in primary if item["selected"]["kind"] in GRADUAL]
        frames = _frame_records(row)
        times_us = [frame.relative_time_us for frame in frames]
        candidates = []
        for prediction_index, prediction in enumerate(gradual_predictions):
            end_frame = prediction["selected"]["end_frame"]
            if end_frame is None:
                raise ValueError("Gradual prediction lacks an exclusive end frame")
            p0, p1 = (
                int(prediction["anchor"]["relative_time_us"]),
                int(end_frame["relative_time_us"]),
            )
            if p1 <= p0:
                raise ValueError("Gradual prediction interval is empty")
            for reference_index, reference in enumerate(gradual_refs):
                if prediction["selected"]["kind"] != reference["boundary_type"]:
                    continue
                r0 = times_us[int(reference["start_frame_index"])]
                r1 = times_us[int(reference["end_frame_index"])]
                intersection = max(0, min(p1, r1) - max(p0, r0))
                union = max(p1, r1) - min(p0, r0)
                overlap = Fraction(intersection, union) if union else Fraction(0)
                if overlap >= Fraction(1, 2):
                    candidates.append(Candidate(prediction_index, reference_index, -overlap))
        gradual_matches = [
            (
                gradual_predictions[match.left],
                gradual_refs[match.right],
                {
                    "interval_iou": float(-match.cost),
                    "start_error_ms": float(
                        (
                            Fraction(
                                int(gradual_predictions[match.left]["anchor"]["relative_time_us"]),
                                1_000_000,
                            )
                            - Fraction(
                                times_us[int(gradual_refs[match.right]["start_frame_index"])],
                                1_000_000,
                            )
                        )
                        * 1000
                    ),
                },
            )
            for match in match_candidates(len(gradual_predictions), len(gradual_refs), candidates)
        ]
        total_matches += len(gradual_matches)
        for item in hard_decisions:
            if id(item) not in matched_ids:
                unmatched.append(
                    {
                        "asset_id": row.asset_id,
                        "frame": item["anchor"]["frame_index"],
                        "kind": item["selected"]["kind"],
                        "reason": "NO_AI_REFERENCE_HARD_CUT_WITHIN_100MS",
                    }
                )
        non_edit_hits = []
        for reference in refs:
            if reference["boundary_type"] not in NON_EDIT_REFERENCE:
                continue
            expected_kind = (
                "OCCLUSION"
                if reference["boundary_type"] == "OCCLUSION_NEGATIVE"
                else "CAMERA_MOTION"
            )
            start, end = reference["start_frame_index"], reference["end_frame_index"]
            if any(
                item["selected"]["kind"] == expected_kind
                and start <= item["anchor"]["frame_index"] < end
                for item in primary
            ):
                non_edit_hits.append(reference["annotation_id"])
                total_matches += 1
        asset_results.append(
            {
                "asset_id": row.asset_id,
                "split": row.split,
                "source_sha256": row.index.source_sha256,
                "reference_events": len(refs),
                "zero_event_reference": not refs,
                "reference_by_type": dict(Counter(item["boundary_type"] for item in refs)),
                "prediction_primary": len(primary),
                "hard_reference": len(hard_refs),
                "hard_matched": len(hard_matches),
                "hard_unmatched_reference": len(hard_refs) - len(matched_ref_ids),
                "hard_unmatched_prediction": len(hard_decisions) - len(hard_matches),
                "gradual_reference": len(gradual_refs),
                "gradual_matched": len(gradual_matches),
                "gradual_unmatched_reference": len(gradual_refs) - len(gradual_matches),
                "edited_predictions": edited,
                "non_edit_reference_matches": non_edit_hits,
            }
        )
    result: dict[str, Any] = {
        "schema_version": "coframe.phase03124-ai-reference-comparison/v1",
        "reference_kind": "AI_REVIEWED_REFERENCE",
        "human_ground_truth": "NOT_RUN",
        "natural_precision": "NOT_APPLICABLE",
        "natural_recall": "NOT_APPLICABLE",
        "natural_f1": "NOT_APPLICABLE",
        "reference_path": REFERENCE.relative_to(ROOT).as_posix(),
        "reference_events": total_refs,
        "AI_REFERENCE_EVENT_MATCH_RATE": total_matches / total_refs,
        "AI_REFERENCE_AGREEMENT": total_matches / total_refs,
        "AI_REFERENCE_UNMATCHED_PREDICTIONS": unmatched,
        "AI_REFERENCE_BOUNDARY_ERROR": {
            "hard_cut_tolerance_ms": 100,
            "status": "EXACT_PTS_COMPARISON",
            "values": [],
        },
        "assets": asset_results,
        "zero_event_assets": [
            item["asset_id"] for item in asset_results if item["zero_event_reference"]
        ],
        "note": (
            "Agreement with the owner-authorized AI reference is not natural accuracy. "
            "Unmatched predictions are disposition candidates, not proven false positives."
        ),
    }
    # Preserve boundary errors from a second pass over all hard matches.
    errors: list[float] = []
    for asset in asset_results:
        row = next(item for item in all_rows if item.asset_id == asset["asset_id"])
        decisions = _decisions(run_dir / "assets" / row.asset_id / "decisions.jsonl")
        primary = [item for item in decisions if item["continuation_of"] is None]
        hard_decisions = [item for item in primary if item["selected"]["kind"] == HARD]
        hard_refs = [
            item for item in by_asset.get(row.asset_id, []) if item["boundary_type"] == HARD
        ]
        pairs: list[tuple[Cut, Cut]] = match_cuts(
            [
                Cut(
                    str(index),
                    Fraction(int(item["anchor"]["relative_time_us"]), 1_000_000),
                )
                for index, item in enumerate(hard_decisions)
            ],
            [
                Cut(
                    str(index),
                    Fraction(
                        (int(item["pts"]) - row.index.first_pts) * item["time_base_num"],
                        item["time_base_den"],
                    ),
                )
                for index, item in enumerate(hard_refs)
            ],
            TOLERANCE,
        )
        errors.extend(float(abs(first.time - second.time) * 1000) for first, second in pairs)
    result["AI_REFERENCE_BOUNDARY_ERROR"]["values"] = errors
    write_json(run_dir / "ai-reference-comparison.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.output), indent=2))
