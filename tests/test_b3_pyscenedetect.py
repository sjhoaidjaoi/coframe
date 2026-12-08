"""B3 PySceneDetect adapter, exact PTS mapping, and publication tests."""

import json
import shutil
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("scenedetect")

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.shot_baselines import b3_runner
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import Dataset, InputError
from coframe_evaluation.shot_baselines.preprocess import image_setup
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.b3_pyscenedetect import B3Detector, B3InputError, B3Parameters
from shot_baselines.contracts import (
    Detection,
    FrameIdentity,
    FrameMetadata,
    FrameSample,
    ShotDetector,
)
from test_shot_baseline_input import fixture_input, make_video

ROOT = Path(__file__).resolve().parents[1]
BASE = TimeBase(1, 25)
RED = (0, 0, 255)
BLUE = (255, 0, 0)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


def _frame(
    index,
    values,
    *,
    first=0,
    pts=None,
    size=(2, 2),
    stream=0,
    base=BASE,
):
    width, height = size
    image = image_setup(
        {"width": width, "height": height, "pix_fmt": "yuv420p"}, 256, synthetic=True
    ).image
    pts = first + index if pts is None else pts
    identity = FrameIdentity(
        asset_id="b3-synthetic-test",
        source_sha256="a" * 64,
        source_stream_index=stream,
        frame_index=index,
        pts=pts,
        first_pts=first,
        source_time_us=ticks_to_us(pts, base),
        relative_time_us=ticks_to_us(pts - first, base),
        time_base_num=base.numerator,
        time_base_den=base.denominator,
    )
    raw = bytes(
        component
        for value in values
        for component in (value if isinstance(value, tuple) else (value,) * 3)
    )
    return FrameSample(FrameMetadata(identity=identity, image=image), raw)


def _parameters():
    return B3Parameters(
        threshold=36.0,
        min_scene_len_seconds=0.6,
        delta_hue=1.0,
        delta_sat=1.0,
        delta_lum=1.0,
        delta_edges=0.0,
        luma_only=False,
        kernel_size=None,
        filter_mode="MERGE",
    )


def _detect(frames, parameters=None):
    detector: ShotDetector = B3Detector()
    return list(detector.detect(iter(frames), (parameters or _parameters()).as_parameters()))


def _colors(values, *, base=BASE, first=0):
    return [
        _frame(index, [value] * 4, base=base, first=first) for index, value in enumerate(values)
    ]


def test_ordinary_static_motion_flash_gradual_and_occlusion():
    ordinary = _detect(_colors([RED] * 20 + [BLUE] * 20))
    assert [event.start.frame_index for event in ordinary] == [20]
    assert ordinary[0].score >= 36

    assert _detect(_colors([RED] * 40)) == []

    motion = _colors([(80 + index % 4,) * 3 for index in range(40)])
    assert _detect(motion) == []

    flash = _detect(_colors([RED] * 20 + [WHITE] + [RED] * 19))
    assert [event.start.frame_index for event in flash] == [20]

    gradual = _detect(_colors([(0, 0, value) for value in range(255, 0, -8)]))
    assert gradual == []

    occlusion = _detect(_colors([RED] * 20 + [BLACK] + [RED] * 19))
    assert [event.start.frame_index for event in occlusion] == [20]


@pytest.mark.parametrize("size", [(2, 2), (40, 24)])
def test_low_and_high_resolution_input(size):
    width, height = size
    red = [RED] * (width * height)
    blue = [BLUE] * (width * height)
    frames = [_frame(index, red if index < 20 else blue, size=size) for index in range(40)]
    (event,) = _detect(frames)
    assert (event.start.frame_index, event.start.pts) == (20, 20)


def test_nonzero_large_and_irregular_display_pts_map_exactly():
    first = 2**56 + 13
    gaps = (3500, 5000, 6500, 8000)
    offsets = [0]
    for index in range(39):
        offsets.append(offsets[-1] + gaps[index % len(gaps)])
    frames = [
        _frame(
            index,
            [RED] * 4 if index < 20 else [BLUE] * 4,
            first=first,
            pts=first + offsets[index],
            base=TimeBase(1, 90_000),
        )
        for index in range(40)
    ]
    (event,) = _detect(frames)
    assert event.start == frames[20].metadata.identity
    assert event.start.pts == first + offsets[20]
    assert event.start.time_base_num == 1 and event.start.time_base_den == 90_000
    assert event.start.source_time == Fraction(event.start.pts, 90_000)
    assert event.evidence["mapping"] == "EXACT_RELATIVE_PTS_AND_TIME_BASE"


def test_single_empty_and_invalid_frame_inputs():
    assert _detect([]) == []
    assert _detect([_frame(0, [RED] * 4)]) == []
    with pytest.raises(B3InputError, match="B3_FRAME_TYPE_INVALID"):
        _detect([None])
    first = _frame(0, [RED] * 4)
    second = _frame(1, [BLUE] * 4, stream=1)
    with pytest.raises(B3InputError, match="B3_SOURCE_CHANGED"):
        _detect([first, second])
    with pytest.raises(B3InputError, match="B3_DISPLAY_ORDER_INVALID"):
        _detect([first, _frame(2, [BLUE] * 4)])
    with pytest.raises(B3InputError, match="B3_IMAGE_GEOMETRY"):
        _detect([first, _frame(1, [BLUE] * 6, size=(3, 2))])


def test_rejects_bad_configuration_and_keeps_contentdetector_frozen():
    parameters = _parameters().as_parameters()
    for name in ("threshold", "min_scene_len_seconds", "delta_hue"):
        with pytest.raises(ValueError):
            B3Parameters.from_mapping(
                {key: value for key, value in parameters.items() if key != name}
            )
    for name, value in (
        ("threshold", True),
        ("delta_hue", float("nan")),
        ("kernel_size", 2),
        ("filter_mode", "ADAPTIVE"),
    ):
        with pytest.raises(ValueError):
            B3Parameters.from_mapping({**parameters, name: value})
    assert _parameters().sha256 == B3Parameters.from_mapping(parameters).sha256


def test_jsonl_round_trip_and_repeatability():
    frames = _colors([RED] * 20 + [BLUE] * 20)
    first = _detect(frames)
    second = _detect(frames)
    assert first == second
    encoded = "".join(event.model_dump_json() + "\n" for event in first)
    decoded = [Detection.model_validate_json(line) for line in encoded.splitlines()]
    assert decoded == first
    assert json.loads(encoded)["start"]["pts"] == "20"


def test_upstream_late_cut_returns_exact_original_timecode():
    # A second above-threshold event inside the minimum scene length starts MERGE.
    # The eventual emitted cut is the last above-threshold frame, not the release frame.
    values = [RED] * 20 + [BLUE] + [WHITE] * 19 + [(0, 255, 0)] * 20
    events = _detect(_colors(values))
    assert [event.start.frame_index for event in events] == [20, 40]
    assert events[1].evidence["cut_returned_during_frame_index"] >= 55


def test_locked_ffmpeg_b_frames_vfr_and_display_identity(tmp_path):
    tools = MediaToolchain.load(ROOT)
    path = make_video(
        tools,
        tmp_path,
        "b3-vfr-bframes",
        duration="1.8",
        filters="drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='gte(t,1.0)',"
        "select='not(eq(n,2)+eq(n,8))',setpts=PTS+20/TB",
    )
    asset = fixture_input(tools, path)
    records = list(asset.index.records())
    assert len({right.pts - left.pts for left, right in pairwise(records)}) > 1
    target = next(record for record in records if record.source_time >= Fraction(21))
    events = list(
        B3Detector().detect(
            decode_asset(asset, tools, DecodeSettings(), DecodeTiming()),
            _parameters().as_parameters(),
        )
    )
    assert any(event.start == target for event in events), (
        [(record.frame_index, record.pts, float(record.source_time)) for record in records],
        [
            (event.start.frame_index, event.start.pts, float(event.start.source_time))
            for event in events
        ],
    )
    assert all(event.start == records[event.start.frame_index] for event in events)


def test_blind_split_is_rejected_before_configuration_or_media_access():
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        b3_runner.resolve_profile(ROOT, "blind_test", None)


def test_runner_late_failure_rolls_back_asset_and_does_not_open_labels(monkeypatch, tmp_path):
    dataset = Dataset(DatasetPaths.from_repo(ROOT))
    keys = dataset.select(frozenset({"train"}), allow_public=False)[:2]
    assets = {
        key: dataset.open_asset(key, frozenset({"train"}), allow_public=False) for key in keys
    }
    monkeypatch.setattr(dataset, "open_asset", lambda key, *args, **kwargs: assets[key])
    monkeypatch.setattr(dataset, "paths", replace(dataset.paths, repo_root=tmp_path))
    monkeypatch.setattr(b3_runner, "_code_identity", lambda _: {})
    for relative in (b3_runner.SEARCH_PATH, b3_runner.EXPERIMENT_LOCK):
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)

    def mocked_decode(asset, tools, settings, timing):
        key = asset.index.summary.asset_id
        for index in range(25):
            frame = _frame(index, [RED if index < 20 else BLUE] * 4)
            identity = frame.metadata.identity.model_copy(
                update={
                    "asset_id": key,
                    "source_sha256": asset.index.summary.source_sha256,
                }
            )
            yield FrameSample(
                frame.metadata.model_copy(update={"identity": identity}),
                frame.pixels,
            )
        if key == keys[1]:
            raise InputError("B3_LATE_TEST_DECODE_ERROR", "DECODE_FAILED")

    path_open = Path.open

    def reject_labels(path, *args, **kwargs):
        assert "labels" not in path.name and "reference" not in path.name
        return path_open(path, *args, **kwargs)

    monkeypatch.setattr(b3_runner, "decode_asset", mocked_decode)
    monkeypatch.setattr(Path, "open", reject_labels)
    path, success = b3_runner.run_detection(
        dataset,
        MediaToolchain.load(ROOT),
        "train",
        candidate="content-t036",
        run_id="b3-rollback",
        asset_ids=keys,
    )
    assert not success
    events = [
        Detection.model_validate_json(row)
        for row in (path / "detections.jsonl").read_text().splitlines()
    ]
    assert {event.start.asset_id for event in events} == {keys[0]}
    failures = json.loads((path / "failure-report.json").read_text())["failures"]
    assert failures[0]["error_code"] == "B3_LATE_TEST_DECODE_ERROR"
    assert not list(path.parent.glob(".pending-*"))
