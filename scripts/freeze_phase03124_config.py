"""Freeze the final CoShot v0.2.3 candidate after development-only tuning."""

from __future__ import annotations

import argparse
import hashlib
import platform
from datetime import UTC, datetime

import cv2

from coframe_evaluation.coshot_competition.experiment import base_config
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot_explain_v023 import VERSION
from coshot_explain_v023.fusion import FusionConfig

TARGET = ROOT / "evaluation/configs/coshot/phase03124-final.json"
CONTROLS = ROOT / ".tools/phase-03-1-2-4/independent-controls-r3"


def _source_digest() -> str:
    files = sorted((ROOT / "algorithms/src/coshot_explain_v023").glob("*.py"))
    payload = "\n".join(f"{path.name}:{sha256_file(path)}" for path in files)
    return hashlib.sha256(payload.encode()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if TARGET.exists() and not args.replace:
        raise FileExistsError(TARGET)
    base = base_config().model_copy(update={"state_threshold": 3.0})
    fusion = FusionConfig()
    tools = MediaToolchain.load(ROOT)
    preregistration = read_json(CONTROLS / "preregistration.json")
    write_json(
        TARGET,
        {
            "schema_version": "coframe.phase03124-final-freeze/v1",
            "algorithm_version": VERSION,
            "frozen_at_utc": datetime.now(UTC).isoformat(),
            "base_config": base.model_dump(mode="json"),
            "base_config_sha256": base.sha256,
            "fusion_config": fusion.model_dump(mode="json"),
            "fusion_config_sha256": fusion.sha256,
            "source_sha256": _source_digest(),
            "development_manifest_sha256": sha256_file(CONTROLS / "train.json"),
            "validation_preregistration_sha256": sha256_file(CONTROLS / "preregistration.json"),
            "validation_manifest_sha256": sha256_file(CONTROLS / "validation.json"),
            "validation_was_registered_before_final_candidate_run": preregistration[
                "validation_threshold_registered_before_model_run"
            ],
            "acceptance_thresholds": preregistration["expected_thresholds"],
            "selected_during": "DEVELOPMENT_SPLIT_ONLY",
            "runtime": {
                "python": platform.python_version(),
                "opencv": cv2.__version__,
                "ffmpeg": tools.ffmpeg_version,
                "ffmpeg_sha256": tools.ffmpeg_sha256,
                "ffprobe_sha256": tools.ffprobe_sha256,
            },
        },
    )
    print(TARGET.relative_to(ROOT).as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
