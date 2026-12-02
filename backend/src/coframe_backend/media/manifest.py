"""Authorization manifests for controlled local media import."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from coframe_backend.media.errors import MediaError
from coframe_contracts.media import SampleClass

MEDIA_AUTHORIZATION_SCHEMA_VERSION = "coframe.media-authorization/v1"


class ManifestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MediaAuthorization(ManifestModel):
    internal_use_authorized: bool
    photographer_authorization: Literal[
        "GRANTED",
        "UNKNOWN",
        "DENIED",
        "NOT_APPLICABLE",
    ]
    participant_consent: Literal[
        "GRANTED",
        "UNKNOWN",
        "DENIED",
        "NOT_APPLICABLE",
    ]
    public_display: Literal[
        "GRANTED",
        "UNKNOWN",
        "DENIED",
        "NOT_APPLICABLE",
    ]
    public_dataset_distribution: Literal[
        "GRANTED",
        "UNKNOWN",
        "DENIED",
        "NOT_APPLICABLE",
    ]
    retention_policy: str = Field(min_length=1, max_length=96)
    evidence_reference: str = Field(min_length=1, max_length=200)


class MediaManifestEntry(ManifestModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    path: str = Field(min_length=1, max_length=500)
    sample_class: SampleClass
    device_id: str | None = Field(default=None, max_length=80)
    original_status: Literal[
        "OWNER_CONFIRMED_ORIGINAL",
        "KNOWN_DERIVED",
        "UNKNOWN",
    ]
    derived_from: str | None = Field(default=None, max_length=80)
    authorization: MediaAuthorization

    @model_validator(mode="after")
    def validate_derived_source(self) -> MediaManifestEntry:
        if self.sample_class == "DERIVED" and not self.derived_from:
            raise ValueError("DERIVED assets require derived_from")
        return self


class MediaAuthorizationManifest(ManifestModel):
    schema_version: Literal["coframe.media-authorization/v1"] = "coframe.media-authorization/v1"
    dataset_id: str = Field(min_length=1, max_length=100)
    assets: list[MediaManifestEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_entries(self) -> MediaAuthorizationManifest:
        ids = [asset.id for asset in self.assets]
        paths = [asset.path for asset in self.assets]
        if len(ids) != len(set(ids)):
            raise ValueError("Manifest asset IDs must be unique")
        if len(paths) != len(set(paths)):
            raise ValueError("Manifest asset paths must be unique")
        return self


def load_manifest(path: Path) -> tuple[MediaAuthorizationManifest, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise MediaError(
            code="AUTHORIZATION_MANIFEST_UNREADABLE",
            message="Authorization manifest cannot be read",
        ) from exc
    digest = hashlib.sha256(raw).hexdigest()
    try:
        manifest = MediaAuthorizationManifest.model_validate_json(raw)
    except ValidationError as exc:
        raise MediaError(
            code="AUTHORIZATION_MANIFEST_INVALID",
            message="Authorization manifest is invalid",
        ) from exc
    return manifest, digest


def resolve_manifest_path(media_root: Path, relative_path: str) -> Path:
    root = media_root.resolve()
    relative = Path(relative_path)
    if (
        "\x00" in relative_path
        or relative.is_absolute()
        or relative.drive
        or any(part == ".." for part in relative.parts)
    ):
        raise ValueError(f"Manifest path escapes media root: {relative_path}")
    candidate = root / relative
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Manifest path escapes media root: {relative_path}") from exc
    return candidate


def import_eligibility(asset: MediaManifestEntry) -> tuple[bool, str | None]:
    auth = asset.authorization
    if not auth.internal_use_authorized:
        return False, "INTERNAL_USE_NOT_AUTHORIZED"
    if asset.sample_class == "AUTHORIZED_REAL":
        if auth.photographer_authorization != "GRANTED":
            return False, "PHOTOGRAPHER_AUTHORIZATION_NOT_CONFIRMED"
        if auth.participant_consent != "GRANTED":
            return False, "PARTICIPANT_CONSENT_NOT_CONFIRMED"
    elif asset.sample_class == "DERIVED":
        if not asset.derived_from:
            return False, "DERIVED_SOURCE_UNDECLARED"
    elif auth.photographer_authorization not in {
        "NOT_APPLICABLE",
        "GRANTED",
    }:
        return False, "SYNTHETIC_AUTHORIZATION_INVALID"
    return True, None
