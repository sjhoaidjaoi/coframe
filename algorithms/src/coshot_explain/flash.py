"""Exposure trajectory and recovery tests for local or global flashes."""

from fractions import Fraction

import numpy as np

from coshot_explain.signals import Explanation, Observation, explain, mae, shape_correlation


class FlashDetector:
    def __init__(self, luma_threshold: float = 0.105, max_flash_ms: int = 230) -> None:
        self.threshold = luma_threshold
        self.max_flash = Fraction(max_flash_ms, 1000)

    def evaluate(self, past: list[Observation], future: list[Observation]) -> Explanation | None:
        if len(past) < 2 or len(future) < 3:
            return None
        before, start = past[-1], future[0]
        previous_change = mae(past[-2].grey, before.grey)
        luminance_rise = start.luminance - before.luminance
        if before.texture < 0.035:
            return None
        moving_background = previous_change > 0.035 or luminance_rise > 0.045
        if moving_background:
            pulse = self._motion_invariant_pulse(before, future)
            if pulse is not None:
                return pulse
        delta = start.blocks - before.blocks
        block_rise = delta.mean(axis=1)
        support = block_rise > self.threshold
        coverage = float(support.mean())
        if coverage >= 0.10 and start.time - before.time <= Fraction(1, 8):
            aligned = shape_correlation(before, start)
            # Constant additive light should retain texture inside an unclipped patch.
            predicted = np.minimum(before.blocks + block_rise[:, None], 1.0)
            affected_residual = mae(predicted[support], start.blocks[support])
            if aligned >= 0.86 or (coverage < 0.65 and affected_residual < 0.035):
                event = self._recovery(before, future, coverage, aligned, affected_residual)
                if event:
                    return event
        if abs(start.luminance - before.luminance) > 0.045:
            return None  # A large permanent step is not a continuous exposure ramp.
        lows = []
        for item in future:
            if item.time - before.time > Fraction(4, 5) or shape_correlation(before, item) < 0.965:
                break
            lows.append(item)
        if len(lows) < 5:
            return None
        values = np.array([before.luminance, *(i.luminance for i in lows)])
        direction = float(values[-1] - values[0])
        steps = np.diff(values) * np.sign(direction)
        active = np.flatnonzero(steps >= 0.0018)
        if (
            abs(direction) >= self.threshold
            and len(active) >= 4
            and not np.any(steps < -0.009)
            and float(steps.max()) < 0.055
            and active[0] <= 1
            and lows[int(active[-1])].texture / before.texture >= 0.62
            and lows[int(active[-1])].texture / before.texture <= 1.5
        ):
            last = min(int(active[-1]) + 1, len(future) - 1)
            if last > 0:
                return explain(
                    "EXPOSURE_CHANGE",
                    start,
                    future[last],
                    0.76,
                    "MONOTONIC_LIGHT_PRESERVED_TEXTURE",
                    {"before": [before], "active": future[:last], "after": [future[last]]},
                    luma_delta=direction,
                    monotone_steps=len(active),
                )
        return None

    def _motion_invariant_pulse(
        self, before: Observation, future: list[Observation]
    ) -> Explanation | None:
        """Detect a short global light pulse without requiring a stationary background."""
        start = future[0]
        rise = start.luminance - before.luminance
        if rise < self.threshold * 0.72:
            return None
        recovery: tuple[int, Observation] | None = None
        high = 0
        for index, item in enumerate(future[1:], start=1):
            if item.time - start.time > self.max_flash:
                break
            if item.luminance > before.luminance + self.threshold * 0.38:
                high += 1
                continue
            if item.luminance <= before.luminance + 0.035:
                recovery = (index, item)
                break
        if recovery is None or high < 1:
            return None
        index, after = recovery
        active = future[:index]
        if any(
            later.luminance > before.luminance + self.threshold * 0.45
            for later in future[index + 1 :]
            if later.time - start.time <= self.max_flash
        ):
            return None
        return explain(
            "FLASH",
            start,
            after,
            0.80,
            "GLOBAL_BRIGHT_PULSE_WITH_MOTION_INVARIANT_RECOVERY",
            {"before": [before], "active": active, "after": [after]},
            luminance_rise=rise,
            motion_invariant=True,
            recovery_luminance_delta=after.luminance - before.luminance,
            duration_ms=float((after.time - start.time) * 1000),
        )

    def _recovery(
        self,
        before: Observation,
        future: list[Observation],
        coverage: float,
        alignment: float,
        residual: float,
    ) -> Explanation | None:
        start = future[0]
        for index in range(1, len(future) - 1):
            item, following = future[index : index + 2]
            elapsed = item.time - start.time
            if elapsed > self.max_flash:
                break
            if (
                mae(before.rgb, item.rgb) <= 0.038
                and mae(before.rgb, following.rgb) <= 0.038
                and shape_correlation(before, item) >= 0.91
            ):
                for active in future[:index]:
                    offsets = (active.blocks - before.blocks).mean(axis=1, keepdims=True)
                    model = np.clip(before.blocks + offsets, 0, 1)
                    if (
                        mae(model, active.blocks) > 0.048
                        and shape_correlation(before, active) < 0.84
                    ):
                        return None
                return explain(
                    "FLASH",
                    start,
                    item,
                    0.91 if alignment >= 0.86 else 0.78,
                    "BRIGHT_PULSE_WITH_BACKGROUND_RECOVERY",
                    {"before": [before], "active": future[:index], "after": [item, following]},
                    coverage=coverage,
                    duration_ms=float(elapsed * 1000),
                    pulse_structure_correlation=alignment,
                    affected_residual=residual,
                    recovery_rgb_error=mae(before.rgb, item.rgb),
                    recovery_structure_correlation=shape_correlation(before, item),
                )
        return None
