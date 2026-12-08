"""Run frozen CoShot in a Windows Job Object with a simulated commit limit."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


class IoCounters(ctypes.Structure):
    _fields_ = [("Counters", ctypes.c_size_t * 6)]


class BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", BasicLimit),
        ("IoInfo", IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32() -> Any:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.QueryInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    kernel.QueryInformationJobObject.restype = wintypes.BOOL
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateJobObject.restype = wintypes.BOOL
    return kernel


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit-mib", type=int, required=True)
    parser.add_argument("--asset-id", default="perf03124-10min-720p30")
    parser.add_argument("--timeout", type=float, default=600)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("This test uses Windows Job Objects")
    if args.limit_mib < 256:
        raise ValueError("The simulated commit limit must be at least 256 MiB")
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)

    result_path = output / "coshot-result.json"
    stdout_path = output / "stdout.log"
    stderr_path = output / "stderr.log"
    command = [
        str(ROOT / ".venv/Scripts/python.exe"),
        "-B",
        str(ROOT / "scripts/measure_phase03124_perf01.py"),
        str(result_path),
        "--asset-id",
        args.asset_id,
    ]
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(ROOT),
            str(ROOT / "algorithms/src"),
            str(ROOT / "contracts/src"),
            str(ROOT / "evaluation/src"),
        ]
    )

    kernel = _kernel32()
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise OSError("Could not create Windows Job Object")
    limit_bytes = args.limit_mib * 1024 * 1024
    limits = ExtendedLimit()
    limits.BasicLimitInformation.LimitFlags = 0x0100 | 0x0200 | 0x2000
    limits.ProcessMemoryLimit = limit_bytes
    limits.JobMemoryLimit = limit_bytes
    configured = kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    if not configured:
        kernel.CloseHandle(job)
        raise OSError("Could not configure Windows Job Object limits")

    started = time.perf_counter()
    timed_out = False
    exit_code: int | None = None
    assigned = False
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        process = subprocess.Popen(  # noqa: S603 - pinned interpreter and local script
            command,
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
        )
        handle = kernel.OpenProcess(0x0100 | 0x0001, False, process.pid)
        try:
            assigned = bool(handle and kernel.AssignProcessToJobObject(job, handle))
            if not assigned:
                process.kill()
                process.wait()
                raise OSError("Could not assign CoShot process to Job Object")
            try:
                exit_code = process.wait(timeout=args.timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                kernel.TerminateJobObject(job, 1)
                exit_code = process.wait()
        finally:
            if handle:
                kernel.CloseHandle(handle)
    elapsed = time.perf_counter() - started

    final = ExtendedLimit()
    returned = wintypes.DWORD()
    queried = kernel.QueryInformationJobObject(
        job,
        9,
        ctypes.byref(final),
        ctypes.sizeof(final),
        ctypes.byref(returned),
    )
    kernel.CloseHandle(job)
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else None
    summary = {
        "schema_version": "coframe.phase03124-device-memory-limit/v1",
        "status": "REAL_LIMIT_SIMULATION",
        "physical_device_is_low_memory": False,
        "asset_id": args.asset_id,
        "limit_mib": args.limit_mib,
        "limit_bytes": limit_bytes,
        "limit_scope": (
            "Simulated Windows Job Object process and job commit limits; this is not a "
            "physical low-memory device test."
        ),
        "command": command,
        "assigned_to_job": assigned,
        "timed_out": timed_out,
        "exit_code": exit_code,
        "wall_seconds": elapsed,
        "job_peak_process_commit_bytes": (int(final.PeakProcessMemoryUsed) if queried else None),
        "job_peak_job_commit_bytes": int(final.PeakJobMemoryUsed) if queried else None,
        "coshot_result": result,
        "raw": {
            "stdout": str(stdout_path),
            "stderr": str(stderr_path),
            "coshot_result": str(result_path),
        },
    }
    _write_json(output / "memory-limit-summary.json", summary)
    print(
        json.dumps(
            {
                "output": str(output),
                "exit_code": exit_code,
                "timed_out": timed_out,
                "peak_job_commit_bytes": summary["job_peak_job_commit_bytes"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if exit_code == 0 and not timed_out else 1


if __name__ == "__main__":
    raise SystemExit(main())
