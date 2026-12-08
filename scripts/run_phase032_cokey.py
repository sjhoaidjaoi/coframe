"""Run Phase 03.2 CoKey baselines, ablations and licensed-media evidence."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cv2
import numpy as np

from coframe_evaluation.cokey.config import load_frozen
from coframe_evaluation.cokey.dataset import (
    CokeyAsset,
    asset_manifest,
    authorized_assets,
    cokey_shots,
    engineering_results,
)
from coframe_evaluation.cokey.metrics import aggregate_metrics, summarize_result
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import decode_supplemental_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from cokey import (
    CandidateCollection,
    CoKey,
    CokeyConfig,
    CokeyShot,
    KeyframeQuality,
    SelectionMethod,
)
from cokey.features import CandidateFeature
from shot_baselines.contracts import FrameIdentity

OUTPUT = ROOT / ".tools/phase-03-2-cokey"
LOCAL_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"
METHODS: tuple[SelectionMethod, ...] = (
    "cokey",
    "midpoint",
    "uniform",
    "cluster",
    "quality",
    "cokey-fixed-1",
    "cokey-fixed-2",
    "cokey-no-quality",
    "cokey-no-diversity",
)


def _working_set() -> int | None:
    executable = shutil.which("powershell") or shutil.which("pwsh")
    if executable is None:
        return None
    try:
        completed = subprocess.run(  # noqa: S603
            [
                executable,
                "-NoProfile",
                "-Command",
                f"[int64](Get-Process -Id {os.getpid()}).WorkingSet64",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        return int(completed.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _synthetic_collection() -> tuple[CandidateCollection, dict[int, str]]:
    group_sizes = [12, 8, 14, 6, 10, 10]
    candidates = []
    ground_truth: dict[int, str] = {}
    index = 0
    for group, count in enumerate(group_sizes):
        for within in range(count):
            identity = FrameIdentity(
                asset_id="cokey-synthetic",
                source_sha256="c" * 64,
                source_stream_index=0,
                frame_index=index,
                pts=index * 40,
                time_base_num=1,
                time_base_den=1000,
                first_pts=0,
                source_time_us=index * 40_000,
                relative_time_us=index * 40_000,
            )
            base = np.full((32, 32), group * 35 + 10, dtype=np.uint8)
            noise = np.uint8((within * 7 + group) % 5)
            base = np.clip(base.astype(np.int16) + noise, 0, 255).astype(np.uint8)
            quality = 0.35 + 0.1 * group + (0.1 if within == count // 2 else 0)
            candidates.append(
                CandidateFeature(
                    frame=identity,
                    shot_interval_id="synthetic-shot",
                    relative_position=index / 59,
                    grey=base,
                    histogram=np.eye(6, dtype=np.float32)[group].repeat(4),
                    edge_grid=np.full(16, group / 6, dtype=np.float32),
                    perceptual_hash=(1 << 64) - 1 if group % 2 else group,
                    quality=KeyframeQuality(
                        blur_score=min(1, quality),
                        exposure_score=min(1, quality),
                        validity_score=min(1, quality),
                        boundary_risk=0.1,
                        combined_score=min(1, quality),
                    ),
                    valid=True,
                )
            )
            ground_truth[index] = f"group-{group}"
            index += 1
    shot = CokeyShot(
        interval_id="synthetic-shot",
        asset_id="cokey-synthetic",
        source_sha256="c" * 64,
        source_stream_index=0,
        detector_version="synthetic-known-groups",
        detector_config_sha256="d" * 64,
        interval_kind="SHOT",
        start_frame_index=0,
        end_frame_index_exclusive=len(candidates),
        start_pts=0,
        end_pts=len(candidates) * 40,
        time_base_num=1,
        time_base_den=1000,
        start_relative_time_us=0,
        end_relative_time_us=len(candidates) * 40_000,
        uncertainty_flags=("BOUNDARY_GUARD_APPLIED",),
    )
    return (
        CandidateCollection(
            (shot,),
            {"synthetic-shot": tuple(candidates)},
            len(candidates),
            len(candidates),
            sum(candidate.estimate_bytes for candidate in candidates),
        ),
        ground_truth,
    )


def synthetic_experiment() -> dict[str, Any]:
    config = CokeyConfig(
        candidate_limit_per_shot=120,
        keyframe_min_per_shot=1,
        keyframe_max_per_shot=5,
        candidate_grid_ms=50,
        boundary_guard_ms=0,
        minimum_keyframe_separation_ms=80,
        seconds_per_extra_keyframe=1,
        complexity_threshold=0.1,
    )
    collection, ground_truth = _synthetic_collection()
    methods = ("cokey", "midpoint", "uniform", "cluster", "quality", "cokey-fixed-2")
    rows = {}
    for method in methods:
        started = time.perf_counter()
        result = CoKey().select(collection, 4, config, method=method)  # type: ignore[arg-type]
        elapsed = time.perf_counter() - started
        selected_groups = {ground_truth[row.frame.frame_index] for row in result.keyframes}
        rows[method] = {
            **summarize_result(collection, result, elapsed_seconds=elapsed),
            "known_content_groups": len(set(ground_truth.values())),
            "covered_known_content_groups": len(selected_groups),
            "known_content_coverage": (len(selected_groups) / len(set(ground_truth.values()))),
            "selected_frames": [
                {
                    "frame_index": row.frame.frame_index,
                    "group": ground_truth[row.frame.frame_index],
                    "rank": row.rank,
                    "quality": row.provisional_quality.combined_score,
                }
                for row in result.keyframes
            ],
        }
    return {
        "schema_version": "coframe.cokey-synthetic-result/v1",
        "scope": "CONTROLLED_SYNTHETIC_CONTENT_GROUPS_NOT_HUMAN_GROUND_TRUTH",
        "config": config.model_dump(mode="json"),
        "config_sha256": config.sha256,
        "candidate_count": 60,
        "known_group_count": 6,
        "global_budget": 4,
        "methods": rows,
    }


def _contact_sheet(
    asset: CokeyAsset,
    keyframes: list[dict[str, Any]],
    tools: MediaToolchain,
    output: Path,
) -> dict[str, Any]:
    sample = sorted(
        keyframes,
        key=lambda row: (row["rank"], row["frame"]["frame_index"]),
    )[:12]
    frame_indexes = [int(row["frame"]["frame_index"]) for row in sample]
    expression = "+".join(f"eq(n\\,{index})" for index in frame_indexes)
    with TemporaryDirectory(prefix="cokey-contact-", dir=output.parent) as temporary:
        stage = Path(temporary)
        completed = tools.run(
            [
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-max_alloc",
                "268435456",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                LOCAL_FORMATS,
                "-copyts",
                "-i",
                str(asset.asset.path),
                "-map",
                f"0:{asset.asset.index.summary.stream_index}",
                "-an",
                "-sn",
                "-dn",
                "-vf",
                f"select='{expression}',scale=240:-2",
                "-fps_mode",
                "passthrough",
                "-q:v",
                "2",
                str(stage / "%04d.jpg"),
            ],
            timeout_seconds=300,
            text=False,
        )
        if completed.returncode != 0:
            raise ValueError(f"CoKey contact-sheet extraction failed for {asset.asset.asset_id}")
        paths = sorted(stage.glob("*.jpg"))
        if len(paths) != len(sample):
            raise ValueError(
                f"CoKey contact-sheet count differs for {asset.asset.asset_id}: "
                f"{len(paths)} != {len(sample)}"
            )
        images = [cv2.imread(str(path)) for path in paths]
    tiles = []
    for row, image in zip(sample, images, strict=True):
        if image is None:
            raise ValueError("Rendered CoKey contact frame is unreadable")
        tile = image.copy()
        cv2.rectangle(tile, (0, 0), (tile.shape[1], 36), (0, 0, 0), -1)
        cv2.putText(
            tile,
            (
                f"#{row['frame']['frame_index']} "
                f"{int(row['frame']['relative_time_us']) / 1e6:.3f}s "
                f"r{row['rank']} q={row['provisional_quality']['combined_score']:.2f}"
            ),
            (5, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (30, 230, 255),
            1,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    columns = 4
    tile_width = max(tile.shape[1] for tile in tiles)
    tile_height = max(tile.shape[0] for tile in tiles) + 26
    rows_count = (len(tiles) + columns - 1) // columns
    sheet = np.full((rows_count * tile_height + 28, columns * tile_width, 3), 24, np.uint8)
    for position, tile in enumerate(tiles):
        tile_row, column = divmod(position, columns)
        top, left = tile_row * tile_height, column * tile_width
        sheet[top : top + tile.shape[0], left : left + tile.shape[1]] = tile
    caption = (
        f"{asset.asset.asset_id} | CoKey PROVISIONAL | "
        f"selected sample {len(sample)}/{len(keyframes)}"
    )
    cv2.putText(
        sheet,
        caption,
        (8, sheet.shape[0] - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    destination = output / f"{asset.asset.asset_id}-cokey-review.jpg"
    if not cv2.imwrite(str(destination), sheet):
        raise OSError(f"Could not write {destination}")
    return {
        "path": destination.relative_to(ROOT).as_posix(),
        "sha256": sha256_file(destination),
        "review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
        "rendered_keyframes": len(sample),
    }


def _comparison_sheet(
    asset: CokeyAsset,
    asset_dir: Path,
    output: Path,
    tools: MediaToolchain,
) -> dict[str, Any]:
    methods = ("cokey", "uniform", "cluster", "quality", "midpoint")
    selections: dict[str, list[dict[str, Any]]] = {}
    for method in methods:
        path = asset_dir / f"keyframes-{method}.jsonl"
        rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        selections[method] = sorted(rows, key=lambda row: row["rank"])[:4]
    unique_indexes = sorted(
        {int(row["frame"]["frame_index"]) for rows in selections.values() for row in rows}
    )
    expression = "+".join(f"eq(n\\,{index})" for index in unique_indexes)
    with TemporaryDirectory(prefix="cokey-compare-", dir=output.parent) as temporary:
        stage = Path(temporary)
        completed = tools.run(
            [
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-max_alloc",
                "268435456",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                LOCAL_FORMATS,
                "-copyts",
                "-i",
                str(asset.asset.path),
                "-map",
                f"0:{asset.asset.index.summary.stream_index}",
                "-an",
                "-sn",
                "-dn",
                "-vf",
                f"select='{expression}',scale=180:-2",
                "-fps_mode",
                "passthrough",
                "-q:v",
                "2",
                str(stage / "%04d.jpg"),
            ],
            timeout_seconds=300,
            text=False,
        )
        paths = sorted(stage.glob("*.jpg"))
        if completed.returncode != 0 or len(paths) != len(unique_indexes):
            raise ValueError(f"Comparison sheet extraction failed for {asset.asset.asset_id}")
        decoded = [cv2.imread(str(path)) for path in paths]
    if any(image is None for image in decoded):
        raise ValueError("Comparison frame could not be decoded")
    extracted = {
        frame_index: image
        for frame_index, image in zip(unique_indexes, decoded, strict=True)
        if image is not None
    }
    cell_width = max(image.shape[1] for image in extracted.values())
    cell_height = max(image.shape[0] for image in extracted.values()) + 28
    sheet = np.full((cell_height * len(methods) + 28, cell_width * 4, 3), 24, np.uint8)
    for row_index, method in enumerate(methods):
        for column, keyframe in enumerate(selections[method]):
            source_image = extracted[int(keyframe["frame"]["frame_index"])]
            image = source_image.copy()
            cv2.rectangle(image, (0, 0), (image.shape[1], 35), (0, 0, 0), -1)
            cv2.putText(
                image,
                (
                    f"{method} r{keyframe['rank']} "
                    f"#{keyframe['frame']['frame_index']} "
                    f"{int(keyframe['frame']['relative_time_us']) / 1e6:.2f}s"
                ),
                (4, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (30, 230, 255),
                1,
                cv2.LINE_AA,
            )
            top = row_index * cell_height
            left = column * cell_width
            sheet[top : top + image.shape[0], left : left + image.shape[1]] = image
    cv2.putText(
        sheet,
        f"{asset.asset.asset_id} | same candidates and per-shot budgets | no human quality score",
        (8, sheet.shape[0] - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    destination = output / f"comparison-{asset.asset.asset_id}.jpg"
    if not cv2.imwrite(str(destination), sheet):
        raise OSError(f"Could not write {destination}")
    return {
        "path": destination.relative_to(ROOT).as_posix(),
        "sha256": sha256_file(destination),
        "methods": list(methods),
        "review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
    }


def natural_experiment(output: Path) -> dict[str, Any]:
    results_source = engineering_results()
    assets = authorized_assets()
    tools = MediaToolchain.load(ROOT)
    frozen, base_config = load_frozen()
    visual = output / "visual-review"
    visual.mkdir()
    assets_output = output / "assets"
    assets_output.mkdir()
    memory_start = _working_set()
    asset_rows = []
    method_rows: dict[str, list[dict[str, Any]]] = {method: [] for method in METHODS}
    constrained_rows: list[dict[str, Any]] = []
    for position, asset in enumerate(assets, start=1):
        shots = cokey_shots(
            asset.asset.asset_id,
            results_source,
            boundary_guard_ms=base_config.boundary_guard_ms,
        )
        timing = DecodeTiming()
        started_decode = time.perf_counter()
        with closing(
            decode_supplemental_asset(
                asset.asset,
                tools,
                DecodeSettings(long_edge=128, timeout_seconds=300, threads=1),
                timing,
            )
        ) as samples:
            collection = CoKey().collect(samples, shots, base_config)
        decode_seconds = time.perf_counter() - started_decode
        asset_dir = assets_output / asset.asset.asset_id
        asset_dir.mkdir()
        first_runs: dict[str, Any] = {}
        per_asset = {}
        coverage_budget = len(shots) + min(24, max(1, len(shots) // 4))
        constrained_budget = min(24, len(shots))
        for method in METHODS:
            started = time.perf_counter()
            result = CoKey().select(
                collection,
                coverage_budget,
                base_config,
                method=method,
            )
            elapsed = time.perf_counter() - started
            if method == "cokey":
                second = CoKey().select(
                    collection,
                    coverage_budget,
                    base_config,
                    method=method,
                )
                deterministic = result == second
            else:
                deterministic = True
            metrics = summarize_result(
                collection,
                result,
                elapsed_seconds=elapsed,
            )
            metrics["deterministic"] = deterministic
            per_asset[method] = metrics
            method_rows[method].append(metrics)
            first_runs[method] = result
            write_jsonl(
                asset_dir / f"keyframes-{method}.jsonl",
                (row.model_dump(mode="json") for row in result.keyframes),
            )
            write_json(asset_dir / f"result-{method}.json", result.model_dump(mode="json"))
        primary = first_runs["cokey"]
        constrained = CoKey().select(
            collection,
            constrained_budget,
            base_config,
            method="cokey",
        )
        constrained_metrics = summarize_result(
            collection,
            constrained,
            elapsed_seconds=0.0,
        )
        constrained_rows.append(constrained_metrics)
        review = _contact_sheet(
            asset,
            [row.model_dump(mode="json") for row in primary.keyframes],
            tools,
            visual,
        )
        row = {
            "asset_id": asset.asset.asset_id,
            "source_group": asset.source_group,
            "license": asset.license,
            "source_sha256": asset.asset.index.summary.source_sha256,
            "frame_count": asset.asset.index.summary.frame_count,
            "shot_count": len(shots),
            "ordinary_shot_count": sum(shot.interval_kind == "SHOT" for shot in shots),
            "transition_count": sum(shot.interval_kind == "TRANSITION" for shot in shots),
            "uncertain_interval_count": sum(
                "UPSTREAM_UNCERTAIN_NEAR_BOUNDARY" in shot.uncertainty_flags for shot in shots
            ),
            "short_interval_count": sum(
                "SHORT_INTERVAL" in shot.uncertainty_flags for shot in shots
            ),
            "candidate_frames": primary.candidate_frames,
            "frames_processed": primary.frames_processed,
            "peak_candidates_current_shot": primary.peak_candidates_current_shot,
            "feature_cache_bytes_estimate": primary.feature_cache_bytes_estimate,
            "coverage_first_budget": coverage_budget,
            "constrained_budget": constrained_budget,
            "decode_seconds": decode_seconds,
            "subprocess_released": True,
            "visual_review": review,
            "methods": per_asset,
            "constrained_cokey": constrained_metrics,
            "cokey_categories": dict(
                Counter(reason for row in primary.keyframes for reason in row.selection_reason)
            ),
        }
        asset_rows.append(row)
        print(
            f"{position}/{len(assets)} {asset.asset.asset_id}: "
            f"{primary.frames_processed} frames, {primary.candidate_frames} candidates, "
            f"{len(primary.keyframes)} keyframes",
            flush=True,
        )
    memory_end = _working_set()
    comparison_assets = {
        "pub-commons-fish-market",
        "pub-commons-beach-volleyball",
        "fireworks-original",
    }
    comparison_reviews = [
        _comparison_sheet(
            asset,
            assets_output / asset.asset.asset_id,
            visual,
            tools,
        )
        for asset in assets
        if asset.asset.asset_id in comparison_assets
    ]
    aggregate = {method: aggregate_metrics(rows) for method, rows in method_rows.items()}
    return {
        "schema_version": "coframe.cokey-natural-experiment/v1",
        "scope": "LICENSED_PUBLIC_REAL_MEDIA_ENGINEERING_SAMPLE",
        "upstream_state": "PROVISIONAL_SHOT_OUTPUT",
        "human_ground_truth": "DEFERRED_NOT_CLOSED",
        "natural_user_quality_metrics": "NOT_APPLICABLE",
        "supplemental_hard_cut_metric_status": (
            "KNOWN_CUT_RECALL_ONLY; NO COMPLETE NATURAL KEYFRAME ANNOTATION SET"
        ),
        "config": base_config.model_dump(mode="json"),
        "config_sha256": base_config.sha256,
        "algorithm_source_sha256": frozen["source_sha256"],
        "frozen_config_sha256": sha256_file(ROOT / "evaluation/configs/cokey/frozen.json"),
        "budget_policy": (
            "Coverage-first: ordinary and transition intervals receive at least one frame "
            "when valid, plus up to 24 adaptive extra frames per source."
        ),
        "assets": asset_rows,
        "methods": aggregate,
        "constrained_budget_cokey": aggregate_metrics(constrained_rows),
        "sample": {
            "asset_count": len(assets),
            "source_group_count": len({asset.source_group for asset in assets}),
            "frames_processed": sum(row["frames_processed"] for row in asset_rows),
            "candidate_frames": sum(row["candidate_frames"] for row in asset_rows),
            "shot_count": sum(row["shot_count"] for row in asset_rows),
            "ordinary_shot_count": sum(row["ordinary_shot_count"] for row in asset_rows),
            "transition_count": sum(row["transition_count"] for row in asset_rows),
            "coverage_first_budget": sum(row["coverage_first_budget"] for row in asset_rows),
            "constrained_budget": sum(row["constrained_budget"] for row in asset_rows),
            "decode_and_feature_seconds": sum(row["decode_seconds"] for row in asset_rows),
            "feature_cache_bytes_estimate": sum(
                row["feature_cache_bytes_estimate"] for row in asset_rows
            ),
        },
        "resource_observation": {
            "process_working_set_start_bytes": memory_start,
            "process_working_set_end_bytes": memory_end,
            "scope": "CURRENT_PROCESS_ONLY; feature vectors are bounded; pixels are not retained",
        },
        "visual_review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
        "comparison_reviews": comparison_reviews,
        "blind_test_accessed": False,
        "external_model_called": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    synthetic = synthetic_experiment()
    write_json(output / "synthetic-results.json", synthetic)
    natural = natural_experiment(output)
    write_json(output / "natural-results.json", natural)
    write_jsonl(
        output / "media-manifest.jsonl",
        asset_manifest(authorized_assets()),
    )
    summary = {
        "schema_version": "coframe.cokey-experiment-summary/v1",
        "natural_sample": natural["sample"],
        "natural_methods": natural["methods"],
        "natural_constrained_budget_cokey": natural["constrained_budget_cokey"],
        "synthetic_methods": synthetic["methods"],
        "config_sha256": natural["config_sha256"],
    }
    write_json(output / "experiment-summary.json", summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
