"""Probe supplemental videos, build exact frame indexes, and render review sheets."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from coframe_contracts.time import ticks_to_us

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "datasets/shot_detection/supplemental_validation"
RAW = DATASET / "raw"
ACQUISITION = DATASET / "acquisition-report.json"
FRAME_INDEXES = DATASET / "frame_indexes"
CONTACT_SHEETS = DATASET / "contact_sheets"
PROBE_REPORT = DATASET / "probe-results.jsonl"
FFPROBE = ROOT / ".tools/ffmpeg/9.1/bin/ffprobe.exe"
FFMPEG = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _json_command(arguments: list[str]) -> dict[str, Any]:
    result = subprocess.run(  # noqa: S603
        arguments,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    parsed = json.loads(result.stdout)
    if not isinstance(parsed, dict):
        raise ValueError("FFprobe returned a non-object")
    return parsed


def _probe(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    result = _json_command(
        [
            str(FFPROBE),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            (
                "format=duration,size,format_name:"
                "stream=index,codec_type,codec_name,width,height,avg_frame_rate,"
                "r_frame_rate,time_base,start_time,duration,nb_frames"
            ),
            "-show_entries",
            ("frame=best_effort_timestamp,best_effort_timestamp_time,duration,duration_time"),
            "-of",
            "json",
            str(path),
        ]
    )
    videos = [stream for stream in result["streams"] if stream["codec_type"] == "video"]
    if len(videos) != 1:
        raise ValueError(f"{path.name} must contain exactly one video stream")
    frame_rows = result.get("frames", [])
    if not frame_rows:
        raise ValueError(f"{path.name} has no frame timestamps")
    return result, frame_rows


def _write_index(
    path: Path,
    asset_id: str,
    source_sha256: str,
    stream: dict[str, Any],
    frames: list[dict[str, Any]],
) -> dict[str, Any]:
    base = Fraction(stream["time_base"])
    rows = []
    previous: int | None = None
    for ordinal, frame in enumerate(frames):
        raw_pts = frame.get("best_effort_timestamp")
        if raw_pts in (None, "N/A"):
            raise ValueError(f"{asset_id} has a frame without best_effort_timestamp")
        pts = int(raw_pts)
        if previous is not None and pts <= previous:
            raise ValueError(f"{asset_id} has non-increasing PTS")
        previous = pts
        duration_ticks = frame.get("duration")
        duration = (
            int(duration_ticks)
            if duration_ticks not in (None, "N/A") and int(duration_ticks) > 0
            else None
        )
        first_pts = int(frames[0]["best_effort_timestamp"])
        rows.append(
            {
                "schema_version": "coframe.shot-frame-index-record/v1",
                "asset_id": asset_id,
                "source_sha256": source_sha256,
                "stream_index": int(stream["index"]),
                "frame_index": ordinal,
                "pts": pts,
                "time_base_num": base.numerator,
                "time_base_den": base.denominator,
                "presentation_time_us": ticks_to_us(pts, base),
                "relative_time_us": ticks_to_us(pts - first_pts, base),
                "duration_pts": duration,
                "duration_time_us": ticks_to_us(duration, base) if duration is not None else None,
            }
        )
    content = "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)
    path.write_text(content, encoding="utf-8")
    return {
        "asset_id": asset_id,
        "source_sha256": source_sha256,
        "stream_index": int(stream["index"]),
        "time_base_num": base.numerator,
        "time_base_den": base.denominator,
        "first_pts": rows[0]["pts"],
        "last_pts": rows[-1]["pts"],
        "frame_count": len(rows),
        "index_sha256": _sha256(path),
        "ffprobe_version": "9.1",
    }


def _render_sheets(path: Path, asset_id: str) -> list[str]:
    output = CONTACT_SHEETS / asset_id
    output.mkdir(parents=True, exist_ok=True)
    pattern = output / "sheet-%03d.jpg"
    subprocess.run(  # noqa: S603
        [
            str(FFMPEG),
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-vf",
            (
                "fps=1,scale=192:-2,"
                "drawtext=text='%{n}':x=4:y=4:fontsize=16:"
                "fontcolor=yellow:box=1:boxcolor=black@0.55,"
                "tile=10x10"
            ),
            "-frames:v",
            "20",
            "-fps_mode",
            "vfr",
            "-q:v",
            "3",
            str(pattern),
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    return [item.relative_to(ROOT).as_posix() for item in sorted(output.glob("sheet-*.jpg"))]


def main() -> int:
    acquisition = json.loads(ACQUISITION.read_text(encoding="utf-8"))
    FRAME_INDEXES.mkdir(parents=True, exist_ok=True)
    CONTACT_SHEETS.mkdir(parents=True, exist_ok=True)
    summaries = []
    probes = []
    for record in acquisition["records"]:
        asset_id = record["asset_id"]
        path = ROOT / record["relative_path"]
        digest = _sha256(path)
        if digest != record["local_sha256"]:
            raise ValueError(f"Downloaded file changed: {asset_id}")
        probe, frames = _probe(path)
        streams = [stream for stream in probe["streams"] if stream["codec_type"] == "video"]
        stream = streams[0]
        summary = _write_index(
            FRAME_INDEXES / f"{asset_id}.jsonl",
            asset_id,
            digest,
            stream,
            frames,
        )
        sheets = _render_sheets(path, asset_id)
        probes.append(
            {
                "schema_version": "coframe.phase03115-probe/v1",
                "asset_id": asset_id,
                "format": probe["format"],
                "streams": probe["streams"],
                "selected_stream": stream,
                "source_sha256": digest,
                "frame_index_sha256": summary["index_sha256"],
                "frame_count": summary["frame_count"],
                "contact_sheets": sheets,
            }
        )
        summaries.append(
            {
                **summary,
                "duration_seconds": float(probe["format"]["duration"]),
                "codec": stream["codec_name"],
                "width": int(stream["width"]),
                "height": int(stream["height"]),
                "avg_frame_rate": stream.get("avg_frame_rate"),
                "r_frame_rate": stream.get("r_frame_rate"),
                "contact_sheet_count": len(sheets),
            }
        )
        print(f"{asset_id}: {summary['frame_count']} frames, {len(sheets)} sheets", flush=True)
    PROBE_REPORT.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in probes),
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "coframe.phase03115-frame-index-manifest/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "entries": summaries,
    }
    (FRAME_INDEXES / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "probed_assets": len(summaries),
                "frames": sum(x["frame_count"] for x in summaries),
            }
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"PREPARATION_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
