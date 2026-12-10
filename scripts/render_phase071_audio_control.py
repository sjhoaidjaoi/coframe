"""Render an original-audio-only control from the final Phase 07.1 travel plan."""

from __future__ import annotations

# ruff: noqa: S603
import argparse
import hashlib
import json
import math
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID

import numpy as np

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.storyrender.service import StoryRenderService

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".tools/phase-07-1/review/phase071-market-travel-original-only.mp4"
EVIDENCE = ROOT / ".tools/phase-07-1/review/phase071-audio-control.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pcm(ffmpeg: Path, path: Path) -> np.ndarray:
    completed = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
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
    return np.frombuffer(completed.stdout, dtype="<i2")


def metrics(samples: np.ndarray) -> dict[str, float | int | str]:
    normalized = samples.astype(np.float64) / 32768.0
    spectrum = np.abs(np.fft.rfft(normalized[: 48000 * 20]))
    frequencies = np.fft.rfftfreq(min(len(normalized), 48000 * 20), 1 / 48000)
    return {
        "samples": int(samples.size),
        "pcm_sha256": hashlib.sha256(samples.tobytes()).hexdigest(),
        "rms_dbfs": round(
            20 * math.log10(max(float(np.sqrt(np.mean(normalized**2))), 1e-12)),
            3,
        ),
        "peak_dbfs": round(
            20 * math.log10(max(float(np.max(np.abs(normalized))), 1e-12)),
            3,
        ),
        "spectral_centroid_hz": round(
            float(np.sum(frequencies * spectrum) / max(np.sum(spectrum), 1e-12)),
            3,
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--render-run", type=UUID, required=True)
    parser.add_argument("--mixed-video", type=Path, required=True)
    args = parser.parse_args()
    settings = get_settings()
    database = create_database_engine(settings)
    try:
        service = StoryRenderService(settings, database)
        detail = service.detail(args.render_run)
        original_track = next(
            row for row in detail.plan.audio_tracks if row.kind == "ORIGINAL"
        )
        payload = detail.plan.model_dump(
            mode="json",
            exclude={"plan_id", "audio_tracks"},
        )
        draft = type(detail.plan).model_validate(
            payload
            | {
                "plan_id": "0" * 64,
                "audio_tracks": [original_track.model_dump(mode="json")],
            }
        )
        plan = draft.model_copy(update={"plan_id": draft.sha256})
        with service.renderer.sessions() as session:
            sources = service.renderer.resolve_sources(
                plan,
                session=session,
                lock=False,
            )
        limit = service.renderer.available_disk_limit()
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="phase071-audio-control-",
            dir=service.renderer.storage.temp_root,
        ) as directory:
            validation, timings, quality = service.renderer.render(
                plan,
                sources,
                OUTPUT,
                work_dir=Path(directory),
                limit=limit,
            )
        mixed_pcm = pcm(settings.ffmpeg_path, args.mixed_video.resolve())
        original_pcm = pcm(settings.ffmpeg_path, OUTPUT)
        size = min(mixed_pcm.size, original_pcm.size)
        difference = (
            mixed_pcm[:size].astype(np.float64)
            - original_pcm[:size].astype(np.float64)
        )
        document = {
            "schema_version": "coframe.phase071-audio-control/v1",
            "mixed_video": str(args.mixed_video.resolve()),
            "original_only_video": str(OUTPUT.resolve()),
            "mixed": metrics(mixed_pcm),
            "original_only": metrics(original_pcm),
            "pcm_not_identical": hashlib.sha256(mixed_pcm.tobytes()).digest()
            != hashlib.sha256(original_pcm.tobytes()).digest(),
            "difference_rms_dbfs": round(
                20
                * math.log10(
                    max(
                        float(np.sqrt(np.mean((difference / 32768.0) ** 2))),
                        1e-12,
                    )
                ),
                3,
            ),
            "validation": validation.model_dump(mode="json"),
            "timings": timings,
            "quality_review": quality,
        }
        EVIDENCE.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(EVIDENCE)
        return 0
    finally:
        database.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
