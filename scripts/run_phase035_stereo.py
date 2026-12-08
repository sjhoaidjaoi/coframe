"""Check CoSense on two real Middlebury stereoscopic pairs with published provenance."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

import cv2
import numpy as np

from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from cosense.visual import VisualConfig, compare_visual, describe_stereo_reference
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample, ImageInfo

DATA = {
    "Adirondack": (
        "b322bad57398336a2730ad4363b267dff2324adcdf0b8aef2a01f931aeaf5ab9",
        "aeacdae282f68f20ea7175640e061ecddab686886b4a43fe5d4eff255f27beaa",
        "eface1c113178399b8fc62470244cf4baea03a41304fc55ade487505e31604fe",
    ),
    "Piano": (
        "78cb8443ff3f7b23967f10c4253c3dcc56a96b75572e450e09150f2893bea2ea",
        "b0eefcb015e7914ea18b6e973a5930794b0b2339d24a831d60312395b32b21bf",
        "e9a1f7990c912fa7fe8ec766157ce96b2f024e5054dfc6d913d39f65bd5fe63b",
    ),
}
SOURCE_PAGE = "https://vision.middlebury.edu/stereo/data/scenes2014/"
LICENSE = "https://vision.middlebury.edu/stereo/data/"
PAPER = "https://www.cs.middlebury.edu/~schar/papers/datasets-gcpr2014.pdf"


def _load(path: Path, source_sha256: str, name: str) -> FrameSample:
    if path.stat().st_size > 12_000_000 or sha256_file(path) != source_sha256:
        raise ValueError("Unverified Middlebury image")
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise ValueError("Expected PNG header")
    width, height = struct.unpack(">II", raw[16:24])
    if not 1 <= width * height <= 12_000_000:
        raise ValueError("Middlebury image exceeds decode pixel budget")
    decoded = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if decoded is None or decoded.shape != (height, width, 3):
        raise ValueError("Middlebury image decode shape mismatch")
    scale = 480 / max(width, height)
    size = round(width * scale), round(height * scale)
    pixels = cv2.resize(decoded, size, interpolation=cv2.INTER_AREA)
    identity = FrameIdentity(
        asset_id=name,
        source_sha256=source_sha256,
        source_stream_index=0,
        frame_index=0,
        pts=0,
        first_pts=0,
        time_base_num=1,
        time_base_den=1,
        source_time_us=0,
        relative_time_us=0,
    )
    info = ImageInfo(
        source_width=width,
        source_height=height,
        display_width=width,
        display_height=height,
        width=size[0],
        height=size[1],
        sar_num=1,
        sar_den=1,
        rotation_degrees=0,
        source_pixel_format="PNG-color",
        source_colour_space="sRGB",
        source_colour_range="full",
        source_colour_transfer="unknown",
        source_colour_primaries="unknown",
        normalization="middlebury-static-png-bgr-engineering",
    )
    return FrameSample(FrameMetadata(identity=identity, image=info), pixels.tobytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(2)
    cv2.setRNGSeed(3501)
    config = VisualConfig.model_validate(
        read_json(ROOT / "evaluation/configs/cosense/frozen.json")["visual"]
    )
    images = {}
    for scene, (left, right, calibration) in DATA.items():
        base = args.source / scene
        if sha256_file(base / "calib.txt") != calibration:
            raise ValueError("Unverified Middlebury stereo calibration")
        images[scene] = tuple(
            describe_stereo_reference(
                _load(base / f"im{index}.png", digest, f"middlebury-{scene.lower()}-{index}"),
                config,
            )
            for index, digest in enumerate((left, right))
        )
    rows = []
    for name, (first, _) in images.items():
        for counterpart, (_, second) in images.items():
            diagnostic = compare_visual(first, second, config)
            rows.append(
                {
                    "left_scene": name,
                    "right_scene": counterpart,
                    "reference_shared_static_scene": name == counterpart,
                    "diagnostic": diagnostic.model_dump(mode="json"),
                }
            )
    write_json(
        args.output,
        {
            "schema_version": "coframe.cosense-stereo-engineering/v1",
            "relation": "PUBLISHED_REAL_STEREO_VIEWS_OF_STATIC_SCENES",
            "sources": DATA,
            "dataset": SOURCE_PAGE,
            "permission": LICENSE,
            "citation": (
                "Scharstein et al., High-Resolution Stereo Datasets with "
                "Subpixel-Accurate Ground Truth, GCPR 2014"
            ),
            "paper": PAPER,
            "images_included": False,
            "event_or_sync_claim": "NOT_EVALUATED",
            "pairs": rows,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
