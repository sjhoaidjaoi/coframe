"""Ensure low-compute performance receipts use the actual runtime configuration."""

from __future__ import annotations

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_phase03123.performance import _in_process
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain

DATASET = ROOT / ".tools/phase-03-1-2-3/hard-controls-validation"


def test_performance_receipt_uses_actual_low_compute_fusion_config() -> None:
    tools = MediaToolchain.load(ROOT)
    row = next(
        row for row in load_split(DATASET, "validation") if row.asset_id.endswith("fade-short")
    )
    result = _in_process(row, DATASET, tools)
    assert result["profile"] == "LOW_COMPUTE_CPU_V1"
    assert result["cache_capacity_frames"] == 42
    assert result["actual_cache_peak_frames"] <= 42
    assert result["evidence_flags"]["cache_frames"] == 42
    assert result["processed"] == row.index.frame_count
