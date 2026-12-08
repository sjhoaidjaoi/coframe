"""Integrity and isolation tests for the Phase 03.1.1.5 validation corpus."""

from __future__ import annotations

import json
from pathlib import Path

from coframe_evaluation.shot_baselines.supplemental import (
    SupplementalDataset,
)
from coframe_evaluation.shot_baselines.supplemental_scoring import read_reference_rows

ROOT = Path(__file__).resolve().parents[1]


def _dataset() -> SupplementalDataset:
    return SupplementalDataset(ROOT)


def _frozen_references():
    return read_reference_rows(_dataset().root / "ground_truth_manifest.jsonl")


def test_manifest_targets_and_separate_partitions():
    dataset = _dataset()
    assert len(dataset.select("supplemental_validation")) == 10
    assert len(dataset.select("synthetic_validation")) == 8
    partition_rows = [
        json.loads(line)
        for line in (ROOT / "datasets/shot_detection/supplemental_validation/asset_manifest.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert {row["partition"] for row in partition_rows} == {
        "supplemental_validation",
        "synthetic_validation",
    }
    assert len({row["source_group"] for row in partition_rows}) == len(partition_rows)


def test_real_and_synthetic_coverage_targets():
    references = _frozen_references()
    real_cuts = [
        row
        for row in references
        if row["dataset_partition"] == "supplemental_validation"
        and row["boundary_type"] == "HARD_CUT"
    ]
    negative_windows = [
        row
        for row in references
        if row["dataset_partition"] == "supplemental_validation"
        and row["boundary_type"] in {"CONTINUOUS", "MOTION_NEGATIVE"}
    ]
    synthetic_cuts = [
        row
        for row in references
        if row["dataset_partition"] == "synthetic_validation" and row["boundary_type"] == "HARD_CUT"
    ]
    assert len(real_cuts) == 30
    assert len(negative_windows) == 30
    assert len(synthetic_cuts) == 9
    assert {row["annotation_source"] for row in real_cuts} == {"AI_ASSISTED_PROVISIONAL"}
    assert {row["annotation_source"] for row in synthetic_cuts} == {"SYNTHETIC_KNOWN_BOUNDARY"}


def test_every_annotation_maps_to_exact_source_frame_and_time_base():
    dataset = _dataset()
    cache = {}
    for row in _frozen_references():
        asset_id = row["asset_id"]
        if asset_id not in cache:
            cache[asset_id] = dataset.frames(asset_id)
        frame = cache[asset_id][row["frame_index"]]
        assert frame.pts == row["pts"]
        assert frame.source_time_us == row["source_time_us"]
        assert (frame.time_base_num, frame.time_base_den) == (
            row["time_base_num"],
            row["time_base_den"],
        )


def test_all_local_assets_are_inside_supplemental_root_and_hashes_match():
    dataset = _dataset()
    root = (ROOT / "datasets/shot_detection/supplemental_validation").resolve()
    asset_ids = [
        *dataset.select("supplemental_validation"),
        *dataset.select("synthetic_validation"),
    ]
    for asset_id in asset_ids:
        asset = dataset.open_asset(
            asset_id,
            "synthetic_validation"
            if asset_id.startswith("syn03115-")
            else "supplemental_validation",
        )
        assert root in asset.path.parents
        assert asset.index.summary.frame_count > 0


def test_unknown_or_unadopted_official_dataset_is_not_a_local_asset():
    dataset = _dataset()
    sources = [
        json.loads(line)
        for line in (ROOT / "datasets/shot_detection/supplemental_validation/source_manifest.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    screened = [row for row in sources if row["rights_status"] == "SCREENED_NOT_ADOPTED"]
    assert {row["dataset_name"] for row in screened} == {"AutoShot / SHOT", "ClipShots"}
    assert not any(row["asset_id"] in dataset.assets for row in screened)


def test_blind_labels_are_absent_from_supplemental_manifest():
    manifest = json.loads(
        (ROOT / "datasets/shot_detection/supplemental_validation/dataset_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["blind_test_accessed"] is False
    assert {row["partition"] for row in manifest["assets"]} == {
        "supplemental_validation",
        "synthetic_validation",
    }
    assert all("blind" not in row["asset_id"] for row in manifest["assets"])
