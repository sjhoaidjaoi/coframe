"""Stable v0.2.3 competition wrapper with motion-aware gradual onset."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from fractions import Fraction
from typing import Literal, cast

from pydantic import Field

from coshot import Config, Evidence
from coshot_explain.fusion import Decision
from coshot_explain.fusion import EvidenceFusion as BaseEvidenceFusion
from coshot_explain.fusion import FusionConfig as BaseFusionConfig
from coshot_explain.motion import MotionFit, MotionModel
from coshot_explain.signals import Explanation, Observation, explain, observe
from coshot_explain_v023 import VERSION
from coshot_explain_v023.core import OptimizedCoShot
from coshot_explain_v023.exposure import ExposureDetector
from coshot_explain_v023.transition import TransitionDetector
from shot_baselines.contracts import Contract, FrameSample


class FusionConfig(Contract):
    schema_version: Literal["coframe.coshot-fusion-config/v2"] = "coframe.coshot-fusion-config/v2"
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
    fade_motion_onset: bool = True
    fade_minimum_block_drop: float = Field(default=0.008, gt=0, lt=0.05)
    fade_minimum_negative_fraction: float = Field(default=0.55, ge=0.4, le=0.9)
    fade_maximum_previous_step: float = Field(default=0.035, gt=0, le=0.06)
    fade_minimum_structure_correlation: float = Field(default=0.82, ge=0.7, le=0.95)

    @property
    def sha256(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


class EvidenceFusion(BaseEvidenceFusion):
    """Reuse v0.2.2 competition logic while versioning its final decisions."""

    def __init__(self, base: Config, config: FusionConfig) -> None:
        super().__init__(base, cast(BaseFusionConfig, config))
        self.transitions = TransitionDetector(
            config.transition_threshold,
            min(config.lookahead_ms - 80, 780),
            motion_onset=config.fade_motion_onset,
            minimum_block_drop=config.fade_minimum_block_drop,
            minimum_negative_fraction=config.fade_minimum_negative_fraction,
            maximum_previous_step=config.fade_maximum_previous_step,
            minimum_structure_correlation=config.fade_minimum_structure_correlation,
        )
        self.exposure = ExposureDetector()

    def scan(self, samples: Iterable[FrameSample], emit: Callable[[Decision], None]) -> None:
        # The predecessor scan constructs its frozen CoShot directly. Keep that version
        # intact and use the optimized scorer only from the v0.2.3 entry point.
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

        for note, _ in OptimizedCoShot(self.base).analyze(feed()):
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

    def _select(
        self,
        proposals: list[Explanation],
        hard: Explanation | None,
        fit: MotionFit | None,
        previous: Observation,
        anchor: Observation,
    ) -> Explanation:
        if hard is not None:
            exposure = self.exposure.evaluate(previous, anchor)
            if exposure is not None:
                proposals = [*proposals, exposure]
        return super()._select(proposals, hard, fit, previous, anchor)

    def _decision(
        self,
        selected: Explanation,
        proposals: tuple[Explanation, ...],
        note: Evidence | None,
        models: tuple[MotionFit, ...],
        continuation: str | None = None,
    ) -> Decision:
        decision = super()._decision(selected, proposals, note, models, continuation)
        identity = hashlib.sha256(
            f"{VERSION}:{self.config.sha256}:{selected.start_frame.model_dump_json()}".encode()
        ).hexdigest()
        return decision.model_copy(
            update={
                "algorithm_version": VERSION,
                "decision_id": identity,
            }
        )


__all__ = ["Decision", "EvidenceFusion", "FusionConfig"]
