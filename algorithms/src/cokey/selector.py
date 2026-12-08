"""Deterministic budgeted representative selection over exact source frames."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

import numpy as np

from coframe_contracts.time import TimeBase, ticks_to_us
from cokey.contracts import (
    BudgetInformation,
    CokeyConfig,
    CokeyResult,
    CokeyShot,
    CoverageEvidence,
    Keyframe,
    KeyframeQuality,
    RedundancyEvidence,
    SelectionReason,
    UncoveredShot,
)
from cokey.features import (
    CandidateFeature,
    extract_candidate,
    similarity_matrix,
    temporal_weights,
    visual_complexity,
)
from shot_baselines.contracts import FrameSample

SelectionMethod = Literal[
    "cokey",
    "midpoint",
    "uniform",
    "cluster",
    "quality",
    "cokey-fixed-1",
    "cokey-fixed-2",
    "cokey-no-quality",
    "cokey-no-diversity",
]
ALGORITHM_VERSION = "coframe.cokey/v0.1.1"


class CokeyCancelled(RuntimeError):
    """Raised when the caller cancels a streaming extraction."""


@dataclass(frozen=True, slots=True)
class CandidateCollection:
    shots: tuple[CokeyShot, ...]
    by_shot: dict[str, tuple[CandidateFeature, ...]]
    frames_processed: int
    peak_candidates_current_shot: int
    feature_cache_bytes_estimate: int


@dataclass(frozen=True, slots=True)
class _ShotSelection:
    keyframes: tuple[Keyframe, ...]
    uncovered: UncoveredShot | None


def validate_shots(shots: list[CokeyShot]) -> None:
    if not shots:
        return
    first = shots[0]
    identity = (
        first.asset_id,
        first.source_sha256,
        first.source_stream_index,
        first.time_base_num,
        first.time_base_den,
        first.detector_version,
        first.detector_config_sha256,
    )
    interval_ids = [shot.interval_id for shot in shots]
    if len(interval_ids) != len(set(interval_ids)):
        raise ValueError("CoKey shot interval IDs must be unique")
    if any(
        (
            shot.asset_id,
            shot.source_sha256,
            shot.source_stream_index,
            shot.time_base_num,
            shot.time_base_den,
            shot.detector_version,
            shot.detector_config_sha256,
        )
        != identity
        for shot in shots
    ):
        raise ValueError(
            "CoKey shots must share one exact source stream, time base and detector identity"
        )
    if first.start_frame_index != 0:
        raise ValueError("CoKey requires a complete frame partition starting at frame 0")
    time_base = TimeBase(first.time_base_num, first.time_base_den)
    for left, right in pairwise(shots):
        if (
            right.start_frame_index != left.end_frame_index_exclusive
            or right.start_relative_time_us != left.end_relative_time_us
            or right.start_pts != left.end_pts
        ):
            raise ValueError("CoKey shots are not a contiguous, non-overlapping partition")
    for shot in shots:
        expected_start_us = ticks_to_us(shot.start_pts, time_base) - ticks_to_us(
            first.start_pts, time_base
        )
        expected_end_us = (
            ticks_to_us(shot.end_pts, time_base) - ticks_to_us(first.start_pts, time_base)
            if shot.end_pts is not None
            else None
        )
        if shot.start_relative_time_us != expected_start_us:
            raise ValueError("CoKey shot start time is inconsistent with its source PTS")
        if expected_end_us is not None and shot.end_relative_time_us != expected_end_us:
            raise ValueError("CoKey shot end time is inconsistent with its source PTS")


def _candidate_targets(shot: CokeyShot, config: CokeyConfig) -> list[int]:
    start = shot.start_relative_time_us
    end = shot.end_relative_time_us
    if shot.interval_kind == "SHOT":
        guard = min(config.boundary_guard_ms * 1000, max(0, (end - start) // 4))
        core_start = start + guard
        core_end = end - guard
    else:
        core_start, core_end = start, end
    if core_end <= core_start:
        center = (start + end) // 2
        return [center]
    duration_ms = (core_end - core_start) / 1000
    desired = min(
        config.candidate_limit_per_shot,
        max(1, math.ceil(duration_ms / config.candidate_grid_ms) + 1),
    )
    if desired == 1:
        return [(core_start + core_end) // 2]
    span = core_end - core_start - 1
    return sorted({core_start + round(span * index / (desired - 1)) for index in range(desired)})[
        : config.candidate_limit_per_shot
    ]


class CoKey:
    """Select representative real frames without retaining decoded pixels."""

    def collect(
        self,
        samples: Iterable[FrameSample],
        shots: list[CokeyShot],
        config: CokeyConfig,
        *,
        cancel: Callable[[], bool] | None = None,
    ) -> CandidateCollection:
        validate_shots(shots)
        if not shots:
            return CandidateCollection((), {}, 0, 0, 0)
        targets = {shot.interval_id: _candidate_targets(shot, config) for shot in shots}
        target_positions = {shot.interval_id: 0 for shot in shots}
        features: dict[str, list[CandidateFeature]] = {shot.interval_id: [] for shot in shots}
        pending: dict[str, FrameSample | None] = {shot.interval_id: None for shot in shots}
        shot_index = 0
        previous_frame_index: int | None = None
        frames_processed = 0
        peak = 0
        source = (shots[0].asset_id, shots[0].source_sha256, shots[0].source_stream_index)
        expected_first_pts: int | None = None
        expected_time_base: tuple[int, int] | None = None
        previous_pts: int | None = None
        final_sample: FrameSample | None = None

        def commit(sample: FrameSample, shot: CokeyShot) -> None:
            rows = features[shot.interval_id]
            if rows and rows[-1].frame.frame_index == sample.metadata.identity.frame_index:
                return
            if sample.metadata.identity.asset_id != shot.asset_id:
                raise ValueError("CoKey candidate asset identity differs from its interval")
            if sample.metadata.identity.source_sha256 != shot.source_sha256:
                raise ValueError("CoKey candidate source digest differs from its interval")
            if sample.metadata.identity.source_stream_index != shot.source_stream_index:
                raise ValueError("CoKey candidate stream differs from its interval")
            rows.append(extract_candidate(sample, shot))

        def flush_pending(shot: CokeyShot) -> None:
            nonlocal peak
            selected = pending[shot.interval_id]
            if selected is not None and target_positions[shot.interval_id] < len(
                targets[shot.interval_id]
            ):
                commit(selected, shot)
                target_positions[shot.interval_id] = len(targets[shot.interval_id])
                pending[shot.interval_id] = None
            peak = max(peak, len(features[shot.interval_id]))

        for sample in samples:
            if not isinstance(sample, FrameSample):
                raise TypeError("CoKey input stream must yield FrameSample values")
            if cancel is not None and cancel():
                raise CokeyCancelled("CoKey extraction cancelled")
            frame = sample.metadata.identity
            if expected_first_pts is None:
                expected_first_pts = frame.first_pts
                expected_time_base = (frame.time_base_num, frame.time_base_den)
            if frame.first_pts != expected_first_pts:
                raise ValueError("CoKey input changed first PTS while streaming")
            if (frame.time_base_num, frame.time_base_den) != expected_time_base:
                raise ValueError("CoKey input changed time base while streaming")
            if previous_frame_index is None:
                if frame.frame_index != 0:
                    raise ValueError("CoKey input must begin at display frame 0")
                if (
                    frame.pts != shots[0].start_pts
                    or frame.first_pts != shots[0].start_pts
                    or frame.time_base_num != shots[0].time_base_num
                    or frame.time_base_den != shots[0].time_base_den
                ):
                    raise ValueError("CoKey first frame does not match the declared partition")
            elif frame.frame_index != previous_frame_index + 1:
                raise ValueError("CoKey input frames must be contiguous")
            if previous_pts is not None and frame.pts <= previous_pts:
                raise ValueError("CoKey input frame PTS must strictly increase")
            previous_frame_index = frame.frame_index
            previous_pts = frame.pts
            final_sample = sample
            if frame.relative_time_us < 0:
                raise ValueError("CoKey input has negative relative time")
            if (frame.asset_id, frame.source_sha256, frame.source_stream_index) != source:
                raise ValueError("CoKey input changed source identity while streaming")
            frames_processed += 1
            while (
                shot_index < len(shots)
                and frame.frame_index >= shots[shot_index].end_frame_index_exclusive
            ):
                flush_pending(shots[shot_index])
                shot_index += 1
            if shot_index >= len(shots):
                raise ValueError("CoKey input contains frames beyond the declared shot partition")
            shot = shots[shot_index]
            if frame.frame_index < shot.start_frame_index:
                continue
            if frame.frame_index == shot.start_frame_index and (
                frame.pts != shot.start_pts
                or frame.time_base_num != shot.time_base_num
                or frame.time_base_den != shot.time_base_den
            ):
                raise ValueError("CoKey shot start does not match the exact source frame")
            shot_targets = targets[shot.interval_id]
            position = target_positions[shot.interval_id]
            if position >= len(shot_targets):
                continue
            target = shot_targets[position]
            if frame.relative_time_us <= target:
                pending[shot.interval_id] = sample
                continue
            selected = pending[shot.interval_id] or sample
            commit(selected, shot)
            while position < len(shot_targets) and shot_targets[position] <= frame.relative_time_us:
                position += 1
            target_positions[shot.interval_id] = position
            pending[shot.interval_id] = (
                sample
                if position < len(shot_targets) and frame.relative_time_us <= shot_targets[position]
                else None
            )
            peak = max(peak, len(features[shot.interval_id]))
        if previous_frame_index is None:
            raise ValueError("CoKey input stream was empty")
        last = shots[-1]
        if previous_frame_index + 1 < last.end_frame_index_exclusive:
            raise ValueError(
                f"CoKey input ended before the declared shot range: "
                f"{previous_frame_index + 1} < {last.end_frame_index_exclusive}"
            )
        if previous_frame_index + 1 > last.end_frame_index_exclusive:
            raise ValueError("CoKey input exceeds the trusted final display-frame index")
        if last.end_pts is not None:
            if previous_pts is None or previous_pts >= last.end_pts:
                raise ValueError("CoKey EOF PTS is inconsistent with the trusted source index")
            if (
                final_sample is not None
                and final_sample.metadata.identity.duration_pts is not None
                and final_sample.metadata.identity.pts + final_sample.metadata.identity.duration_pts
                != last.end_pts
            ):
                raise ValueError("CoKey EOF PTS contradicts the final trusted frame duration")
        for shot in shots[shot_index:]:
            flush_pending(shot)
        by_shot = {shot.interval_id: tuple(features[shot.interval_id]) for shot in shots}
        cache_bytes = sum(
            candidate.estimate_bytes for rows in by_shot.values() for candidate in rows
        )
        return CandidateCollection(
            tuple(shots),
            by_shot,
            frames_processed,
            peak,
            cache_bytes,
        )

    def run(
        self,
        samples: Iterable[FrameSample],
        shots: list[CokeyShot],
        global_budget: int,
        config: CokeyConfig,
        *,
        method: SelectionMethod = "cokey",
        cancel: Callable[[], bool] | None = None,
    ) -> CokeyResult:
        collection = self.collect(samples, shots, config, cancel=cancel)
        return self.select(collection, global_budget, config, method=method)

    def select(
        self,
        collection: CandidateCollection,
        global_budget: int,
        config: CokeyConfig,
        *,
        method: SelectionMethod = "cokey",
    ) -> CokeyResult:
        if global_budget < 0:
            raise ValueError("Global keyframe budget must be non-negative")
        shots = list(collection.shots)
        if not shots:
            return CokeyResult(
                state="FAILED",
                selection_method=method,
                config_sha256=config.sha256,
                asset_id="",
                source_sha256="0" * 64,
                source_stream_index=0,
                global_budget=global_budget,
                keyframes=(),
                uncovered_shots=(),
                candidate_frames=0,
                frames_processed=collection.frames_processed,
                peak_candidates_current_shot=collection.peak_candidates_current_shot,
                feature_cache_bytes_estimate=collection.feature_cache_bytes_estimate,
                reason="NO_SHOT_SEGMENTS",
            )
        first = shots[0]
        ordinary = [shot for shot in shots if shot.interval_kind == "SHOT"]
        if not ordinary:
            transition_uncovered = tuple(
                UncoveredShot(
                    shot_interval_id=shot.interval_id,
                    reason="NO_ORDINARY_SHOT_SEGMENT",
                    detail="Input contains transition evidence but no ordinary SHOT interval",
                    uncertainty_flags=shot.uncertainty_flags,
                )
                for shot in shots
            )
            return CokeyResult(
                state="UNKNOWN",
                selection_method=method,
                config_sha256=config.sha256,
                asset_id=first.asset_id,
                source_sha256=first.source_sha256,
                source_stream_index=first.source_stream_index,
                global_budget=global_budget,
                keyframes=(),
                uncovered_shots=transition_uncovered,
                candidate_frames=sum(len(rows) for rows in collection.by_shot.values()),
                frames_processed=collection.frames_processed,
                peak_candidates_current_shot=collection.peak_candidates_current_shot,
                feature_cache_bytes_estimate=collection.feature_cache_bytes_estimate,
                reason="NO_ORDINARY_SHOT_SEGMENT",
            )
        demand, matrices, weights, complexity = self._demand(
            shots, collection.by_shot, config, method
        )
        allocations = self._allocate(shots, demand, complexity, global_budget)
        output: list[Keyframe] = []
        uncovered: list[UncoveredShot] = []
        used = 0
        for shot in shots:
            allocated = allocations[shot.interval_id]
            rows = list(collection.by_shot[shot.interval_id])
            if allocated <= 0:
                valid = self._valid_indices(rows, config)
                uncovered.append(
                    UncoveredShot(
                        shot_interval_id=shot.interval_id,
                        reason=(
                            "GLOBAL_BUDGET_ZERO"
                            if global_budget == 0
                            else ("NO_VALID_CANDIDATE" if not valid else "GLOBAL_BUDGET_EXHAUSTED")
                        ),
                        detail=(
                            "No bounded candidate passed validity checks"
                            if global_budget > 0 and not valid
                            else "No global keyframe budget remains for this interval"
                        ),
                        uncertainty_flags=shot.uncertainty_flags,
                    )
                )
                continue
            selection = self._select_shot(
                shot,
                rows,
                matrices[shot.interval_id],
                weights[shot.interval_id],
                min(allocated, config.keyframe_max_per_shot),
                global_budget,
                used,
                config,
                method,
            )
            output.extend(selection.keyframes)
            used += len(selection.keyframes)
            if selection.uncovered is not None:
                uncovered.append(selection.uncovered)
        materialized = tuple(output)
        state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "FAILED"]
        if not materialized:
            state = "PARTIAL" if global_budget >= 0 else "FAILED"
        elif uncovered:
            state = "PARTIAL"
        else:
            state = "AVAILABLE"
        return CokeyResult(
            state=state,
            selection_method=method,
            config_sha256=config.sha256,
            asset_id=first.asset_id,
            source_sha256=first.source_sha256,
            source_stream_index=first.source_stream_index,
            global_budget=global_budget,
            keyframes=materialized,
            uncovered_shots=tuple(uncovered),
            candidate_frames=sum(len(rows) for rows in collection.by_shot.values()),
            frames_processed=collection.frames_processed,
            peak_candidates_current_shot=collection.peak_candidates_current_shot,
            feature_cache_bytes_estimate=collection.feature_cache_bytes_estimate,
            reason=None,
        )

    def _demand(
        self,
        shots: list[CokeyShot],
        by_shot: dict[str, tuple[CandidateFeature, ...]],
        config: CokeyConfig,
        method: SelectionMethod,
    ) -> tuple[
        dict[str, int],
        dict[str, np.ndarray],
        dict[str, np.ndarray],
        dict[str, float],
    ]:
        demand: dict[str, int] = {}
        matrices: dict[str, np.ndarray] = {}
        weights: dict[str, np.ndarray] = {}
        complexity: dict[str, float] = {}
        for shot in shots:
            candidates = list(by_shot[shot.interval_id])
            matrix = similarity_matrix(candidates, config.similarity_scale)
            matrices[shot.interval_id] = matrix
            weights[shot.interval_id] = temporal_weights(candidates, shot)
            complexity[shot.interval_id] = visual_complexity(candidates, matrix)
            if method == "cokey-fixed-1":
                desired = 1
            elif method == "cokey-fixed-2":
                desired = 2
            elif not config.adaptive_budget and config.fixed_budget is not None:
                desired = config.fixed_budget
            else:
                duration_seconds = (
                    shot.end_relative_time_us - shot.start_relative_time_us
                ) / 1_000_000
                desired = config.keyframe_min_per_shot + int(
                    duration_seconds // config.seconds_per_extra_keyframe
                )
                if complexity[shot.interval_id] >= config.complexity_threshold:
                    desired += 1
            valid_count = len(self._valid_indices(candidates, config))
            desired = max(
                0,
                min(
                    config.keyframe_max_per_shot,
                    desired,
                    valid_count,
                ),
            )
            if valid_count == 0:
                desired = 0
            demand[shot.interval_id] = desired
        return demand, matrices, weights, complexity

    @staticmethod
    def _valid_indices(candidates: list[CandidateFeature], config: CokeyConfig) -> list[int]:
        return [
            index
            for index, candidate in enumerate(candidates)
            if candidate.valid
            and (
                candidate.quality is None
                or candidate.quality.combined_score is None
                or candidate.quality.combined_score >= config.minimum_valid_quality
            )
        ]

    @staticmethod
    def _allocate(
        shots: list[CokeyShot],
        demand: dict[str, int],
        complexity: dict[str, float],
        global_budget: int,
    ) -> dict[str, int]:
        allocation = {shot.interval_id: 0 for shot in shots}
        eligible = [shot for shot in shots if demand[shot.interval_id] > 0]
        if global_budget <= 0 or not eligible:
            return allocation
        priority = {
            shot.interval_id: (
                shot.interval_kind == "SHOT",
                (shot.end_relative_time_us - shot.start_relative_time_us)
                * (0.5 + complexity[shot.interval_id]),
            )
            for shot in eligible
        }
        ordered = sorted(
            eligible,
            key=lambda shot: (
                not priority[shot.interval_id][0],
                -priority[shot.interval_id][1],
                shot.start_frame_index,
                shot.interval_id,
            ),
        )
        remaining = global_budget
        for shot in ordered:
            if remaining <= 0:
                break
            allocation[shot.interval_id] = 1
            remaining -= 1
        while remaining > 0:
            progressed = False
            for shot in ordered:
                if remaining <= 0:
                    break
                if allocation[shot.interval_id] < demand[shot.interval_id]:
                    allocation[shot.interval_id] += 1
                    remaining -= 1
                    progressed = True
            if not progressed:
                break
        return allocation

    def _select_shot(
        self,
        shot: CokeyShot,
        candidates: list[CandidateFeature],
        matrix: np.ndarray,
        time_weights: np.ndarray,
        budget: int,
        global_budget: int,
        global_offset: int,
        config: CokeyConfig,
        method: SelectionMethod,
    ) -> _ShotSelection:
        valid_indices = self._valid_indices(candidates, config)
        if not valid_indices:
            return _ShotSelection(
                (),
                UncoveredShot(
                    shot_interval_id=shot.interval_id,
                    reason="NO_VALID_CANDIDATE",
                    detail="All bounded candidates failed provisional validity",
                    uncertainty_flags=shot.uncertainty_flags,
                ),
            )
        if method == "midpoint":
            chosen = [
                min(
                    valid_indices,
                    key=lambda index: (
                        abs(candidates[index].relative_position - 0.5),
                        candidates[index].frame.relative_time_us,
                        candidates[index].frame.frame_index,
                    ),
                )
            ]
        elif method == "uniform":
            chosen = self._uniform_indices(candidates, valid_indices, budget)
        elif method == "cluster":
            chosen = self._cluster_indices(candidates, valid_indices, budget)
        elif method == "quality":
            chosen = sorted(
                valid_indices,
                key=lambda index: (
                    -self._quality(candidates[index]),
                    candidates[index].frame.relative_time_us,
                    candidates[index].frame.frame_index,
                ),
            )[:budget]
        else:
            chosen = self._greedy_indices(
                shot,
                candidates,
                valid_indices,
                matrix,
                time_weights,
                budget,
                config,
                method,
            )
        chosen = sorted(
            set(chosen),
            key=lambda index: (
                candidates[index].frame.relative_time_us,
                candidates[index].frame.frame_index,
            ),
        )[:budget]
        keyframes = []
        for rank, index in enumerate(chosen, start=1):
            keyframes.append(
                self._keyframe(
                    shot,
                    candidates,
                    chosen,
                    index,
                    matrix,
                    time_weights,
                    rank,
                    budget,
                    global_budget,
                    global_offset + rank,
                    config,
                    method,
                )
            )
        return _ShotSelection(tuple(keyframes), None)

    @staticmethod
    def _uniform_indices(
        candidates: list[CandidateFeature],
        valid_indices: list[int],
        budget: int,
    ) -> list[int]:
        if budget <= 1 or len(valid_indices) <= budget:
            return valid_indices[:budget] if budget == 1 else valid_indices
        selected = []
        for position in np.linspace(0.0, 1.0, budget):
            selected.append(
                min(
                    valid_indices,
                    key=lambda index: (
                        abs(candidates[index].relative_position - float(position)),
                        candidates[index].frame.relative_time_us,
                        candidates[index].frame.frame_index,
                    ),
                )
            )
        return sorted(set(selected))

    @staticmethod
    def _cluster_indices(
        candidates: list[CandidateFeature],
        valid_indices: list[int],
        budget: int,
    ) -> list[int]:
        if len(valid_indices) <= budget:
            return valid_indices
        vectors = np.stack(
            [candidates[index].grey.astype(np.float32).reshape(-1) / 255 for index in valid_indices]
        )
        centers = vectors[np.linspace(0, len(vectors) - 1, budget, dtype=np.intp)].copy()
        assignment = np.full(len(vectors), -1, dtype=np.intp)
        for _ in range(20):
            distances = ((vectors[:, None, :] - centers[None, :, :]) ** 2).mean(axis=2)
            current = np.argmin(distances, axis=1)
            if np.array_equal(assignment, current):
                break
            assignment = current
            for cluster in range(budget):
                members = vectors[assignment == cluster]
                if members.size:
                    centers[cluster] = members.mean(axis=0)
        chosen = []
        for center in centers:
            chosen.append(
                min(
                    valid_indices,
                    key=lambda item: (
                        float(np.mean((vectors[valid_indices.index(item)] - center) ** 2)),
                        candidates[item].frame.relative_time_us,
                        candidates[item].frame.frame_index,
                    ),
                )
            )
        for index in valid_indices:
            if len(set(chosen)) >= budget:
                break
            chosen.append(index)
        return sorted(set(chosen))[:budget]

    def _greedy_indices(
        self,
        shot: CokeyShot,
        candidates: list[CandidateFeature],
        valid_indices: list[int],
        matrix: np.ndarray,
        time_weights: np.ndarray,
        budget: int,
        config: CokeyConfig,
        method: SelectionMethod,
    ) -> list[int]:
        quality_available = all(
            candidate.quality is not None
            and candidate.quality.state == "PROVISIONAL"
            and candidate.quality.combined_score is not None
            for candidate in candidates
        )
        use_quality = config.quality_enabled and method != "cokey-no-quality" and quality_available
        use_diversity = config.diversity_enabled and method != "cokey-no-diversity"
        if len(valid_indices) > 1:
            off_diagonal = matrix[np.ix_(valid_indices, valid_indices)]
            upper = off_diagonal[np.triu_indices(len(valid_indices), 1)]
            if upper.size and float(upper.min()) >= 0.999:
                return [min(valid_indices, key=lambda index: candidates[index].frame.frame_index)]
        coverage = np.zeros(len(candidates), dtype=np.float32)
        selected: list[int] = []
        separations = config.minimum_keyframe_separation_ms * 1000
        for _ in range(budget):
            remaining = [
                index
                for index in valid_indices
                if index not in selected
                and (
                    not selected
                    or separations <= 0
                    or all(
                        abs(
                            candidates[index].frame.relative_time_us
                            - candidates[other].frame.relative_time_us
                        )
                        >= separations
                        for other in selected
                    )
                )
            ]
            if not remaining:
                remaining = [index for index in valid_indices if index not in selected]
            if not remaining:
                break
            best_score = -math.inf
            best_index: int | None = None
            for index in remaining:
                candidate_coverage = matrix[index]
                coverage_gain = float(
                    (time_weights * np.maximum(candidate_coverage - coverage, 0)).sum()
                    / max(float(time_weights.sum()), 1e-8)
                )
                quality = self._quality(candidates[index]) if use_quality else 0.0
                redundancy = max(
                    (float(matrix[index, other]) for other in selected),
                    default=0.0,
                )
                diversity = 1 - redundancy
                if selected:
                    nearest_time = min(
                        abs(
                            candidates[index].frame.relative_time_us
                            - candidates[other].frame.relative_time_us
                        )
                        for other in selected
                    )
                    time_gain = min(1.0, nearest_time / max(separations, 1))
                else:
                    time_gain = max(
                        time_weights[index],
                        candidates[index].relative_position,
                    )
                weights = np.asarray(
                    [
                        config.coverage_weight,
                        config.quality_weight if use_quality else 0.0,
                        config.time_weight,
                        config.redundancy_weight if use_diversity else 0.0,
                    ],
                    dtype=np.float32,
                )
                terms = np.asarray(
                    [
                        coverage_gain,
                        quality,
                        time_gain,
                        max(0.0, diversity - 0.65),
                    ],
                    dtype=np.float32,
                )
                score = float((weights * terms).sum() / weights.sum())
                tie = (
                    score,
                    -candidates[index].frame.relative_time_us,
                    -candidates[index].frame.frame_index,
                )
                if tie > (
                    best_score,
                    -candidates[best_index].frame.relative_time_us
                    if best_index is not None
                    else -(2**63),
                    -candidates[best_index].frame.frame_index
                    if best_index is not None
                    else -(2**63),
                ):
                    best_score, best_index = score, index
            if best_index is None:
                break
            selected.append(best_index)
            coverage = np.maximum(coverage, matrix[best_index])
        if not selected and valid_indices:
            selected = sorted(
                valid_indices,
                key=lambda index: (
                    -self._quality(candidates[index]),
                    candidates[index].frame.relative_time_us,
                ),
            )[:1]
        return selected

    @staticmethod
    def _quality(candidate: CandidateFeature) -> float:
        if candidate.quality is None or candidate.quality.combined_score is None:
            return 0.0
        return candidate.quality.combined_score

    def _keyframe(
        self,
        shot: CokeyShot,
        candidates: list[CandidateFeature],
        selected: list[int],
        index: int,
        matrix: np.ndarray,
        time_weights: np.ndarray,
        rank: int,
        shot_budget: int,
        global_budget: int,
        global_used: int,
        config: CokeyConfig,
        method: SelectionMethod,
    ) -> Keyframe:
        coverage = np.max(matrix[selected], axis=0)
        content_coverage = float(
            (time_weights * coverage).sum() / max(float(time_weights.sum()), 1e-8)
        )
        candidate = candidates[index]
        shot_duration = shot.end_relative_time_us - shot.start_relative_time_us
        radius_us = max(
            config.candidate_grid_ms * 1000,
            shot_duration // max(2 * len(selected), 1),
        )
        intervals = sorted(
            (
                max(
                    shot.start_relative_time_us,
                    candidates[other].frame.relative_time_us - radius_us,
                ),
                min(
                    shot.end_relative_time_us, candidates[other].frame.relative_time_us + radius_us
                ),
            )
            for other in selected
        )
        covered = 0
        cursor = shot.start_relative_time_us
        for start, end in intervals:
            covered += max(0, end - max(start, cursor))
            cursor = max(cursor, end)
        similarities = [float(matrix[index, other]) for other in selected if other != index]
        reasons: list[SelectionReason] = []
        if len(selected) > 1:
            reasons.append("CONTENT_COVERAGE_GAIN")
            reasons.append("DIVERSITY_GAIN")
        if rank > 1:
            reasons.append("TEMPORAL_SPREAD")
        if self._quality(candidate) >= 0.5:
            reasons.append("PROVISIONAL_QUALITY")
        if shot.interval_kind == "TRANSITION":
            reasons.append("TRANSITION_MIDPOINT")
        if shot_duration < 200_000:
            reasons.append("SHORT_INTERVAL_CENTER")
        if not reasons:
            reasons.append("FALLBACK_BEST_AVAILABLE")
        quality = candidate.quality or KeyframeQuality(state="UNKNOWN")
        frame_payload = candidate.frame.model_dump_json()
        keyframe_id = hashlib.sha256(
            (
                f"{ALGORITHM_VERSION}:{config.sha256}:{shot.interval_id}:{frame_payload}:"
                f"{candidate.formal_quality.model_dump_json() if candidate.formal_quality else ''}"
            ).encode()
        ).hexdigest()
        return Keyframe(
            keyframe_id=keyframe_id,
            shot_interval_id=shot.interval_id,
            frame=candidate.frame,
            rank=rank,
            shot_budget=shot_budget,
            config_sha256=config.sha256,
            selection_reason=tuple(reasons),
            representative_score=float(
                np.clip(
                    0.6 * content_coverage
                    + 0.25 * self._quality(candidate)
                    + 0.15 * (1 - max(similarities, default=0.0)),
                    0,
                    1,
                )
            ),
            coverage_evidence=CoverageEvidence(
                shot_content_coverage=float(np.clip(content_coverage, 0, 1)),
                shot_time_coverage=float(np.clip(covered / shot_duration, 0, 1)),
                candidate_count=len(candidates),
                selected_time_us=candidate.frame.relative_time_us,
                shot_duration_us=shot_duration,
                normalized_position=candidate.relative_position,
            ),
            redundancy_evidence=RedundancyEvidence(
                maximum_selected_similarity=max(similarities) if similarities else None,
                mean_selected_similarity=(float(np.mean(similarities)) if similarities else None),
                minimum_selected_time_gap_us=(
                    min(
                        abs(
                            candidate.frame.relative_time_us
                            - candidates[other].frame.relative_time_us
                        )
                        for other in selected
                        if other != index
                    )
                    if similarities
                    else None
                ),
            ),
            provisional_quality=quality,
            formal_quality=candidate.formal_quality,
            budget_information=BudgetInformation(
                per_shot_budget=shot_budget,
                selected_rank=rank,
                global_budget=global_budget,
                global_keyframes_used=global_used,
            ),
            uncertainty_flags=shot.uncertainty_flags,
        )


__all__ = [
    "CandidateCollection",
    "CoKey",
    "CokeyCancelled",
    "SelectionMethod",
    "validate_shots",
]
