"""Compute shot-eval-v1.0.0 metrics from a verified v2 non-blind human seal."""

from __future__ import annotations

import argparse
import math
import random
from collections import defaultdict
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from statistics import mean, median
from typing import Any

from coframe_evaluation.shot_dataset.exact_matching import Candidate, match_candidates
from coframe_evaluation.shot_dataset.gt_scoring_inputs import (
    NEGATIVE_TYPES,
    Event,
    ScoringAsset,
    load_scoring_inputs,
)
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.viewer import GRADUAL_TYPES

HARD_TOLERANCES_MS = (50, 100, 250)
GRADUAL_THRESHOLDS = (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4))
BOOTSTRAP_SEED = 20261203
BOOTSTRAP_SAMPLES = 1000


def _rates(tp: int, fp: int, fn: int) -> dict[str, Any]:
    observed = tp + fn
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "status": "COMPUTED" if observed else "NOT_APPLICABLE",
        "precision": tp / (tp + fp) if observed and tp + fp else None,
        "recall": tp / observed if observed else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if observed else None,
    }


def _iou(left: Event, right: Event) -> Fraction:
    assert left.end_us is not None and right.end_us is not None
    overlap = max(0, min(left.end_us, right.end_us) - max(left.start_us, right.start_us))
    extent = max(left.end_us, right.end_us) - min(left.start_us, right.start_us)
    return Fraction(overlap, extent)


def _pairs(
    predicted: list[Event], reference: list[Event], *, limit: Fraction, gradual: bool
) -> tuple[list[tuple[Event, Event, Fraction]], list[Event], list[Event]]:
    predicted = sorted(predicted, key=lambda event: event.key)
    reference = sorted(reference, key=lambda event: event.key)
    candidates = []
    for i, left in enumerate(predicted):
        for j, right in enumerate(reference):
            cost = -_iou(left, right) if gradual else Fraction(abs(left.start_us - right.start_us))
            if cost <= limit:
                candidates.append(Candidate(i, j, cost))
    matches = match_candidates(len(predicted), len(reference), candidates)
    hit_left = {match.left for match in matches}
    hit_right = {match.right for match in matches}
    return (
        [(predicted[m.left], reference[m.right], m.cost) for m in matches],
        [event for i, event in enumerate(predicted) if i not in hit_left],
        [event for j, event in enumerate(reference) if j not in hit_right],
    )


def _duration(windows: list[Event]) -> int:
    covered_until = total = 0
    for window in sorted(windows, key=lambda item: item.start_us):
        assert window.end_us is not None
        total += max(0, window.end_us - max(window.start_us, covered_until))
        covered_until = max(covered_until, window.end_us)
    return total


def _negative_result(windows: list[Event], false_events: list[Event]) -> dict[str, Any]:
    def contains(window: Event, event: Event) -> bool:
        assert window.end_us is not None
        return window.start_us <= event.start_us < window.end_us

    duration = _duration(windows)
    false_count = sum(any(contains(w, event) for w in windows) for event in false_events)
    return {
        "window_count": len(windows),
        "windows_with_false_alarm": sum(any(contains(w, e) for e in false_events) for w in windows),
        "duration_us": duration,
        "fp": false_count,
        "fppm": false_count * 60_000_000 / duration if duration else None,
    }


def _score_asset(asset: ScoringAsset, predicted: list[Event]) -> dict[str, Any]:
    hard = [p for p in predicted if p.kind == "HARD_CUT"]
    hard_refs = [r for r in asset.reference if r.kind == "HARD_CUT"]
    gradual = [p for p in predicted if p.kind in GRADUAL_TYPES]
    gradual_refs = [r for r in asset.reference if r.kind in GRADUAL_TYPES]
    hard_stats = {}
    gradual_stats = {}
    for threshold in HARD_TOLERANCES_MS:
        pairs, extra, missed = _pairs(
            hard, hard_refs, limit=Fraction(threshold * 1000), gradual=False
        )
        hard_stats[str(threshold)] = {
            **_rates(len(pairs), len(extra), len(missed)),
            "errors_us": [int(cost) for _, _, cost in pairs],
            "false_positives": [asdict(event) for event in extra],
            "false_negatives": [asdict(event) for event in missed],
        }
    by_kind = {}
    for iou_limit in GRADUAL_THRESHOLDS:
        pairs, extra, missed = _pairs(gradual, gradual_refs, limit=-iou_limit, gradual=True)
        gradual_stats[str(float(iou_limit))] = {
            **_rates(len(pairs), len(extra), len(missed)),
            "matches": [
                {
                    "prediction": asdict(p),
                    "reference": asdict(r),
                    "iou": float(-cost),
                    "start_error_us": p.start_us - r.start_us,
                    "end_error_us": p.end_us - r.end_us,
                }
                for p, r, cost in pairs
                if p.end_us is not None and r.end_us is not None
            ],
            "false_positives": [asdict(event) for event in extra],
            "false_negatives": [asdict(event) for event in missed],
        }
        if iou_limit == Fraction(1, 2):
            for kind in sorted(GRADUAL_TYPES):
                tp = sum(p.kind == r.kind == kind for p, r, _ in pairs)
                by_kind[kind] = _rates(
                    tp,
                    sum(p.kind == kind for p in gradual) - tp,
                    sum(r.kind == kind for r in gradual_refs) - tp,
                )
    windows = [event for event in asset.reference if event.kind in NEGATIVE_TYPES]
    false_events = [
        Event(**row)
        for row in (hard_stats["100"]["false_positives"] + gradual_stats["0.5"]["false_positives"])
    ]
    return {
        "hard_cut": hard_stats,
        "gradual": gradual_stats,
        "gradual_by_kind": by_kind,
        "difficult_negative": {
            "overall": _negative_result(windows, false_events),
            "by_kind": {
                kind: _negative_result([w for w in windows if w.kind == kind], false_events)
                for kind in sorted(NEGATIVE_TYPES)
            },
        },
        "no_boundary_false_positives": len(false_events) if asset.no_boundary else 0,
        "uncertain_count": sum(p.kind == "UNCERTAIN" for p in predicted),
        "decision_count": len(predicted),
    }


def _totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return _rates(*(sum(row[k] for row in rows) for k in ("tp", "fp", "fn")))


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    hard = {}
    for tolerance in HARD_TOLERANCES_MS:
        parts = [row["hard_cut"][str(tolerance)] for row in rows]
        errors = sorted(error for part in parts for error in part["errors_us"])
        hard[str(tolerance)] = {
            **_totals(parts),
            "error_count": len(errors),
            "mean_error_us": mean(errors) if errors else None,
            "median_error_us": median(errors) if errors else None,
            "p95_error_us": errors[math.ceil(len(errors) * 0.95) - 1] if errors else None,
        }
    gradual = {}
    for threshold in GRADUAL_THRESHOLDS:
        key = str(float(threshold))
        parts = [row["gradual"][key] for row in rows]
        pairs = [match for part in parts for match in part["matches"]]
        gradual[key] = {
            **_totals(parts),
            "mean_iou": mean(match["iou"] for match in pairs) if pairs else None,
            "type_accuracy": (
                mean(match["prediction"]["kind"] == match["reference"]["kind"] for match in pairs)
                if pairs
                else None
            ),
            "mean_absolute_start_error_us": (
                mean(abs(match["start_error_us"]) for match in pairs) if pairs else None
            ),
            "mean_absolute_end_error_us": (
                mean(abs(match["end_error_us"]) for match in pairs) if pairs else None
            ),
        }
    negative = {}
    for kind in ["overall", *sorted(NEGATIVE_TYPES)]:
        parts = [
            row["difficult_negative"]["overall"]
            if kind == "overall"
            else row["difficult_negative"]["by_kind"][kind]
            for row in rows
        ]
        duration = sum(p["duration_us"] for p in parts)
        false_count = sum(p["fp"] for p in parts)
        windows = sum(p["window_count"] for p in parts)
        with_false_alarm = sum(p["windows_with_false_alarm"] for p in parts)
        negative[kind] = {
            "duration_us": duration,
            "fp": false_count,
            "fppm": false_count * 60_000_000 / duration if duration else None,
            "window_count": windows,
            "window_false_alarm_rate": with_false_alarm / windows if windows else None,
        }
    decisions = sum(row["decision_count"] for row in rows)
    uncertain = sum(row["uncertain_count"] for row in rows)
    return {
        "hard_cut": hard,
        "gradual": gradual,
        "gradual_by_kind": {
            kind: _totals([row["gradual_by_kind"][kind] for row in rows])
            for kind in sorted(GRADUAL_TYPES)
        },
        "difficult_negative": negative,
        "no_boundary_false_positives": sum(row["no_boundary_false_positives"] for row in rows),
        "decision_count": decisions,
        "uncertain_count": uncertain,
        "uncertain_rate": uncertain / decisions if decisions else None,
    }


def _group_statistics(groups: dict[str, dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for family, threshold in (("hard_cut", "100"), ("gradual", "0.5")):
        rows = [row[family][threshold] for _, row in sorted(groups.items())]
        macro = {
            name: mean(values)
            if (values := [r[name] for r in rows if r[name] is not None])
            else None
            for name in ("precision", "recall", "f1")
        }
        positive_groups = sum(bool(row["tp"] + row["fn"]) for row in rows)
        if positive_groups < 2:
            result[family] = {
                "macro": macro,
                "bootstrap_95_f1": None,
                "positive_groups": positive_groups,
                "interval_status": "INSUFFICIENT_POSITIVE_GROUPS",
            }
            continue
        rng = random.Random(BOOTSTRAP_SEED)  # noqa: S311 - deterministic statistical resampling
        scores = sorted(
            value
            for _ in range(BOOTSTRAP_SAMPLES)
            if (value := _totals(rng.choices(rows, k=len(rows)))["f1"]) is not None
        )
        result[family] = {
            "macro": macro,
            "positive_groups": positive_groups,
            "bootstrap_95_f1": [
                scores[math.floor((len(scores) - 1) * 0.025)],
                scores[math.ceil((len(scores) - 1) * 0.975)],
            ]
            if scores
            else None,
            "valid_bootstrap_draws": len(scores),
        }
    return result


def score_verified_assets(assets: list[ScoringAsset]) -> dict[str, Any]:
    """Pure scoring across the authorized inputs already checked by the load gate."""
    if any(asset.split not in {"train", "validation"} for asset in assets):
        raise ValueError("The GT-02 scoring entry point accepts only train and validation")
    reports = {}
    for split in ("train", "validation"):
        scored: list[dict[str, Any]] = []
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for asset in assets:
            if asset.split != split:
                continue
            record = {
                "asset_id": asset.asset_id,
                "source_group": asset.source_group,
                "sample_class": asset.sample_class,
                "source_sha256": asset.source_sha256,
                "frame_index_sha256": asset.frame_index_sha256,
                "duration_us": asset.duration_us,
                "source_time_base": asset.time_base.model_dump(),
                "no_boundary_observed": asset.no_boundary,
                "candidate": _score_asset(asset, asset.candidates),
                "final": _score_asset(asset, asset.final),
            }
            scored.append(record)
            groups[asset.source_group].append(record)
        stage_reports = {}
        for stage in ("candidate", "final"):
            by_group = {
                group: _aggregate([record[stage] for record in records])
                for group, records in sorted(groups.items())
            }
            stage_reports[stage] = {
                "micro": _aggregate([row[stage] for row in scored]),
                "by_source_group": by_group,
                "group_statistics": _group_statistics(by_group),
            }
        reports[split] = {
            "asset_count": len(scored),
            "source_group_count": len(groups),
            "assets": scored,
            **stage_reports,
        }
    return reports


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--seal", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--packet-a", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    run, prediction_sha256, assets = load_scoring_inputs(
        DatasetPaths.from_repo(args.repo_root),
        seal=args.seal,
        manifest_sha256=args.manifest_sha256,
        receipt=args.receipt,
        receipt_sha256=args.receipt_sha256,
        packet_a=args.packet_a,
        predictions=args.predictions,
    )
    write_json(
        args.output,
        {
            "schema_version": "coframe.phase031-gt-score/v1",
            "protocol_version": "shot-eval-v1.0.0",
            "method": run.method,
            "algorithm_version": run.algorithm_version,
            "config_sha256": run.config_sha256,
            "prediction_sha256": prediction_sha256,
            "dataset_version": run.dataset_version,
            "seal_manifest_sha256": args.manifest_sha256.lower(),
            "owner_receipt_sha256": args.receipt_sha256.lower(),
            "bootstrap_seed": BOOTSTRAP_SEED,
            "bootstrap_samples": BOOTSTRAP_SAMPLES,
            "splits": score_verified_assets(assets),
            "negative_fp_rule": (
                "Unmatched hard cut or gradual start in an observed half-open window"
            ),
            "negative_denominator_rule": "Union of observed difficult-negative time windows",
            "performance_metrics": "NOT_RUN_BY_OFFLINE_SCORER",
        },
        overwrite=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
