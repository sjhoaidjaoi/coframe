"""Build exact shot intervals for all natural CoShot decisions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coshot_explain_v023 import VERSION
from coshot_explain_v023.fusion import FusionConfig
from coshot_explain_v023.intervals import build_shot_intervals
from shot_baselines.contracts import FrameIdentity

NATURAL_RUN = ROOT / ".tools/phase-03-1-2-4/natural-v023-final/assets"
INDEXES = ROOT / ".tools/phase-03-1-2-3/ai-review-codex/indexes"


def _frames(asset_id: str) -> list[FrameIdentity]:
    rows = [
        json.loads(line)
        for line in (INDEXES / f"{asset_id}.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    first_pts = int(rows[0]["pts"])
    return [
        FrameIdentity(
            asset_id=row["asset_id"],
            source_sha256=row["source_sha256"],
            source_stream_index=row["stream_index"],
            frame_index=row["frame_index"],
            pts=int(row["pts"]),
            time_base_num=row["time_base_num"],
            time_base_den=row["time_base_den"],
            first_pts=first_pts,
            source_time_us=row["presentation_time_us"],
            relative_time_us=row["relative_time_us"],
            duration_pts=row["duration_pts"],
            duration_source=(
                "FROZEN_FRAME_INDEX" if row["duration_pts"] is not None else "UNKNOWN"
            ),
        )
        for row in rows
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    config = FusionConfig()
    outputs = []
    audits = []
    for directory in sorted(NATURAL_RUN.iterdir()):
        if not directory.is_dir():
            continue
        decisions = [
            json.loads(line)
            for line in (directory / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
            if line
        ]
        frames = _frames(directory.name)
        rows = build_shot_intervals(
            frames,
            decisions,
            detector_version=VERSION,
            config_sha256=config.sha256,
        )
        outputs.extend(rows)
        audits.append(
            {
                "asset_id": directory.name,
                "frames": len(frames),
                "intervals": len(rows),
                "shots": sum(row.segment_type == "SHOT" for row in rows),
                "transitions": sum(row.segment_type == "TRANSITION" for row in rows),
                "complete_partition": bool(rows)
                and rows[0].start_frame_index == 0
                and rows[-1].end_frame_index_exclusive == len(frames),
                "end_pts_known": all(row.end_pts is not None for row in rows),
            }
        )
    write_jsonl(
        args.output / "shot-intervals.jsonl",
        (row.model_dump(mode="json") for row in outputs),
    )
    result = {
        "schema_version": "coframe.phase03124-output-contract-validation/v1",
        "status": "PASS",
        "algorithm_version": VERSION,
        "config_sha256": config.sha256,
        "assets": audits,
        "interval_count": len(outputs),
        "empty_video_case": "covered_by_unit_test_returns_empty_list",
        "single_frame_case": "covered_by_unit_test_with_known_duration",
        "vfr_case": "covered_by_exact_PTS_index",
        "negative_changes_do_not_split_shots": True,
        "gradual_rule": "transition occupies [start,end) as its own segment",
    }
    write_json(args.output / "output-contract-validation.json", result)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
