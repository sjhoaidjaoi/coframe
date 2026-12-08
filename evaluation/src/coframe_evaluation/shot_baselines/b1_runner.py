"""Run B1 on frozen synthetic development media without opening annotations."""

import argparse
import hashlib
import json
import platform
import sys
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from coframe_evaluation.shot_dataset.jsonio import write_bytes_atomic, write_json, write_jsonl
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, ToolchainError, sha256_file
from shot_baselines.b1_grayscale_diff import (
    ALGORITHM_VERSION,
    B1Detector,
    B1InputError,
    B1Parameters,
)
from shot_baselines.contracts import FrameSample

from .batch import EXPERIMENT_LOCK, SAFE_RUN_ID, _code_identity
from .decode import DecodeSettings, DecodeTiming, decode_asset
from .inputs import DATASET_VERSION, DEVELOPMENT_SPLITS, FROZEN_DIGESTS, Dataset, InputError, Status

CONFIG_PATH = Path("evaluation/configs/b1_grayscale_diff.yaml")
SEARCH_PATH = Path("evaluation/configs/b1_grayscale_diff_search.yaml")
CONFIG_SCHEMA = "coframe.b1-config/v1"
SEARCH_SCHEMA = "coframe.b1-threshold-search/v1"
SELECTION_ORDER = ["max_micro_f1_at_100_ms", "min_difficult_negative_fppm", "min_threshold"]
RUN_ROOT = Path(".tools/shot-b1-runs")


def read_configuration(path: Path) -> tuple[dict[str, Any], str]:
    """Read the repository's B1 YAML files, which use the YAML 1.2 JSON subset."""
    with path.open("rb") as handle:
        raw = handle.read(16_385)
    if len(raw) > 16_384:
        raise ValueError("B1 configuration is too large")
    document = json.loads(raw)
    if not isinstance(document, dict) or document.get("algorithm_version") != ALGORITHM_VERSION:
        raise ValueError("Invalid B1 configuration version")
    return document, hashlib.sha256(raw).hexdigest()


def read_search(repo: Path) -> tuple[list[B1Parameters], str]:
    search, digest = read_configuration(repo / SEARCH_PATH)
    if (
        search.get("schema_version") != SEARCH_SCHEMA
        or search.get("split") != "train"
        or search.get("selection") != SELECTION_ORDER
        or not isinstance(search.get("thresholds"), list)
    ):
        raise ValueError("Invalid B1 train threshold grid")
    options = [
        B1Parameters.from_mapping(
            {"threshold": threshold, "changed_pixel_delta": search.get("changed_pixel_delta")}
        )
        for threshold in search["thresholds"]
    ]
    if not options or len(set(options)) != len(options):
        raise ValueError("Empty or duplicate B1 train threshold grid")
    return options, digest


def read_frozen_config(repo: Path) -> tuple[B1Parameters, str]:
    document, digest = read_configuration(repo / CONFIG_PATH)
    options, search_digest = read_search(repo)
    if (
        document.get("schema_version") != CONFIG_SCHEMA
        or document.get("selected_on") != "train"
        or document.get("search_sha256") != search_digest
        or not isinstance(document.get("parameters"), dict)
    ):
        raise ValueError("Invalid frozen B1 configuration")
    config = B1Parameters.from_mapping(document["parameters"])
    if config not in options or config.sha256 != document.get("config_sha256"):
        raise ValueError("Frozen B1 configuration identity mismatch")
    return config, digest


@dataclass(frozen=True, slots=True)
class RunConfig:
    split: str
    parameters: B1Parameters
    profile: str
    profile_sha256: str
    decode: DecodeSettings = field(default_factory=DecodeSettings)

    def __post_init__(self) -> None:
        if self.split not in DEVELOPMENT_SPLITS:
            raise InputError("SPLIT_FORBIDDEN")
        if self.profile not in {"train-grid", "frozen"}:
            raise InputError("B1_CONFIG_PROFILE_INVALID")
        if self.profile == "train-grid" and self.split != "train":
            raise InputError("B1_SEARCH_TRAIN_ONLY")


def _detect_asset(
    dataset: Dataset, tools: MediaToolchain, config: RunConfig, key: str, output: Path
) -> dict[str, Any]:
    start = time.perf_counter()
    cpu_start = time.process_time()
    processed = 0
    candidates = 0
    timing = DecodeTiming()
    status: Status = "DECODE_SUCCESS"
    error = None
    source_digest = None
    index_digest = None
    try:
        asset = dataset.open_asset(key, frozenset({config.split}), allow_public=False)
        source_digest = asset.index.summary.source_sha256
        index_digest = asset.index.summary.index_sha256

        def counted(frames: Iterator[FrameSample]) -> Iterator[FrameSample]:
            nonlocal processed
            for frame in frames:
                processed += 1
                yield frame

        def rows() -> Iterator[bytes]:
            nonlocal candidates
            with closing(decode_asset(asset, tools, config.decode, timing)) as frames:
                for event in B1Detector().detect(
                    counted(frames), config.parameters.as_parameters()
                ):
                    candidates += 1
                    yield (event.model_dump_json() + "\n").encode()

        write_bytes_atomic(output, rows())
    except InputError as exc:
        status, error = exc.status, exc.code
    except B1InputError as exc:
        status, error = "INPUT_VALIDATION_FAILED", str(exc)
    except cv2.error:
        status, error = "DECODE_FAILED", "B1_OPENCV_FRAME_ERROR"
    except KeyboardInterrupt:
        status, error = "CANCELLED", "OPERATOR_CANCELLED"
    return {
        "schema_version": "coframe.shot-asset-result/v1",
        "asset_id": key,
        "status": status,
        "error_code": error,
        "input_sha256": source_digest,
        "frame_index_sha256": index_digest,
        "processed_frames": processed,
        "detection_count": candidates if status == "DECODE_SUCCESS" else None,
        "elapsed_seconds": time.perf_counter() - start,
        "python_cpu_seconds": time.process_time() - cpu_start,
        **asdict(timing),
    }


def run_detection(
    dataset: Dataset,
    tools: MediaToolchain,
    config: RunConfig,
    *,
    run_id: str | None = None,
    asset_ids: list[str] | None = None,
) -> tuple[Path, bool]:
    run_id = uuid4().hex if run_id is None else run_id
    if SAFE_RUN_ID.fullmatch(run_id) is None:
        raise InputError("RUN_ID_INVALID")
    repo = dataset.paths.repo_root
    root = repo / RUN_ROOT
    if root.resolve() != root:
        raise InputError("RUN_ROOT_REDIRECTED")
    root.mkdir(parents=True, exist_ok=True)
    output = root / run_id
    if output.exists():
        raise InputError("RUN_ALREADY_EXISTS")
    allowed = dataset.select(frozenset({config.split}), allow_public=False)
    selected = allowed if asset_ids is None else sorted(asset_ids)
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(allowed):
        raise InputError("B1_ASSET_OUTSIDE_SYNTHETIC_DEVELOPMENT_SPLIT")
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    with TemporaryDirectory(prefix=".pending-", dir=root) as temporary:
        stage = Path(temporary)
        results = []
        cancelled = False
        with TemporaryDirectory(prefix="assets-", dir=stage) as per_asset:
            drafts = Path(per_asset)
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
                result = _detect_asset(dataset, tools, config, key, drafts / f"{key}.jsonl")
                results.append(result)
                cancelled = result["status"] == "CANCELLED"
            failures = [row for row in results if row["status"] != "DECODE_SUCCESS"]

            def committed_detections() -> Iterator[bytes]:
                for row in results:
                    if row["status"] == "DECODE_SUCCESS":
                        with (drafts / f"{row['asset_id']}.jsonl").open("rb") as handle:
                            yield from handle

            write_bytes_atomic(stage / "detections.jsonl", committed_detections())
        write_jsonl(stage / "asset-results.jsonl", results)
        write_json(
            stage / "failure-report.json",
            {
                "schema_version": "coframe.shot-failure-report/v1",
                "failures": [
                    {
                        key: row[key]
                        for key in ("asset_id", "status", "error_code", "processed_frames")
                    }
                    for row in failures
                ],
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
                "split_seed": dataset.seed,
                "split_policy": [config.split],
                "selected_assets": selected,
                "settings": asdict(config.decode),
                "algorithm": {
                    "version": ALGORITHM_VERSION,
                    "parameters": config.parameters.as_parameters(),
                    "config_sha256": config.parameters.sha256,
                    "profile": config.profile,
                    "profile_sha256": config.profile_sha256,
                },
                "code": _code_identity(repo),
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
    parser.add_argument("--asset", action="append", help="Synthetic asset in the selected split")
    parser.add_argument("--run-id", help="New directory name under .tools/shot-b1-runs")
    parser.add_argument("--train-candidate", type=float, help="Threshold from the train-only grid")
    args = parser.parse_args()
    repo = args.repo.resolve()
    try:
        if args.train_candidate is None:
            parameters, digest = read_frozen_config(repo)
            profile = "frozen"
        else:
            options, digest = read_search(repo)
            candidate = next((x for x in options if x.threshold == args.train_candidate), None)
            if candidate is None:
                raise InputError("B1_UNREGISTERED_TRAIN_THRESHOLD")
            parameters = candidate
            profile = "train-grid"
        config = RunConfig(args.split, parameters, profile, digest)
        dataset = Dataset(DatasetPaths.from_repo(repo))
        tools = MediaToolchain.load(repo)
        output, success = run_detection(
            dataset, tools, config, run_id=args.run_id, asset_ids=args.asset
        )
    except InputError as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except (ValueError, ToolchainError, OSError) as exc:
        print(f"B1_SETUP_ERROR ({type(exc).__name__})", file=sys.stderr)
        return 2
    print(output.relative_to(repo).as_posix())
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
