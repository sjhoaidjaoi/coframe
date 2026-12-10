"""Export local Phase 07 MP4s and independent frame/decode evidence."""

# ruff: noqa: E501, S603

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from uuid import UUID

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.storyrender.service import StoryRenderService

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / ".tools/phase-07/review"


def _run(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        arguments,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _frame(ffmpeg: Path, source: Path, time_us: int, target: Path) -> None:
    result = _run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{time_us / 1_000_000:.6f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            "-y",
            str(target),
        ]
    )
    if result.returncode != 0 or not target.is_file():
        raise RuntimeError("FRAME_EXTRACTION_FAILED:" + target.name)


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _audio_stats(ffmpeg: Path, path: Path) -> dict[str, float]:
    result = _run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-i",
            str(path),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "NUL",
        ]
    )
    values: dict[str, float] = {}
    for key in ("mean_volume", "max_volume"):
        match = re.search(rf"{key}:\s*(-?\d+(?:\.\d+)?) dB", result.stderr)
        if match is not None:
            values[key] = float(match.group(1))
    return values


def _experiment(name: str, auto_run_id: UUID) -> dict[str, object]:
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        auto = AutoEditService(settings, engine)
        run = auto.get(auto_run_id)
        if run["status"] != "SUCCEEDED" or run.get("render_run_id") is None:
            raise RuntimeError(f"{name} is not a successful automatic edit")
        renders = StoryRenderService(settings, engine)
        detail = renders.detail(UUID(str(run["render_run_id"])))
        _status, source = renders.content(UUID(str(run["render_run_id"])))
        target = REVIEW / f"{name}.mp4"
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        images = REVIEW / f"{name}-frames"
        images.mkdir(parents=True, exist_ok=True)
        duration_us = detail.plan.total_duration_us
        points = {
            "start": 100_000,
            "middle": duration_us // 2,
            "end": max(0, duration_us - 200_000),
        }
        for transition in detail.plan.transitions:
            if transition.kind != "HARD_CUT":
                to_clip = next(
                    row for row in detail.plan.clips if row.clip_id == transition.to_clip_id
                )
                points[f"transition-{transition.transition_id}"] = (
                    to_clip.output_start_us + transition.overlap_us // 2
                )
        if detail.plan.subtitles:
            first_subtitle = detail.plan.subtitles[0]
            points["subtitle"] = (
                first_subtitle.output_start_us + first_subtitle.output_end_us
            ) // 2
        for key, time_us in points.items():
            _frame(
                settings.ffmpeg_path,
                target,
                time_us,
                images / f"{key}.jpg",
            )
        probe = _run(
            [
                str(settings.ffprobe_path),
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(target),
            ]
        )
        if probe.returncode != 0:
            raise RuntimeError("FFPROBE_FAILED")
        return {
            "name": name,
            "prompt": run["prompt"],
            "auto_edit_run_id": str(auto_run_id),
            "input_asset_ids": run["asset_ids"],
            "render_run_id": run["render_run_id"],
            "storyopt_run_id": run["storyopt_run_id"],
            "file": str(target),
            "sha256": _digest(target),
            "size_bytes": target.stat().st_size,
            "status": detail.run.model_dump(mode="json"),
            "plan": detail.plan.model_dump(mode="json"),
            "probe": json.loads(probe.stdout),
            "audio_stats": _audio_stats(settings.ffmpeg_path, target),
            "frames": {
                key: str(images / f"{key}.jpg")
                for key in points
            },
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", type=UUID, required=True)
    parser.add_argument("--b", type=UUID, required=True)
    parser.add_argument("--c-fast", type=UUID, required=True)
    parser.add_argument("--c-calm", type=UUID, required=True)
    parser.add_argument("--dissolve-control", type=UUID)
    args = parser.parse_args()
    REVIEW.mkdir(parents=True, exist_ok=True)
    rows = {
        "experiment-a-travel": _experiment("experiment-a-travel", args.a),
        "experiment-b-campus": _experiment("experiment-b-campus", args.b),
        "experiment-c-fast": _experiment("experiment-c-fast", args.c_fast),
        "experiment-c-calm": _experiment("experiment-c-calm", args.c_calm),
    }
    if args.dissolve_control is not None:
        rows["transition-dissolve-control"] = _experiment(
            "transition-dissolve-control",
            args.dissolve_control,
        )
    comparison = {
        "same_input_assets": sorted(
            rows["experiment-c-fast"]["input_asset_ids"]
        )
        == sorted(rows["experiment-c-calm"]["input_asset_ids"]),
        "fast_prompt": rows["experiment-c-fast"]["prompt"],
        "calm_prompt": rows["experiment-c-calm"]["prompt"],
        "fast_sha256": rows["experiment-c-fast"]["sha256"],
        "calm_sha256": rows["experiment-c-calm"]["sha256"],
        "fast_timeline_id": rows["experiment-c-fast"]["status"]["plan_id"],
        "calm_timeline_id": rows["experiment-c-calm"]["status"]["plan_id"],
        "different_output": rows["experiment-c-fast"]["sha256"]
        != rows["experiment-c-calm"]["sha256"],
        "fast_summary": {
            "duration_us": rows["experiment-c-fast"]["plan"]["total_duration_us"],
            "clip_count": len(rows["experiment-c-fast"]["plan"]["clips"]),
            "transition_counts": {
                kind: sum(
                    row["kind"] == kind
                    for row in rows["experiment-c-fast"]["plan"]["transitions"]
                )
                for kind in ("HARD_CUT", "DISSOLVE", "FADE")
            },
            "filters": sorted(
                {
                    row["filter_preset"]
                    for row in rows["experiment-c-fast"]["plan"]["clips"]
                }
            ),
            "music": [
                row["track_id"]
                for row in rows["experiment-c-fast"]["plan"]["audio_tracks"]
                if row["kind"] == "MUSIC"
            ],
            "clips": [
                {
                    "asset_id": row["asset_id"],
                    "source_start_us": row["source_start_us"],
                    "source_end_us": row["source_end_us"],
                    "output_duration_us": row["output_end_us"]
                    - row["output_start_us"],
                }
                for row in rows["experiment-c-fast"]["plan"]["clips"]
            ],
        },
        "calm_summary": {
            "duration_us": rows["experiment-c-calm"]["plan"]["total_duration_us"],
            "clip_count": len(rows["experiment-c-calm"]["plan"]["clips"]),
            "transition_counts": {
                kind: sum(
                    row["kind"] == kind
                    for row in rows["experiment-c-calm"]["plan"]["transitions"]
                )
                for kind in ("HARD_CUT", "DISSOLVE", "FADE")
            },
            "filters": sorted(
                {
                    row["filter_preset"]
                    for row in rows["experiment-c-calm"]["plan"]["clips"]
                }
            ),
            "music": [
                row["track_id"]
                for row in rows["experiment-c-calm"]["plan"]["audio_tracks"]
                if row["kind"] == "MUSIC"
            ],
            "clips": [
                {
                    "asset_id": row["asset_id"],
                    "source_start_us": row["source_start_us"],
                    "source_end_us": row["source_end_us"],
                    "output_duration_us": row["output_end_us"]
                    - row["output_start_us"],
                }
                for row in rows["experiment-c-calm"]["plan"]["clips"]
            ],
        },
    }
    document = {
        "schema_version": "coframe.phase07-experiment-evidence/v1",
        "experiments": rows,
        "intent_comparison": comparison,
        "limitations": [
            "Public re-encoded derivatives do not represent independent phone captures.",
            "The generated background music is a project-owned engineering tone, not a production music library.",
            "Subjective narrative quality and user satisfaction are not evaluated.",
        ],
    }
    path = REVIEW / "evidence.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    html = ["<!doctype html><meta charset='utf-8'><title>Phase 07 evidence</title>"]
    html.append("<style>body{font:14px system-ui;max-width:1100px;margin:auto}img{max-width:260px;margin:4px}</style>")
    for name, row in rows.items():
        html.append(f"<h2>{name}</h2><p>{row['prompt']}</p>")
        html.append(f"<video controls src='{Path(str(row['file'])).name}' style='max-width:720px'></video>")
        for frame in row["frames"].values():
            relative = Path(frame).relative_to(REVIEW).as_posix()
            html.append(f"<a href='{relative}'><img src='{relative}'></a>")
    (REVIEW / "index.html").write_text("\n".join(html), encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
