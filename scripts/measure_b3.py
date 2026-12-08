"""Measure B3 on the same representative asset and resolutions as B1 and B2."""

import argparse
import json
import os
import platform
import subprocess
import sys
import threading
import time
from contextlib import closing
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import cv2
import scenedetect  # type: ignore[import-untyped]
from scripts.measure_shot_input import SAMPLE_SECONDS, ProcessScope

from coframe_evaluation.shot_baselines.b1_evaluation import percentile
from coframe_evaluation.shot_baselines.b3_runner import read_frozen_config
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import Dataset
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.b3_pyscenedetect import B3Detector

ASSET = "syn-hard-cut-rapid"


def measure(dataset, tools, parameters, edge):
    source = dataset.open_asset(ASSET, frozenset({"train"}), allow_public=False)
    settings = DecodeSettings(long_edge=edge)
    timing = DecodeTiming()
    python = ProcessScope(os.getpid())
    process = ffmpeg = last = None
    samples = peak = 0
    phase = threading.Event()
    intervals = []
    popen = subprocess.Popen

    def track(*args, **kwargs):
        nonlocal process, ffmpeg
        child = popen(*args, **kwargs)
        command = args[0]
        if Path(command[0]).name.lower() == "ffmpeg.exe" and command[-1] == "pipe:1":
            process = child
            ffmpeg = ProcessScope(child.pid)
            ffmpeg.initial_cpu = 0
            ffmpeg.initial_io = (0, 0)
        return child

    def sample():
        nonlocal samples, peak
        while not phase.is_set():
            child = ffmpeg
            peak = max(peak, python.sample() + (child.sample() if child else 0))
            samples += 1
            phase.wait(SAMPLE_SECONDS)

    def timed(frames):
        nonlocal last
        for frame in frames:
            last = frame.metadata
            before = time.perf_counter_ns()
            yield frame
            intervals.append((time.perf_counter_ns() - before) / 1_000_000)

    observer = threading.Thread(target=sample)
    observer.start()
    try:
        start = time.perf_counter()
        with (
            patch.object(subprocess, "Popen", track),
            closing(decode_asset(source, tools, settings, timing)) as frames,
        ):
            events = sum(1 for _ in B3Detector().detect(timed(frames), parameters.as_parameters()))
        wall = time.perf_counter() - start
    finally:
        phase.set()
        observer.join()
        try:
            python_stats = python.report()
            ffmpeg_stats = ffmpeg.report() if ffmpeg is not None else None
        finally:
            python.close()
            if ffmpeg is not None:
                ffmpeg.close()
    assert last is not None and len(intervals) == source.index.summary.frame_count
    assert process is not None and process.poll() == 0 and ffmpeg_stats is not None
    assert process.stdout.closed and process.stderr.closed
    identity = last.identity
    assert identity.duration_pts is not None
    duration = float(
        identity.relative_time
        + Fraction(identity.duration_pts * identity.time_base_num, identity.time_base_den)
    )
    count = len(intervals)
    return {
        "asset_id": ASSET,
        "config_sha256": parameters.sha256,
        "detector_version": scenedetect.__version__,
        "source_sha256": source.index.summary.source_sha256,
        "source_dimensions": [last.image.source_width, last.image.source_height],
        "input_dimensions": [last.image.width, last.image.height],
        "video_seconds": duration,
        "long_edge": edge,
        "frames": count,
        "candidates": events,
        "wall_seconds": wall,
        "end_to_end_fps": count / wall,
        "rtf": wall / duration,
        "detector_ms_by_frame": intervals,
        "detector_fps": 1000 * count / sum(intervals),
        "detector_p50_ms": percentile(intervals, 0.5),
        "detector_p95_ms": percentile(intervals, 0.95),
        "sha256_seconds": timing.sha256_seconds,
        "python": python_stats,
        "ffmpeg": ffmpeg_stats,
        "mean_cpu_percent_one_logical_core": (
            100 * (python_stats["cpu_seconds"] + ffmpeg_stats["cpu_seconds"]) / wall
        ),
        "combined_sampled_peak_working_set_bytes": peak,
        "resource_samples": samples,
        "resource_sample_seconds": SAMPLE_SECONDS,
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
    if args.worker:
        dataset = Dataset(DatasetPaths.from_repo(repo))
        tools = MediaToolchain.load(repo)
        _, parameters, _ = read_frozen_config(repo)
        cv2.setNumThreads(1)
        cv2.ocl.setUseOpenCL(False)
        print(
            json.dumps(
                [
                    {"mode": mode, **measure(dataset, tools, parameters, args.worker)}
                    for mode in ("fresh-python", "warm-repeat")
                ]
            )
        )
        return
    if args.output is None:
        parser.error("--output is required")
    samples = []
    for trial in range(1, 4):
        for edge in (128, 256, 512):
            result = subprocess.check_output(  # noqa: S603
                [sys.executable, "-B", __file__, "--worker", str(edge)], timeout=90
            )
            samples.extend({"trial": trial, **row} for row in json.loads(result))
    write_json(
        args.output,
        {
            "schema_version": "coframe.b3-performance/v1",
            "platform": platform.platform(),
            "logical_cpus": os.cpu_count(),
            "cpu": os.environ.get("COFRAME_BENCHMARK_CPU", platform.processor()),
            "python": platform.python_version(),
            "opencv": cv2.__version__,
            "scenedetect": scenedetect.__version__,
            "ffmpeg_version": MediaToolchain.load(repo).ffmpeg_version,
            "samples": samples,
        },
    )


if __name__ == "__main__":
    main()
