"""Independent local offset evidence over verified PCM anchor identities."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from fractions import Fraction
from statistics import median

from coaudio.contracts import (
    ALGORITHM_VERSION,
    AudioFeatureConfig,
    AudioFingerprintObject,
    AudioMatchCandidate,
    AudioMatchDiagnostics,
    FingerprintEntry,
    MatchState,
)

Anchor = tuple[str, int]
Interval = tuple[int, int]
Vote = tuple[FingerprintEntry, FingerprintEntry]
MAX_COMPARISONS = 1_000_000


def _anchor(row: FingerprintEntry) -> Anchor:
    return row.clock_run_id, int(row.anchor_sample_index)


def _pairs_independent(votes: dict[tuple[Anchor, Anchor], Vote], center: int) -> list[Vote]:
    """Take a deterministic one-to-one subset, favoring the bin center."""

    left_seen: set[Anchor] = set()
    right_seen: set[Anchor] = set()
    chosen: list[Vote] = []
    for (left_id, right_id), pair in sorted(
        votes.items(),
        key=lambda item: (
            abs(item[1][1].anchor_time_us - item[1][0].anchor_time_us - center),
            item[0],
        ),
    ):
        if left_id not in left_seen and right_id not in right_seen:
            chosen.append(pair)
            left_seen.add(left_id)
            right_seen.add(right_id)
    return chosen


def _merge(intervals: list[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(merged[-1][1], end)
        else:
            merged.append((start, end))
    return merged


def _intersect(left: list[Interval], right: list[Interval]) -> list[Interval]:
    intervals: list[Interval] = []
    i = j = 0
    while i < len(left) and j < len(right):
        start, end = max(left[i][0], right[j][0]), min(left[i][1], right[j][1])
        if start < end:
            intervals.append((start, end))
        if left[i][1] <= right[j][1]:
            i += 1
        else:
            j += 1
    return intervals


def _duration(ranges: list[Interval]) -> int:
    return sum(end - start for start, end in ranges)


def _candidate(
    pairs: list[Vote],
    left_ranges: list[Interval],
    right_ranges: list[Interval],
    config: AudioFeatureConfig,
    total_votes: int,
) -> AudioMatchCandidate:
    offset = round(
        median([Fraction(right.anchor_time_us - left.anchor_time_us) for left, right in pairs])
    )
    theoretical = _intersect(left_ranges, [(a - offset, b - offset) for a, b in right_ranges])
    radius = config.window_samples * 1_000_000 // (2 * config.rate_hz)
    local_support = _merge(
        [
            (
                max(left.anchor_time_us, right.anchor_time_us - offset) - radius,
                min(left.anchor_time_us, right.anchor_time_us - offset) + radius,
            )
            for left, right in pairs
        ]
    )
    overlap = _duration(theoretical)
    support = _duration(_intersect(theoretical, local_support))
    coverage = support / overlap if overlap else 0.0
    votes = len(pairs)
    share = votes / total_votes
    return AudioMatchCandidate(
        offset_us=offset,
        vote_count=votes,
        vote_share=share,
        unique_anchor_count=votes,
        unique_left_anchor_count=len({_anchor(left) for left, _ in pairs}),
        unique_right_anchor_count=len({_anchor(right) for _, right in pairs}),
        effective_overlap_us=support,
        theoretical_overlap_us=overlap,
        matched_support_us=support,
        time_coverage=coverage,
        reliability_score=(
            0.45 * min(1.0, votes / config.match_min_votes)
            + 0.30 * min(1.0, coverage / max(config.match_min_time_coverage * 5, 1e-8))
            + 0.25 * min(1.0, share * 2)
        ),
    )


def match_fingerprints(
    left: AudioFingerprintObject,
    right: AudioFingerprintObject,
    config: AudioFeatureConfig,
    *,
    check_cancel: Callable[[], None] | None = None,
) -> AudioMatchDiagnostics:
    def finish(
        state: MatchState,
        reason: str,
        *,
        candidates: tuple[AudioMatchCandidate, ...] = (),
        margin: float | None = None,
        ambiguities: tuple[str, ...] = (),
        comparisons: int = 0,
    ) -> AudioMatchDiagnostics:
        return AudioMatchDiagnostics(
            config_sha256=config.sha256,
            left_asset_id=left.asset_id,
            right_asset_id=right.asset_id,
            left_fingerprint_id=left.fingerprint_object_id,
            right_fingerprint_id=right.fingerprint_object_id,
            state=state,
            reason_code=reason,
            selected_offset_us=candidates[0].offset_us if state == "MATCHED" else None,
            candidates=candidates,
            main_secondary_margin=margin,
            ambiguities=ambiguities,
            experimental=not config.ambiguity_rejection_enabled,
            comparisons=comparisons,
        )

    if left.config_sha256 != config.sha256 or right.config_sha256 != config.sha256:
        return finish("INCOMPATIBLE", "FINGERPRINT_CONFIG_MISMATCH")
    if any(
        item.schema_version != "coframe.audio-fingerprint/v2"
        or item.algorithm_version != ALGORITHM_VERSION
        for item in (left, right)
    ):
        return finish("INCOMPATIBLE", "FINGERPRINT_VERSION_REANALYSIS_REQUIRED")
    if any(item.state != "AVAILABLE" or not item.entries for item in (left, right)):
        return finish("NO_FINGERPRINT", "NO_AVAILABLE_FINGERPRINT")
    if not left.trusted_ranges or not right.trusted_ranges:
        return finish("NO_FINGERPRINT", "NO_TRUSTED_PCM_TIME")

    left_by_hash: dict[str, list[FingerprintEntry]] = defaultdict(list)
    right_by_hash: dict[str, list[FingerprintEntry]] = defaultdict(list)
    for row in left.entries:
        left_by_hash[row.hash_value].append(row)
    for row in right.entries:
        right_by_hash[row.hash_value].append(row)

    bins: dict[int, dict[tuple[Anchor, Anchor], Vote]] = defaultdict(dict)
    comparisons = 0
    limit = min(config.maximum_hash_comparisons, MAX_COMPARISONS)
    bin_us = config.match_bin_us
    limit_reached = False
    for hash_value in sorted(left_by_hash.keys() & right_by_hash.keys()):
        for left_row in left_by_hash[hash_value]:
            for right_row in right_by_hash[hash_value]:
                if comparisons == limit:
                    limit_reached = True
                    break
                if check_cancel is not None and comparisons % 512 == 0:
                    check_cancel()
                comparisons += 1
                offset = right_row.anchor_time_us - left_row.anchor_time_us
                bins[(offset + bin_us // 2) // bin_us].setdefault(
                    (_anchor(left_row), _anchor(right_row)), (left_row, right_row)
                )
            if limit_reached:
                break
        if limit_reached:
            break

    if not bins:
        return finish("NO_MATCH", "NO_COMMON_HASH", comparisons=comparisons)
    ranked_pairs = []
    for index, votes in bins.items():
        if check_cancel is not None:
            check_cancel()
        ranked_pairs.append((index, _pairs_independent(votes, index * bin_us)))
    ranked_pairs.sort(key=lambda item: (-len(item[1]), item[0]))
    total_votes = sum(len(pairs) for _, pairs in ranked_pairs)
    candidates = [
        _candidate(
            pairs, list(left.trusted_ranges), list(right.trusted_ranges), config, total_votes
        )
        for _, pairs in ranked_pairs[:8]
    ]
    candidates.sort(key=lambda row: (-row.vote_count, -row.time_coverage, row.offset_us))
    main = candidates[0]
    secondary = candidates[1] if len(candidates) > 1 else None
    margin = 1.0 if secondary is None else 1.0 - secondary.vote_count / main.vote_count
    ambiguities = []
    if limit_reached:
        ambiguities.append("HASH_COMPARISON_LIMIT_REACHED")
    if main.vote_count < config.match_min_votes:
        ambiguities.append("TOO_FEW_INDEPENDENT_VOTES")
    if (
        min(main.unique_left_anchor_count or 0, main.unique_right_anchor_count or 0)
        < config.match_min_unique_anchors
    ):
        ambiguities.append("TOO_FEW_UNIQUE_ANCHORS")
    if not main.matched_support_us or main.time_coverage < config.match_min_time_coverage:
        ambiguities.append("LOW_TIME_COVERAGE")
    if secondary is not None and secondary.vote_count / main.vote_count >= config.ambiguity_ratio:
        ambiguities.append("COMPETING_OFFSET_PEAKS")
    if any(
        item.periodic_hash_ratio >= 0.65 and len(by_hash) / len(item.entries) < 0.60
        for item, by_hash in ((left, left_by_hash), (right, right_by_hash))
    ):
        ambiguities.append("PERIODIC_HASH_REPETITION")

    state: MatchState
    if not config.ambiguity_rejection_enabled:
        state = "EXPERIMENTAL"
    elif ambiguities:
        state = "AMBIGUOUS"
    else:
        state = "MATCHED"
    return finish(
        state,
        ambiguities[0]
        if ambiguities
        else (
            "ABLATION_AMBIGUITY_REJECTION_DISABLED"
            if state == "EXPERIMENTAL"
            else "OFFSET_CONSENSUS"
        ),
        candidates=tuple(candidates[:5]),
        margin=margin,
        ambiguities=tuple(ambiguities),
        comparisons=comparisons,
    )


def periodic_ambiguity_index(fingerprint: AudioFingerprintObject) -> float:
    """Expose repetition as a diagnostic only."""

    counts = Counter(row.hash_value for row in fingerprint.entries)
    return sum(count - 1 for count in counts.values()) / max(1, len(fingerprint.entries))


__all__ = ["match_fingerprints", "periodic_ambiguity_index"]
