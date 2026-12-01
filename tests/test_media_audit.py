from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from scripts.media_audit.audit_media import (
    AuditError,
    classify_cadence,
    classify_hdr,
    normalize_rotation,
    validate_manifest,
)


def test_classify_cadence_ignores_single_leading_timestamp_anomaly() -> None:
    intervals = [0.000011, *([0.033322] * 20)]

    result = classify_cadence(intervals)

    assert result["raw_cadence"] == "VFR"
    assert result["cadence"] == "CFR"
    assert result["leading_timestamp_anomaly"] is True
    assert result["effective_interval_anomalies"] == []


def test_classify_cadence_detects_non_initial_gap() -> None:
    intervals = [0.000011, *([0.033333] * 20), 0.066667, *([0.033333] * 20)]

    result = classify_cadence(intervals)

    assert result["cadence"] == "VFR"
    assert result["leading_timestamp_anomaly"] is True
    assert result["effective_interval_anomalies"]


@pytest.mark.parametrize(
    ("transfer", "primaries", "depth", "expected"),
    [
        ("bt709", "bt709", 8, "SDR"),
        ("smpte2084", "bt2020", 10, "HDR"),
        ("arib-std-b67", "bt2020", 10, "HDR"),
        (None, None, 8, "UNKNOWN"),
        ("bt709", "bt2020", 10, "UNKNOWN"),
    ],
)
def test_classify_hdr(
    transfer: str | None,
    primaries: str | None,
    depth: int,
    expected: str,
) -> None:
    assert classify_hdr(transfer, primaries, depth)[0] == expected


def test_normalize_rotation() -> None:
    assert normalize_rotation(-90) == -90
    assert normalize_rotation(270) == -90
    assert normalize_rotation(540) == 180


def test_manifest_rejects_path_outside_root() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        tmp_path = Path(directory)
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "assets": [
                        {
                            "path": "../outside.mp4",
                            "sample_class": "AUTHORIZED_REAL",
                            "authorized_internal_use": True,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        with pytest.raises(AuditError, match="escapes media root"):
            validate_manifest(manifest, tmp_path)


def test_manifest_requires_internal_authorization() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        tmp_path = Path(directory)
        media = tmp_path / "media.mp4"
        media.write_bytes(b"not-real-media")
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "assets": [
                        {
                            "path": media.name,
                            "sample_class": "AUTHORIZED_REAL",
                            "authorized_internal_use": False,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        with pytest.raises(AuditError, match="Only internally authorized"):
            validate_manifest(manifest, tmp_path)
