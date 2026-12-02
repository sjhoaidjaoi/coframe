from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from pydantic import ValidationError

from coframe_backend.media.manifest import (
    MediaAuthorizationManifest,
    import_eligibility,
    resolve_manifest_path,
)
from coframe_backend.media.service import MediaImportService


def _manifest(photographer: str = "GRANTED") -> dict[str, object]:
    return {
        "schema_version": "coframe.media-authorization/v1",
        "dataset_id": "synthetic-test",
        "assets": [
            {
                "id": "asset-1",
                "path": "clip.mp4",
                "sample_class": "AUTHORIZED_REAL",
                "device_id": "PHONE_A",
                "original_status": "OWNER_CONFIRMED_ORIGINAL",
                "authorization": {
                    "internal_use_authorized": True,
                    "photographer_authorization": photographer,
                    "participant_consent": "GRANTED",
                    "public_display": "DENIED",
                    "public_dataset_distribution": "DENIED",
                    "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                    "evidence_reference": "owner-message-2026-12-01",
                },
            }
        ],
    }


def test_manifest_requires_photographer_authorization_for_real_media() -> None:
    manifest = MediaAuthorizationManifest.model_validate(_manifest("UNKNOWN"))

    eligible, reason = import_eligibility(manifest.assets[0])

    assert eligible is False
    assert reason == "PHOTOGRAPHER_AUTHORIZATION_NOT_CONFIRMED"


def test_authorized_real_manifest_is_eligible() -> None:
    manifest = MediaAuthorizationManifest.model_validate(_manifest())

    eligible, reason = import_eligibility(manifest.assets[0])

    assert eligible is True
    assert reason is None


def test_manifest_rejects_path_escape() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        with pytest.raises(ValueError, match="escapes media root"):
            resolve_manifest_path(root, "../outside.mp4")
        with pytest.raises(ValueError, match="escapes media root"):
            resolve_manifest_path(root, str(root / "absolute.mp4"))


def test_manifest_path_is_not_resolved_before_storage_symlink_checks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        outside = root.parent / "outside.mp4"
        original_resolve = Path.resolve

        def resolve_with_redirect(path: Path, strict: bool = False) -> Path:
            if path.name == "link.mp4":
                return outside
            return original_resolve(path, strict=strict)

        monkeypatch.setattr(Path, "resolve", resolve_with_redirect)

        assert resolve_manifest_path(root, "link.mp4") == root.resolve() / "link.mp4"


def test_manifest_rejects_duplicate_ids() -> None:
    value = _manifest()
    assets = value["assets"]
    assert isinstance(assets, list)
    assets.append(dict(assets[0]))

    with pytest.raises(ValidationError, match="IDs must be unique"):
        MediaAuthorizationManifest.model_validate(value)


def test_manifest_rejects_unknown_fields() -> None:
    value = _manifest()
    value["unexpected"] = True

    with pytest.raises(ValidationError, match="Extra inputs"):
        MediaAuthorizationManifest.model_validate(value)


def test_authorization_trace_stays_within_database_column_limit() -> None:
    manifest = MediaAuthorizationManifest.model_validate(
        {
            **_manifest(),
            "dataset_id": "d" * 100,
        }
    )
    entry = manifest.assets[0].model_copy(
        update={
            "id": "a" * 80,
        }
    )
    entry.authorization = entry.authorization.model_copy(
        update={
            "evidence_reference": "e" * 200,
        }
    )

    reference = MediaImportService._authorization_reference(
        manifest.dataset_id,
        "f" * 64,
        entry,
    )

    assert len(reference) == 200
    assert "evidence=" in reference
