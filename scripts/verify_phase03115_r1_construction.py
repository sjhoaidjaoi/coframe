"""Replay the frozen synthetic construction and verify inherited source-frame pairs."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
from build_phase03115_dataset import FFMPEG, ROOT, SYNTHETIC_SPECS, _render_synthetic
from build_phase03115_r1_reference import EVIDENCE, INHERITED

from coframe_evaluation.shot_baselines.supplemental import SupplementalDataset
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file

GRAYSCALE_SCALE = "scale=160:90"
SOURCE_SCALE = (
    f"{GRAYSCALE_SCALE}:force_original_aspect_ratio=decrease,pad=160:90:(ow-iw)/2:(oh-ih)/2:black"
)
WORK = ROOT / ".tools/phase-03-1-1-5-r1-verification"


def _frames(path: Path, first: int, last: int, scale: str) -> np.ndarray[Any, Any]:
    filters = f"select=between(n\\,{first}\\,{last}),{scale},format=gray"
    result = subprocess.run(  # noqa: S603
        [
            str(FFMPEG),
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(path),
            "-vf",
            filters,
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(last - first + 1),
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        check=True,
        timeout=180,
    )
    return np.frombuffer(result.stdout, dtype=np.uint8).reshape(-1, 90, 160).astype(np.int16)


def _framemd5(path: Path) -> str:
    result = subprocess.run(  # noqa: S603
        [
            str(FFMPEG),
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-f",
            "framemd5",
            "-",
        ],
        capture_output=True,
        check=True,
        timeout=120,
    )
    return hashlib.sha256(result.stdout).hexdigest()


def main() -> int:
    media = SupplementalDataset(ROOT)
    WORK.mkdir(parents=True, exist_ok=True)
    paths = {key: media.open_asset(key, row["partition"]).path for key, row in media.assets.items()}
    replays = []
    for spec in SYNTHETIC_SPECS:
        key = spec["asset_id"]
        with TemporaryDirectory(dir=WORK) as stage:
            rerender = _render_synthetic(spec, paths, directory=Path(stage))
            frozen, replay = sha256_file(paths[key]), sha256_file(rerender)
            if frozen != replay:
                raise ValueError(f"Synthetic render replay differs for {key}")
            replays.append(
                {
                    "asset_id": key,
                    "frozen_sha256": frozen,
                    "rerendered_sha256": replay,
                    "byte_identical": True,
                }
            )
        if key == "syn03115-occlusion-negative":
            with TemporaryDirectory(dir=WORK) as stage:
                unfiltered = _render_synthetic({**spec, "filter": ""}, paths, directory=Path(stage))
                filtered_md5, unfiltered_md5 = _framemd5(paths[key]), _framemd5(unfiltered)
                if filtered_md5 == unfiltered_md5:
                    raise ValueError("Occlusion filter produced no decoded-frame difference")
                write_json(
                    EVIDENCE / "occlusion-filter-verification.json",
                    {
                        "asset_id": key,
                        "frozen_mp4_sha256": frozen,
                        "omitting_drawbox_mp4_sha256": sha256_file(unfiltered),
                        "decoded_framemd5_identical": False,
                        "frozen_framemd5_sha256": filtered_md5,
                        "omitting_drawbox_framemd5_sha256": unfiltered_md5,
                    },
                )
        print(f"{key}: byte-identical replay", flush=True)
    write_json(EVIDENCE / "synthetic-construction-replay.json", replays)

    mapped = []
    for name, ordinal, parent, source_ordinal, existing in INHERITED:
        key = f"syn03115-{name}"
        source_begin = source_ordinal - 5
        source = _frames(paths[parent], source_begin, source_ordinal + 5, SOURCE_SCALE)
        derivative = _frames(paths[key], ordinal - 1, ordinal, GRAYSCALE_SCALE)
        comparison = np.abs(derivative[:, None] - source[None]).mean(axis=(2, 3))
        best = comparison.argmin(axis=1)
        if list(best + source_begin) != [source_ordinal - 1, source_ordinal]:
            raise ValueError(f"Adjacent source frame alignment differs for {key}:{ordinal}")
        source_index = media.frames(parent)
        derivative_index = media.frames(key)
        mapped.append(
            {
                "asset_id": key,
                "source_asset_id": parent,
                "source_search_first_frame": source_begin,
                "source_search_last_frame": source_ordinal + 5,
                "existing_source_annotation_id": existing,
                "pairs": [
                    {
                        "source": source_index[source_begin + int(source_offset)].model_dump(
                            mode="json"
                        ),
                        "derivative": derivative_index[ordinal - 1 + offset].model_dump(
                            mode="json"
                        ),
                        "best_mean_absolute_gray_difference": float(
                            comparison[offset, source_offset]
                        ),
                    }
                    for offset, source_offset in enumerate(best)
                ],
                "source_adjacent_mean_absolute_gray_difference": float(
                    np.abs(source[4] - source[5]).mean()
                ),
            }
        )
    flash_key = "syn03115-flash-negative"
    flash = _frames(paths[flash_key], 0, 119, GRAYSCALE_SCALE)
    white_frames = np.flatnonzero((flash >= 250).all(axis=(1, 2))).tolist()
    if white_frames != [30, 60]:
        raise ValueError("Decoded white frames differ from the two injected flashes")
    write_json(
        EVIDENCE / "synthetic-source-frame-verification.json",
        {
            "schema_version": "coframe.phase03115-r1-synthetic-source-frames/v1",
            "method": "Adjacent frame correspondence by normalized gray difference and exact PTS.",
            "ordinal_base": 0,
            "inherited_discontinuities": mapped,
            "flash_asset_id": flash_key,
            "decoded_white_frame_ordinals": white_frames,
            "flash_frame_count": len(flash),
        },
    )
    print("Matched five source-frame pairs and verified both injected flash frames.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
