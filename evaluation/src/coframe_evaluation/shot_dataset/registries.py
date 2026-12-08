"""License, source, and pending-review registry generation."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from coframe_evaluation.shot_dataset.discovery import DATASET_VERSION
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.models import (
    DatasetAsset,
    DatasetManifest,
    LicenseRegistry,
    LicenseRegistryRecord,
    PendingLicenseReview,
    PublicSourceConfig,
    SourceRegistry,
    SourceRegistryRecord,
)
from coframe_evaluation.shot_dataset.paths import (
    PUBLIC_SOURCE_CANDIDATES,
    DatasetPaths,
)


def build_registries(paths: DatasetPaths) -> dict[str, object]:
    paths.ensure()
    now = datetime.now(UTC)
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    public_config = PublicSourceConfig.model_validate(
        read_json(paths.repo_root / PUBLIC_SOURCE_CANDIDATES)
    )
    reviewed_at = {source.asset_id: source.reviewed_at_utc for source in public_config.sources}
    license_records = [
        LicenseRegistryRecord(
            asset_id=asset.asset_id,
            source_work_id=asset.source_work_id,
            title=asset.title,
            author=asset.author,
            source_page_url=asset.source_page_url,
            license=asset.license,
            license_url=asset.license_url,
            attribution=asset.attribution,
            rights_status=asset.rights_status,
            review_notes=asset.rights_notes,
            reviewed_at_utc=reviewed_at.get(asset.asset_id, manifest.generated_at_utc),
        )
        for asset in manifest.assets
    ]
    license_registry = LicenseRegistry(
        schema_version="coframe.shot-license-registry/v1",
        dataset_version=DATASET_VERSION,
        generated_at_utc=now,
        records=license_records,
    )
    write_json(
        paths.metadata / "license_registry.json",
        license_registry.model_dump(mode="json"),
    )

    grouped: dict[str, list[DatasetAsset]] = defaultdict(list)
    for asset in manifest.assets:
        grouped[asset.source_work_id].append(asset)
    sources: list[SourceRegistryRecord] = []
    for source_work_id, assets in sorted(grouped.items()):
        first = assets[0]
        sources.append(
            SourceRegistryRecord(
                source_work_id=source_work_id,
                title=first.title,
                author=first.author,
                source_site=_source_site(first.source_page_url, first.sample_class),
                source_page_url=first.source_page_url,
                license=first.license,
                rights_status=first.rights_status,
                asset_ids=sorted(asset.asset_id for asset in assets),
                original_source_group=source_work_id,
            )
        )
    source_registry = SourceRegistry(
        schema_version="coframe.shot-source-registry/v1",
        generated_at_utc=now,
        sources=sources,
    )
    write_json(
        paths.metadata / "source_registry.json",
        source_registry.model_dump(mode="json"),
    )

    pending_items: list[dict[str, object]] = []
    for source in public_config.sources:
        if source.rights_status != "ACCEPTED":
            pending_items.append(
                {
                    "candidate_id": source.asset_id,
                    "title": source.title,
                    "author": source.author,
                    "source_page_url": source.source_page_url,
                    "license": source.license,
                    "status": source.rights_status,
                    "reason": "; ".join(source.rights_notes),
                    "download_performed": False,
                }
            )
    pending_items.extend(_GOVERNANCE_CANDIDATES)
    pending = PendingLicenseReview(
        schema_version="coframe.shot-pending-license-review/v1",
        generated_at_utc=now,
        items=pending_items,
    )
    write_json(
        paths.metadata / "pending_license_review.json",
        pending.model_dump(mode="json"),
    )
    counts = {
        status: sum(1 for record in license_records if record.rights_status == status)
        for status in ("ACCEPTED", "PENDING_REVIEW", "REJECTED")
    }
    summary = {
        "schema_version": "coframe.shot-registry-summary/v1",
        "generated_at_utc": now.isoformat(),
        "accepted": counts["ACCEPTED"],
        "pending_review": counts["PENDING_REVIEW"]
        + sum(1 for item in pending_items if item.get("status") == "PENDING_REVIEW"),
        "rejected": counts["REJECTED"]
        + sum(1 for item in pending_items if item.get("status") == "REJECTED"),
        "license_records": len(license_records),
        "source_works": len(sources),
    }
    write_json(paths.metadata / "registry_summary.json", summary)
    return summary


def _source_site(source_page_url: str, sample_class: str) -> str:
    if source_page_url.startswith("https://commons.wikimedia.org/"):
        return "Wikimedia Commons"
    if source_page_url.startswith("https://mango.blender.org/"):
        return "Blender Open Movies"
    if source_page_url.startswith("owner://"):
        return "CoFrame owner authorization"
    if source_page_url.startswith("generator://"):
        return "CoFrame synthetic generator"
    if sample_class in {"PUBLIC_REAL", "PUBLIC_ANIMATION", "PUBLIC_VISUALIZATION"}:
        return "Previously reviewed public source"
    return "Local controlled source"


_GOVERNANCE_CANDIDATES: list[dict[str, object]] = [
    {
        "candidate_id": "dataset-shot-autoshot",
        "title": "SHOT dataset distributed with AutoShot",
        "author": "AutoShot/SHOT dataset authors",
        "source_page_url": "https://github.com/wentaozhu/AutoShot",
        "license": "Repository reports MIT; per-video rights not stated",
        "status": "PENDING_REVIEW",
        "reason": (
            "The MIT repository license cannot be assumed to cover short videos collected "
            "from third-party social platforms. No video is downloaded into the formal dataset."
        ),
        "download_performed": False,
    },
    {
        "candidate_id": "dataset-clipshots",
        "title": "ClipShots dataset",
        "author": "ClipShots dataset authors",
        "source_page_url": "https://github.com/Tangshitao/ClipShots",
        "license": "Repository reports MIT; original YouTube/Weibo media rights not stated",
        "status": "PENDING_REVIEW",
        "reason": (
            "The repository does not establish a downloadable per-video license chain. "
            "Only aggregate metadata may inform the protocol; formal media use is blocked."
        ),
        "download_performed": False,
    },
    {
        "candidate_id": "dataset-bbc-planet-earth",
        "title": "BBC Planet Earth shot-boundary research benchmark",
        "author": "BBC and research benchmark authors",
        "source_page_url": "https://arxiv.org/abs/2109.01057",
        "license": "Broadcast material; no open media grant identified",
        "status": "REJECTED",
        "reason": (
            "No lawful public download or per-file research grant was identified. "
            "The benchmark is cited for design context only and is not ingested."
        ),
        "download_performed": False,
    },
    {
        "candidate_id": "dataset-commons-waseda-graduation",
        "title": "Doage - Waseda Graduation - 2015 3 25",
        "author": "Nesnad",
        "source_page_url": "https://commons.wikimedia.org/wiki/File:Doage_-_Waseda_Graduation_-_2015_3_25.webm",
        "license": "CC BY 4.0 with personality-rights notice",
        "status": "PENDING_REVIEW",
        "reason": (
            "Copyright is clear, but the file page flags personality rights. "
            "It remains outside the formal dataset pending a privacy review."
        ),
        "download_performed": False,
    },
    {
        "candidate_id": "dataset-vta-night-rail",
        "title": "VTA light rail pulling into Hamilton station",
        "author": "Grendelkhan",
        "source_page_url": "https://commons.wikimedia.org/wiki/File:VTA_light_rail_pulling_into_Hamilton_station.webm",
        "license": "CC BY-SA 4.0",
        "status": "PENDING_REVIEW",
        "reason": (
            "Share-alike and derivative redistribution obligations require an explicit "
            "project decision before this media can enter the formal dataset."
        ),
        "download_performed": False,
    },
]
