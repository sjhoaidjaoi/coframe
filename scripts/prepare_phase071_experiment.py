"""Prepare the Phase 07.1 public travel/campus and music experiment dataset."""

from __future__ import annotations

# ruff: noqa: S603
import hashlib
import json
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media.service import MediaImportService

RAW = PROJECT_ROOT / "datasets/shot_detection/supplemental_validation/raw"
INPUT = PROJECT_ROOT / ".tools/phase-07-1/input"
LIVE = PROJECT_ROOT / ".tools/phase-07-1/live"
MUSIC = PROJECT_ROOT / ".tools/phase-07-1/assets/music"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ffmpeg_clip(
    source: Path,
    target: Path,
    *,
    start: float,
    duration: float,
) -> None:
    if target.is_file() and target.stat().st_size:
        return
    command = [
        str(PROJECT_ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.6f}",
        "-i",
        str(source),
        "-t",
        f"{duration:.6f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-vf",
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1",
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(target),
    ]
    subprocess.run(command, check=True)


def main() -> int:
    INPUT.mkdir(parents=True, exist_ok=True)
    LIVE.mkdir(parents=True, exist_ok=True)
    for name, start, duration in (
        ("hoian-market-arrival", 0.0, 40.0),
        ("hoian-market-walk", 40.0, 40.0),
        ("hoian-market-food", 80.0, 40.0),
    ):
        ffmpeg_clip(
            RAW / "commons-hoian-market.webm",
            INPUT / f"{name}.mp4",
            start=start,
            duration=duration,
        )
    ffmpeg_clip(
        RAW / "usarmy-global-apsan-campus.webm",
        INPUT / "apsan-campus.mp4",
        start=0.0,
        duration=60.0,
    )
    ffmpeg_clip(
        RAW / "usnavy-umgc-commencement.webm",
        INPUT / "umgc-commencement.mp4",
        start=0.0,
        duration=60.0,
    )
    music_dir = INPUT / "music"
    music_dir.mkdir(exist_ok=True)
    live_music_dir = LIVE / "music"
    live_music_dir.mkdir(exist_ok=True)
    for name in ("music-light-v2.mp4", "music-calm-v2.mp4"):
        shutil.copy2(MUSIC / name, music_dir / name)
        shutil.copy2(MUSIC / name, live_music_dir / name)
    legacy = PROJECT_ROOT / ".tools/phase-07/input"
    for source_name, target_name in (
        ("travel-a.mp4", "legacy-travel-a.mp4"),
        ("travel-b.mp4", "legacy-travel-b.mp4"),
        ("campus-c.mp4", "legacy-campus-c.mp4"),
    ):
        shutil.copy2(legacy / source_name, INPUT / target_name)
    assets = [
        {
            "id": name,
            "path": f"{name}.mp4",
            "sample_class": "DERIVED",
            "device_id": "phase07-legacy-public",
            "original_status": "KNOWN_DERIVED",
            "derived_from": f"phase07-{name}",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "GRANTED",
                "public_display": "UNKNOWN",
                "public_dataset_distribution": "UNKNOWN",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Phase 07 owner-approved public engineering inventory",
            },
        }
        for name in (
            "legacy-travel-a",
            "legacy-travel-b",
            "legacy-campus-c",
        )
    ] + [
        {
            "id": "hoian-market-arrival",
            "path": "hoian-market-arrival.mp4",
            "sample_class": "DERIVED",
            "device_id": "phase071-public-hoian",
            "original_status": "KNOWN_DERIVED",
            "derived_from": "commons-hoian-market",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Poiana11 HoiAnMarket CC0; phase03115 license manifest",
            },
        },
        {
            "id": "hoian-market-walk",
            "path": "hoian-market-walk.mp4",
            "sample_class": "DERIVED",
            "device_id": "phase071-public-hoian",
            "original_status": "KNOWN_DERIVED",
            "derived_from": "commons-hoian-market",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Poiana11 HoiAnMarket CC0; phase03115 license manifest",
            },
        },
        {
            "id": "hoian-market-food",
            "path": "hoian-market-food.mp4",
            "sample_class": "DERIVED",
            "device_id": "phase071-public-hoian",
            "original_status": "KNOWN_DERIVED",
            "derived_from": "commons-hoian-market",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Poiana11 HoiAnMarket CC0; phase03115 license manifest",
            },
        },
        {
            "id": "apsan-campus",
            "path": "apsan-campus.mp4",
            "sample_class": "DERIVED",
            "device_id": "phase071-public-apsan",
            "original_status": "KNOWN_DERIVED",
            "derived_from": "usarmy-global-apsan-campus",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "U.S. Army Pfc. Donghyun Ko public domain",
            },
        },
        {
            "id": "umgc-commencement",
            "path": "umgc-commencement.mp4",
            "sample_class": "DERIVED",
            "device_id": "phase071-public-umgc",
            "original_status": "KNOWN_DERIVED",
            "derived_from": "usnavy-umgc-commencement",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "U.S. Navy AFN-T Senior Airman Alana Walker public domain",
            },
        },
        {
            "id": "music-light-v2",
            "path": "music/music-light-v2.mp4",
            "sample_class": "SYNTHETIC",
            "device_id": "phase071-project-owned",
            "original_status": "KNOWN_DERIVED",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Project-owned deterministic music composition",
            },
        },
        {
            "id": "music-calm-v2",
            "path": "music/music-calm-v2.mp4",
            "sample_class": "SYNTHETIC",
            "device_id": "phase071-project-owned",
            "original_status": "KNOWN_DERIVED",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "NOT_APPLICABLE",
                "public_display": "GRANTED",
                "public_dataset_distribution": "GRANTED",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Project-owned deterministic music composition",
            },
        },
    ]
    media_path = INPUT / "media-authorization.json"
    media_path.write_text(
        json.dumps(
            {
                "schema_version": "coframe.media-authorization/v1",
                "dataset_id": "phase071-quality-enhancement",
                "assets": assets,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    settings = get_settings()
    if settings.app_env != "development" or not settings.resolved_media_scope_code.startswith(
        "phase071-"
    ):
        raise SystemExit("Set the dedicated Phase 07.1 development environment first")
    engine = create_database_engine(settings)
    try:
        service = MediaImportService(settings, engine)
        batch = service.import_manifest(media_path, INPUT)
        asset_ids = {
            row.asset_id: str(row.media_id)
            for row in batch.results
            if row.status in {"IMPORTED", "DUPLICATE"} and row.media_id is not None
        }
        expected = {row["id"] for row in assets}
        if set(asset_ids) != expected:
            raise SystemExit(
                "Manifest import incomplete: "
                + json.dumps([asdict(row) for row in batch.results], default=str)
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
                            "source_sha256": sha256(INPUT / f"{name}.mp4"),
                            "reference": f"phase071-{name}",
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
                            "legacy-travel-a",
                            "legacy-travel-b",
                            "legacy-campus-c",
                            "hoian-market-arrival",
                            "hoian-market-walk",
                            "hoian-market-food",
                            "apsan-campus",
                            "umgc-commencement",
                        )
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        library = json.loads((MUSIC / "music-library.json").read_text(encoding="utf-8"))
        music_assets = []
        for row in library["assets"]:
            music_assets.append(
                {
                    "music_id": row["music_id"],
                    "asset_id": asset_ids[row["music_id"]],
                    "duration_us": row["duration_us"],
                    "mood": row["mood"],
                    "tempo_bpm": row["tempo_bpm"],
                    "beat_positions_us": row["beat_positions_us"],
                    "file_path": f"music/{row['file_path']}",
                    "file_sha256": row["file_sha256"],
                    "media_scope": settings.resolved_media_scope_code,
                    "audio_stream_index": 1,
                    "authorization_ref": row["authorization_ref"],
                    "authorization_version": row["authorization_version"],
                    "internal_use_authorized": row["internal_use_authorized"],
                    "derivative_authorized": row["derivative_authorized"],
                    "export_authorized": row["export_authorized"],
                    "withdrawn": row["withdrawn"],
                    "license_id": row["license_id"],
                    "source_url": None,
                    "attribution": row["attribution"],
                }
            )
        music_manifest = LIVE / "storyopt-music-manifest.json"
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
        preparation = {
            "schema_version": "coframe.phase071-preparation/v1",
            "scope": settings.resolved_media_scope_code,
            "asset_ids": asset_ids,
            "media_manifest": str(media_path),
            "analysis_manifest": str(analysis_manifest),
            "music_manifest": str(music_manifest),
            "classification": "SAME_SOURCE_PUBLIC_TRAVEL_WINDOWS_PLUS_PUBLIC_CAMPUS",
        }
        (LIVE / "preparation.json").write_text(
            json.dumps(preparation, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(preparation, ensure_ascii=False))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
