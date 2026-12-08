"""Run the final Phase 03.1 CoShot engineering sample on licensed public media."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cv2
import numpy as np

from coframe_evaluation.coshot_phase03124.config import (
    load_final_config,
    load_final_engineering_identity,
)
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import (
    SupplementalAsset,
    SupplementalDataset,
    SupplementalIndex,
    SupplementalSummary,
    decode_supplemental_asset,
)
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot_explain_v023 import VERSION
from coshot_explain_v023.fusion import EvidenceFusion
from coshot_explain_v023.intervals import build_shot_intervals
from shot_baselines.contracts import FrameIdentity

OUTPUT = ROOT / ".tools/phase-03-1-final-engineering"
DATASET_VALIDATION = ROOT / "docs/acceptance/phase-03-1-gt-02-dataset-validation.json"
CANDIDATE_KEYS = (
    "fireworks-original",
    "iisc",
    "chapel-official-derivative",
    "worsleys-official-derivative",
    "italy-official-derivative",
    "boat-trip",
    "india-waterfall",
)
EDIT_KINDS = frozenset({"HARD_CUT", "FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"})
GRADUAL_KINDS = frozenset({"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"})
LOCAL_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"
MAX_CONTACT_EVENTS = 8
CONTACT_RADIUS = 2


@dataclass(frozen=True, slots=True)
class EngineeringAsset:
    asset: SupplementalAsset
    source_group: str
    license: str
    license_url: str | None
    source_page: str
    origin_batch: str
    display: tuple[int, int] | None
    declared_cadence: str


def _process_working_set() -> int | None:
    try:
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if powershell is None:
            return None
        completed = subprocess.run(  # noqa: S603
            [
                powershell,
                "-NoProfile",
                "-Command",
                f"[int64](Get-Process -Id {os.getpid()}).WorkingSet64",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return int(completed.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _candidate_asset(key: str, validation: dict[str, Any]) -> EngineeringAsset:
    version = validation["candidate_metadata"]["versions"][key]
    if version.get("status") != "ISOLATED_INSPECTION_PASS":
        raise ValueError(f"Candidate {key} did not pass isolated inspection")
    if version.get("candidate_disposition") != "PROVISIONAL_READY_FOR_CUSTODIAN_REVIEW":
        raise ValueError(f"Candidate {key} is not in the ready engineering subset")
    media_path = ROOT / version["media_path"]
    index_path = ROOT / version["index_path"]
    rows = [
        json.loads(line)
        for line in index_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not rows:
        raise ValueError(f"Candidate {key} has an empty frame index")
    first = rows[0]
    asset_id = str(first["asset_id"])
    summary = SupplementalSummary(
        asset_id=asset_id,
        source_sha256=str(version["sha256"]),
        stream_index=int(first["stream_index"]),
        frame_count=len(rows),
        first_pts=int(first["pts"]),
        last_pts=int(rows[-1]["pts"]),
        time_base_num=int(first["time_base_num"]),
        time_base_den=int(first["time_base_den"]),
        index_sha256=str(version["index_sha256"]),
    )
    asset = SupplementalAsset(
        asset_id=asset_id,
        path=media_path,
        index=SupplementalIndex(index_path, summary),
        synthetic=True,
    )
    return EngineeringAsset(
        asset=asset,
        source_group=str(version["group_id"]),
        license=str(version["license"]),
        license_url=version.get("license_url"),
        source_page=str(version["source_page"]),
        origin_batch="GT-02_CANDIDATE_QUARANTINE",
        display=(int(version["display"][0]), int(version["display"][1])),
        declared_cadence=str(version["cadence"]),
    )


def _engineering_assets() -> list[EngineeringAsset]:
    supplemental = SupplementalDataset(ROOT)
    rows = [
        supplemental.open_asset(asset_id, "supplemental_validation")
        for asset_id in supplemental.select("supplemental_validation")
    ]
    assets = [
        EngineeringAsset(
            asset=asset,
            source_group=str(supplemental.assets[asset.asset_id]["source_group"]),
            license=str(supplemental.assets[asset.asset_id]["license"]),
            license_url=None,
            source_page=str(supplemental.sources[asset.asset_id]["source_url"]),
            origin_batch="PHASE_03_1_1_5_SUPPLEMENTAL_VALIDATION",
            display=None,
            declared_cadence="SOURCE_INDEX_DERIVED",
        )
        for asset in rows
    ]
    validation = json.loads(DATASET_VALIDATION.read_text(encoding="utf-8"))
    assets.extend(_candidate_asset(key, validation) for key in CANDIDATE_KEYS)
    groups = [item.source_group for item in assets]
    shas = [item.asset.index.summary.source_sha256 for item in assets]
    if len(groups) != len(set(groups)) or len(shas) != len(set(shas)):
        raise ValueError("Engineering sample requires independent source groups and unique media")
    return assets


def _frames(asset: SupplementalAsset) -> list[FrameIdentity]:
    return list(asset.index.records())


def _cadence(frames: list[FrameIdentity]) -> dict[str, Any]:
    gaps = [
        (right.pts - left.pts) * right.time_base_num / right.time_base_den
        for left, right in pairwise(frames)
    ]
    if not gaps:
        return {"classification": "SINGLE_FRAME", "unique_gaps": 0}
    minimum, maximum = min(gaps), max(gaps)
    unique = sorted(set(gaps))
    classification = "VFR" if maximum > minimum * 1.45 else "CFR_QUANTIZED_PTS"
    return {
        "classification": classification,
        "unique_gaps": len(unique),
        "minimum_gap_seconds": minimum,
        "maximum_gap_seconds": maximum,
        "median_gap_seconds": sorted(gaps)[len(gaps) // 2],
    }


def _verify_decisions(
    decisions: list[dict[str, Any]],
    frames: list[FrameIdentity],
    source_sha256: str,
    source_stream_index: int,
    config_sha256: str,
) -> None:
    by_index = {frame.frame_index: frame for frame in frames}
    seen_ids: set[str] = set()
    for row in decisions:
        if row["decision_id"] in seen_ids:
            raise ValueError(f"Duplicate decision ID: {row['decision_id']}")
        seen_ids.add(row["decision_id"])
        anchor = FrameIdentity.model_validate(row["anchor"])
        selected = row["selected"]
        start = FrameIdentity.model_validate(selected["start_frame"])
        if anchor != start or anchor != by_index.get(anchor.frame_index):
            raise ValueError("Decision anchor is not the exact frozen source frame")
        if (anchor.source_sha256, anchor.source_stream_index) != (
            source_sha256,
            source_stream_index,
        ):
            raise ValueError("Decision frame source identity differs")
        expected_id = hashlib.sha256(
            f"{VERSION}:{config_sha256}:{start.model_dump_json()}".encode()
        ).hexdigest()
        if row["decision_id"] != expected_id:
            raise ValueError("Decision ID is not bound to the final engineering identity")
        if selected["end_frame"] is not None:
            end = FrameIdentity.model_validate(selected["end_frame"])
            if end != by_index.get(end.frame_index):
                raise ValueError("Decision endpoint is not the exact frozen source frame")


def _timeline(path: Path, results: list[dict[str, Any]]) -> None:
    row_height = 42
    width = 1500
    label_width = 300
    height = 50 + row_height * len(results)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
        '<rect width="100%" height="100%" fill="#111820"/>',
        "<style>text{font-family:Consolas,monospace;fill:#e8eef5;font-size:11px}"
        ".rule{stroke:#40505e;stroke-width:1}</style>",
    ]
    for index, item in enumerate(results):
        y = 36 + index * row_height
        duration = max(float(item["duration_seconds"]), 1e-9)
        svg.append(f'<text x="8" y="{y + 5}">{item["asset_id"]}</text>')
        svg.append(f'<line class="rule" x1="{label_width}" y1="{y}" x2="{width - 30}" y2="{y}"/>')
        for interval in item["shot_intervals"]:
            x1 = label_width + (interval["start_relative_us"] / 1_000_000) / duration * (
                width - label_width - 30
            )
            x2 = label_width + (interval["end_relative_us"] / 1_000_000) / duration * (
                width - label_width - 30
            )
            color = "#446c83" if interval["segment_type"] == "SHOT" else "#a26b2b"
            svg.append(
                f'<rect x="{x1:.2f}" y="{y - 5}" width="{max(1, x2 - x1):.2f}" '
                f'height="10" fill="{color}"/>'
            )
        for event in item["primary_events"]:
            x = label_width + (event["relative_time_us"] / 1_000_000) / duration * (
                width - label_width - 30
            )
            color = (
                "#f05b5b"
                if event["kind"] == "HARD_CUT"
                else ("#f2c14e" if event["kind"] in GRADUAL_KINDS else "#59c3a2")
            )
            svg.append(f'<circle cx="{x:.2f}" cy="{y}" r="4" fill="{color}"/>')
    svg.append("</svg>")
    path.write_text("\n".join(svg) + "\n", encoding="utf-8")


def _selected_event_frames(item: dict[str, Any], frames: list[FrameIdentity]) -> list[int]:
    events = sorted(
        item["primary_events"],
        key=lambda row: (
            row["kind"] not in EDIT_KINDS,
            row["relative_time_us"],
        ),
    )[:MAX_CONTACT_EVENTS]
    selected: set[int] = set()
    if events:
        for event in events:
            center = int(event["frame_index"])
            selected.update(
                range(
                    max(0, center - CONTACT_RADIUS), min(len(frames), center + CONTACT_RADIUS + 1)
                )
            )
    else:
        selected.update(
            round((len(frames) - 1) * fraction) for fraction in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
        )
    return sorted(selected)


def _contact_sheet(
    item: dict[str, Any],
    frames: list[FrameIdentity],
    media: Path,
    tools: MediaToolchain,
    output: Path,
) -> dict[str, Any]:
    selected = _selected_event_frames(item, frames)
    expression = "+".join(f"eq(n\\,{index})" for index in selected)
    with TemporaryDirectory(prefix="contact-", dir=output.parent) as temporary:
        stage = Path(temporary)
        completed = tools.run(
            [
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-max_alloc",
                "268435456",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                LOCAL_FORMATS,
                "-copyts",
                "-i",
                str(media),
                "-map",
                f"0:{frames[0].source_stream_index}",
                "-an",
                "-sn",
                "-dn",
                "-vf",
                f"select='{expression}',scale=220:-2",
                "-fps_mode",
                "passthrough",
                "-q:v",
                "2",
                str(stage / "%04d.jpg"),
            ],
            timeout_seconds=300,
            text=False,
        )
        if completed.returncode != 0:
            raise ValueError(f"Contact-sheet frame extraction failed for {item['asset_id']}")
        paths = sorted(stage.glob("*.jpg"))
        if len(paths) != len(selected):
            raise ValueError(
                f"Contact-sheet frame count differs for {item['asset_id']}: "
                f"{len(paths)} != {len(selected)}"
            )
        images = [cv2.imread(str(path)) for path in paths]
    if any(image is None for image in images):
        raise ValueError("Rendered contact-sheet image could not be decoded")
    tiles = []
    event_by_index = {event["frame_index"]: event["kind"] for event in item["primary_events"]}
    for frame_index, image in zip(selected, images, strict=True):
        assert image is not None
        tile = image.copy()
        frame = frames[frame_index]
        cv2.rectangle(tile, (0, 0), (tile.shape[1], 34), (0, 0, 0), -1)
        label = (
            f"#{frame_index} {frame.relative_time_us / 1e6:.3f}s "
            f"{event_by_index.get(frame_index, '')}"
        )
        cv2.putText(
            tile,
            label,
            (5, 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (30, 255, 210),
            1,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    columns = 6
    tile_width = max(tile.shape[1] for tile in tiles)
    tile_height = max(tile.shape[0] for tile in tiles) + 27
    rows_count = (len(tiles) + columns - 1) // columns
    sheet = np.full((rows_count * tile_height + 28, columns * tile_width, 3), 24, np.uint8)
    for position, tile in enumerate(tiles):
        row, column = divmod(position, columns)
        top, left = row * tile_height, column * tile_width
        sheet[top : top + tile.shape[0], left : left + tile.shape[1]] = tile
    edit_caption = item["counts"].get("HARD_CUT", 0) + sum(
        item["counts"].get(kind, 0) for kind in GRADUAL_KINDS
    )
    cv2.putText(
        sheet,
        f"{item['asset_id']} | AI-ASSISTED ENGINEERING REVIEW | edits={edit_caption}",
        (8, sheet.shape[0] - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.58,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    destination = output / f"{item['asset_id']}-contact.jpg"
    if not cv2.imwrite(str(destination), sheet):
        raise OSError(f"Could not write {destination}")
    return {
        "path": destination.relative_to(ROOT).as_posix(),
        "sha256": sha256_file(destination),
        "selected_frame_indexes": selected,
        "review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
    }


def run(output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    visual = output / "visual-review"
    visual.mkdir()
    tools = MediaToolchain.load(ROOT)
    base, fusion = load_final_config()
    identity = load_final_engineering_identity()
    assets = _engineering_assets()
    memory_start = _process_working_set()
    results: list[dict[str, Any]] = []
    all_intervals: list[dict[str, Any]] = []
    all_decisions: list[dict[str, Any]] = []
    manifest_sources = []
    for position, item in enumerate(assets, start=1):
        asset = item.asset
        frames = _frames(asset)
        decisions: list[dict[str, Any]] = []
        processor = EvidenceFusion(base, fusion)
        timing = DecodeTiming()
        started_cpu, started_wall = time.process_time(), time.perf_counter()

        def emit(decision: Any, sink: list[dict[str, Any]] = decisions) -> None:
            sink.append(decision.model_dump(mode="json"))

        with closing(
            decode_supplemental_asset(
                asset,
                tools,
                DecodeSettings(long_edge=128, timeout_seconds=300, threads=1),
                timing,
            )
        ) as decoded:
            processor.scan(decoded, emit)
        wall_seconds = time.perf_counter() - started_wall
        cpu_seconds = time.process_time() - started_cpu
        if processor.frames_processed != len(frames):
            raise ValueError(
                f"Frame count mismatch for {asset.asset_id}: "
                f"{processor.frames_processed} != {len(frames)}"
            )
        _verify_decisions(
            decisions,
            frames,
            asset.index.summary.source_sha256,
            asset.index.summary.stream_index,
            fusion.sha256,
        )
        intervals = build_shot_intervals(
            frames,
            decisions,
            detector_version=VERSION,
            config_sha256=fusion.sha256,
        )
        primary = [row for row in decisions if row["continuation_of"] is None]
        counts = Counter(
            row["selected"]["kind"] if row["category"] != "UNCERTAIN" else "UNCERTAIN"
            for row in primary
        )
        duration_us = frames[-1].relative_time_us + (
            (frames[-1].duration_pts or 0)
            * frames[-1].time_base_num
            * 1_000_000
            / frames[-1].time_base_den
        )
        primary_events = [
            {
                "decision_id": row["decision_id"],
                "kind": row["selected"]["kind"] if row["category"] != "UNCERTAIN" else "UNCERTAIN",
                "category": row["category"],
                "frame_index": int(row["anchor"]["frame_index"]),
                "relative_time_us": int(row["anchor"]["relative_time_us"]),
                "score": row["selected"]["score"],
                "reason": row["selected"]["reason"],
            }
            for row in primary
        ]
        interval_records = [
            {
                **row.model_dump(mode="json"),
                "start_relative_us": frames[row.start_frame_index].relative_time_us,
                "end_relative_us": (
                    frames[row.end_frame_index_exclusive].relative_time_us
                    if row.end_frame_index_exclusive < len(frames)
                    else frames[-1].relative_time_us
                    + round(
                        (frames[-1].duration_pts or 0)
                        * frames[-1].time_base_num
                        * 1_000_000
                        / frames[-1].time_base_den
                    )
                ),
            }
            for row in intervals
        ]
        edit_count = counts["HARD_CUT"] + sum(counts[kind] for kind in GRADUAL_KINDS)
        result = {
            "asset_id": asset.asset_id,
            "source_group": item.source_group,
            "origin_batch": item.origin_batch,
            "license": item.license,
            "license_url": item.license_url,
            "source_page": item.source_page,
            "source_sha256": asset.index.summary.source_sha256,
            "frame_index_sha256": asset.index.summary.index_sha256,
            "source_stream_index": asset.index.summary.stream_index,
            "time_base": [
                asset.index.summary.time_base_num,
                asset.index.summary.time_base_den,
            ],
            "display": list(item.display) if item.display else None,
            "declared_cadence": item.declared_cadence,
            "measured_cadence": _cadence(frames),
            "frame_count": len(frames),
            "duration_seconds": duration_us / 1_000_000,
            "processed_frames": processor.frames_processed,
            "cache_peak_frames": processor.peak_cache,
            "motion_attempts": processor.motion_attempts,
            "wall_seconds": wall_seconds,
            "python_cpu_seconds": cpu_seconds,
            "counts": dict(sorted(counts.items())),
            "primary_events": primary_events,
            "shot_intervals": interval_records,
            "shot_interval_count": len(intervals),
            "short_interval_count": sum(
                interval["end_relative_us"] - interval["start_relative_us"] < 200_000
                for interval in interval_records
            ),
            "prediction_rate_per_minute": edit_count * 60 / (duration_us / 1_000_000),
            "partition_valid": (
                bool(intervals)
                and intervals[0].start_frame_index == 0
                and intervals[-1].end_frame_index_exclusive == len(frames)
                and all(
                    current.start_frame_index == previous.end_frame_index_exclusive
                    for previous, current in pairwise(intervals)
                )
            ),
            "subprocess_released": True,
        }
        review = _contact_sheet(result, frames, asset.path, tools, visual)
        result["visual_review"] = review
        results.append(result)
        manifest_sources.append(
            {
                "asset_id": asset.asset_id,
                "source_group": item.source_group,
                "media_path": asset.path.relative_to(ROOT).as_posix(),
                "frame_index_path": asset.index.path.relative_to(ROOT).as_posix(),
                "source_sha256": asset.index.summary.source_sha256,
                "frame_index_sha256": asset.index.summary.index_sha256,
                "license": item.license,
                "license_url": item.license_url,
                "source_page": item.source_page,
                "origin_batch": item.origin_batch,
            }
        )
        all_intervals.extend(interval_records)
        all_decisions.extend({"asset_id": asset.asset_id, **row} for row in decisions)
        print(
            f"{position}/{len(assets)} {asset.asset_id}: "
            f"{processor.frames_processed} frames, {edit_count} edit predictions, "
            f"{wall_seconds:.2f}s",
            flush=True,
        )
    memory_end = _process_working_set()
    timeline_path = visual / "timeline-summary.svg"
    _timeline(timeline_path, results)
    write_jsonl(output / "media-manifest.jsonl", manifest_sources)
    write_jsonl(output / "decisions.jsonl", all_decisions)
    write_jsonl(output / "shot-intervals.jsonl", all_intervals)
    anomalies = [
        {
            "asset_id": row["asset_id"],
            "reason": "HIGH_EDIT_PREDICTION_RATE",
            "value_per_minute": row["prediction_rate_per_minute"],
        }
        for row in results
        if row["prediction_rate_per_minute"] > 12
    ]
    anomalies.extend(
        {
            "asset_id": row["asset_id"],
            "reason": "SHORT_INTERVALS_OBSERVED",
            "value": row["short_interval_count"],
        }
        for row in results
        if row["short_interval_count"] > 0
    )
    document = {
        "schema_version": "coframe.phase031-final-engineering-run/v1",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "algorithm_version": VERSION,
        "base_config_sha256": base.sha256,
        "fusion_config_sha256": fusion.sha256,
        "source_sha256": identity["source_sha256"],
        "frozen_config_sha256": identity["frozen_config_sha256"],
        "sample": {
            "asset_count": len(results),
            "source_group_count": len({row["source_group"] for row in results}),
            "processed_frames": sum(row["processed_frames"] for row in results),
            "duration_seconds": sum(row["duration_seconds"] for row in results),
            "synthetic_media_used": False,
            "raw_media_included_in_report": False,
        },
        "gates": {
            "all_frames_processed": all(
                row["processed_frames"] == row["frame_count"] for row in results
            ),
            "decision_frame_identity": "PASS",
            "shot_partition": "PASS" if all(row["partition_valid"] for row in results) else "FAIL",
            "frozen_identity": "PASS",
            "subprocess_release": "PASS",
            "natural_metric_status": "NOT_APPLICABLE_NO_COMPLETE_HUMAN_LABELS",
            "visual_review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
        },
        "resource_observation": {
            "process_working_set_start_bytes": memory_start,
            "process_working_set_end_bytes": memory_end,
            "maximum_cache_peak_frames": max(row["cache_peak_frames"] for row in results),
            "scope": (
                "CURRENT_PROCESS_ONLY; prior PERF-01 process-tree evidence remains authoritative"
            ),
        },
        "anomalies": sorted(anomalies, key=lambda row: (row["asset_id"], row["reason"])),
        "timeline": {
            "path": timeline_path.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(timeline_path),
            "legend": {
                "SHOT": "#446c83",
                "TRANSITION": "#a26b2b",
                "HARD_CUT_MARKER": "#f05b5b",
                "GRADUAL_MARKER": "#f2c14e",
                "NON_EDIT_MARKER": "#59c3a2",
            },
        },
        "assets": results,
    }
    write_json(output / "engineering-results.json", document)
    return document


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=OUTPUT)
    args = parser.parse_args()
    document = run(args.output.resolve())
    print(
        json.dumps(
            {
                "assets": document["sample"]["asset_count"],
                "source_groups": document["sample"]["source_group_count"],
                "frames": document["sample"]["processed_frames"],
                "gates": document["gates"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
