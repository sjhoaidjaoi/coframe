"""Measure native FFmpeg and Python separately using independently replayed decode commands."""

from __future__ import annotations

import argparse
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from tempfile import TemporaryFile
from typing import Any

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.experiment import SETTINGS
from coframe_evaluation.shot_baselines.decode import decode_command
from coframe_evaluation.shot_baselines.preprocess import image_setup, probe_stream
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource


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


def profile_child(command: list[str], bytes_expected: int) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("This measurement uses Win32 process counters")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    filetime = ctypes.POINTER(wintypes.FILETIME)
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, filetime, filetime, filetime, filetime)
    psapi.GetProcessMemoryInfo.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(MemoryCounters),
        wintypes.DWORD,
    )
    started = time.perf_counter()
    with (
        TemporaryFile() as pixels,
        TemporaryFile() as err,
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=pixels, stderr=err) as process,  # noqa: S603
    ):
        handle = kernel.OpenProcess(0x410, False, process.pid)
        if not handle:
            process.kill()
            raise OSError("Could not query the FFmpeg child process")
        try:
            try:
                code = process.wait(timeout=90)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
            times = [wintypes.FILETIME() for _ in range(4)]
            memory = MemoryCounters()
            memory.size = ctypes.sizeof(memory)
            if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
                raise OSError("FFmpeg CPU counters unavailable")
            if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.size):
                raise OSError("FFmpeg peak working set unavailable")
            raw_bytes = pixels.tell()
            if code != 0 or raw_bytes != bytes_expected:
                raise ValueError("Profiled decode did not produce all expected pixel bytes")
            elapsed = (
                sum((v.dwHighDateTime << 32) | v.dwLowDateTime for v in times[2:]) / 10_000_000
            )
            return {
                "ffmpeg_cpu_seconds": elapsed,
                "ffmpeg_peak_working_set_bytes": memory.peak_rss,
                "ffmpeg_wall_seconds": time.perf_counter() - started,
                "stdout_bytes": raw_bytes,
                "exit_code": code,
            }
        finally:
            kernel.CloseHandle(handle)


def measure(root: Path, output: Path) -> None:
    tools = MediaToolchain.load(ROOT)
    rows = load_split(root, "validation")
    observations = []
    for row in rows:
        asset = row.open(root, "validation")
        source = VerifiedSource.verify(asset.path, row.index.source_sha256)
        stream = probe_stream(tools, asset.path, asset.index, SETTINGS.timeout_seconds)
        setup = image_setup(stream, SETTINGS.long_edge, synthetic=asset.synthetic)
        command = decode_command(tools.ffmpeg, asset, setup, SETTINGS)
        count = row.index.frame_count * setup.image.width * setup.image.height * 3
        metrics = profile_child(command, count)
        source.reverify()
        observations.append({"asset_id": row.asset_id, **metrics})
    write_json(
        output,
        {
            "schema_version": "coframe.coshot-competition-ffmpeg-performance/v1",
            "protocol": (
                "Locked decode command replay. Native FFmpeg child counters. "
                "FFprobe excluded. Raw output streamed to a temporary file."
            ),
            "assets": observations,
        },
        overwrite=False,
    )
    print(f"Measured FFmpeg process CPU and peak working set for {len(observations)} assets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.dataset, args.output)
