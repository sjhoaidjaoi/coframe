"""Phase 03.1.1.1 contract, media, and publication checks."""

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest
from pydantic import ValidationError

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.shot_baselines import batch, decode
from coframe_evaluation.shot_baselines.batch import BatchConfig
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, Sideband
from coframe_evaluation.shot_baselines.inputs import (
    DEVELOPMENT_SPLITS,
    AssetInput,
    Dataset,
    FrozenIndex,
    InputError,
    authorize,
)
from coframe_evaluation.shot_baselines.preprocess import image_setup, probe_stream
from coframe_evaluation.shot_dataset.frames import FrameAsset, probe_frame_records
from coframe_evaluation.shot_dataset.jsonio import write_jsonl
from coframe_evaluation.shot_dataset.models import FrameIndexSummary
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from shot_baselines.contracts import Detection, FrameIdentity, FrameMetadata, FrameSample

REPO = Path(__file__).resolve().parents[1]
HASH = "a" * 64


@pytest.fixture(scope="module")
def tools():
    return MediaToolchain.load(REPO)


@pytest.fixture(scope="module")
def dataset():
    return Dataset(DatasetPaths.from_repo(REPO))


def _image():
    return image_setup(
        {"width": 4, "height": 2, "pix_fmt": "yuv420p"},
        256,
        synthetic=True,
    ).image


def _identity(pts, first=None, num=1, den=2_000_000):
    first = pts if first is None else first
    base = TimeBase(num, den)
    return FrameIdentity(
        asset_id="synthetic-fixture",
        source_sha256=HASH,
        source_stream_index=1,
        frame_index=int(pts != first),
        pts=pts,
        first_pts=first,
        time_base_num=num,
        time_base_den=den,
        source_time_us=ticks_to_us(pts, base),
        relative_time_us=ticks_to_us(pts - first, base),
    )


@pytest.mark.parametrize(
    "pts,first,num,den",
    [
        (0, 0, 1, 30),
        (10, 8, 1001, 30000),
        (-1, -2, 1, 2_000_000),
        (1, 0, 1, 2_000_000),
        (2**62 - 1, 2**62 - 2, 1, 10_000_000),
    ],
)
def test_time_and_jsonl_roundtrip(pts, first, num, den):
    identity = _identity(pts, first, num, den)
    sample = FrameSample(FrameMetadata(identity=identity, image=_image()), bytes(24))
    jsonl = sample.metadata.model_dump_json() + "\n"
    assert json.loads(jsonl)["identity"]["pts"] == str(pts)
    assert FrameMetadata.model_validate_json(jsonl) == sample.metadata
    assert identity.source_time == Fraction(pts * num, den)
    assert identity.relative_time == Fraction((pts - first) * num, den)
    if pts == -1:
        assert (identity.source_time_us, identity.relative_time_us) == (-1, 1)
    if pts == 1:
        assert identity.source_time_us == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("time_base_num", 0),
        ("time_base_den", -1),
        ("pts", "01"),
        ("pts", "-0"),
        ("pts", 0),
        ("pts", True),
        ("source_time_us", "1"),
    ],
)
def test_invalid_wire_identity(field, value):
    data = _identity(0).model_dump(mode="json")
    data[field] = value
    with pytest.raises(ValidationError):
        FrameIdentity.model_validate_json(json.dumps(data))


def test_pixel_payload_and_detection_contract():
    metadata = FrameMetadata(identity=_identity(0), image=_image())
    with pytest.raises(ValueError, match="payload size"):
        FrameSample(metadata, b"")
    detection = Detection(
        detection_id="fixture",
        algorithm_version="fixture",
        config_sha256=HASH,
        kind="HARD_CUT",
        start=metadata.identity,
        score=13.5,
        evidence={"test": True},
    )
    assert Detection.model_validate_json(detection.model_dump_json()) == detection
    with pytest.raises(ValidationError):
        Detection.model_validate({**detection.model_dump(), "kind": "DISSOLVE"})


def make_video(tools, root, name, *, filters="null", duration="0.6", size="160x96", extra=()):
    """Generate a small test-only stream with deliberately distinct image content."""
    path = root / f"{name}.mp4"
    subprocess.run(
        [
            str(tools.ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={size}:rate=10:duration={duration}",
            "-vf",
            filters,
            "-fps_mode",
            "passthrough",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-bf",
            "2",
            *extra,
            str(path),
        ],
        check=True,
        timeout=40,
    )
    return path


def fixture_input(tools, path, *, transform=None, synthetic=True):
    digest = sha256_file(path)
    rows = probe_frame_records(FrameAsset("fixture", digest, path), tools)
    if transform is not None:
        rows = transform(rows)
    index = path.with_suffix(".jsonl")
    write_jsonl(index, [row.model_dump(mode="json") for row in rows])
    first, last = rows[0], rows[-1]
    summary = FrameIndexSummary(
        schema_version="coframe.frame-index-summary/v1",
        asset_id=first.asset_id,
        source_sha256=digest,
        stream_index=first.stream_index,
        frame_count=len(rows),
        first_pts=first.pts,
        last_pts=last.pts,
        time_base_num=first.time_base_num,
        time_base_den=first.time_base_den,
        index_sha256=sha256_file(index),
        ffprobe_version="9.1",
        generated_at_utc="2026-12-04T00:00Z",
    )
    return AssetInput(path, FrozenIndex(index, summary), synthetic)


@pytest.mark.parametrize(
    "name,filters,duration,size,extra",
    [
        ("cfr", "null", "0.6", "160x96", ()),
        ("vfr", "select='not(eq(n,2)+eq(n,5))'", "0.9", "160x96", ()),
        ("offset", "setpts=PTS+3/TB", "0.6", "160x96", ()),
        ("single", "null", "0.1", "160x96", ()),
        ("portrait", "null", "0.3", "96x160", ()),
        ("sar", "setsar=2/1", "0.3", "160x96", ()),
        (
            "sdr",
            "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
            "0.3",
            "160x96",
            (),
        ),
    ],
)
def test_decode_media_profiles(tools, tmp_path, name, filters, duration, size, extra):
    path = make_video(
        tools, tmp_path, name, filters=filters, duration=duration, size=size, extra=extra
    )
    asset = fixture_input(tools, path, synthetic=name != "sdr")
    observed = []
    frames = list(
        decode.decode_asset(
            asset,
            tools,
            DecodeSettings(),
            DecodeTiming(),
            lambda frame, side: observed.append((frame.metadata.identity, side)),
        )
    )
    identities = list(asset.index.records())
    assert [frame.metadata.identity for frame in frames] == identities
    assert all(side.pts * side.time_base == identity.source_time for identity, side in observed)
    image = frames[0].metadata.image
    if name == "vfr":
        assert len({b.pts - a.pts for a, b in pairwise(identities)}) > 1
    if name == "cfr":
        assert len({b.pts - a.pts for a, b in pairwise(identities)}) == 1
        assert any(
            b'"picture_type":"B"' in line.replace(b" ", b"")
            for line in asset.index.path.read_bytes().splitlines()
        )
    if name == "offset":
        assert identities[0].pts > 0 and identities[0].relative_time_us == 0
    if name == "single":
        assert len(frames) == 1
    if name == "portrait":
        assert (image.width, image.height) == (96, 160)
    if name == "sar":
        assert (image.display_width, image.display_height, image.width, image.height) == (
            320,
            96,
            160,
            48,
        )
    if name == "sdr":
        assert image.source_colour_space == "bt709"


@pytest.mark.parametrize("angle", [90, -90, 180])
def test_rotation_matches_ffmpeg_autorotation(tools, tmp_path, angle):
    original = make_video(tools, tmp_path, "rotation-source")
    rotated = tmp_path / "rotated.mp4"
    subprocess.run(
        [
            str(tools.ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-display_rotation",
            str(angle),
            "-i",
            str(original),
            "-c",
            "copy",
            str(rotated),
        ],
        check=True,
        timeout=15,
    )
    asset = fixture_input(tools, rotated)
    expected = subprocess.check_output(
        [
            str(tools.ffmpeg),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(rotated),
            "-frames:v",
            "1",
            "-vf",
            "scale=in_color_matrix=bt601:in_range=limited:out_range=full:"
            "flags=area+accurate_rnd+bitexact,format=bgr24",
            "-c:v",
            "rawvideo",
            "-threads:v",
            "1",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=15,
    )
    frames = list(decode.decode_asset(asset, tools, DecodeSettings(), DecodeTiming()))
    assert frames[0].metadata.image.rotation_degrees == angle
    assert frames[0].pixels == expected


def test_unknown_last_duration(tools, tmp_path):
    def clear_last(rows):
        return [*rows[:-1], rows[-1].model_copy(update={"duration_pts": None, "duration_us": None})]

    asset = fixture_input(tools, make_video(tools, tmp_path, "tail"), transform=clear_last)
    last = list(decode.decode_asset(asset, tools, DecodeSettings(), DecodeTiming()))[-1]
    assert (last.metadata.identity.duration_pts, last.metadata.identity.duration_source) == (
        None,
        "UNKNOWN",
    )


def test_hdr_and_untagged_real_refused(tools, tmp_path):
    hdr = make_video(
        tools,
        tmp_path,
        "hdr",
        extra=(
            "-colorspace",
            "bt2020nc",
            "-color_trc",
            "smpte2084",
            "-color_primaries",
            "bt2020",
        ),
    )
    untagged = make_video(tools, tmp_path, "untagged")
    for path, code in (
        (hdr, "HDR_OR_WIDE_GAMUT_UNSUPPORTED"),
        (untagged, "COLOUR_NORMALIZATION_UNPROVEN"),
    ):
        asset = fixture_input(tools, path, synthetic=False)
        with pytest.raises(InputError, match=code) as error:
            list(decode.decode_asset(asset, tools, DecodeSettings(), DecodeTiming()))
        assert error.value.status == "INPUT_UNSUPPORTED"


@pytest.mark.parametrize("payload", [b"", b"not a movie"])
def test_empty_or_corrupt_media(tools, tmp_path, payload, dataset):
    asset = dataset.open_asset("syn-camera-pan", DEVELOPMENT_SPLITS, allow_public=False)
    path = tmp_path / "broken.mp4"
    path.write_bytes(payload)
    broken = replace(
        asset,
        path=path,
        index=replace(
            asset.index,
            summary=asset.index.summary.model_copy(
                update={"source_sha256": sha256_file(path)},
            ),
        ),
    )
    with pytest.raises(InputError, match="MEDIA_PROBE_FAILED"):
        list(decode.decode_asset(broken, tools, DecodeSettings(), DecodeTiming()))


def test_wrong_video_stream(tools, tmp_path):
    asset = fixture_input(tools, make_video(tools, tmp_path, "stream"))
    index = replace(asset.index, summary=asset.index.summary.model_copy(update={"stream_index": 3}))
    with pytest.raises(InputError, match="SELECTED_VIDEO_STREAM_MISSING"):
        probe_stream(tools, asset.path, index, 10)


def test_truncated_mp4_cannot_finish(tools, tmp_path):
    path = make_video(tools, tmp_path, "shortened", extra=("-movflags", "+faststart"))
    original = fixture_input(tools, path)
    setup = image_setup(probe_stream(tools, path, original.index, 10), 256, synthetic=True)
    with path.open("r+b") as handle:
        handle.truncate(path.stat().st_size // 2)
    asset = replace(
        original,
        index=replace(
            original.index,
            summary=original.index.summary.model_copy(
                update={"source_sha256": sha256_file(path)},
            ),
        ),
    )
    command = decode.decode_command(tools.ffmpeg, asset, setup, DecodeSettings())
    with pytest.raises(InputError, match="FFMPEG_NONZERO_EXIT"):
        list(decode._pixels(command, setup.image, 10))


def test_same_size_mtime_tamper_and_frozen_digest(tools, tmp_path):
    asset = fixture_input(tools, make_video(tools, tmp_path, "tamper"))
    stat = asset.path.stat()
    content = asset.path.read_bytes()
    asset.path.write_bytes(bytes([content[0] ^ 1]) + content[1:])
    os.utime(asset.path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert asset.path.stat().st_mtime_ns == stat.st_mtime_ns
    assert asset.path.stat().st_size == stat.st_size
    with pytest.raises(InputError, match="SOURCE_SHA256_MISMATCH"):
        list(decode.decode_asset(asset, tools, DecodeSettings(), DecodeTiming()))
    with asset.index.path.open("ab") as handle:
        handle.write(b"\n")
    with pytest.raises(InputError, match="FROZEN_INDEX_SHA256_MISMATCH"):
        asset.index.verify()


@pytest.mark.parametrize("pts", [None, 0, -20])
def test_index_rejects_missing_duplicate_or_reverse_pts(tools, tmp_path, pts):
    asset = fixture_input(
        tools,
        make_video(tools, tmp_path, "bad-index"),
        transform=lambda rows: [rows[0], rows[1].model_copy(update={"pts": pts}), *rows[2:]],
    )
    with pytest.raises(InputError, match=r"FROZEN_INDEX_(INVALID|DUPLICATE_OR_NONMONOTONIC_PTS)"):
        list(asset.index.records())


@pytest.mark.parametrize("mismatch", ["same-count", "extra", "missing"])
def test_sideband_vs_frozen_identity(monkeypatch, tools, tmp_path, mismatch):
    asset = fixture_input(tools, make_video(tools, tmp_path, "wrong-time"))

    def altered(*args):
        rows = list(asset.index.records())
        if mismatch == "missing":
            rows.pop()
        for row in rows:
            yield (
                Sideband(
                    row.frame_index,
                    row.pts + int(mismatch == "same-count"),
                    Fraction(row.time_base_num, row.time_base_den),
                    0,
                ),
                bytes(160 * 96 * 3),
            )
        if mismatch == "extra":
            yield Sideband(len(rows), 0, Fraction(1), 0), bytes(160 * 96 * 3)

    monkeypatch.setattr(decode, "_pixels", altered)
    with pytest.raises(InputError, match=r"DECODE_(FRAME_IDENTITY_MISMATCH|HAS_.*_FRAMES)"):
        list(decode.decode_asset(asset, tools, DecodeSettings(), DecodeTiming()))


def _fake_sideband(pts=b"0", checksum=b"00000000"):
    return (
        b"[showinfo@source @ 0xaa] config in time_base: 1/30, frame_rate: 30/1\n"
        b"[showinfo@pixels @ 0xbb] config in time_base: 2/60, frame_rate: 30/1\n"
        b"[showinfo@source @ 0xaa] n: 0 pts: " + pts + b" fmt:yuv420p sar:1/1 s:4x2 i:P\n"
        b"[showinfo@source @ 0xaa] color_range:unknown color_space:unknown "
        b"color_primaries:unknown color_trc:unknown\n"
        b"[showinfo@pixels @ 0xbb] n: 0 pts: 0 fmt:bgr24 sar:1/1 s:4x2 i:P checksum:"
        + checksum
        + b" x\n"
    )


def test_decode_sideband_missing_pts():
    with pytest.raises(InputError, match="DECODE_PTS_OR_TIME_BASE_MISSING"):
        list(decode._sideband(io.BytesIO(_fake_sideband(b"NOPTS")), _image()))


@pytest.mark.parametrize(
    "case,code",
    [
        ("truncated", "PIXEL_PIPE_TRUNCATED"),
        ("extra", "PIXEL_PIPE_HAS_EXTRA_DATA"),
        ("checksum", "PIXEL_CHECKSUM_MISMATCH"),
        ("nonzero", "FFMPEG_NONZERO_EXIT"),
        ("timeout", "DECODE_TIMEOUT"),
        ("noisy", None),
        ("close", None),
    ],
)
def test_pipe_and_process_lifecycle(monkeypatch, case, code):
    output = {
        "truncated": b"\0" * 23,
        "extra": b"\0" * 25,
        "checksum": b"\1" * 24,
    }.get(case, b"\0" * 24)
    action = "time.sleep(30)" if case in {"timeout", "close"} else "sys.exit(0)"
    if case == "nonzero":
        action = "sys.exit(7)"
    prefix = "sys.stderr.buffer.write(b'x' * 500000 + b'\\n');" if case == "noisy" else ""
    program = "import sys,time;" + prefix
    if case != "timeout":
        program += (
            f"sys.stderr.buffer.write({_fake_sideband()!r});sys.stderr.flush();"
            f"sys.stdout.buffer.write({output!r});sys.stdout.flush();"
        )
    tracked = []
    popen = subprocess.Popen

    def track(*args, **kwargs):
        child = popen(*args, **kwargs)
        tracked.append(child)
        return child

    monkeypatch.setattr(decode.subprocess, "Popen", track)
    active = {thread.ident for thread in threading.enumerate()}
    frames = decode._pixels(
        [sys.executable, "-c", program + action], _image(), 1 if case == "timeout" else 5
    )
    if code:
        with pytest.raises(InputError, match=code):
            list(frames)
    elif case == "close":
        next(frames)
        frames.close()
    else:
        assert len(list(frames)) == 1
    assert tracked[0].poll() is not None
    assert tracked[0].stdout.closed and tracked[0].stderr.closed
    assert {thread.ident for thread in threading.enumerate()} == active


def test_blind_and_rights_checks_precede_media_access(dataset, monkeypatch):
    blind = next(key for key, row in dataset.memberships.items() if row.split == "blind_test")
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        BatchConfig(frozenset({"blind_test"}))
    with pytest.raises(InputError, match="SPLIT_FORBIDDEN"):
        dataset.open_asset(blind, DEVELOPMENT_SPLITS, allow_public=True)
    train = dataset.select(frozenset({"train"}), allow_public=False)
    validation = dataset.select(frozenset({"validation"}), allow_public=False)
    assert (len(train), len(validation)) == (14, 6)
    suspect = dataset.assets[train[0]]
    for rights in ("PENDING_REVIEW", "REJECTED"):
        with pytest.raises(InputError, match="RIGHTS_OR_AVAILABILITY_INSUFFICIENT"):
            authorize(
                suspect.model_copy(update={"rights_status": rights}),
                dataset.memberships[suspect.asset_id],
                allow_public=False,
            )
    private = suspect.model_copy(update={"source_selector": "SELF_AUTHORIZED_ROOT"})
    with pytest.raises(InputError, match="MEDIA_SCOPE_FORBIDDEN"):
        authorize(private, dataset.memberships[suspect.asset_id], allow_public=True)
    opened = []
    open_path = Path.open

    def checked(path, *args, **kwargs):
        opened.append(path)
        assert not path.is_relative_to(dataset.paths.blind_labels)
        assert "label" not in path.name and "reference" not in path.name
        return open_path(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", checked)
    rebuilt = Dataset(dataset.paths)
    assert rebuilt.open_asset(validation[0], DEVELOPMENT_SPLITS, allow_public=False)
    assert opened


def test_mixed_batch_atomic_failure_and_reproducibility(dataset, tools, tmp_path, monkeypatch):
    selected = dataset.select(frozenset({"train"}), allow_public=False)[:2]
    first = dataset.open_asset(selected[0], DEVELOPMENT_SPLITS, allow_public=False)
    original = (sha256_file(first.path), sha256_file(first.index.path))
    sources = {
        key: dataset.open_asset(key, DEVELOPMENT_SPLITS, allow_public=False) for key in selected
    }

    def open_asset(key, *args, **kwargs):
        source = sources[key]
        if key == selected[1]:
            return replace(
                source,
                index=replace(
                    source.index,
                    summary=source.index.summary.model_copy(
                        update={"frame_count": source.index.summary.frame_count + 1},
                    ),
                ),
            )
        return source

    monkeypatch.setattr(dataset, "open_asset", open_asset)
    monkeypatch.setattr(dataset, "paths", replace(dataset.paths, repo_root=tmp_path))
    monkeypatch.setattr(batch, "_code_identity", lambda _: {})
    lock = tmp_path / batch.EXPERIMENT_LOCK
    lock.parent.mkdir(parents=True)
    lock.write_text("test")
    outputs = []
    for run_id in ("input-1", "input-2"):
        path, success = batch.run_batch(dataset, tools, BatchConfig(), selected, run_id=run_id)
        assert not success
        rows = list(map(json.loads, (path / "asset-results.jsonl").read_text().splitlines()))
        assert [row["status"] for row in rows] == ["DECODE_SUCCESS", "INPUT_VALIDATION_FAILED"]
        assert rows[1]["processed_frames"] > 0 and rows[1]["pixel_sha256"] is None
        assert (path / "detections.jsonl").stat().st_size == 0
        assert not (path / "frame-audit" / f"{selected[1]}.jsonl").exists()
        assert not list(path.parent.glob(".pending-*"))
        data = (path / "frame-audit" / f"{selected[0]}.jsonl").read_bytes()
        outputs.append((hashlib.sha256(data).hexdigest(), rows[0]["pixel_sha256"]))
    assert outputs[0] == outputs[1]
    assert original == (sha256_file(first.path), sha256_file(first.index.path))
    with pytest.raises(InputError, match="RUN_ALREADY_EXISTS"):
        batch.run_batch(dataset, tools, BatchConfig(), selected, run_id="input-1")
