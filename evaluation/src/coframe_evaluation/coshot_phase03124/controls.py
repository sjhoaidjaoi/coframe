"""Independent exact-by-construction controls for the final CoShot candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import cv2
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

VERSION = "coframe.phase03124-controls/v1"
WIDTH, HEIGHT, LENGTH, ANCHOR = 192, 128, 112, 48
Image = NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Recipe:
    case: str
    split: Split

    @property
    def asset_id(self) -> str:
        return f"syn03124-{self.split}-{self.case}"

    @property
    def seed(self) -> int:
        # Validation seeds are disjoint from the first post-tuning attempt.
        salt = 0 if self.split == "train" else 18_000
        return 424_000 + salt + sum((index + 1) * ord(char) for index, char in enumerate(self.case))


def _scene(rng: np.random.Generator, low_contrast: bool = False) -> Image:
    background = rng.integers(40, 170, (16, 24, 3), dtype=np.uint8)
    image = cv2.resize(background, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
    if low_contrast:
        image = np.clip(image.astype(np.int16) // 2 + 55, 0, 255).astype(np.uint8)
    for column in range(3):
        left = 12 + column * 58
        cv2.rectangle(
            image,
            (left, 74),
            (left + 38, 122),
            tuple(int(value) for value in rng.integers(30, 200, 3)),
            -1,
        )
        cv2.line(image, (left, 20), (left + 24, 62), (220, 220, 220), 2)
    for _ in range(10):
        center = tuple(int(value) for value in rng.integers((10, 10), (182, 118)))
        colour = tuple(int(value) for value in rng.integers(10, 240, 3))
        cv2.circle(image, center, int(rng.integers(3, 11)), colour, -1)
    return cast(Image, image)


def _warp(image: Image, dx: float = 0, dy: float = 0, angle: float = 0) -> Image:
    matrix = cv2.getRotationMatrix2D((WIDTH / 2, HEIGHT / 2), angle, 1.0)
    matrix[0, 2] += dx
    matrix[1, 2] += dy
    return cast(
        Image,
        cv2.warpAffine(image, matrix, (WIDTH, HEIGHT), borderMode=cv2.BORDER_REFLECT),
    )


def _mix(first: Image, second: Image, alpha: float) -> Image:
    return cast(
        Image,
        np.rint((1 - alpha) * first.astype(np.float32) + alpha * second).astype(np.uint8),
    )


def _moving(image: Image, index: int) -> Image:
    frame = _warp(image, dx=2.5 * np.sin(index / 7), dy=1.8 * np.cos(index / 9))
    cv2.circle(
        frame, (18 + (index * 2) % 150, 52 + int(16 * np.sin(index / 6))), 9, (25, 190, 90), -1
    )
    cv2.rectangle(frame, (150 - (index % 45), 88), (175 - (index % 45), 118), (210, 70, 40), -1)
    return frame


def _render(case: str, first: Image, second: Image, index: int) -> Image:
    black = np.zeros_like(first)
    if case == "hard-normal":
        return first if index < ANCHOR else second
    if case == "hard-low-contrast":
        return first if index < ANCHOR else _mix(first, second, 0.32)
    if case == "hard-similar":
        if index < ANCHOR:
            return first
        changed = first.copy()
        for column in range(3):
            center = (24 + column * 66, 30 + (column % 2) * 22)
            cv2.circle(changed, center, 18 + column * 3, (238 - column * 40, 65, 185), -1)
        cv2.rectangle(changed, (8, 82), (88, 126), (28, 220, 42), -1)
        cv2.rectangle(changed, (104, 74), (186, 126), (220, 35, 58), -1)
        return changed
    if case == "short-shots":
        if index < 32:
            return first
        if index < 58:
            return second
        return _warp(first, dx=3)
    if case == "fade-motion":
        frame = _moving(first, index)
        alpha = 0 if index < ANCHOR else min(1.0, (index - ANCHOR + 1) / 9)
        return _mix(frame, black, alpha)
    if case == "dissolve-motion":
        alpha = 0 if index < ANCHOR else min(1.0, (index - ANCHOR + 1) / 9)
        return _mix(_moving(first, index), _moving(second, index), alpha)
    if case == "wipe":
        if index < ANCHOR:
            return first
        boundary = min(WIDTH, (index - ANCHOR + 1) * WIDTH // 8)
        frame = first.copy()
        frame[:, :boundary] = second[:, :boundary]
        return frame
    if case == "tail-short-fade":
        alpha = 0 if index < 104 else min(1.0, (index - 103) / 6)
        return _mix(_moving(first, index), black, alpha)
    if case == "incomplete-fade":
        alpha = 0 if index < 104 else min(0.38, (index - 103) / 18)
        return _mix(first, black, alpha)
    if case == "occlusion-multi":
        frame = _warp(first, dx=2 * np.sin(index / 8))
        left = max(0, 18 + index * 2 - 112)
        right = min(WIDTH, 56 + index * 2 - 112)
        if left < right:
            frame[20:-20, left:right] = (12, 20, 28)
        cv2.rectangle(frame, (132 - index, 76), (155 - index, 112), (18, 28, 38), -1)
        return frame
    if case == "fast-pan":
        return _warp(first, dx=(index - LENGTH / 2) * 7, dy=3 * np.cos(index / 5), angle=2)
    if case == "flash-cut":
        base = first if index < 56 else second
        if 28 <= index < 30:
            return np.clip(base.astype(np.int16) + 85, 0, 255).astype(np.uint8)
        return base
    if case == "exposure":
        delta = -18 if index >= 72 else (index // 8 if index >= 40 else 0)
        return np.clip(first.astype(np.int16) + delta, 0, 255).astype(np.uint8)
    if case == "vfr-dissolve":
        alpha = 0 if index < ANCHOR else min(1.0, (index - ANCHOR + 1) / 9)
        return _mix(first, second, alpha)
    raise ValueError(f"Unknown independent control: {case}")


def _references(case: str) -> list[dict[str, Any]]:
    refs = {
        "hard-normal": [{"kind": "HARD_CUT", "start_frame": 48, "end_frame": None}],
        "hard-low-contrast": [{"kind": "HARD_CUT", "start_frame": 48, "end_frame": None}],
        "hard-similar": [{"kind": "HARD_CUT", "start_frame": 48, "end_frame": None}],
        "short-shots": [
            {"kind": "HARD_CUT", "start_frame": 32, "end_frame": None},
            {"kind": "HARD_CUT", "start_frame": 58, "end_frame": None},
        ],
        "fade-motion": [{"kind": "FADE_OUT", "start_frame": 48, "end_frame": 56}],
        "dissolve-motion": [{"kind": "DISSOLVE", "start_frame": 48, "end_frame": 56}],
        "wipe": [{"kind": "WIPE", "start_frame": 48, "end_frame": 56}],
        "tail-short-fade": [{"kind": "FADE_OUT", "start_frame": 104, "end_frame": 109}],
        "incomplete-fade": [],
        "occlusion-multi": [],
        "fast-pan": [],
        "flash-cut": [
            {"kind": "FLASH", "start_frame": 28, "end_frame": 30},
            {"kind": "HARD_CUT", "start_frame": 56, "end_frame": None},
        ],
        "exposure": [],
        "vfr-dissolve": [{"kind": "DISSOLVE", "start_frame": 48, "end_frame": 56}],
    }
    return refs[case]


def _encode(
    source: Path,
    target: Path,
    tools: MediaToolchain,
    *,
    vfr: bool,
) -> None:
    filters = ["scale=out_color_matrix=bt709:out_range=tv", "format=yuv420p"]
    if vfr:
        filters.insert(0, "settb=1/15360,setpts=N*512+min(N\\,10)*256")
    arguments = [
        "-v",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "rawvideo",
        "-pixel_format",
        "bgr24",
        "-video_size",
        f"{WIDTH}x{HEIGHT}",
        "-framerate",
        "30",
        "-i",
        str(source),
        "-vf",
        ",".join(filters),
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "1",
        "-crf",
        "15",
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
    ]
    if vfr:
        arguments.extend(["-fps_mode", "passthrough", "-enc_time_base", "1:15360"])
    arguments.append(str(target))
    result = tools.run(arguments, timeout_seconds=120)
    if result.returncode != 0:
        raise RuntimeError(f"Independent control encode failed: {result.stderr!r}")


def generate(root: Path, recipe: Recipe, tools: MediaToolchain) -> IndexedAsset:
    root.mkdir(parents=True, exist_ok=True)
    (root / "indexes").mkdir(exist_ok=True)
    rng = np.random.default_rng(recipe.seed)
    first = _scene(rng, low_contrast=recipe.case == "hard-low-contrast")
    second = _scene(rng, low_contrast=recipe.case == "hard-low-contrast")
    target = root / f"{recipe.asset_id}.mp4"
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=root) as scratch:
        staging = Path(scratch)
        raw = staging / "input.bgr"
        with raw.open("xb") as stream:
            for index in range(LENGTH):
                stream.write(_render(recipe.case, first, second, index).tobytes())
        raw_digest = sha256_file(raw)
        encoded = staging / target.name
        _encode(raw, encoded, tools, vfr=recipe.case == "vfr-dissolve")
        digest = sha256_file(encoded)
        summary, video, _ = index_media(staging, encoded, recipe.asset_id, digest, tools)
        shutil.copyfile(encoded, target)
        shutil.copyfile(
            staging / "indexes" / f"{recipe.asset_id}.jsonl",
            root / "indexes" / f"{recipe.asset_id}.jsonl",
        )
    recipe_payload = {
        "version": VERSION,
        "case": recipe.case,
        "seed": recipe.seed,
        "raw_sha256": raw_digest,
        "refs": _references(recipe.case),
        "development_exposure": "RESEARCH_VISIBLE_DEVELOPMENT"
        if recipe.split == "train"
        else "SEALED_BEFORE_EVALUATION",
    }
    return IndexedAsset(
        asset_id=recipe.asset_id,
        split=recipe.split,
        source_work_id=f"{VERSION}:{recipe.seed}:{recipe.case}",
        source_dependency_group=f"{VERSION}:{recipe.split}",
        file=target.name,
        bytes=target.stat().st_size,
        index=summary,
        reference_state="EXACT_BY_CONSTRUCTION",
        recipe=recipe_payload,
        expected_cut_indices=tuple(
            int(item["start_frame"])
            for item in cast(list[dict[str, Any]], recipe_payload["refs"])
            if item["kind"] == "HARD_CUT"
        ),
        video_stream=video,
    )


CASES = (
    "hard-normal",
    "hard-low-contrast",
    "hard-similar",
    "short-shots",
    "fade-motion",
    "dissolve-motion",
    "wipe",
    "tail-short-fade",
    "incomplete-fade",
    "occlusion-multi",
    "fast-pan",
    "flash-cut",
    "exposure",
    "vfr-dissolve",
)


def build(root: Path, tools: MediaToolchain, split: Split) -> None:
    rows = [generate(root, Recipe(case, split), tools) for case in CASES]
    write_split_catalogs(root, rows)
    write_json(
        root / f"{split}-preregistration.json",
        {
            "schema_version": "coframe.phase03124-controls-preregistration/v1",
            "version": VERSION,
            "split": split,
            "cases": len(rows),
            "exact_reference_events": sum(
                len(cast(list[dict[str, Any]], (row.recipe or {})["refs"])) for row in rows
            ),
            "reference_state": "EXACT_BY_CONSTRUCTION",
            "source_manifest_sha256": hashlib.sha256(
                (root / f"{split}.json").read_bytes()
            ).hexdigest(),
            "case_ids": [row.asset_id for row in rows],
        },
    )


def build_both(root: Path, tools: MediaToolchain) -> None:
    rows = [
        generate(root, Recipe(case, split), tools)
        for split in ("train", "validation")
        for case in CASES
    ]
    write_split_catalogs(root, rows)
    write_json(
        root / "preregistration.json",
        {
            "schema_version": "coframe.phase03124-controls-preregistration/v1",
            "version": VERSION,
            "splits": ["train", "validation"],
            "cases_per_split": len(CASES),
            "total_cases": len(rows),
            "exact_reference_events": sum(
                len(cast(list[dict[str, Any]], (row.recipe or {})["refs"])) for row in rows
            ),
            "reference_state": "EXACT_BY_CONSTRUCTION",
            "source_manifests": {
                split: hashlib.sha256((root / f"{split}.json").read_bytes()).hexdigest()
                for split in ("train", "validation")
            },
            "validation_threshold_registered_before_model_run": True,
            "expected_thresholds": {
                "HARD_CUT_F1": 0.8,
                "GRADUAL_INTERVAL_F1": 0.6,
                "HARD_CUT_BOUNDARY_TOLERANCE_MS": 100,
                "GRADUAL_INTERVAL_IOU": 0.5,
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("split", choices=("train", "validation", "both"))
    args = parser.parse_args()
    if args.root.exists():
        raise FileExistsError(args.root)
    args.root.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    if args.split == "both":
        build_both(args.root, tools)
    else:
        build(args.root, tools, args.split)
    print(json.dumps({"split": args.split, "cases": len(CASES)}))
