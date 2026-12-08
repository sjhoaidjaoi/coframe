"""Independent train search and scoring for B4 evidence fusion."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from statistics import mean
from typing import Any

from shot_baselines.b4_evidence_fusion import B4Parameters
from shot_baselines.contracts import Detection, FrameIdentity

from .b1_evaluation import (
    NEGATIVE_KINDS,
    PROTOCOL_VERSION,
    TOLERANCES_MS,
    Counts,
    _aggregate_negative,
    _bootstrap,
    _checked_cuts,
    _read_index,
    _timing_errors,
    negative_window_metrics,
    read_development_reference,
)
from .b1_matching import Cut, match_cuts
from .b4_predictions import detections_by_asset, read_detections
from .inputs import Dataset
from .supplemental_scoring import AssetCoverage


@dataclass(frozen=True, slots=True)
class ReferenceSet:
    cuts: list[Cut]
    negative: list[Any]
    gradual: list[Any]
    identities: dict[str, FrameIdentity]


def original_references(dataset: Dataset, split: str) -> dict[str, ReferenceSet]:
    labels = read_development_reference(dataset)
    selected = dataset.select(frozenset({split}), allow_public=False)
    result = {}
    for asset_id in selected:
        _, frames = _read_index(dataset, asset_id)
        cuts, negative, gradual, identities = _checked_cuts(labels[asset_id], frames)
        result[asset_id] = ReferenceSet(cuts, negative, gradual, identities)
    return result


def _prediction_verification(predictions: list[Detection], frames: list[FrameIdentity]) -> None:
    seen = set()
    previous = -1
    for event in predictions:
        if (
            event.kind != "HARD_CUT"
            or event.detection_id in seen
            or not 0 < event.start.frame_index < len(frames)
            or event.start != frames[event.start.frame_index]
            or event.start.frame_index <= previous
        ):
            raise ValueError("B4 prediction does not map to one ordered source frame")
        seen.add(event.detection_id)
        previous = event.start.frame_index


def _match_rows(matches: list[tuple[Cut, Cut]]) -> list[dict[str, str]]:
    return [
        {
            "prediction_id": prediction.key,
            "reference_id": truth.key,
            "absolute_error_seconds_exact": str(abs(prediction.time - truth.time)),
        }
        for prediction, truth in matches
    ]


def _score_covered_asset(
    events: list[Detection], coverage: AssetCoverage, tolerance_ms: int
) -> dict[str, Any]:
    tolerance = Fraction(tolerance_ms, 1000)
    detected = [Cut(event.detection_id, event.start.source_time) for event in events]
    uncertain = {
        cut.key for cut in detected if any(window.covers(cut.time) for window in coverage.uncertain)
    }
    eligible = [cut for cut in detected if cut.key not in uncertain]
    matches = match_cuts(eligible, coverage.cuts, tolerance)
    matched = {cut.key for cut, _ in matches}
    missed = {cut.key for cut in coverage.cuts} - {cut.key for _, cut in matches}

    complete_matches = []
    complete_false_positives = set()
    complete_false_negatives = set()
    for window in coverage.complete:
        local_predictions = [cut for cut in eligible if window.covers(cut.time)]
        local_references = [cut for cut in coverage.cuts if window.covers(cut.time)]
        local_matches = match_cuts(local_predictions, local_references, tolerance)
        complete_matches.extend(local_matches)
        complete_false_positives.update(
            {cut.key for cut in local_predictions} - {cut.key for cut, _ in local_matches}
        )
        complete_false_negatives.update(
            {cut.key for cut in local_references} - {cut.key for _, cut in local_matches}
        )

    negative_hits = {
        cut.key for cut in eligible if any(window.covers(cut.time) for window in coverage.negative)
    }
    # Point recall and interval metrics use independent scopes. Audit each raw row
    # once using this priority while retaining every ID in its respective metric.
    scoped_matches = {cut.key for cut, _ in complete_matches}
    dispositions = {
        "MATCHED_KNOWN_POSITIVE": sorted(matched),
        "VERIFIED_NEGATIVE_WINDOW_FP": sorted(negative_hits - matched),
        "MATCHED_FULLY_ANNOTATED_INTERVAL": sorted(scoped_matches - negative_hits - matched),
        "FULLY_ANNOTATED_INTERVAL_FP": sorted(complete_false_positives - negative_hits - matched),
    }
    accounted = matched | negative_hits | scoped_matches | complete_false_positives
    ignored = {
        cut.key: ("UNCERTAIN_INTERVAL" if cut.key in uncertain else "UNANNOTATED_INTERVAL")
        for cut in detected
        if cut.key not in accounted
    }
    if any(
        reason == "UNANNOTATED_INTERVAL"
        and not any(window.covers(cut.time) for window in coverage.unannotated)
        for cut in detected
        if (reason := ignored.get(cut.key)) is not None
    ):
        raise ValueError("PREDICTION_OUTSIDE_DECLARED_SCORING_COVERAGE")
    counts = Counts(
        len(complete_matches), len(complete_false_positives), len(complete_false_negatives)
    )
    return {
        "known_positive_recall": {
            "tp": len(matches),
            "fn": len(missed),
            "reference_count": len(coverage.cuts),
            "recall": len(matches) / len(coverage.cuts) if coverage.cuts else None,
            "matches": _match_rows(matches),
            "false_negative_ids": sorted(missed),
        },
        "fully_annotated_intervals": {
            **_covered_metrics(counts, len(coverage.complete)),
            "matches": _match_rows(complete_matches),
            "false_positive_ids": sorted(complete_false_positives),
            "false_negative_ids": sorted(complete_false_negatives),
        },
        "verified_negative_window_false_positive_ids": sorted(negative_hits),
        "prediction_dispositions": dispositions,
        "ignored_predictions": ignored,
        "raw_prediction_count": len(detected),
    }


def _covered_metrics(counts: Counts, intervals: int) -> dict[str, Any]:
    if intervals:
        return {**counts.metrics(), "interval_count": intervals}
    return {
        "interval_count": 0,
        **dict.fromkeys(
            ("tp", "fp", "fn", "reference_count", "prediction_count", "precision", "recall", "f1")
        ),
        "precision_recall_f1_status": "NOT_APPLICABLE_NO_FULLY_ANNOTATED_INTERVAL",
    }


def score_covered_predictions(
    predictions: dict[str, list[Detection]],
    coverage: dict[str, AssetCoverage],
    frames: dict[str, list[FrameIdentity]],
) -> dict[str, Any]:
    if predictions.keys() != coverage.keys() or predictions.keys() != frames.keys():
        raise ValueError("Prediction and scoring coverage asset sets differ")
    assets: list[dict[str, Any]] = []
    negative_categories = sorted(
        {window.kind for item in coverage.values() for window in item.negative}
    )
    for asset_id, events in sorted(predictions.items()):
        _prediction_verification(events, frames[asset_id])
        reference = coverage[asset_id]
        detected = [Cut(event.detection_id, event.start.source_time) for event in events]
        assets.append(
            {
                "asset_id": asset_id,
                "source_group": reference.source_group,
                "participated_in_scoring": bool(
                    reference.cuts or reference.complete or reference.negative
                ),
                "processed_frames": len(frames[asset_id]),
                "detection_count": len(events),
                "tolerances": {
                    str(tolerance): _score_covered_asset(events, reference, tolerance)
                    for tolerance in TOLERANCES_MS
                },
                "verified_negative_windows": {
                    "all": negative_window_metrics(reference.negative, detected),
                    **{
                        kind: negative_window_metrics(
                            [window for window in reference.negative if window.kind == kind],
                            detected,
                        )
                        for kind in negative_categories
                    },
                },
            }
        )
    totals = {}
    for tolerance in TOLERANCES_MS:
        rows = [asset["tolerances"][str(tolerance)] for asset in assets]
        tp = sum(row["known_positive_recall"]["tp"] for row in rows)
        fn = sum(row["known_positive_recall"]["fn"] for row in rows)
        complete = [row["fully_annotated_intervals"] for row in rows]
        counts = sum(
            (Counts(row["tp"], row["fp"], row["fn"]) for row in complete if row["interval_count"]),
            Counts(0, 0, 0),
        )
        by_disposition: dict[str, int] = defaultdict(int)
        for row in rows:
            for disposition, prediction_ids in row["prediction_dispositions"].items():
                by_disposition[disposition] += len(prediction_ids)
            for reason in row["ignored_predictions"].values():
                by_disposition[reason] += 1
        raw = sum(row["raw_prediction_count"] for row in rows)
        if raw != sum(by_disposition.values()):
            raise ValueError("RAW_PREDICTION_ACCOUNTING_MISMATCH")
        totals[str(tolerance)] = {
            "known_positive_recall": {
                "tp": tp,
                "fn": fn,
                "reference_count": tp + fn,
                "recall": tp / (tp + fn) if tp + fn else None,
            },
            "fully_annotated_intervals": _covered_metrics(
                counts, sum(row["interval_count"] for row in complete)
            ),
            "raw_prediction_count": raw,
            "prediction_disposition_counts": dict(sorted(by_disposition.items())),
        }
    return {
        "main_tolerance_ms": 100,
        "tolerances": totals,
        "verified_negative_windows": {
            kind: _aggregate_negative(asset["verified_negative_windows"][kind] for asset in assets)
            for kind in ("all", *negative_categories)
        },
        "assets": assets,
    }


def score_predictions(
    *,
    dataset_id: str,
    partition: str,
    predictions: dict[str, list[Detection]],
    references: dict[str, ReferenceSet],
    frames: dict[str, list[FrameIdentity]],
    source_groups: dict[str, str],
    timing_by_asset: dict[str, float],
    seed: int,
) -> dict[str, Any]:
    if partition not in {"train", "validation"}:
        raise ValueError("Original train/validation only; supplemental scoring requires coverage")
    if predictions.keys() != references.keys() or predictions.keys() != frames.keys():
        raise ValueError("Prediction and reference coverage differ")
    assets = []
    grouped: dict[int, dict[str, Counts]] = {
        tolerance: defaultdict(lambda: Counts(0, 0, 0)) for tolerance in TOLERANCES_MS
    }
    errors: dict[int, list[Fraction]] = {tolerance: [] for tolerance in TOLERANCES_MS}
    for asset_id in sorted(predictions):
        events = predictions[asset_id]
        asset_frames = frames[asset_id]
        _prediction_verification(events, asset_frames)
        reference = references[asset_id]
        detected = [Cut(event.detection_id, event.start.source_time) for event in events]
        asset_result: dict[str, Any] = {
            "asset_id": asset_id,
            "source_group": source_groups[asset_id],
            "processed_frames": len(asset_frames),
            "detection_count": len(events),
            "reference_hard_cut_count": len(reference.cuts),
            "difficult_negative_window_count": len(reference.negative),
            "gradual_reference_count": len(reference.gradual),
            "timing_seconds": timing_by_asset.get(asset_id),
            "tolerances": {},
        }
        for tolerance in TOLERANCES_MS:
            matches = match_cuts(detected, reference.cuts, Fraction(tolerance, 1000))
            false_positive_ids = {cut.key for cut in detected} - {cut.key for cut, _ in matches}
            false_negative_ids = {cut.key for cut in reference.cuts} - {
                cut.key for _, cut in matches
            }
            counts = Counts(len(matches), len(false_positive_ids), len(false_negative_ids))
            residuals = [abs(prediction.time - truth.time) for prediction, truth in matches]
            grouped[tolerance][source_groups[asset_id]] += counts
            errors[tolerance].extend(residuals)
            asset_result["tolerances"][str(tolerance)] = {
                **counts.metrics(),
                **_timing_errors(residuals),
                "matches": [
                    {
                        "prediction_id": prediction.key,
                        "reference_id": truth.key,
                        "absolute_error_seconds_exact": str(abs(prediction.time - truth.time)),
                    }
                    for prediction, truth in matches
                ],
                "false_positive_ids": sorted(false_positive_ids),
                "false_negative_ids": sorted(false_negative_ids),
            }
        false_positive_ids_at_100 = asset_result["tolerances"]["100"]["false_positive_ids"]
        unmatched = [cut for cut in detected if cut.key in false_positive_ids_at_100]
        asset_result["difficult_negative"] = {
            "all": negative_window_metrics(reference.negative, unmatched),
            **{
                kind: negative_window_metrics(
                    [window for window in reference.negative if window.kind == kind], unmatched
                )
                for kind in sorted(NEGATIVE_KINDS)
            },
        }
        asset_result["failure_examples"] = {
            "false_positive_frames": [
                {
                    "frame_index": event.start.frame_index,
                    "pts": str(event.start.pts),
                    "source_time_us": event.start.source_time_us,
                    "score": event.score,
                }
                for event in events
                if event.detection_id in asset_result["tolerances"]["100"]["false_positive_ids"]
            ],
            "false_negative_frames": [
                reference.identities[key].model_dump(mode="json")
                for key in asset_result["tolerances"]["100"]["false_negative_ids"]
                if key in reference.identities
            ],
        }
        assets.append(asset_result)
    by_tolerance = {}
    for tolerance, by_group in grouped.items():
        group_metrics = {key: counts.metrics() for key, counts in sorted(by_group.items())}
        macro = {}
        for metric in ("precision", "recall", "f1"):
            values = [
                value for row in group_metrics.values() if isinstance(value := row[metric], float)
            ]
            macro[metric] = mean(values) if values else None
            macro[f"{metric}_defined_groups"] = len(values)
        total = sum(by_group.values(), Counts(0, 0, 0))
        by_tolerance[str(tolerance)] = {
            **total.metrics(),
            **_timing_errors(errors[tolerance]),
            "source_groups": group_metrics,
            "macro_source_group": macro,
            "bootstrap": _bootstrap(by_group, seed),
        }
    return {
        "schema_version": "coframe.b4-hard-cut-evaluation/v1",
        "dataset_id": dataset_id,
        "partition": partition,
        "protocol_version": PROTOCOL_VERSION,
        "main_tolerance_ms": 100,
        "hard_cut": by_tolerance,
        "difficult_negative_at_100_ms": {
            kind: _aggregate_negative(asset["difficult_negative"][kind] for asset in assets)
            for kind in ("all", *sorted(NEGATIVE_KINDS))
        },
        "assets": assets,
    }


def search_original_train(
    dataset: Dataset,
    predictions_by_detector: dict[str, dict[str, list[Detection]]],
    grid: Iterable[B4Parameters],
) -> list[dict[str, Any]]:
    references = original_references(dataset, "train")
    all_assets = sorted(references)
    frames = {asset_id: list(_read_index(dataset, asset_id)[1]) for asset_id in all_assets}
    groups = {asset_id: dataset.memberships[asset_id].source_group for asset_id in all_assets}
    rows = []
    for parameters in grid:
        predictions = {}
        for asset_id in all_assets:
            candidates = [
                event
                for detector in ("b1", "b2", "b3")
                for event in predictions_by_detector[detector][asset_id]
            ]
            from shot_baselines.b4_evidence_fusion import fuse_asset

            predictions[asset_id] = fuse_asset(candidates, parameters.as_parameters())
        scored = score_predictions(
            dataset_id="phase-03-1-0-20261203",
            partition="train",
            predictions=predictions,
            references=references,
            frames=frames,
            source_groups=groups,
            timing_by_asset={},
            seed=dataset.seed,
        )
        rows.append(
            {
                "candidate_id": f"v{parameters.vote_threshold}-"
                f"t{parameters.alignment_tolerance_us // 1000:03d}-"
                f"{parameters.representative_strategy}-"
                f"d{parameters.doublet_suppression_max_frames}",
                "parameters": parameters.as_parameters(),
                "config_sha256": parameters.sha256,
                "hard_cut": scored["hard_cut"],
                "difficult_negative_at_100_ms": scored["difficult_negative_at_100_ms"],
            }
        )
    return rows


def read_existing_detector_rows(
    paths: dict[str, Path], asset_ids: Iterable[str]
) -> dict[str, dict[str, list[Detection]]]:
    return {
        detector: detections_by_asset(read_detections(path), asset_ids)
        for detector, path in paths.items()
    }
