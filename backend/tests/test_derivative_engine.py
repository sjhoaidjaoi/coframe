"""Real FFmpeg fixtures with independently readable frame and orientation marks."""

import subprocess
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from backend.tests.media_test_utils import _run_ffmpeg, locked_ffmpeg
from pydantic import ValidationError

from coframe_backend.config import Settings
from coframe_backend.media.derivative_engine import generate, selected
from coframe_backend.media.errors import MediaError
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.storage import sha256_file
from coframe_contracts.derivative import DerivativeProfile, DerivativeRecord


@pytest.fixture(scope="module")
def setup() -> Iterator[tuple[Path, MediaToolRunner]]:
    with TemporaryDirectory(dir=".tools") as directory:
        root = Path(directory).resolve() / "合成 方向"
        root.mkdir()
        runner = MediaToolRunner(Settings(_env_file=None))
        _run_ffmpeg(
            "-f",
            "lavfi",
            "-i",
            "nullsrc=s=96x64:r=4,geq=lum='40+N*35+60*lt(X,W/2)*lt(Y,H/2)':cb=128:cr=128",
            "-vf",
            "settb=1/1000,setpts=2000+125*N+125*N*N",
            "-frames:v",
            "4",
            "-enc_time_base",
            "filter",
            "-fps_mode",
            "passthrough",
            "-c:v",
            "libx264",
            "-bf",
            "0",
            "-an",
            str(root / "marker.mp4"),
        )
        yield root, runner


def probe(path: Path, runner: MediaToolRunner):
    return MediaProbe(runner, runner.settings).probe(
        path, sha256=sha256_file(path), size_bytes=path.stat().st_size
    )


def pixels(path: Path) -> list[bytes]:
    output = subprocess.check_output(
        [
            str(locked_ffmpeg()),
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            "scale=8:8,format=gray",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return [output[i : i + 64] for i in range(0, len(output), 64)]


@pytest.mark.parametrize("angle,corner", [(0, 9), (90, 49), (-90, 14), (180, 54), (270, 14)])
def test_content_rotation_and_vfr(setup, angle, corner):
    root, runner = setup
    source = root / f"rotated-{angle}.mov"
    _run_ffmpeg(
        "-display_rotation",
        str(angle),
        "-i",
        str(root / "marker.mp4"),
        "-c",
        "copy",
        "-copyts",
        str(source),
    )
    meta = probe(source, runner)
    assert selected(meta).start_pts > 0
    raw = pixels(source)
    assert len(raw) == 4
    for kind, target, index in [
        ("thumbnail", 0, 0),
        ("thumbnail", 650000, 1),
        ("thumbnail", selected(meta).duration_us - 1, 3),
        ("proxy", None, None),
    ]:
        p = DerivativeProfile(
            kind=kind, time_us=target, long_edge=64, quality=3 if kind == "thumbnail" else 23
        )
        path = root / f"{angle}-{kind}-{target}.part"
        result = generate(runner, source, path, meta, p, 50_000_000)
        frames = pixels(path)
        originals = raw if index is None else [raw[index]]
        assert len(frames) == len(originals)
        for frame, reference in zip(frames, originals, strict=True):
            assert max(abs(a - b) for a, b in zip(frame, reference, strict=True)) < 18
            assert frame[corner] > min(frame) + 35
        if index is not None:
            assert result["actual_us"] == [0, 250000, 750000, 1500000][index]
        else:
            assert result["mapping"]["max_error_us"] <= 1000 and result["audio"] == []


@pytest.mark.parametrize(
    "kwargs",
    [{"time_us": -1}, {"long_edge": 0}, {"threads": 0}, {"quality": 32}, {"max_pixels": 2}],
)
def test_invalid_profile(kwargs):
    with pytest.raises(ValidationError):
        DerivativeProfile.model_validate(
            {"kind": "thumbnail", "long_edge": 480, "quality": 3} | kwargs
        )


def test_derivative_record_rejects_kind_and_result_mismatch():
    record = DerivativeRecord.model_validate(
        {
            "schema_version": "coframe.derivative/v1",
            "id": "01a23449-3908-7966-b149-387e05611c19",
            "media_id": "01a23429-384e-7711-80d6-ef8e1fbf486a",
            "kind": "thumbnail",
            "sha256": "a" * 64,
            "size_bytes": 1234,
            "profile": {
                "kind": "thumbnail",
                "long_edge": 480,
                "quality": 3,
                "time_us": 1000000,
            },
            "result": {
                "schema_version": "coframe.derivative/v1",
                "width": 270,
                "height": 480,
                "color_status": "UNKNOWN",
                "encode_ms": 10,
                "validation_ms": 20,
                "integrity": "FULLY_VALIDATED",
                "request_us": 1000000,
                "actual_us": 990000,
                "error_us": -10000,
                "frame_pts": 90000,
                "first_pts": 0,
                "source_time_base": {"numerator": 1, "denominator": 90000},
            },
        }
    )
    assert DerivativeRecord.model_validate_json(record.model_dump_json()) == record
    with pytest.raises(ValidationError, match="profile kinds differ"):
        DerivativeRecord.model_validate(record.model_dump() | {"kind": "proxy"})
    with pytest.raises(ValidationError, match="Proxy record requires proxy result"):
        DerivativeRecord.model_validate(
            record.model_dump()
            | {
                "kind": "proxy",
                "profile": {
                    "kind": "proxy",
                    "long_edge": 640,
                    "quality": 23,
                    "time_us": None,
                },
            }
        )


def test_duration_and_hdr(setup):
    root, runner = setup
    src = root / "marker.mp4"
    meta = probe(src, runner)
    with pytest.raises(MediaError, match="outside video"):
        generate(
            runner,
            src,
            root / "never.jpg",
            meta,
            DerivativeProfile(
                kind="thumbnail", long_edge=50, quality=3, time_us=selected(meta).duration_us
            ),
            1_000_000,
        )
    hdr = root / "hdr.mp4"
    _run_ffmpeg(
        "-i",
        str(src),
        "-c:v",
        "libx264",
        "-vf",
        "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc",
        "-x264-params",
        "colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc",
        str(hdr),
    )
    assert selected(probe(hdr, runner)).hdr_status == "HDR"
    for kind in ("proxy", "thumbnail"):
        with pytest.raises(MediaError, match="Hdr derivative unsupported"):
            generate(
                runner,
                hdr,
                root / "never.part",
                probe(hdr, runner),
                DerivativeProfile(kind=kind, long_edge=50, quality=3),
                1_000_000,
            )
    assert not (root / "never.part").exists()


def test_anamorphic_odd_short_unknown(setup):
    root, runner = setup
    src = root / "odd.mov"
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc=s=101x51:r=25",
        "-vf",
        "setsar=2/1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv444p",
        "-frames:v",
        "1",
        str(src),
    )
    meta = probe(src, runner)
    res = generate(
        runner,
        src,
        root / "tiny.part",
        meta,
        DerivativeProfile(kind="proxy", quality=23, long_edge=96),
        5_000_000,
    )
    assert (res["width"], res["height"]) == (96, 24)
    assert res["color_status"] == "UNKNOWN" and res["mapping"]["frame_count"] == 1


def test_proxy_audio_is_aac_48khz_and_preserves_mono(setup):
    root, runner = setup
    src = root / "mono-audio.mp4"
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=160x120:r=24:duration=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=44100:duration=1",
        "-ac",
        "1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(src),
    )
    result = generate(
        runner,
        src,
        root / "mono-proxy.part",
        probe(src, runner),
        DerivativeProfile(kind="proxy", quality=23, long_edge=96),
        5_000_000,
    )
    assert result["audio"][0]["codec_name"] == "aac"
    assert result["audio"][0]["sample_rate_hz"] == 48000
    assert result["audio"][0]["channels"] == 1
    assert abs(result["mapping"]["audio_start_error_us"]) <= 50_000
    assert abs(result["mapping"]["audio_end_error_us"]) <= 50_000
