"""Measure one CoShot PERF-01 trial in a fresh process."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import platform
import subprocess
from collections import defaultdict, deque
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter
from typing import Any
from unittest.mock import patch

import cv2
import numpy as np

from coframe_evaluation.coshot.experiment import _decode_provisional_colour, load_split
from coframe_evaluation.coshot_phase03123.performance import (
    ComputeProfile,
    _ffmpeg_replay,
    _in_process,
    _open_windows_process,
    _windows_process_metrics,
)
from coframe_evaluation.coshot_phase03124.config import load_final_config
from coframe_evaluation.shot_baselines.decode import (
    FRAME,
    SHOWINFO,
    DecodeTiming,
    decode_asset,
    decode_command,
)
from coframe_evaluation.shot_baselines.preprocess import image_setup, probe_stream
from coframe_evaluation.shot_dataset.coshot_collection import ROOT, IndexedAsset
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource
from coshot import detector
from coshot_explain import fusion as base_fusion
from coshot_explain_v023 import fusion as version_fusion
from coshot_explain_v023.fusion import Decision, EvidenceFusion
from coshot_explain_v023.intervals import build_shot_intervals
from shot_baselines.contracts import FrameSample

DATASET = ROOT / ".tools/phase-03-1-2-4/performance-long"
ASSET = "perf03124-30min-720p30"
CORE = getattr(version_fusion, "OptimizedCoShot", detector.CoShot)
CORE_MODULE = import_module(CORE.__module__)
SCAN_MODULE = version_fusion if CORE is not detector.CoShot else base_fusion


class Timings:
    def __init__(self) -> None:
        self.samples: dict[str, list[float]] = defaultdict(list)

    def measure(self, name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def measured(*args: Any, **kwargs: Any) -> Any:
            started = perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                self.samples[name].append(perf_counter() - started)

        return measured

    def summarize(self) -> dict[str, dict[str, object]]:
        return {
            name: {
                "calls": len(values),
                "seconds": sum(values),
                "p50_ms": float(np.percentile(values, 50) * 1000),
                "p95_ms": float(np.percentile(values, 95) * 1000),
                "p99_ms": float(np.percentile(values, 99) * 1000),
            }
            for name, values in sorted(self.samples.items())
        }


def _profile_prefix(
    row: IndexedAsset, tools: MediaToolchain, length: int, stats_path: Path, *, cprofile: bool
) -> dict[str, object]:
    settings, fusion = ComputeProfile.load().apply()
    processor = EvidenceFusion(load_final_config()[0], fusion)
    asset = row.open(DATASET, "train")
    timings = Timings()
    decoder_timing = DecodeTiming()
    decisions: list[str] = []

    def read_prefix(decoded: Iterator[FrameSample]) -> Iterable[FrameSample]:
        read_frame = timings.measure("decoder_next", decoded.__next__)
        for _ in range(length):
            yield read_frame()

    def emit(decision: Decision) -> None:
        decisions.append(serialize(decision))

    serialize = timings.measure("decision_serialization", Decision.model_dump_json)
    timed_min = timings.measure("anchor_search", min)
    reverse_deque = type(reversed(deque()))

    def profile_min(*args: Any, **kwargs: Any) -> Any:
        if isinstance(args[0], reverse_deque) and "key" in kwargs:
            return timed_min(*args, **kwargs)
        return min(*args, **kwargs)

    stages = (
        (CORE, "_signal", "core_signal_total"),
        (CORE_MODULE, "_background", "background_median_and_mad"),
        (CORE_MODULE, "_compare", "feature_distances"),
        (CORE_MODULE, "_reduce", "candidate_reduction"),
        (detector, "extract", "core_feature_extract"),
        (detector.CoShot, "_proposal", "core_candidate_proposal"),
        (detector.CoShot, "_validate", "core_candidate_validation"),
        (SCAN_MODULE, "observe", "fusion_observation"),
        (EvidenceFusion, "_review", "fusion_candidate_review"),
        (EvidenceFusion, "_decision", "fusion_decision_construction"),
        (cv2, "cvtColor", "opencv_colour_conversion"),
        (cv2, "resize", "opencv_resize"),
    )
    with (
        ExitStack() as active,
        closing(decode_asset(asset, tools, settings, decoder_timing)) as raw,
    ):
        for owner, method, label in stages:
            measure = timings.measure(label, getattr(owner, method))
            active.enter_context(patch.object(owner, method, measure))
        if nearest := getattr(CORE_MODULE, "_nearest_anchor", None):
            active.enter_context(
                patch.object(
                    CORE_MODULE, "_nearest_anchor", timings.measure("anchor_search", nearest)
                )
            )
        else:
            active.enter_context(patch.object(CORE_MODULE, "min", profile_min, create=True))
        prefix = read_prefix(raw)
        started = perf_counter()
        if cprofile:
            profile = cProfile.Profile()
            profile.runcall(processor.scan, prefix, emit)
            profile.dump_stats(stats_path)
        else:
            processor.scan(prefix, emit)
        wall = perf_counter() - started
    return {
        "wall_seconds": wall,
        "processed": processor.frames_processed,
        "decisions": len(decisions),
        "initial_sha256_seconds": decoder_timing.sha256_seconds,
        "probe_and_index_seconds": decoder_timing.probe_and_index_seconds,
        "cprofile": cprofile,
        "stages": timings.summarize(),
    }


def _verify_outputs(args: argparse.Namespace, tools: MediaToolchain) -> dict[str, object]:
    base, config = load_final_config()
    settings, _ = ComputeProfile.load().apply()
    rows = load_split(args.verify_dataset, args.split)
    if args.asset_id:
        rows = [row for row in rows if row.asset_id == args.asset_id]
    if not rows:
        raise ValueError("No verification assets were selected")
    timings = Timings()
    results = {}
    build_intervals = timings.measure("validated_interval_construction", build_shot_intervals)
    serialize = timings.measure("decision_serialization", Decision.model_dump_json)
    decode = _decode_provisional_colour if args.provisional_colour else decode_asset
    for row in rows:
        asset = row.open(args.verify_dataset, args.split)
        processor = EvidenceFusion(base, config)
        decisions: list[str] = []

        def emit(decision: Decision, sink: list[str] = decisions) -> None:
            sink.append(serialize(decision))

        with closing(decode(asset, tools, settings, DecodeTiming())) as frames:
            processor.scan(frames, emit)
        if processor.frames_processed != row.index.frame_count:
            raise ValueError(f"Frame count differs from verified index: {row.asset_id}")
        intervals = build_intervals(
            list(asset.index.records()),
            [Decision.model_validate_json(item).model_dump(mode="json") for item in decisions],
            detector_version="coframe.coshot/v0.2.3",
            config_sha256=config.sha256,
        )
        results[row.asset_id] = {
            "source_sha256": row.index.source_sha256,
            "index_sha256": row.index.index_sha256,
            "processed": processor.frames_processed,
            "motion_attempts": processor.motion_attempts,
            "decisions": decisions,
            "intervals": [interval.model_dump_json() for interval in intervals],
        }
    return {"config_sha256": config.sha256, "assets": results, "stages": timings.summarize()}


def _source_decode(row: IndexedAsset, tools: MediaToolchain) -> dict[str, object]:
    """Replay the source decoder with ordinal logs and a null sink, before scaling to BGR."""
    settings, _ = ComputeProfile.load().apply()
    asset = row.open(DATASET, "train")
    source = VerifiedSource.verify(asset.path, row.index.source_sha256)
    stream = probe_stream(tools, asset.path, asset.index, settings.timeout_seconds)
    setup = image_setup(stream, settings.long_edge, synthetic=asset.synthetic)
    command = decode_command(tools.ffmpeg, asset, setup, settings)
    command = [
        *command[: command.index("-vf")],
        "-vf",
        "showinfo@source=checksum=0",
        "-fps_mode",
        "passthrough",
        "-f",
        "null",
        "-",
    ]
    started = perf_counter()
    with (
        TemporaryFile() as logs,
        subprocess.Popen(  # noqa: S603 - pinned executable and validated local assets
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=logs
        ) as process,
    ):
        kernel, handle = _open_windows_process(process)
        try:
            try:
                exit_code = process.wait(timeout=settings.timeout_seconds)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
            if exit_code != 0:
                raise RuntimeError("Source decoder replay failed")
            cpu, peak = _windows_process_metrics(kernel, handle)
            wall = perf_counter() - started
        finally:
            kernel.CloseHandle(handle)
        logs.seek(0)
        count = 0
        for line in logs:
            header = SHOWINFO.match(line)
            if header is not None and header[1] == b"source" and (frame := FRAME.match(header[2])):
                if int(frame[1]) != count:
                    raise ValueError("Non-contiguous frame ordinal in source decoder replay")
                count += 1
    source.reverify()
    if count != row.index.frame_count:
        raise ValueError("Source decoder replay did not process every frame")
    return {
        "processed": count,
        "ffmpeg_cpu_seconds": cpu,
        "ffmpeg_wall_seconds": wall,
        "ffmpeg_peak_working_set_bytes": peak,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--asset-id")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--decoder-only", action="store_true")
    mode.add_argument("--source-decode-only", action="store_true")
    mode.add_argument("--profile-frames", type=int)
    mode.add_argument("--verify-dataset", type=Path)
    parser.add_argument("--cprofile", action="store_true")
    parser.add_argument("--split", choices=("train", "validation"), default="validation")
    parser.add_argument("--provisional-colour", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    tools = MediaToolchain.load(ROOT)
    if args.verify_dataset:
        write_json(args.output, _verify_outputs(args, tools), overwrite=False)
        return
    asset_id = args.asset_id or ASSET
    row = next(row for row in load_split(DATASET, "train") if row.asset_id == asset_id)
    if args.decoder_only:
        settings, _ = ComputeProfile.load().apply()
        measurement = _ffmpeg_replay(row, DATASET, tools, settings)
    elif args.source_decode_only:
        measurement = _source_decode(row, tools)
    elif args.profile_frames is not None:
        if not 1 <= args.profile_frames <= row.index.frame_count:
            raise ValueError("Profile frame limit is outside the source frame count")
        measurement = _profile_prefix(
            row,
            tools,
            args.profile_frames,
            args.output.with_suffix(".pstats"),
            cprofile=args.cprofile,
        )
    else:
        measurement = _in_process(row, DATASET, tools)
        if measurement["processed"] != row.index.frame_count:
            raise RuntimeError("Benchmark did not process the full verified frame index")
    write_json(
        args.output,
        {
            "asset_id": row.asset_id,
            "source_sha256": row.index.source_sha256,
            "detector_sha256": hashlib.sha256(Path(CORE_MODULE.__file__).read_bytes()).hexdigest(),
            "fusion_sha256": hashlib.sha256(Path(version_fusion.__file__).read_bytes()).hexdigest(),
            "runtime": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "numpy": np.__version__,
                "opencv": cv2.__version__,
            },
            **measurement,
        },
        overwrite=False,
    )


if __name__ == "__main__":
    main()
