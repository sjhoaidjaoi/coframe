"""B4: bounded multi-baseline fusion with exact source-frame evidence."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, cast

from .contracts import Detection, FrameIdentity

ALGORITHM_VERSION = "b4-multi-baseline-fusion/v1"
SUPPORTED_ALGORITHMS = ("b1", "b2", "b3")
RepresentativeStrategy = Literal["median_closest", "minimum_total_distance", "fixed_priority"]


class B4InputError(ValueError):
    """A candidate set violates source identity or ordering constraints."""


@dataclass(frozen=True, slots=True)
class B4Parameters:
    vote_threshold: int
    alignment_tolerance_us: int
    representative_strategy: RepresentativeStrategy
    doublet_suppression_max_frames: int = 0

    def __post_init__(self) -> None:
        if self.vote_threshold not in {1, 2, 3}:
            raise ValueError("B4 vote threshold must be 1, 2 or 3")
        if (
            type(self.alignment_tolerance_us) is not int
            or not 0 <= self.alignment_tolerance_us <= 150_000
            or self.alignment_tolerance_us % 50_000
        ):
            raise ValueError("B4 tolerance must be one of 0, 50, 100 or 150 ms")
        if self.representative_strategy not in {
            "median_closest",
            "minimum_total_distance",
            "fixed_priority",
        }:
            raise ValueError("Unknown B4 representative strategy")
        if (
            type(self.doublet_suppression_max_frames) is not int
            or not 0 <= self.doublet_suppression_max_frames <= 30
        ):
            raise ValueError("Invalid B4 doublet suppression span")

    @classmethod
    def from_mapping(cls, parameters: Mapping[str, object]) -> B4Parameters:
        required = {
            "vote_threshold",
            "alignment_tolerance_us",
            "representative_strategy",
            "doublet_suppression_max_frames",
        }
        if parameters.keys() != required:
            raise ValueError("B4 requires exactly the registered parameters")
        vote = parameters["vote_threshold"]
        tolerance = parameters["alignment_tolerance_us"]
        strategy = parameters["representative_strategy"]
        doublet = parameters["doublet_suppression_max_frames"]
        if (
            type(vote) is not int
            or type(tolerance) is not int
            or not isinstance(strategy, str)
            or type(doublet) is not int
        ):
            raise ValueError("Invalid B4 parameter types")
        return cls(vote, tolerance, cast(RepresentativeStrategy, strategy), doublet)

    def as_parameters(self) -> dict[str, object]:
        return {
            "vote_threshold": self.vote_threshold,
            "alignment_tolerance_us": self.alignment_tolerance_us,
            "representative_strategy": self.representative_strategy,
            "doublet_suppression_max_frames": self.doublet_suppression_max_frames,
        }

    @property
    def sha256(self) -> str:
        payload = {
            "algorithm_version": ALGORITHM_VERSION,
            "inputs": list(SUPPORTED_ALGORITHMS),
            **self.as_parameters(),
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode()).hexdigest()


def _baseline(event: Detection) -> str:
    version = event.algorithm_version.lower()
    for name in SUPPORTED_ALGORITHMS:
        if version.startswith(f"{name}-"):
            return name
    raise B4InputError("B4_UNSUPPORTED_BASELINE")


def _source_key(frame: FrameIdentity) -> tuple[str, str, int, int, int, int]:
    return (
        frame.asset_id,
        frame.source_sha256,
        frame.source_stream_index,
        frame.first_pts,
        frame.time_base_num,
        frame.time_base_den,
    )


def _time(event: Detection) -> Fraction:
    return event.start.source_time


def _duration_us(frame: FrameIdentity) -> int | None:
    if frame.duration_pts is None:
        return None
    return round(
        Fraction(frame.duration_pts * frame.time_base_num * 1_000_000, frame.time_base_den)
    )


def _stable_id(
    key: tuple[str, str, int, int, int, int],
    frame: FrameIdentity,
    config_sha256: str,
    input_signatures: tuple[str, ...],
) -> str:
    fingerprint = json.dumps(
        [
            ALGORITHM_VERSION,
            config_sha256,
            *key,
            frame.frame_index,
            frame.pts,
            *input_signatures,
        ],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return "b4-" + hashlib.sha256(fingerprint.encode()).hexdigest()


def _select_representative(
    candidates: list[Detection], strategy: RepresentativeStrategy
) -> Detection:
    ordered = sorted(
        candidates,
        key=lambda event: (
            event.start.source_time,
            event.start.frame_index,
            event.detection_id,
        ),
    )
    if strategy == "median_closest":
        times = [event.start.source_time for event in ordered]
        middle = (len(times) - 1) / 2
        target = (times[int(middle)] + times[int(middle + 0.5)]) / 2
        return min(
            ordered,
            key=lambda event: (
                abs(event.start.source_time - target),
                -event.score,
                event.start.frame_index,
                event.detection_id,
            ),
        )
    if strategy == "minimum_total_distance":
        return min(
            ordered,
            key=lambda event: (
                sum(abs(event.start.source_time - other.start.source_time) for other in ordered),
                -event.score,
                event.start.frame_index,
                event.detection_id,
            ),
        )
    priority = {"b3": 0, "b1": 1, "b2": 2}
    return min(
        ordered,
        key=lambda event: (
            priority[_baseline(event)],
            -event.score,
            event.start.frame_index,
            event.detection_id,
        ),
    )


def _clusters(events: list[Detection], tolerance_us: int) -> Iterator[list[Detection]]:
    ordered = sorted(
        events,
        key=lambda event: (
            event.start.source_time,
            event.start.frame_index,
            event.detection_id,
        ),
    )
    cluster: list[Detection] = []
    for event in ordered:
        if not cluster:
            cluster = [event]
            continue
        lower = cluster[0].start.source_time
        if (event.start.source_time - lower) * 1_000_000 <= tolerance_us:
            cluster.append(event)
            continue
        yield cluster
        cluster = [event]
    if cluster:
        yield cluster


def _validate_candidates(candidates: Iterable[Detection]) -> list[Detection]:
    events = list(candidates)
    sources = {_source_key(event.start) for event in events}
    if events and len(sources) != 1:
        raise B4InputError("B4_MIXED_SOURCE_KEYS")
    seen = set()
    for event in events:
        if not isinstance(event, Detection) or event.kind != "HARD_CUT":
            raise B4InputError("B4_ONLY_HARD_CUTS_SUPPORTED")
        _baseline(event)
        if event.detection_id in seen:
            raise B4InputError("B4_DUPLICATE_DETECTION_ID")
        seen.add(event.detection_id)
        if event.start.frame_index == 0:
            raise B4InputError("B4_BOUNDARY_CANNOT_BE_FIRST_FRAME")
    return events


def fuse_asset(
    candidates: Iterable[Detection],
    parameters: Mapping[str, object],
) -> list[Detection]:
    config = B4Parameters.from_mapping(parameters)
    events = _validate_candidates(candidates)
    if not events:
        return []
    source_key = _source_key(events[0].start)
    raw_clusters = list(_clusters(events, config.alignment_tolerance_us))
    resolved: list[tuple[Detection, dict[str, Detection], list[Detection], Fraction]] = []
    for cluster in raw_clusters:
        by_algorithm: dict[str, list[Detection]] = defaultdict(list)
        for event in cluster:
            by_algorithm[_baseline(event)].append(event)
        selected = {}
        excluded = []
        for algorithm, alternatives in by_algorithm.items():
            ranked = sorted(
                alternatives,
                key=lambda event: (-event.score, event.start.frame_index, event.detection_id),
            )
            selected[algorithm] = ranked[0]
            excluded.extend(ranked[1:])
        if len(selected) < config.vote_threshold:
            continue
        representative_source = _select_representative(
            list(selected.values()), config.representative_strategy
        )
        span = max(event.start.source_time for event in cluster) - min(
            event.start.source_time for event in cluster
        )
        resolved.append((representative_source, selected, excluded, span))
    suppressed: set[int] = set()
    if config.doublet_suppression_max_frames:
        for left in range(len(resolved)):
            for right in range(left + 1, len(resolved)):
                first, second = resolved[left][0], resolved[right][0]
                gap = second.start.frame_index - first.start.frame_index
                if 0 < gap <= config.doublet_suppression_max_frames:
                    left_votes = set(resolved[left][1])
                    right_votes = set(resolved[right][1])
                    if "b3" not in left_votes | right_votes and len(left_votes | right_votes) >= 2:
                        suppressed.update((left, right))
    output = []
    for index, (representative, selected, excluded, span) in enumerate(resolved):
        if index in suppressed:
            continue
        input_signatures = tuple(
            sorted(
                f"{algorithm}:{event.algorithm_version}:{event.config_sha256}"
                for algorithm, event in selected.items()
            )
        )
        input_configs = json.dumps(
            {algorithm: event.config_sha256 for algorithm, event in sorted(selected.items())},
            separators=(",", ":"),
        )
        evidence_candidates = json.dumps(
            [
                {
                    "algorithm": algorithm,
                    "detection_id": event.detection_id,
                    "frame_index": event.start.frame_index,
                    "pts": event.start.pts,
                    "time_base_num": event.start.time_base_num,
                    "time_base_den": event.start.time_base_den,
                    "source_time_us": event.start.source_time_us,
                    "score": event.score,
                }
                for algorithm, event in sorted(selected.items())
            ],
            separators=(",", ":"),
        )
        evidence_excluded = json.dumps(
            [
                {
                    "algorithm": _baseline(event),
                    "detection_id": event.detection_id,
                    "frame_index": event.start.frame_index,
                    "reason": "DUPLICATE_ALGORITHM_CANDIDATE_LOWER_SCORE_OR_LATER",
                }
                for event in sorted(excluded, key=lambda item: item.detection_id)
            ],
            separators=(",", ":"),
        )
        output.append(
            Detection(
                detection_id=_stable_id(
                    source_key, representative.start, config.sha256, input_signatures
                ),
                algorithm_version=ALGORITHM_VERSION,
                config_sha256=config.sha256,
                kind="HARD_CUT",
                start=representative.start,
                score=sum(event.score for event in selected.values()) / len(selected),
                evidence={
                    "contributors": ",".join(sorted(selected)),
                    "vote_count": len(selected),
                    "vote_threshold": config.vote_threshold,
                    "alignment_tolerance_us": config.alignment_tolerance_us,
                    "candidate_times": evidence_candidates,
                    "candidate_time_span_us": str(round(span * 1_000_000)),
                    "representative_strategy": config.representative_strategy,
                    "representative_frame_index": representative.start.frame_index,
                    "representative_pts": representative.start.pts,
                    "input_config_sha256": input_configs,
                    "excluded_candidates": evidence_excluded,
                    "doublet_suppressed": False,
                    "input_score_is_calibrated_probability": False,
                },
            )
        )
    return output


class B4EvidenceFusionDetector:
    """Fuse finalized B1/B2/B3 candidates without reading pixels or labels."""

    def fuse(
        self,
        candidates_by_asset: Mapping[str, Iterable[Detection]],
        parameters: Mapping[str, object],
    ) -> Iterator[Detection]:
        for asset_id in sorted(candidates_by_asset):
            yield from fuse_asset(candidates_by_asset[asset_id], parameters)
