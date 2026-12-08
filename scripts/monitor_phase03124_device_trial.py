"""Run one frozen CoShot trial under a Windows process-tree monitor."""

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
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
PROCESS_TERMINATE = 0x0001


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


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


class IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class PdhDiskMonitor:
    """Sample system-wide PhysicalDisk throughput through the native PDH API."""

    def __init__(self) -> None:
        self.status = "UNAVAILABLE"
        self.query = ctypes.c_void_p()
        self.read = ctypes.c_void_p()
        self.write = ctypes.c_void_p()
        self.last_sample = time.perf_counter()
        try:
            self.pdh = ctypes.WinDLL("pdh", use_last_error=True)
        except OSError:
            return
        self.pdh.PdhOpenQueryW.argtypes = (
            wintypes.LPCWSTR,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_void_p),
        )
        self.pdh.PdhOpenQueryW.restype = wintypes.LONG
        self.pdh.PdhAddEnglishCounterW.argtypes = (
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_void_p),
        )
        self.pdh.PdhAddEnglishCounterW.restype = wintypes.LONG
        self.pdh.PdhCollectQueryData.argtypes = (ctypes.c_void_p,)
        self.pdh.PdhCollectQueryData.restype = wintypes.LONG
        self.pdh.PdhGetFormattedCounterValue.argtypes = (
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(ctypes.c_double),
        )
        self.pdh.PdhGetFormattedCounterValue.restype = wintypes.LONG
        self.pdh.PdhCloseQuery.argtypes = (ctypes.c_void_p,)
        self.pdh.PdhCloseQuery.restype = wintypes.LONG
        if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)) != 0:
            return
        read_status = self.pdh.PdhAddEnglishCounterW(
            self.query,
            r"\PhysicalDisk(_Total)\Disk Read Bytes/sec",
            0,
            ctypes.byref(self.read),
        )
        write_status = self.pdh.PdhAddEnglishCounterW(
            self.query,
            r"\PhysicalDisk(_Total)\Disk Write Bytes/sec",
            0,
            ctypes.byref(self.write),
        )
        if read_status != 0 or write_status != 0:
            self.close()
            return
        if self.pdh.PdhCollectQueryData(self.query) == 0:
            self.status = "PASS"
        else:
            self.close()

    def close(self) -> None:
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ctypes.c_void_p()
        self.status = "UNAVAILABLE"

    def sample(self) -> dict[str, float | str]:
        now = time.perf_counter()
        elapsed = now - self.last_sample
        self.last_sample = now
        if self.status != "PASS":
            return {"status": self.status}
        if self.pdh.PdhCollectQueryData(self.query) != 0:
            self.status = "ERROR"
            return {"status": self.status}
        values = []
        for counter in (self.read, self.write):
            value = ctypes.c_double()
            counter_type = wintypes.DWORD()
            if (
                self.pdh.PdhGetFormattedCounterValue(
                    counter,
                    0x00000200,
                    ctypes.byref(counter_type),
                    ctypes.byref(value),
                )
                != 0
            ):
                self.status = "ERROR"
                return {"status": self.status}
            values.append(float(value.value))
        return {
            "status": self.status,
            "read_bytes_per_second": values[0],
            "write_bytes_per_second": values[1],
            "collected_interval_seconds": elapsed,
            "read_bytes_in_interval": values[0] * elapsed,
            "write_bytes_in_interval": values[1] * elapsed,
        }


def _kernel32() -> Any:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
    kernel.Process32FirstW.restype = wintypes.BOOL
    kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
    kernel.Process32NextW.restype = wintypes.BOOL
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.GetProcessTimes.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    )
    kernel.GetProcessTimes.restype = wintypes.BOOL
    kernel.GetProcessIoCounters.argtypes = (wintypes.HANDLE, ctypes.POINTER(IoCounters))
    kernel.GetProcessIoCounters.restype = wintypes.BOOL
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateProcess.restype = wintypes.BOOL
    return kernel


def _psapi() -> Any:
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(MemoryCounters),
        wintypes.DWORD,
    )
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    return psapi


def _process_table(kernel: Any) -> dict[int, tuple[int, str]]:
    snapshot = kernel.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        raise OSError("Could not snapshot Windows process table")
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        result: dict[int, tuple[int, str]] = {}
        present = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while present:
            result[int(entry.th32ProcessID)] = (
                int(entry.th32ParentProcessID),
                str(entry.szExeFile),
            )
            present = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        return result
    finally:
        kernel.CloseHandle(snapshot)


def _descendants(root_pid: int, processes: dict[int, tuple[int, str]]) -> dict[int, str]:
    children: dict[int, list[int]] = {}
    for pid, (parent, _) in processes.items():
        children.setdefault(parent, []).append(pid)
    selected: dict[int, str] = {}
    pending = list(children.get(root_pid, []))
    while pending:
        pid = pending.pop()
        if pid in selected:
            continue
        selected[pid] = processes.get(pid, (0, ""))[1]
        pending.extend(children.get(pid, []))
    return selected


def _filetime_seconds(value: wintypes.FILETIME) -> float:
    ticks = (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)
    return ticks / 10_000_000


def _terminate_tree(root_pid: int, kernel: Any) -> None:
    processes = _process_table(kernel)
    descendants = list(_descendants(root_pid, processes))
    for pid in [*reversed(descendants), root_pid]:
        handle = kernel.OpenProcess(PROCESS_TERMINATE, False, pid)
        if not handle:
            continue
        try:
            kernel.TerminateProcess(handle, 1)
        finally:
            kernel.CloseHandle(handle)


def _process_metrics(
    kernel: Any,
    psapi: Any,
    pid: int,
) -> dict[str, float | int] | None:
    handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            return None
        memory = MemoryCounters()
        memory.cb = ctypes.sizeof(memory)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.cb):
            return None
        io = IoCounters()
        io_ok = bool(kernel.GetProcessIoCounters(handle, ctypes.byref(io)))
        return {
            "cpu_seconds": _filetime_seconds(times[2]) + _filetime_seconds(times[3]),
            "working_set_bytes": int(memory.WorkingSetSize),
            "private_bytes": int(memory.PrivateUsage),
            "read_bytes": int(io.ReadTransferCount) if io_ok else 0,
            "write_bytes": int(io.WriteTransferCount) if io_ok else 0,
            "io_available": io_ok,
        }
    finally:
        kernel.CloseHandle(handle)


def _system_memory() -> dict[str, int]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(MemoryStatus),)
    kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError("Could not query system memory")
    return {
        "load_percent": int(status.dwMemoryLoad),
        "total_physical_bytes": int(status.ullTotalPhys),
        "available_physical_bytes": int(status.ullAvailPhys),
    }


def _gpu_metrics(nvidia_smi: Path | None) -> dict[str, object]:
    if nvidia_smi is None or not nvidia_smi.is_file():
        return {"status": "NOT_AVAILABLE"}
    command = [
        str(nvidia_smi),
        "--query-gpu=name,utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ]
    try:
        completed = subprocess.run(  # noqa: S603 - fixed system utility, no shell
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"status": "UNAVAILABLE"}
    if completed.returncode != 0:
        return {"status": "UNAVAILABLE"}
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    values = []
    for line in lines:
        fields = [field.strip() for field in line.split(",")]
        if len(fields) != 4:
            continue
        try:
            values.append(
                {
                    "name": fields[0],
                    "utilization_percent": float(fields[1]),
                    "memory_used_mib": float(fields[2]),
                    "memory_total_mib": float(fields[3]),
                }
            )
        except ValueError:
            continue
    apps_command = [
        str(nvidia_smi),
        "--query-compute-apps=pid,process_name,used_memory",
        "--format=csv,noheader,nounits",
    ]
    try:
        apps_completed = subprocess.run(  # noqa: S603 - fixed system utility, no shell
            apps_command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        apps_completed = None
    apps = []
    if apps_completed is not None and apps_completed.returncode == 0:
        for line in apps_completed.stdout.splitlines():
            fields = [field.strip() for field in line.split(",")]
            if len(fields) == 3 and fields[0]:
                apps.append(
                    {
                        "pid": fields[0],
                        "process_name": fields[1],
                        "used_memory_mib": fields[2],
                    }
                )
    return {
        "status": "PASS" if values else "UNAVAILABLE",
        "gpus": values,
        "compute_apps": apps,
    }


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--asset-id", default="perf03124-30min-720p30")
    parser.add_argument("--interval", type=float, default=0.25)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("This monitor uses Win32 process counters")
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)

    result_path = output / "coshot-result.json"
    monitor_path = output / "process-samples.jsonl"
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
    env["CUDA_VISIBLE_DEVICES"] = ""
    env["HIP_VISIBLE_DEVICES"] = ""
    env["ROCR_VISIBLE_DEVICES"] = ""

    kernel = _kernel32()
    psapi = _psapi()
    cpu_count = int(os.cpu_count() or 1)
    nvidia_smi = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32/nvidia-smi.exe"
    last_cpu: dict[int, float] = {}
    last_read: dict[int, int] = {}
    last_write: dict[int, int] = {}
    total_cpu_delta = 0.0
    total_read_delta = 0
    total_write_delta = 0
    cpu_samples: list[float] = []
    working_set_samples: list[float] = []
    system_available_samples: list[float] = []
    gpu_utilization_samples: list[float] = []
    gpu_memory_samples: list[float] = []
    gpu_compute_processes: set[tuple[str, str]] = set()
    disk_monitor = PdhDiskMonitor()
    total_system_disk_read = 0.0
    total_system_disk_write = 0.0
    last_gpu_sample = float("-inf")
    peak_working_set = 0
    peak_process_count = 0
    seen_pids: set[int] = set()
    samples = 0
    start = time.perf_counter()
    previous_sample = start

    with (
        stdout_path.open("wb") as stdout,
        stderr_path.open("wb") as stderr,
        monitor_path.open("w", encoding="utf-8") as monitor,
    ):
        process = subprocess.Popen(  # noqa: S603 - pinned interpreter and local script
            command,
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
        )
        try:
            while process.poll() is None:
                sampled_at = time.perf_counter()
                elapsed = sampled_at - start
                interval = sampled_at - previous_sample
                previous_sample = sampled_at
                processes = _process_table(kernel)
                tree = _descendants(process.pid, processes)
                tree[process.pid] = processes.get(process.pid, (0, "python.exe"))[1]
                metrics = {
                    pid: value
                    for pid in tree
                    if (value := _process_metrics(kernel, psapi, pid)) is not None
                }
                seen_pids.update(metrics)
                cpu_delta = 0.0
                read_delta = 0
                write_delta = 0
                for pid, value in metrics.items():
                    current_cpu = float(value["cpu_seconds"])
                    if pid in last_cpu:
                        cpu_delta += max(0.0, current_cpu - last_cpu[pid])
                    else:
                        cpu_delta += current_cpu
                    last_cpu[pid] = current_cpu
                    current_read = int(value["read_bytes"])
                    current_write = int(value["write_bytes"])
                    if pid in last_read:
                        read_delta += max(0, current_read - last_read[pid])
                        write_delta += max(0, current_write - last_write[pid])
                    else:
                        read_delta += current_read
                        write_delta += current_write
                    last_read[pid] = current_read
                    last_write[pid] = current_write
                if interval > 0:
                    cpu_percent = cpu_delta / (interval * cpu_count) * 100
                    cpu_samples.append(cpu_percent)
                    total_cpu_delta += cpu_delta
                working_set = sum(int(value["working_set_bytes"]) for value in metrics.values())
                private_bytes = sum(int(value["private_bytes"]) for value in metrics.values())
                working_set_samples.append(working_set)
                peak_working_set = max(peak_working_set, working_set)
                total_read_delta += read_delta
                total_write_delta += write_delta
                peak_process_count = max(peak_process_count, len(metrics))
                memory = _system_memory()
                system_available_samples.append(float(memory["available_physical_bytes"]))
                disk_sample = disk_monitor.sample()
                if disk_sample.get("status") == "PASS":
                    total_system_disk_read += float(disk_sample["read_bytes_in_interval"])
                    total_system_disk_write += float(disk_sample["write_bytes_in_interval"])
                if sampled_at - last_gpu_sample >= 2.0:
                    gpu = _gpu_metrics(nvidia_smi)
                    last_gpu_sample = sampled_at
                    gpu_values = gpu.get("gpus", [])
                    if isinstance(gpu_values, list):
                        for item in gpu_values:
                            if isinstance(item, dict):
                                gpu_utilization_samples.append(float(item["utilization_percent"]))
                                gpu_memory_samples.append(float(item["memory_used_mib"]))
                    gpu_apps = gpu.get("compute_apps", [])
                    if isinstance(gpu_apps, list):
                        for item in gpu_apps:
                            if isinstance(item, dict):
                                gpu_compute_processes.add(
                                    (str(item["pid"]), str(item["process_name"]))
                                )
                else:
                    gpu = {"status": "SAMPLING_INTERVAL"}
                sample = {
                    "sample": samples,
                    "elapsed_seconds": elapsed,
                    "interval_seconds": interval,
                    "processes": {
                        str(pid): {
                            "name": tree[pid],
                            "cpu_seconds": value["cpu_seconds"],
                            "working_set_bytes": value["working_set_bytes"],
                            "private_bytes": value["private_bytes"],
                            "read_bytes": value["read_bytes"],
                            "write_bytes": value["write_bytes"],
                        }
                        for pid, value in metrics.items()
                    },
                    "tree_cpu_percent_of_machine": cpu_percent if interval > 0 else None,
                    "tree_working_set_bytes": working_set,
                    "tree_private_bytes": private_bytes,
                    "system_memory": memory,
                    "system_disk": disk_sample,
                    "gpu": gpu,
                }
                monitor.write(json.dumps(sample, ensure_ascii=False) + "\n")
                monitor.flush()
                samples += 1
                remaining = args.interval - (time.perf_counter() - sampled_at)
                if remaining > 0:
                    time.sleep(remaining)
            returncode = process.wait()
        except BaseException:
            _terminate_tree(process.pid, kernel)
            process.wait(timeout=5)
            disk_monitor.close()
            raise

    finished = time.perf_counter()
    disk_monitor.close()
    time.sleep(1.0)
    after = _process_table(kernel)
    residual = {
        pid: {"name": after[pid][1], "parent_pid": after[pid][0], "seen_by_monitor": True}
        for pid in sorted(seen_pids)
        if pid in after
    }
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else None
    elapsed = finished - start
    summary = {
        "schema_version": "coframe.phase03124-device-trial/v1",
        "asset_id": args.asset_id,
        "command": command,
        "monitor_interval_seconds": args.interval,
        "exit_code": returncode,
        "wall_seconds_monitor": elapsed,
        "samples": samples,
        "cpu_logical_processors": cpu_count,
        "cpu_capacity": "100% means all logical processors fully busy",
        "tree_cpu_average_percent": (
            total_cpu_delta / (elapsed * cpu_count) * 100 if elapsed > 0 else None
        ),
        "tree_cpu_peak_percent": max(cpu_samples) if cpu_samples else None,
        "tree_working_set_average_bytes": _average(working_set_samples),
        "tree_working_set_peak_bytes": peak_working_set,
        "peak_process_count": peak_process_count,
        "process_tree_io_read_transfer_bytes": total_read_delta,
        "process_tree_io_write_transfer_bytes": total_write_delta,
        "process_tree_io_scope": (
            "Win32 process-tree transfer counters; pipe and other I/O can be included, "
            "so these are not disk-only byte counts"
        ),
        "system_disk_read_bytes_sampled": total_system_disk_read,
        "system_disk_write_bytes_sampled": total_system_disk_write,
        "system_disk_scope": (
            "System-wide PhysicalDisk(_Total) bytes integrated from native PDH samples; "
            "may include unrelated host activity"
        ),
        "system_available_memory_average_bytes": _average(system_available_samples),
        "system_available_memory_minimum_bytes": (
            min(system_available_samples) if system_available_samples else None
        ),
        "gpu_utilization_average_percent": _average(gpu_utilization_samples),
        "gpu_utilization_peak_percent": (
            max(gpu_utilization_samples) if gpu_utilization_samples else None
        ),
        "gpu_memory_used_average_mib": _average(gpu_memory_samples),
        "gpu_compute_processes_observed": [
            {"pid": pid, "process_name": name} for pid, name in sorted(gpu_compute_processes)
        ],
        "gpu_scope": "whole-device NVIDIA telemetry plus nvidia-smi compute-app inventory",
        "coreshot_result": result,
        "residual_processes_after_1s": residual,
        "residual_process_count": len(residual),
        "raw": {
            "process_samples": str(monitor_path),
            "stdout": str(stdout_path),
            "stderr": str(stderr_path),
            "coshot_result": str(result_path),
        },
    }
    _write_json(output / "monitor-summary.json", summary)
    print(json.dumps({"output": str(output), "exit_code": returncode}, ensure_ascii=False))
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())
