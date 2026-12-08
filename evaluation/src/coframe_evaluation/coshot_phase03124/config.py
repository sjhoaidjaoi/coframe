"""Load and verify the frozen Phase 03.1.2.4 candidate configuration."""

from __future__ import annotations

import hashlib
import json
from typing import Any, cast

from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from coshot import Config
from coshot_explain_v023.fusion import FusionConfig

FINAL_CONFIG = ROOT / "evaluation/configs/coshot/phase03124-final.json"
FINAL_ENGINEERING_CONFIG = ROOT / "evaluation/configs/coshot/phase031-final-engineering.json"


def source_sha256() -> str:
    files = sorted((ROOT / "algorithms/src/coshot_explain_v023").glob("*.py"))
    if not files:
        raise ValueError("Frozen CoShot v0.2.3 source files are unavailable")
    payload = "\n".join(f"{path.name}:{sha256_file(path)}" for path in files)
    return hashlib.sha256(payload.encode()).hexdigest()


def load_final_config() -> tuple[Config, FusionConfig]:
    raw = json.loads(FINAL_CONFIG.read_text(encoding="utf-8"))
    if raw["algorithm_version"] != "coframe.coshot/v0.2.3":
        raise ValueError("Unexpected final CoShot version")
    base = Config.model_validate(raw["base_config"])
    fusion = FusionConfig.model_validate(raw["fusion_config"])
    if base.sha256 != raw["base_config_sha256"] or fusion.sha256 != raw["fusion_config_sha256"]:
        raise ValueError("Frozen Phase 03.1.2.4 configuration hash mismatch")
    return base, fusion


def load_final_engineering_identity() -> dict[str, Any]:
    raw = json.loads(FINAL_ENGINEERING_CONFIG.read_text(encoding="utf-8"))
    base, fusion = load_final_config()
    current_source = source_sha256()
    current_config = sha256_file(FINAL_CONFIG)
    if (
        raw.get("schema_version") != "coframe.phase031-final-engineering/v1"
        or raw.get("algorithm_version") != "coframe.coshot/v0.2.3"
        or raw.get("base_config_sha256") != base.sha256
        or raw.get("fusion_config_sha256") != fusion.sha256
        or raw.get("source_sha256") != current_source
        or raw.get("frozen_config_sha256") != current_config
    ):
        raise ValueError("Final engineering CoShot identity is not bound to current source/config")
    return cast(dict[str, Any], raw)


__all__ = [
    "FINAL_CONFIG",
    "FINAL_ENGINEERING_CONFIG",
    "load_final_config",
    "load_final_engineering_identity",
    "source_sha256",
]
