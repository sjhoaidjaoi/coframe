"""Load the owner-authorized Phase 03.1 public sample for CoKey."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast

from coframe_evaluation.shot_baselines.supplemental import (
    SupplementalAsset,
    SupplementalDataset,
    SupplementalIndex,
    SupplementalSummary,
)
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from cokey import CokeyShot
from cokey.contracts import UncertaintyFlag

CANDIDATE_KEYS = (
    "fireworks-original",
    "iisc",
    "chapel-official-derivative",
    "worsleys-official-derivative",
    "italy-official-derivative",
    "boat-trip",
    "india-waterfall",
)


@dataclass(frozen=True, slots=True)
class CokeyAsset:
    asset: SupplementalAsset
    source_group: str
    license: str
    license_url: str | None
    source_page: str
    origin_batch: str


def _candidate_asset(key: str, validation: dict[str, Any]) -> CokeyAsset:
    version = validation["candidate_metadata"]["versions"][key]
    if version.get("status") != "ISOLATED_INSPECTION_PASS":
        raise ValueError(f"Candidate {key} did not pass isolated inspection")
    if version.get("candidate_disposition") != "PROVISIONAL_READY_FOR_CUSTODIAN_REVIEW":
        raise ValueError(f"Candidate {key} is not in the ready subset")
    media_path = ROOT / version["media_path"]
    index_path = ROOT / version["index_path"]
    rows = [
        json.loads(line)
        for line in index_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    first = rows[0]
    asset_id = str(first["asset_id"])
    summary = SupplementalSummary(
        asset_id=asset_id,
        source_sha256=str(version["sha256"]),
        stream_index=int(first["stream_index"]),
        frame_count=len(rows),
        first_pts=int(first["pts"]),
        last_pts=int(rows[-1]["pts"]),
        time_base_num=int(first["time_base_num"]),
        time_base_den=int(first["time_base_den"]),
        index_sha256=str(version["index_sha256"]),
    )
    return CokeyAsset(
        asset=SupplementalAsset(
            asset_id=asset_id,
            path=media_path,
            index=SupplementalIndex(index_path, summary),
            synthetic=True,
        ),
        source_group=str(version["group_id"]),
        license=str(version["license"]),
        license_url=version.get("license_url"),
        source_page=str(version["source_page"]),
        origin_batch="GT-02_CANDIDATE_QUARANTINE",
    )


def authorized_assets() -> list[CokeyAsset]:
    supplemental = SupplementalDataset(ROOT)
    assets = [
        CokeyAsset(
            asset=supplemental.open_asset(asset_id, "supplemental_validation"),
            source_group=str(supplemental.assets[asset_id]["source_group"]),
            license=str(supplemental.assets[asset_id]["license"]),
            license_url=None,
            source_page=str(supplemental.sources[asset_id]["source_url"]),
            origin_batch="PHASE_03_1_1_5_SUPPLEMENTAL_VALIDATION",
        )
        for asset_id in supplemental.select("supplemental_validation")
    ]
    validation = json.loads(
        (ROOT / "docs/acceptance/phase-03-1-gt-02-dataset-validation.json").read_text(
            encoding="utf-8"
        )
    )
    assets.extend(_candidate_asset(key, validation) for key in CANDIDATE_KEYS)
    groups = [item.source_group for item in assets]
    hashes = [item.asset.index.summary.source_sha256 for item in assets]
    if len(groups) != len(set(groups)) or len(hashes) != len(set(hashes)):
        raise ValueError("CoKey sample requires independent source groups and unique media")
    return assets


def engineering_results() -> dict[str, Any]:
    path = ROOT / ".tools/phase-03-1-final-engineering/engineering-results.json"
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def cokey_shots(
    asset_id: str,
    results: dict[str, Any],
    *,
    boundary_guard_ms: int,
) -> list[CokeyShot]:
    asset = next(item for item in results["assets"] if item["asset_id"] == asset_id)
    uncertain_events = [
        event for event in asset["primary_events"] if event["category"] == "UNCERTAIN"
    ]
    rows = []
    for interval in asset["shot_intervals"]:
        duration = interval["end_relative_us"] - interval["start_relative_us"]
        flags: list[UncertaintyFlag] = []
        if interval["segment_type"] == "TRANSITION":
            flags.append("TRANSITION_INTERVAL")
        if duration < 100_000:
            flags.append("SHORT_INTERVAL")
        start_us = int(interval["start_relative_us"])
        end_us = int(interval["end_relative_us"])
        guard_us = boundary_guard_ms * 1_000
        if any(
            start_us - guard_us <= int(event["relative_time_us"]) <= end_us + guard_us
            for event in uncertain_events
        ):
            flags.append("UPSTREAM_UNCERTAIN_NEAR_BOUNDARY")
        rows.append(
            CokeyShot(
                interval_id=interval["interval_id"],
                asset_id=interval["asset_id"],
                source_sha256=interval["source_sha256"],
                source_stream_index=interval["source_stream_index"],
                detector_version=interval["detector_version"],
                detector_config_sha256=interval["config_sha256"],
                interval_kind=interval["segment_type"],
                transition_type=interval["transition_type"],
                start_frame_index=interval["start_frame_index"],
                end_frame_index_exclusive=interval["end_frame_index_exclusive"],
                start_pts=interval["start_pts"],
                end_pts=interval["end_pts"],
                time_base_num=interval["time_base_num"],
                time_base_den=interval["time_base_den"],
                start_relative_time_us=interval["start_relative_us"],
                end_relative_time_us=interval["end_relative_us"],
                uncertainty_flags=tuple(dict.fromkeys(flags)),
            )
        )
    return rows


def asset_manifest(assets: list[CokeyAsset]) -> list[dict[str, Any]]:
    return [
        {
            "asset_id": item.asset.asset_id,
            "source_group": item.source_group,
            "media_path": item.asset.path.relative_to(ROOT).as_posix(),
            "frame_index_path": item.asset.index.path.relative_to(ROOT).as_posix(),
            "source_sha256": item.asset.index.summary.source_sha256,
            "frame_index_sha256": sha256_file(item.asset.index.path),
            "license": item.license,
            "license_url": item.license_url,
            "source_page": item.source_page,
            "origin_batch": item.origin_batch,
        }
        for item in assets
    ]
