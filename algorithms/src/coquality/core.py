"""Streaming multidimensional quality fusion and temporal risk localization."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Literal, cast

import numpy as np

from cokey.contracts import CokeyShot
from cokey.selector import validate_shots
from coquality.contracts import (
    COMPONENT_WEIGHTS,
    ComponentName,
    CoQualityConfig,
    CoQualityResult,
    InvalidInterval,
    QualityComponent,
    QualityWindow,
    RiskReason,
    UncertaintyFlag,
    UncertaintyInterval,
)
from coquality.features import FrameQualityAnalyzer, FrameQualitySignal
from shot_baselines.contracts import FrameSample

ALGORITHM_VERSION = "coframe.coquality/v0.1.1"
EDGE_UNCERTAINTY_WINDOW_US = 1_000_000
RISK_REASONS: tuple[RiskReason, ...] = (
    "BLUR_SUSPECTED",
    "BLACK_SCREEN",
    "UNDER_EXPOSED",
    "OVER_EXPOSED",
    "MOTION_UNSTABLE",
    "FREEZE_SUSPECTED",
    "OCCLUSION_SUSPECTED",
    "TRANSITION_RISK",
    "LOW_INFORMATION",
)


class CoQualityCancelled(RuntimeError):
    """Raised when the caller cancels a streaming quality run."""


@dataclass(slots=True)
class _WindowAccumulator:
    shot: CokeyShot
    start_us: int
    signals: list[FrameQualitySignal] = field(default_factory=list)

    @property
    def end_us(self) -> int:
        return self.signals[-1].identity.relative_time_us if self.signals else self.start_us

    @property
    def start_frame_index(self) -> int:
        return self.signals[0].identity.frame_index

    @property
    def end_frame_index_exclusive(self) -> int:
        return self.signals[-1].identity.frame_index + 1


def _median(values: Iterable[float | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    return float(np.median(present)) if present else None


def _component(
    *,
    unit: Literal["ratio", "score", "pixels", "count", "degrees", "microseconds"],
    method: str,
    raw: float | None,
    normalized: float | None,
    reliability: float,
    state: Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE"] = "AVAILABLE",
    detail_code: str | None = None,
) -> QualityComponent:
    return QualityComponent(
        unit=unit,
        method=method,
        raw=raw,
        normalized=normalized,
        state=state,
        reliability=float(np.clip(reliability, 0, 1)),
        detail_code=detail_code,
    )


def _motion_jitter(signals: list[FrameQualitySignal], config: CoQualityConfig) -> float | None:
    if len(signals) < 3:
        return None
    accelerations: list[float] = []
    rotations: list[float] = []
    for first, middle, last in zip(signals, signals[1:], signals[2:], strict=False):
        if (
            first.motion_stability is None
            or middle.motion_stability is None
            or last.motion_stability is None
            or first.motion_inlier_fraction is None
            or middle.motion_inlier_fraction is None
            or last.motion_inlier_fraction is None
            or middle.identity.frame_index != first.identity.frame_index + 1
            or last.identity.frame_index != middle.identity.frame_index + 1
        ):
            continue
        dt1 = (middle.identity.relative_time_us - first.identity.relative_time_us) / 1_000_000
        dt2 = (last.identity.relative_time_us - middle.identity.relative_time_us) / 1_000_000
        sample_dt = (dt1 + dt2) / 2
        if dt1 <= 0 or dt2 <= 0 or sample_dt <= 0:
            continue
        # A frame's affine translation describes the edge ending at that frame.
        vx1, vy1 = middle.motion_dx_fraction / dt1, middle.motion_dy_fraction / dt1
        vx2, vy2 = last.motion_dx_fraction / dt2, last.motion_dy_fraction / dt2
        acceleration = math.hypot(
            (vx2 - vx1) / sample_dt,
            (vy2 - vy1) / sample_dt,
        )
        accelerations.append(acceleration)
        rotations.append(
            abs((last.motion_rotation_degrees / dt2) - (middle.motion_rotation_degrees / dt1))
            / sample_dt
        )
    if not accelerations:
        return None
    linear = float(np.median(accelerations))
    angular = float(np.median(rotations))
    return linear + angular * 0.20


def _stable_id(prefix: str, payload: str) -> str:
    return hashlib.sha256(f"{prefix}:{payload}".encode()).hexdigest()


class CoQuality:
    """Analyze every bounded display frame, not only selected keyframes."""

    def run(
        self,
        samples: Iterable[FrameSample],
        shots: list[CokeyShot],
        config: CoQualityConfig,
        *,
        cancel: Callable[[], bool] | None = None,
    ) -> CoQualityResult:
        if not shots:
            return CoQualityResult(
                state="FAILED",
                asset_id="",
                source_sha256="0" * 64,
                source_stream_index=0,
                config_sha256=config.sha256,
                windows=(),
                invalid_intervals=(),
                uncertainty_intervals=(),
                frames_processed=0,
                unknown_window_count=0,
                reason="NO_SHOT_SEGMENTS",
            )
        validate_shots(shots)
        analyzer = FrameQualityAnalyzer(config)
        windows: list[QualityWindow] = []
        shot_index = 0
        accumulator: _WindowAccumulator | None = None
        previous_frame_index: int | None = None
        previous_pts: int | None = None
        expected_first_pts: int | None = None
        expected_time_base: tuple[int, int] | None = None
        final_signal: FrameQualitySignal | None = None
        frames_processed = 0

        def close_window(end_us: int | None = None) -> None:
            nonlocal accumulator
            if accumulator is None or not accumulator.signals:
                accumulator = None
                return
            windows.append(
                self._window_contract(
                    accumulator,
                    config,
                    end_us=end_us if end_us is not None else accumulator.end_us + 1,
                )
            )
            accumulator = None

        for sample in samples:
            if not isinstance(sample, FrameSample):
                raise TypeError("CoQuality input stream must yield FrameSample values")
            if cancel is not None and cancel():
                raise CoQualityCancelled("CoQuality analysis cancelled")
            identity = sample.metadata.identity
            if expected_first_pts is None:
                expected_first_pts = identity.first_pts
                expected_time_base = (identity.time_base_num, identity.time_base_den)
            if identity.first_pts != expected_first_pts:
                raise ValueError("CoQuality input changed first PTS while streaming")
            if (identity.time_base_num, identity.time_base_den) != expected_time_base:
                raise ValueError("CoQuality input changed time base while streaming")
            if previous_frame_index is None:
                if identity.frame_index != 0:
                    raise ValueError("CoQuality input must begin at display frame 0")
                if (
                    identity.asset_id != shots[0].asset_id
                    or identity.source_sha256 != shots[0].source_sha256
                    or identity.source_stream_index != shots[0].source_stream_index
                    or identity.pts != shots[0].start_pts
                    or identity.first_pts != shots[0].start_pts
                ):
                    raise ValueError("CoQuality first frame does not match the declared source")
            elif identity.frame_index != previous_frame_index + 1:
                raise ValueError("CoQuality input frames must be contiguous")
            if previous_pts is not None and identity.pts <= previous_pts:
                raise ValueError("CoQuality input PTS must strictly increase")
            previous_frame_index = identity.frame_index
            previous_pts = identity.pts
            frames_processed += 1

            while (
                shot_index < len(shots)
                and identity.frame_index >= shots[shot_index].end_frame_index_exclusive
            ):
                close_window(shots[shot_index].end_relative_time_us)
                shot_index += 1
            if shot_index >= len(shots):
                raise ValueError("CoQuality input contains frames beyond the declared shots")
            shot = shots[shot_index]
            if (
                identity.asset_id != shot.asset_id
                or identity.source_sha256 != shot.source_sha256
                or identity.source_stream_index != shot.source_stream_index
            ):
                raise ValueError("CoQuality frame source identity differs from its shot")
            if identity.frame_index < shot.start_frame_index:
                continue
            relative_us = identity.relative_time_us
            if not shot.start_relative_time_us <= relative_us < shot.end_relative_time_us:
                raise ValueError("CoQuality frame lies outside its half-open shot")
            if accumulator is not None:
                planned_end = min(
                    shot.end_relative_time_us,
                    accumulator.start_us + config.window_ms * 1000,
                )
                if accumulator.shot.interval_id != shot.interval_id or relative_us >= planned_end:
                    close_window(relative_us)
            if accumulator is None:
                accumulator = _WindowAccumulator(shot=shot, start_us=relative_us)
            signal = analyzer.analyze(sample)
            if (
                signal.identity.asset_id != shot.asset_id
                or not shot.start_frame_index
                <= signal.identity.frame_index
                < shot.end_frame_index_exclusive
            ):
                raise ValueError("CoQuality frame/candidate interval identity mismatch")
            accumulator.signals.append(signal)
            final_signal = signal
        if previous_frame_index is None:
            raise ValueError("CoQuality input stream was empty")
        last = shots[-1]
        if previous_frame_index + 1 < last.end_frame_index_exclusive:
            raise ValueError("CoQuality input ended before the trusted final frame index")
        if previous_frame_index + 1 > last.end_frame_index_exclusive:
            raise ValueError("CoQuality input exceeds the trusted final frame index")
        if (
            final_signal is None
            or final_signal.identity.relative_time_us >= last.end_relative_time_us
        ):
            raise ValueError("CoQuality EOF does not lie before the half-open source end")
        if (
            final_signal.identity.duration_pts is not None
            and last.end_pts is not None
            and final_signal.identity.pts + final_signal.identity.duration_pts != last.end_pts
        ):
            raise ValueError("CoQuality EOF contradicts the final trusted frame duration")
        close_window(last.end_relative_time_us)

        invalid = self._risk_intervals(windows, config)
        uncertainty = self._uncertainty_intervals(windows)
        first = shots[0]
        unknown_count = sum(row.state == "UNKNOWN" for row in windows)
        if not windows:
            state = "FAILED"
            reason = "NO_QUALITY_WINDOWS"
        elif unknown_count == len(windows):
            state = "UNKNOWN"
            reason = None
        elif unknown_count or invalid or uncertainty:
            state = "PARTIAL"
            reason = None
        else:
            state = "AVAILABLE"
            reason = None
        return CoQualityResult(
            state=cast(Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "FAILED"], state),
            asset_id=first.asset_id,
            source_sha256=first.source_sha256,
            source_stream_index=first.source_stream_index,
            config_sha256=config.sha256,
            windows=tuple(windows),
            invalid_intervals=tuple(invalid),
            uncertainty_intervals=tuple(uncertainty),
            frames_processed=frames_processed,
            unknown_window_count=unknown_count,
            reason=reason,
        )

    def _window_contract(
        self,
        accumulator: _WindowAccumulator,
        config: CoQualityConfig,
        *,
        end_us: int,
    ) -> QualityWindow:
        shot = accumulator.shot
        signals = accumulator.signals
        end_us = max(end_us, signals[-1].identity.relative_time_us + 1)
        end_us = min(end_us, shot.end_relative_time_us)
        covered_us = 0
        for index, signal in enumerate(signals):
            next_time = (
                signals[index + 1].identity.relative_time_us if index + 1 < len(signals) else end_us
            )
            covered_us += max(0, next_time - signal.identity.relative_time_us)
        coverage = float(np.clip(covered_us / max(end_us - accumulator.start_us, 1), 0, 1))

        sharpness_values = [row.sharpness for row in signals if row.sharpness is not None]
        exposure_values = [row.exposure for row in signals if row.exposure is not None]
        information_values = [row.visual_information for row in signals]
        jitter = _motion_jitter(signals, config)
        motion_valid = [row for row in signals if row.motion_stability is not None]
        fast_ratio = sum(row.motion_fast for row in signals) / len(signals)
        delta_rows = [row for row in signals if row.repeat_delta is not None]
        repeat_fraction = (
            sum(row.exact_repeat for row in delta_rows) / len(delta_rows) if delta_rows else 0.0
        )
        flat_fraction = float(np.median([row.dominant_flat_fraction for row in signals]))
        onset_fraction = sum(row.occlusion_onset for row in signals) / len(signals)
        occluded_frame_ratio = sum(
            row.dominant_flat_fraction >= config.dominant_flat_fraction
            and (
                row.mean_luma <= 0.16
                or row.dark_fraction >= 0.75
                or row.mean_luma >= 0.86
                or row.bright_fraction >= 0.75
            )
            for row in signals
        ) / len(signals)

        sharpness = (
            _component(
                unit="score",
                method="multiscale-gradient-texture/v1",
                raw=float(np.median([row.sharpness_raw for row in signals])),
                normalized=float(np.median(sharpness_values)),
                reliability=len(sharpness_values)
                / len(signals)
                * float(np.median([row.texture_evidence for row in signals])),
                state="AVAILABLE",
            )
            if sharpness_values
            else _component(
                unit="score",
                method="multiscale-gradient-texture/v1",
                raw=float(np.median([row.sharpness_raw for row in signals])),
                normalized=None,
                reliability=0,
                state="UNKNOWN",
                detail_code="LOW_TEXTURE_OR_DYNAMIC_RANGE",
            )
        )
        exposure = (
            _component(
                unit="score",
                method="luma-histogram-clipping/v1",
                raw=float(np.median([row.exposure_raw for row in signals])),
                normalized=float(np.median(exposure_values)),
                reliability=len(exposure_values) / len(signals),
            )
            if exposure_values
            else _component(
                unit="score",
                method="luma-histogram-clipping/v1",
                raw=None,
                normalized=None,
                reliability=0,
                state="UNKNOWN",
                detail_code="NO_LUMA_DYNAMIC_RANGE",
            )
        )
        if not config.motion_enabled:
            motion_state = "UNAVAILABLE"
            motion_score = None
            motion_detail = "ABLATION_REMOVED_MOTION_EVIDENCE"
            motion_reliability = 0.0
        elif jitter is None or len(motion_valid) < max(2, len(signals) // 3):
            motion_state = "UNKNOWN"
            motion_score = None
            motion_detail = (
                "FAST_MOTION_AMBIGUOUS" if fast_ratio >= 0.25 else "OPTICAL_FLOW_INSUFFICIENT"
            )
            motion_reliability = len(motion_valid) / len(signals)
        else:
            motion_state = "AVAILABLE"
            motion_score = float(np.exp(-jitter / config.motion_jitter_scale))
            motion_detail = None
            motion_reliability = (
                float(
                    np.median(
                        [
                            row.motion_inlier_fraction
                            for row in motion_valid
                            if row.motion_inlier_fraction is not None
                        ]
                    )
                )
                * len(motion_valid)
                / len(signals)
            )
        motion = _component(
            unit="score",
            method="sparse-lk-robust-affine-acceleration/v1",
            raw=jitter,
            normalized=motion_score,
            reliability=motion_reliability,
            state=cast(Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE"], motion_state),
            detail_code=motion_detail,
        )
        freeze = _component(
            unit="score",
            method="consecutive-frame-delta/v1",
            raw=repeat_fraction if delta_rows else None,
            normalized=float(np.clip(1 - repeat_fraction, 0, 1)) if delta_rows else None,
            reliability=len(delta_rows) / max(len(signals) - 1, 1),
            state="AVAILABLE" if delta_rows else "UNKNOWN",
            detail_code=None if delta_rows else "NO_PREVIOUS_FRAME",
        )
        occlusion_indicator = float(
            np.clip(
                0.78 * occluded_frame_ratio
                + 0.14 * max(0.0, (flat_fraction - 0.75) / 0.25)
                + 0.08 * min(1.0, onset_fraction * 2),
                0,
                1,
            )
        )
        occlusion = _component(
            unit="score",
            method="flat-region-onset/v1",
            raw=flat_fraction,
            normalized=float(1 - occlusion_indicator),
            reliability=1.0,
        )
        visual_information = _component(
            unit="score",
            method="texture-dynamic-gradient/v1",
            raw=float(np.median(information_values)),
            normalized=float(np.median(information_values)),
            reliability=1.0,
        )
        components = {
            "sharpness": sharpness,
            "exposure": exposure,
            "motion_stability": motion,
            "freeze_evidence": freeze,
            "occlusion_safety": occlusion,
            "visual_information": visual_information,
        }
        available = {
            name: component.normalized
            for name, component in components.items()
            if component.state in ("AVAILABLE", "PARTIAL") and component.normalized is not None
        }
        if config.missing_component_policy == "NEUTRAL_0_5":
            available = {
                name: (
                    component.normalized
                    if component.state in ("AVAILABLE", "PARTIAL")
                    and component.normalized is not None
                    else 0.5
                )
                for name, component in components.items()
            }
        technical_score: float | None
        if len(available) >= 2 and coverage >= config.minimum_usable_coverage:
            denominator = sum(COMPONENT_WEIGHTS[cast(ComponentName, name)] for name in available)
            technical_score = float(
                sum(
                    COMPONENT_WEIGHTS[cast(ComponentName, name)] * value
                    for name, value in available.items()
                )
                / denominator
            )
            state = "AVAILABLE" if len(available) == len(components) else "PARTIAL"
        else:
            technical_score = None
            state = "UNKNOWN"

        black_indicator = float(
            np.clip(
                0.55
                * np.clip(
                    (config.black_luma - float(np.median([row.mean_luma for row in signals])))
                    / config.black_luma,
                    0,
                    1,
                )
                + 0.45
                * np.clip(
                    (float(np.median([row.dark_fraction for row in signals])) - 0.90) / 0.10,
                    0,
                    1,
                ),
                0,
                1,
            )
        )
        sharpness_score = sharpness.normalized
        blur_indicator = (
            float(np.clip((0.55 - sharpness_score) / 0.32, 0, 1))
            if sharpness_score is not None
            else 0.0
        )
        under_indicator = float(
            max(
                np.clip(
                    float(np.median([row.dark_fraction for row in signals]))
                    * (1 - float(np.median(information_values)))
                    * np.clip((0.50 - (exposure.normalized or 0.0)) / 0.50, 0, 1),
                    0,
                    1,
                ),
                0.75
                * float(
                    np.mean([row.dark_fraction >= config.severe_dark_fraction for row in signals])
                )
                * np.clip((0.50 - (exposure.normalized or 0.0)) / 0.50, 0, 1)
                + 0.25 * (1 - (exposure.normalized or 0.0)),
            )
        )
        over_indicator = float(
            np.clip(
                0.65 * float(np.median([row.bright_fraction for row in signals]))
                + 0.35 * float(np.median([row.clipped_fraction for row in signals]))
                + 0.20 * (1 - (exposure.normalized or 0.0)),
                0,
                1,
            )
        )
        motion_indicator = float(1 - motion_score) if motion_score is not None else 0.0
        freeze_indicator = (
            repeat_fraction
            if sharpness_score is not None
            and repeat_fraction >= 0.90
            and len(delta_rows) >= max(2, config.min_window_frames - 1)
            else 0.0
        )
        transition_indicator = 1.0 if shot.interval_kind == "TRANSITION" else 0.0
        low_information = (
            float(1 - float(np.median(information_values)))
            if exposure.state not in ("AVAILABLE", "PARTIAL")
            else 0.0
        )
        indicators = {
            "BLUR_SUSPECTED": blur_indicator,
            "BLACK_SCREEN": black_indicator,
            "UNDER_EXPOSED": under_indicator,
            "OVER_EXPOSED": over_indicator,
            "MOTION_UNSTABLE": motion_indicator,
            "FREEZE_SUSPECTED": freeze_indicator,
            "OCCLUSION_SUSPECTED": occlusion_indicator,
            "TRANSITION_RISK": transition_indicator,
            "LOW_INFORMATION": low_information,
        }
        risk_flags = tuple(
            reason for reason in RISK_REASONS if indicators[reason] >= config.risk_enter
        )
        uncertainty: list[str] = []
        near_start = (
            accumulator.start_us <= shot.start_relative_time_us + EDGE_UNCERTAINTY_WINDOW_US
        )
        near_end = end_us >= shot.end_relative_time_us - EDGE_UNCERTAINTY_WINDOW_US
        for flag in shot.uncertainty_flags:
            whole_shot = (flag == "TRANSITION_INTERVAL" and shot.interval_kind == "TRANSITION") or (
                flag == "SHORT_INTERVAL"
                and shot.end_relative_time_us - shot.start_relative_time_us
                <= 2 * EDGE_UNCERTAINTY_WINDOW_US
            )
            edge = flag in {
                "UPSTREAM_UNCERTAIN_NEAR_BOUNDARY",
                "BOUNDARY_GUARD_APPLIED",
            } and (near_start or near_end)
            if whole_shot or edge:
                uncertainty.append(flag)
        if sharpness.state == "UNKNOWN":
            uncertainty.append("LOW_TEXTURE_CONTRAST_UNKNOWN")
        if motion.state == "UNKNOWN":
            uncertainty.append(
                "FAST_MOTION_AMBIGUOUS" if fast_ratio >= 0.25 else "OPTICAL_FLOW_INSUFFICIENT"
            )
        if freeze_indicator > 0:
            uncertainty.append("INTENTIONAL_DARK_OR_STATIC_UNVERIFIED")
        uncertainty = list(dict.fromkeys(uncertainty))
        evidence_codes = tuple(
            code
            for code, enabled in (
                ("MULTISCALE_SHARPNESS", sharpness.state == "AVAILABLE"),
                ("LUMA_CLIPPING", True),
                ("ROBUST_AFFINE_FLOW", motion.state == "AVAILABLE"),
                ("CONSECUTIVE_REPEAT", delta_rows != []),
                ("FLAT_REGION_ONSET", occlusion_indicator > 0),
                ("TEMPORAL_WINDOW", True),
            )
            if enabled
        )
        payload = (
            f"{ALGORITHM_VERSION}:{config.sha256}:{shot.asset_id}:{shot.source_sha256}:"
            f"{shot.source_stream_index}:{shot.interval_id}:{accumulator.start_us}:{end_us}"
        )
        return QualityWindow(
            quality_window_id=_stable_id("quality-window", payload),
            asset_id=shot.asset_id,
            source_sha256=shot.source_sha256,
            source_stream_index=shot.source_stream_index,
            config_sha256=config.sha256,
            start_us=accumulator.start_us,
            end_us=end_us,
            shot_interval_id=shot.interval_id,
            interval_kind=shot.interval_kind,
            start_frame_index=accumulator.start_frame_index,
            end_frame_index_exclusive=accumulator.end_frame_index_exclusive,
            sample_count=len(signals),
            coverage=coverage,
            state=cast(Literal["AVAILABLE", "PARTIAL", "UNKNOWN", "UNAVAILABLE"], state),
            components=cast("dict[ComponentName, QualityComponent]", components),
            technical_quality_score=technical_score,
            risk_flags=risk_flags,
            risk_indicators=cast("dict[RiskReason, float]", indicators),
            uncertainty_flags=cast("tuple[UncertaintyFlag, ...]", tuple(uncertainty)),
            evidence_codes=evidence_codes,
        )

    def _risk_intervals(
        self,
        windows: list[QualityWindow],
        config: CoQualityConfig,
    ) -> list[InvalidInterval]:
        intervals: list[InvalidInterval] = []
        for reason in RISK_REASONS:
            by_shot: dict[str, list[QualityWindow]] = {}
            for window in windows:
                by_shot.setdefault(window.shot_interval_id, []).append(window)
            for shot_rows in by_shot.values():
                active: list[QualityWindow] = []
                below = 0
                candidates: list[list[QualityWindow]] = []
                for window in shot_rows:
                    value = window.risk_indicators[reason]
                    if not active:
                        if value >= config.risk_enter:
                            active = [window]
                        continue
                    previous_end = active[-1].end_us
                    if window.start_us - previous_end > config.merge_gap_ms * 1000:
                        candidates.append(active)
                        active = []
                        below = 0
                        if value >= config.risk_enter:
                            active = [window]
                        continue
                    if value >= config.risk_exit:
                        active.append(window)
                        below = 0
                    else:
                        below += 1
                        if below >= config.risk_exit_windows:
                            candidates.append(active)
                            active = []
                            below = 0
                if active:
                    candidates.append(active)
                merged: list[list[QualityWindow]] = []
                for candidate in candidates:
                    if (
                        merged
                        and candidate[0].start_us - merged[-1][-1].end_us
                        <= config.merge_gap_ms * 1000
                    ):
                        merged[-1].extend(candidate)
                    else:
                        merged.append(candidate)
                for support in merged:
                    start_us = support[0].start_us
                    end_us = support[-1].end_us
                    minimum_duration_ms = (
                        config.freeze_min_duration_ms
                        if reason == "FREEZE_SUSPECTED"
                        else config.min_risk_duration_ms
                    )
                    if end_us - start_us < minimum_duration_ms * 1000:
                        continue
                    first = support[0]
                    shot_rows = by_shot[first.shot_interval_id]
                    shot_duration = shot_rows[-1].end_us - shot_rows[0].start_us
                    if (
                        reason == "FREEZE_SUSPECTED"
                        and shot_duration > 0
                        and (end_us - start_us) / shot_duration > 0.85
                    ):
                        continue
                    if reason == "FREEZE_SUSPECTED":
                        support_ids = {row.quality_window_id for row in support}
                        positions = [
                            index
                            for index, row in enumerate(shot_rows)
                            if row.quality_window_id in support_ids
                        ]
                        if not positions:
                            continue
                        first_position = min(positions)
                        last_position = max(positions)
                        has_motion_before = any(
                            row.risk_indicators[reason] < config.risk_exit
                            for row in shot_rows[:first_position]
                        )
                        has_motion_after = any(
                            row.risk_indicators[reason] < config.risk_exit
                            for row in shot_rows[last_position + 1 :]
                        )
                        if not (has_motion_before and has_motion_after):
                            continue
                    severity = max(row.risk_indicators[reason] for row in support)
                    payload = (
                        f"{ALGORITHM_VERSION}:{config.sha256}:{first.asset_id}:"
                        f"{first.source_sha256}:{first.source_stream_index}:{reason}:"
                        f"{start_us}:{end_us}:" + ",".join(row.quality_window_id for row in support)
                    )
                    intervals.append(
                        InvalidInterval(
                            invalid_interval_id=_stable_id("invalid-interval", payload),
                            asset_id=first.asset_id,
                            source_sha256=first.source_sha256,
                            source_stream_index=first.source_stream_index,
                            config_sha256=config.sha256,
                            start_us=start_us,
                            end_us=end_us,
                            shot_interval_id=first.shot_interval_id,
                            reason=reason,
                            supporting_window_ids=tuple(row.quality_window_id for row in support),
                            severity=severity,
                            uncertainty_flags=tuple(
                                dict.fromkeys(
                                    flag for row in support for flag in row.uncertainty_flags
                                )
                            ),
                        )
                    )
        return sorted(
            intervals,
            key=lambda row: (row.start_us, row.end_us, row.reason, row.invalid_interval_id),
        )

    @staticmethod
    def _uncertainty_intervals(windows: list[QualityWindow]) -> list[UncertaintyInterval]:
        grouped: list[list[QualityWindow]] = []
        for window in windows:
            has_uncertainty = window.state == "UNKNOWN" or bool(window.uncertainty_flags)
            if not has_uncertainty:
                continue
            if (
                grouped
                and grouped[-1][-1].shot_interval_id == window.shot_interval_id
                and window.start_us == grouped[-1][-1].end_us
            ):
                grouped[-1].append(window)
            else:
                grouped.append([window])
        output: list[UncertaintyInterval] = []
        for rows in grouped:
            first = rows[0]
            codes = tuple(
                dict.fromkeys(
                    code
                    for row in rows
                    for code in (
                        *row.uncertainty_flags,
                        *(
                            component.detail_code
                            for component in row.components.values()
                            if component.detail_code is not None
                        ),
                    )
                )
            )
            payload = (
                f"{first.asset_id}:{first.source_sha256}:{first.source_stream_index}:"
                f"{first.start_us}:{rows[-1].end_us}:"
                + ",".join(row.quality_window_id for row in rows)
            )
            output.append(
                UncertaintyInterval(
                    uncertainty_interval_id=_stable_id("quality-uncertainty", payload),
                    asset_id=first.asset_id,
                    source_sha256=first.source_sha256,
                    source_stream_index=first.source_stream_index,
                    config_sha256=first.config_sha256,
                    start_us=first.start_us,
                    end_us=rows[-1].end_us,
                    shot_interval_id=first.shot_interval_id,
                    supporting_window_ids=tuple(row.quality_window_id for row in rows),
                    reason_codes=codes,
                )
            )
        return output


__all__ = ["ALGORITHM_VERSION", "RISK_REASONS", "CoQuality", "CoQualityCancelled"]
