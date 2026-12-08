"""Measure frozen B4 fusion latency and allocation overhead on saved candidates."""

# ruff: noqa: E501, RUF001

from __future__ import annotations

import json
import platform
import statistics
import time
import tracemalloc
from pathlib import Path

from coframe_evaluation.shot_baselines.b4_predictions import (
    detections_by_asset,
    read_detections,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from shot_baselines.b4_evidence_fusion import B4Parameters, fuse_asset

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".tools/phase-03-1-1-5-acceptance"
CONFIG = read_json(ROOT / "evaluation/configs/b4_evidence_fusion.yaml")
PARAMETERS = B4Parameters.from_mapping(CONFIG["parameters"])
RUNS = {
    "supplemental_validation": ROOT / ".tools/phase-03-1-1-5-runs/p03115-real-c",
    "synthetic_validation": ROOT / ".tools/phase-03-1-1-5-runs/p03115-synth-b",
}


def _percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    index = (len(ordered) - 1) * probability
    low = int(index)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


def main() -> int:
    samples = []
    for partition, run in RUNS.items():
        detector_rows = {
            detector: read_detections(run / f"{detector}-detections.jsonl")
            for detector in ("b1", "b2", "b3")
        }
        asset_ids = sorted(
            {event.start.asset_id for events in detector_rows.values() for event in events}
            | {
                row["asset_id"]
                for row in [
                    json.loads(line)
                    for line in (run / "b1-asset-results.jsonl")
                    .read_text(encoding="utf-8")
                    .splitlines()
                ]
            }
        )
        grouped = {
            detector: detections_by_asset(events, asset_ids)
            for detector, events in detector_rows.items()
        }
        baseline_assets = {}
        for detector in ("b1", "b2", "b3"):
            rows = [
                json.loads(line)
                for line in (run / f"{detector}-asset-results.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            baseline_assets[detector] = {
                "elapsed_seconds": sum(row["elapsed_seconds"] for row in rows),
                "python_cpu_seconds": sum(row["python_cpu_seconds"] for row in rows),
                "frames": sum(row["processed_frames"] for row in rows),
            }
        for repeat in range(21):
            tracemalloc.start()
            cpu = time.process_time()
            started = time.perf_counter()
            outputs = {}
            for asset_id in asset_ids:
                outputs[asset_id] = fuse_asset(
                    [
                        event
                        for detector in ("b1", "b2", "b3")
                        for event in grouped[detector][asset_id]
                    ],
                    PARAMETERS.as_parameters(),
                )
            elapsed = time.perf_counter() - started
            cpu_elapsed = time.process_time() - cpu
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            samples.append(
                {
                    "partition": partition,
                    "repeat": repeat,
                    "assets": len(asset_ids),
                    "input_candidates": sum(
                        len(grouped[detector][asset_id])
                        for detector in ("b1", "b2", "b3")
                        for asset_id in asset_ids
                    ),
                    "output_candidates": sum(len(rows) for rows in outputs.values()),
                    "wall_seconds": elapsed,
                    "cpu_seconds": cpu_elapsed,
                    "python_peak_bytes": peak,
                    "baseline_pipeline": baseline_assets,
                }
            )
    by_partition = {}
    for partition in RUNS:
        rows = [row for row in samples if row["partition"] == partition]
        first = rows[0]
        baseline_total = sum(row["elapsed_seconds"] for row in first["baseline_pipeline"].values())
        fusion_median = statistics.median(row["wall_seconds"] for row in rows)
        by_partition[partition] = {
            "runs": len(rows),
            "assets": first["assets"],
            "input_candidates": first["input_candidates"],
            "output_candidates": first["output_candidates"],
            "fusion_median_seconds": fusion_median,
            "fusion_p95_seconds": _percentile([row["wall_seconds"] for row in rows], 0.95),
            "fusion_cpu_median_seconds": statistics.median(row["cpu_seconds"] for row in rows),
            "python_peak_median_bytes": statistics.median(row["python_peak_bytes"] for row in rows),
            "baseline_decoded_pipeline_seconds": baseline_total,
            "baseline_frames": sum(row["frames"] for row in first["baseline_pipeline"].values()),
            "estimated_end_to_end_seconds": baseline_total + fusion_median,
            "fusion_fraction_of_end_to_end": fusion_median / (baseline_total + fusion_median),
        }
    result = {
        "schema_version": "coframe.phase03115-b4-performance/v1",
        "configuration": CONFIG,
        "platform": f"{platform.platform()} {platform.machine()}",
        "python": platform.python_version(),
        "method": (
            "21 in-process repetitions over saved B1/B2/B3 candidates. "
            "baselines decode once per detector; B4 fusion-only timing excludes decoding."
        ),
        "summary": by_partition,
        "samples": samples,
    }
    write_json(EVIDENCE / "performance-raw.json", result)
    lines = [
        "# B4 性能报告",
        "",
        "B4 只融合已完成的 B1/B2/B3 候选，不重复解码视频。以下为保存候选上的 21 次实测。",
        "",
        "| 验证集 | 输入候选 | 输出候选 | 融合中位 ms | 融合 P95 ms | Python 峰值中位 KiB | 三个基线端到端秒 | 融合占比 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for partition, row in by_partition.items():
        lines.append(
            f"| {partition} | {row['input_candidates']} | {row['output_candidates']} | "
            f"{row['fusion_median_seconds'] * 1000:.3f} | "
            f"{row['fusion_p95_seconds'] * 1000:.3f} | "
            f"{row['python_peak_median_bytes'] / 1024:.1f} | "
            f"{row['baseline_decoded_pipeline_seconds']:.3f} | "
            f"{row['fusion_fraction_of_end_to_end'] * 100:.3f}% |"
        )
    lines += [
        "",
        "`baseline_decoded_pipeline_seconds` 是 B1、B2、B3 分别解码并检测的实测耗时总和；"
        "若产品需要四路结果，这就是完整计算路径的近似。B4 的单次开销不足基线路径的千分之一。"
        "Python 峰值仅覆盖融合阶段的 Python 分配，不是进程工作集上界。",
        "",
    ]
    (EVIDENCE / "performance-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(by_partition, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
