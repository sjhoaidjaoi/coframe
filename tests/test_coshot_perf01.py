# ruff: noqa: E402 - skip if optional experimental dependencies are unavailable

from __future__ import annotations

import warnings
from collections import deque
from fractions import Fraction

import pytest

pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from coframe_contracts.time import TimeBase, ticks_to_us
from coshot.features import CHANNELS, TILES, FrameFeatures
from coshot_explain_v023.core import _background, _nearest_anchor
from shot_baselines.contracts import FrameIdentity


@pytest.mark.parametrize("count", [0, 3, 4, 23, 24, 128])
def test_background_matches_nanmedian_reference(count: int) -> None:
    rng = np.random.default_rng(2301)
    shape = (len(CHANNELS), TILES)
    values = rng.uniform(0, 1, (count, *shape)).astype(np.float32)
    if count:
        values[:, 0, 0] = np.nan
        values[1:, 0, 1] = np.nan
        values[::2, 0, 2] = np.nan
        values[:, 0, 3] = 0
    floors = np.array([0.022, 0.065, 0.085], dtype=np.float32)[:, None]
    if count < 4:
        reference_center = np.zeros(shape, dtype=np.float32)
        reference_scale = floors
    else:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="All-NaN slice encountered")
            median = np.nanmedian(values, axis=0)
            mad = np.nanmedian(np.abs(values - median), axis=0)
        reference_center = np.nan_to_num(median)
        reference_scale = np.maximum(1.4826 * np.nan_to_num(mad), floors)

    actual = _background(list(values))

    assert actual.count == count
    np.testing.assert_array_equal(actual.center.view(np.uint32), reference_center.view(np.uint32))
    np.testing.assert_array_equal(actual.scale.view(np.uint32), reference_scale.view(np.uint32))


def test_anchor_search_matches_exact_vfr_reference_with_newest_tie_break() -> None:
    base = TimeBase(7, 90_000)
    points = (-10_005, -10_001, -9_997, -9_819, -9_545)
    empty = np.empty(0, dtype=np.float32)
    frames = deque(
        FrameFeatures(
            FrameIdentity(
                asset_id="perf-vfr",
                source_sha256="a" * 64,
                source_stream_index=0,
                frame_index=index,
                pts=point,
                time_base_num=base.numerator,
                time_base_den=base.denominator,
                first_pts=points[0],
                source_time_us=ticks_to_us(point, base),
                relative_time_us=ticks_to_us(point - points[0], base),
            ),
            empty,
            empty,
            empty,
            empty,
            empty,
            empty,
        )
        for index, point in enumerate(points)
    )
    units_per_tick = base.numerator * 1000
    midpoint = (points[1] + points[2]) * units_per_tick // 2
    targets = (
        points[0] * units_per_tick - 1,
        points[0] * units_per_tick,
        midpoint - 1,
        midpoint,
        midpoint + 1,
        points[3] * units_per_tick,
        points[-1] * units_per_tick + 1,
    )
    for target in targets:
        exact_time = Fraction(target, base.denominator * 1000)
        expected = min(
            reversed(frames), key=lambda frame: abs(frame.frame.source_time - exact_time)
        )
        assert _nearest_anchor(frames, target, units_per_tick) is expected
