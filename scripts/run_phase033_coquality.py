"""Run Phase 03.3 CoQuality on the authorized 17-source engineering sample."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cv2
import numpy as np

from coframe_evaluation.cokey.config import load_frozen as load_cokey_frozen
from coframe_evaluation.cokey.dataset import (
    CokeyAsset,
    asset_manifest,
    authorized_assets,
    cokey_shots,
    engineering_results,
)
from coframe_evaluation.coquality.config import load_frozen as load_quality_frozen
from coframe_evaluation.coquality.metrics import summarize_quality
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import decode_supplemental_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from cokey import CoKey
from coquality import CoQuality
from coquality.cokey_adapter import select_with_formal_quality

OUTPUT = ROOT / ".tools/phase-03-3-coquality/run"
LOCAL_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"
HARD_TECHNICAL_RISKS = {"BLACK_SCREEN"}


def working_set() -> int | None:
    executable = shutil.which("powershell") or shutil.which("pwsh")
    if executable is None:
        return None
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


def _review_sheet(
    asset: CokeyAsset,
    quality_result: dict[str, Any],
    tools: MediaToolchain,
    output: Path,
) -> dict[str, Any]:
    risky_windows = [
        row for row in quality_result["windows"] if row["risk_flags"] or row["state"] == "UNKNOWN"
    ][:6]
    normal_windows = [
        row
        for row in quality_result["windows"]
        if not row["risk_flags"] and row["state"] == "AVAILABLE"
    ]
    chosen = risky_windows
    if not chosen and normal_windows:
        chosen = [normal_windows[len(normal_windows) // 2]]
    frame_indexes = sorted({int(row["start_frame_index"]) for row in chosen})
    if not frame_indexes:
        return {
            "path": None,
            "reason": "NO_QUALITY_WINDOW",
            "review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
        }
    expression = "+".join(f"eq(n\\,{index})" for index in frame_indexes)
    with TemporaryDirectory(prefix="quality-review-", dir=output.parent) as temporary:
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
        paths = sorted(stage.glob("*.jpg"))
        if completed.returncode != 0 or len(paths) != len(frame_indexes):
            raise ValueError(f"Quality review extraction failed for {asset.asset.asset_id}")
        images = [cv2.imread(str(path)) for path in paths]
    if any(image is None for image in images):
        raise ValueError("Quality review frame is unreadable")
    tiles = []
    for window, image in zip(chosen, images, strict=True):
        assert image is not None
        tile = image.copy()
        score = window["technical_quality_score"]
        score_text = f"{score:.3f}" if score is not None else "NA"
        cv2.rectangle(tile, (0, 0), (tile.shape[1], 38), (0, 0, 0), -1)
        cv2.putText(
            tile,
            (
                f"#{window['start_frame_index']} "
                f"{score_text} "
                f"{','.join(window['risk_flags']) or window['state']}"
            ),
            (4, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.36,
            (30, 230, 255),
            1,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    columns = min(3, len(tiles))
    rows = (len(tiles) + columns - 1) // columns
    cell_width = max(tile.shape[1] for tile in tiles)
    cell_height = max(tile.shape[0] for tile in tiles) + 8
    sheet = np.full((rows * cell_height + 30, columns * cell_width, 3), 24, np.uint8)
    for position, tile in enumerate(tiles):
        top, left = divmod(position, columns)
        y = top * cell_height
        x = left * cell_width
        sheet[y : y + tile.shape[0], x : x + tile.shape[1]] = tile
    cv2.putText(
        sheet,
        f"{asset.asset.asset_id} | CoQuality AI-assisted review | suspected, not labels",
        (6, sheet.shape[0] - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    destination = output / f"{asset.asset.asset_id}-quality-review.jpg"
    if not cv2.imwrite(str(destination), sheet):
        raise OSError(f"Could not write {destination}")
    return {
        "path": destination.relative_to(ROOT).as_posix(),
        "sha256": sha256_file(destination),
        "review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
        "rendered_windows": len(tiles),
    }


def _coverage_summary(shots: list[Any], result: Any) -> dict[str, Any]:
    covered_ids = {row.shot_interval_id for row in result.keyframes}
    uncovered_ids = {row.shot_interval_id for row in result.uncovered_shots}
    by_kind = {
        "ordinary": {
            "total": sum(shot.interval_kind == "SHOT" for shot in shots),
            "covered": sum(
                shot.interval_kind == "SHOT" and shot.interval_id in covered_ids for shot in shots
            ),
        },
        "transition": {
            "total": sum(shot.interval_kind == "TRANSITION" for shot in shots),
            "covered": sum(
                shot.interval_kind == "TRANSITION" and shot.interval_id in covered_ids
                for shot in shots
            ),
        },
    }
    reason_counts: dict[str, int] = {}
    for row in result.uncovered_shots:
        reason_counts[row.reason] = reason_counts.get(row.reason, 0) + 1
    return {
        "total": len(shots),
        "covered": len(covered_ids),
        "uncovered": len(uncovered_ids),
        "coverage_ratio": len(covered_ids) / len(shots) if shots else 1.0,
        "by_kind": by_kind,
        "uncovered_reasons": reason_counts,
    }


def _keyframe_risk_summary(result: Any) -> dict[str, Any]:
    rows = list(result.keyframes)
    status_counts: dict[str, int] = {}
    for row in rows:
        status = (
            row.formal_quality.selection_status
            if row.formal_quality is not None
            else "EVIDENCE_INSUFFICIENT"
        )
        status_counts[status] = status_counts.get(status, 0) + 1
    final_risks = [
        row for row in rows if row.formal_quality and row.formal_quality.final_risk_reasons
    ]
    return {
        "keyframes": len(rows),
        "single_window_risk_flags": sum(
            bool(row.formal_quality and row.formal_quality.risk_flags) for row in rows
        ),
        "final_interval_risk_keyframes": len(final_risks),
        "hard_final_risk_keyframes": sum(
            bool(
                row.formal_quality
                and HARD_TECHNICAL_RISKS.intersection(row.formal_quality.final_risk_reasons)
            )
            for row in rows
        ),
        "selection_status_counts": status_counts,
    }


def run_natural(output: Path) -> dict[str, Any]:
    results_source = engineering_results()
    assets = authorized_assets()
    tools = MediaToolchain.load(ROOT)
    cokey_frozen, cokey_config = load_cokey_frozen()
    quality_frozen, quality_config = load_quality_frozen()
    quality_dir = output / "quality"
    assets_dir = output / "assets"
    visual_dir = output / "visual-review"
    quality_dir.mkdir()
    assets_dir.mkdir()
    visual_dir.mkdir()
    memory_start = working_set()
    rows: list[dict[str, Any]] = []
    for position, asset in enumerate(assets, start=1):
        shots = cokey_shots(
            asset.asset.asset_id,
            results_source,
            boundary_guard_ms=cokey_config.boundary_guard_ms,
        )
        quality_timing = DecodeTiming()
        started = time.perf_counter()
        with closing(
            decode_supplemental_asset(
                asset.asset,
                tools,
                DecodeSettings(
                    long_edge=quality_config.analysis_long_edge,
                    timeout_seconds=300,
                    threads=1,
                ),
                quality_timing,
            )
        ) as samples:
            quality = CoQuality().run(samples, shots, quality_config)
        quality_decode_seconds = time.perf_counter() - started
        quality_path = quality_dir / f"{asset.asset.asset_id}.json"
        write_json(quality_path, quality.model_dump(mode="json"))

        cokey_timing = DecodeTiming()
        started = time.perf_counter()
        with closing(
            decode_supplemental_asset(
                asset.asset,
                tools,
                DecodeSettings(long_edge=128, timeout_seconds=300, threads=1),
                cokey_timing,
            )
        ) as samples:
            collection = CoKey().collect(samples, shots, cokey_config)
        cokey_decode_seconds = time.perf_counter() - started
        coverage_budget = len(shots) + min(24, max(1, len(shots) // 4))
        before = CoKey().select(collection, coverage_budget, cokey_config)
        formal_started = time.perf_counter()
        after = select_with_formal_quality(
            collection,
            quality,
            coverage_budget,
            cokey_config,
        )
        formal_select_seconds = time.perf_counter() - formal_started
        before_frames = {row.frame.frame_index for row in before.keyframes}
        after_frames = {row.frame.frame_index for row in after.keyframes}
        formal_scores = [
            row.formal_quality.technical_quality_score
            for row in after.keyframes
            if row.formal_quality is not None
            and row.formal_quality.technical_quality_score is not None
        ]
        provisional_scores = [
            row.provisional_quality.combined_score
            for row in before.keyframes
            if row.provisional_quality.combined_score is not None
        ]
        coverage_change = {
            "provisional": _coverage_summary(shots, before),
            "formal_quality": _coverage_summary(shots, after),
        }
        keyframe_risk_summary = _keyframe_risk_summary(after)
        asset_dir = assets_dir / asset.asset.asset_id
        asset_dir.mkdir()
        write_jsonl(
            asset_dir / "keyframes-provisional-v0.1.1.jsonl",
            (row.model_dump(mode="json") for row in before.keyframes),
        )
        write_json(
            asset_dir / "result-provisional-v0.1.1.json",
            before.model_dump(mode="json"),
        )
        write_jsonl(
            asset_dir / "keyframes-formal-quality.jsonl",
            (row.model_dump(mode="json") for row in after.keyframes),
        )
        write_json(asset_dir / "result-formal-quality.json", after.model_dump(mode="json"))
        quality_summary = summarize_quality(quality)
        review = _review_sheet(
            asset,
            quality.model_dump(mode="json"),
            tools,
            visual_dir,
        )
        row = {
            "asset_id": asset.asset.asset_id,
            "source_group": asset.source_group,
            "license": asset.license,
            "source_page": asset.source_page,
            "source_sha256": asset.asset.index.summary.source_sha256,
            "frame_count": asset.asset.index.summary.frame_count,
            "duration_us": shots[-1].end_relative_time_us,
            "shot_count": len(shots),
            "ordinary_shot_count": sum(shot.interval_kind == "SHOT" for shot in shots),
            "transition_count": sum(shot.interval_kind == "TRANSITION" for shot in shots),
            "quality": quality_summary,
            "quality_decode_and_analysis_seconds": quality_decode_seconds,
            "cokey_decode_and_feature_seconds": cokey_decode_seconds,
            "formal_quality_select_seconds": formal_select_seconds,
            "coverage_budget": coverage_budget,
            "provisional_keyframes": len(before.keyframes),
            "formal_quality_keyframes": len(after.keyframes),
            "provisional_mean_quality_proxy": (
                sum(provisional_scores) / len(provisional_scores) if provisional_scores else None
            ),
            "formal_mean_technical_quality": (
                sum(formal_scores) / len(formal_scores) if formal_scores else None
            ),
            "unchanged_frame_count": len(before_frames & after_frames),
            "replaced_or_removed_frame_count": len(before_frames - after_frames),
            "new_frame_count": len(after_frames - before_frames),
            "selection_overlap_ratio": (
                len(before_frames & after_frames) / len(before_frames | after_frames)
                if before_frames or after_frames
                else 1.0
            ),
            "quality_windows_in_uncovered_shots": len(
                {
                    shot.interval_id
                    for shot in shots
                    if not any(row.shot_interval_id == shot.interval_id for row in after.keyframes)
                }
                & {row.shot_interval_id for row in quality.windows}
            ),
            "formal_keyframes_with_quality_references": sum(
                row.formal_quality is not None for row in after.keyframes
            ),
            "coverage_change": coverage_change,
            "keyframe_risk_summary": keyframe_risk_summary,
            "formal_keyframes_with_hard_final_risk": keyframe_risk_summary[
                "hard_final_risk_keyframes"
            ],
            "visual_review": review,
            "subprocess_released": True,
        }
        rows.append(row)
        print(
            f"{position}/{len(assets)} {asset.asset.asset_id}: "
            f"{quality.frames_processed} frames, {len(quality.windows)} windows, "
            f"{len(quality.invalid_intervals)} risks, {len(before.keyframes)}->"
            f"{len(after.keyframes)} keyframes",
            flush=True,
        )
    memory_end = working_set()
    risk_counts: dict[str, int] = {}
    for row in rows:
        for reason, count in row["quality"]["risk_counts"].items():
            risk_counts[reason] = risk_counts.get(reason, 0) + int(count)
    coverage_document = {
        "schema_version": "coframe.coquality-coverage-change/v1",
        "scope": "AUTHORIZED_PUBLIC_ENGINEERING_SAMPLE",
        "assets": [
            {
                "asset_id": row["asset_id"],
                "coverage_change": row["coverage_change"],
                "keyframe_risk_summary": row["keyframe_risk_summary"],
            }
            for row in rows
        ],
    }
    write_json(output / "coverage-change.json", coverage_document)
    return {
        "schema_version": "coframe.coquality-natural-engineering/v1",
        "scope": "LICENSED_PUBLIC_REAL_MEDIA_ENGINEERING_SAMPLE",
        "human_ground_truth": "DEFERRED_NOT_CLOSED",
        "natural_accuracy": "NOT_CLAIMED",
        "quality_algorithm_version": quality_frozen["algorithm_version"],
        "quality_source_sha256": quality_frozen["source_sha256"],
        "quality_config_sha256": quality_config.sha256,
        "quality_frozen_config_sha256": sha256_file(
            ROOT / "evaluation/configs/coquality/frozen.json"
        ),
        "cokey_algorithm_version": cokey_frozen["algorithm_version"],
        "cokey_source_sha256": cokey_frozen["source_sha256"],
        "cokey_config_sha256": cokey_config.sha256,
        "cokey_frozen_config_sha256": sha256_file(
            ROOT / "evaluation/configs/cokey/frozen-v0.1.1.json"
        ),
        "assets": rows,
        "sample": {
            "asset_count": len(rows),
            "source_group_count": len({row["source_group"] for row in rows}),
            "frames_processed": sum(row["quality"]["frames_processed"] for row in rows),
            "quality_windows": sum(row["quality"]["window_count"] for row in rows),
            "invalid_intervals": sum(row["quality"]["invalid_interval_count"] for row in rows),
            "risk_interval_counts": risk_counts,
            "provisional_keyframes": sum(row["provisional_keyframes"] for row in rows),
            "formal_quality_keyframes": sum(row["formal_quality_keyframes"] for row in rows),
            "formal_keyframes_with_quality_references": sum(
                row["formal_keyframes_with_quality_references"] for row in rows
            ),
            "formal_keyframes_with_hard_final_risk": sum(
                row["formal_keyframes_with_hard_final_risk"] for row in rows
            ),
            "formal_keyframes_with_final_interval_risk": sum(
                row["keyframe_risk_summary"]["final_interval_risk_keyframes"] for row in rows
            ),
            "formal_keyframes_with_single_window_risk": sum(
                row["keyframe_risk_summary"]["single_window_risk_flags"] for row in rows
            ),
            "quality_seconds": sum(row["quality_decode_and_analysis_seconds"] for row in rows),
            "cokey_seconds": sum(row["cokey_decode_and_feature_seconds"] for row in rows),
        },
        "resource_observation": {
            "process_working_set_start_bytes": memory_start,
            "process_working_set_end_bytes": memory_end,
            "scope": "CURRENT_PROCESS_ONLY; full-resolution video is never retained",
        },
        "visual_review_status": "AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH",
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
    natural = run_natural(output)
    write_json(output / "natural-results.json", natural)
    write_jsonl(output / "media-manifest.jsonl", asset_manifest(authorized_assets()))
    print(json.dumps(natural["sample"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
