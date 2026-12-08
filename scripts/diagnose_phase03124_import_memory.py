"""Record process memory after each CoShot measurement import stage."""

from __future__ import annotations

import argparse
import ctypes
import importlib
import json
import os
import platform
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any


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
        "private_commit_bytes": int(counters.PagefileUsage),
        "peak_private_commit_bytes": int(counters.PeakPagefileUsage),
        "private_usage_bytes": int(counters.PrivateUsage),
    }


def _import(name: str) -> Any:
    return importlib.import_module(name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("This diagnostic uses Windows process memory counters")
    if args.output.exists():
        raise FileExistsError(args.output)

    started = time.perf_counter()
    stages: list[dict[str, Any]] = [
        {"stage": "interpreter_start", **_memory(), "elapsed_seconds": 0.0}
    ]
    modules = (
        ("cv2", "OpenCV and its import-time runtime initialization"),
        ("numpy", "NumPy"),
        ("pydantic", "Pydantic model runtime"),
        ("coframe_contracts.time", "CoShot timing contracts"),
        ("coframe_evaluation.coshot_phase03123.performance", "Low-compute performance entry"),
        ("coframe_evaluation.coshot_phase03124.config", "Frozen v0.2.3 config loader"),
        ("coshot_explain_v023.fusion", "CoShot v0.2.3 fusion implementation"),
    )
    for module_name, description in modules:
        _import(module_name)
        stages.append(
            {
                "stage": f"after_import:{module_name}",
                "description": description,
                **_memory(),
                "elapsed_seconds": time.perf_counter() - started,
            }
        )
    report = {
        "schema_version": "coframe.phase03124-import-memory-diagnostic/v1",
        "status": "PASS",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "pid": os.getpid(),
        "stages": stages,
        "stage_deltas": [
            {
                "from": stages[index]["stage"],
                "to": stages[index + 1]["stage"],
                "working_set_delta_bytes": (
                    stages[index + 1]["working_set_bytes"] - stages[index]["working_set_bytes"]
                ),
                "private_commit_delta_bytes": (
                    stages[index + 1]["private_commit_bytes"]
                    - stages[index]["private_commit_bytes"]
                ),
            }
            for index in range(len(stages) - 1)
        ],
        "measurement_boundary": (
            "Single normal-memory process after each import stage. Under the 768 MiB "
            "Job Object limit, the existing production measurement entry failed while "
            "importing cv2 before any frame was processed."
        ),
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(args.output), "stages": len(stages)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
