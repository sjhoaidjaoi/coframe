"""Load the frozen CoAudio engineering configuration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from coaudio import VERSION, AudioFeatureConfig
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import sha256_file

ALGORITHM_ROOT = ROOT / "algorithms/src/coaudio"
LEGACY_FROZEN_CONFIG = ROOT / "evaluation/configs/coaudio/frozen.json"
DEFAULT_CONFIG = ROOT / "evaluation/configs/coaudio/frozen-v011.json"


def source_files(path: Path = ALGORITHM_ROOT) -> dict[str, str]:
    return {
        file.relative_to(ROOT).as_posix(): sha256_file(file) for file in sorted(path.glob("*.py"))
    }


def source_sha256(path: Path = ALGORITHM_ROOT) -> str:
    import hashlib

    payload = "\n".join(f"{name}:{digest}" for name, digest in sorted(source_files(path).items()))
    return hashlib.sha256(payload.encode()).hexdigest()


def load_frozen(path: Path = DEFAULT_CONFIG) -> tuple[dict[str, Any], AudioFeatureConfig]:
    raw = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    config = AudioFeatureConfig.model_validate(raw["config"])
    if (
        raw.get("schema_version") != "coframe.coaudio-freeze/v1"
        or raw.get("algorithm_version") != VERSION
        or raw.get("config_sha256") != config.sha256
        or raw.get("source_sha256") != source_sha256()
        or raw.get("source_files") != source_files()
        or tuple(raw.get("source_scope", ())) != tuple(source_files())
    ):
        raise ValueError("Frozen CoAudio source or configuration identity does not match")
    return raw, config


FROZEN_CONFIG = DEFAULT_CONFIG

__all__ = ["FROZEN_CONFIG", "load_frozen", "source_files", "source_sha256"]
