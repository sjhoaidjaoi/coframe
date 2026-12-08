"""B2 math, display ordering, comparison fixtures, and publication tests."""

import json
import math
import shutil
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest

pytest.importorskip("cv2")

import cv2
import numpy as np

from coframe_contracts.time import TimeBase
from coframe_evaluation.shot_baselines import b2_evaluation, b2_runner
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import Dataset, InputError
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.b2_hsv_histogram import (
    B2Detector,
    B2InputError,
    B2Parameters,
    bgr_to_hsv,
    bhattacharyya_distance,
    histogram_counts,
    normalize_l1,
)
from shot_baselines.contracts import Detection, FrameSample, ShotDetector
from test_b1_grayscale_diff import _frame
from test_shot_baseline_input import fixture_input, make_video

ROOT = Path(__file__).resolve().parents[1]
BASELINE = B2Parameters((18, 8, 8), 0.35)
RED = (0, 0, 255)
BLUE = (255, 0, 0)


def detect(frames, config=BASELINE):
    detector: ShotDetector = B2Detector()
    return list(detector.detect(frames, config.as_parameters()))


def test_bgr_to_hsv_and_open_upper_bin_limits():
    frame = _frame(0, [RED, (0, 255, 0), BLUE, (255, 255, 255)])
    assert bgr_to_hsv(frame).reshape(-1, 3).tolist() == [
        [0, 255, 255],
        [60, 255, 255],
        [120, 255, 255],
        [0, 0, 255],
    ]
    hsv = np.array([[[0, 0, 0], [179, 255, 255]]], dtype=np.uint8)
    counts = histogram_counts(hsv, BASELINE)
    assert len(counts) == 18 * 8 * 8
    assert np.flatnonzero(counts).tolist() == [0, len(counts) - 1]
    probabilities = normalize_l1(counts)
    assert probabilities.sum() == 1 and probabilities[0] == probabilities[-1] == 0.5


def test_hand_computed_distance_and_invariance_to_count_scale():
    p = np.array([4, 0], dtype=np.float64)
    q = np.array([4, 12], dtype=np.float64)
    score = bhattacharyya_distance(np.sqrt(normalize_l1(p)), np.sqrt(normalize_l1(q)))
    expected = math.sqrt(1 - math.sqrt(1 / 4))
    assert score == pytest.approx(expected)
    for left, right in ((p, q), (3 * p, 9 * q)):
        assert cv2.compareHist(
            left.astype("float32"), right.astype("float32"), cv2.HISTCMP_BHATTACHARYYA
        ) == pytest.approx(expected)
    with pytest.raises(B2InputError, match="B2_HISTOGRAM_MASS_INVALID"):
        normalize_l1(np.zeros(2, dtype=np.float64))


@pytest.mark.parametrize(
    "case,pixels,found",
    [
        ("identical", [[RED] * 4, [RED] * 4], []),
        ("disjoint", [[RED] * 4, [BLUE] * 4], [1]),
        ("dark-to-light same hue", [[(0, 0, 48)] * 4, [RED] * 4], [1]),
        ("layout swap", [[RED, RED, BLUE, BLUE], [BLUE, BLUE, RED, RED]], []),
        ("low brightness disjoint colors", [[(0, 0, 24)] * 4, [(24, 0, 0)] * 4], [1]),
        ("high brightness disjoint colors", [[RED] * 4, [(0, 255, 0)] * 4], [1]),
        ("flash and recovery", [[RED] * 4, [255] * 4, [RED] * 4], [1, 2]),
        ("motion with fixed histogram", [[RED, BLUE, BLUE, BLUE], [BLUE, RED, BLUE, BLUE]], []),
        ("occluder fills screen", [[RED] * 4, [0] * 4, [RED] * 4], [1, 2]),
        ("gradual value crosses a bin", [[(0, 0, v)] * 4 for v in (29, 30, 31, 32, 33)], [3]),
        ("one frame", [[RED] * 4], []),
        ("empty", [], []),
    ],
)
def test_paired_frame_cases(case, pixels, found):
    events = detect([_frame(i, values) for i, values in enumerate(pixels)])
    assert [event.start.frame_index for event in events] == found, case


def test_hs_ablation_ignores_value_and_exact_threshold_ties():
    frames = [_frame(0, [(0, 0, 45)] * 4), _frame(1, [RED] * 4)]
    assert not detect(frames, B2Parameters((18, 8), 0.35, "HS"))
    assert detect(frames, B2Parameters((18, 8, 8), 1.0))[0].score == 1
    assert (
        detect([frames[0], _frame(1, [(0, 0, 45)] * 4)], B2Parameters((18, 8, 8), 0.0))[0].score
        == 0
    )


@pytest.mark.parametrize(
    "channels,bins,threshold",
    [
        ("HSV", (18, 8), 0.2),
        ("HS", (18, 8, 8), 0.2),
        ("RGB", (18, 8, 8), 0.2),
        ("HSV", (0, 8, 8), 0.2),
        ("HSV", (18, 8, 8), -0.2),
        ("HSV", (18, 8, 8), 1.1),
        ("HSV", (18, 8, 8), math.nan),
        ("HSV", (18, 8, 8), True),
        ("HSV", (180, 256, 256), 0.2),
    ],
)
def test_rejects_bad_configuration(channels, bins, threshold):
    with pytest.raises(ValueError):
        B2Parameters.from_mapping({"channels": channels, "bins": bins, "threshold": threshold})


def test_rejects_invalid_sample_geometry_source_or_order():
    first = _frame(0, [RED] * 4)
    with pytest.raises(ValueError, match="payload size"):
        FrameSample(first.metadata, b"\x00")
    with pytest.raises(B2InputError, match="B2_FRAME_TYPE_INVALID"):
        detect([None])
    with pytest.raises(B2InputError, match="B2_IMAGE_GEOMETRY"):
        detect([first, _frame(1, [BLUE] * 6, size=(3, 2))])
    with pytest.raises(B2InputError, match="B2_SOURCE_CHANGED"):
        detect([first, _frame(1, [BLUE] * 4, stream=1)])
    with pytest.raises(B2InputError, match="B2_DISPLAY_ORDER_INVALID"):
        detect([first, _frame(2, [BLUE] * 4)])


def test_large_nonzero_vfr_pts_and_jsonl_round_trip(tmp_path):
    start = 2**56 + 13
    base = TimeBase(1, 90_000)
    frames = [
        _frame(i, [color] * 4, first=start, pts=start + offset, base=base)
        for i, (offset, color) in enumerate([(0, RED), (111, BLUE), (488, RED)])
    ]
    events = detect(frames)
    assert events == detect(frames, B2Parameters.from_mapping(BASELINE.as_parameters()))
    assert len({event.detection_id for event in events}) == 2
    assert [event.start.pts for event in events] == [start + 111, start + 488]
    assert events[0].start.source_time == Fraction(start + 111, 90_000)
    path = tmp_path / "detections.jsonl"
    path.write_text("".join(event.model_dump_json() + "\n" for event in events), encoding="utf-8")
    lines = path.read_text().splitlines()
    assert json.loads(lines[0])["start"]["pts"] == str(start + 111)
    assert [Detection.model_validate_json(line) for line in lines] == events


def test_locked_ffmpeg_b_frames_with_irregular_nonzero_display_pts(tmp_path):
    tools = MediaToolchain.load(ROOT)
    path = make_video(
        tools,
        tmp_path,
        "b2-vfr",
        duration="1.2",
        filters="select='not(eq(n,2)+eq(n,8))',setpts=PTS+3/TB,"
        "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='gte(t,3.6)'",
    )
    source = fixture_input(tools, path)
    records = list(source.index.records())
    assert records[0].pts > 0
    assert len({b.pts - a.pts for a, b in pairwise(records)}) > 1
    assert '"picture_type":"B"' in source.index.path.read_text().replace(" ", "")
    target = next(record for record in records if record.source_time >= Fraction(36, 10))
    events = detect(decode_asset(source, tools, DecodeSettings(), DecodeTiming()))
    assert any(event.start == target for event in events)


def test_blind_and_validation_search_are_rejected_before_loading_a_profile():
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        b2_runner.resolve_profile(ROOT, "blind_test", None)
    with pytest.raises(InputError, match="B2_SEARCH_TRAIN_ONLY"):
        b2_runner.resolve_profile(ROOT, "validation", "hs-18x8-t020")
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        b2_evaluation.evaluate(None, ROOT, "blind_test")


def test_late_failure_rolls_back_asset_and_detector_has_no_label_access(monkeypatch, tmp_path):
    dataset = Dataset(DatasetPaths.from_repo(ROOT))
    keys = dataset.select(frozenset({"train"}), allow_public=False)[:2]
    assets = {
        key: dataset.open_asset(key, frozenset({"train"}), allow_public=False) for key in keys
    }
    monkeypatch.setattr(dataset, "open_asset", lambda key, *args, **kwargs: assets[key])
    monkeypatch.setattr(dataset, "paths", replace(dataset.paths, repo_root=tmp_path))
    monkeypatch.setattr(b2_runner, "_code_identity", lambda _: {})
    for relative in (b2_runner.SEARCH_PATH, b2_runner.EXPERIMENT_LOCK):
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)

    def mocked_decode(asset, tools, settings, timing):
        key = asset.index.summary.asset_id
        for i, color in enumerate((RED, BLUE, RED)):
            frame = _frame(i, [color] * 4)
            identity = frame.metadata.identity.model_copy(update={"asset_id": key})
            yield FrameSample(
                frame.metadata.model_copy(update={"identity": identity}), frame.pixels
            )
        if key == keys[1]:
            raise InputError("B2_LATE_TEST_DECODE_ERROR", "DECODE_FAILED")

    path_open = Path.open

    def reject_labels(path, *args, **kwargs):
        assert "labels" not in path.name and "reference" not in path.name
        return path_open(path, *args, **kwargs)

    monkeypatch.setattr(b2_runner, "decode_asset", mocked_decode)
    monkeypatch.setattr(Path, "open", reject_labels)
    path, success = b2_runner.run_detection(
        dataset,
        MediaToolchain.load(ROOT),
        "train",
        candidate="hsv-18x8x8-t020",
        run_id="rollback",
        asset_ids=keys,
    )
    assert not success
    events = [
        Detection.model_validate_json(row)
        for row in (path / "detections.jsonl").read_text().splitlines()
    ]
    assert len(events) == 2 and {event.start.asset_id for event in events} == {keys[0]}
    (failure,) = json.loads((path / "failure-report.json").read_text())["failures"]
    assert failure["error_code"] == "B2_LATE_TEST_DECODE_ERROR"
    assert not list(path.parent.glob(".pending-*"))
