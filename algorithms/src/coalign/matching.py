"""Bounded local audio and visual evidence for CoAlign."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from statistics import median

from coalign.contracts import CoAlignConfig, EvidencePoint, PairEvidence
from coaudio import AudioFeatureConfig, AudioFingerprintObject, match_fingerprints
from cosense.contracts import SemanticFeature, VisualFeature, embedding_similarity
from cosense.visual import VisualConfig, compare_visual


def _pair(
    left: str,
    right: str,
    *,
    status: str,
    evidence: list[EvidencePoint],
    score: float,
    reasons: Iterable[str] = (),
    modalities: Iterable[str] = (),
    offset_us: int | None = None,
    uncertainty_us: int | None = None,
) -> PairEvidence:
    canonical = sorted((left, right))
    flipped = canonical[0] != left
    rows = tuple(
        row.model_copy(
            update={
                "left_time_us": row.right_time_us if flipped else row.left_time_us,
                "right_time_us": row.left_time_us if flipped else row.right_time_us,
            }
        )
        for row in sorted(
            evidence,
            key=lambda item: (
                item.right_time_us if flipped else item.left_time_us,
                item.kind,
            ),
        )
    )
    if offset_us is not None and flipped:
        offset_us = -offset_us
    if rows:
        support = len(rows)
        times = sorted(row.left_time_us for row in rows)
        span = max(times) - min(times)
        clusters = len({time_us // 1_000_000 for time_us in times})
    else:
        support, span, clusters = 0, 0, 0
    return PairEvidence(
        asset_a_id=canonical[0],
        asset_b_id=canonical[1],
        status=status,  # type: ignore[arg-type]
        offset_us=offset_us,
        uncertainty_us=uncertainty_us,
        score_raw=max(0.0, min(1.0, score)),
        evidence=rows,
        support_count=support,
        time_span_us=span,
        time_cluster_count=clusters,
        corroborating_modalities=tuple(sorted(set(modalities))),
        reasons=tuple(sorted(set(reasons))),
    )


def match_audio_evidence(
    left_id: str,
    right_id: str,
    left: AudioFingerprintObject | None,
    right: AudioFingerprintObject | None,
    config: CoAlignConfig,
    *,
    audio_config: AudioFeatureConfig | None = None,
    check_cancel: Callable[[], None] | None = None,
) -> PairEvidence:
    if left is None or right is None:
        return _pair(
            left_id,
            right_id,
            status="FEATURE_UNAVAILABLE",
            evidence=[],
            score=0,
            reasons=("AUDIO_FINGERPRINT_UNAVAILABLE",),
        )
    feature_config = audio_config or AudioFeatureConfig()
    diagnostics = match_fingerprints(left, right, feature_config, check_cancel=check_cancel)
    if diagnostics.state != "MATCHED" or diagnostics.selected_offset_us is None:
        status = "AMBIGUOUS" if diagnostics.state == "AMBIGUOUS" else "NO_MATCH"
        return _pair(
            left_id,
            right_id,
            status=status,
            evidence=[],
            score=0,
            reasons=diagnostics.ambiguities or (diagnostics.reason_code,),
        )
    selected = diagnostics.selected_offset_us
    radius = max(feature_config.match_bin_us // 2, config.translation_uncertainty_floor_us)
    right_by_hash: dict[str, list[object]] = defaultdict(list)
    for row in right.entries:
        right_by_hash[row.hash_value].append(row)
    points: list[EvidencePoint] = []
    anchors: set[tuple[str, int, str, int]] = set()
    comparisons = 0
    limit = min(feature_config.maximum_hash_comparisons, config.max_evidence_per_pair * 20)
    for left_row in left.entries:
        for right_row in right_by_hash.get(left_row.hash_value, ()):
            comparisons += 1
            if comparisons > limit:
                break
            if check_cancel and comparisons % 512 == 0:
                check_cancel()
            offset = right_row.anchor_time_us - left_row.anchor_time_us  # type: ignore[attr-defined]
            if abs(offset - selected) > radius:
                continue
            anchor = (
                left_row.clock_run_id,
                int(left_row.anchor_sample_index),
                right_row.clock_run_id,  # type: ignore[attr-defined]
                int(right_row.anchor_sample_index),  # type: ignore[attr-defined]
            )
            if anchor in anchors:
                continue
            anchors.add(anchor)
            weight = min(left_row.reliability_score, right_row.reliability_score)  # type: ignore[attr-defined]
            points.append(
                EvidencePoint(
                    kind="AUDIO_HASH",
                    left_time_us=left_row.anchor_time_us,
                    right_time_us=right_row.anchor_time_us,  # type: ignore[attr-defined]
                    weight=weight,
                    score_raw=weight,
                    producer_version="coframe.coaudio/v0.1.1",
                    detail={
                        "fingerprint_id": left_row.fingerprint_id,
                        "hash_value": left_row.hash_value,
                    },
                )
            )
            if len(points) >= config.max_evidence_per_pair:
                break
        if len(points) >= config.max_evidence_per_pair:
            break
    candidate = diagnostics.candidates[0]
    return _pair(
        left_id,
        right_id,
        status="OFFSET_ONLY",
        evidence=points,
        score=candidate.reliability_score,
        offset_us=-selected,
        uncertainty_us=max(
            config.translation_uncertainty_floor_us,
            candidate.effective_overlap_us // max(candidate.vote_count, 1),
        ),
        reasons=("AUDIO_ANCHOR_REQUIRES_MODAL_CORROBORATION",),
    )


def match_visual_evidence(
    left_id: str,
    right_id: str,
    left: tuple[VisualFeature, ...],
    right: tuple[VisualFeature, ...],
    config: CoAlignConfig,
    *,
    visual_config: VisualConfig,
    check_cancel: Callable[[], None] | None = None,
) -> PairEvidence:
    if not left or not right:
        return _pair(
            left_id,
            right_id,
            status="FEATURE_UNAVAILABLE",
            evidence=[],
            score=0,
            reasons=("VISUAL_FEATURES_UNAVAILABLE",),
        )
    candidates: list[tuple[EvidencePoint, int]] = []
    seen_pairs: set[tuple[str, str]] = set()
    comparisons = 0
    comparison_limit = max(
        config.max_evidence_per_pair * 20,
        config.visual_min_time_points * 20,
    )
    budget_exhausted = False
    for left_row in left:
        for right_row in right:
            comparisons += 1
            if comparisons > comparison_limit:
                budget_exhausted = True
                break
            if check_cancel:
                check_cancel()
            match = compare_visual(left_row, right_row, visual_config)
            if (
                match.kind not in {"NEAR_DUPLICATE", "POSSIBLE_SHARED_CONTENT"}
                or match.geometry_inliers < visual_config.inlier_minimum
            ):
                continue
            key = (match.left_keyframe_id, match.right_keyframe_id)
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            base_weight = min(
                1.0,
                (match.rank_score + min(1.0, match.geometry_inliers / 30)) / 2,
            )
            risk_flags = set(left_row.uncertainty) | set(right_row.uncertainty)
            quality_factor = 0.55 if risk_flags else 1.0
            point = EvidencePoint(
                kind="VISUAL_GEOMETRY",
                left_time_us=left_row.frame.relative_time_us,
                right_time_us=right_row.frame.relative_time_us,
                weight=max(1e-6, min(1.0, base_weight * quality_factor)),
                score_raw=match.rank_score,
                producer_version="coframe.cosense/v0.1",
                detail={
                    "left_keyframe_id": left_row.keyframe_id,
                    "right_keyframe_id": right_row.keyframe_id,
                    "geometry_inliers": match.geometry_inliers,
                    "projected_overlap": match.projected_overlap,
                    "quality_risk_flags": sorted(risk_flags),
                },
            )
            candidates.append((point, match.geometry_inliers))
            if len(candidates) >= config.max_evidence_per_pair:
                budget_exhausted = True
                break
        if budget_exhausted:
            break
    if budget_exhausted:
        points = [point for point, _inliers in candidates]
        return _pair(
            left_id,
            right_id,
            status="AMBIGUOUS",
            evidence=points,
            score=max((point.score_raw for point in points), default=0),
            reasons=("COMPARISON_BUDGET_EXHAUSTED",),
            modalities=("VISUAL_GEOMETRY",) if points else (),
        )
    # Keep the strongest independent correspondence for each source/target time.
    by_times: dict[tuple[int, int], tuple[EvidencePoint, int]] = {}
    for point, geometry_count in candidates:
        times = (point.left_time_us, point.right_time_us)
        previous = by_times.get(times)
        if previous is None or (geometry_count, point.weight) > (
            previous[1],
            previous[0].weight,
        ):
            by_times[times] = (point, geometry_count)
    points = [point for point, _inliers in by_times.values()]
    strong = [
        point
        for point in points
        if point.weight >= config.minimum_exact_evidence_weight
    ]
    if len(strong) < config.visual_min_time_points:
        return _pair(
            left_id,
            right_id,
            status="EVENT_ONLY" if strong else "NO_MATCH",
            evidence=strong,
            score=max((row.score_raw for row in strong), default=0),
            reasons=(
                "INSUFFICIENT_MINIMUM_WEIGHT_VISUAL_TIME_POINTS",
            ),
            modalities=("VISUAL_GEOMETRY",) if strong else (),
        )
    with_offsets = [(point, point.canonical_delta_us) for point in strong]
    center = round(median(delta for _point, delta in with_offsets))
    agreed = [
        (point, delta)
        for point, delta in with_offsets
        if abs(delta - center) <= config.visual_agreement_tolerance_us
    ]
    # Different cameras may have arbitrary origin offsets but their relative
    # correspondence must remain monotone. Repeated static backgrounds commonly
    # violate this even when several local descriptors match.
    ordered = sorted(agreed, key=lambda item: item[0].left_time_us)
    one_to_one: list[tuple[EvidencePoint, int]] = []
    seen_left: set[int] = set()
    seen_right: set[int] = set()
    last_right: int | None = None
    for point, point_delta in ordered:
        if (
            point.left_time_us in seen_left
            or point.right_time_us in seen_right
            or (last_right is not None and point.right_time_us < last_right)
        ):
            continue
        one_to_one.append((point, point_delta))
        seen_left.add(point.left_time_us)
        seen_right.add(point.right_time_us)
        last_right = point.right_time_us
    inliers = [point for point, _delta in one_to_one]
    left_times = sorted(row.left_time_us for row in inliers)
    independent = min(
        len({row.left_time_us for row in inliers}),
        len({row.right_time_us for row in inliers}),
    )
    span = left_times[-1] - left_times[0] if left_times else 0
    clusters = len({value // 1_000_000 for value in left_times})
    if (
        independent < config.visual_min_time_points
        or span < config.visual_min_time_span_us
        or clusters < 3
    ):
        return _pair(
            left_id,
            right_id,
            status="AMBIGUOUS",
            evidence=inliers,
            score=max((row.score_raw for row in inliers), default=0),
            reasons=("VISUAL_TIME_SUPPORT_INSUFFICIENT_OR_CONFLICTING",),
            modalities=("VISUAL_GEOMETRY",),
        )
    uncertainty = max(
        config.translation_uncertainty_floor_us,
        round(median([abs(row.canonical_delta_us - center) for row in inliers])),
    )
    return _pair(
        left_id,
        right_id,
        status="DRIFT_INSUFFICIENT",
        evidence=inliers,
        score=sum(row.weight * row.score_raw for row in inliers) / len(inliers),
        offset_us=center,
        uncertainty_us=uncertainty,
        reasons=("VISUAL_ANCHOR_REQUIRES_GLOBAL_GATE",),
        modalities=("VISUAL_GEOMETRY",),
    )


def semantic_event_evidence(
    left_id: str,
    right_id: str,
    left: tuple[SemanticFeature, ...],
    right: tuple[SemanticFeature, ...],
    config: CoAlignConfig,
) -> PairEvidence:
    scores: list[float] = []
    for left_row in left:
        if left_row.state not in {"AVAILABLE", "PARTIAL"}:
            continue
        for right_row in right:
            if right_row.state not in {"AVAILABLE", "PARTIAL"}:
                continue
            try:
                scores.append(embedding_similarity(left_row, right_row))
            except ValueError:
                continue
    best = max(scores, default=-1.0)
    if best < config.event_only_semantic_threshold:
        return _pair(
            left_id,
            right_id,
            status="NO_MATCH",
            evidence=[],
            score=max(0.0, best),
            reasons=("NO_EVENT_LEVEL_SEMANTIC_SUPPORT",),
        )
    return _pair(
        left_id,
        right_id,
        status="EVENT_ONLY",
        evidence=[],
        score=best,
        reasons=("SEMANTIC_SIMILARITY_IS_NOT_TIMING_EVIDENCE",),
        modalities=("SEMANTIC",),
    )


def fuse_pair(
    audio: PairEvidence | None,
    visual: PairEvidence | None,
    semantic: PairEvidence | None,
    *,
    config: CoAlignConfig | None = None,
) -> PairEvidence:
    resolved = config or CoAlignConfig()
    timing = [row for row in (audio, visual) if row and row.offset_us is not None]
    if not timing:
        if semantic and semantic.status == "EVENT_ONLY":
            return semantic
        rows = [row for row in (audio, visual) if row and row.status == "AMBIGUOUS"]
        return rows[0] if rows else (semantic or audio or visual)  # type: ignore[return-value]
    anchor = max(
        timing,
        key=lambda row: (row.score_raw, row.support_count, len(row.corroborating_modalities)),
    )
    modalities = {modality for row in timing for modality in row.corroborating_modalities}
    evidence = [point for row in timing for point in row.evidence]
    reasons = {reason for row in timing for reason in row.reasons}
    if audio and visual and audio.offset_us is not None and visual.offset_us is not None:
        agreement = abs(audio.offset_us - visual.offset_us)
        if agreement <= resolved.audio_visual_agreement_us:
            modalities.update({"AUDIO_HASH", "VISUAL_GEOMETRY"})
            reasons.discard("AUDIO_ANCHOR_REQUIRES_MODAL_CORROBORATION")
            exact_gate = all(
                min(
                    len(
                        {
                            point.left_time_us
                            for point in row.evidence
                            if point.weight >= resolved.minimum_exact_evidence_weight
                        }
                    ),
                    len(
                        {
                            point.right_time_us
                            for point in row.evidence
                            if point.weight >= resolved.minimum_exact_evidence_weight
                        }
                    ),
                )
                >= resolved.minimum_exact_independent_points
                and not any(
                    reason == "COMPARISON_BUDGET_EXHAUSTED" for reason in row.reasons
                )
                for row in (audio, visual)
            )
            status = "EXACT_SYNC" if exact_gate else "OFFSET_ONLY"
            if not exact_gate:
                reasons.add("EXACT_EVIDENCE_GATE_INSUFFICIENT")
        else:
            return _pair(
                anchor.asset_a_id,
                anchor.asset_b_id,
                status="AMBIGUOUS",
                evidence=evidence,
                score=min(audio.score_raw, visual.score_raw),
                reasons=("AUDIO_VISUAL_OFFSET_CONFLICT",),
                modalities=modalities,
            )
    else:
        status = "OFFSET_ONLY"
    return _pair(
        anchor.asset_a_id,
        anchor.asset_b_id,
        status=status,
        evidence=evidence,
        score=min(1.0, sum(row.score_raw for row in timing) / len(timing)),
        offset_us=anchor.offset_us,
        uncertainty_us=max(
            config_value
            for config_value in (
                anchor.uncertainty_us or 20_000,
                *(row.uncertainty_us or 20_000 for row in timing),
            )
        ),
        reasons=reasons,
        modalities=modalities,
    )


__all__ = [
    "fuse_pair",
    "match_audio_evidence",
    "match_visual_evidence",
    "semantic_event_evidence",
]
