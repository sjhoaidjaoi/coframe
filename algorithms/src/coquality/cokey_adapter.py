"""Attach immutable formal CoQuality evidence to a new CoKey keyframe run."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace
from typing import Literal

from cokey import CandidateCollection, CoKey, CokeyConfig, CokeyResult, FormalQualityReference
from cokey.contracts import KeyframeQuality
from cokey.features import CandidateFeature
from coquality.contracts import CoQualityResult, InvalidInterval, QualityWindow, UncertaintyInterval

HARD_TECHNICAL_RISKS = frozenset({"BLACK_SCREEN"})
SOFT_REVIEW_RISKS = frozenset(
    {
        "BLUR_SUSPECTED",
        "MOTION_UNSTABLE",
        "FREEZE_SUSPECTED",
        "OCCLUSION_SUSPECTED",
        "OVER_EXPOSED",
        "UNDER_EXPOSED",
        "LOW_INFORMATION",
        "TRANSITION_RISK",
    }
)


def _window_at(windows: list[QualityWindow], time_us: int) -> QualityWindow | None:
    starts = [window.start_us for window in windows]
    position = bisect_right(starts, time_us) - 1
    if position < 0:
        return None
    window = windows[position]
    return window if window.start_us <= time_us < window.end_us else None


def _intervals_at(
    intervals: tuple[InvalidInterval, ...],
    *,
    shot_interval_id: str,
    time_us: int,
) -> tuple[InvalidInterval, ...]:
    return tuple(
        interval
        for interval in intervals
        if interval.shot_interval_id == shot_interval_id
        and interval.start_us <= time_us < interval.end_us
    )


def _uncertainty_at(
    intervals: tuple[UncertaintyInterval, ...],
    *,
    shot_interval_id: str,
    time_us: int,
) -> tuple[UncertaintyInterval, ...]:
    return tuple(
        interval
        for interval in intervals
        if interval.shot_interval_id == shot_interval_id
        and interval.start_us <= time_us < interval.end_us
    )


def apply_formal_quality(
    collection: CandidateCollection,
    quality: CoQualityResult,
) -> CandidateCollection:
    if quality.asset_id != "" and (
        quality.asset_id != collection.shots[0].asset_id
        or quality.source_sha256 != collection.shots[0].source_sha256
        or quality.source_stream_index != collection.shots[0].source_stream_index
    ):
        raise ValueError("CoQuality result source differs from the CoKey collection")
    by_shot: dict[str, tuple[CandidateFeature, ...]] = {}
    for shot in collection.shots:
        windows = [row for row in quality.windows if row.shot_interval_id == shot.interval_id]
        updated: list[CandidateFeature] = []
        for candidate in collection.by_shot[shot.interval_id]:
            frame_time_us = candidate.frame.relative_time_us
            window = _window_at(windows, frame_time_us)
            if window is None:
                updated.append(
                    replace(
                        candidate,
                        quality=KeyframeQuality(
                            state="UNKNOWN",
                            method_version="coframe.coquality/v0.1.1",
                        ),
                        valid=False,
                    )
                )
                continue
            components = window.components
            score = window.technical_quality_score
            final_risks = _intervals_at(
                quality.invalid_intervals,
                shot_interval_id=shot.interval_id,
                time_us=frame_time_us,
            )
            final_reasons = tuple(dict.fromkeys(interval.reason for interval in final_risks))
            hard_risk = bool(HARD_TECHNICAL_RISKS.intersection(final_reasons))
            soft_risk = bool(SOFT_REVIEW_RISKS.intersection(final_reasons))
            quality_uncertainty = _uncertainty_at(
                quality.uncertainty_intervals,
                shot_interval_id=shot.interval_id,
                time_us=frame_time_us,
            )
            selection_status: Literal[
                "RELIABLE_AVAILABLE",
                "RETAINED_WITH_RISK",
                "EVIDENCE_INSUFFICIENT",
            ]
            if score is None:
                selection_status = "EVIDENCE_INSUFFICIENT"
                selection_score = None
            elif hard_risk:
                selection_status = "RETAINED_WITH_RISK"
                selection_score = 0.0
            elif soft_risk:
                selection_status = "RETAINED_WITH_RISK"
                selection_score = score * 0.72
            else:
                selection_status = "RELIABLE_AVAILABLE"
                selection_score = score
            formal = FormalQualityReference(
                quality_window_id=window.quality_window_id,
                config_sha256=quality.config_sha256,
                state=(
                    window.state
                    if window.state in ("AVAILABLE", "PARTIAL", "UNKNOWN")
                    else "UNKNOWN"
                ),
                technical_quality_score=score,
                risk_flags=window.risk_flags,
                final_risk_reasons=final_reasons,
                invalid_interval_ids=tuple(
                    interval.invalid_interval_id for interval in final_risks
                ),
                risk_scope="FINAL_INTERVAL" if final_reasons else "NONE",
                selection_status=selection_status,
                quality_uncertainty_flags=tuple(
                    dict.fromkeys(
                        flag for interval in quality_uncertainty for flag in interval.reason_codes
                    )
                ),
                uncertainty_interval_ids=tuple(
                    interval.uncertainty_interval_id for interval in quality_uncertainty
                ),
                selection_quality_score=selection_score,
                window_start_us=window.start_us,
                window_end_us=window.end_us,
            )
            keyframe_quality = KeyframeQuality(
                state="FORMAL" if score is not None else "UNKNOWN",
                method_version="coframe.coquality/v0.1.1",
                blur_score=components["sharpness"].normalized,
                exposure_score=components["exposure"].normalized,
                validity_score=components["visual_information"].normalized,
                boundary_risk=(
                    1 - components["occlusion_safety"].normalized
                    if components["occlusion_safety"].normalized is not None
                    else None
                ),
                combined_score=selection_score,
            )
            updated.append(
                replace(
                    candidate,
                    quality=keyframe_quality,
                    formal_quality=formal,
                    valid=candidate.valid and not hard_risk and score is not None,
                )
            )
        by_shot[shot.interval_id] = tuple(updated)
    return CandidateCollection(
        shots=collection.shots,
        by_shot=by_shot,
        frames_processed=collection.frames_processed,
        peak_candidates_current_shot=collection.peak_candidates_current_shot,
        feature_cache_bytes_estimate=collection.feature_cache_bytes_estimate,
    )


def select_with_formal_quality(
    collection: CandidateCollection,
    quality: CoQualityResult,
    global_budget: int,
    config: CokeyConfig,
    *,
    method: Literal[
        "cokey",
        "midpoint",
        "uniform",
        "cluster",
        "quality",
        "cokey-fixed-1",
        "cokey-fixed-2",
        "cokey-no-quality",
        "cokey-no-diversity",
    ] = "cokey",
) -> CokeyResult:
    formal_collection = apply_formal_quality(collection, quality)
    return CoKey().select(formal_collection, global_budget, config, method=method)


__all__ = ["apply_formal_quality", "select_with_formal_quality"]
