from __future__ import annotations

import json
import subprocess
from pathlib import Path

from coframe_backend.config import PROJECT_ROOT


def locked_ffmpeg() -> Path:
    lock = json.loads(
        (PROJECT_ROOT / "infra/toolchains/ffmpeg.lock.json").read_text(encoding="utf-8")
    )
    return PROJECT_ROOT / lock["binaries"]["ffmpeg"]["path"]


def _run_ffmpeg(*arguments: str) -> None:
    completed = subprocess.run(
        [str(locked_ffmpeg()), "-hide_banner", "-y", *arguments],
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr)


def generate_media_fixtures(root: Path) -> dict[str, Path]:
    root.mkdir(parents=True, exist_ok=True)
    chinese_dir = root / "中文 空格"
    chinese_dir.mkdir(exist_ok=True)
    fixtures = {
        "cfr_720": chinese_dir / "cfr_720.mp4",
        "cfr_1080": root / "cfr_1080.mp4",
        "no_audio": root / "no_audio.mp4",
        "mov": root / "sample.mov",
        "vfr": root / "vfr.mp4",
        "rotated": root / "rotated.mp4",
        "audio_only": root / "audio_only.mp4",
        "text_as_mp4": root / "text-as-video.mp4",
        "empty": root / "empty.mp4",
        "truncated": root / "truncated.mp4",
        "concurrent": root / "concurrent.mp4",
        "with_cover": root / "with_cover.mp4",
        "unsupported_video": root / "unsupported-video.mp4",
        "unsupported_audio": root / "unsupported-audio.mov",
    }
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30:duration=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=880:sample_rate=48000:duration=2",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(fixtures["cfr_720"]),
    )
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=1920x1080:rate=30:duration=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=660:sample_rate=48000:duration=1",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(fixtures["cfr_1080"]),
    )
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30:duration=1",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(fixtures["no_audio"]),
    )
    _run_ffmpeg("-i", str(fixtures["cfr_720"]), "-c", "copy", str(fixtures["mov"]))
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30:duration=2",
        "-vf",
        "setpts='if(lt(N,30),N/30,1+(N-30)/24)/TB'",
        "-fps_mode",
        "vfr",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(fixtures["vfr"]),
    )
    _run_ffmpeg(
        "-display_rotation:v:0",
        "90",
        "-i",
        str(fixtures["vfr"]),
        "-c",
        "copy",
        str(fixtures["rotated"]),
    )
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=44100:duration=1",
        "-c:a",
        "aac",
        str(fixtures["audio_only"]),
    )
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x240:rate=24:duration=1",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(fixtures["concurrent"]),
    )
    cover = root / "cover.jpg"
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x240:duration=1",
        "-frames:v",
        "1",
        "-update",
        "1",
        str(cover),
    )
    _run_ffmpeg(
        "-i",
        str(fixtures["cfr_720"]),
        "-i",
        str(cover),
        "-map",
        "0",
        "-map",
        "1",
        "-c",
        "copy",
        "-disposition:v:1",
        "attached_pic",
        str(fixtures["with_cover"]),
    )
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x240:rate=24:duration=1",
        "-c:v",
        "mpeg4",
        "-an",
        str(fixtures["unsupported_video"]),
    )
    _run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x240:rate=24:duration=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=1",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "pcm_s16le",
        "-shortest",
        str(fixtures["unsupported_audio"]),
    )
    fixtures["text_as_mp4"].write_text("not a media file", encoding="utf-8")
    fixtures["empty"].write_bytes(b"")
    with fixtures["cfr_720"].open("rb") as source:
        fixtures["truncated"].write_bytes(source.read(65536))
    return fixtures
