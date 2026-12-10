"""Prepare an isolated authorized Phase 07 public-media experiment."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict
from pathlib import Path

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media.service import MediaImportService

ROOT = Path(__file__).resolve().parents[1]
PHASE06 = ROOT / ".tools/phase-06-storyopt/run-021d6c8a1d914b5cbf88309843e9182d/clips"
PHASE07 = ROOT / ".tools/phase-07"
INPUT = PHASE07 / "input"
LIVE = PHASE07 / "live"
MUSIC = PHASE07 / "assets/music"
NATURAL_HOIAN = PHASE07 / "assets/derivatives/travel-hoian-60s.mp4"
DERIVATIVES = PHASE07 / "assets/derivatives"


def _copy_inputs() -> None:
    INPUT.mkdir(parents=True, exist_ok=True)
    for source_name, target_name in (
        ("event-a.mp4", "travel-a.mp4"),
        ("event-b-offset.mp4", "travel-b.mp4"),
        ("event-c-unrelated.mp4", "campus-c.mp4"),
        ("coframe-light-loop.mp4", "music-light.mp4"),
        ("coframe-calm-loop.mp4", "music-calm.mp4"),
    ):
        source = PHASE06 / source_name if (PHASE06 / source_name).exists() else MUSIC / source_name
        target = INPUT / target_name
        if not target.exists() or hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(
            source.read_bytes()
        ).digest():
            shutil.copy2(source, target)
    hoian_target = INPUT / "travel-hoian.mp4"
    if (
        not hoian_target.exists()
        or hashlib.sha256(hoian_target.read_bytes()).digest()
        != hashlib.sha256(NATURAL_HOIAN.read_bytes()).digest()
    ):
        shutil.copy2(NATURAL_HOIAN, hoian_target)
    for source_name in (
        "campus-apsan-60s.mp4",
        "campus-commencement-60s.mp4",
    ):
        source = DERIVATIVES / source_name
        target = INPUT / source_name
        if (
            not target.exists()
            or hashlib.sha256(target.read_bytes()).digest()
            != hashlib.sha256(source.read_bytes()).digest()
        ):
            shutil.copy2(source, target)


def _write_authorization_manifest() -> Path:
    assets = [
        {
            "id": name.removesuffix(".mp4"),
            "path": name,
            "sample_class": "DERIVED"
            if name.startswith(("travel", "campus"))
            else "SYNTHETIC",
            "device_id": "phase07-public-engineering",
            "original_status": "KNOWN_DERIVED",
            "derived_from": (
                f"phase07:{name.rsplit('.', 1)[0]}"
                if name.startswith(("travel-a", "travel", "campus"))
                else None
            ),
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "GRANTED",
                "public_display": "UNKNOWN",
                "public_dataset_distribution": "UNKNOWN",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": (
                    "Owner-approved public engineering inventory"
                    if name.startswith(("travel", "campus"))
                    else "Project-generated Phase 07 test tone"
                ),
            },
        }
        for name in (
            "travel-a.mp4",
            "travel-b.mp4",
            "campus-c.mp4",
            "music-light.mp4",
            "music-calm.mp4",
            "travel-hoian.mp4",
            "campus-apsan-60s.mp4",
            "campus-commencement-60s.mp4",
        )
    ]
    for asset in assets:
        if asset["derived_from"] is None:
            asset.pop("derived_from")
    path = INPUT / "media-authorization.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "coframe.media-authorization/v1",
                "dataset_id": "phase07-auto-edit",
                "assets": assets,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def main() -> int:
    _copy_inputs()
    manifest_path = _write_authorization_manifest()
    settings = get_settings()
    if settings.app_env != "development" or not settings.resolved_media_scope_code.startswith(
        "phase07-"
    ):
        raise SystemExit("Set the dedicated Phase 07 development environment first")
    engine = create_database_engine(settings)
    try:
        service = MediaImportService(settings, engine)
        batch = service.import_manifest(manifest_path, INPUT)
        asset_ids = {
            row.asset_id: str(row.media_id)
            for row in batch.results
            if row.status in {"IMPORTED", "DUPLICATE"} and row.media_id is not None
        }
        if set(asset_ids) != {
            "travel-a",
            "travel-b",
            "campus-c",
            "music-light",
            "music-calm",
            "travel-hoian",
            "campus-apsan-60s",
            "campus-commencement-60s",
        }:
            raise SystemExit(
                "Phase 07 manifest did not import every source: "
                + json.dumps(
                    [asdict(row) for row in batch.results],
                    default=str,
                    ensure_ascii=False,
                )
            )
        music_assets = []
        library = LIVE / "music"
        library.mkdir(parents=True, exist_ok=True)
        for music_id, filename, mood, bpm in (
            ("music-light", "music-light.mp4", ["LIGHT", "ENERGETIC", "TRAVEL"], 120),
            ("music-calm", "music-calm.mp4", ["CALM", "CINEMATIC", "CAMPUS"], 72),
        ):
            path = INPUT / filename
            library_path = library / filename
            if (
                not library_path.exists()
                or hashlib.sha256(library_path.read_bytes()).digest()
                != hashlib.sha256(path.read_bytes()).digest()
            ):
                shutil.copy2(path, library_path)
            music_assets.append(
                {
                    "music_id": music_id,
                    "asset_id": asset_ids[filename.removesuffix(".mp4")],
                    "duration_us": 60_000_000,
                    "mood": mood,
                    "tempo_bpm": bpm,
                    "beat_positions_us": [],
                    "file_path": f"music/{filename}",
                    "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "media_scope": settings.resolved_media_scope_code,
                    "audio_stream_index": 1,
                    "authorization_ref": f"phase07-project-generated:{music_id}:v1",
                    "authorization_version": 1,
                    "internal_use_authorized": True,
                    "derivative_authorized": True,
                    "export_authorized": True,
                    "withdrawn": False,
                    "license_id": "PROJECT_GENERATED_TEST_TONE_V1",
                    "source_url": None,
                    "attribution": "Generated locally with FFmpeg sine synthesis",
                }
            )
        music_manifest = LIVE / "storyopt-music-manifest.json"
        music_manifest.parent.mkdir(parents=True, exist_ok=True)
        music_manifest.write_text(
            json.dumps(
                {
                    "schema_version": "coframe.storyopt-music-manifest/v2",
                    "assets": music_assets,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        analysis_manifest = LIVE / "analysis-authorization.json"
        analysis_manifest.write_text(
            json.dumps(
                {
                    "schema_version": "coframe.analysis-authorization/v1",
                    "scope": settings.resolved_media_scope_code,
                    "grants": [
                        {
                            "asset_id": asset_ids[name],
                            "source_sha256": hashlib.sha256(
                                (
                                    INPUT
                                    / (
                                        f"{name}.mp4"
                                    )
                                ).read_bytes()
                            ).hexdigest(),
                            "reference": f"phase07-{name}",
                            "purposes": [
                                "ORIGINAL_READ",
                                "VISUAL_ANALYSIS",
                                "AUDIO_FEATURE",
                                "SEMANTIC_EMBEDDING",
                                "ASR_TRANSCRIPT",
                            ],
                            "expires_at": None,
                        }
                        for name in (
                            "travel-a",
                            "travel-b",
                            "campus-c",
                            "travel-hoian",
                            "campus-apsan-60s",
                            "campus-commencement-60s",
                        )
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        report = {
            "schema_version": "coframe.phase07-preparation/v1",
            "scope": settings.resolved_media_scope_code,
            "asset_ids": asset_ids,
            "authorization_manifest": str(manifest_path),
            "music_manifest": str(music_manifest),
            "analysis_manifest": str(analysis_manifest),
            "classification": "REAL_PUBLIC_ENGINEERING_DERIVATIVES_PLUS_GENERATED_TEST_AUDIO",
        }
        output = LIVE / "preparation.json"
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(report, ensure_ascii=False))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
