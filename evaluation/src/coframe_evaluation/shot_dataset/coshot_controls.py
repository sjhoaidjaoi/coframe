"""Build exact, independently generated CoShot train and validation controls."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
from numpy.typing import NDArray

from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    Split,
    index_media,
    write_split_catalogs,
)
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

VERSION = "coframe.coshot-controls/v1"
WIDTH, HEIGHT = 128, 96
FRAMES, STEP, TICKS = 90, 512, 15360
CASES: dict[str, tuple[int, ...]] = {
    "normal-cut": (36,),
    "low-contrast": (36,),
    "similar-cut": (36,),
    "flash": (),
    "continuous-exposure": (),
    "occlusion": (),
    "fast-motion": (),
    "short-shot": (36, 39),
    "aba": (36, 42),
    "vfr": (36,),
    "offset-pts": (36,),
    "b-frames": (36,),
    "edges": (2, 88),
    "dissolve": (),
}
Frame = NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Recipe:
    split: Split
    case: str

    @property
    def asset_id(self) -> str:
        return f"syn03121-{self.split}-{self.case}"

    @property
    def expected_pts(self) -> list[int]:
        return [
            i * STEP
            + (30720 if self.case == "offset-pts" else 0)
            + (min(i, 12) * STEP if self.case == "vfr" else 0)
            for i in range(FRAMES)
        ]

    def frames(self) -> tuple[Frame, Frame, Frame]:
        y, x = np.indices((HEIGHT, WIDTH), dtype=np.int32)
        # Each split uses a separately authored scene family and no input file.
        if self.split == "train":
            motif = ((x // 7 + y // 9) % 4) * 32 + 45
            other = (((x + y) // 11) % 5) * 28 + 54
        else:
            motif = ((x * x // 125 + y // 6) % 5) * 26 + 53
            other = ((((y - 44) ** 2 + (x - 70) ** 2) // 170) % 4) * 38 + 45
        if self.case == "low-contrast":
            a = np.repeat((118 + motif // 12).astype(np.uint8)[:, :, None], 3, axis=2)
            b = np.repeat((118 + other // 12).astype(np.uint8)[:, :, None], 3, axis=2)
        else:
            a = np.stack((motif, motif * 3 // 4 + 25, motif // 2 + 60), axis=2).astype(np.uint8)
            if self.case == "similar-cut":
                b = np.roll(a, 4 if self.split == "train" else 5, axis=1)
                b[16:42, 38:50] = (162, 144, 129)
            else:
                b = np.stack((other // 2 + 28, other + 22, other * 2 // 3 + 42), axis=2).astype(
                    np.uint8
                )
        c = np.roll(a[:, :, ::-1], 13, axis=0)
        return a, b, c


def _pixels(recipe: Recipe, image: tuple[Frame, Frame, Frame], i: int) -> Frame:
    a, b, c = image
    if recipe.case == "flash" and i in (36, 37):
        return np.clip(a.astype(np.int16) + 150, 0, 255).astype(np.uint8)
    if recipe.case == "continuous-exposure":
        return np.clip(a.astype(np.int16) + i, 0, 255).astype(np.uint8)
    if recipe.case == "occlusion":
        answer = a.copy()
        x = (i * 5) % (WIDTH + 32) - 32
        answer[:, max(0, x) : max(0, x + 28)] = (28, 30, 38)
        return answer
    if recipe.case == "fast-motion":
        return np.roll(a, i * 7, axis=1)
    if recipe.case == "dissolve":
        alpha = min(24, max(0, i - 24))
        return ((a.astype(np.int16) * (24 - alpha) + b.astype(np.int16) * alpha) // 24).astype(
            np.uint8
        )
    cuts = CASES[recipe.case]
    if not cuts or i < cuts[0]:
        return a
    if len(cuts) == 2 and i >= cuts[1]:
        return a if recipe.case == "aba" else c
    return b


def generate_control(root: Path, recipe: Recipe, tools: MediaToolchain) -> IndexedAsset:
    root.mkdir(parents=True, exist_ok=True)
    name = f"{recipe.asset_id}.mp4"
    output = root / name
    if output.exists() or (root / "indexes" / f"{recipe.asset_id}.jsonl").exists():
        raise FileExistsError(f"Use an independent empty output root: {recipe.asset_id}")
    with TemporaryDirectory(dir=root) as temporary:
        staging = Path(temporary)
        raw = staging / "input.bgr"
        images = recipe.frames()
        with raw.open("xb") as stream:
            for i in range(FRAMES):
                stream.write(_pixels(recipe, images, i).tobytes())
        staged = staging / name
        pts = f"N*{STEP}"
        if recipe.case == "offset-pts":
            pts += "+30720"
        if recipe.case == "vfr":
            pts += f"+min(N\\,12)*{STEP}"
        b_frames = 2 if recipe.case == "b-frames" else 0
        args = [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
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
            f"settb=1/{TICKS},setpts={pts},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-bf",
            str(b_frames),
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            f"1:{TICKS}",
            "-video_track_timescale",
            str(TICKS),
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
            str(staged),
        ]
        result = tools.run(args, timeout_seconds=60)
        if result.returncode:
            raise RuntimeError(
                f"{recipe.asset_id}: FFmpeg exited {result.returncode}: {result.stderr!r}"
            )
        digest = sha256_file(staged)
        index, stream_info, frames = index_media(staging, staged, recipe.asset_id, digest, tools)
        expected_pts = recipe.expected_pts
        if (
            [frame.pts for frame in frames] != expected_pts
            or (index.time_base_num, index.time_base_den) != (1, TICKS)
            or int(stream_info["duration_ts"]) != expected_pts[-1] - expected_pts[0] + STEP
            or (recipe.case == "b-frames" and not any(row.picture_type == "B" for row in frames))
        ):
            raise ValueError(f"Encoded timeline differs from the recipe: {recipe.asset_id}")
        output.hardlink_to(staged)
        index_path = root / "indexes" / f"{recipe.asset_id}.jsonl"
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.hardlink_to(staging / "indexes" / index_path.name)
        provenance: dict[str, Any] = {
            "version": VERSION,
            "case": recipe.case,
            "scene_family": recipe.split,
            "input_bgr_sha256": sha256_file(raw),
            "ffmpeg_sha256": tools.ffmpeg_sha256,
            "ffmpeg_arguments": [
                "<source-bgr>" if part == str(raw) else "<output>" if part == str(staged) else part
                for part in args
            ],
            "expected_frame_count": FRAMES,
            "expected_pts": expected_pts,
            "expected_duration_pts": expected_pts[-1] - expected_pts[0] + STEP,
        }
    return IndexedAsset(
        asset_id=recipe.asset_id,
        split=recipe.split,
        source_work_id=f"{VERSION}:{recipe.asset_id}",
        source_dependency_group=f"{VERSION}:{recipe.split}-scene-family",
        file=name,
        bytes=output.stat().st_size,
        index=index,
        reference_state="EXACT_BY_CONSTRUCTION",
        recipe=provenance,
        expected_cut_indices=CASES[recipe.case],
        video_stream=stream_info,
    )


def build_controls(root: Path, tools: MediaToolchain) -> None:
    rows = [
        generate_control(root, Recipe(split, case), tools)
        for split in ("train", "validation")
        for case in CASES
    ]
    write_split_catalogs(root, rows)
    write_json(root / "generation.json", {"schema_version": VERSION, "assets": len(rows)})
    print(json.dumps({"controls": len(rows), "cases_per_split": len(CASES)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    build_controls(args.root, MediaToolchain.load(ROOT))
