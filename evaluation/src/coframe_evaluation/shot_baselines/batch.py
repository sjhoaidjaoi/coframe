"""Sequential, auditable input runs with atomic publication."""

import hashlib
import json
import os
import platform
import re
import subprocess
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from coframe_evaluation.shot_dataset.jsonio import write_bytes_atomic, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from shot_baselines.contracts import FrameSample

from .decode import DecodeSettings, DecodeTiming, Sideband, decode_asset
from .inputs import DATASET_VERSION, DEVELOPMENT_SPLITS, FROZEN_DIGESTS, Dataset, InputError, Status

SAFE_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
EXPERIMENT_LOCK = "evaluation/dependencies/shot-baselines-win-amd64.lock"


@dataclass(frozen=True, slots=True)
class BatchConfig:
    splits: frozenset[str] = frozenset({"train"})
    allow_public: bool = False
    decode: DecodeSettings = field(default_factory=DecodeSettings)

    def __post_init__(self) -> None:
        if not self.splits or not self.splits <= DEVELOPMENT_SPLITS:
            raise InputError("SPLIT_FORBIDDEN")


def _check_asset(
    asset_id: str,
    dataset: Dataset,
    tools: MediaToolchain,
    config: BatchConfig,
    stage: Path,
) -> dict[str, object]:
    timing = DecodeTiming()
    start = time.perf_counter()
    processed_frames = 0
    digest = hashlib.sha256()
    status: Status = "DECODE_SUCCESS"
    error: str | None = None
    input_sha256: str | None = None
    index_sha256: str | None = None
    try:
        asset = dataset.open_asset(asset_id, config.splits, allow_public=config.allow_public)
        input_sha256 = asset.index.summary.source_sha256
        index_sha256 = asset.index.summary.index_sha256

        def audit_rows() -> Iterator[bytes]:
            nonlocal processed_frames
            last_side: Sideband | None = None

            def observe(_: FrameSample, side: Sideband) -> None:
                nonlocal last_side
                last_side = side

            with closing(decode_asset(asset, tools, config.decode, timing, observe)) as frames:
                for frame in frames:
                    assert last_side is not None
                    row = frame.metadata.model_dump(mode="json")
                    row["verification"] = {
                        "decoded_index": last_side.index,
                        "decoded_pts": str(last_side.pts),
                        "decoded_time_base_num": last_side.time_base.numerator,
                        "decoded_time_base_den": last_side.time_base.denominator,
                        "ffmpeg_pixel_adler32": f"{last_side.checksum:08x}",
                        "pixel_sha256": hashlib.sha256(frame.pixels).hexdigest(),
                    }
                    processed_frames += 1
                    digest.update(frame.pixels)
                    yield (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()

        write_bytes_atomic(stage / "frame-audit" / f"{asset_id}.jsonl", audit_rows())
    except InputError as exc:
        status, error = exc.status, exc.code
    except KeyboardInterrupt:
        status, error = "CANCELLED", "OPERATOR_CANCELLED"
    return {
        "schema_version": "coframe.shot-asset-result/v1",
        "asset_id": asset_id,
        "status": status,
        "error_code": error,
        "input_sha256": input_sha256,
        "frame_index_sha256": index_sha256,
        "processed_frames": processed_frames,
        "pixel_sha256": digest.hexdigest() if status == "DECODE_SUCCESS" else None,
        "elapsed_seconds": time.perf_counter() - start,
        **asdict(timing),
    }


def _code_identity(repo: Path) -> dict[str, object]:
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],  # noqa: S607
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    paths = [
        *sorted((repo / "algorithms/src/shot_baselines").glob("*.py")),
        *sorted((repo / "evaluation/src/coframe_evaluation/shot_baselines").glob("*.py")),
    ]
    return {
        "git_head": revision,
        "source_sha256": {path.relative_to(repo).as_posix(): sha256_file(path) for path in paths},
    }


def run_batch(
    dataset: Dataset,
    tools: MediaToolchain,
    config: BatchConfig,
    asset_ids: list[str],
    *,
    run_id: str | None = None,
) -> tuple[Path, bool]:
    run_id = uuid4().hex if run_id is None else run_id
    if SAFE_RUN_ID.fullmatch(run_id) is None:
        raise InputError("RUN_ID_INVALID")
    repo = dataset.paths.repo_root
    root = repo / ".tools/shot-baseline-runs"
    if root.resolve() != root:
        raise InputError("RUN_ROOT_REDIRECTED")
    root.mkdir(parents=True, exist_ok=True)
    output = root / run_id
    if output.exists():
        raise InputError("RUN_ALREADY_EXISTS")
    selected = asset_ids or dataset.select(config.splits, allow_public=config.allow_public)
    if not selected:
        raise InputError("NO_SELECTED_ASSETS")
    if len(set(selected)) != len(selected) or any(
        SAFE_RUN_ID.fullmatch(key) is None for key in selected
    ):
        raise InputError("ASSET_SELECTION_INVALID")
    with TemporaryDirectory(prefix=".pending-", dir=root) as temporary:
        stage = Path(temporary)
        results: list[dict[str, object]] = []
        cancelled = False
        for asset_id in selected:
            if cancelled:
                results.append(
                    {
                        "schema_version": "coframe.shot-asset-result/v1",
                        "asset_id": asset_id,
                        "status": "NOT_RUN",
                        "error_code": "BATCH_CANCELLED",
                        "input_sha256": None,
                        "frame_index_sha256": None,
                        "processed_frames": 0,
                        "pixel_sha256": None,
                        "elapsed_seconds": None,
                        "sha256_seconds": None,
                        "probe_and_index_seconds": None,
                        "decode_seconds": None,
                    }
                )
                continue
            result = _check_asset(asset_id, dataset, tools, config, stage)
            results.append(result)
            cancelled = result["status"] == "CANCELLED"
        failures = [row for row in results if row["status"] != "DECODE_SUCCESS"]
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
        write_bytes_atomic(stage / "detections.jsonl", ())
        status = "CANCELLED" if cancelled else ("PARTIAL" if failures else "DECODE_SUCCESS")
        write_json(
            stage / "run-manifest.json",
            {
                "schema_version": "coframe.shot-input-run/v1",
                "run_id": run_id,
                "consumer": "FRAME_COUNT_AND_PIXEL_DIGEST_TEST",
                "detection_status": "NOT_RUN",
                "detection_schema": "coframe.shot-detection/v1",
                "dataset_version": DATASET_VERSION,
                "frozen_sha256": FROZEN_DIGESTS,
                "split_seed": dataset.seed,
                "selected_assets": selected,
                "split_policy": sorted(config.splits),
                "allow_public": config.allow_public,
                "settings": asdict(config.decode),
                "python": platform.python_version(),
                "hardware": {"architecture": platform.machine(), "logical_cpus": os.cpu_count()},
                "asset_concurrency": 1,
                "experiment_lock_sha256": sha256_file(repo / EXPERIMENT_LOCK),
                "code": _code_identity(repo),
                "toolchain": {
                    "ffmpeg_version": tools.ffmpeg_version,
                    "ffmpeg_sha256": tools.ffmpeg_sha256,
                    "ffprobe_version": tools.ffprobe_version,
                    "ffprobe_sha256": tools.ffprobe_sha256,
                },
                "asset_status": status,
            },
        )
        stage.rename(output)
    return output, not failures
