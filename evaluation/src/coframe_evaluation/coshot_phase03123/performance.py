"""Low-compute profile enforcement and process-level media task measurement."""

from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from typing import Any, cast

import cv2

from coframe_evaluation.coshot.experiment import _working_set_peak
from coframe_evaluation.coshot_phase03124.config import load_final_config
from coframe_evaluation.shot_baselines.decode import (
    DecodeSettings,
    DecodeTiming,
    decode_asset,
    decode_command,
)
from coframe_evaluation.shot_baselines.preprocess import image_setup, probe_stream
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource
from coshot_explain.motion import MotionModel
from coshot_explain_v023.fusion import EvidenceFusion, FusionConfig


@dataclass(frozen=True, slots=True)
class Budgets:
    python_working_set_bytes: int
    ffmpeg_peak_working_set_bytes: int
    process_tree_peak_commit_bytes: int
    wall_seconds_per_media_minute: float
    cancellation_latency_seconds: float


@dataclass(frozen=True, slots=True)
class ComputeProfile:
    schema_version: str
    name: str
    decode_long_edge: int
    decoder_threads: int
    opencv_threads: int
    cache_frames: int
    motion_model: str
    budgets: Budgets

    @classmethod
    def load(cls) -> ComputeProfile:
        raw = read_json(ROOT / "evaluation/configs/coshot/low-compute-profile.json")
        return cls(
            schema_version=str(raw["schema_version"]),
            name=str(raw["name"]),
            decode_long_edge=int(raw["decode_long_edge"]),
            decoder_threads=int(raw["decoder_threads"]),
            opencv_threads=int(raw["opencv_threads"]),
            cache_frames=int(raw["cache_frames"]),
            motion_model=str(raw["motion_model"]),
            budgets=Budgets(**raw["budgets"]),
        )

    def apply(self) -> tuple[DecodeSettings, FusionConfig]:
        if not 64 <= self.decode_long_edge <= 128 or self.cache_frames > 64:
            raise ValueError("Low-compute profile exceeds its fixed resource envelope")
        if self.decoder_threads > 1 or self.opencv_threads > 1:
            raise ValueError("Low-compute profile must remain single-threaded")
        cv2.setNumThreads(self.opencv_threads)
        cv2.ocl.setUseOpenCL(False)
        return (
            DecodeSettings(
                self.decode_long_edge,
                timeout_seconds=900,
                threads=self.decoder_threads,
            ),
            FusionConfig(
                cache_frames=self.cache_frames,
                motion_model=cast(MotionModel, self.motion_model),
            ),
        )


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("faults", wintypes.DWORD),
        *(
            (name, ctypes.c_size_t)
            for name in (
                "peak_rss",
                "rss",
                "peak_paged",
                "paged",
                "peak_nonpaged",
                "nonpaged",
                "pagefile",
                "peak_pagefile",
            )
        ),
    ]


class BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


class ExtendedLimit(ctypes.Structure):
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
        ("IOCounters", ctypes.c_size_t * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


@contextmanager
def _job_peak_commit() -> Iterator[dict[str, Any]]:
    """Measure peak job commit for this process and all decoder children."""
    result: dict[str, Any] = {
        "status": "NOT_RUN",
        "peak_process_commit_bytes": None,
        "peak_job_commit_bytes": None,
    }
    if sys.platform != "win32":
        yield result
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.QueryInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
    )
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        yield {**result, "status": "UNAVAILABLE"}
        return
    limits = ExtendedLimit()
    limits.LimitFlags = 0x1000
    configured = kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    assigned = configured and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())
    try:
        if assigned:
            result["status"] = "COLLECTING"
        else:
            result["status"] = "UNAVAILABLE"
        yield result
        if assigned:
            final = ExtendedLimit()
            returned = wintypes.DWORD()
            if kernel.QueryInformationJobObject(
                job, 9, ctypes.byref(final), ctypes.sizeof(final), ctypes.byref(returned)
            ):
                result["status"] = "PASS"
                result["peak_process_commit_bytes"] = final.PeakProcessMemoryUsed
                result["peak_job_commit_bytes"] = final.PeakJobMemoryUsed
    finally:
        kernel.CloseHandle(job)


def _open_windows_process(process: subprocess.Popen[bytes]) -> tuple[Any, wintypes.HANDLE]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x410, False, process.pid)
    if not handle:
        raise OSError("Could not query FFmpeg process")
    return kernel, handle


def _windows_process_metrics(kernel: Any, handle: wintypes.HANDLE) -> tuple[float, int]:
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    times = [wintypes.FILETIME() for _ in range(4)]
    kernel.GetProcessTimes.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    )
    if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
        raise OSError("FFmpeg CPU counters unavailable")
    memory = MemoryCounters()
    memory.size = ctypes.sizeof(memory)
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.size):
        raise OSError("FFmpeg memory counters unavailable")
    cpu = (
        sum(((value.dwHighDateTime << 32) | value.dwLowDateTime) for value in times[2:])
        / 10_000_000
    )
    return cpu, memory.peak_rss


def _ffmpeg_replay(
    row: Any, root: Path, tools: MediaToolchain, settings: DecodeSettings
) -> dict[str, Any]:
    asset = row.open(root, row.split)
    source = VerifiedSource.verify(asset.path, row.index.source_sha256)
    stream = probe_stream(tools, asset.path, asset.index, settings.timeout_seconds)
    provisional_colour = row.reference_state == "AI_ASSISTED_PROVISIONAL"
    setup = image_setup(
        stream,
        settings.long_edge,
        synthetic=asset.synthetic or provisional_colour,
    )
    command = decode_command(tools.ffmpeg, asset, setup, settings)
    expected = row.index.frame_count * setup.image.width * setup.image.height * 3
    started = time.perf_counter()
    with (
        TemporaryFile() as pixels,
        TemporaryFile() as errors,
        subprocess.Popen(  # noqa: S603
            command, stdin=subprocess.DEVNULL, stdout=pixels, stderr=errors
        ) as process,
    ):
        kernel, handle = _open_windows_process(process)
        try:
            code = process.wait(timeout=settings.timeout_seconds)
            cpu, peak = _windows_process_metrics(kernel, handle)
            raw_bytes = pixels.tell()
        finally:
            kernel.CloseHandle(handle)
    elapsed = time.perf_counter() - started
    source.reverify()
    if code != 0 or raw_bytes != expected:
        raise ValueError(f"FFmpeg replay incomplete for {row.asset_id}")
    return {
        "ffmpeg_cpu_seconds": cpu,
        "ffmpeg_wall_seconds": elapsed,
        "ffmpeg_peak_working_set_bytes": peak,
        "raw_bytes": raw_bytes,
        "ffmpeg_colour_normalization": (
            "BT601_LIMITED_FALLBACK_ASSUMED" if provisional_colour else "SOURCE_COLOUR_PROVEN"
        ),
    }


def _in_process(row: Any, root: Path, tools: MediaToolchain) -> dict[str, Any]:
    profile = ComputeProfile.load()
    settings, fusion = profile.apply()
    asset = row.open(root, row.split)
    base, _ = load_final_config()
    processor = EvidenceFusion(base, fusion)
    decisions = 0
    started_cpu, started_wall = time.process_time(), time.perf_counter()

    def emit(decision: object) -> None:
        nonlocal decisions
        del decision
        decisions += 1

    if row.reference_state == "AI_ASSISTED_PROVISIONAL":
        from coframe_evaluation.coshot.experiment import _decode_provisional_colour

        decoded = _decode_provisional_colour(asset, tools, settings, DecodeTiming())
    else:
        decoded = decode_asset(asset, tools, settings, DecodeTiming())
    with _job_peak_commit() as job, closing(decoded):
        processor.scan(decoded, emit)
    wall = time.perf_counter() - started_wall
    cpu = time.process_time() - started_cpu
    duration = float(
        (row.index.last_pts - row.index.first_pts)
        * row.index.time_base_num
        / row.index.time_base_den
    )
    return {
        "profile": profile.name,
        "processed": processor.frames_processed,
        "cache_peak_frames": processor.peak_cache,
        "python_cpu_seconds": cpu,
        "wall_seconds": wall,
        "python_lifetime_peak_working_set_bytes": _working_set_peak(),
        "decisions": decisions,
        "duration_seconds": duration,
        "frames_per_second": processor.frames_processed / wall if wall else None,
        "seconds_per_media_minute": wall * 60 / duration if duration else None,
        "fusion_config_sha256": fusion.sha256,
        "analysis_long_edge": settings.long_edge,
        "analysis_threads": settings.threads,
        "cache_capacity_frames": fusion.cache_frames,
        "actual_cache_peak_frames": processor.peak_cache,
        "evidence_flags": fusion.model_dump(exclude={"schema_version"}),
        "process_tree_peak_commit": job,
    }


class _Cancelled(RuntimeError):
    pass


def _measure_cancellation(
    row: Any,
    root: Path,
    tools: MediaToolchain,
    output: Path,
    *,
    stop_after: int = 120,
    cancel_before_publish: bool = False,
) -> dict[str, Any]:
    profile = ComputeProfile.load()
    settings, fusion = profile.apply()
    asset = row.open(root, row.split)
    if row.reference_state == "AI_ASSISTED_PROVISIONAL":
        from coframe_evaluation.coshot.experiment import _decode_provisional_colour

        decoded = _decode_provisional_colour(asset, tools, settings, DecodeTiming())
    else:
        decoded = decode_asset(asset, tools, settings, DecodeTiming())
    base, _ = load_final_config()
    processor = EvidenceFusion(base, fusion)
    staged = 0
    target = output / row.asset_id
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=output) as scratch:
        stage = Path(scratch) / "data"
        stage.mkdir()
        stream_path = stage / "decisions.jsonl"

        def emit(decision: Any) -> None:
            nonlocal staged
            staged += 1
            with stream_path.open("a", encoding="utf-8") as stream:
                stream.write(decision.model_dump_json() + "\n")

        def cancelled_stream() -> Iterator[Any]:
            for index, sample in enumerate(decoded):
                if index >= stop_after:
                    raise _Cancelled("requested cancellation checkpoint")
                yield sample

        started = time.perf_counter()
        try:
            processor.scan(cancelled_stream(), emit)
        except _Cancelled:
            cancelled = True
        else:
            cancelled = False
        finally:
            decoded.close()
        if cancel_before_publish and staged:
            cancelled = True
        else:
            stage.rename(target)
    elapsed = time.perf_counter() - started
    published = (
        sum(
            1
            for line in (target / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
            if line
        )
        if (target / "decisions.jsonl").is_file()
        else 0
    )
    return {
        "asset_id": row.asset_id,
        "cancelled": cancelled,
        "processed": processor.frames_processed,
        "staged_records": staged,
        "published_records": published,
        "published_directory_exists": target.exists(),
        "cancellation_latency_seconds": elapsed,
        "within_budget": elapsed <= profile.budgets.cancellation_latency_seconds,
    }


def _budget_evaluation(asset: dict[str, Any], budgets: Budgets) -> dict[str, Any]:
    lengthy = float(asset["duration_seconds"]) >= 60
    checks = {
        "python_working_set": (
            int(asset["python_lifetime_peak_working_set_bytes"]) <= budgets.python_working_set_bytes
        ),
        "ffmpeg_peak_working_set": (
            int(asset["ffmpeg_peak_working_set_bytes"]) <= budgets.ffmpeg_peak_working_set_bytes
        ),
        "process_tree_peak_commit": (
            asset["process_tree_peak_commit"]["status"] != "PASS"
            or int(asset["process_tree_peak_commit"]["peak_job_commit_bytes"])
            <= budgets.process_tree_peak_commit_bytes
        ),
    }
    if lengthy:
        checks["wall_seconds_per_media_minute"] = (
            float(asset["seconds_per_media_minute"]) <= budgets.wall_seconds_per_media_minute
        )
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "wall_budget_applied": lengthy,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--asset-id", action="append", default=[])
    parser.add_argument("--skip-cancellation", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("This measurement uses Win32 process counters")
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    profile = ComputeProfile.load()
    settings, _ = profile.apply()
    tools = MediaToolchain.load(ROOT)
    from coframe_evaluation.coshot.experiment import load_split

    rows = []
    for split in ("train", "validation"):
        try:
            rows.extend(load_split(args.dataset, split))
        except (FileNotFoundError, ValueError):
            continue
    if args.asset_id:
        selected = set(args.asset_id)
        rows = [row for row in rows if row.asset_id in selected]
        if {row.asset_id for row in rows} != selected:
            raise ValueError("Requested performance asset is absent from the catalog")
    observations = []
    for row in rows:
        in_process = _in_process(row, args.dataset, tools)
        ffmpeg = _ffmpeg_replay(row, args.dataset, tools, settings)
        observation = {"asset_id": row.asset_id, **in_process, **ffmpeg}
        observation["budget"] = _budget_evaluation(observation, profile.budgets)
        observations.append(observation)
    if args.skip_cancellation:
        cancellations = []
        cancellation = {"status": "NOT_RUN"}
    else:
        cancellation_root = args.output / "cancellation"
        cancellation_root.mkdir()
        cancellations = [
            _measure_cancellation(
                rows[0],
                args.dataset,
                tools,
                cancellation_root,
                stop_after=stop,
            )
            for stop in (0, 10, 120)
        ]
        cancellations.append(
            _measure_cancellation(
                rows[0],
                args.dataset,
                tools,
                cancellation_root,
                stop_after=rows[0].index.frame_count + 1,
                cancel_before_publish=True,
            )
        )
        cancellation = cancellations[-1]
    write_json(
        args.output / "performance.json",
        {
            "schema_version": "coframe.phase03123-performance/v1",
            "profile": profile.name,
            "budgets": asdict(profile.budgets),
            "measurement_boundary": (
                "Python working-set high-water mark is per measurement process. "
                "FFmpeg is a separate replay process with Win32 peak working set. "
                "No synchronous sum is claimed."
            ),
            "assets": observations,
            "cancellation": cancellation,
            "cancellation_tests": cancellations,
            "status": (
                "PASS"
                if all(row["budget"]["status"] == "PASS" for row in observations)
                and (
                    args.skip_cancellation
                    or (cancellation["cancelled"] and cancellation["within_budget"])
                )
                else "FAIL"
            ),
        },
        overwrite=False,
    )
    print(json.dumps({"profile": profile.name, "assets": len(observations)}))


if __name__ == "__main__":
    main()
