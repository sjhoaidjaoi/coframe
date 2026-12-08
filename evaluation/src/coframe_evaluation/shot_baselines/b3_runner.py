"""Run the frozen PySceneDetect ContentDetector baseline with exact frame mapping."""

import argparse
import hashlib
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
import scenedetect

from coframe_evaluation.shot_dataset.jsonio import write_bytes_atomic, write_json, write_jsonl
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, ToolchainError, sha256_file
from shot_baselines.b3_pyscenedetect import (
    ADAPTER_VERSION,
    ALGORITHM_VERSION,
    DETECTOR_CLASS,
    DETECTOR_VERSION,
    B3Detector,
    B3InputError,
    B3Parameters,
)
from shot_baselines.contracts import FrameSample

from .batch import EXPERIMENT_LOCK, SAFE_RUN_ID, _code_identity
from .decode import DecodeSettings, DecodeTiming, decode_asset
from .inputs import DATASET_VERSION, DEVELOPMENT_SPLITS, FROZEN_DIGESTS, Dataset, InputError

CONFIG_PATH = Path("evaluation/configs/b3_pyscenedetect.yaml")
SEARCH_PATH = Path("evaluation/configs/b3_pyscenedetect_search.yaml")
RUN_ROOT = Path(".tools/shot-b3-runs")
CONFIG_SCHEMA = "coframe.b3-config/v1"
SEARCH_SCHEMA = "coframe.b3-search/v1"
SELECTION = ["max_micro_f1_at_100_ms", "min_difficult_negative_fppm", "min_threshold"]


def _configuration(path: Path) -> tuple[dict[str, Any], str]:
    with path.open("rb") as stream:
        raw = stream.read(16_385)
    if len(raw) > 16_384:
        raise ValueError("B3 configuration exceeds its size limit")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or parsed.get("algorithm_version") != ALGORITHM_VERSION:
        raise ValueError("Invalid B3 configuration")
    return parsed, hashlib.sha256(raw).hexdigest()


def read_search(repo: Path) -> tuple[dict[str, B3Parameters], str]:
    profile, digest = _configuration(repo / SEARCH_PATH)
    fixed = profile.get("fixed_parameters")
    thresholds = profile.get("thresholds")
    if (
        profile.get("schema_version") != SEARCH_SCHEMA
        or profile.get("selection_split") != "train"
        or profile.get("selection_order") != SELECTION
        or profile.get("detector_version") != DETECTOR_VERSION
        or profile.get("detector_class") != DETECTOR_CLASS
        or profile.get("adapter_version") != ADAPTER_VERSION
        or not isinstance(fixed, dict)
        or not isinstance(thresholds, list)
    ):
        raise ValueError("Invalid B3 train search protocol")
    grid: dict[str, B3Parameters] = {}
    for threshold in thresholds:
        parameters = B3Parameters.from_mapping({**fixed, "threshold": threshold})
        if (
            parameters.filter_mode != "MERGE"
            or parameters.luma_only
            or parameters.kernel_size is not None
            or parameters.min_scene_len_seconds != 0.6
            or (
                parameters.delta_hue,
                parameters.delta_sat,
                parameters.delta_lum,
                parameters.delta_edges,
            )
            != (1.0, 1.0, 1.0, 0.0)
        ):
            raise ValueError("B3 search changed a frozen ContentDetector parameter")
        identifier = f"content-t{parameters.threshold:03.0f}"
        if identifier in grid:
            raise ValueError("Duplicate B3 search candidate")
        grid[identifier] = parameters
    if not grid:
        raise ValueError("Empty B3 train threshold grid")
    return grid, digest


def read_frozen_config(repo: Path) -> tuple[str, B3Parameters, str]:
    config, digest = _configuration(repo / CONFIG_PATH)
    grid, search_hash = read_search(repo)
    identifier = config["candidate_id"]
    parameters = B3Parameters.from_mapping(config["parameters"])
    if (
        config["schema_version"] != CONFIG_SCHEMA
        or config["selected_on"] != "train"
        or config["search_sha256"] != search_hash
        or parameters != grid.get(identifier)
        or parameters.sha256 != config["config_sha256"]
    ):
        raise ValueError("Frozen B3 configuration identity mismatch")
    return identifier, parameters, digest


def resolve_profile(repo: Path, split: str, candidate: str | None) -> tuple[str, B3Parameters, str]:
    if split not in DEVELOPMENT_SPLITS:
        raise InputError("SPLIT_FORBIDDEN")
    if candidate is None:
        return read_frozen_config(repo)
    if split != "train":
        raise InputError("B3_SEARCH_TRAIN_ONLY")
    grid, digest = read_search(repo)
    if candidate not in grid:
        raise InputError("B3_UNREGISTERED_TRAIN_CANDIDATE")
    return candidate, grid[candidate], digest


def _detect_asset(
    dataset: Dataset,
    tools: MediaToolchain,
    split: str,
    key: str,
    parameters: B3Parameters,
    output: Path,
) -> dict[str, Any]:
    start = time.perf_counter()
    cpu = time.process_time()
    timing = DecodeTiming()
    frames_seen = events_seen = 0
    status = "DECODE_SUCCESS"
    error = source_hash = index_hash = None
    try:
        asset = dataset.open_asset(key, frozenset({split}), allow_public=False)
        source_hash = asset.index.summary.source_sha256
        index_hash = asset.index.summary.index_sha256

        def counted(frames: Iterator[FrameSample]) -> Iterator[FrameSample]:
            nonlocal frames_seen
            for frame in frames:
                frames_seen += 1
                yield frame

        def rows() -> Iterator[bytes]:
            nonlocal events_seen
            with closing(decode_asset(asset, tools, DecodeSettings(), timing)) as frames:
                for event in B3Detector().detect(counted(frames), parameters.as_parameters()):
                    events_seen += 1
                    yield (event.model_dump_json() + "\n").encode()

        write_bytes_atomic(output, rows())
    except InputError as exc:
        status, error = exc.status, exc.code
    except B3InputError as exc:
        status, error = "INPUT_VALIDATION_FAILED", str(exc)
    except cv2.error:
        status, error = "DECODE_FAILED", "B3_OPENCV_FRAME_ERROR"
    except KeyboardInterrupt:
        status, error = "CANCELLED", "OPERATOR_CANCELLED"
    return {
        "schema_version": "coframe.shot-asset-result/v1",
        "asset_id": key,
        "status": status,
        "error_code": error,
        "input_sha256": source_hash,
        "frame_index_sha256": index_hash,
        "processed_frames": frames_seen,
        "detection_count": events_seen if status == "DECODE_SUCCESS" else None,
        "elapsed_seconds": time.perf_counter() - start,
        "python_cpu_seconds": time.process_time() - cpu,
        **asdict(timing),
    }


def run_detection(
    dataset: Dataset,
    tools: MediaToolchain,
    split: str,
    *,
    candidate: str | None = None,
    run_id: str | None = None,
    asset_ids: list[str] | None = None,
) -> tuple[Path, bool]:
    repo = dataset.paths.repo_root
    identifier, parameters, profile_digest = resolve_profile(repo, split, candidate)
    run_id = uuid4().hex if run_id is None else run_id
    if SAFE_RUN_ID.fullmatch(run_id) is None:
        raise InputError("RUN_ID_INVALID")
    root = repo / RUN_ROOT
    output = root / run_id
    if output.resolve() != output or output.exists():
        raise InputError("B3_RUN_PATH_UNAVAILABLE")
    allowed = dataset.select(frozenset({split}), allow_public=False)
    selected = allowed if asset_ids is None else sorted(asset_ids)
    if not selected or len(selected) != len(set(selected)) or not set(selected) <= set(allowed):
        raise InputError("B3_ASSET_OUTSIDE_SYNTHETIC_DEVELOPMENT_SPLIT")
    root.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    with TemporaryDirectory(prefix=".pending-", dir=root) as stage_name:
        stage = Path(stage_name)
        results: list[dict[str, Any]] = []
        cancelled = False
        with TemporaryDirectory(prefix=".assets-", dir=stage) as asset_name:
            drafts = Path(asset_name)
            for key in selected:
                if cancelled:
                    results.append(
                        {
                            "schema_version": "coframe.shot-asset-result/v1",
                            "asset_id": key,
                            "status": "NOT_RUN",
                            "error_code": "BATCH_CANCELLED",
                            "input_sha256": None,
                            "frame_index_sha256": None,
                            "processed_frames": 0,
                            "detection_count": None,
                            "elapsed_seconds": None,
                            "python_cpu_seconds": None,
                            "sha256_seconds": None,
                            "probe_and_index_seconds": None,
                            "decode_seconds": None,
                        }
                    )
                    continue
                result = _detect_asset(
                    dataset, tools, split, key, parameters, drafts / f"{key}.jsonl"
                )
                results.append(result)
                cancelled = result["status"] == "CANCELLED"

            def committed() -> Iterator[bytes]:
                for row in results:
                    if row["status"] == "DECODE_SUCCESS":
                        with (drafts / f"{row['asset_id']}.jsonl").open("rb") as handle:
                            yield from handle

            write_bytes_atomic(stage / "detections.jsonl", committed())
        failures = [row for row in results if row["status"] != "DECODE_SUCCESS"]
        write_jsonl(stage / "asset-results.jsonl", results)
        write_json(
            stage / "failure-report.json",
            {
                "schema_version": "coframe.shot-failure-report/v1",
                "failures": failures,
            },
        )
        write_json(
            stage / "run-manifest.json",
            {
                "schema_version": "coframe.shot-input-run/v1",
                "run_id": run_id,
                "consumer": ALGORITHM_VERSION,
                "detection_schema": "coframe.shot-detection/v1",
                "detection_status": "CANCELLED"
                if cancelled
                else ("PARTIAL" if failures else "COMPLETE"),
                "dataset_version": DATASET_VERSION,
                "frozen_sha256": FROZEN_DIGESTS,
                "split_policy": [split],
                "split_seed": dataset.seed,
                "selected_assets": selected,
                "settings": asdict(DecodeSettings()),
                "code": _code_identity(repo),
                "algorithm": {
                    "version": ALGORITHM_VERSION,
                    "candidate_id": identifier,
                    "detector_class": DETECTOR_CLASS,
                    "detector_version": DETECTOR_VERSION,
                    "adapter_version": ADAPTER_VERSION,
                    "parameters": parameters.as_parameters(),
                    "config_sha256": parameters.sha256,
                    "profile": "train-grid" if candidate is not None else "frozen",
                    "profile_sha256": profile_digest,
                },
                "toolchain": {
                    "ffmpeg_version": tools.ffmpeg_version,
                    "ffmpeg_sha256": tools.ffmpeg_sha256,
                    "ffprobe_version": tools.ffprobe_version,
                    "ffprobe_sha256": tools.ffprobe_sha256,
                },
                "runtime": {
                    "python": platform.python_version(),
                    "opencv": cv2.__version__,
                    "numpy": np.__version__,
                    "scenedetect": scenedetect.__version__,
                    "architecture": platform.machine(),
                    "opencv_threads": cv2.getNumThreads(),
                    "opencl": cv2.ocl.useOpenCL(),
                    "asset_concurrency": 1,
                    "experiment_lock_sha256": sha256_file(repo / EXPERIMENT_LOCK),
                },
                "detections_sha256": sha256_file(stage / "detections.jsonl"),
                "asset_results_sha256": sha256_file(stage / "asset-results.jsonl"),
            },
        )
        stage.rename(output)
    return output, not failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--split", choices=sorted(DEVELOPMENT_SPLITS), required=True)
    parser.add_argument("--train-candidate")
    parser.add_argument("--run-id")
    parser.add_argument("--asset", action="append")
    args = parser.parse_args()
    repo = args.repo.resolve()
    try:
        dataset = Dataset(DatasetPaths.from_repo(repo))
        output, success = run_detection(
            dataset,
            MediaToolchain.load(repo),
            args.split,
            candidate=args.train_candidate,
            run_id=args.run_id,
            asset_ids=args.asset,
        )
    except InputError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, ToolchainError) as exc:
        print(f"B3_SETUP_ERROR ({type(exc).__name__})", file=sys.stderr)
        return 2
    print(output.relative_to(repo).as_posix())
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
