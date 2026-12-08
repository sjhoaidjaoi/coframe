"""Source-grouped train, validation, and blind-test partitioning."""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json
from coframe_evaluation.shot_dataset.models import (
    AnnotationRecord,
    DatasetAsset,
    DatasetManifest,
    DatasetStatistics,
    ProbeRecord,
    SplitAsset,
    SplitManifest,
    SyntheticManifest,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths

SPLIT_SEED = 20261203
TARGET_RATIOS = {
    "train": 0.60,
    "validation": 0.20,
    "blind_test": 0.20,
    "quarantine": 0.0,
}


def source_group(asset: DatasetAsset) -> str:
    """Return the conservative leakage-prevention group for an asset."""

    if asset.sample_class == "SYNTHETIC":
        return f"synthetic:{asset.source_work_id}"
    if asset.source_selector == "SELF_AUTHORIZED_ROOT":
        return f"owner-device:{asset.device_id or 'UNKNOWN'}"
    return f"source-work:{asset.source_work_id}"


def _durations(probes: list[ProbeRecord]) -> dict[str, int]:
    return {item.asset_id: item.duration_us or 0 for item in probes}


def _allocate_groups(
    assets: list[DatasetAsset],
    durations: dict[str, int],
    *,
    seed: int,
) -> dict[str, str]:
    del durations
    grouped: dict[str, list[DatasetAsset]] = defaultdict(list)
    for asset in assets:
        grouped[source_group(asset)].append(asset)
    total = sum(len(group) for group in grouped.values())
    target = {name: total * ratio for name, ratio in TARGET_RATIOS.items()}
    occupied = {name: 0 for name in TARGET_RATIOS}
    assignments: dict[str, str] = {}
    order = list(grouped)
    random.Random(seed).shuffle(order)  # noqa: S311
    order.sort(key=lambda group: -len(grouped[group]))
    for group in order:
        group_size = len(grouped[group])
        available = ["train", "validation", "blind_test"]
        choice = max(
            available,
            key=lambda name: (
                (target[name] - occupied[name]) / max(target[name], 1.0),
                -occupied[name],
                -available.index(name),
            ),
        )
        assignments[group] = choice
        occupied[choice] += group_size
    return assignments


def build_split(
    paths: DatasetPaths,
    *,
    seed: int = SPLIT_SEED,
) -> SplitManifest:
    paths.ensure()
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    probes = [
        ProbeRecord.model_validate(row)
        for row in read_jsonl(paths.metadata / "probe_results.jsonl")
    ]
    durations = _durations(probes)
    for asset in manifest.assets:
        durations.setdefault(asset.asset_id, 1)
    assignments = _allocate_groups(manifest.assets, durations, seed=seed)
    split_assets = [
        SplitAsset(
            asset_id=asset.asset_id,
            source_work_id=asset.source_work_id,
            source_group=source_group(asset),
            sha256=asset.sha256,
            split=assignments[source_group(asset)],  # type: ignore[arg-type]
            sample_class=asset.sample_class,
        )
        for asset in manifest.assets
    ]
    split_assets.sort(key=lambda item: (item.split, item.source_group, item.asset_id))
    split_manifest = SplitManifest(
        schema_version="coframe.shot-split/v1",
        dataset_version=manifest.dataset_version,
        frozen_at_utc=datetime.now(UTC),
        random_seed=seed,
        target_ratios=TARGET_RATIOS,
        assets=split_assets,
    )
    write_json(paths.splits / "split_manifest.json", split_manifest.model_dump(mode="json"))
    leakage = check_leakage(split_manifest, manifest)
    write_json(paths.splits / "leakage_check.json", leakage)
    if leakage["status"] != "PASS":
        raise RuntimeError("Dataset split leakage check failed")
    return split_manifest


def check_leakage(
    split_manifest: SplitManifest,
    dataset_manifest: DatasetManifest,
) -> dict[str, object]:
    split_by_id = {asset.asset_id: asset for asset in split_manifest.assets}
    violations: list[dict[str, object]] = []
    groups_to_splits: dict[str, set[str]] = defaultdict(set)
    hashes_to_splits: dict[str, set[str]] = defaultdict(set)
    for asset in split_manifest.assets:
        groups_to_splits[asset.source_group].add(asset.split)
        hashes_to_splits[asset.sha256].add(asset.split)
    for group, splits in sorted(groups_to_splits.items()):
        if len(splits) > 1:
            violations.append(
                {
                    "type": "SOURCE_GROUP_ACROSS_SPLITS",
                    "source_group": group,
                    "splits": sorted(splits),
                }
            )
    for digest, splits in sorted(hashes_to_splits.items()):
        if len(splits) > 1:
            violations.append(
                {
                    "type": "IDENTICAL_FILE_ACROSS_SPLITS",
                    "sha256": digest,
                    "splits": sorted(splits),
                }
            )
    manifest_by_id = {asset.asset_id: asset for asset in dataset_manifest.assets}
    for asset in split_manifest.assets:
        original = manifest_by_id.get(asset.asset_id)
        if original is None:
            violations.append({"type": "ASSET_MISSING_FROM_DATASET", "asset_id": asset.asset_id})
            continue
        if original.derived_from:
            parent = split_by_id.get(original.derived_from)
            if parent is not None and parent.split != asset.split:
                violations.append(
                    {
                        "type": "DERIVED_PARENT_ACROSS_SPLITS",
                        "asset_id": asset.asset_id,
                        "parent_asset_id": parent.asset_id,
                    }
                )
    return {
        "schema_version": "coframe.shot-leakage-check/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS" if not violations else "FAIL",
        "checked_assets": len(split_manifest.assets),
        "checked_source_groups": len(groups_to_splits),
        "checked_sha256": len(hashes_to_splits),
        "violations": violations,
        "rules": [
            "Every source group occurs in exactly one split.",
            "Every exact SHA-256 occurs in exactly one split.",
            "A known derived asset and its parent remain in one split.",
        ],
    }


def _annotation_rows(path: Path) -> list[AnnotationRecord]:
    return [AnnotationRecord.model_validate(row) for row in read_jsonl(path)]


def build_statistics(
    paths: DatasetPaths,
    split_manifest: SplitManifest,
) -> DatasetStatistics:
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    probes = {
        record.asset_id: record
        for record in (
            ProbeRecord.model_validate(row)
            for row in read_jsonl(paths.metadata / "probe_results.jsonl")
        )
    }
    synthetic_manifest = SyntheticManifest.model_validate(
        read_json(paths.metadata / "synthetic_manifest.json")
    )
    pending_path = paths.metadata / "pending_license_review.json"
    pending_items = read_json(pending_path).get("items", []) if pending_path.exists() else []
    if not isinstance(pending_items, list):
        raise ValueError("Pending license review has no items list")
    real_assets = [asset for asset in manifest.assets if asset.sample_class != "SYNTHETIC"]
    public_assets = [
        asset
        for asset in real_assets
        if asset.sample_class in {"PUBLIC_REAL", "PUBLIC_ANIMATION", "PUBLIC_VISUALIZATION"}
    ]
    self_assets = [asset for asset in real_assets if asset.sample_class == "AUTHORIZED_REAL"]
    real_source_groups = {source_group(asset) for asset in real_assets}
    annotation_paths = [
        paths.annotations / "development_labels.jsonl",
        paths.blind_labels / "real_blind_labels.jsonl",
        paths.annotations / "arbitration.jsonl",
    ]
    annotation_rows = [
        row
        for path in annotation_paths
        for row in _annotation_rows(path)
        if row.annotation_status == "COMPLETE"
    ]
    hard_cuts = sum(
        1
        for row in annotation_rows
        if row.boundary_type == "HARD_CUT" and not row.asset_id.startswith("syn-")
    )
    gradual = sum(
        1
        for row in annotation_rows
        if row.boundary_type in {"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"}
        and not row.asset_id.startswith("syn-")
    )
    hard_negatives = sum(
        1
        for row in annotation_rows
        if row.boundary_type
        in {
            "FLASH_NEGATIVE",
            "MOTION_NEGATIVE",
            "OCCLUSION_NEGATIVE",
            "EXPOSURE_NEGATIVE",
            "CONTINUOUS",
        }
        and not row.asset_id.startswith("syn-")
    )
    synthetic_hard = sum(
        1
        for record in synthetic_manifest.records
        for event in record.events
        if event.boundary_type == "HARD_CUT"
    )
    synthetic_gradual = sum(
        1
        for record in synthetic_manifest.records
        for event in record.events
        if event.boundary_type in {"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"}
    )
    gaps: list[str] = []
    if len(real_assets) < 15:
        gaps.append("REAL_ASSET_COUNT_BELOW_15")
    if len(real_source_groups) < 10:
        gaps.append("INDEPENDENT_REAL_SOURCES_BELOW_10")
    if hard_cuts < 100:
        gaps.append(f"REAL_HARD_CUT_ANNOTATIONS_PARTIAL_{hard_cuts}_OF_100")
    if gradual < 30:
        gaps.append(f"REAL_GRADUAL_ANNOTATIONS_PARTIAL_{gradual}_OF_30")
    if hard_negatives < 60:
        gaps.append(f"REAL_HARD_NEGATIVE_WINDOWS_PARTIAL_{hard_negatives}_OF_60")
    status = "PARTIAL" if gaps else "MET"
    statistics = DatasetStatistics(
        schema_version="coframe.shot-dataset-statistics/v1",
        dataset_version=manifest.dataset_version,
        generated_at_utc=datetime.now(UTC),
        real_assets=len(real_assets),
        public_assets=len(public_assets),
        authorized_self_assets=len(self_assets),
        independent_real_sources=len(real_source_groups),
        synthetic_assets=len(synthetic_manifest.records),
        real_duration_us=sum(
            probes[asset.asset_id].duration_us or 0
            for asset in real_assets
            if asset.asset_id in probes
        ),
        synthetic_duration_us=sum(
            round(record.duration_pts * record.time_base.num / record.time_base.den * 1_000_000)
            for record in synthetic_manifest.records
        ),
        vfr_assets=sum(
            1
            for asset in real_assets
            if asset.asset_id in probes and probes[asset.asset_id].timing.cadence == "VFR"
        ),
        portrait_assets=sum(
            1
            for asset in real_assets
            if asset.asset_id in probes
            and probes[asset.asset_id].display_height > probes[asset.asset_id].display_width
        ),
        audio_assets=sum(
            1
            for asset in real_assets
            if asset.asset_id in probes and probes[asset.asset_id].audio_stream_count > 0
        ),
        real_hard_cuts_annotated=hard_cuts,
        real_gradual_intervals_annotated=gradual,
        real_hard_negative_windows_annotated=hard_negatives,
        synthetic_hard_cuts=synthetic_hard,
        synthetic_gradual_intervals=synthetic_gradual,
        rights_status_counts={
            "ACCEPTED": len(manifest.assets),
            "PENDING_REVIEW": sum(
                1
                for item in pending_items
                if isinstance(item, dict) and item.get("status") == "PENDING_REVIEW"
            ),
            "REJECTED": sum(
                1
                for item in pending_items
                if isinstance(item, dict) and item.get("status") == "REJECTED"
            ),
        },
        target_status=status,  # type: ignore[arg-type]
        target_gaps=gaps,
    )
    write_json(
        paths.splits / "dataset_statistics.json",
        statistics.model_dump(mode="json"),
    )
    return statistics
