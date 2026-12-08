"""Audit the Collier tail fade and persist exact-frame transition evidence."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from coframe_evaluation.coshot.experiment import _decode_provisional_colour, load_split
from coframe_evaluation.coshot_competition.experiment import base_config
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource, sha256_file
from coshot_explain.fusion import Decision, EvidenceFusion, FusionConfig
from coshot_explain.signals import Observation, mae, observe

DATASET = ROOT / ".tools/phase-03-1-2-1/public-final"
WORK = ROOT / ".tools/phase-03-1-2-3/collier"
ASSET_ID = "pub03121-collier-graduation"
START_FRAME = 1770


def _digest_sha1(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, lambda: hashlib.sha1(usedforsecurity=False)).hexdigest()


def _frame_row(
    observation: Observation, previous: Observation, baseline: Observation
) -> dict[str, Any]:
    pixels = observation.rgb.reshape(-1, 3)
    return {
        "frame_index": observation.frame.frame_index,
        "pts": observation.frame.pts,
        "time_base_num": observation.frame.time_base_num,
        "time_base_den": observation.frame.time_base_den,
        "presentation_time_us": observation.frame.source_time_us,
        "luminance": observation.luminance,
        "texture": observation.texture,
        "mean_bgr": [float(value) for value in pixels.mean(axis=0)],
        "mae_previous": mae(previous.grey, observation.grey),
        "mae_from_baseline": mae(baseline.grey, observation.grey),
        "black": bool(observation.texture < 0.018 and observation.luminance < 0.10),
    }


def _contact_sheet(observations: list[Observation], path: Path) -> None:
    scale = 4
    tile_w, tile_h = 128 * scale, 96 * scale + 30
    columns = 5
    rows = (len(observations) + columns - 1) // columns
    sheet = np.full((rows * tile_h, columns * tile_w, 3), 24, dtype=np.uint8)
    for position, observation in enumerate(observations):
        image = cv2.resize(
            np.clip(observation.rgb * 255, 0, 255).astype(np.uint8),
            (tile_w, tile_h - 30),
            interpolation=cv2.INTER_NEAREST,
        )
        row, column = divmod(position, columns)
        top, left = row * tile_h, column * tile_w
        sheet[top : top + tile_h - 30, left : left + tile_w] = image
        label = (
            f"#{observation.frame.frame_index} PTS {observation.frame.pts} "
            f"Y={observation.luminance:.3f}"
        )
        cv2.putText(
            sheet,
            label,
            (left + 6, top + tile_h - 9),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (230, 230, 230),
            1,
            cv2.LINE_AA,
        )
    if not cv2.imwrite(str(path), sheet):
        raise OSError(f"Could not write {path}")


def analyze(output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    row = next(row for row in load_split(DATASET, "train") if row.asset_id == ASSET_ID)
    asset = row.open(DATASET, "train")
    source = VerifiedSource.verify(asset.path, row.index.source_sha256)
    provenance = next(
        source_row
        for source_row in read_json(DATASET / "provenance.json")["sources"]
        if source_row["asset_id"] == ASSET_ID
    )
    checks = {
        "sha256_matches_catalog": sha256_file(asset.path) == row.index.source_sha256,
        "sha1_matches_publisher_receipt": _digest_sha1(asset.path) == provenance["sha1"],
        "frame_count_matches_catalog": row.index.frame_count == 1799,
        "time_base_matches_catalog": (
            row.index.time_base_num,
            row.index.time_base_den,
        )
        == (1, 30000),
        "last_pts_matches_catalog": row.index.last_pts == 1799798,
    }
    if not all(checks.values()):
        raise ValueError(f"Collier source audit failed: {checks}")

    timing = DecodeTiming()
    decisions: list[dict[str, Any]] = []
    tail: list[Observation] = []
    previous: Observation | None = None
    baseline: Observation | None = None
    started = time.perf_counter()
    with closing(_decode_provisional_colour(asset, tools, DecodeSettings(128), timing)) as frames:
        for sample in frames:
            observation = observe(sample)
            previous = observation if previous is None else previous
            if observation.frame.frame_index == START_FRAME - 1:
                baseline = observation
            if observation.frame.frame_index >= START_FRAME:
                tail.append(observation)
            previous = observation
    source.reverify()

    def collect(result: Decision) -> None:
        if result.anchor.frame_index >= START_FRAME - 10:
            decisions.append(result.model_dump(mode="json"))

    # Replay the bounded algorithm on the same verified source after the audit pass.
    replay = EvidenceFusion(base_config(), FusionConfig())
    replay_started = time.process_time()
    with closing(
        _decode_provisional_colour(asset, tools, DecodeSettings(128), DecodeTiming())
    ) as frames:
        replay.scan(frames, collect)
    source.reverify()
    cpu = time.process_time() - replay_started
    wall = time.perf_counter() - started

    if baseline is None or not tail:
        raise ValueError("Tail evidence did not cover the requested frame range")
    rows = []
    prior = baseline
    for observation in tail:
        rows.append(_frame_row(observation, prior, baseline))
        prior = observation
    with (output / "tail-frames.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    _contact_sheet(tail, output / "contact-sheet-1770-eof.png")

    first_black = next((row["frame_index"] for row in rows if row["black"]), None)
    report = {
        "schema_version": "coframe.phase03123-collier-audit/v1",
        "asset_id": ASSET_ID,
        "source": {
            "source_work_id": row.source_work_id,
            "source_page": provenance["source_page"],
            "download_url": provenance["download_url"],
            "license": provenance["license"],
            "sha256": row.index.source_sha256,
            "sha1": provenance["sha1"],
            "bytes": row.bytes,
            "video_stream": row.video_stream,
            "checks": checks,
        },
        "tail": {
            "start_frame": START_FRAME,
            "end_frame": tail[-1].frame.frame_index,
            "displayed_frames": len(tail),
            "last_pts": tail[-1].frame.pts,
            "time_base": [tail[-1].frame.time_base_num, tail[-1].frame.time_base_den],
            "first_black_frame": first_black,
            "baseline_luminance": baseline.luminance,
            "last_luminance": tail[-1].luminance,
            "minimum_luminance": min(row["luminance"] for row in rows),
            "first_frame_below_half_luminance": next(
                (row["frame_index"] for row in rows if row["luminance"] < baseline.luminance * 0.5),
                None,
            ),
            "monotone_non_black_luminance_steps": all(
                abs(rows[index + 1]["luminance"] - rows[index]["luminance"]) <= 0.025
                for index in range(len(rows) - 1)
            ),
            "frame_rows": rows,
        },
        "algorithm": {
            "version": "coframe.coshot/v0.2.1",
            "config": FusionConfig().model_dump(mode="json"),
            "decisions_near_eof": decisions,
            "python_cpu_seconds_replay": cpu,
            "wall_seconds_including_audit_and_replay": wall,
            "processed": replay.frames_processed,
            "cache_peak_frames": replay.peak_cache,
        },
        "provenance_status": "DEVELOPMENT_FAILURE_CASE",
        "independent_validation_eligible": False,
        "historical_result_modified": False,
        "contact_sheet": "contact-sheet-1770-eof.png",
        "frame_table": "tail-frames.csv",
    }
    write_json(output / "analysis.json", report, overwrite=False)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = analyze(args.output.resolve())
    print(
        json.dumps(
            {
                "asset_id": result["asset_id"],
                "displayed_frames": result["tail"]["displayed_frames"],
                "first_black_frame": result["tail"]["first_black_frame"],
                "last_luminance": result["tail"]["last_luminance"],
                "near_eof_decisions": [
                    {
                        "frame": decision["anchor"]["frame_index"],
                        "category": decision["category"],
                        "reason": decision["reason"],
                    }
                    for decision in result["algorithm"]["decisions_near_eof"]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
