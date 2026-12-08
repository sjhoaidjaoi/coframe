"""Independent engineering metrics for CoKey result sets."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from cokey import CandidateCollection, CokeyResult


def summarize_result(
    collection: CandidateCollection,
    result: CokeyResult,
    *,
    elapsed_seconds: float,
) -> dict[str, Any]:
    shots = list(collection.shots)
    ordinary = [shot for shot in shots if shot.interval_kind == "SHOT"]
    by_shot: dict[str, list[Any]] = defaultdict(list)
    for keyframe in result.keyframes:
        by_shot[keyframe.shot_interval_id].append(keyframe)
    covered_shot_ids = {shot.interval_id for shot in ordinary if by_shot[shot.interval_id]}
    covered_rows = [
        max(
            by_shot[shot.interval_id],
            key=lambda row: row.representative_score,
        )
        for shot in ordinary
        if by_shot[shot.interval_id]
    ]
    selected_candidates = {
        (row.shot_interval_id, row.frame.frame_index) for row in result.keyframes
    }
    identity_valid = all(
        any(candidate.frame == row.frame for candidate in collection.by_shot[row.shot_interval_id])
        for row in result.keyframes
    )
    redundancy_values = [
        row.redundancy_evidence.maximum_selected_similarity
        for row in result.keyframes
        if row.redundancy_evidence.maximum_selected_similarity is not None
    ]
    quality_values = [
        row.provisional_quality.combined_score
        for row in result.keyframes
        if row.provisional_quality.combined_score is not None
    ]
    return {
        "state": result.state,
        "keyframe_count": len(result.keyframes),
        "ordinary_shot_count": len(ordinary),
        "covered_ordinary_shots": len(covered_shot_ids),
        "effective_shot_coverage": (len(covered_shot_ids) / len(ordinary) if ordinary else None),
        "uncovered_shot_count": len(result.uncovered_shots),
        "global_budget": result.global_budget,
        "budget_satisfied": len(result.keyframes) <= result.global_budget,
        "budget_utilization": (
            len(result.keyframes) / result.global_budget if result.global_budget else None
        ),
        "mean_time_coverage": (
            sum(row.coverage_evidence.shot_time_coverage for row in covered_rows)
            / len(covered_rows)
            if covered_rows
            else None
        ),
        "mean_content_coverage": (
            sum(row.coverage_evidence.shot_content_coverage for row in covered_rows)
            / len(covered_rows)
            if covered_rows
            else None
        ),
        "mean_visual_redundancy": (
            sum(redundancy_values) / len(redundancy_values) if redundancy_values else None
        ),
        "mean_provisional_quality": (
            sum(quality_values) / len(quality_values) if quality_values else None
        ),
        "transition_keyframes": sum(
            row.shot_interval_id
            in {shot.interval_id for shot in shots if shot.interval_kind == "TRANSITION"}
            for row in result.keyframes
        ),
        "candidate_count": result.candidate_frames,
        "peak_candidates_current_shot": result.peak_candidates_current_shot,
        "feature_cache_bytes_estimate": result.feature_cache_bytes_estimate,
        "algorithm_seconds": elapsed_seconds,
        "source_identity_valid": identity_valid,
        "rank_budget_valid": all(
            row.rank <= row.shot_budget <= result.global_budget for row in result.keyframes
        ),
        "selected_candidate_count": len(selected_candidates),
    }


def aggregate_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"asset_count": 0}
    weighted_fields = (
        "keyframe_count",
        "ordinary_shot_count",
        "covered_ordinary_shots",
        "uncovered_shot_count",
        "candidate_count",
        "transition_keyframes",
    )
    totals = {key: sum(int(row[key]) for row in rows) for key in weighted_fields}

    def mean_optional(name: str) -> float | None:
        values = [float(row[name]) for row in rows if row[name] is not None]
        return sum(values) / len(values) if values else None

    return {
        "asset_count": len(rows),
        **totals,
        "effective_shot_coverage": (
            totals["covered_ordinary_shots"] / totals["ordinary_shot_count"]
            if totals["ordinary_shot_count"]
            else None
        ),
        "budget_satisfied_all": all(bool(row["budget_satisfied"]) for row in rows),
        "mean_budget_utilization": mean_optional("budget_utilization"),
        "mean_time_coverage": mean_optional("mean_time_coverage"),
        "mean_content_coverage": mean_optional("mean_content_coverage"),
        "mean_visual_redundancy": mean_optional("mean_visual_redundancy"),
        "mean_provisional_quality": mean_optional("mean_provisional_quality"),
        "total_algorithm_seconds": sum(float(row["algorithm_seconds"]) for row in rows),
        "total_feature_cache_bytes_estimate": sum(
            int(row["feature_cache_bytes_estimate"]) for row in rows
        ),
        "max_feature_cache_bytes_estimate": max(
            int(row["feature_cache_bytes_estimate"]) for row in rows
        ),
        "max_peak_candidates_current_shot": max(
            int(row["peak_candidates_current_shot"]) for row in rows
        ),
        "source_identity_valid_all": all(bool(row["source_identity_valid"]) for row in rows),
        "rank_budget_valid_all": all(bool(row["rank_budget_valid"]) for row in rows),
        "selected_candidate_count": sum(int(row["selected_candidate_count"]) for row in rows),
    }


__all__ = ["aggregate_metrics", "summarize_result"]
