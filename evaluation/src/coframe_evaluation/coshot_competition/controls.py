"""Generate independently seeded, exactly indexed visual interventions."""

from __future__ import annotations

import argparse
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
from coshot_explain.signals import Image, Label

VERSION = "coframe.coshot-competition-controls/v1"
WIDTH, HEIGHT = 128, 96
LENGTH, ANCHOR = 72, 30
FLASHES: dict[str, tuple[Label, int | None]] = {
    "single": ("FLASH", 31),
    "double": ("FLASH", 32),
    "flicker": ("FLASH", 35),
    "local": ("FLASH", 32),
    "exposure": ("EXPOSURE_CHANGE", 42),
    "cut-with-light": ("HARD_CUT", None),
}
OCCLUSIONS: dict[str, tuple[Label, int | None]] = {
    "occlusion-wide": ("OCCLUSION", 42),
    "occlusion-narrow": ("OCCLUSION", 42),
    "blocked-no-return": ("UNCERTAIN", None),
    "occlusion-cut": ("HARD_CUT", None),
    "tiny-foreground": ("UNCERTAIN", None),
}
MOTIONS: dict[str, tuple[Label, int | None]] = {
    "fast-pan": ("CAMERA_MOTION", None),
    "rotate": ("CAMERA_MOTION", None),
    "zoom": ("CAMERA_MOTION", None),
    "projective": ("CAMERA_MOTION", None),
    "motion-cut": ("HARD_CUT", None),
}
HOLDOUT_ONLY: dict[str, tuple[Label, int | None]] = {"similar-patch-cut": ("HARD_CUT", None)}
TRANSITIONS: dict[str, tuple[Label, int | None]] = {
    "fade-in": ("FADE_IN", 42),
    "fade-out": ("FADE_OUT", 42),
    "dissolve": ("DISSOLVE", 42),
    "vfr-dissolve": ("DISSOLVE", 42),
    "wipe-horizontal": ("WIPE", 42),
    "wipe-vertical": ("WIPE", 42),
    "tail-fade": ("FADE_OUT", 71),
    "tail-open": ("UNCERTAIN", None),
}


@dataclass(frozen=True, slots=True)
class Recipe:
    split: Split
    case: str
    cohort: str = ""

    @property
    def asset_id(self) -> str:
        prefix = f"{self.cohort}-" if self.cohort else ""
        return f"syn03122-{self.split}-{prefix}{self.case}"

    @property
    def seed(self) -> int:
        return (
            (32219 if self.split == "train" else 32897)
            + sum(ord(x) for x in self.case)
            + (25579 if self.cohort else 0)
        )

    @property
    def anchor(self) -> int:
        return 60 if self.case.startswith("tail-") else ANCHOR

    def scenes(self) -> tuple[Image, Image]:
        rng = np.random.default_rng(self.seed)
        answer: list[Image] = []
        for _ in range(2):
            coarse = rng.integers(28, 166, (24, 32, 3), dtype=np.uint8)
            panel = cast(
                Image, cv2.resize(coarse, (WIDTH, HEIGHT), interpolation=cv2.INTER_NEAREST)
            )
            for i in range(21):
                x, y = (int(value) for value in rng.integers([5, 5], [123, 91]))
                color = tuple(int(value) for value in rng.integers(23, 165, 3))
                cv2.circle(panel, (x, y), 2 + i % 7, color, -1)
            answer.append(panel)
        return answer[0], answer[1]


def _light(frame: Image, shift: int) -> Image:
    return np.clip(frame.astype(np.int16) + shift, 0, 255).astype(np.uint8)


def _flash(case: str, first: Image, second: Image, i: int) -> Image:
    if case == "cut-with-light":
        return _light(second, 58) if i >= ANCHOR else first
    if case == "exposure":
        return _light(first, 4 * min(12, max(0, i - ANCHOR + 1)))
    if case == "local" and ANCHOR <= i < 32:
        frame = first.copy()
        frame[24:60, 32:80] = _light(frame[24:60, 32:80], 66)
        return frame
    pulses = {"single": (30,), "double": (30, 31), "flicker": (30, 31, 33, 34)}
    return _light(first, 62) if i in pulses.get(case, ()) else first


def _occlusion(case: str, first: Image, second: Image, i: int) -> Image:
    if i < ANCHOR:
        return first
    if case == "blocked-no-return":
        return np.full_like(first, 16)
    if case == "occlusion-cut":
        return second
    if i >= 42:
        return first
    canvas = first.copy()
    step = i - ANCHOR
    if case == "tiny-foreground":
        canvas[32:40, 24 + step : 32 + step] = (14, 19, 22)
        return canvas
    widths = (28, 34, 42, 53, 58, 65, 70, 60, 50, 41, 29, 19)
    left = min(WIDTH - widths[step], 6 + step * (7 if case == "occlusion-narrow" else 4))
    padding = 18 if case == "occlusion-narrow" else 5
    canvas[padding:-padding, left : left + widths[step]] = (12, 14, 16)
    return canvas


def _motion(case: str, first: Image, second: Image, i: int) -> Image:
    if i < ANCHOR:
        return first
    if case == "motion-cut":
        return second
    if case == "similar-patch-cut":
        shifted = np.roll(first, 5, axis=1)
        shifted[24:60, 40:72] = (18, 165, 172)
        return shifted
    if case == "projective":
        from_corners = np.array([[0, 0], [127, 0], [127, 95], [0, 95]], dtype=np.float32)
        to_corners = np.array([[9, 2], [121, 8], [133, 92], [-4, 96]], dtype=np.float32)
        transform = cv2.getPerspectiveTransform(from_corners, to_corners)
        return cast(
            Image,
            cv2.warpPerspective(first, transform, (WIDTH, HEIGHT), borderMode=cv2.BORDER_REFLECT),
        )
    angle = 9 if case == "rotate" else 0
    zoom = 1.12 if case == "zoom" else 1.0
    matrix = cv2.getRotationMatrix2D((WIDTH / 2, HEIGHT / 2), angle, zoom)
    if case == "fast-pan":
        matrix[0, 2] = 17
        matrix[1, 2] = 5
    return cast(
        Image, cv2.warpAffine(first, matrix, (WIDTH, HEIGHT), borderMode=cv2.BORDER_REFLECT)
    )


def _transition(case: str, first: Image, second: Image, i: int) -> Image:
    black = np.zeros_like(first)
    _, endpoint = TRANSITIONS[case]
    anchor = 60 if case.startswith("tail-") else ANCHOR
    if case == "fade-in":
        first, second = black, first
    elif case in ("fade-out", "tail-fade", "tail-open"):
        second = black
    if i < anchor:
        return first
    if endpoint is not None and i >= endpoint:
        return second
    alpha = (i - anchor + 1) / ((endpoint - anchor + 1) if endpoint else 20)
    if case.startswith("wipe"):
        image = first.copy()
        if case == "wipe-horizontal":
            edge = int(alpha * WIDTH)
            image[:, :edge] = second[:, :edge]
        else:
            edge = int(alpha * HEIGHT)
            image[:edge, :] = second[:edge, :]
        return image
    return np.rint((1 - alpha) * first + alpha * second).astype(np.uint8)


def generate(root: Path, recipe: Recipe, tools: MediaToolchain) -> IndexedAsset:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{recipe.asset_id}.mp4"
    if path.exists():
        raise FileExistsError(f"Control already exists: {recipe.asset_id}")
    groups = (
        (FLASHES, _flash),
        (OCCLUSIONS, _occlusion),
        (MOTIONS | HOLDOUT_ONLY, _motion),
        (TRANSITIONS, _transition),
    )
    cases, render = next((cases, render) for cases, render in groups if recipe.case in cases)
    label, end = cases[recipe.case]
    index_path = root / "indexes" / f"{recipe.asset_id}.jsonl"
    with TemporaryDirectory(dir=root) as scratch:
        staging = Path(scratch)
        raw = staging / "input.bgr"
        first, second = recipe.scenes()
        with raw.open("xb") as stream:
            for i in range(LENGTH):
                stream.write(render(recipe.case, first, second, i).tobytes())
        encoded = staging / path.name
        vfr = recipe.case == "vfr-dissolve"
        filters = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
        if vfr:
            filters = "settb=1/15360,setpts=N*512+min(N\\,10)*512," + filters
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
            filters,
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
        if vfr:
            args[-1:-1] = ["-fps_mode", "passthrough", "-enc_time_base", "1:15360", "-bf", "0"]
        result = tools.run(args, timeout_seconds=45)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg failed for {recipe.asset_id}: {result.stderr!r}")
        summary, video, frames = index_media(
            staging, encoded, recipe.asset_id, sha256_file(encoded), tools
        )
        pts = [(i + (min(i, 10) if vfr else 0)) * 512 for i in range(LENGTH)]
        if (
            [row.pts for row in frames] != pts
            or video["time_base"] != "1/15360"
            or int(video["duration_ts"]) != pts[-1] + 512
        ):
            raise ValueError("Encoded PTS or duration differs from intervention recipe")
        refs = (
            []
            if recipe.case == "tiny-foreground"
            else [{"kind": label, "start_frame": recipe.anchor, "end_frame": end}]
        )
        metadata = {
            "version": VERSION,
            "case": recipe.case,
            "seed": recipe.seed,
            "raw_sha256": sha256_file(raw),
            "ffmpeg_sha256": tools.ffmpeg_sha256,
            "ffmpeg_args": [
                "<bgr>" if a == str(raw) else "<mp4>" if a == str(encoded) else a for a in args
            ],
            "expected_pts": pts,
            "refs": refs,
        }
        index_path.parent.mkdir(exist_ok=True)
        path.hardlink_to(encoded)
        index_path.hardlink_to(staging / "indexes" / index_path.name)
    return IndexedAsset(
        asset_id=recipe.asset_id,
        split=recipe.split,
        source_work_id=f"{VERSION}:{recipe.seed}:{recipe.case}",
        source_dependency_group=f"{VERSION}:{recipe.split}"
        + (f":{recipe.cohort}" if recipe.cohort else ""),
        file=path.name,
        bytes=path.stat().st_size,
        index=summary,
        reference_state="EXACT_BY_CONSTRUCTION",
        recipe=metadata,
        expected_cut_indices=(ANCHOR,) if label == "HARD_CUT" else (),
        video_stream=video,
    )


def build(
    root: Path, tools: MediaToolchain, split: Split, cases: list[str], cohort: str = ""
) -> None:
    rows = [generate(root, Recipe(split, case, cohort), tools) for case in cases]
    # Each build has an independent root and only emits the requested split.
    write_split_catalogs(root, rows)
    print(f"{split}: {len(rows)} exact controls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("split", choices=("train", "validation"))
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument(
        "--batch", choices=("flash", "occlusion", "motion", "transition", "all"), default="all"
    )
    options = parser.parse_args()
    cases = {
        "flash": FLASHES,
        "occlusion": OCCLUSIONS,
        "motion": MOTIONS,
        "transition": TRANSITIONS,
        "all": FLASHES | OCCLUSIONS | MOTIONS | TRANSITIONS,
    }[options.batch]
    if options.holdout and (options.split != "validation" or options.batch != "all"):
        parser.error("The additional holdout has a fixed validation-only cohort")
    if options.holdout:
        cases = cases | HOLDOUT_ONLY
    build(
        options.root,
        MediaToolchain.load(ROOT),
        options.split,
        list(cases),
        "holdout" if options.holdout else "",
    )
