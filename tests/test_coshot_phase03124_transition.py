"""Regression tests for the final motion-aware fade candidate."""

from __future__ import annotations

import cv2
import numpy as np

from coshot_explain.signals import Observation, blocks
from coshot_explain_v023.exposure import ExposureDetector
from coshot_explain_v023.intervals import build_shot_intervals
from coshot_explain_v023.transition import TransitionDetector
from shot_baselines.contracts import FrameIdentity


def _identity(index: int) -> FrameIdentity:
    pts = index * 1000
    return FrameIdentity(
        asset_id="fixture",
        source_sha256="a" * 64,
        source_stream_index=0,
        frame_index=index,
        pts=pts,
        time_base_num=1,
        time_base_den=30_000,
        first_pts=0,
        source_time_us=round(pts * 1_000_000 / 30_000),
        relative_time_us=round(pts * 1_000_000 / 30_000),
        duration_pts=1000,
        duration_source="FROZEN_FRAME_INDEX",
    )


def _observation(index: int, image: np.ndarray) -> Observation:
    grey8 = np.asarray(image, dtype=np.uint8)
    grey = grey8.astype(np.float32) / 255
    return Observation(
        _identity(index),
        grey8,
        cv2.cvtColor(grey8, cv2.COLOR_GRAY2BGR).astype(np.float32) / 255,
        grey,
        blocks(grey),
        float(grey.mean()),
        float(grey.std()),
    )


def _scene() -> np.ndarray:
    image = np.zeros((128, 192), dtype=np.uint8)
    image[:] = 90
    cv2.rectangle(image, (20, 30), (70, 110), 180, -1)
    cv2.circle(image, (140, 50), 16, 230, -1)
    return image


def test_motion_fade_onset_uses_global_luminance_not_local_motion() -> None:
    scene = _scene()
    earlier = _observation(39, scene)
    before = _observation(40, scene + 1)
    moved_dark = (scene.astype(np.float32) * 0.88).astype(np.uint8)
    cv2.circle(moved_dark, (144, 52), 16, 200, -1)
    start = _observation(41, moved_dark)
    detector = TransitionDetector()
    assert detector._possible_fade_onset(earlier, before, start)
    assert detector.last_onset["selected_gate"] == "MOTION_AWARE"


def test_motion_without_luminance_change_is_not_fade_onset() -> None:
    scene = _scene()
    earlier = _observation(10, scene)
    before = _observation(11, scene)
    future = []
    for index in range(6):
        moved = scene.copy()
        cv2.circle(moved, (146 + index, 52), 16, 200, -1)
        future.append(_observation(12 + index, moved))
    detector = TransitionDetector()
    assert detector.evaluate([earlier, before], future, eof=False) is None


def test_abrupt_exposure_change_is_distinguished_from_structure() -> None:
    scene = _observation(1, _scene())
    darker = _observation(2, (_scene().astype(np.float32) * 0.78).astype(np.uint8))
    detector = ExposureDetector()
    result = detector.evaluate(scene, darker)
    assert result is not None
    assert result.kind == "EXPOSURE_CHANGE"
    changed = _scene()
    cv2.rectangle(changed, (5, 5), (90, 100), 25, -1)
    structural = _observation(3, changed)
    assert detector.evaluate(scene, structural) is None


def test_shot_intervals_cover_exact_frames_without_fabrication() -> None:
    frames = [_identity(index) for index in range(10)]
    decisions = [
        {
            "decision_id": "cut-5",
            "continuation_of": None,
            "anchor": {"frame_index": 5},
            "selected": {"kind": "HARD_CUT", "end_frame": None},
        },
        {
            "decision_id": "fade-7-9",
            "continuation_of": None,
            "anchor": {"frame_index": 7},
            "selected": {
                "kind": "FADE_OUT",
                "end_frame": {"frame_index": 9},
            },
        },
    ]
    rows = build_shot_intervals(
        frames,
        decisions,
        detector_version="coframe.coshot/v0.2.3",
        config_sha256="b" * 64,
    )
    assert [(row.start_frame_index, row.end_frame_index_exclusive) for row in rows] == [
        (0, 5),
        (5, 7),
        (7, 9),
        (9, 10),
    ]
    assert [row.segment_type for row in rows] == [
        "SHOT",
        "SHOT",
        "TRANSITION",
        "SHOT",
    ]
    assert rows[-1].end_pts == 10_000
    assert all(row.end_pts is not None for row in rows)


def test_empty_video_has_no_shot_interval() -> None:
    assert (
        build_shot_intervals(
            [],
            [],
            detector_version="coframe.coshot/v0.2.3",
            config_sha256="c" * 64,
        )
        == []
    )


def test_single_frame_uses_known_frozen_duration() -> None:
    rows = build_shot_intervals(
        [_identity(0)],
        [],
        detector_version="coframe.coshot/v0.2.3",
        config_sha256="d" * 64,
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.segment_type == "SHOT"
    assert row.start_frame_index == 0
    assert row.end_frame_index_exclusive == 1
    assert row.start_pts == 0
    assert row.end_pts == 1000
    assert row.end_source == "FROZEN_FRAME_DURATION"
