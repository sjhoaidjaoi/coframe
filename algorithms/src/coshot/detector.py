"""CoShot B1 local change proposals, B2 state validation and B3 evidence."""

from __future__ import annotations

import hashlib
import json
import warnings
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from typing import Literal, cast

import numpy as np
from pydantic import Field

from coshot.features import CHANNELS, TILES, FloatArray, FrameFeatures, distances, extract
from shot_baselines.contracts import Contract, Detection, FrameIdentity, FrameSample

ALGORITHM_VERSION = "coframe.coshot/v0.1"
ProposalKind = Literal["NEIGHBOR_PEAK", "STATE_CHANGE", "SUSTAINED_CHANGE"]
Decision = Literal[
    "HARD_CUT",
    "INSUFFICIENT_CONTEXT",
    "STATE_NOT_SEPARATED",
    "LOW_SPATIAL_COVERAGE",
    "AMBIGUOUS_TRANSIENT",
    "GRADUAL_UNVERIFIED",
    "BUDGET_EXHAUSTED",
]


class Config(Contract):
    schema_version: Literal["coframe.coshot-config/v1"] = "coframe.coshot-config/v1"
    feature_edge: int = Field(default=48, ge=16, le=128, multiple_of=4)
    background_frames: int = Field(default=24, ge=8, le=128)
    cache_frames: int = Field(default=100, ge=32, le=512)
    background_ms: int = Field(default=1250, ge=300, le=3000)
    guard_ms: int = Field(default=65, ge=1, le=150)
    context_ms: int = Field(default=170, ge=80, le=400)
    gap_ms: int = Field(default=150, ge=20, le=500)
    medoid_samples: int = Field(default=6, ge=3, le=10)
    texture_floor: float = Field(default=0.005, gt=0, lt=0.1)
    peak_threshold: float = Field(default=3.4, gt=0)
    state_threshold: float = Field(default=4.2, gt=0)
    coverage_threshold: float = Field(default=0.5, gt=0, le=1)
    gain_threshold: float = Field(default=0.7, gt=0)
    use_structure: bool = True
    use_scales: bool = True
    verify_state: bool = True

    @property
    def sha256(self) -> str:
        data = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(data.encode()).hexdigest()


class Evidence(Contract):
    schema_version: Literal["coframe.coshot-evidence/v1"] = "coframe.coshot-evidence/v1"
    evidence_id: str
    frame: FrameIdentity
    proposal: ProposalKind
    decision: Decision
    neighbor_score: float
    anchor_scores: dict[str, float]
    background_support: int
    background_by_channel: dict[str, dict[str, float | int]]
    cut_threshold: float
    left: tuple[FrameIdentity, ...] = ()
    right: tuple[FrameIdentity, ...] = ()
    left_medoid: FrameIdentity | None = None
    right_medoid: FrameIdentity | None = None
    valid_blocks: int = 0
    coverage: float | None = None
    split_gain: float | None = None
    state_separation: float | None = None
    returned_to_previous_state: bool = False
    compensation_state: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"
    hypotheses: dict[str, float | None]


@dataclass(frozen=True, slots=True)
class _Background:
    center: FloatArray
    scale: FloatArray
    count: int


@dataclass(frozen=True, slots=True)
class _Signal:
    features: FrameFeatures
    neighbor: float
    anchors: dict[str, float]
    background: _Background


@dataclass(frozen=True, slots=True)
class _Proposal:
    signal: _Signal
    kind: ProposalKind
    preceding_peak: FrameIdentity | None


def _ms(value: int) -> Fraction:
    return Fraction(value, 1000)


def _background(values: Sequence[FloatArray]) -> _Background:
    floors = np.array([0.022, 0.065, 0.085], dtype=np.float32)[:, None]
    if len(values) < 4:
        return _Background(np.zeros((len(CHANNELS), TILES), np.float32), floors, len(values))
    stack = np.stack(values)
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="All-NaN slice encountered", category=RuntimeWarning
        )
        median = np.nanmedian(stack, axis=0)
        mad = np.nanmedian(np.abs(stack - median), axis=0)
    center = np.nan_to_num(median)
    scale = np.maximum(1.4826 * np.nan_to_num(mad), floors)
    return _Background(center, scale, len(values))


def _normalize(values: FloatArray, background: _Background) -> FloatArray:
    return cast(FloatArray, np.clip((values - background.center) / background.scale, 0, 16))


def _reduce(values: FloatArray) -> tuple[float, FloatArray]:
    valid = np.any(np.isfinite(values), axis=0)
    blocks = np.max(np.nan_to_num(values, nan=-1), axis=0)[valid]
    if blocks.size >= 8:
        order = np.sort(blocks)
        trim = order.size // 8
        return float(order[trim:-trim].mean()), blocks
    return (float(blocks.mean()) if blocks.size else 0.0), blocks


def _compare(a: FrameFeatures, b: FrameFeatures, cfg: Config) -> FloatArray:
    result = distances(a, b, cfg.texture_floor)
    if not cfg.use_structure:
        result[1] = np.nan
    return result


def _same_input(previous: FrameSample, current: FrameSample) -> bool:
    p, c = previous.metadata.identity, current.metadata.identity
    return (
        c.frame_index == p.frame_index + 1
        and c.pts > p.pts
        and (
            c.asset_id,
            c.source_sha256,
            c.source_stream_index,
            c.first_pts,
            c.time_base_num,
            c.time_base_den,
        )
        == (
            p.asset_id,
            p.source_sha256,
            p.source_stream_index,
            p.first_pts,
            p.time_base_num,
            p.time_base_den,
        )
        and current.metadata.image == previous.metadata.image
    )


def _sparsify(frames: list[FrameFeatures], limit: int) -> list[FrameFeatures]:
    if len(frames) <= limit:
        return frames
    first, last = frames[0].frame.pts, frames[-1].frame.pts
    positions = [Fraction(first) + Fraction((last - first) * i, limit - 1) for i in range(limit)]
    indices = {
        min(range(len(frames)), key=lambda i: abs(frames[i].frame.pts - pos)) for pos in positions
    }
    return [frames[index] for index in sorted(indices)]


def _costs(values: FloatArray, weights: FloatArray) -> tuple[int, float]:
    costs = np.minimum(values, 12) @ weights
    center = int(np.argmin(costs))
    return center, float(costs[center])


def _weighted_states(
    left: list[FrameFeatures], right: list[FrameFeatures], cfg: Config
) -> tuple[FrameIdentity, FrameIdentity, float, float, float, int]:
    left_bg, right_bg = [
        _background([_compare(a, b, cfg) for a, b in pairwise(group)]) for group in (left, right)
    ]
    background = _Background(
        np.maximum(left_bg.center, right_bg.center),
        np.maximum(left_bg.scale, right_bg.scale),
        min(left_bg.count, right_bg.count),
    )
    frames = left + right
    matrix = np.zeros((len(frames), len(frames)), dtype=np.float32)
    for i, first in enumerate(frames):
        for j in range(i + 1, len(frames)):
            value, _ = _reduce(_normalize(_compare(first, frames[j], cfg), background))
            matrix[i, j] = matrix[j, i] = value
    weights = np.ones(len(frames), dtype=np.float32)
    for start, group in ((0, left), (len(left), right)):
        intervals = [
            float(min(b.frame.relative_time - a.frame.relative_time, _ms(cfg.gap_ms)))
            for a, b in pairwise(group)
        ]
        weights[start : start + len(group)] = [*intervals, float(np.median(intervals))]
    k = len(left)
    left_i, left_cost = _costs(matrix[:k, :k], weights[:k])
    right_i, right_cost = _costs(matrix[k:, k:], weights[k:])
    right_i += k
    _, whole_cost = _costs(matrix, weights)
    gain = (whole_cost - left_cost - right_cost) / float(weights.sum())
    coherence = float(np.quantile(np.concatenate((matrix[left_i, :k], matrix[right_i, k:])), 0.75))
    _, blocks = _reduce(_normalize(_compare(frames[left_i], frames[right_i], cfg), background))
    coverage = float(np.mean(blocks >= 2.2)) if blocks.size else 0.0
    return (
        frames[left_i].frame,
        frames[right_i].frame,
        float(matrix[left_i, right_i]) - coherence,
        gain,
        coverage,
        blocks.size,
    )


class CoShot:
    """Yield provisional candidate evidence. The caller commits after decoder EOF."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.digest = config.sha256
        self.frames_seen = 0
        self.peak_cached_frames = 0

    def analyze(
        self, samples: Iterable[FrameSample]
    ) -> Iterator[tuple[Evidence, Detection | None]]:
        cfg = self.config
        self.frames_seen = self.peak_cached_frames = 0
        frames: deque[FrameFeatures] = deque(maxlen=cfg.cache_frames)
        history: dict[tuple[int, int], deque[tuple[Fraction, FloatArray]]] = {}
        queue: deque[_Proposal] = deque()
        signals: deque[_Signal] = deque(maxlen=3)
        previous_sample = None
        preceding_peak = None
        last_drift: Fraction | None = None
        for sample in samples:
            source = sample.metadata.identity
            if (previous_sample is None and source.frame_index != 0) or (
                previous_sample is not None and not _same_input(previous_sample, sample)
            ):
                raise ValueError(
                    "CoShot requires one unchanged source and contiguous display ordinals"
                )
            previous_sample = sample
            self.frames_seen += 1
            current = extract(sample, cfg.feature_edge, cfg.texture_floor)
            if frames:
                signals.append(self._signal(current, frames, history))
                if len(signals) >= 2:
                    signal, after = signals[-2], signals[-1]
                    before = signals[-3].neighbor if len(signals) == 3 else 0.0
                    kind = self._proposal(signal, before, after.neighbor)
                    if kind == "SUSTAINED_CHANGE":
                        at = signal.features.frame.relative_time
                        if last_drift is not None and at - last_drift < _ms(500):
                            kind = None
                        else:
                            last_drift = at
                    if kind is not None:
                        queue.append(_Proposal(signal, kind, preceding_peak))
                        if kind != "SUSTAINED_CHANGE":
                            preceding_peak = signal.features.frame
            frames.append(current)
            self.peak_cached_frames = max(self.peak_cached_frames, len(frames))
            while queue and (
                source.relative_time - queue[0].signal.features.frame.relative_time
                >= _ms(cfg.context_ms)
                or len(queue) >= cfg.cache_frames // 2
            ):
                pending = queue.popleft()
                yield self._validate(pending, frames, self._following_peak(queue))
        if signals:
            final = signals[-1]
            before = signals[-2].neighbor if len(signals) > 1 else 0.0
            tail_kind = self._proposal(final, before, 0.0)
            if tail_kind:
                queue.append(_Proposal(final, tail_kind, preceding_peak))
        while queue:
            pending = queue.popleft()
            yield self._validate(pending, frames, self._following_peak(queue))

    @staticmethod
    def _following_peak(queue: deque[_Proposal]) -> FrameIdentity | None:
        return next((p.signal.features.frame for p in queue if p.kind != "SUSTAINED_CHANGE"), None)

    def _signal(
        self,
        current: FrameFeatures,
        frames: deque[FrameFeatures],
        history: dict[tuple[int, int], deque[tuple[Fraction, FloatArray]]],
    ) -> _Signal:
        cfg = self.config
        now = current.frame.relative_time
        previous = frames[-1]
        age = now - previous.frame.relative_time
        buckets = (0, 40, 80, 150, 500)

        def score(anchor: FrameFeatures, scale: int) -> tuple[float, _Background]:
            gap = now - anchor.frame.relative_time
            bucket = sum(gap > _ms(limit) for limit in buckets)
            samples = history.setdefault((scale, bucket), deque(maxlen=cfg.background_frames))
            background = _background(
                [
                    value
                    for at, value in samples
                    if _ms(cfg.guard_ms) <= now - at <= _ms(cfg.background_ms)
                ]
            )
            observation = _compare(anchor, current, cfg)
            z, _ = _reduce(_normalize(observation, background))
            # Seed a quiet history conservatively. Once seeded, retain the observed local noise.
            if z < cfg.peak_threshold * 2 or background.count < 4:
                samples.append((now, observation))
            return z, background

        neighbor, background = score(previous, 0)
        anchors = {}
        if cfg.use_scales:
            for scale in (100, 250, 500):
                target = now - _ms(scale)
                anchor = min(reversed(frames), key=lambda f: abs(f.frame.relative_time - target))
                if abs(anchor.frame.relative_time - target) <= _ms(min(55, scale // 2)):
                    anchors[str(scale)] = score(anchor, scale)[0]
        if age > _ms(cfg.gap_ms):
            anchors["gap"] = float(age)
        return _Signal(current, neighbor, anchors, background)

    def _proposal(self, signal: _Signal, before: float, after: float) -> ProposalKind | None:
        cfg = self.config
        is_peak = signal.neighbor > before + 1e-7 and signal.neighbor >= after
        if is_peak and signal.neighbor >= cfg.peak_threshold:
            return "NEIGHBOR_PEAK"
        if (
            is_peak
            and signal.anchors.get("100", 0) >= cfg.state_threshold
            and signal.neighbor >= cfg.peak_threshold * 0.45
        ):
            return "STATE_CHANGE"
        if (
            signal.anchors.get("250", 0) >= cfg.state_threshold
            and signal.anchors.get("500", 0) >= cfg.state_threshold
        ):
            return "SUSTAINED_CHANGE"
        return None

    def _validate(
        self, proposal: _Proposal, frames: deque[FrameFeatures], following: FrameIdentity | None
    ) -> tuple[Evidence, Detection | None]:
        signal = proposal.signal
        frame = signal.features.frame
        cfg = self.config
        at = frame.relative_time
        bound = _ms(cfg.context_ms)
        left = [f for f in frames if at - bound <= f.frame.relative_time < at]
        right = [f for f in frames if at <= f.frame.relative_time <= at + bound]
        prior = proposal.preceding_peak
        earlier, later = [], []
        if prior is not None and at - prior.relative_time <= bound:
            earlier = [
                f
                for f in frames
                if prior.relative_time - bound <= f.frame.relative_time < prior.relative_time
            ]
            left = [f for f in left if f.frame.pts >= prior.pts]
        if following is not None and following.relative_time - at <= bound:
            later = [
                f
                for f in frames
                if following.pts <= f.frame.pts
                and f.frame.relative_time <= following.relative_time + bound
            ]
            right = [f for f in right if f.frame.pts < following.pts]
        left_count, right_count = len(left), len(right)
        left, right = _sparsify(left, cfg.medoid_samples), _sparsify(right, cfg.medoid_samples)
        left_center = right_center = None
        separation = gain = coverage = None
        blocks = 0
        returned = False
        margins: list[float] = []
        if not frames or (frame.pts <= frames[0].frame.pts and frames[0].frame.frame_index > 0):
            decision: Decision = "BUDGET_EXHAUSTED"
        elif proposal.kind == "SUSTAINED_CHANGE":
            decision = "GRADUAL_UNVERIFIED"
        elif not cfg.verify_state:
            decision = "HARD_CUT"
            margins = [signal.neighbor / cfg.peak_threshold]
        elif (
            left_count < 2
            or right_count < 2
            or "gap" in signal.anchors
            or any(
                b.frame.relative_time - a.frame.relative_time > _ms(cfg.gap_ms)
                for a, b in pairwise(left + right)
            )
        ):
            decision = "INSUFFICIENT_CONTEXT"
        else:
            left_center, right_center, separation, gain, coverage, blocks = _weighted_states(
                left, right, cfg
            )
            for a, b, count in ((earlier, right, left_count), (left, later, right_count)):
                if a and b:
                    baseline, _ = _reduce(
                        _normalize(_compare(a[len(a) // 2], b[len(b) // 2], cfg), _background([]))
                    )
                    returned |= baseline < 1.6
                    if returned and count < 3:
                        break
            margins = [
                separation / cfg.state_threshold,
                gain / cfg.gain_threshold,
                coverage / cfg.coverage_threshold,
            ]
            if returned and min(left_count, right_count) < 3:
                decision = "AMBIGUOUS_TRANSIENT"
            elif coverage < cfg.coverage_threshold:
                decision = "LOW_SPATIAL_COVERAGE"
            elif min(margins) < 1:
                decision = "STATE_NOT_SEPARATED"
            else:
                decision = "HARD_CUT"
        stable_id = hashlib.sha256(
            f"{ALGORITHM_VERSION}|{self.digest}|{frame.model_dump_json()}".encode()
        ).hexdigest()
        background = signal.background
        evidence = Evidence(
            evidence_id=stable_id,
            frame=frame,
            proposal=proposal.kind,
            decision=decision,
            neighbor_score=signal.neighbor,
            anchor_scores=signal.anchors,
            background_support=background.count,
            background_by_channel={
                name: {
                    "median": float(np.median(background.center[i])),
                    "mad_scale": float(np.median(background.scale[i])),
                    "samples": background.count,
                }
                for i, name in enumerate(CHANNELS)
            },
            cut_threshold=cfg.peak_threshold,
            left=tuple(f.frame for f in left),
            right=tuple(f.frame for f in right),
            left_medoid=left_center,
            right_medoid=right_center,
            valid_blocks=blocks,
            coverage=coverage,
            split_gain=gain,
            state_separation=separation,
            returned_to_previous_state=returned,
            hypotheses={
                "hard_cut_margin": min(margins) - 1 if margins else None,
                "flash": None,
                "occlusion": None,
                "motion": None,
            },
        )
        if decision != "HARD_CUT":
            return evidence, None
        return evidence, Detection(
            detection_id=stable_id,
            algorithm_version=ALGORITHM_VERSION,
            config_sha256=self.digest,
            kind="HARD_CUT",
            start=frame,
            score=min(1.0, max(0.0, min(margins) - 1)),
            evidence={"evidence_id": stable_id, "proposal": proposal.kind},
        )
