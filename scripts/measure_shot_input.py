"""Measure Phase 03.1.1.1 streaming decode on the locked Windows toolchain."""

import argparse
import ctypes
import ctypes.wintypes as win
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from coframe_evaluation.shot_baselines import decode
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.inputs import (
    DEVELOPMENT_SPLITS,
    AssetInput,
    Dataset,
    FrozenIndex,
)
from coframe_evaluation.shot_baselines.preprocess import image_setup, probe_stream
from coframe_evaluation.shot_dataset.frames import FrameAsset, probe_frame_records
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import FrameIndexSummary
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

SAMPLE_SECONDS = 0.02
REPRESENTATIVE = "syn-camera-pan"


class Counters(ctypes.Structure):
    _fields_ = [
        ("cb", win.DWORD),
        ("faults", win.DWORD),
        ("peak_working_set", ctypes.c_size_t),
        ("working_set", ctypes.c_size_t),
        *[
            (key, ctypes.c_size_t)
            for key in (
                "peak_paged_pool",
                "paged_pool",
                "peak_nonpaged_pool",
                "nonpaged_pool",
                "pagefile",
                "peak_pagefile",
            )
        ],
    ]


class IoCounters(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_ulonglong)
        for name in (
            "read_ops",
            "write_ops",
            "other_ops",
            "read_bytes",
            "write_bytes",
            "other_bytes",
        )
    ]


class ProcessScope:
    def __init__(self, pid):
        self.pid = pid
        self.dll = ctypes.WinDLL("kernel32", use_last_error=True)
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        self.dll.OpenProcess.argtypes = (win.DWORD, win.BOOL, win.DWORD)
        self.dll.OpenProcess.restype = win.HANDLE
        self.dll.CloseHandle.argtypes = (win.HANDLE,)
        self.dll.GetProcessTimes.argtypes = (
            win.HANDLE,
            *([ctypes.POINTER(win.FILETIME)] * 4),
        )
        self.dll.GetProcessIoCounters.argtypes = (win.HANDLE, ctypes.POINTER(IoCounters))
        self.psapi.GetProcessMemoryInfo.argtypes = (
            win.HANDLE,
            ctypes.POINTER(Counters),
            win.DWORD,
        )
        self.handle = self.dll.OpenProcess(0x410, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.initial_cpu = self.cpu_seconds()
        self.initial_io = self.io_bytes()
        self.sampled_peak = 0
        self.os_peak = 0

    def cpu_seconds(self):
        times = [win.FILETIME() for _ in range(4)]
        if not self.dll.GetProcessTimes(self.handle, *map(ctypes.byref, times)):
            raise ctypes.WinError(ctypes.get_last_error())
        ticks = sum((item.dwHighDateTime << 32) + item.dwLowDateTime for item in times[2:])
        return ticks / 10_000_000

    def sample(self):
        values = Counters()
        values.cb = ctypes.sizeof(values)
        if self.psapi.GetProcessMemoryInfo(self.handle, ctypes.byref(values), values.cb):
            self.sampled_peak = max(self.sampled_peak, values.working_set)
            self.os_peak = max(self.os_peak, values.peak_working_set)
            return values.working_set
        return 0

    def report(self):
        read, written = self.io_bytes()
        return {
            "sampled_peak_working_set_bytes": self.sampled_peak,
            "os_lifetime_peak_working_set_bytes": self.os_peak,
            "cpu_seconds": self.cpu_seconds() - self.initial_cpu,
            "io_read_transfer_bytes": read - self.initial_io[0],
            "io_write_transfer_bytes": written - self.initial_io[1],
        }

    def io_bytes(self):
        values = IoCounters()
        if not self.dll.GetProcessIoCounters(self.handle, ctypes.byref(values)):
            raise ctypes.WinError(ctypes.get_last_error())
        return values.read_bytes, values.write_bytes

    def close(self):
        self.dll.CloseHandle(self.handle)


def _measure(asset, tools, settings):
    python = ProcessScope(os.getpid())
    child = None
    process = None
    peak_combined = 0
    samples = 0
    stop = threading.Event()
    popen = subprocess.Popen

    def watch(*args, **kwargs):
        nonlocal child, process
        opened = popen(*args, **kwargs)
        if Path(args[0][0]).name.lower() == "ffmpeg.exe":
            process = opened
            child = ProcessScope(opened.pid)
            child.initial_cpu = 0
            child.initial_io = (0, 0)
        return opened

    def sample():
        nonlocal peak_combined, samples
        current_child = child
        peak_combined = max(
            peak_combined,
            python.sample() + (current_child.sample() if current_child else 0),
        )
        samples += 1

    def sample_loop():
        while not stop.is_set():
            sample()
            stop.wait(SAMPLE_SECONDS)

    timing = DecodeTiming()
    digest = hashlib.sha256()
    start = time.perf_counter()
    thread = threading.Thread(target=sample_loop)
    thread.start()
    count = 0
    last = None
    try:
        with patch.object(decode.subprocess, "Popen", watch):
            for frame in decode.decode_asset(asset, tools, settings, timing):
                count += 1
                last = frame.metadata
                digest.update(frame.pixels)
        wall = time.perf_counter() - start
    finally:
        stop.set()
        thread.join()
    try:
        assert last is not None and child is not None and process is not None
        assert process.poll() == 0 and process.stdout.closed and process.stderr.closed
        identity = last.identity
        assert identity.duration_pts is not None
        duration = Fraction(identity.duration_pts * identity.time_base_num, identity.time_base_den)
        video = float(identity.relative_time + duration)
        python_stats = python.report()
        ffmpeg_stats = child.report()
        return {
            "frames": count,
            "source_size_bytes": asset.path.stat().st_size,
            "frame_index_sha256": asset.index.summary.index_sha256,
            "source_sha256": asset.index.summary.source_sha256,
            "pixel_sha256": digest.hexdigest(),
            "source_dimensions": [last.image.source_width, last.image.source_height],
            "input_dimensions": [last.image.width, last.image.height],
            "video_seconds": video,
            "seconds": wall,
            "decode_seconds": timing.decode_seconds,
            "sha256_seconds": timing.sha256_seconds,
            "probe_index_seconds": timing.probe_and_index_seconds,
            "fps": count / wall,
            "decode_fps": count / timing.decode_seconds,
            "rtf": wall / video,
            "thread_settings": {
                "decode": settings.threads,
                "filter": settings.threads,
                "encode": 1,
            },
            "python": python_stats,
            "ffmpeg": ffmpeg_stats,
            "mean_cpu_percent_one_core": (python_stats["cpu_seconds"] + ffmpeg_stats["cpu_seconds"])
            / wall
            * 100,
            "combined_sampled_peak_working_set_bytes": peak_combined,
            "samples": samples,
            "sample_interval_seconds": SAMPLE_SECONDS,
            "ffmpeg_exit": process.returncode,
            "pipes_closed": True,
        }
    finally:
        python.close()
        if child:
            child.close()


def _scale_probe(asset, tools, settings):
    stream = probe_stream(tools, asset.path, asset.index, settings.timeout_seconds)
    setup = image_setup(stream, settings.long_edge, synthetic=asset.synthetic)
    command = decode.decode_command(tools.ffmpeg, asset, setup, settings)
    graph = command.index("-vf") + 1
    command[graph] = setup.filters.replace(",scale=", ",bench=start,scale=").replace(
        ",setsar=1", ",bench=stop,setsar=1"
    )
    result = subprocess.run(  # noqa: S603
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=120
    )
    samples = [
        float(value)
        for value in re.findall(rb"\[Parsed_bench_\d+ @ [^\]]+\] t:([0-9.]+)", result.stderr)
    ]
    if len(samples) != asset.index.summary.frame_count:
        raise RuntimeError("Scale benchmark produced an unexpected sample count")
    return samples


def _long_video(tools, root):
    path = root / "long-60s.mp4"
    index_path = path.with_suffix(".jsonl")
    summary_path = path.with_suffix(".summary.json")
    if not summary_path.exists():
        root.mkdir(parents=True, exist_ok=True)
        subprocess.run(  # noqa: S603
            [
                str(tools.ffmpeg),
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x360:rate=24:duration=60",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-bf",
                "2",
                "-threads",
                "1",
                str(path),
            ],
            check=True,
            timeout=120,
        )
        source_sha = sha256_file(path)
        rows = probe_frame_records(FrameAsset("benchmark-long-60s", source_sha, path), tools)
        write_jsonl(index_path, [row.model_dump(mode="json") for row in rows])
        first, last = rows[0], rows[-1]
        write_json(
            summary_path,
            {
                "schema_version": "coframe.frame-index-summary/v1",
                "asset_id": first.asset_id,
                "source_sha256": source_sha,
                "stream_index": first.stream_index,
                "frame_count": len(rows),
                "first_pts": first.pts,
                "last_pts": last.pts,
                "time_base_num": first.time_base_num,
                "time_base_den": first.time_base_den,
                "index_sha256": sha256_file(index_path),
                "ffprobe_version": tools.ffprobe_version,
                "generated_at_utc": "2026-12-04T00:00:00Z",
            },
        )
    return AssetInput(
        path,
        FrozenIndex(index_path, FrameIndexSummary.model_validate_json(summary_path.read_bytes())),
        True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("representative", "long"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    repo = Path.cwd()
    if args.worker:
        tools = MediaToolchain.load(repo)
        dataset = Dataset(DatasetPaths.from_repo(repo))
        settings = DecodeSettings()
        asset = (
            dataset.open_asset(REPRESENTATIVE, DEVELOPMENT_SPLITS, allow_public=False)
            if args.worker == "representative"
            else _long_video(tools, repo / ".tools/shot-input-fixtures/benchmark")
        )
        profiles = []
        for mode in ("fresh-python", "warm-repeat"):
            profiles.append(
                {"mode": mode, "profile": args.worker, **_measure(asset, tools, settings)}
            )
        for row in profiles:
            if row["profile"] == "representative":
                row["scale_filter_seconds_per_frame"] = _scale_probe(asset, tools, settings)
        print(json.dumps(profiles))
        return
    if args.output is None:
        parser.error("--output is required")
    results = []
    for trial in range(1, 4):
        for profile in ("representative", "long"):
            data = subprocess.check_output(  # noqa: S603
                [sys.executable, "-B", __file__, "--worker", profile],
                timeout=180,
            )
            results.extend({"trial": trial, **row} for row in json.loads(data))
    write_json(
        args.output,
        {
            "schema_version": "coframe.shot-input-performance/v1",
            "system": platform.platform(),
            "architecture": platform.machine(),
            "cpu_logical": os.cpu_count(),
            "python": platform.python_version(),
            "cpu_processor": os.environ.get("COFRAME_BENCHMARK_CPU", platform.processor()),
            "samples": results,
        },
    )


if __name__ == "__main__":
    main()
