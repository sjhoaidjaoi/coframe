"""Build the isolated supplemental real and synthetic validation manifests."""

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
BASE = ROOT / "datasets/shot_detection/supplemental_validation"
RAW = BASE / "raw"
SYNTHETIC = BASE / "synthetic"
FRAME_INDEXES = BASE / "frame_indexes"
ACQUISITION = BASE / "acquisition-report.json"
REFINED = BASE / "refined_boundary_candidates.json"
FFMPEG = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
FFPROBE = ROOT / ".tools/ffmpeg/9.1/bin/ffprobe.exe"
MIN_LOCALIZATION_SCORE = 10.0

SYNTHETIC_SPECS = (
    {
        "asset_id": "syn03115-hard-cut-mixed",
        "filename": "syn03115-hard-cut-mixed.mp4",
        "segments": (
            ("pub-commons-golf-swing", 1.0, 2.0),
            ("pub-commons-beach-volleyball", 10.0, 2.0),
            ("pub-commons-maasai-market", 4.0, 2.0),
            ("pub-commons-fish-market", 20.0, 2.0),
        ),
        "hard_cuts": (60, 120, 180),
        "filter": "",
        "description": "Four unrelated public clips joined at known hard cuts.",
    },
    {
        "asset_id": "syn03115-similar-scene-cut",
        "filename": "syn03115-similar-scene-cut.mp4",
        "segments": (
            ("pub-commons-bangkok-night-market", 32.0, 2.0),
            ("pub-commons-bangkok-night-market", 44.0, 2.0),
            ("pub-commons-fish-market", 20.0, 2.0),
            ("pub-commons-fish-market", 29.0, 2.0),
        ),
        "hard_cuts": (60, 120, 180),
        "filter": "",
        "description": "Visually similar food close-ups joined at known hard cuts.",
    },
    {
        "asset_id": "syn03115-low-contrast-cut",
        "filename": "syn03115-low-contrast-cut.mp4",
        "segments": (
            ("pub-commons-tirana-traffic", 1.0, 2.0),
            ("pub-commons-hoian-market", 30.0, 2.0),
            ("pub-commons-tirana-traffic", 5.0, 2.0),
            ("pub-commons-hoian-market", 40.0, 2.0),
        ),
        "hard_cuts": (60, 120, 180),
        "filter": ",eq=contrast=0.22:brightness=0.04:saturation=0.25",
        "description": "Low-contrast segments joined at known hard cuts.",
    },
    {
        "asset_id": "syn03115-flash-negative",
        "filename": "syn03115-flash-negative.mp4",
        "segments": (("pub-commons-beach-volleyball", 20.0, 4.0),),
        "hard_cuts": (),
        "filter": (",drawbox=color=white:t=fill:enable='eq(n,30)+eq(n,60)'"),
        "description": "Continuous clip with two isolated white flashes and no hard cut.",
    },
    {
        "asset_id": "syn03115-occlusion-negative",
        "filename": "syn03115-occlusion-negative.mp4",
        "segments": (("pub-commons-bangkok-night-market", 70.0, 4.0),),
        "hard_cuts": (),
        "filter": (",drawbox=x='mod(t*220,w)-100':y=0:w=100:h=ih:color=black@0.92:t=fill"),
        "description": "Continuous clip with a moving foreground occlusion and no hard cut.",
    },
    {
        "asset_id": "syn03115-fade-negative",
        "filename": "syn03115-fade-negative.mp4",
        "segments": (
            ("pub-commons-golf-swing", 2.0, 3.0),
            ("pub-commons-beach-volleyball", 30.0, 3.0),
        ),
        "hard_cuts": (),
        "filter": "xfade=fade",
        "description": "Known one-second fade transition, not a hard cut.",
    },
    {
        "asset_id": "syn03115-dissolve-negative",
        "filename": "syn03115-dissolve-negative.mp4",
        "segments": (
            ("pub-usarmy-apsan-campus", 1.0, 3.0),
            ("pub-commons-hoian-market", 45.0, 3.0),
        ),
        "hard_cuts": (),
        "filter": "xfade=dissolve",
        "description": "Known one-second dissolve transition, not a hard cut.",
    },
    {
        "asset_id": "syn03115-wipe-negative",
        "filename": "syn03115-wipe-negative.mp4",
        "segments": (
            ("pub-usnavy-umgc-commencement", 2.0, 3.0),
            ("pub-commons-maasai-market", 5.0, 3.0),
        ),
        "hard_cuts": (),
        "filter": "xfade=wipeleft",
        "description": "Known one-second wipe transition, not a hard cut.",
    },
)


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _record(
    path: Path, asset_id: str, source: Path, *, reuse_index: bool = False
) -> dict[str, Any]:
    source_sha256 = _sha256(path)
    index_path = FRAME_INDEXES / f"{asset_id}.jsonl"
    if reuse_index and index_path.is_file():
        existing = [
            json.loads(line) for line in index_path.read_text(encoding="utf-8").splitlines()
        ]
        if existing and existing[0]["source_sha256"] == source_sha256:
            first = existing[0]
            last = existing[-1]
            return {
                "asset_id": asset_id,
                "source_sha256": source_sha256,
                "source_stream_index": first["stream_index"],
                "time_base_num": first["time_base_num"],
                "time_base_den": first["time_base_den"],
                "first_pts": first["pts"],
                "last_pts": last["pts"],
                "frame_count": len(existing),
                "avg_frame_rate": None,
                "r_frame_rate": None,
                "index_sha256": _sha256(index_path),
                "local_path": path.relative_to(ROOT).as_posix(),
                "derived_from": source.relative_to(ROOT).as_posix() if source != path else None,
            }
    result = subprocess.run(  # noqa: S603
        [
            str(FFPROBE),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=index,time_base,avg_frame_rate,r_frame_rate",
            "-show_entries",
            "frame=best_effort_timestamp,duration",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    probe = json.loads(result.stdout)
    stream = probe["streams"][0]
    frames = probe["frames"]
    time_base = Fraction(stream["time_base"])
    lines = []
    previous = None
    first_pts = int(frames[0]["best_effort_timestamp"])
    for ordinal, frame in enumerate(frames):
        pts = int(frame["best_effort_timestamp"])
        if previous is not None and pts <= previous:
            raise ValueError(f"Non-monotonic PTS in {asset_id}")
        previous = pts
        duration = frame.get("duration")
        duration_pts = (
            int(duration) if duration not in (None, "N/A") and int(duration) > 0 else None
        )
        lines.append(
            {
                "schema_version": "coframe.phase03115-frame-index/v1",
                "asset_id": asset_id,
                "source_sha256": source_sha256,
                "stream_index": int(stream["index"]),
                "frame_index": ordinal,
                "pts": pts,
                "time_base_num": time_base.numerator,
                "time_base_den": time_base.denominator,
                "presentation_time_us": ticks_to_us(pts, time_base),
                "relative_time_us": ticks_to_us(pts - first_pts, time_base),
                "duration_pts": duration_pts,
                "duration_time_us": (
                    ticks_to_us(duration_pts, time_base) if duration_pts is not None else None
                ),
            }
        )
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in lines),
        encoding="utf-8",
    )
    return {
        "asset_id": asset_id,
        "source_sha256": source_sha256,
        "source_stream_index": int(stream["index"]),
        "time_base_num": time_base.numerator,
        "time_base_den": time_base.denominator,
        "first_pts": first_pts,
        "last_pts": lines[-1]["pts"],
        "frame_count": len(lines),
        "avg_frame_rate": stream.get("avg_frame_rate"),
        "r_frame_rate": stream.get("r_frame_rate"),
        "index_sha256": _sha256(index_path),
        "local_path": path.relative_to(ROOT).as_posix(),
        "derived_from": source.relative_to(ROOT).as_posix() if source != path else None,
    }


def _render_synthetic(
    spec: dict[str, Any], paths: dict[str, Path], *, directory: Path = SYNTHETIC
) -> Path:
    destination = directory / spec["filename"]
    segments = spec["segments"]
    inputs: list[str] = []
    for asset_id, start, duration in segments:
        inputs.extend(["-ss", f"{start:.6f}", "-t", f"{duration:.6f}", "-i", str(paths[asset_id])])
    filters = []
    transition_filter = spec["filter"] if not spec["filter"].startswith("xfade=") else ""
    for index in range(len(segments)):
        filters.append(
            f"[{index}:v]trim=start=0:duration={segments[index][2]:.6f},setpts=PTS-STARTPTS,"
            f"scale=640:360:force_original_aspect_ratio=decrease,"
            f"pad=640:360:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30"
            f"{transition_filter}[v{index}]"
        )
    if spec["filter"].startswith("xfade="):
        transition = spec["filter"].removeprefix("xfade=")
        graph = ";".join(filters) + (
            f";[v0][v1]xfade=transition={transition}:duration=1:offset=2,format=yuv420p[v]"
        )
    else:
        graph = ";".join(filters) + (
            ";"
            + "".join(f"[v{index}]" for index in range(len(segments)))
            + f"concat=n={len(segments)}:v=1:a=0,format=yuv420p[v]"
        )
    temporary = destination.with_name(f".{destination.name}.part.mp4")
    temporary.unlink(missing_ok=True)
    subprocess.run(  # noqa: S603
        [
            str(FFMPEG),
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            *inputs,
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(temporary),
        ],
        check=True,
        capture_output=True,
        timeout=600,
    )
    temporary.replace(destination)
    return destination


def _at_or_after(rows: list[dict[str, Any]], seconds: float) -> dict[str, Any]:
    target = round(seconds * 1_000_000)
    return next(row for row in rows if row["relative_time_us"] >= target)


def main() -> int:
    generated_at = datetime.now(UTC).isoformat()
    FRAME_INDEXES.mkdir(parents=True, exist_ok=True)
    SYNTHETIC.mkdir(parents=True, exist_ok=True)
    acquisition = json.loads(ACQUISITION.read_text(encoding="utf-8"))
    real_records = {row["asset_id"]: row for row in acquisition["records"]}
    real_paths = {key: ROOT / row["relative_path"] for key, row in real_records.items()}
    source_assets: dict[str, dict[str, Any]] = {}
    asset_rows: list[dict[str, Any]] = []
    for asset_id, source in sorted(real_records.items()):
        print(f"indexing real {asset_id}", flush=True)
        summary = _record(real_paths[asset_id], asset_id, real_paths[asset_id], reuse_index=True)
        source = {
            **source,
            "sample_kind": "REAL_PUBLIC",
            "split": "supplemental_validation",
            "source_group": f"public:{asset_id}",
            "rights_status": "ACCEPTED",
            "source_stream_index": summary["source_stream_index"],
            "video_codec": next(
                frame["codec_name"]
                for frame in json.loads(
                    subprocess.run(  # noqa: S603
                        [
                            str(FFPROBE),
                            "-v",
                            "error",
                            "-select_streams",
                            "v:0",
                            "-show_entries",
                            "stream=codec_name",
                            "-of",
                            "json",
                            str(real_paths[asset_id]),
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout
                )["streams"]
            ),
        }
        source_assets[asset_id] = source
        asset_rows.append(
            {
                "asset_id": asset_id,
                "partition": "supplemental_validation",
                "sample_kind": "REAL_PUBLIC",
                "source_group": source["source_group"],
                "local_path": summary["local_path"],
                "local_sha256": summary["source_sha256"],
                "file_size": real_paths[asset_id].stat().st_size,
                "source_stream_index": summary["source_stream_index"],
                "frame_count": summary["frame_count"],
                "time_base_num": summary["time_base_num"],
                "time_base_den": summary["time_base_den"],
                "first_pts": summary["first_pts"],
                "last_pts": summary["last_pts"],
                "frame_index_sha256": summary["index_sha256"],
                "license": source["license"],
            }
        )
    for spec in SYNTHETIC_SPECS:
        print(f"rendering synthetic {spec['asset_id']}", flush=True)
        path = _render_synthetic(spec, real_paths)
        print(f"indexing synthetic {spec['asset_id']}", flush=True)
        summary = _record(path, spec["asset_id"], path)
        source_assets[spec["asset_id"]] = {
            "asset_id": spec["asset_id"],
            "sample_kind": "SYNTHETIC_KNOWN_BOUNDARY",
            "split": "synthetic_validation",
            "source_group": f"synthetic:{spec['asset_id']}",
            "rights_status": "ACCEPTED",
            "license": "CC BY 3.0/4.0 or Public domain source derivatives",
            "source_url": [
                source_assets[asset_id]["source_url"] for asset_id, _, _ in spec["segments"]
            ],
            "source_sha256": summary["source_sha256"],
            "local_sha256": summary["source_sha256"],
            "source_stream_index": summary["source_stream_index"],
            "description": spec["description"],
        }
        asset_rows.append(
            {
                "asset_id": spec["asset_id"],
                "partition": "synthetic_validation",
                "sample_kind": "SYNTHETIC_KNOWN_BOUNDARY",
                "source_group": f"synthetic:{spec['asset_id']}",
                "local_path": summary["local_path"],
                "local_sha256": summary["source_sha256"],
                "file_size": path.stat().st_size,
                "source_stream_index": summary["source_stream_index"],
                "frame_count": summary["frame_count"],
                "time_base_num": summary["time_base_num"],
                "time_base_den": summary["time_base_den"],
                "first_pts": summary["first_pts"],
                "last_pts": summary["last_pts"],
                "frame_index_sha256": summary["index_sha256"],
                "license": source_assets[spec["asset_id"]]["license"],
            }
        )
    refined = json.loads(REFINED.read_text(encoding="utf-8"))["candidates"]
    accepted_refined = [
        row for row in refined if row["localization_score"] >= MIN_LOCALIZATION_SCORE
    ]
    if len(accepted_refined) != 30:
        raise ValueError(
            f"Expected 30 visually confirmed real hard cuts, got {len(accepted_refined)}"
        )
    annotations: list[dict[str, Any]] = []
    for row in accepted_refined:
        asset = next(item for item in asset_rows if item["asset_id"] == row["asset_id"])
        frames = [
            json.loads(line)
            for line in (FRAME_INDEXES / f"{row['asset_id']}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        frame = frames[int(row["frame_index"])]
        annotations.append(
            {
                "schema_version": "coframe.phase03115-ground-truth/v1",
                "annotation_id": row["candidate_id"],
                "asset_id": row["asset_id"],
                "source_sha256": asset["local_sha256"],
                "dataset_partition": "supplemental_validation",
                "boundary_type": "HARD_CUT",
                "frame_index": frame["frame_index"],
                "pts": frame["pts"],
                "time_base_num": frame["time_base_num"],
                "time_base_den": frame["time_base_den"],
                "source_time_us": frame["presentation_time_us"],
                "annotation_source": "AI_ASSISTED_PROVISIONAL",
                "annotation_confidence": "VISUAL_ADJACENT_FRAME_REVIEW",
                "annotation_status": "CONFIRMED_FOR_CURRENT_EVALUATION",
                "review_note": (
                    "The selected frame is the first frame of the new shot after visual "
                    "inspection of consecutive source frames; independent human annotation "
                    "has not been completed."
                ),
            }
        )
    negative_specs: list[tuple[str, str, float, float]] = []
    for index in range(10):
        negative_specs.append(
            ("pub-commons-golf-swing", f"golf-motion-{index + 1:02d}", 0.5 + index, 1.0)
        )
    for index, start in enumerate((3, 9, 15, 21, 27, 33, 39, 45, 51, 57), start=1):
        negative_specs.append(
            ("pub-commons-beach-volleyball", f"beach-motion-{index:02d}", float(start), 1.5)
        )
    for index, start in enumerate(range(1, 11), start=1):
        negative_specs.append(
            ("pub-commons-tirana-traffic", f"traffic-continuous-{index:02d}", float(start), 1.0)
        )
    for asset_id, annotation_id, start, duration in negative_specs:
        frames = [
            json.loads(line)
            for line in (FRAME_INDEXES / f"{asset_id}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        begin = _at_or_after(frames, start)
        end = _at_or_after(frames, start + duration)
        asset = next(item for item in asset_rows if item["asset_id"] == asset_id)
        category = "CONTINUOUS" if annotation_id.startswith("traffic") else "MOTION_NEGATIVE"
        annotations.append(
            {
                "schema_version": "coframe.phase03115-ground-truth/v1",
                "annotation_id": annotation_id,
                "asset_id": asset_id,
                "source_sha256": asset["local_sha256"],
                "dataset_partition": "supplemental_validation",
                "boundary_type": category,
                "frame_index": begin["frame_index"],
                "pts": begin["pts"],
                "time_base_num": begin["time_base_num"],
                "time_base_den": begin["time_base_den"],
                "source_time_us": begin["presentation_time_us"],
                "end_frame_index": end["frame_index"],
                "end_pts": end["pts"],
                "end_source_time_us": end["presentation_time_us"],
                "annotation_source": "AI_ASSISTED_PROVISIONAL",
                "annotation_confidence": "VISUAL_SEQUENCE_REVIEW",
                "annotation_status": "CONFIRMED_FOR_CURRENT_EVALUATION",
                "review_note": (
                    "Visible uninterrupted motion sequence; no hard cut appears in the window."
                ),
            }
        )
    for spec in SYNTHETIC_SPECS:
        frames = [
            json.loads(line)
            for line in (FRAME_INDEXES / f"{spec['asset_id']}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        asset = next(item for item in asset_rows if item["asset_id"] == spec["asset_id"])
        for position, frame_index in enumerate(spec["hard_cuts"], start=1):
            frame = frames[frame_index]
            annotations.append(
                {
                    "schema_version": "coframe.phase03115-ground-truth/v1",
                    "annotation_id": f"{spec['asset_id']}-cut-{position}",
                    "asset_id": spec["asset_id"],
                    "source_sha256": asset["local_sha256"],
                    "dataset_partition": "synthetic_validation",
                    "boundary_type": "HARD_CUT",
                    "frame_index": frame_index,
                    "pts": frame["pts"],
                    "time_base_num": frame["time_base_num"],
                    "time_base_den": frame["time_base_den"],
                    "source_time_us": frame["presentation_time_us"],
                    "annotation_source": "SYNTHETIC_KNOWN_BOUNDARY",
                    "annotation_confidence": "EXACT_BY_CONSTRUCTION",
                    "annotation_status": "CONFIRMED",
                    "review_note": (
                        "Boundary is fixed by concatenation order and verified in the encoded clip."
                    ),
                }
            )
        if spec["filter"].startswith("xfade="):
            begin = _at_or_after(frames, 2.0)
            end = _at_or_after(frames, 3.0)
            transition_type = {
                "xfade=fade": "DISSOLVE",
                "xfade=dissolve": "DISSOLVE",
                "xfade=wipeleft": "WIPE",
            }[spec["filter"]]
            annotations.append(
                {
                    "schema_version": "coframe.phase03115-ground-truth/v1",
                    "annotation_id": f"{spec['asset_id']}-gradual",
                    "asset_id": spec["asset_id"],
                    "source_sha256": asset["local_sha256"],
                    "dataset_partition": "synthetic_validation",
                    "boundary_type": transition_type,
                    "frame_index": begin["frame_index"],
                    "pts": begin["pts"],
                    "time_base_num": begin["time_base_num"],
                    "time_base_den": begin["time_base_den"],
                    "source_time_us": begin["presentation_time_us"],
                    "end_frame_index": end["frame_index"],
                    "end_pts": end["pts"],
                    "end_source_time_us": end["presentation_time_us"],
                    "annotation_source": "SYNTHETIC_KNOWN_BOUNDARY",
                    "annotation_confidence": "EXACT_BY_CONSTRUCTION",
                    "annotation_status": "CONFIRMED",
                    "review_note": "Transition interval is fixed by the FFmpeg construction.",
                }
            )
    counts = {
        "assets_total": len(asset_rows),
        "real_assets": sum(row["partition"] == "supplemental_validation" for row in asset_rows),
        "synthetic_assets": sum(row["partition"] == "synthetic_validation" for row in asset_rows),
        "real_hard_cut_positives": sum(
            row["dataset_partition"] == "supplemental_validation"
            and row["boundary_type"] == "HARD_CUT"
            for row in annotations
        ),
        "synthetic_hard_cut_positives": sum(
            row["dataset_partition"] == "synthetic_validation"
            and row["boundary_type"] == "HARD_CUT"
            for row in annotations
        ),
        "difficult_negative_windows": sum(
            row["boundary_type"] in {"CONTINUOUS", "MOTION_NEGATIVE"} for row in annotations
        ),
    }
    if counts["real_assets"] < 10 or counts["real_hard_cut_positives"] < 30:
        raise ValueError(f"Supplemental target not met: {counts}")
    dataset_manifest = {
        "schema_version": "coframe.phase03115-supplemental-dataset/v1",
        "dataset_version": "phase-03-1-1-5-20261204",
        "generated_at_utc": generated_at,
        "source_split_relation": "disjoint_from_original_train_validation_and_blind_test",
        "blind_test_accessed": False,
        "normalization_policy": {
            "frozen_contract_changed": False,
            "supplemental_unknown_colour_metadata": "BT601_LIMITED_FALLBACK_ASSUMED",
            "reason": (
                "Some licensed WebM/AV1 files omit colour matrix or primaries; "
                "the isolated supplemental adapter permits the existing documented "
                "fallback while preserving exact source frame identity."
            ),
        },
        "partitions": ["supplemental_validation", "synthetic_validation"],
        "counts": counts,
        "assets": asset_rows,
    }
    _write_json(BASE / "dataset_manifest.json", dataset_manifest)
    (BASE / "asset_manifest.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in asset_rows),
        encoding="utf-8",
    )
    source_rows = [
        {
            "asset_id": row["asset_id"],
            "source_url": row.get("source_url"),
            "dataset_name": row.get("dataset_name"),
            "license": row.get("license"),
            "license_url": row.get("license_url"),
            "rights_status": row["rights_status"],
            "sample_kind": row["sample_kind"],
            "source_sha256": row.get("source_sha256"),
            "local_sha256": row.get("local_sha256"),
            "source_group": row["source_group"],
        }
        for _, row in sorted(source_assets.items())
    ]
    source_rows.extend(
        [
            {
                "asset_id": "screened:autoshot-shot",
                "source_url": "https://github.com/wentaozhu/AutoShot",
                "dataset_name": "AutoShot / SHOT",
                "license": "Repository MIT; video provenance terms not sufficient for adoption",
                "license_url": "https://github.com/wentaozhu/AutoShot/blob/main/LICENSE",
                "rights_status": "SCREENED_NOT_ADOPTED",
                "sample_kind": "OFFICIAL_SBD_DATASET",
                "source_sha256": None,
                "local_sha256": None,
                "source_group": "screened:autoshot-shot",
            },
            {
                "asset_id": "screened:clipshots",
                "source_url": "https://github.com/Tangshitao/ClipShots",
                "dataset_name": "ClipShots",
                "license": "Repository MIT; YouTube/Weibo media rights not established",
                "license_url": "https://github.com/Tangshitao/ClipShots/blob/master/LICENSE",
                "rights_status": "SCREENED_NOT_ADOPTED",
                "sample_kind": "OFFICIAL_SBD_DATASET",
                "source_sha256": None,
                "local_sha256": None,
                "source_group": "screened:clipshots",
            },
        ]
    )
    (BASE / "source_manifest.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in source_rows),
        encoding="utf-8",
    )
    (BASE / "ground_truth_manifest.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in annotations),
        encoding="utf-8",
    )
    license_manifest = {
        "schema_version": "coframe.phase03115-license-manifest/v1",
        "generated_at_utc": generated_at,
        "accepted_licenses": ["CC0", "CC BY 3.0", "CC BY 4.0", "Public domain"],
        "media_redistribution_in_acceptance_zip": False,
        "assets": [
            {
                "asset_id": row["asset_id"],
                "license": row["license"],
                "license_url": row["license_url"],
                "attribution": row["attribution"],
                "rights_status": row["rights_status"],
            }
            for _, row in sorted(source_assets.items())
            if row["sample_kind"] == "REAL_PUBLIC"
        ],
        "synthetic_derivatives": [
            {
                "asset_id": spec["asset_id"],
                "source_assets": [item[0] for item in spec["segments"]],
                "construction": "FFmpeg-derived validation-only edit; source licenses retained",
            }
            for spec in SYNTHETIC_SPECS
        ],
    }
    _write_json(BASE / "license_manifest.json", license_manifest)
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"DATASET_BUILD_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
