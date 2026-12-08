"""B1 detector, exact scorer, and streaming publication regression tests."""

import itertools
import json
import math
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("cv2")

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.shot_baselines import b1_evaluation, b1_runner
from coframe_evaluation.shot_baselines.b1_evaluation import Counts, Window, negative_window_metrics
from coframe_evaluation.shot_baselines.b1_matching import Cut, match_cuts
from coframe_evaluation.shot_baselines.b1_runner import RunConfig
from coframe_evaluation.shot_baselines.decode import DecodeSettings
from coframe_evaluation.shot_baselines.inputs import Dataset, InputError
from coframe_evaluation.shot_baselines.preprocess import image_setup
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.b1_grayscale_diff import B1Detector, B1InputError, B1Parameters
from shot_baselines.contracts import (
    Detection,
    FrameIdentity,
    FrameMetadata,
    FrameSample,
    ShotDetector,
)
from test_shot_baseline_input import fixture_input, make_video

ROOT = Path(__file__).resolve().parents[1]
PARAMETERS = {"threshold": 0.20, "changed_pixel_delta": 24}
FIXTURE_TIME_BASE = TimeBase(1001, 90_000)


def _frame(index, values, *, first=0, pts=None, size=(2, 2), stream=0, base=FIXTURE_TIME_BASE):
    width, height = size
    image = image_setup(
        {"width": width, "height": height, "pix_fmt": "yuv420p"}, 256, synthetic=True
    ).image
    pts = first + index if pts is None else pts
    identity = FrameIdentity(
        asset_id="synthetic-test",
        source_sha256="a" * 64,
        source_stream_index=stream,
        first_pts=first,
        frame_index=index,
        pts=pts,
        time_base_num=base.numerator,
        time_base_den=base.denominator,
        source_time_us=ticks_to_us(pts, base),
        relative_time_us=ticks_to_us(pts - first, base),
    )
    raw = bytes(
        component
        for value in values
        for component in (value if isinstance(value, tuple) else (value,) * 3)
    )
    return FrameSample(FrameMetadata(identity=identity, image=image), raw)


def _colors(values):
    return [_frame(index, [value] * 4) for index, value in enumerate(values)]


def _detect(frames, parameters=PARAMETERS):
    detector: ShotDetector = B1Detector()
    return list(detector.detect(iter(frames), parameters))


@pytest.mark.parametrize(
    "difference,expect", [(0, False), (50, False), (51, True), (52, True), (255, True)]
)
def test_threshold_and_exact_equality(difference, expect):
    events = _detect(_colors([0, difference]))
    assert bool(events) == expect
    if expect:
        (event,) = events
        assert event.score == difference / 255.0
        assert event.evidence["mean_absolute_difference"] == difference
        assert event.evidence["threshold"] == 0.2
        assert event.start.frame_index == 1
        assert event.kind == "HARD_CUT"


def test_changed_ratio_is_diagnostic_and_cvtcolor_uses_bgr():
    black = _frame(0, [0] * 4)
    white_pixel = _frame(1, [255, 0, 0, 0])
    (event,) = _detect([black, white_pixel])
    assert event.score == event.evidence["changed_pixel_ratio"] == 0.25
    # Changed ratio is 1.0 and cannot override the below-threshold mean.
    assert not _detect(_colors([0, 30]))
    pure_blue = _frame(1, [(255, 0, 0)] * 4)
    pure_red = _frame(1, [(0, 0, 255)] * 4)
    assert not _detect([black, pure_blue])
    assert _detect([black, pure_red])[0].evidence["mean_absolute_difference"] == 76
    # Two different colors produce the same OpenCV grayscale level.
    assert not _detect([_frame(0, [(255, 0, 0)] * 4), _frame(1, [(0, 0, 97)] * 4)])


@pytest.mark.parametrize(
    "case,values,indices",
    [
        ("pure colour hard cut", [8, 8, 227, 227], [2]),
        ("low contrast cut", [20, 20, 60, 60], []),
        ("high contrast cut", [20, 250, 250], [1]),
        ("continuous motion", [[100, 0, 0, 0], [0, 100, 0, 0], [0, 0, 100, 0]], []),
        ("flash", [14, 255, 14], [1, 2]),
        ("gradual fade", [0, 30, 60, 90, 120, 150, 180], []),
        ("occlusion", [245, [0, 0, 245, 245], 245], [1, 2]),
        ("continuous shot", [45, 45, 45, 45], []),
        ("consecutive candidates", [0, 255, 0, 255, 0], [1, 2, 3, 4]),
        ("single frame", [100], []),
        ("empty", [], []),
    ],
)
def test_independent_miniature_pixel_fixtures(case, values, indices):
    frames = [
        _frame(i, [value] * 4 if isinstance(value, int) else value)
        for i, value in enumerate(values)
    ]
    assert [event.start.frame_index for event in _detect(frames)] == indices, case


def test_streams_without_looking_past_first_candidate():
    def stream():
        yield from _colors([0, 255])
        raise AssertionError("Detector consumed the whole sequence before yielding")

    result = B1Detector().detect(stream(), PARAMETERS)
    assert next(result).start.frame_index == 1


@pytest.mark.parametrize("value", [-0.01, 1.01, math.nan, math.inf, True, "0.2", None])
def test_invalid_threshold(value):
    with pytest.raises(ValueError):
        _detect(_colors([0, 255]), {**PARAMETERS, "threshold": value})


@pytest.mark.parametrize("delta", [0, 256, 1.0, True])
def test_invalid_changed_pixel_delta(delta):
    with pytest.raises(ValueError):
        _detect(_colors([0, 255]), {**PARAMETERS, "changed_pixel_delta": delta})


@pytest.mark.parametrize(
    "mode,code",
    [
        ("geometry", "B1_IMAGE_GEOMETRY_OR_PREPROCESSING_CHANGED"),
        ("stream", "B1_SOURCE_CHANGED"),
        ("skipped_frame", "B1_DISPLAY_ORDER_INVALID"),
        ("repeated_pts", "B1_DISPLAY_ORDER_INVALID"),
    ],
)
def test_invalid_adjacent_frame_has_no_candidate(mode, code):
    first, middle = _colors([0, 0])
    last = {
        "geometry": _frame(2, [255] * 6, size=(3, 2)),
        "stream": _frame(2, [255] * 4, stream=1),
        "skipped_frame": _frame(3, [255] * 4),
        "repeated_pts": _frame(2, [255] * 4, pts=1),
    }[mode]
    stream = B1Detector().detect([first, middle, last], PARAMETERS)
    with pytest.raises(B1InputError, match=code):
        next(stream)


def test_invalid_image_data_stays_out_of_detector():
    frame = _frame(0, [0] * 4)
    with pytest.raises(ValueError, match="payload size"):
        FrameSample(frame.metadata, b"\0")
    with pytest.raises(B1InputError, match="B1_FRAME_TYPE_INVALID"):
        _detect([frame, b"\0"])
    with pytest.raises(B1InputError, match="B1_FRAME_TYPE_INVALID"):
        _detect([None])


def test_nonzero_large_pts_vfr_and_detection_jsonl_roundtrip(tmp_path):
    first = 2**56 + 123
    frames = [
        _frame(i, [value] * 4, first=first, pts=first + advance, base=TimeBase(1, 90_000))
        for i, (advance, value) in enumerate([(0, 0), (30, 255), (97, 0), (114, 0)])
    ]
    events = _detect(frames)
    assert [event.start.pts for event in events] == [first + 30, first + 97]
    assert [event.start.source_time for event in events] == [
        Fraction(first + q, 90_000) for q in (30, 97)
    ]
    artifact = tmp_path / "detections.jsonl"
    artifact.write_text(
        "".join(event.model_dump_json() + "\n" for event in events), encoding="utf-8"
    )
    lines = artifact.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["start"]["pts"] == str(first + 30)
    assert [Detection.model_validate_json(line) for line in lines] == events


def test_config_hash_and_repeatability():
    parameter = B1Parameters.from_mapping(PARAMETERS)
    reordered = {"changed_pixel_delta": 24, "threshold": 0.20}
    assert parameter.sha256 == B1Parameters.from_mapping(reordered).sha256
    assert parameter.sha256 != B1Parameters(0.21, 24).sha256
    assert parameter.sha256 != B1Parameters(0.20, 25).sha256
    frames = _colors([0, 255, 0, 255])
    first = _detect(frames)
    assert first == _detect(frames, reordered)
    assert len({event.detection_id for event in first}) == 3


def test_ffmpeg_bframes_nonzero_pts_and_vfr_map_to_new_display_frame(tmp_path):
    from coframe_evaluation.shot_baselines.decode import DecodeTiming, decode_asset

    tools = MediaToolchain.load(ROOT)
    path = make_video(
        tools,
        tmp_path,
        "b1-display",
        duration="1.2",
        filters="select='not(eq(n,2)+eq(n,8))',setpts=PTS+3/TB,"
        "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='gte(t,3.6)'",
    )
    source = fixture_input(tools, path)
    raw = source.index.path.read_text()
    assert '"picture_type":"B"' in raw.replace(" ", "")
    frames = list(source.index.records())
    assert len({right.pts - left.pts for left, right in itertools.pairwise(frames)}) > 1
    assert frames[0].pts > 0
    events = _detect(decode_asset(source, tools, DecodeSettings(), DecodeTiming()))
    (event,) = events
    assert event.start == next(frame for frame in frames if frame.source_time >= Fraction(36, 10))


def test_matching_reassigns_for_cardinality_and_uses_exact_tolerance():
    forecasts = [Cut("p1", Fraction(100, 1000)), Cut("p2", Fraction(170, 1000))]
    refs = [Cut("r1", Fraction(50, 1000)), Cut("r2", Fraction(110, 1000))]
    matches = match_cuts(forecasts, refs, Fraction(70, 1000))
    assert [(p.key, r.key) for p, r in matches] == [("p1", "r1"), ("p2", "r2")]
    threshold = Fraction(1, 10)
    assert match_cuts([Cut("exact", threshold)], [Cut("zero", Fraction(0))], threshold)
    assert not match_cuts(
        [Cut("outside", threshold + Fraction(1, 10**10))], [Cut("zero", Fraction(0))], threshold
    )


def test_matching_priorities_agree_with_exhaustive_small_oracle():
    for sequence in itertools.product(range(3), repeat=5):
        predictions = [Cut(f"p{i}", Fraction(time)) for i, time in enumerate(sequence[:3])]
        references = [Cut(f"r{i}", Fraction(time)) for i, time in enumerate(sequence[3:])]
        for tolerance in map(Fraction, (0, 1, 2)):
            candidates = [
                (p, r) for p in predictions for r in references if abs(p.time - r.time) <= tolerance
            ]
            legal = [
                pairs
                for count in range(3)
                for pairs in itertools.combinations(candidates, count)
                if all(len({pair[index] for pair in pairs}) == count for index in (0, 1))
            ]
            expected = min(
                legal,
                key=lambda pairs: (
                    -len(pairs),
                    sum(abs(p.time - r.time) for p, r in pairs),
                    sorted((p.key, r.key) for p, r in pairs),
                ),
            )
            assert match_cuts(predictions[::-1], references[::-1], tolerance) == list(expected)


def test_absent_positive_metrics_and_overlapping_half_open_windows():
    no_positive = Counts(0, 2, 0).metrics()
    assert (no_positive["precision"], no_positive["recall"], no_positive["f1"]) == (
        None,
        None,
        None,
    )
    assert Counts(0, 0, 2).metrics()["f1"] == 0
    windows = [
        Window("FLASH_NEGATIVE", Fraction(0), Fraction(2)),
        Window("MOTION_NEGATIVE", Fraction(1), Fraction(3)),
    ]
    metrics = negative_window_metrics(
        windows,
        [
            Cut("in-both", Fraction(1)),
            Cut("end-excluded", Fraction(3)),
        ],
    )
    assert metrics["coverage_seconds_exact"] == "3"
    assert metrics["false_positives"] == 1 and metrics["false_positives_per_minute"] == 20
    assert metrics["windows_with_false_positives"] == 2


def test_train_grid_and_blind_gates():
    parameters = B1Parameters(0.20, 24)
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        RunConfig("blind_test", parameters, "frozen", "a" * 64)
    with pytest.raises(InputError, match="B1_SEARCH_TRAIN_ONLY"):
        RunConfig("validation", parameters, "train-grid", "a" * 64)
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        b1_evaluation.evaluate(None, Path("."), "blind_test")


def test_detection_has_no_label_access_and_late_failure_discards_rows(monkeypatch, tmp_path):
    dataset = Dataset(DatasetPaths.from_repo(ROOT))
    first, second = dataset.select(frozenset({"train"}), allow_public=False)[:2]
    assets = {
        key: dataset.open_asset(key, frozenset({"train"}), allow_public=False)
        for key in (first, second)
    }
    monkeypatch.setattr(dataset, "open_asset", lambda key, *args, **kwargs: assets[key])
    monkeypatch.setattr(dataset, "paths", replace(dataset.paths, repo_root=tmp_path))
    monkeypatch.setattr(b1_runner, "_code_identity", lambda _: {})
    lock = tmp_path / b1_runner.EXPERIMENT_LOCK
    lock.parent.mkdir(parents=True)
    lock.write_text("test")
    open_real = Path.open

    def guard(path, *args, **kwargs):
        assert "labels" not in path.name and "reference" not in path.name
        return open_real(path, *args, **kwargs)

    def decode(asset, tools, settings, timing):
        identity = asset.index.summary.asset_id
        for frame in _colors([0, 255, 0]):
            yield FrameSample(
                frame.metadata.model_copy(
                    update={
                        "identity": frame.metadata.identity.model_copy(
                            update={"asset_id": identity}
                        ),
                    }
                ),
                frame.pixels,
            )
        if identity == second:
            raise InputError("DECODE_TEST_LATE_FAILURE", "DECODE_FAILED")

    monkeypatch.setattr(Path, "open", guard)
    monkeypatch.setattr(b1_runner, "decode_asset", decode)
    config = RunConfig("train", B1Parameters(0.2, 24), "train-grid", "a" * 64)
    tools = MediaToolchain.load(ROOT)
    output, success = b1_runner.run_detection(
        dataset, tools, config, run_id="transaction-test", asset_ids=[first, second]
    )
    assert not success
    events = [
        Detection.model_validate_json(line)
        for line in (output / "detections.jsonl").read_text().splitlines()
    ]
    assert len(events) == 2 and all(event.start.asset_id == first for event in events)
    (failure,) = json.loads((output / "failure-report.json").read_text())["failures"]
    assert failure["asset_id"] == second and failure["error_code"] == "DECODE_TEST_LATE_FAILURE"
    assert failure["processed_frames"] == 3
