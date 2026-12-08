"""Render exact-frame review sheets around visually selected candidate times."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "datasets/shot_detection/supplemental_validation"
CANDIDATES = BASE / "review_candidates.json"
OUTPUT = BASE / "candidate_reviews"
FFMPEG = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"


def _read_index(asset_id: str) -> list[dict[str, Any]]:
    path = BASE / "frame_indexes" / f"{asset_id}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    if not rows:
        raise ValueError(f"Empty frame index for {asset_id}")
    return rows


def _range(rows: list[dict[str, Any]], second: float) -> tuple[int, int]:
    begin_us = round((second - 0.75) * 1_000_000)
    end_us = round((second + 0.75) * 1_000_000)
    indices = [
        row["frame_index"] for row in rows if begin_us <= row["presentation_time_us"] <= end_us
    ]
    if not indices:
        raise ValueError(f"No frames around {second}")
    return min(indices), max(indices)


def _render(candidate: dict[str, Any]) -> None:
    asset_id = candidate["asset_id"]
    rows = _read_index(asset_id)
    begin, end = _range(rows, float(candidate["second"]))
    path = BASE / "raw"
    source = next(path.glob(f"{asset_id.removeprefix('pub-')}.*"), None)
    if source is None:
        source = next(
            path.glob(
                {
                    "pub-commons-tirana-traffic": "commons-tirana-traffic-lights.webm",
                    "pub-usarmy-apsan-campus": "usarmy-global-apsan-campus.webm",
                    "pub-usnavy-umgc-commencement": "usnavy-umgc-commencement.webm",
                    "pub-commons-bangkok-night-market": "commons-bangkok-night-market.webm",
                }.get(asset_id, "")
            )
        )
    destination = OUTPUT / f"{candidate['label']}.jpg"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="candidate-", dir=BASE) as temporary:
        frame_dir = Path(temporary)
        subprocess.run(  # noqa: S603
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
                f"select='between(n,{begin},{end})*not(mod(n-{begin},2))',scale=240:-2",
                "-fps_mode",
                "passthrough",
                "-q:v",
                "2",
                str(frame_dir / "%04d.jpg"),
            ],
            check=True,
            capture_output=True,
            timeout=300,
        )
        frames = sorted(frame_dir.glob("*.jpg"))
        if len(frames) != math.floor((end - begin) / 2) + 1:
            raise ValueError(
                f"{candidate['label']} decoded {len(frames)} frames for {begin}..{end}"
            )
        tiles = []
        for offset, frame_path in enumerate(frames):
            frame = cv2.imread(str(frame_path))
            if frame is None:
                raise ValueError(f"Unreadable extracted frame {frame_path}")
            source_index = begin + offset * 2
            row = rows[source_index]
            cv2.rectangle(frame, (0, 0), (frame.shape[1], 30), (0, 0, 0), -1)
            cv2.putText(
                frame,
                f"{source_index}  {row['presentation_time_us'] / 1e6:.3f}s",
                (7, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.62,
                (0, 255, 255),
                1,
                cv2.LINE_AA,
            )
            tiles.append(frame)
        columns = 6
        tile_width = max(tile.shape[1] for tile in tiles)
        tile_height = max(tile.shape[0] for tile in tiles)
        rows_count = math.ceil(len(tiles) / columns)
        sheet = np.full((rows_count * tile_height, columns * tile_width, 3), 32, np.uint8)
        for index, tile in enumerate(tiles):
            y, x = divmod(index, columns)
            sheet[
                y * tile_height : y * tile_height + tile.shape[0],
                x * tile_width : x * tile_width + tile.shape[1],
            ] = tile
        cv2.putText(
            sheet,
            f"{candidate['label']}  source {begin}..{end}",
            (8, sheet.shape[0] - 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        if not cv2.imwrite(str(destination), sheet):
            raise OSError(f"Could not write {destination}")


def main() -> int:
    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))["candidates"]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for position, candidate in enumerate(candidates, start=1):
        _render(candidate)
        print(f"{position}/{len(candidates)} {candidate['label']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
