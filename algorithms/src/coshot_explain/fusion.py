"""Streaming competition between exact-frame edit and non-edit hypotheses."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict
from fractions import Fraction
from typing import Literal

from pydantic import Field

from coshot import Config, CoShot, Evidence
from coshot_explain import VERSION
from coshot_explain.flash import FlashDetector
from coshot_explain.motion import MotionEstimator, MotionFit, MotionModel
from coshot_explain.occlusion import OcclusionDetector
from coshot_explain.signals import Explanation, Observation, explain, mae, observe
from coshot_explain.transition import GRADUAL, TransitionBoundary, TransitionDetector
from shot_baselines.contracts import Contract, FrameIdentity, FrameSample


class FusionConfig(Contract):
    schema_version: Literal["coframe.coshot-fusion-config/v1"] = "coframe.coshot-fusion-config/v1"
    lookahead_ms: int = Field(default=820, ge=400, le=1300)
    cache_frames: int = Field(default=108, ge=42, le=180)
    flash_threshold: float = Field(default=0.105, ge=0.07, le=0.2)
    minimum_overlap: float = Field(default=0.68, ge=0.54, le=0.86)
    transition_threshold: float = Field(default=0.0038, gt=0.002, lt=0.01)
    motion_model: MotionModel = "homography"
    flash: bool = True
    occlusion: bool = True
    transition: bool = True
    fusion: bool = True

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()


class Decision(Contract):
    schema_version: Literal["coframe.coshot-fusion-decision/v1"] = (
        "coframe.coshot-fusion-decision/v1"
    )
    decision_id: str
    algorithm_version: str = VERSION
    anchor: FrameIdentity
    category: Literal["HARD_CUT", "GRADUAL_TRANSITION", "NON_EDIT_CHANGE", "UNCERTAIN"]
    selected: Explanation
    proposals: tuple[Explanation, ...]
    core_evidence: Evidence | None
    motion_models: tuple[dict[str, object], ...]
    transition: TransitionBoundary | None
    reason: str
    continuation_of: str | None = None


class EvidenceFusion:
    """Publish provisional decisions to a sink. The caller commits on verified EOF."""

    def __init__(self, base: Config, config: FusionConfig) -> None:
        self.base, self.config = base, config
        self.flash = FlashDetector(config.flash_threshold)
        self.occlusion = OcclusionDetector()
        self.motion = MotionEstimator(config.motion_model, config.minimum_overlap)
        self.transitions = TransitionDetector(
            config.transition_threshold, min(config.lookahead_ms - 80, 780)
        )
        self.frames_processed = 0
        self.peak_cache = 0
        self.motion_attempts = 0

    def scan(self, samples: Iterable[FrameSample], emit: Callable[[Decision], None]) -> None:
        window = deque[Observation](maxlen=self.config.cache_frames)
        b1_b3: dict[int, Evidence] = {}
        next_ordinal = 1
        covering: Decision | None = None
        open_transition: Decision | None = None
        non_edit_tracks: dict[str, tuple[Fraction, str]] = {}
        required = Fraction(self.config.lookahead_ms, 1000)
        self.frames_processed = self.peak_cache = self.motion_attempts = 0

        def drain(eof: bool) -> None:
            nonlocal next_ordinal, covering, open_transition
            if not window:
                return
            first, last = window[0].frame.frame_index, window[-1].frame.frame_index
            while next_ordinal <= last:
                position = next_ordinal - first
                frames = list(window)
                current = frames[position]
                age = frames[-1].time - current.time
                forced = last - next_ordinal >= self.config.cache_frames - 8
                if not eof and not forced and age < required:
                    break
                past, future = frames[max(0, position - 6) : position], frames[position:]
                note = b1_b3.pop(next_ordinal, None)
                next_ordinal += 1
                if (
                    open_transition is not None
                    and current.frame.frame_index > open_transition.anchor.frame_index
                ):
                    event = explain(
                        "UNCERTAIN",
                        current,
                        None,
                        0,
                        "WITHIN_INCOMPLETE_EOF_TRANSITION",
                        {"anchor": [current]},
                    )
                    emit(self._decision(event, (), note, (), open_transition.decision_id))
                    continue
                if (
                    covering is not None
                    and current.frame.frame_index <= covering.selected.interval[1]
                ):
                    if note is not None:
                        reason = (
                            "CONFIRMED_ENDPOINT_REDETECTION"
                            if current.frame.frame_index == covering.selected.interval[1]
                            else "WITHIN_EXPLAINED_INTERVAL"
                        )
                        event = explain(
                            "UNCERTAIN",
                            current,
                            None,
                            0,
                            reason,
                            {"anchor": [current]},
                        )
                        emit(self._decision(event, (), note, (), covering.decision_id))
                    continue
                if not past:
                    continue
                decision = self._review(past, future, note, eof, forced and age < required)
                if decision is not None:
                    track = non_edit_tracks.get(decision.selected.kind)
                    if (
                        decision.category == "NON_EDIT_CHANGE"
                        and track is not None
                        and current.time < track[0]
                        and (note is None or note.decision != "HARD_CUT")
                    ):
                        non_edit_tracks[decision.selected.kind] = (
                            current.time + Fraction(1100, 1000),
                            track[1],
                        )
                        decision = decision.model_copy(update={"continuation_of": track[1]})
                    elif decision.category == "NON_EDIT_CHANGE":
                        non_edit_tracks[decision.selected.kind] = (
                            current.time + Fraction(1100, 1000),
                            decision.decision_id,
                        )
                    elif decision.category in {"HARD_CUT", "GRADUAL_TRANSITION"}:
                        non_edit_tracks.clear()
                    emit(decision)
                    if (
                        decision.selected.reason in {"EOF_INTERRUPTED", "INCOMPLETE_FADE_AT_EOF"}
                        and decision.selected.end_frame is None
                    ):
                        open_transition = decision
                    if self.config.fusion and (
                        decision.category in {"HARD_CUT", "GRADUAL_TRANSITION"}
                        or (
                            decision.category == "NON_EDIT_CHANGE"
                            and decision.selected.kind == "FLASH"
                            and decision.selected.end_frame is not None
                        )
                    ):
                        covering = decision

        def feed() -> Iterator[FrameSample]:
            for sample in samples:
                drain(False)
                window.append(observe(sample))
                self.frames_processed += 1
                self.peak_cache = max(self.peak_cache, len(window))
                yield sample

        for note, _ in CoShot(self.base).analyze(feed()):
            ordinal = note.frame.frame_index
            if ordinal >= next_ordinal:
                b1_b3[ordinal] = note
            else:
                frame = next((item for item in window if item.frame == note.frame), None)
                if frame is not None:
                    event = explain(
                        "UNCERTAIN",
                        frame,
                        None,
                        0,
                        "CORE_EVIDENCE_AFTER_CACHE_DEADLINE",
                        {"anchor": [frame]},
                    )
                    emit(self._decision(event, (), note, ()))
        drain(True)

    def _review(
        self,
        past: list[Observation],
        future: list[Observation],
        note: Evidence | None,
        eof: bool,
        limited: bool,
    ) -> Decision | None:
        previous, anchor = past[-1], future[0]
        difference = mae(previous.grey, anchor.grey)
        if difference < 0.0035 and note is None:
            return None
        if limited or anchor.time - previous.time > Fraction(3, 20):
            reason = "CACHE_LIMIT" if limited else "PTS_GAP"
            unknown = explain(
                "UNCERTAIN", anchor, None, 0, reason, {"before": [previous], "anchor": [anchor]}
            )
            return self._decision(unknown, (), note, ()) if note or difference >= 0.023 else None
        # Low-amplitude gradual onset may not form a v0.1 hard-cut peak.
        previous_step = mae(past[-2].grey, previous.grey) if len(past) >= 2 else 0.0
        specialist_gate = (
            note is not None
            or difference >= 0.022
            or previous_step <= 0.004
            or ((eof or len(future) <= 24) and difference >= 0.012)
        )
        proposals: list[Explanation] = []
        if specialist_gate:
            flash = self.flash.evaluate(past, future) if self.config.flash else None
            blocked = (
                self.occlusion.evaluate(past, future)
                if self.config.occlusion and difference >= 0.024
                else None
            )
            transition = (
                self.transitions.evaluate(past, future, eof=eof) if self.config.transition else None
            )
            proposals.extend(item for item in (flash, blocked, transition) if item is not None)

        fits: tuple[MotionFit, ...] = ()
        fit = None
        if self.config.motion_model != "none" and difference >= 0.029 and specialist_gate:
            self.motion_attempts += 1
            fits = self.motion.evaluate(previous, anchor)
            fit = self.motion.select(fits)
            if fit is not None:
                proposals.append(self.motion.explanation(previous, anchor, fit))

        hard = None
        if note is not None and note.decision == "HARD_CUT":
            hard = explain(
                "HARD_CUT",
                anchor,
                None,
                0.78,
                "V01_BILATERAL_STATE_CHANGE",
                {"before": [previous], "anchor": [anchor]},
                gain=note.split_gain or 0.0,
                separation=note.state_separation or 0.0,
            )
            proposals.append(hard)
            if fit is not None:
                residual = self.motion.persistent_change(previous, future, fit)
                if residual is not None:
                    proposals.append(residual)
        if not proposals and note is None:
            return None
        selected = self._select(proposals, hard, fit, previous, anchor)
        return self._decision(selected, tuple(proposals), note, fits)

    def _select(
        self,
        proposals: list[Explanation],
        hard: Explanation | None,
        fit: MotionFit | None,
        previous: Observation,
        anchor: Observation,
    ) -> Explanation:
        ranked = sorted(proposals, key=lambda p: (-p.score, p.kind))
        if not self.config.fusion:
            if hard is not None:
                return hard
            if ranked:
                return ranked[0]
        if ranked:
            winner = ranked[0]
            verified_flash = next(
                (
                    proposal
                    for proposal in ranked
                    if proposal.kind == "FLASH" and proposal.end_frame is not None
                ),
                None,
            )
            if hard is not None and verified_flash is not None:
                return verified_flash
            if winner.reason == "PERSISTENT_LOCAL_STATE_AFTER_COMPENSATION":
                return winner
            # Whole-screen loss conflicts with an abrupt dark cut unless a gradual trajectory wins.
            if (
                hard
                and any(p.reason == "FULL_VIEW_LOSS_OR_DARK_CUT" for p in ranked)
                and winner.kind not in GRADUAL
            ):
                return explain(
                    "UNCERTAIN",
                    anchor,
                    None,
                    0.70,
                    "DARK_CUT_OR_BLOCKED_VIEW",
                    {"before": [previous], "anchor": [anchor]},
                )
            if (
                winner.kind == "CAMERA_MOTION"
                and hard
                and fit is not None
                and fit.compensated_residual > 0.032
            ):
                return explain(
                    "UNCERTAIN",
                    anchor,
                    None,
                    0.70,
                    "MOTION_AND_DISTINCT_STATE_COMPETE",
                    {"before": [previous], "anchor": [anchor]},
                )
            if len(ranked) > 1 and winner.score - ranked[1].score < 0.07:
                return explain(
                    "UNCERTAIN",
                    anchor,
                    None,
                    0.65,
                    "COMPETING_EXPLANATIONS",
                    {"before": [previous], "anchor": [anchor]},
                )
            return winner
        return explain(
            "UNCERTAIN",
            anchor,
            None,
            0,
            "INSUFFICIENT_EXPLANATION",
            {"before": [previous], "anchor": [anchor]},
        )

    def _decision(
        self,
        selected: Explanation,
        proposals: tuple[Explanation, ...],
        note: Evidence | None,
        models: tuple[MotionFit, ...],
        continuation: str | None = None,
    ) -> Decision:
        kind = selected.kind
        category: Literal["HARD_CUT", "GRADUAL_TRANSITION", "NON_EDIT_CHANGE", "UNCERTAIN"]
        if kind in GRADUAL:
            category = "GRADUAL_TRANSITION"
        elif kind in ("HARD_CUT", "UNCERTAIN"):
            category = kind
        else:
            category = "NON_EDIT_CHANGE"
        frame = selected.start_frame
        identity = hashlib.sha256(
            f"{VERSION}:{self.config.sha256}:{frame.model_dump_json()}".encode()
        ).hexdigest()
        return Decision(
            decision_id=identity,
            anchor=frame,
            category=category,
            selected=selected,
            proposals=proposals,
            core_evidence=note,
            motion_models=tuple(asdict(item) for item in models),
            transition=TransitionBoundary.from_explanation(selected)
            if kind in GRADUAL
            or selected.reason
            in {
                "NO_OBSERVED_END_FRAME",
                "EOF_INTERRUPTED",
                "INCOMPLETE_FADE_AT_EOF",
                "PTS_GAP_IN_TRANSITION",
            }
            else None,
            reason=selected.reason,
            continuation_of=continuation,
        )
