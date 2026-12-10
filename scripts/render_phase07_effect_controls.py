"""Render controlled visual/audio effects from one persisted Phase 07 plan."""

# ruff: noqa: S603

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID

import numpy as np

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.storyrender.service import StoryRenderService
from coframe_contracts.story_render import (
    StoryRenderAudioTrack,
    StoryRenderPlan,
)

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / ".tools/phase-07/review/effect-controls"


def _digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _plan(
    base: StoryRenderPlan,
    *,
    preset: str,
    duration_us: int,
    audio_tracks: tuple[StoryRenderAudioTrack, ...],
) -> StoryRenderPlan:
    frames = round(
        duration_us * base.output.fps_numerator / (base.output.fps_denominator * 1_000_000)
    )
    source = base.clips[0]
    clip = source.model_copy(
        update={
            "source_end_us": source.source_start_us + duration_us,
            "output_start_us": 0,
            "output_end_us": duration_us,
            "output_start_frame": 0,
            "output_end_frame": frames,
            "filter_preset": preset,
            "fade_in_frames": 0,
            "fade_out_frames": 0,
        }
    )
    payload = base.model_dump(
        mode="json",
        exclude={
            "plan_id",
            "clips",
            "transitions",
            "audio_tracks",
            "subtitles",
            "total_duration_us",
            "total_frames",
            "quantization_error_us",
        },
    )
    draft = StoryRenderPlan.model_validate(
        payload
        | {
            "plan_id": "0" * 64,
            "total_duration_us": duration_us,
            "total_frames": frames,
            "clips": [clip.model_dump(mode="json")],
            "transitions": [],
            "audio_tracks": [row.model_dump(mode="json") for row in audio_tracks],
            "subtitles": [],
            "quantization_error_us": 0,
        }
    )
    return draft.model_copy(update={"plan_id": draft.sha256})


def _rgb_mean(ffmpeg: Path, path: Path, time_us: int) -> list[float]:
    result = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{time_us / 1_000_000:.6f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    pixels = np.frombuffer(result.stdout, dtype=np.uint8)
    if pixels.size == 0 or pixels.size % 3:
        raise RuntimeError("RGB_FRAME_DECODE_FAILED")
    return [round(float(value), 3) for value in pixels.reshape(-1, 3).mean(axis=0)]


def _pcm(ffmpeg: Path, path: Path, duration_us: int) -> np.ndarray:
    result = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-t",
            f"{duration_us / 1_000_000:.6f}",
            "-vn",
            "-f",
            "s16le",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    return np.frombuffer(result.stdout, dtype="<i2")


def _audio_metrics(ffmpeg: Path, path: Path, duration_us: int) -> dict[str, object]:
    pcm = _pcm(ffmpeg, path, duration_us)
    if pcm.size == 0:
        raise RuntimeError("AUDIO_DECODE_FAILED")
    normalized = pcm.astype(np.float64) / 32768.0
    return {
        "pcm_bytes": int(pcm.nbytes),
        "pcm_sha256": _digest_bytes(pcm.tobytes()),
        "rms_dbfs": round(
            20 * math.log10(max(float(np.sqrt(np.mean(normalized**2))), 1e-12)),
            3,
        ),
        "peak_dbfs": round(
            20 * math.log10(max(float(np.max(np.abs(normalized))), 1e-12)),
            3,
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-auto-run", type=UUID, required=True)
    args = parser.parse_args()
    REVIEW.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    database = create_database_engine(settings)
    try:
        auto = AutoEditService(settings, database).get(args.base_auto_run)
        render_id = auto.get("render_run_id")
        if render_id is None:
            raise RuntimeError("BASE_AUTO_EDIT_RENDER_MISSING")
        render_service = StoryRenderService(settings, database)
        base = render_service.detail(UUID(str(render_id))).plan
        renderer = render_service.renderer
        with renderer.sessions() as session:
            sources = renderer.resolve_sources(base, session=session, lock=False)
        limit = renderer.available_disk_limit()
        if limit <= 0:
            raise RuntimeError("NO_RENDER_STORAGE")
        original_audio = base.clips[0].audio_stream_index is not None
        music_source = next(row for row in base.audio_tracks if row.kind == "MUSIC")
        results: dict[str, object] = {}
        visual: dict[str, dict[str, object]] = {}
        for preset in ("NATURAL", "WARM", "COOL", "MONO"):
            target = REVIEW / f"visual-{preset.lower()}.mp4"
            target.unlink(missing_ok=True)
            plan = _plan(
                base,
                preset=preset,
                duration_us=1_000_000,
                audio_tracks=(),
            )
            with tempfile.TemporaryDirectory(
                prefix=f"phase07-{preset.lower()}-",
                dir=renderer.storage.temp_root,
            ) as directory:
                validation, timings = renderer.render(
                    plan,
                    sources,
                    target,
                    work_dir=Path(directory),
                    limit=limit,
                )
            visual[preset] = {
                "file": str(target),
                "sha256": _digest(target),
                "size_bytes": target.stat().st_size,
                "rgb_mean_at_500ms": _rgb_mean(
                    settings.ffmpeg_path,
                    target,
                    500_000,
                ),
                "validation": validation.model_dump(mode="json"),
                "timings": timings,
            }
        results["visual_presets"] = visual

        if original_audio:
            duration_us = 2_000_000
            frames = round(
                duration_us * base.output.fps_numerator / (base.output.fps_denominator * 1_000_000)
            )
            original = StoryRenderAudioTrack(
                track_id="effect-original",
                kind="ORIGINAL",
                source_start_us=0,
                source_end_us=duration_us,
                output_start_us=0,
                output_end_us=duration_us,
                output_start_frame=0,
                output_end_frame=frames,
                volume_millibels=0,
                fade_in_us=0,
                fade_out_us=0,
                authorization_ref=base.clips[0].authorization_refs[0],
            )
            music = music_source.model_copy(
                update={
                    "source_end_us": music_source.source_start_us + duration_us,
                    "output_start_us": 0,
                    "output_end_us": duration_us,
                    "output_start_frame": 0,
                    "output_end_frame": frames,
                    "volume_millibels": -900,
                    "duck_under_speech": True,
                    "fade_in_us": 100_000,
                    "fade_out_us": 200_000,
                }
            )
            audio_results: dict[str, object] = {}
            for name, tracks in (
                ("original-only", (original,)),
                ("music-mix", (original, music)),
            ):
                target = REVIEW / f"audio-{name}.mp4"
                target.unlink(missing_ok=True)
                plan = _plan(
                    base,
                    preset="NATURAL",
                    duration_us=duration_us,
                    audio_tracks=tracks,
                )
                with tempfile.TemporaryDirectory(
                    prefix=f"phase07-audio-{name}-",
                    dir=renderer.storage.temp_root,
                ) as directory:
                    validation, timings = renderer.render(
                        plan,
                        sources,
                        target,
                        work_dir=Path(directory),
                        limit=limit,
                    )
                audio_results[name] = {
                    "file": str(target),
                    "sha256": _digest(target),
                    "size_bytes": target.stat().st_size,
                    "audio": _audio_metrics(
                        settings.ffmpeg_path,
                        target,
                        duration_us,
                    ),
                    "validation": validation.model_dump(mode="json"),
                    "timings": timings,
                }
            original_pcm = _pcm(
                settings.ffmpeg_path,
                REVIEW / "audio-original-only.mp4",
                duration_us,
            )
            mixed_pcm = _pcm(
                settings.ffmpeg_path,
                REVIEW / "audio-music-mix.mp4",
                duration_us,
            )
            size = min(original_pcm.size, mixed_pcm.size)
            delta = original_pcm[:size].astype(np.float64) - mixed_pcm[:size].astype(np.float64)
            results["audio_controls"] = {
                "tracks": audio_results,
                "pcm_not_identical": audio_results["original-only"]["audio"]["pcm_sha256"]
                != audio_results["music-mix"]["audio"]["pcm_sha256"],
                "difference_rms_dbfs": round(
                    20
                    * math.log10(
                        max(
                            float(np.sqrt(np.mean((delta / 32768.0) ** 2))),
                            1e-12,
                        )
                    ),
                    3,
                ),
            }
        else:
            results["audio_controls"] = {"status": "NOT_RUN_BASE_CLIP_HAS_NO_AUDIO"}

        document = {
            "schema_version": "coframe.phase07-effect-controls/v1",
            "base_auto_edit_run_id": str(args.base_auto_run),
            "base_render_run_id": str(render_id),
            "classification": "SAME_SOURCE_CONTROLLED_ENGINEERING_RENDER",
            "results": results,
            "limitations": [
                "Controls validate observable preset changes, not aesthetic quality.",
                "The music source is a project-generated test tone.",
            ],
        }
        output = REVIEW / "effect-controls.json"
        output.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(output)
        return 0
    finally:
        database.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MediaError as error:
        print(
            json.dumps(
                {
                    "code": error.code,
                    "message": error.message,
                    "details": error.details,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        raise
