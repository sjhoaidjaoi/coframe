"""Run frozen B1/B2/B3 detectors on supplemental real and synthetic validation."""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, ToolchainError, sha256_file
from shot_baselines.b1_grayscale_diff import ALGORITHM_VERSION as B1_VERSION
from shot_baselines.b1_grayscale_diff import B1Detector, B1InputError
from shot_baselines.b2_hsv_histogram import ALGORITHM_VERSION as B2_VERSION
from shot_baselines.b2_hsv_histogram import B2Detector, B2InputError
from shot_baselines.b3_pyscenedetect import ALGORITHM_VERSION as B3_VERSION
from shot_baselines.b3_pyscenedetect import B3Detector, B3InputError
from shot_baselines.contracts import FrameSample

from .b1_runner import read_frozen_config as read_b1_config
from .b2_runner import read_frozen_config as read_b2_config
from .b3_runner import read_frozen_config as read_b3_config
from .batch import EXPERIMENT_LOCK, SAFE_RUN_ID, _code_identity
from .decode import DecodeSettings, DecodeTiming
from .inputs import InputError
from .supplemental import PARTITIONS, SupplementalDataset, decode_supplemental_asset

RUN_ROOT = Path(".tools/phase-03-1-1-5-runs")
DETECTORS = ("b1", "b2", "b3")


def _detector_config(repo: Path, detector: str) -> tuple[str, Any, str]:
    if detector == "b1":
        b1_parameters, b1_digest = read_b1_config(repo)
        return "frozen", b1_parameters, b1_digest
    if detector == "b2":
        b2_identifier, b2_parameters, b2_digest = read_b2_config(repo)
        return b2_identifier, b2_parameters, b2_digest
    if detector == "b3":
        b3_identifier, b3_parameters, b3_digest = read_b3_config(repo)
        return b3_identifier, b3_parameters, b3_digest
    raise InputError("SUPPLEMENTAL_DETECTOR_INVALID")


def _detect_rows(frames: Iterator[FrameSample], detector: str, parameters: Any) -> Iterator[bytes]:
    if detector == "b1":
        events = B1Detector().detect(frames, parameters.as_parameters())
    elif detector == "b2":
        events = B2Detector().detect(frames, parameters.as_parameters())
    else:
        events = B3Detector().detect(frames, parameters.as_parameters())
    for event in events:
        yield (event.model_dump_json() + "\n").encode()


def _run_detector(
    dataset: SupplementalDataset,
    tools: MediaToolchain,
    partition: str,
    detector: str,
    output: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    identifier, parameters, config_digest = _detector_config(dataset.repo, detector)
    selected = dataset.select(partition)
    asset_rows = []
    detections = 0
    with TemporaryDirectory(prefix=f".{detector}-", dir=output.parent) as directory:
        stage = Path(directory)
        for position, asset_id in enumerate(selected, start=1):
            start = time.perf_counter()
            cpu = time.process_time()
            asset = dataset.open_asset(asset_id, partition)
            timing = DecodeTiming()
            count = 0

            def counted(frames: Iterator[FrameSample]) -> Iterator[FrameSample]:
                nonlocal count
                for frame in frames:
                    count += 1
                    yield frame

            try:
                with closing(
                    decode_supplemental_asset(asset, tools, DecodeSettings(long_edge=256), timing)
                ) as frames:
                    rows = _detect_rows(counted(frames), detector, parameters)
                    payload = b"".join(rows)
                (stage / f"{asset_id}.jsonl").write_bytes(payload)
                count_rows = payload.count(b"\n")
                detections += count_rows
                status = "DECODE_SUCCESS"
                error = None
            except (InputError, B1InputError, B2InputError, B3InputError) as exc:
                status = getattr(exc, "status", "INPUT_VALIDATION_FAILED")
                error = getattr(exc, "code", str(exc))
                count_rows = None
            asset_rows.append(
                {
                    "asset_id": asset_id,
                    "status": status,
                    "error_code": error,
                    "processed_frames": count,
                    "detection_count": count_rows,
                    "source_sha256": asset.index.summary.source_sha256,
                    "index_sha256": asset.index.summary.index_sha256,
                    "elapsed_seconds": time.perf_counter() - start,
                    "python_cpu_seconds": time.process_time() - cpu,
                    **asdict(timing),
                }
            )
            print(
                json.dumps(
                    {
                        "detector": detector,
                        "position": position,
                        "total": len(selected),
                        "asset_id": asset_id,
                        "status": status,
                        "frames": count,
                        "detections": count_rows,
                    }
                ),
                flush=True,
            )
            if status != "DECODE_SUCCESS":
                break
        if any(row["status"] != "DECODE_SUCCESS" for row in asset_rows):
            write_jsonl(output / f"{detector}-asset-results.jsonl", asset_rows)
            raise InputError("SUPPLEMENTAL_DETECTOR_ASSET_FAILED", "DECODE_FAILED")
        detections_path = output / f"{detector}-detections.jsonl"
        with detections_path.open("xb") as target:
            for asset_id in selected:
                target.write((stage / f"{asset_id}.jsonl").read_bytes())
        summary = {
            "detector": detector,
            "partition": partition,
            "dataset_version": dataset.dataset_version,
            "dataset_manifest_sha256": dataset.manifest_sha256,
            "algorithm_version": {
                "b1": B1_VERSION,
                "b2": B2_VERSION,
                "b3": B3_VERSION,
            }[detector],
            "profile": "frozen",
            "candidate_id": identifier,
            "parameters": parameters.as_parameters(),
            "config_sha256": parameters.sha256,
            "profile_sha256": config_digest,
            "selected_assets": selected,
            "processed_frames": sum(row["processed_frames"] for row in asset_rows),
            "detection_count": detections,
            "detections_sha256": sha256_file(detections_path),
            "decode_settings": asdict(DecodeSettings(long_edge=256)),
            "runtime": {
                "python": platform.python_version(),
                "opencv": cv2.__version__,
                "numpy": np.__version__,
                "ffmpeg": tools.ffmpeg_version,
                "asset_concurrency": 1,
                "experiment_lock_sha256": sha256_file(dataset.repo / EXPERIMENT_LOCK),
            },
            "code": _code_identity(dataset.repo),
        }
        write_jsonl(output / f"{detector}-asset-results.jsonl", asset_rows)
        write_json(output / f"{detector}-run.json", summary)
        return summary, asset_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--partition", choices=sorted(PARTITIONS), required=True)
    parser.add_argument("--detector", action="append", choices=DETECTORS)
    parser.add_argument("--run-id")
    args = parser.parse_args()
    repo = args.repo.resolve()
    run_id = args.run_id or uuid4().hex[:12]
    if SAFE_RUN_ID.fullmatch(run_id) is None:
        print("RUN_ID_INVALID", file=sys.stderr)
        return 2
    output = (repo / RUN_ROOT / run_id).resolve()
    if output.parent != (repo / RUN_ROOT).resolve() or output.exists():
        print("SUPPLEMENTAL_RUN_PATH_UNAVAILABLE", file=sys.stderr)
        return 2
    detectors = args.detector or list(DETECTORS)
    if len(detectors) != len(set(detectors)):
        print("DUPLICATE_DETECTOR", file=sys.stderr)
        return 2
    try:
        dataset = SupplementalDataset(repo)
        tools = MediaToolchain.load(repo)
        cv2.setNumThreads(1)
        cv2.ocl.setUseOpenCL(False)
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".pending-", dir=output.parent) as directory:
            stage = Path(directory)
            for detector in detectors:
                summary, _ = _run_detector(dataset, tools, args.partition, detector, stage)
                print(json.dumps({"completed": detector, "summary": summary["detection_count"]}))
            write_json(
                stage / "run-manifest.json",
                {
                    "schema_version": "coframe.phase03115-baseline-run/v2",
                    "run_id": run_id,
                    "partition": args.partition,
                    "detectors": detectors,
                    "dataset_version": dataset.dataset_version,
                    "dataset_manifest_sha256": dataset.manifest_sha256,
                    "status": "COMPLETE",
                },
            )
            stage.rename(output)
    except (InputError, KeyError, OSError, ToolchainError, ValueError) as exc:
        print(f"SUPPLEMENTAL_RUN_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1
    print(output.relative_to(repo).as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
