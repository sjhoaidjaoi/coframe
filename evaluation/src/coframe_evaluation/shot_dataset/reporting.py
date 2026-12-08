"""Machine-readable Phase 03.1.0 summary assembly."""

from __future__ import annotations

from datetime import UTC, datetime

from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json
from coframe_evaluation.shot_dataset.models import (
    DatasetManifest,
    DatasetStatistics,
    DuplicateReport,
    ProbeRecord,
    SplitManifest,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths


def build_report_summary(paths: DatasetPaths) -> dict[str, object]:
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    probes = [
        ProbeRecord.model_validate(row)
        for row in read_jsonl(paths.metadata / "probe_results.jsonl")
    ]
    split = SplitManifest.model_validate(read_json(paths.splits / "split_manifest.json"))
    statistics = DatasetStatistics.model_validate(
        read_json(paths.splits / "dataset_statistics.json")
    )
    duplicates = DuplicateReport.model_validate(read_json(paths.metadata / "duplicate_report.json"))
    registry = read_json(paths.metadata / "registry_summary.json")
    download = read_json(paths.metadata / "download_results.json")
    validation = read_json(paths.metadata / "validation_report.json")
    split_counts = {
        name: sum(1 for item in split.assets if item.split == name)
        for name in ("train", "validation", "blind_test", "quarantine")
    }
    summary = {
        "schema_version": "coframe.phase0310-summary/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset_version": manifest.dataset_version,
        "manifest_assets": len(manifest.assets),
        "real_assets": statistics.real_assets,
        "public_assets": statistics.public_assets,
        "authorized_self_assets": statistics.authorized_self_assets,
        "independent_real_sources": statistics.independent_real_sources,
        "synthetic_assets": statistics.synthetic_assets,
        "measured_real_assets": len(probes),
        "vfr_assets": statistics.vfr_assets,
        "portrait_assets": statistics.portrait_assets,
        "audio_assets": statistics.audio_assets,
        "exact_duplicate_groups": len(duplicates.exact_groups),
        "near_duplicate_candidates": len(duplicates.near_duplicate_candidates),
        "synthetic_hard_cuts": statistics.synthetic_hard_cuts,
        "synthetic_gradual_intervals": statistics.synthetic_gradual_intervals,
        "annotated_real_hard_cuts": statistics.real_hard_cuts_annotated,
        "annotated_real_gradual_intervals": statistics.real_gradual_intervals_annotated,
        "annotated_real_hard_negative_windows": statistics.real_hard_negative_windows_annotated,
        "split_counts": split_counts,
        "target_status": statistics.target_status,
        "target_gaps": statistics.target_gaps,
        "registry": registry,
        "download": {key: value for key, value in download.items() if key != "rows"},
        "validation_status": validation.get("status"),
        "validation_passed": sum(
            1 for check in validation.get("checks", []) if check.get("status") == "PASS"
        ),
        "validation_failed": sum(
            1 for check in validation.get("checks", []) if check.get("status") == "FAIL"
        ),
        "phase_03_1_1_started": False,
        "formal_algorithm_implemented": False,
    }
    write_json(paths.reports / "phase_03_1_0_summary.json", summary)
    return summary
