"""Encoded hard-case controls introduced only for Phase 03.1.2.3."""

from __future__ import annotations

import argparse
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

import cv2
import numpy as np

from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    Split,
    index_media,
    write_split_catalogs,
)
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot_explain.signals import Image

VERSION = "coframe.coshot-phase03123-controls/v1"
WIDTH, HEIGHT, LENGTH, ANCHOR = 160, 120, 96, 40


@dataclass(frozen=True, slots=True)
class HardRecipe:
    case: str
    split: Split = "train"

    @property
    def asset_id(self) -> str:
        return f"syn03123-{self.split}-{self.case}"

    @property
    def seed(self) -> int:
        return 312_300 + (2_000 if self.split == "validation" else 0) + sum(map(ord, self.case))

    def scenes(self) -> tuple[Image, Image]:
        rng = np.random.default_rng(self.seed)
        scenes = []
        for _ in range(2):
            coarse = rng.integers(24, 180, (18, 24, 3), dtype=np.uint8)
            frame = cv2.resize(coarse, (WIDTH, HEIGHT), interpolation=cv2.INTER_NEAREST)
            for index in range(18):
                point = tuple(int(value) for value in rng.integers([8, 8], [152, 112]))
                color = tuple(int(value) for value in rng.integers(18, 210, 3))
                cv2.circle(frame, point, 3 + index % 8, color, -1)
            scenes.append(cast(Image, frame))
        return scenes[0], scenes[1]


def _warp(frame: Image, dx: float = 0.0, dy: float = 0.0, angle: float = 0.0) -> Image:
    matrix = cv2.getRotationMatrix2D((WIDTH / 2, HEIGHT / 2), angle, 1.0)
    matrix[0, 2] += dx
    matrix[1, 2] += dy
    return cast(
        Image,
        cv2.warpAffine(frame, matrix, (WIDTH, HEIGHT), borderMode=cv2.BORDER_REFLECT),
    )


def _mix(first: Image, second: Image, alpha: float) -> Image:
    return cast(Image, np.rint((1 - alpha) * first + alpha * second).astype(np.uint8))


def _render(case: str, first: Image, second: Image, index: int) -> Image:
    black = np.zeros_like(first)
    if case == "fade-short":
        return _mix(first, black, 0 if index < ANCHOR else min(1.0, (index - ANCHOR + 1) / 6))
    if case == "fade-motion":
        frame = _warp(first, dx=3 * np.sin(index / 4), dy=2 * np.cos(index / 5))
        cv2.circle(frame, (10 + index * 3, 55 + int(18 * np.sin(index / 5))), 9, (240, 80, 30), -1)
        alpha = 0 if index < ANCHOR else min(1.0, (index - ANCHOR + 1) / 9)
        return _mix(frame, black, alpha)
    if case == "fade-to-cut":
        if index < ANCHOR:
            return first
        if index < ANCHOR + 8:
            return _mix(first, black, (index - ANCHOR + 1) / 8)
        if index < ANCHOR + 10:
            return black
        return second
    if case == "cut-to-fade":
        if index < ANCHOR:
            return first
        if index < ANCHOR + 15:
            return second
        return _mix(second, black, min(1.0, (index - ANCHOR - 14) / 8))
    if case == "black-transition":
        if index < ANCHOR:
            return first
        if index < ANCHOR + 7:
            return _mix(first, black, (index - ANCHOR + 1) / 7)
        if index < ANCHOR + 13:
            return black
        return _mix(black, second, min(1.0, (index - ANCHOR - 12) / 7))
    if case == "tail-incomplete":
        alpha = 0 if index < LENGTH - 6 else min(0.38, (index - (LENGTH - 6) + 1) / 12)
        return _mix(first, black, alpha)
    if case == "occlusion-cut":
        if index < ANCHOR:
            return first
        if index < ANCHOR + 12:
            frame = first.copy()
            width = 32 + (index - ANCHOR) * 8
            frame[12:-12, 12 : min(WIDTH - 12, 12 + width)] = (8, 12, 16)
            return frame
        return second
    if case == "pan-flash":
        frame = _warp(first, dx=3 * (index - LENGTH / 2), dy=5 * np.sin(index / 6), angle=1.5)
        if ANCHOR <= index <= ANCHOR + 1:
            frame = np.clip(frame.astype(np.int16) + 72, 0, 255).astype(np.uint8)
        return frame
    if case == "texture-loss":
        if index < ANCHOR:
            return first
        sigma = min(12.0, 1 + (index - ANCHOR) * 0.7)
        return cast(Image, cv2.GaussianBlur(first, (0, 0), sigma))
    if case == "handheld":
        return _warp(
            first,
            dx=5 * np.sin(index / 4.5),
            dy=4 * np.cos(index / 5.2),
            angle=2.2 * np.sin(index / 8),
        )
    if case == "multi-object":
        frame = first.copy()
        cv2.circle(
            frame,
            (20 + index * 2, 30 + int(18 * np.sin(index / 4))),
            10,
            (40, 220, 70),
            -1,
        )
        cv2.rectangle(
            frame,
            (120 - index, 80),
            (148 - index, 112),
            (30, 80, 230),
            -1,
        )
        return frame
    if case == "near-duplicate":
        return np.clip(_warp(first, dx=index % 2), 0, 255).astype(np.uint8)
    if case == "registered-cut":
        scene = first if index < ANCHOR else second
        return _warp(scene, dx=0.08 * index, dy=5 * np.sin(index / 11), angle=0.7)
    if case == "small-fov":
        scale = 1.55 + 0.05 * np.sin(index / 6)
        center = (WIDTH / 2 + 6 * np.sin(index / 5), HEIGHT / 2 + 4 * np.cos(index / 7))
        matrix = cv2.getRotationMatrix2D(center, 3 * np.sin(index / 8), scale)
        return cast(
            Image,
            cv2.warpAffine(first, matrix, (WIDTH, HEIGHT), borderMode=cv2.BORDER_REFLECT),
        )
    raise ValueError(f"Unknown hard control: {case}")


def _refs(case: str) -> list[dict[str, int | str | None]]:
    references: dict[str, list[dict[str, int | str | None]]] = {
        "fade-short": [{"kind": "FADE_OUT", "start_frame": ANCHOR, "end_frame": ANCHOR + 5}],
        "fade-motion": [{"kind": "FADE_OUT", "start_frame": ANCHOR, "end_frame": ANCHOR + 8}],
        "fade-to-cut": [
            {"kind": "FADE_OUT", "start_frame": ANCHOR, "end_frame": ANCHOR + 7},
            {"kind": "HARD_CUT", "start_frame": ANCHOR + 10, "end_frame": None},
        ],
        "cut-to-fade": [
            {"kind": "HARD_CUT", "start_frame": ANCHOR, "end_frame": None},
            {"kind": "FADE_OUT", "start_frame": ANCHOR + 15, "end_frame": ANCHOR + 22},
        ],
        "black-transition": [
            {"kind": "FADE_OUT", "start_frame": ANCHOR, "end_frame": ANCHOR + 6},
            {"kind": "FADE_IN", "start_frame": ANCHOR + 13, "end_frame": ANCHOR + 19},
        ],
        "tail-incomplete": [],
        "occlusion-cut": [{"kind": "HARD_CUT", "start_frame": ANCHOR + 12, "end_frame": None}],
        "pan-flash": [{"kind": "FLASH", "start_frame": ANCHOR, "end_frame": ANCHOR + 2}],
        "texture-loss": [],
        "handheld": [],
        "multi-object": [],
        "near-duplicate": [],
        "registered-cut": [{"kind": "HARD_CUT", "start_frame": ANCHOR, "end_frame": None}],
        "small-fov": [],
    }
    return references[case]


def generate(root: Path, recipe: HardRecipe, tools: MediaToolchain) -> IndexedAsset:
    root.mkdir(parents=True, exist_ok=True)
    target = root / f"{recipe.asset_id}.mp4"
    if target.exists():
        raise FileExistsError(target)
    index_path = root / "indexes" / f"{recipe.asset_id}.jsonl"
    with TemporaryDirectory(dir=root) as scratch:
        staging = Path(scratch)
        raw = staging / "input.bgr"
        first, second = recipe.scenes()
        with raw.open("xb") as stream:
            for index in range(LENGTH):
                stream.write(_render(recipe.case, first, second, index).tobytes())
        encoded = staging / target.name
        args = [
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-filter_threads",
            "1",
            "-f",
            "rawvideo",
            "-pixel_format",
            "bgr24",
            "-video_size",
            f"{WIDTH}x{HEIGHT}",
            "-framerate",
            "30",
            "-i",
            str(raw),
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-crf",
            "13",
            "-bf",
            "2",
            "-video_track_timescale",
            "15360",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
            "-movflags",
            "+faststart",
            str(encoded),
        ]
        result = tools.run(args, timeout_seconds=45)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg failed for {recipe.asset_id}: {result.stderr!r}")
        summary, video, frames = index_media(
            staging, encoded, recipe.asset_id, sha256_file(encoded), tools
        )
        expected_pts = [index * 512 for index in range(LENGTH)]
        if [row.pts for row in frames] != expected_pts:
            raise ValueError("Encoded hard control lost its exact CFR frame identity")
        raw_sha256 = sha256_file(raw)
        index_path.parent.mkdir(exist_ok=True)
        shutil.copyfile(encoded, target)
        shutil.copyfile(staging / "indexes" / index_path.name, index_path)
    return IndexedAsset(
        asset_id=recipe.asset_id,
        split=recipe.split,
        source_work_id=f"{VERSION}:{recipe.seed}:{recipe.case}",
        source_dependency_group=f"{VERSION}:{recipe.split}",
        file=target.name,
        bytes=target.stat().st_size,
        index=summary,
        reference_state="EXACT_BY_CONSTRUCTION",
        recipe={
            "version": VERSION,
            "case": recipe.case,
            "seed": recipe.seed,
            "raw_sha256": raw_sha256,
            "ffmpeg_sha256": tools.ffmpeg_sha256,
            "expected_pts": expected_pts,
            "refs": _refs(recipe.case),
        },
        expected_cut_indices=(ANCHOR,) if recipe.case in {"cut-to-fade", "registered-cut"} else (),
        video_stream=video,
    )


def build(root: Path, tools: MediaToolchain, split: Split, cases: list[str]) -> None:
    rows = [generate(root, HardRecipe(case, split), tools) for case in cases]
    write_split_catalogs(root, rows)
    print(f"{split}: {len(rows)} hard controls")


CASES = (
    "fade-short",
    "fade-motion",
    "fade-to-cut",
    "cut-to-fade",
    "black-transition",
    "tail-incomplete",
    "occlusion-cut",
    "pan-flash",
    "texture-loss",
    "handheld",
    "multi-object",
    "near-duplicate",
    "registered-cut",
    "small-fov",
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("split", choices=("train", "validation"))
    parser.add_argument("--case", action="append", choices=CASES)
    args = parser.parse_args()
    build(
        args.root,
        MediaToolchain.load(ROOT),
        args.split,
        args.case or list(CASES),
    )
