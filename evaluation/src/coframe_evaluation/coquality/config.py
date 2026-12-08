"""Load and verify the frozen CoQuality configuration and source identity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, cast

from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from coquality import CoQualityConfig

FROZEN_CONFIG = ROOT / "evaluation/configs/coquality/frozen-v0.1.1.json"
ALGORITHM_ROOT = ROOT / "algorithms/src/coquality"


def source_files() -> dict[str, str]:
    return {
        path.relative_to(ROOT).as_posix(): sha256_file(path)
        for path in sorted(ALGORITHM_ROOT.glob("*.py"))
    }


def source_sha256() -> str:
    payload = "\n".join(f"{name}:{digest}" for name, digest in source_files().items())
    return hashlib.sha256(payload.encode()).hexdigest()


def load_frozen(path: Path = FROZEN_CONFIG) -> tuple[dict[str, Any], CoQualityConfig]:
    raw = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    config = CoQualityConfig.model_validate(raw["config"])
    if (
        raw.get("schema_version") != "coframe.coquality-freeze/v1"
        or raw.get("algorithm_version") != "coframe.coquality/v0.1.1"
        or raw.get("config_sha256") != config.sha256
        or raw.get("source_sha256") != source_sha256()
        or raw.get("source_files") != source_files()
    ):
        raise ValueError("CoQuality frozen source or configuration identity mismatch")
    return raw, config


__all__ = ["FROZEN_CONFIG", "load_frozen", "source_files", "source_sha256"]
