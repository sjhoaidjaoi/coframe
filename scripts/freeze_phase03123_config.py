"""Freeze CoShot v0.2.2 after train-only hard-case development."""

from __future__ import annotations

import argparse
import platform
from pathlib import Path

import cv2
import numpy as np

from coframe_evaluation.coshot_competition.experiment import (
    PREDECESSOR,
    base_config,
    digest_sources,
)
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot_explain import VERSION
from coshot_explain.fusion import FusionConfig

HARD_TRAIN = ROOT / ".tools/phase-03-1-2-3/hard-controls-v2"
HOLDOUT = ROOT / ".tools/phase-03-1-2-3/holdout-recreated-final"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    tools = MediaToolchain.load(ROOT)
    config = FusionConfig()
    write_json(
        args.output,
        {
            "schema_version": "coframe.coshot-phase03123-freeze/v1",
            "algorithm_version": VERSION,
            "source_sha256": digest_sources(),
            "base_config": base_config().model_dump(mode="json"),
            "base_sha256": base_config().sha256,
            "predecessor_freeze_sha256": sha256_file(PREDECESSOR),
            "config": config.model_dump(mode="json"),
            "config_sha256": config.sha256,
            "training_manifest_sha256": sha256_file(HARD_TRAIN / "train.json"),
            "holdout_manifest_sha256": sha256_file(HOLDOUT / "validation.json"),
            "selection": (
                "Fixed robustness configuration after train-only hard-case development; "
                "no Phase 03.1.2.3 validation output was used to change parameters."
            ),
            "ffmpeg_sha256": tools.ffmpeg_sha256,
            "ffprobe_sha256": tools.ffprobe_sha256,
            "opencv": cv2.__version__,
            "numpy": np.__version__,
            "python": platform.python_version(),
        },
        overwrite=False,
    )
    print(f"{VERSION} source={digest_sources()} config={config.sha256}")


if __name__ == "__main__":
    main()
