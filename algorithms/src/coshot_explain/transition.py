"""Fit perceptual fades, dissolves and directional wipes on displayed frames."""

from __future__ import annotations

from fractions import Fraction
from typing import Literal

import numpy as np

from coshot_explain.signals import Explanation, Label, Observation, Scalar, explain, mae
from shot_baselines.contracts import Contract, FrameIdentity, WireTime

GRADUAL = frozenset({"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE"})


class TransitionBoundary(Contract):
    schema_version: Literal["coframe.coshot-transition/v2"] = "coframe.coshot-transition/v2"
    transition_type: Label
    start_frame: FrameIdentity
    end_frame: FrameIdentity | None
    start_pts: WireTime
    end_pts: WireTime | None
    time_base: tuple[int, int]
    confidence: None = None
    score: float
    evidence: dict[str, Scalar]
    uncertainty_reason: str | None
    eof_interrupted: bool

    @classmethod
    def from_explanation(cls, proposal: Explanation) -> TransitionBoundary:
        start, end = proposal.start_frame, proposal.end_frame
        if end is not None and end.pts <= start.pts:
            raise ValueError("Gradual end must follow start")
        if proposal.kind not in GRADUAL and proposal.kind != "UNCERTAIN":
            raise ValueError("Expected a gradual or uncertain boundary")
        if proposal.kind in GRADUAL and end is None:
            raise ValueError("Gradual boundary needs a real exclusive endpoint")
        return cls(
            transition_type=proposal.kind,
            start_frame=start,
            end_frame=end,
            start_pts=start.pts,
            end_pts=end.pts if end is not None else None,
            time_base=(start.time_base_num, start.time_base_den),
            score=proposal.score,
            evidence=proposal.evidence,
            uncertainty_reason=proposal.reason if proposal.kind == "UNCERTAIN" else None,
            eof_interrupted=proposal.reason
            in {"NO_OBSERVED_END_FRAME", "EOF_INTERRUPTED", "INCOMPLETE_FADE_AT_EOF"},
        )


class TransitionDetector:
    def __init__(self, still_threshold: float = 0.0038, maximum_ms: int = 700) -> None:
        self.still = still_threshold
        self.max_span = Fraction(maximum_ms, 1000)

    def evaluate(
        self,
        past: list[Observation],
        future: list[Observation],
        *,
        eof: bool = False,
    ) -> Explanation | None:
        if len(past) < 2 or len(future) < 5:
            return None
        before, start = past[-1], future[0]
        if mae(before.grey, start.grey) < self.still:
            return None
        # Subjects can still move during a fade. Preserve local motion tolerance only when
        # the luminance/shape trajectory itself is consistent with a gradual light loss.
        if not self._possible_fade_onset(past[-2], before, start):
            return None
        limit = next(
            (i for i, f in enumerate(future) if f.time - start.time > self.max_span), len(future)
        )
        observed = future[:limit]
        if len(observed) < 5:
            return None
        differences = [
            mae(a.grey, b.grey) for a, b in zip([before, *observed], observed, strict=False)
        ]
        endpoint = next(
            (
                i - 1
                for i in range(1, len(observed) - 1)
                if max(differences[i : i + 2]) < self.still
            ),
            None,
        )
        if endpoint is None and eof and limit == len(future) and self._black(observed[-1]):
            endpoint = len(observed) - 1
        if endpoint is None:
            if eof and limit == len(future) and self._looks_like_open_fade(before, observed):
                return explain(
                    "UNCERTAIN",
                    start,
                    None,
                    0.67,
                    "EOF_INTERRUPTED",
                    {"before": [before], "active": observed},
                    last_visible_pts=str(observed[-1].frame.pts),
                    eof_interrupted=True,
                )
            return None
        if endpoint < 4 or observed[endpoint].time - start.time < Fraction(2, 25):
            return None
        after, active = observed[endpoint], observed[:endpoint]
        if any(
            b.time - a.time > Fraction(3, 25)
            for a, b in zip([before, *active], [*active, after], strict=True)
        ):
            return explain(
                "UNCERTAIN",
                start,
                None,
                0.66,
                "PTS_GAP_IN_TRANSITION",
                {"brackets": [before, after]},
            )
        luma_distance = mae(before.grey, after.grey)
        separation = mae(before.rgb, after.rgb)
        if separation < 0.05 or luma_distance < 0.043:
            return None
        rgb = np.stack([frame.rgb for frame in active])
        vector = after.rgb - before.rgb
        alpha = np.clip(
            np.mean((rgb - before.rgb) * vector, axis=(1, 2, 3)) / np.mean(vector**2), 0, 1
        )
        mixed = before.rgb + alpha[:, None, None, None] * vector
        blend_cost = float(np.abs(mixed - rgb).mean()) / separation
        hard_cost = float(
            np.minimum(
                np.abs(rgb - before.rgb).mean(axis=(1, 2, 3)),
                np.abs(rgb - after.rgb).mean(axis=(1, 2, 3)),
            ).mean()
            / separation
        )
        monotone = bool(np.all(np.diff(alpha) >= -0.05))
        supports = {"before": [before], "active": active, "after": [after]}
        details = {
            "blend_cost": blend_cost,
            "hard_cost": hard_cost,
            "duration_ms": float((after.time - start.time) * 1000),
            "monotone": monotone,
            "endpoint_is_last_displayed": eof and after is future[-1],
        }
        direction, trend, wipe_cost = self._wipe(before, active, after)
        if direction and trend >= 0.83 and wipe_cost < 0.13 and wipe_cost + 0.035 < blend_cost:
            return explain(
                "WIPE",
                start,
                after,
                0.92,
                "DIRECTIONAL_TILE_CROSSINGS",
                supports,
                **details,
                direction=direction,
                crossing_correlation=trend,
                edge_residual=wipe_cost,
            )
        if (
            not monotone
            or alpha[0] > 0.44
            or alpha[-1] < 0.59
            or blend_cost > 0.16
            or blend_cost + 0.04 >= hard_cost
        ):
            return None
        if self._black(before) and after.texture >= 0.034:
            kind: Label = "FADE_IN"
        elif self._black(after) and before.texture >= 0.034:
            kind = "FADE_OUT"
        elif (
            before.texture >= 0.034
            and after.texture >= 0.034
            and self._independent_states(before, after)
        ):
            kind = "DISSOLVE"
        else:
            return None
        return explain(
            kind,
            start,
            after,
            0.91,
            "TRANSITION_TEMPLATE_BEATS_ABRUPT_TWO_STATE",
            supports,
            **details,
        )

    @staticmethod
    def _black(observation: Observation) -> bool:
        return observation.texture < 0.018 and observation.luminance < 0.10

    @staticmethod
    def _independent_states(a: Observation, b: Observation) -> bool:
        from coshot_explain.signals import shape_correlation

        return shape_correlation(a, b) < 0.90

    @staticmethod
    def _looks_like_open_fade(before: Observation, observed: list[Observation]) -> bool:
        last = observed[-1]
        values = np.array([before.luminance, *(f.luminance for f in observed)])
        steps = np.diff(values)
        trend = float(np.corrcoef(np.arange(len(values)), values)[0, 1])
        return (
            before.luminance - last.luminance > 0.07
            and last.texture < 0.90 * before.texture
            and trend < -0.80
            and float(np.mean(steps <= 0.004)) >= 0.78
            and float(np.max(np.maximum(steps, 0.0))) <= 0.025
        )

    def _possible_fade_onset(
        self, earlier: Observation, before: Observation, start: Observation
    ) -> bool:
        if mae(before.grey, start.grey) <= self.still:
            return False
        previous_step = mae(earlier.grey, before.grey)
        if previous_step <= self.still:
            return True
        from coshot_explain.signals import shape_correlation

        luminance_consistent = (
            before.luminance <= earlier.luminance + 0.001
            and start.luminance <= before.luminance + 0.001
            and before.luminance - start.luminance >= 0.004
        )
        structure_consistent = shape_correlation(before, start) >= 0.88
        local_motion_is_small = previous_step <= 0.026
        return luminance_consistent and structure_consistent and local_motion_is_small

    @staticmethod
    def _wipe(
        before: Observation, active: list[Observation], after: Observation
    ) -> tuple[str, float, float]:
        delta = after.blocks - before.blocks
        denominator = np.mean(delta**2, axis=1)
        valid = denominator > 0.003
        if np.count_nonzero(valid) < 30:
            return "", 0.0, 1.0
        states = np.stack([f.blocks for f in [*active, after]])
        progress = np.mean((states - before.blocks) * delta, axis=2) / np.maximum(denominator, 1e-8)
        crossing = np.argmax(progress[:, valid] >= 0.5, axis=0)
        if np.ptp(crossing) < 4:
            return "", 0.0, 1.0
        yi, xi = np.indices((8, 8))
        trends = [float(np.corrcoef(crossing, ax.ravel()[valid])[0, 1]) for ax in (xi, yi)]
        best = int(np.argmax(np.abs(trends)))
        cost = float(
            np.minimum(np.abs(states - before.blocks), np.abs(states - after.blocks)).mean()
            / np.abs(delta).mean()
        )
        names = (("LEFT_TO_RIGHT", "RIGHT_TO_LEFT"), ("TOP_TO_BOTTOM", "BOTTOM_TO_TOP"))
        return names[best][int(trends[best] < 0)], abs(trends[best]), cost
