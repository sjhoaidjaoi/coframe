"""Render consecutive exact frames around selected provisional cut candidates."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "datasets/shot_detection/supplemental_validation"
SELECTED = BASE / "refined_boundary_candidates.json"
ACQUISITION = BASE / "acquisition-report.json"
OUTPUT = BASE / "exact_boundary_reviews"
FFMPEG = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
RADIUS = 3
GROUP_SIZE = 4


def _index(asset_id: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (BASE / "frame_indexes" / f"{asset_id}.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def _tile(candidate: dict[str, Any], source: Path, rows: list[dict[str, Any]]) -> np.ndarray:
    center = int(candidate["frame_index"])
    begin, end = max(0, center - RADIUS), min(len(rows) - 1, center + RADIUS)
    with tempfile.TemporaryDirectory(prefix="exact-", dir=BASE) as directory:
        stage = Path(directory)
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
                f"select='between(n,{begin},{end})',scale=220:-2",
                "-fps_mode",
                "passthrough",
                "-q:v",
                "2",
                str(stage / "%03d.jpg"),
            ],
            check=True,
            capture_output=True,
            timeout=300,
        )
        images = [cv2.imread(str(path)) for path in sorted(stage.glob("*.jpg"))]
    expected = end - begin + 1
    if len(images) != expected or any(image is None for image in images):
        raise ValueError(f"{candidate['candidate_id']} expected {expected} exact frames")
    annotated = []
    for _ordinal, (index, image) in enumerate(zip(range(begin, end + 1), images, strict=True)):
        frame = image.copy()
        color = (0, 255, 0) if index == center else (0, 255, 255)
        cv2.rectangle(frame, (0, 0), (frame.shape[1], 28), (0, 0, 0), -1)
        cv2.putText(
            frame,
            f"{index}  {rows[index]['presentation_time_us'] / 1e6:.3f}s",
            (5, 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.53,
            color,
            1,
            cv2.LINE_AA,
        )
        annotated.append(frame)
    width = max(frame.shape[1] for frame in annotated)
    height = max(frame.shape[0] for frame in annotated)
    row = np.full((height + 28, 7 * width, 3), 25, np.uint8)
    for offset, frame in enumerate(annotated):
        row[28 : 28 + frame.shape[0], offset * width : offset * width + frame.shape[1]] = frame
    cv2.putText(
        row,
        candidate["candidate_id"],
        (8, height + 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    return row


def main() -> int:
    candidates = json.loads(SELECTED.read_text(encoding="utf-8"))["candidates"]
    acquisition = json.loads(ACQUISITION.read_text(encoding="utf-8"))
    paths = {row["asset_id"]: ROOT / row["relative_path"] for row in acquisition["records"]}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for group_number, start in enumerate(range(0, len(candidates), GROUP_SIZE), start=1):
        rows = [
            _tile(candidate, paths[candidate["asset_id"]], _index(candidate["asset_id"]))
            for candidate in candidates[start : start + GROUP_SIZE]
        ]
        height = sum(row.shape[0] for row in rows)
        width = max(row.shape[1] for row in rows)
        sheet = np.full((height, width, 3), 18, np.uint8)
        y = 0
        for row in rows:
            sheet[y : y + row.shape[0], : row.shape[1]] = row
            y += row.shape[0]
        destination = OUTPUT / f"exact-{group_number:02d}.jpg"
        if not cv2.imwrite(str(destination), sheet):
            raise OSError(f"Could not write {destination}")
        print(destination.relative_to(ROOT), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
