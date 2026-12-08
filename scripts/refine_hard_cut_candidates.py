"""Locate the abrupt adjacent-frame transition around each visually selected candidate."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "datasets/shot_detection/supplemental_validation"
SELECTED = BASE / "selected_boundary_candidates.json"
ACQUISITION = BASE / "acquisition-report.json"
OUTPUT = BASE / "refined_boundary_candidates.json"
FFMPEG = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
WIDTH = 128
HEIGHT = 72


def _rows(asset_id: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (BASE / "frame_indexes" / f"{asset_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def _adjacent_differences(
    source: Path, begin: int, end: int, frame_count: int
) -> list[tuple[int, int, float]]:
    result = subprocess.run(  # noqa: S603
        [
            str(FFMPEG),
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-vf",
            f"select='between(n,{begin},{end})',scale={WIDTH}:{HEIGHT}",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "bgr24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
        timeout=300,
    )
    item_size = WIDTH * HEIGHT * 3
    if len(result.stdout) != item_size * frame_count:
        raise ValueError(
            f"Expected {frame_count} frames of {item_size} bytes, got {len(result.stdout)}"
        )
    frames = np.frombuffer(result.stdout, dtype=np.uint8).reshape(frame_count, HEIGHT, WIDTH, 3)
    differences = []
    for offset in range(1, frame_count):
        score = float(
            np.mean(
                cv2.absdiff(frames[offset - 1], frames[offset]),
                dtype=np.float64,
            )
        )
        differences.append((begin + offset, begin + offset - 1, score))
    return differences


def main() -> int:
    selected = json.loads(SELECTED.read_text(encoding="utf-8"))
    acquisition = json.loads(ACQUISITION.read_text(encoding="utf-8"))
    paths = {row["asset_id"]: ROOT / row["relative_path"] for row in acquisition["records"]}
    results = []
    for candidate in selected["candidates"]:
        asset_id = candidate["asset_id"]
        rows = _rows(asset_id)
        estimate = int(candidate["frame_index"])
        begin = max(1, estimate - 24)
        end = min(len(rows) - 1, estimate + 24)
        differences = _adjacent_differences(paths[asset_id], begin, end, end - begin + 1)
        ranked = sorted(differences, key=lambda item: (-item[2], item[0]))
        current, previous, score = ranked[0]
        results.append(
            {
                "candidate_id": candidate["candidate_id"],
                "asset_id": asset_id,
                "estimated_frame_index": estimate,
                "previous_frame_index": previous,
                "frame_index": current,
                "localization_score": score,
                "search_begin": begin,
                "search_end": end,
                "top_local_maxima": [
                    {"previous": old, "frame": new, "score": value}
                    for new, old, value in ranked[:3]
                ],
            }
        )
    payload = {
        "schema_version": "coframe.phase03115-refined-boundary-candidates/v1",
        "method": (
            "AI visual coarse review followed by adjacent-frame mean absolute BGR "
            "difference only to locate the exact transition frame; not a B1-B4 run."
        ),
        "candidates": results,
    }
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    for row in results:
        print(
            f"{row['candidate_id']}: {row['previous_frame_index']} -> "
            f"{row['frame_index']} ({row['localization_score']:.2f})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
