"""Canonical cache identities for independently invalidatable analysis modules."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

CacheReuseClass = Literal[
    "NORMAL_AVAILABLE",
    "DETERMINISTIC_PARTIAL",
    "DETERMINISTIC_NO_AUDIO",
    "USER_DISABLED",
    "TEMPORARILY_UNAVAILABLE",
    "MODEL_MISSING",
    "TIMEOUT",
    "PARTIAL_FAILURE",
    "DATA_CORRUPT",
    "AUTHORIZATION_INVALID",
    "DO_NOT_REUSE",
]

_DETERMINISTIC_REASONS = frozenset(
    {
        "NO_AUDIO",
        "SILENCE",
        "DIGITAL_SILENCE",
        "UNRELIABLE_PCM_TIME",
        "ASR_NOT_REQUESTED",
        "USER_DISABLED",
    }
)

_DETERMINISTIC_PARTIAL_MODULES = frozenset(
    {
        "COSHOT",
        "COQUALITY",
        "COKEY",
        "COAUDIO",
        "COSENSE_VISUAL",
        "COSENSE_SEMANTIC",
    }
)


def canonical_digest(value: Any) -> str:
    """Hash a JSON-safe value without relying on dict insertion order."""

    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _required(value: str, name: str) -> str:
    if not value or value != value.strip():
        raise ValueError(f"{name} must be a non-empty canonical string")
    return value


def cache_reuse_class(
    state: str,
    reason_code: str | None,
    *,
    module: str | None = None,
) -> CacheReuseClass:
    """Classify whether a published result may satisfy a later cache lookup."""

    normalized = (reason_code or "").upper()
    if state == "AVAILABLE":
        return "NORMAL_AVAILABLE"
    if (
        state == "PARTIAL"
        and module in _DETERMINISTIC_PARTIAL_MODULES
        and normalized not in {"MODEL_UNAVAILABLE", "TIMEOUT"}
    ):
        return "DETERMINISTIC_PARTIAL"
    if state == "UNAVAILABLE" and normalized == "NO_AUDIO":
        return "DETERMINISTIC_NO_AUDIO"
    if state == "UNKNOWN" and normalized in _DETERMINISTIC_REASONS:
        return "DETERMINISTIC_PARTIAL"
    if state == "UNAVAILABLE" and normalized in {"ASR_NOT_REQUESTED", "USER_DISABLED"}:
        return "USER_DISABLED"
    if "TIMEOUT" in normalized:
        return "TIMEOUT"
    if "MODEL" in normalized and ("MISSING" in normalized or "UNAVAILABLE" in normalized):
        return "MODEL_MISSING"
    if "CORRUPT" in normalized or "INTEGRITY" in normalized:
        return "DATA_CORRUPT"
    if "AUTH" in normalized or "REVOK" in normalized or "EXPIRED" in normalized:
        return "AUTHORIZATION_INVALID"
    if state == "PARTIAL" or normalized in _DETERMINISTIC_REASONS:
        return "PARTIAL_FAILURE"
    if state in {"UNKNOWN", "UNAVAILABLE", "FAILED"}:
        return "TEMPORARILY_UNAVAILABLE"
    return "DO_NOT_REUSE"


def is_cache_reusable(
    state: str,
    reason_code: str | None,
    *,
    module: str | None = None,
) -> bool:
    return cache_reuse_class(state, reason_code, module=module) in {
        "NORMAL_AVAILABLE",
        "DETERMINISTIC_PARTIAL",
        "DETERMINISTIC_NO_AUDIO",
        "USER_DISABLED",
    }


@dataclass(frozen=True, slots=True)
class AnalysisCacheIdentity:
    scope_id: str
    asset_id: str
    source_sha256: str
    source_stream_index: int
    source_time_map_version: str
    time_contract_version: str
    module: str
    algorithm_version: str
    schema_version: str
    config_sha256: str
    dependency_digest: str
    model_weight_sha256: str | None
    preprocessing_version: str
    runtime_identity: str
    label_mapping_sha256: str | None
    authorization_purposes: tuple[str, ...]
    authorization_versions: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        for name in (
            "scope_id",
            "asset_id",
            "source_sha256",
            "source_time_map_version",
            "time_contract_version",
            "module",
            "algorithm_version",
            "schema_version",
            "config_sha256",
            "dependency_digest",
            "preprocessing_version",
            "runtime_identity",
        ):
            _required(str(getattr(self, name)), name)
        if self.source_stream_index < 0:
            raise ValueError("source_stream_index must be non-negative")
        if self.authorization_purposes != tuple(sorted(set(self.authorization_purposes))):
            raise ValueError("authorization purposes must be sorted and unique")
        if self.authorization_versions != tuple(sorted(set(self.authorization_versions))):
            raise ValueError("authorization versions must be sorted and unique")
        if not self.authorization_purposes:
            raise ValueError("authorization purpose is required")
        if [purpose for purpose, _version in self.authorization_versions] != list(
            self.authorization_purposes
        ):
            raise ValueError("authorization purpose/version pairs do not align")

    @property
    def document(self) -> dict[str, object]:
        return {
            "schema_version": "coframe.analysis-cache-key/v1",
            "scope_id": self.scope_id,
            "asset_id": self.asset_id,
            "source_sha256": self.source_sha256,
            "source_stream_index": self.source_stream_index,
            "source_time_map_version": self.source_time_map_version,
            "time_contract_version": self.time_contract_version,
            "module": self.module,
            "algorithm_version": self.algorithm_version,
            "schema_version_for_feature": self.schema_version,
            "config_sha256": self.config_sha256,
            "dependency_digest": self.dependency_digest,
            "model_weight_sha256": self.model_weight_sha256,
            "preprocessing_version": self.preprocessing_version,
            "runtime_identity": self.runtime_identity,
            "label_mapping_sha256": self.label_mapping_sha256,
            "authorization_purposes": list(self.authorization_purposes),
            "authorization_versions": [list(item) for item in self.authorization_versions],
        }

    @property
    def sha256(self) -> str:
        return canonical_digest(self.document)
