"""Load and verify the frozen Phase 03.2 CoKey configuration."""

from __future__ import annotations

import hashlib
import json
from typing import Any, cast

from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from cokey import CokeyConfig

FROZEN_CONFIG = ROOT / "evaluation/configs/cokey/frozen-v0.1.1-quality-link.json"
LEGACY_FROZEN_CONFIG = ROOT / "evaluation/configs/cokey/frozen.json"


def source_sha256() -> str:
    files = sorted((ROOT / "algorithms/src/cokey").glob("*.py"))
    payload = "\n".join(f"{path.name}:{sha256_file(path)}" for path in files)
    return hashlib.sha256(payload.encode()).hexdigest()


def load_frozen() -> tuple[dict[str, Any], CokeyConfig]:
    raw = cast(
        dict[str, Any],
        json.loads(FROZEN_CONFIG.read_text(encoding="utf-8")),
    )
    config = CokeyConfig.model_validate(raw["config"])
    files = {
        path.relative_to(ROOT).as_posix(): sha256_file(path)
        for path in sorted((ROOT / "algorithms/src/cokey").glob("*.py"))
    }
    if (
        raw.get("schema_version") != "coframe.cokey-freeze/v1"
        or raw.get("algorithm_version") != "coframe.cokey/v0.1.1"
        or raw.get("config_sha256") != config.sha256
        or raw.get("source_sha256") != source_sha256()
        or raw.get("source_files") != files
    ):
        raise ValueError("CoKey frozen source or configuration identity mismatch")
    return raw, config


__all__ = ["FROZEN_CONFIG", "LEGACY_FROZEN_CONFIG", "load_frozen", "source_sha256"]
