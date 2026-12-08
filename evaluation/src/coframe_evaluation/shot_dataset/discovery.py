"""Read-only discovery of previously authorized media and public sources."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.models import (
    DatasetAsset,
    DatasetManifest,
    PublicSource,
    PublicSourceConfig,
)
from coframe_evaluation.shot_dataset.paths import (
    PUBLIC_EXISTING_ROOT,
    PUBLIC_INVENTORY,
    PUBLIC_SOURCE_CANDIDATES,
    SELF_AUTH_MANIFEST,
    SELF_AUTHORIZED_ROOT,
    SELF_IMPORT_EVIDENCE,
    DatasetPaths,
)
from coframe_evaluation.shot_dataset.toolchain import sha256_file

DATASET_VERSION = "phase-03-1-0-20261203"

_EXISTING_PUBLIC_CLASSES: dict[str, str] = {
    "PUB-BBB-1080P-10S": "PUBLIC_ANIMATION",
    "PUB-SINTEL-TRAILER-1080P": "PUBLIC_ANIMATION",
    "PUB-NASA-OZONE-VERTICAL": "PUBLIC_VISUALIZATION",
    "PUB-NASA-NO-AUDIO": "PUBLIC_VISUALIZATION",
    "PUB-NASA-LONG": "PUBLIC_REAL",
    "PUB-COMMONS-HDR-PQ": "PUBLIC_REAL",
}

_NEW_PUBLIC_CLASSES: dict[str, str] = {
    "tears-of-steel-720p": "PUBLIC_ANIMATION",
}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _load_public_config(repo_root: Path) -> PublicSourceConfig:
    return PublicSourceConfig.model_validate(read_json(repo_root / PUBLIC_SOURCE_CANDIDATES))


def _existing_public_assets(
    repo_root: Path,
    *,
    acquired_at: datetime,
) -> tuple[list[DatasetAsset], list[dict[str, object]]]:
    inventory = read_json(repo_root / PUBLIC_INVENTORY)
    sources = inventory.get("sources")
    if not isinstance(sources, dict):
        raise ValueError("Existing public inventory has no sources mapping")
    assets: list[DatasetAsset] = []
    excluded: list[dict[str, object]] = []
    for filename, raw in sorted(sources.items()):
        if not isinstance(raw, dict):
            raise ValueError("Existing public inventory source is not an object")
        source_id = str(raw.get("id", ""))
        license_name = str(raw.get("license", ""))
        if license_name not in {"CC0", "Public domain", "CC BY 2.0", "CC BY 3.0", "CC BY 4.0"}:
            excluded.append(
                {
                    "asset_id": source_id,
                    "reason": f"License requires review: {license_name}",
                }
            )
            continue
        path = repo_root / PUBLIC_EXISTING_ROOT / filename
        if not path.is_file():
            excluded.append(
                {
                    "asset_id": source_id,
                    "reason": "Previously acquired public original is no longer present",
                }
            )
            continue
        expected_sha = str(raw.get("actual_sha256", ""))
        expected_size = int(raw.get("actual_size_bytes", 0))
        actual_size = path.stat().st_size
        if expected_size and actual_size != expected_size:
            excluded.append(
                {
                    "asset_id": source_id,
                    "reason": "Existing public original size differs from inventory",
                }
            )
            continue
        sample_class = _EXISTING_PUBLIC_CLASSES.get(source_id)
        if sample_class is None:
            excluded.append(
                {
                    "asset_id": source_id,
                    "reason": "Source class needs a manual content review",
                }
            )
            continue
        assets.append(
            DatasetAsset(
                asset_id=source_id.lower(),
                source_work_id=f"source-work:{source_id.lower()}",
                title=str(raw.get("work_page") or source_id),
                author=str(raw.get("author") or "UNKNOWN"),
                source_page_url=str(raw.get("work_page") or ""),
                download_url=str(raw.get("download_url") or ""),
                license=license_name,
                license_url=str(raw.get("license_url") or raw.get("work_page") or ""),
                attribution=str(raw.get("author") or "No attribution required"),
                acquisition_time_utc=_parse_datetime(raw.get("acquired_at"), fallback=acquired_at),
                original_filename=str(raw.get("original_filename") or filename),
                relative_path=filename,
                file_size=actual_size,
                sha256=expected_sha if len(expected_sha) == 64 else sha256_file(path),
                download_status="EXISTING",
                rights_status="ACCEPTED",
                sample_class=sample_class,  # type: ignore[arg-type]
                original_status="EXTERNAL_ORIGINAL",
                source_selector="PUBLIC_EXISTING_ROOT",
                content_tags=["already-authorized-public", "phase-02-reuse"],
                rights_notes=[
                    "Reused from the independently reviewed Phase 02.4 public inventory.",
                    "No additional download was performed.",
                ],
            )
        )
    return assets, excluded


def _parse_datetime(value: object, *, fallback: datetime) -> datetime:
    if not isinstance(value, str) or not value:
        return fallback
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return fallback
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _self_assets(
    repo_root: Path,
    *,
    acquired_at: datetime,
) -> tuple[list[DatasetAsset], list[dict[str, object]], list[dict[str, object]]]:
    authorization = read_json(repo_root / SELF_AUTH_MANIFEST)
    import_evidence = read_json(repo_root / SELF_IMPORT_EVIDENCE)
    source_rows = import_evidence.get("source_before")
    if not isinstance(source_rows, dict):
        raise ValueError("Phase 02 import evidence has no source_before mapping")
    auth_rows = authorization.get("assets")
    if not isinstance(auth_rows, list):
        raise ValueError("Phase 02 authorization manifest has no assets")
    by_id = {str(row["id"]): row for row in auth_rows if isinstance(row, dict) and "id" in row}
    by_sha: dict[str, list[str]] = defaultdict(list)
    for asset_id, metadata in source_rows.items():
        if isinstance(metadata, dict) and isinstance(metadata.get("sha256"), str):
            by_sha[str(metadata["sha256"])].append(str(asset_id))

    assets: list[DatasetAsset] = []
    pending: list[dict[str, object]] = []
    excluded: list[dict[str, object]] = []
    for digest, aliases in sorted(by_sha.items()):
        primary_id = sorted(
            aliases,
            key=lambda item: (item.startswith("duplicate-"), item),
        )[0]
        auth = by_id.get(primary_id)
        if auth is None:
            excluded.append({"asset_id": primary_id, "reason": "Authorization entry missing"})
            continue
        auth_values = auth.get("authorization", {})
        original_status = str(auth.get("original_status", "UNKNOWN"))
        if (
            not isinstance(auth_values, dict)
            or auth_values.get("internal_use_authorized") is not True
            or auth_values.get("photographer_authorization") != "GRANTED"
            or auth_values.get("participant_consent") != "GRANTED"
        ):
            excluded.append(
                {
                    "asset_id": primary_id,
                    "reason": "Current owner authorization is incomplete",
                }
            )
            continue
        if original_status != "OWNER_CONFIRMED_ORIGINAL":
            pending.append(
                {
                    "asset_id": primary_id,
                    "source_work_id": f"owner-source:{primary_id}",
                    "reason": "UNVERIFIED_ORIGINAL",
                    "rights_status": "ACCEPTED",
                    "dataset_inclusion": "EXCLUDED_BEFORE_CONTENT_READ",
                }
            )
            continue
        relative = Path(digest[:2]) / digest[2:4] / f"{digest}.mp4"
        path = repo_root / SELF_AUTHORIZED_ROOT / relative
        if not path.is_file():
            excluded.append(
                {
                    "asset_id": primary_id,
                    "reason": "Owner-confirmed original object is missing",
                }
            )
            continue
        expected_size = int(source_rows[primary_id].get("size_bytes", 0))
        if expected_size and path.stat().st_size != expected_size:
            excluded.append(
                {
                    "asset_id": primary_id,
                    "reason": "Owner-confirmed original size differs from Phase 02 evidence",
                }
            )
            continue
        device_id = str(auth.get("device_id") or "")
        if not device_id:
            excluded.append(
                {
                    "asset_id": primary_id,
                    "reason": "Owner-confirmed original has no anonymous device ID",
                }
            )
            continue
        assets.append(
            DatasetAsset(
                asset_id=primary_id,
                source_work_id=f"owner-source:{primary_id}",
                title=f"Authorized phone capture {primary_id}",
                author="CoFrame owner-confirmed contributor",
                source_page_url=f"owner://phase-02-authorization/{primary_id}",
                download_url=None,
                license="OWNER_INTERNAL_RESEARCH_AUTHORIZATION",
                license_url=f"owner://phase-02-authorization/{primary_id}",
                attribution="Internal research only; do not redistribute",
                acquisition_time_utc=acquired_at,
                original_filename=f"{primary_id}.mp4",
                relative_path=relative.as_posix(),
                file_size=path.stat().st_size,
                sha256=digest,
                download_status="EXISTING",
                rights_status="ACCEPTED",
                sample_class="AUTHORIZED_REAL",
                original_status="OWNER_CONFIRMED_ORIGINAL",
                source_selector="SELF_AUTHORIZED_ROOT",
                device_id=device_id,
                alias_count=len(aliases),
                content_tags=["owner-confirmed-original", "internal-only"],
                rights_notes=[
                    "Internal development, testing, and algorithm validation only.",
                    "Source content paths remain outside tracked files.",
                ],
            )
        )
    return assets, pending, excluded


def _new_public_assets(
    config: PublicSourceConfig,
    paths: DatasetPaths,
) -> list[PublicSource]:
    return [source for source in config.sources if source.rights_status == "ACCEPTED"]


def discover(
    paths: DatasetPaths,
    *,
    write_outputs: bool = True,
) -> tuple[DatasetManifest, dict[str, object]]:
    paths.ensure()
    now = _utc_now()
    public_config = _load_public_config(paths.repo_root)
    existing_public, public_excluded = _existing_public_assets(
        paths.repo_root,
        acquired_at=now,
    )
    self_assets, self_pending, self_excluded = _self_assets(
        paths.repo_root,
        acquired_at=now,
    )
    candidate_sources = _new_public_assets(public_config, paths)

    assets = sorted(
        [*existing_public, *self_assets],
        key=lambda item: (item.sample_class, item.asset_id),
    )
    manifest = DatasetManifest(
        schema_version="coframe.shot-dataset-manifest/v1",
        dataset_version=DATASET_VERSION,
        generated_at_utc=now,
        assets=assets,
    )
    pending_sources = [
        source.model_dump(mode="json")
        for source in public_config.sources
        if source.rights_status != "ACCEPTED"
    ]
    report: dict[str, object] = {
        "schema_version": "coframe.shot-dataset-discovery/v1",
        "generated_at_utc": now.isoformat(),
        "dataset_version": DATASET_VERSION,
        "existing_public_assets": len(existing_public),
        "owner_confirmed_original_assets": len(self_assets),
        "public_candidates_configured": len(public_config.sources),
        "public_candidates_accepted_for_download": len(candidate_sources),
        "public_candidates_pending": pending_sources,
        "owner_source_pending_review": self_pending,
        "excluded": [*public_excluded, *self_excluded],
        "content_reads_before_authorization": 0,
        "new_downloads_started": 0,
    }
    if write_outputs:
        write_json(paths.manifest, manifest.model_dump(mode="json"))
        write_json(paths.metadata / "discovery_report.json", report)
    return manifest, report
