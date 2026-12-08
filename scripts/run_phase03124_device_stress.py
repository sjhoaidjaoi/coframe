"""Repeat frozen CoShot inference in one process and record resource release."""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / ".tools/phase-03-1-2-4/performance-long"
ASSET = "perf03124-10min-720p30"


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def _memory() -> dict[str, int]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(MemoryCounters),
        wintypes.DWORD,
    )
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        raise OSError("Could not query process memory")
    return {
        "working_set_bytes": int(counters.WorkingSetSize),
        "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
        "private_bytes": int(counters.PrivateUsage),
        "peak_private_bytes": int(counters.PeakPagefileUsage),
    }


def _run_once(row: Any, tools: Any, settings: Any, fusion: Any, base: Any) -> dict[str, Any]:
    from contextlib import closing

    from coframe_evaluation.shot_baselines.decode import DecodeTiming, decode_asset
    from coshot_explain_v023.fusion import EvidenceFusion

    asset = row.open(DATASET, row.split)
    processor = EvidenceFusion(base, fusion)
    decisions = 0

    def emit(decision: object) -> None:
        nonlocal decisions
        del decision
        decisions += 1

    started = time.perf_counter()
    with closing(decode_asset(asset, tools, settings, DecodeTiming())) as decoded:
        processor.scan(decoded, emit)
    wall = time.perf_counter() - started
    return {
        "processed_frames": processor.frames_processed,
        "expected_frames": row.index.frame_count,
        "decisions": decisions,
        "wall_seconds": wall,
        "actual_cache_peak_frames": processor.peak_cache,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, default=4)
    parser.add_argument("--asset-id", default=ASSET)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("This stress test uses Windows process memory counters")
    if args.repeat < 2:
        raise ValueError("At least two repetitions are required")
    if args.output.exists():
        raise FileExistsError(args.output)

    from coframe_evaluation.coshot.experiment import load_split
    from coframe_evaluation.coshot_phase03123.performance import ComputeProfile
    from coframe_evaluation.coshot_phase03124.config import load_final_config
    from coframe_evaluation.shot_dataset.coshot_collection import ROOT as DATASET_ROOT
    from coframe_evaluation.shot_dataset.toolchain import MediaToolchain

    tools = MediaToolchain.load(DATASET_ROOT)
    row = next(row for row in load_split(DATASET, "train") if row.asset_id == args.asset_id)
    settings, fusion = ComputeProfile.load().apply()
    base, _ = load_final_config()
    gc.collect()
    baseline = _memory()
    observations = []
    for repetition in range(1, args.repeat + 1):
        gc.collect()
        before = _memory()
        result = _run_once(row, tools, settings, fusion, base)
        gc.collect()
        after = _memory()
        observations.append(
            {
                "repetition": repetition,
                "before_gc": before,
                "result": result,
                "after_gc": after,
                "retained_working_set_delta_bytes": (
                    after["working_set_bytes"] - baseline["working_set_bytes"]
                ),
            }
        )
        print(
            json.dumps(
                {
                    "repetition": repetition,
                    "processed": result["processed_frames"],
                    "wall_seconds": result["wall_seconds"],
                    "post_gc_working_set_bytes": after["working_set_bytes"],
                }
            ),
            flush=True,
        )
    final = _memory()
    output = {
        "schema_version": "coframe.phase03124-device-stress/v1",
        "asset_id": args.asset_id,
        "repeat": args.repeat,
        "process_pid": os.getpid(),
        "baseline_after_gc": baseline,
        "observations": observations,
        "final_after_gc": final,
        "retained_working_set_delta_bytes": (
            final["working_set_bytes"] - baseline["working_set_bytes"]
        ),
        "measurement_boundary": (
            "Process working set is sampled after explicit gc; allocator retention can remain "
            "resident and is not proof of a live object leak or proof of leak absence."
        ),
    }
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
