"""Freeze CoShot parameters on train and run independent development evaluation."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import platform
import sys
import time
from collections import Counter
from collections.abc import Callable, Generator, Sequence
from contextlib import closing
from dataclasses import asdict
from fractions import Fraction
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cv2
import numpy as np

from coframe_evaluation.shot_baselines.b1_matching import Cut, match_cuts
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_baselines.inputs import AssetInput, InputError
from coframe_evaluation.shot_baselines.supplemental import (
    SupplementalAsset,
    SupplementalIndex,
    SupplementalSummary,
    decode_supplemental_asset,
)
from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    Split,
    check_isolation,
)
from coframe_evaluation.shot_dataset.jsonio import cache_file_lock, read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coshot import ALGORITHM_VERSION, Config, CoShot
from shot_baselines.contracts import FrameIdentity, FrameSample

GRID = ROOT / "evaluation/configs/coshot/train-grid.json"
Decode = Callable[
    [AssetInput, MediaToolchain, DecodeSettings, DecodeTiming], Generator[FrameSample, None, None]
]
SETTINGS = DecodeSettings(long_edge=128, timeout_seconds=120, threads=1)
TOLERANCES = {"exact": Fraction(0), "100ms": Fraction(1, 10)}


def _source_digest() -> str:
    digest = hashlib.sha256()
    for path in sorted((ROOT / "algorithms/src/coshot").glob("*.py")):
        digest.update(path.name.encode())
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def _working_set_peak() -> int | None:
    if sys.platform != "win32":
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return value if platform.system() == "Darwin" else value * 1024

    class Counters(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_ulong),
            ("page_faults", ctypes.c_ulong),
            *(
                (name, ctypes.c_size_t)
                for name in (
                    "peak_working_set",
                    "working_set",
                    "peak_paged",
                    "paged",
                    "peak_nonpaged",
                    "nonpaged",
                    "pagefile",
                    "peak_pagefile",
                )
            ),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    process = kernel.GetCurrentProcess
    process.restype = ctypes.c_void_p
    get_memory = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    get_memory.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    counters = Counters()
    counters.size = ctypes.sizeof(counters)
    return (
        int(counters.peak_working_set)
        if get_memory(process(), ctypes.byref(counters), counters.size)
        else None
    )


def load_split(root: Path, split: Split) -> list[IndexedAsset]:
    if split not in ("train", "validation"):
        raise ValueError("Only development splits are permitted")
    document = read_json(root / f"{split}.json")
    if document["schema_version"] != "coframe.coshot-split/v1" or document["split"] != split:
        raise ValueError("Unexpected CoShot split manifest")
    rows = [IndexedAsset.model_validate(row) for row in document["asset_rows"]]
    check_isolation(rows)
    if any(row.split != split for row in rows):
        raise ValueError("Manifest contains assets assigned to another split")
    return rows


def _rates(tp: int, fp: int, fn: int) -> dict[str, float | int | None]:
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
    }


def _metrics(
    actual: Sequence[FrameIdentity], expected: Sequence[FrameIdentity], duration: Fraction
) -> dict[str, Any]:
    predictions = {str(frame.frame_index): frame for frame in actual}
    references = {str(frame.frame_index): frame for frame in expected}
    pred = [Cut(key, item.source_time) for key, item in predictions.items()]
    ref = [Cut(key, item.source_time) for key, item in references.items()]
    output = {}
    for mode, tolerance in TOLERANCES.items():
        matches = match_cuts(pred, ref, tolerance)
        tp, fp, fn = len(matches), len(pred) - len(matches), len(ref) - len(matches)
        output[mode] = {
            **_rates(tp, fp, fn),
            "false_alarms_per_min": float(fp * 60 / duration) if duration > 0 else None,
            "matches": [
                {
                    "prediction_frame": predicted.frame_index,
                    "reference_frame": reference.frame_index,
                    "boundary_error_frames": predicted.frame_index - reference.frame_index,
                    "pts_error": predicted.pts - reference.pts,
                    "time_base": [reference.time_base_num, reference.time_base_den],
                    "error_us": float((predicted.source_time - reference.source_time) * 1_000_000),
                }
                for p, r in matches
                for predicted, reference in [(predictions[p.key], references[r.key])]
            ],
            "unmatched_predictions": sorted(
                int(key) for key in predictions.keys() - {p.key for p, _ in matches}
            ),
            "unmatched_reference": sorted(
                int(key) for key in references.keys() - {r.key for _, r in matches}
            ),
        }
    return output


def run_asset(
    row: IndexedAsset,
    root: Path,
    output: Path,
    config: Config,
    tools: MediaToolchain,
    *,
    decode: Decode = decode_asset,
    decode_profile: str = "STRICT_SDR",
) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    target = output / row.asset_id
    with cache_file_lock(output / f".{row.asset_id}.lock"):
        if target.exists():
            raise FileExistsError("Use a fresh experiment output directory")
        with TemporaryDirectory(dir=output) as scratch:
            scratch_root = Path(scratch)
            staging = scratch_root / row.asset_id
            staging.mkdir()
            timing = DecodeTiming()
            detector = CoShot(config)
            decisions: Counter[str] = Counter()
            found: list[FrameIdentity] = []
            candidates: list[FrameIdentity] = []
            wall_start, cpu_start = time.perf_counter(), time.process_time()
            status, failure = "PASS", None
            try:
                asset = row.open(root, row.split)
                with (
                    closing(decode(asset, tools, SETTINGS, timing)) as frames,
                    (staging / "evidence.jsonl").open(
                        "x", encoding="utf-8", newline="\n"
                    ) as support,
                    (staging / "detections.jsonl").open(
                        "x", encoding="utf-8", newline="\n"
                    ) as events,
                ):
                    for evidence, event in detector.analyze(frames):
                        decisions[evidence.decision] += 1
                        support.write(evidence.model_dump_json() + "\n")
                        if row.reference_state == "EXACT_BY_CONSTRUCTION":
                            candidates.append(evidence.frame)
                        if event is not None:
                            events.write(event.model_dump_json() + "\n")
                            if row.reference_state == "EXACT_BY_CONSTRUCTION":
                                found.append(event.start)
                if detector.frames_seen != row.index.frame_count:
                    raise InputError("FRAME_COUNT_MISMATCH", "DECODE_FAILED")
            except InputError as exc:
                status, failure = exc.status, exc.code
            except (OSError, ValueError) as exc:
                status, failure = "INPUT_VALIDATION_FAILED", type(exc).__name__
            cpu, wall = time.process_time() - cpu_start, time.perf_counter() - wall_start
            metrics = None
            if row.reference_state == "EXACT_BY_CONSTRUCTION" and status == "PASS":
                wanted = set(row.expected_cut_indices)
                selected = []
                last = None
                for identity in asset.index.records():
                    if identity.frame_index in wanted:
                        selected.append(identity)
                    last = identity
                assert last is not None
                if len(selected) != len(wanted):
                    raise ValueError("Cut plan references frames outside the exact index")
                duration = last.relative_time + Fraction(
                    (last.duration_pts or 0) * last.time_base_num, last.time_base_den
                )
                metrics = {
                    "detection": _metrics(found, selected, duration),
                    "candidate": _metrics(candidates, selected, duration),
                    "duration_seconds": float(duration),
                }
            count = decisions.total()
            audit = {
                "schema_version": "coframe.coshot-run-audit/v1",
                "asset_id": row.asset_id,
                "split": row.split,
                "reference_state": row.reference_state,
                "decode_profile": decode_profile,
                "algorithm_version": ALGORITHM_VERSION,
                "config_sha256": config.sha256,
                "source_sha256": row.index.source_sha256,
                "index_sha256": row.index.index_sha256,
                "status": status,
                "failure": failure,
                "frames_processed": detector.frames_seen,
                "published_candidates": count if status == "PASS" else 0,
                "published_hard_cuts": decisions["HARD_CUT"] if status == "PASS" else 0,
                "diagnostics": dict(decisions) if status == "PASS" else {},
                "uncertain_fraction": (count - decisions["HARD_CUT"]) / count
                if count and status == "PASS"
                else None,
                "python_process_cpu_seconds": cpu,
                "decode_and_detector_wall_seconds": wall,
                "decode_wall_breakdown": asdict(timing),
                "python_process_lifetime_peak_rss_bytes": _working_set_peak(),
                "peak_cached_feature_frames": detector.peak_cached_frames,
                "metrics": metrics,
            }
            if status != "PASS":
                staging = scratch_root / "failure-only"
                staging.mkdir()
            write_json(staging / "audit.json", audit)
            staging.rename(target)
            return audit


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [row["metrics"] for row in rows if row["metrics"] is not None]
    if not scored:
        return {"assets": len(rows), "scored_assets": 0, "metrics": None, "per_asset": rows}
    duration = sum(metrics["duration_seconds"] for metrics in scored)
    results: dict[str, Any] = {}
    for kind in ("detection", "candidate"):
        results[kind] = {}
        for tolerance in TOLERANCES:
            counts = Counter[str]()
            for metrics in scored:
                counts.update({key: metrics[kind][tolerance][key] for key in ("tp", "fp", "fn")})
            results[kind][tolerance] = {
                **_rates(counts["tp"], counts["fp"], counts["fn"]),
                "false_alarms_per_min": counts["fp"] * 60 / duration if duration else None,
            }
    return {
        "assets": len(rows),
        "scored_assets": len(scored),
        "metrics": results,
        "per_asset": rows,
    }


def search(root: Path, output: Path, freeze: Path, tools: MediaToolchain) -> None:
    rows = load_split(root, "train")
    if not rows or any(row.reference_state != "EXACT_BY_CONSTRUCTION" for row in rows):
        raise ValueError("Training search requires complete train-only controls")
    if freeze.exists():
        raise FileExistsError("Frozen config already exists")
    grid = read_json(GRID)
    names = list(grid["parameters"])
    results = []
    winner = None
    for index, values in enumerate(product(*(grid["parameters"][key] for key in names))):
        config = Config.model_validate(dict(zip(names, values, strict=True)))
        audits = [run_asset(row, root, output / f"trial-{index:02}", config, tools) for row in rows]
        if any(row["status"] != "PASS" for row in audits):
            raise RuntimeError("Train grid failed to decode one or more exact controls")
        metrics = _summary(audits)["metrics"]["detection"]["exact"]
        priority = (metrics["f1"], -metrics["fp"], -index)
        results.append({"trial": index, "config": config.model_dump(mode="json"), "exact": metrics})
        if winner is None or priority > winner[0]:
            winner = (priority, index, config)
    if winner is None:
        raise ValueError("The train grid was empty")
    report_path = output / "train-search.json"
    write_json(
        report_path,
        {"schema_version": "coframe.coshot-train-search/v1", "trials": results},
        overwrite=False,
    )
    _, trial, chosen = winner
    write_json(
        freeze,
        {
            "schema_version": "coframe.coshot-freeze/v1",
            "algorithm": ALGORITHM_VERSION,
            "algorithm_source_sha256": _source_digest(),
            "config": chosen.model_dump(mode="json"),
            "config_sha256": chosen.sha256,
            "training_manifest_sha256": sha256_file(root / "train.json"),
            "train_grid_sha256": sha256_file(GRID),
            "trial": trial,
            "train_search_sha256": sha256_file(report_path),
            "decode_settings": asdict(SETTINGS),
            "ffmpeg_sha256": tools.ffmpeg_sha256,
            "ffprobe_sha256": tools.ffprobe_sha256,
            "python_version": platform.python_version(),
            "opencv_version": cv2.__version__,
            "numpy_version": np.__version__,
        },
        overwrite=False,
    )
    print(
        json.dumps(
            {"trial": trial, "config_sha256": chosen.sha256, "metrics": results[trial]["exact"]}
        )
    )


def _decode_provisional_colour(
    asset: AssetInput, tools: MediaToolchain, settings: DecodeSettings, timing: DecodeTiming
) -> Generator[FrameSample, None, None]:
    summary = asset.index.summary
    index = SupplementalIndex(
        asset.index.path,
        SupplementalSummary(**summary.model_dump(exclude={"generated_at_utc", "schema_version"})),
    )
    provisional = SupplementalAsset(summary.asset_id, asset.path, index, synthetic=False)
    yield from decode_supplemental_asset(provisional, tools, settings, timing)


def evaluate(
    root: Path,
    split: Split,
    output: Path,
    freeze: Path,
    tools: MediaToolchain,
    ablate: bool,
    *,
    provisional_colour: bool = False,
) -> None:
    frozen = read_json(freeze)
    config = Config.model_validate(frozen["config"])
    if (
        config.sha256 != frozen["config_sha256"]
        or _source_digest() != frozen["algorithm_source_sha256"]
        or frozen["decode_settings"] != asdict(SETTINGS)
        or frozen["ffmpeg_sha256"] != tools.ffmpeg_sha256
        or frozen["ffprobe_sha256"] != tools.ffprobe_sha256
        or frozen["opencv_version"] != cv2.__version__
        or frozen["numpy_version"] != np.__version__
        or frozen["python_version"] != platform.python_version()
    ):
        raise ValueError("Frozen configuration or implementation differs from train selection")
    rows = load_split(root, split)
    if split == "validation":
        check_isolation([*load_split(root, "train"), *rows])
    if (
        any(row.reference_state == "EXACT_BY_CONSTRUCTION" for row in rows)
        and sha256_file(root / "train.json") != frozen["training_manifest_sha256"]
    ):
        raise ValueError("Control cohort differs from the train freeze")
    if provisional_colour and any(row.reference_state != "AI_ASSISTED_PROVISIONAL" for row in rows):
        raise ValueError("Colour fallback is only for unscored public exploration")
    variants = {"full": config}
    if ablate:
        variants.update(
            {
                "without-structure": config.model_copy(update={"use_structure": False}),
                "without-time-anchors": config.model_copy(update={"use_scales": False}),
                "without-state-verification": config.model_copy(update={"verify_state": False}),
            }
        )
    reports = {}
    for name, variant in variants.items():
        reports[name] = _summary(
            [
                run_asset(
                    row,
                    root,
                    output / name,
                    variant,
                    tools,
                    decode=_decode_provisional_colour if provisional_colour else decode_asset,
                    decode_profile="PROVISIONAL_SDR_FALLBACK"
                    if provisional_colour
                    else "STRICT_SDR",
                )
                for row in rows
            ]
        )
    report = {
        "schema_version": "coframe.coshot-evaluation/v1",
        "split": split,
        "variants": reports,
        "freeze_sha256": sha256_file(freeze),
        "split_sha256": sha256_file(root / f"{split}.json"),
    }
    write_json(output / "results.json", report, overwrite=False)
    print(
        json.dumps(
            {
                name: {"scored": value["scored_assets"], "metrics": value["metrics"]}
                for name, value in reports.items()
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("search", "evaluate"))
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--freeze", required=True, type=Path)
    parser.add_argument("--split", choices=("train", "validation"), default="train")
    parser.add_argument("--ablate", action="store_true")
    parser.add_argument("--provisional-public-colour", action="store_true")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    tools = MediaToolchain.load(ROOT)
    if args.action == "search":
        if args.split != "train":
            parser.error("search is train-only")
        search(args.dataset, args.output, args.freeze, tools)
    else:
        evaluate(
            args.dataset,
            args.split,
            args.output,
            args.freeze,
            tools,
            args.ablate,
            provisional_colour=args.provisional_public_colour,
        )


if __name__ == "__main__":
    main()
