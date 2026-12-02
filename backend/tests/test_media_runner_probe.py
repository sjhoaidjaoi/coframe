from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from backend.tests.media_test_utils import generate_media_fixtures

from coframe_backend.config import Settings
from coframe_backend.media.errors import MediaError
from coframe_backend.media.probe import MediaProbe
from coframe_backend.media.runner import MediaToolRunner, _run_process
from coframe_backend.media.storage import MediaStorage, sha256_file
from coframe_contracts.media import MediaProbeResult


@pytest.fixture(scope="module")
def media_fixtures() -> Iterator[tuple[dict[str, Path], Settings]]:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        fixtures = generate_media_fixtures(root / "sources")
        settings = Settings(
            _env_file=None,
            app_env="test",
            media_root=root / "media-dev",
            media_test_root=root / "media-test",
        )
        yield fixtures, settings


def _probe(fixtures: dict[str, Path], settings: Settings, name: str) -> MediaProbeResult:
    source = fixtures[name]
    storage = MediaStorage(settings)
    staged = storage.stage(source)
    try:
        runner = MediaToolRunner(settings)
        return MediaProbe(runner, settings).probe(
            staged.temp_path,
            sha256=staged.sha256,
            size_bytes=staged.size_bytes,
        )
    finally:
        if "staged" in locals():
            storage.cleanup_temp(staged.temp_path)


def test_real_ffprobe_parses_mp4_audio_and_cfr(
    media_fixtures: tuple[dict[str, Path], Settings],
) -> None:
    fixtures, settings = media_fixtures
    result = _probe(fixtures, settings, "cfr_720")

    assert result.file.container_format == "MP4"
    assert result.file.duration_us == 2_000_000
    assert result.video_streams[0].codec_name == "h264"
    assert result.video_streams[0].coded_width == 640
    assert result.video_streams[0].coded_height == 360
    assert result.video_streams[0].time_base is not None
    assert result.video_streams[0].packet_timing is not None
    assert result.video_streams[0].packet_timing.first_pts is not None
    assert result.video_streams[0].packet_timing.first_dts is not None
    assert result.video_streams[0].packet_timing.first_pts_us == 0
    assert result.video_streams[0].cadence.status in {
        "CFR",
        "CFR_NOMINAL_WITH_STARTUP_ANOMALY",
    }
    assert result.audio_streams[0].codec_name == "aac"
    assert result.audio_streams[0].sample_rate_hz == 48000


def test_1080p_no_audio_mov_vfr_and_rotation(
    media_fixtures: tuple[dict[str, Path], Settings],
) -> None:
    fixtures, settings = media_fixtures

    hd = _probe(fixtures, settings, "cfr_1080")
    assert (hd.video_streams[0].coded_width, hd.video_streams[0].coded_height) == (
        1920,
        1080,
    )

    silent = _probe(fixtures, settings, "no_audio")
    assert silent.audio_streams == []
    assert "NO_AUDIO_STREAM" in silent.warnings

    mov = _probe(fixtures, settings, "mov")
    assert mov.file.container_format == "MOV"

    vfr = _probe(fixtures, settings, "vfr")
    assert vfr.video_streams[0].cadence.status == "VFR"

    rotated = _probe(fixtures, settings, "rotated")
    video = rotated.video_streams[0]
    assert video.rotation_degrees == 90
    assert (video.display_width, video.display_height) == (360, 640)

    with_cover = _probe(fixtures, settings, "with_cover")
    assert len(with_cover.video_streams) == 2
    assert any(stream.attached_picture for stream in with_cover.video_streams)
    selected = next(
        stream
        for stream in with_cover.video_streams
        if stream.stream_index == with_cover.selected_video_stream_index
    )
    assert selected.attached_picture is False
    assert selected.codec_name == "h264"
    assert "ATTACHED_PICTURE_IGNORED" in with_cover.warnings


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("empty", "SOURCE_EMPTY"),
        ("text_as_mp4", "INVALID_MEDIA_CONTAINER"),
        ("truncated", "MEDIA_PROBE_FAILED"),
        ("audio_only", "NO_VIDEO_STREAM"),
        ("unsupported_video", "UNSUPPORTED_VIDEO_CODEC"),
        ("unsupported_audio", "UNSUPPORTED_AUDIO_CODEC"),
    ],
)
def test_invalid_media_is_rejected(
    media_fixtures: tuple[dict[str, Path], Settings],
    name: str,
    code: str,
) -> None:
    fixtures, settings = media_fixtures
    with pytest.raises(MediaError) as caught:
        _probe(fixtures, settings, name)
    assert caught.value.code == code


def test_processor_timeout_is_enforced_and_process_is_terminated() -> None:
    result = _run_process(
        "synthetic_timeout",
        [sys.executable, "-c", "import time; time.sleep(5)"],
        timeout_seconds=1,
        output_limit_bytes=1024,
    )

    assert result.timed_out is True
    assert result.duration_ms < 5000


@pytest.mark.skipif(os.name != "nt", reason="Windows process-tree cleanup check")
def test_processor_timeout_terminates_child_process_tree() -> None:
    script = (
        "import subprocess,sys,time;"
        "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);"
        "print(child.pid,flush=True);"
        "time.sleep(30)"
    )
    result = _run_process(
        "synthetic_tree_timeout",
        [sys.executable, "-c", script],
        timeout_seconds=1,
        output_limit_bytes=1024,
    )
    child_pid = int(result.stdout.strip().splitlines()[0])
    time.sleep(0.5)
    tasklist = subprocess.run(
        ["tasklist.exe", "/FI", f"PID eq {child_pid}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.timed_out is True
    assert str(child_pid) not in tasklist.stdout


def test_processor_output_is_bounded() -> None:
    result = _run_process(
        "synthetic_output_limit",
        [sys.executable, "-c", "print('x' * 10000)"],
        timeout_seconds=10,
        output_limit_bytes=100,
    )

    assert result.exit_code == 0
    assert result.stdout_truncated is True
    assert len(result.stdout.encode("utf-8")) <= 100


def test_chinese_and_space_path_are_preserved(
    media_fixtures: tuple[dict[str, Path], Settings],
) -> None:
    fixtures, settings = media_fixtures
    result = _probe(fixtures, settings, "cfr_720")
    assert result.file.sha256 == sha256_file(fixtures["cfr_720"])


def test_media_duration_limit_is_enforced(
    media_fixtures: tuple[dict[str, Path], Settings],
) -> None:
    fixtures, settings = media_fixtures
    limited = settings.model_copy(update={"media_max_duration_us": 500_000})
    with pytest.raises(MediaError) as caught:
        _probe(fixtures, limited, "cfr_720")
    assert caught.value.code == "MEDIA_DURATION_LIMIT"


def test_command_like_filename_is_literal(
    media_fixtures: tuple[dict[str, Path], Settings],
) -> None:
    fixtures, settings = media_fixtures
    dangerous_name = fixtures["cfr_720"].with_name("clip & echo PWNED.mp4")
    shutil.copy2(fixtures["cfr_720"], dangerous_name)
    result = _probe({"dangerous": dangerous_name}, settings, "dangerous")
    assert result.video_streams[0].codec_name == "h264"


def test_changed_or_missing_locked_tool_is_rejected(
    media_fixtures: tuple[dict[str, Path], Settings],
) -> None:
    _, settings = media_fixtures
    broken = settings.model_copy(update={"ffprobe_path": Path("missing-ffprobe.exe")})
    with pytest.raises(MediaError) as caught:
        MediaToolRunner(broken)
    assert caught.value.code == "MEDIA_TOOL_INTEGRITY_FAILED"
