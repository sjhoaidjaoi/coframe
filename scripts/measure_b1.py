"""Measure B1 on authorized synthetic media at three input resolutions on Windows."""

import argparse
import json
import os
import platform
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import cv2
from scripts.measure_shot_input import SAMPLE_SECONDS, ProcessScope

from coframe_evaluation.shot_baselines.b1_evaluation import percentile
from coframe_evaluation.shot_baselines.b1_runner import read_frozen_config
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import Dataset
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.b1_grayscale_diff import B1Detector

REPRESENTATIVE = "syn-hard-cut-rapid"


def measure(dataset, tools, parameters, long_edge):
    asset = dataset.open_asset(REPRESENTATIVE, frozenset({"train"}), allow_public=False)
    settings = DecodeSettings(long_edge=long_edge)
    timing = DecodeTiming()
    python = ProcessScope(os.getpid())
    child = process = None
    max_combined = sample_count = 0
    stop = threading.Event()
    popen = subprocess.Popen

    def track(*args, **kwargs):
        nonlocal child, process
        started = popen(*args, **kwargs)
        command = args[0]
        if Path(command[0]).name.lower() == "ffmpeg.exe" and command[-1] == "pipe:1":
            process = started
            child = ProcessScope(started.pid)
            child.initial_cpu = 0
            child.initial_io = (0, 0)
        return started

    def sample():
        nonlocal max_combined, sample_count
        while not stop.is_set():
            ffmpeg = child
            combined = python.sample() + (ffmpeg.sample() if ffmpeg is not None else 0)
            max_combined = max(max_combined, combined)
            sample_count += 1
            stop.wait(SAMPLE_SECONDS)

    frames = 0
    last = None
    frame_cost_ms = []

    def timed_input(source):
        nonlocal frames, last
        for frame in source:
            frames += 1
            last = frame.metadata
            before = time.perf_counter_ns()
            yield frame
            frame_cost_ms.append((time.perf_counter_ns() - before) / 1_000_000)

    thread = threading.Thread(target=sample)
    thread.start()
    try:
        start = time.perf_counter()
        with (
            patch.object(subprocess, "Popen", track),
            closing(decode_asset(asset, tools, settings, timing)) as stream,
        ):
            detected = sum(1 for _ in B1Detector().detect(timed_input(stream), parameters))
        elapsed = time.perf_counter() - start
    finally:
        stop.set()
        thread.join()
        try:
            python_stats = python.report()
            ffmpeg_stats = child.report() if child else None
        finally:
            python.close()
            if child is not None:
                child.close()
    assert last is not None and len(frame_cost_ms) == frames
    assert process is not None and process.poll() == 0 and ffmpeg_stats is not None
    assert process.stdout.closed and process.stderr.closed
    identity = last.identity
    assert identity.duration_pts is not None
    video_seconds = float(
        identity.relative_time
        + identity.duration_pts * identity.time_base_num / identity.time_base_den
    )
    return {
        "asset_id": REPRESENTATIVE,
        "long_edge": long_edge,
        "source_size_bytes": asset.path.stat().st_size,
        "source_sha256": asset.index.summary.source_sha256,
        "input_dimensions": [last.image.width, last.image.height],
        "source_dimensions": [last.image.source_width, last.image.source_height],
        "frames": frames,
        "candidates": detected,
        "video_seconds": video_seconds,
        "wall_seconds": elapsed,
        "end_to_end_fps": frames / elapsed,
        "rtf": elapsed / video_seconds,
        "detector_ms_by_frame": frame_cost_ms,
        "detector_p50_ms": percentile(frame_cost_ms, 0.50),
        "detector_p95_ms": percentile(frame_cost_ms, 0.95),
        "detector_fps": 1000 * frames / sum(frame_cost_ms),
        "sha256_seconds": timing.sha256_seconds,
        "python": python_stats,
        "ffmpeg": ffmpeg_stats,
        "mean_cpu_percent_one_logical_core": (
            (python_stats["cpu_seconds"] + ffmpeg_stats["cpu_seconds"]) / elapsed * 100
        ),
        "combined_sampled_peak_working_set_bytes": max_combined,
        "resource_sample_seconds": SAMPLE_SECONDS,
        "resource_samples": sample_count,
        "opencv_threads": cv2.getNumThreads(),
        "ffmpeg_decoder_and_filter_threads": settings.threads,
        "ffmpeg_exit": process.returncode,
        "pipes_closed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=int, choices=(128, 256, 512))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    repo = Path.cwd()
    if args.worker is not None:
        tools = MediaToolchain.load(repo)
        dataset = Dataset(DatasetPaths.from_repo(repo))
        parameters, _ = read_frozen_config(repo)
        cv2.setNumThreads(1)
        cv2.ocl.setUseOpenCL(False)
        rows = [
            {
                "mode": mode,
                "config_sha256": parameters.sha256,
                **measure(
                    dataset,
                    tools,
                    parameters.as_parameters(),
                    args.worker,
                ),
            }
            for mode in ("fresh-python", "warm-repeat")
        ]
        print(json.dumps(rows))
        return
    if args.output is None:
        parser.error("--output is required")
    samples = []
    for trial in range(1, 4):
        for long_edge in (128, 256, 512):
            raw = subprocess.check_output(  # noqa: S603
                [sys.executable, "-B", __file__, "--worker", str(long_edge)],
                timeout=90,
            )
            samples.extend({"trial": trial, **row} for row in json.loads(raw))
    write_json(
        args.output,
        {
            "schema_version": "coframe.b1-performance/v1",
            "platform": platform.platform(),
            "cpu": os.environ.get("COFRAME_BENCHMARK_CPU", platform.processor()),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "opencv": cv2.__version__,
            "ffmpeg_version": MediaToolchain.load(repo).ffmpeg_version,
            "samples": samples,
        },
    )


if __name__ == "__main__":
    main()
