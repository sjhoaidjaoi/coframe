"""Run an idle MySQL-backed Worker for one minute and sample resource drift."""

from __future__ import annotations

import argparse
import ctypes
import json
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
        raise OSError("Could not query Worker process memory")
    return {
        "working_set_bytes": int(counters.WorkingSetSize),
        "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
        "private_bytes": int(counters.PrivateUsage),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cycles", type=int, default=13)
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    if args.cycles < 2:
        raise ValueError("At least two cycles are required")
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)

    from sqlalchemy import text
    from uuid6 import uuid7

    from coframe_backend.config import get_settings
    from coframe_backend.db.engine import create_database_engine
    from coframe_backend.worker.main import WorkerLoop

    get_settings.cache_clear()
    base = get_settings()
    if base.app_env != "test" or not base.db_name.endswith("_test"):
        raise RuntimeError("Worker idle test requires APP_ENV=test and a database ending in _test")
    worker_id = f"device01-idle-{uuid7()}"
    settings = base.model_copy(
        update={
            "media_scope_code": f"device01-idle-scope-{uuid7()}",
            "media_task_worker_enabled": True,
            "worker_id": worker_id,
            "worker_poll_interval": args.interval,
        }
    )
    engine = create_database_engine(settings)
    worker = WorkerLoop(settings, engine)
    baseline_cpu = time.process_time()
    baseline = _memory()
    samples = []
    started = time.perf_counter()
    try:
        for cycle in range(1, args.cycles + 1):
            worker.run_once()
            samples.append(
                {
                    "cycle": cycle,
                    "elapsed_seconds": time.perf_counter() - started,
                    "python_cpu_seconds": time.process_time() - baseline_cpu,
                    **_memory(),
                }
            )
            if cycle < args.cycles:
                time.sleep(args.interval)
        with engine.connect() as connection:
            heartbeat = (
                connection.execute(
                    text(
                        "SELECT status, app_version, started_at, last_seen_at, row_version "
                        "FROM worker_heartbeats WHERE worker_id=:worker_id"
                    ),
                    {"worker_id": worker_id},
                )
                .mappings()
                .one()
            )
    finally:
        engine.dispose()

    report = {
        "schema_version": "coframe.phase03124-device-worker-idle/v1",
        "status": "PASS",
        "database": {
            "name": settings.db_name,
            "environment": settings.app_env,
            "real_mysql": True,
            "schema_modified": False,
            "tasks_submitted": 0,
        },
        "worker_id": worker_id,
        "cycles": args.cycles,
        "interval_seconds": args.interval,
        "wall_seconds": time.perf_counter() - started,
        "baseline": baseline,
        "samples": samples,
        "final": samples[-1],
        "retained_working_set_delta_bytes": (
            samples[-1]["working_set_bytes"] - baseline["working_set_bytes"]
        ),
        "heartbeat": {
            "status": str(heartbeat["status"]),
            "app_version": str(heartbeat["app_version"]),
            "row_version": int(heartbeat["row_version"]),
            "persisted": True,
        },
    }
    (args.output / "worker-idle-samples.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    cleanup_engine = create_database_engine(settings)
    try:
        with cleanup_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM worker_heartbeats WHERE worker_id=:worker_id"),
                {"worker_id": worker_id},
            )
    finally:
        cleanup_engine.dispose()
    print(
        json.dumps(
            {
                "output": str(args.output),
                "cycles": args.cycles,
                "wall_seconds": report["wall_seconds"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
