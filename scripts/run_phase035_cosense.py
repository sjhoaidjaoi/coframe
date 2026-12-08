"""Run CoSense on the owner-approved public engineering inventory and AISHELL controls."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import platform
import time
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from coaudio import VERSION as AUDIO_VERSION
from coframe_evaluation.cokey.dataset import authorized_assets, cokey_shots, engineering_results
from coframe_evaluation.cosense.models import LocalVision
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import decode_supplemental_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from cokey.contracts import CokeyResult, Keyframe
from cosense import VERSION
from cosense.contracts import VisualFeature
from cosense.visual import VisualConfig, compare_visual, extract_visual
from shot_baselines.contracts import FrameSample

FROZEN = ROOT / "evaluation/configs/cosense/frozen.json"
COQUALITY_RUN = ROOT / ".tools/phase-03-3-coquality/run-natural-entryrepair-r1"
COAUDIO_RUN = ROOT / ".tools/phase-03-4-coaudio/entry-v011"
BASE = ROOT / ".tools/phase-03-5-cosense"
VARIANTS = ("exact", "resolution", "crop", "rotate", "exposure", "blur", "low_texture")
METHODS = ("phash", "hsv", "orb", "cosense")


def _control(case: str, sample: FrameSample) -> FrameSample:
    info = sample.metadata.image
    bgr = np.frombuffer(sample.pixels, dtype=np.uint8).reshape(info.height, info.width, 3)
    width, height = info.width, info.height
    result = bgr
    if case == "resolution":
        result = cv2.resize(
            bgr, (max(1, width // 2), max(1, height // 2)), interpolation=cv2.INTER_AREA
        )
    elif case == "crop":
        x, y = width // 6, height // 8
        result = bgr[y : height - y, x : width - x]
    elif case == "rotate":
        result = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    elif case == "exposure":
        result = np.clip(bgr.astype(np.float32) * 1.17 + 15, 0, 255).astype(np.uint8)
    elif case == "blur":
        result = cv2.GaussianBlur(bgr, (9, 9), 2.5)
    elif case == "low_texture":
        result = cv2.resize(
            cv2.resize(bgr, (4, 4), interpolation=cv2.INTER_AREA),
            (width, height),
            interpolation=cv2.INTER_LINEAR,
        )
    metadata = sample.metadata.model_copy(
        update={
            "image": info.model_copy(
                update={"height": result.shape[0], "width": result.shape[1]},
            )
        }
    )
    return FrameSample(metadata, result.tobytes())


def _baseline_report(
    controls: list[tuple[str, int, VisualFeature]],
    gallery: list[VisualFeature],
    visual: VisualConfig,
    settings: dict[str, Any],
) -> dict[str, Any]:
    rankings: dict[str, list[int]] = {method: [] for method in METHODS}
    confusion: dict[str, Counter[str]] = {method: Counter() for method in METHODS}
    rejected = 0
    errors: list[dict[str, Any]] = []
    difficult: list[dict[str, Any]] = []
    variants: dict[str, Counter[str]] = {case: Counter() for case in VARIANTS}
    for case, target, query in controls:
        rows = [compare_visual(query, candidate, visual) for candidate in gallery]
        per_method: dict[str, list[tuple[float, bool]]] = {method: [] for method in METHODS}
        for index, match in enumerate(rows):
            positive = index == target
            accepts = match.kind in {"NEAR_DUPLICATE", "POSSIBLE_SHARED_CONTENT"}
            per_method["phash"].append(
                (
                    1 - match.phash_hamming / 64,
                    match.phash_hamming <= settings["near_duplicate_hamming_baseline"],
                )
            )
            per_method["hsv"].append(
                (
                    match.color_intersection,
                    match.color_intersection >= settings["similar_color_baseline"],
                )
            )
            per_method["orb"].append(
                (
                    float(match.reciprocal_matches),
                    match.reciprocal_matches >= settings["reciprocal_orb_baseline"],
                )
            )
            per_method["cosense"].append((match.rank_score, accepts))
            rejected += match.kind == "CONFLICTING_EVIDENCE"
            variants[case][f"{'positive' if positive else 'negative'}:{match.kind}"] += 1
            if accepts != positive:
                errors.append(
                    {
                        "variant": case,
                        "query_source": query.frame.asset_id,
                        "candidate_source": gallery[index].frame.asset_id,
                        "reference_same_source": positive,
                        **match.model_dump(mode="json"),
                    }
                )
            if not positive and (match.color_intersection >= 0.8 or match.phash_hamming <= 18):
                difficult.append(
                    {
                        "variant": case,
                        "query_source": query.frame.asset_id,
                        "candidate_source": gallery[index].frame.asset_id,
                        **match.model_dump(mode="json"),
                    }
                )
        for method, scores in per_method.items():
            ranked = sorted(range(len(scores)), key=lambda index: (-scores[index][0], index))
            rankings[method].append(ranked.index(target) + 1)
            for index, (_, prediction) in enumerate(scores):
                key = ("T" if prediction == (index == target) else "F") + (
                    "P" if prediction else "N"
                )
                confusion[method][key] += 1
    metrics: dict[str, Any] = {}
    for method, counts in confusion.items():
        ranks = rankings[method]
        metrics[method] = {
            "confusion": dict(counts),
            "precision": counts["TP"] / max(counts["TP"] + counts["FP"], 1),
            "recall": counts["TP"] / max(counts["TP"] + counts["FN"], 1),
            "recall_at_1": sum(rank == 1 for rank in ranks) / max(len(ranks), 1),
            "recall_at_3": sum(rank <= 3 for rank in ranks) / max(len(ranks), 1),
            "mean_average_precision": sum(1 / rank for rank in ranks) / max(len(ranks), 1),
        }
    return {
        "reference": "CONTROLLED_SAME_SOURCE_TRANSFORM_VS_OTHER_AUTHORIZED_ASSET",
        "gallery": [item.frame.asset_id for item in gallery],
        "queries": len(controls),
        "pairs": len(controls) * len(gallery),
        "metrics": metrics,
        "by_variant": variants,
        "ambiguity_rejection_rate": rejected / max(1, len(controls) * len(gallery)),
        "difficult_cross_source_engineering_examples": difficult,
        "cosense_errors": errors,
        "natural_cross_view_accuracy": "NOT_MEASURED",
    }


def _verify_latest() -> None:
    quality = read_json(ROOT / ".tools/phase-03-3-coquality/verification-entryrepair-r1.json")
    audio = read_json(ROOT / ".tools/phase-03-4-coaudio/entry-v011-verification.json")
    if (
        quality["status"] != "PASS"
        or not quality["all_formal_keyframes_reference_quality"]
        or quality["quality_algorithm_version"] != "coframe.coquality/v0.1.1"
        or audio["status"] != "PASS"
        or audio["algorithm_version"] != AUDIO_VERSION
    ):
        raise ValueError("CoSense required upstream engineering evidence is not verified")


def _shot_evidence(
    shots: list[Any], selections: CokeyResult, audio: dict[str, Any]
) -> list[dict[str, Any]]:
    keyframes: dict[str, list[Keyframe]] = {}
    uncovered = {row.shot_interval_id: row for row in selections.uncovered_shots}
    for key in selections.keyframes:
        keyframes.setdefault(key.shot_interval_id, []).append(key)
    rows = []
    for shot in shots:
        frames = keyframes.get(shot.interval_id, [])
        runs = []
        for run in audio.get("clock_runs", ()):
            if (
                run["first_sample_relative_time_us"] < shot.end_relative_time_us
                and shot.start_relative_time_us < run["end_relative_time_us"]
            ):
                runs.append(
                    {"clock_run_id": run["clock_run_id"], "time_reliable": run["time_reliable"]}
                )
        rows.append(
            {
                "schema_version": "coframe.cosense-shot-evidence/v1",
                "shot": shot.model_dump(mode="json"),
                "visual_state": "AVAILABLE" if frames else "UNAVAILABLE",
                "visual_unavailable_reason": None
                if frames
                else (
                    uncovered[shot.interval_id].reason
                    if shot.interval_id in uncovered
                    else "TRANSITION_OR_NO_VALID_KEYFRAME"
                ),
                "keyframe_ids": [frame.keyframe_id for frame in frames],
                "quality_window_ids": [
                    frame.formal_quality.quality_window_id
                    for frame in frames
                    if frame.formal_quality
                ],
                "audio_state": audio["state"],
                "audio_reason": audio.get("reason_code"),
                "audio_version": AUDIO_VERSION,
                "audio_mapping_id": audio.get("time_mapping_id"),
                "audio_clock_runs": runs,
                "asr": "BLOCKED_NO_SEPARATE_PURPOSE_GRANT",
            }
        )
    return rows


def run(output: Path, models: Path) -> dict[str, Any]:
    _verify_latest()
    frozen = read_json(FROZEN)
    if frozen["algorithm_version"] != VERSION or frozen["opencv"] != cv2.__version__:
        raise ValueError("CoSense frozen version or OpenCV runtime mismatch")
    visual = VisualConfig.model_validate(frozen["visual"])
    settings = frozen["evaluation"]
    cv2.setNumThreads(2)
    cv2.ocl.setUseOpenCL(False)
    cv2.setRNGSeed(settings["seed"])
    tools = MediaToolchain.load(ROOT)
    vision = LocalVision(models, approved_licenses=frozenset({"Apache-2.0"}))
    gallery: list[VisualFeature] = []
    controls: list[tuple[str, int, VisualFeature]] = []
    summaries = []
    model_rows = []
    shot_results = engineering_results()
    started = time.perf_counter()
    input_hashes = []
    for asset in authorized_assets():
        asset_id = asset.asset.asset_id
        summary = asset.asset.index.summary
        selected_path = COQUALITY_RUN / "assets" / asset_id / "result-formal-quality.json"
        selection = CokeyResult.model_validate_json(selected_path.read_bytes())
        if (
            selection.source_sha256 != summary.source_sha256
            or selection.asset_id != asset_id
            or selection.source_stream_index != summary.stream_index
        ):
            raise ValueError("CoSense upstream CoKey source mismatch")
        by_frame: dict[int, list[Keyframe]] = {}
        for keyframe in selection.keyframes:
            if keyframe.formal_quality is None:
                raise ValueError("Engineering input requires formal quality references")
            by_frame.setdefault(keyframe.frame.frame_index, []).append(keyframe)
        timing = DecodeTiming()
        features = []
        model_candidates: list[tuple[FrameSample, Keyframe]] = []
        added_control = False
        seen_keys = 0
        with closing(
            decode_supplemental_asset(
                asset.asset,
                tools,
                DecodeSettings(
                    long_edge=settings["decode_long_edge"], timeout_seconds=240, threads=2
                ),
                timing,
            )
        ) as samples:
            for sample in samples:
                for key in by_frame.get(sample.metadata.identity.frame_index, ()):
                    feature = extract_visual(key, sample, visual)
                    features.append(feature.model_dump(mode="json"))
                    seen_keys += 1
                    if len(model_candidates) < settings["batch_size"]:
                        model_candidates.append((sample, key))
                    if (
                        not added_control
                        and len(gallery) < settings["gallery_limit"]
                        and len(feature.orb_points) >= 100
                        and key.formal_quality is not None
                        and key.formal_quality.selection_status == "RELIABLE_AVAILABLE"
                        and (key.formal_quality.technical_quality_score or 0) >= 0.3
                    ):
                        index = len(gallery)
                        gallery.append(feature)
                        controls.extend(
                            (case, index, extract_visual(key, _control(case, sample), visual))
                            for case in VARIANTS
                        )
                        added_control = True
        if seen_keys != len(selection.keyframes):
            raise ValueError("Requested keyframe is missing from exact decoded frames")
        if model_candidates:
            batch, keys = zip(*model_candidates, strict=True)
            inferred, resources = vision.interpret(
                batch, quality=tuple(key.formal_quality for key in keys)
            )
            model_rows.append(
                {
                    "asset_id": asset_id,
                    "metrics": asdict(resources) if resources else None,
                    "features": [
                        {
                            **row.model_dump(mode="json", exclude={"embedding"}),
                            "embedding_sha256": hashlib.sha256(
                                np.asarray(row.embedding, dtype="<f4").tobytes()
                            ).hexdigest()
                            if row.embedding
                            else None,
                        }
                        for row in inferred
                    ],
                }
            )
            write_jsonl(
                output / "semantic" / f"{asset_id}.jsonl",
                [row.model_dump(mode="json") for row in inferred],
            )
        audio_path = COAUDIO_RUN / "natural" / f"{asset_id}.json"
        audio = (
            read_json(audio_path)
            if audio_path.is_file()
            else {"state": "UNAVAILABLE", "reason_code": "NO_AUDIO"}
        )
        if audio_path.is_file() and (
            audio["source_sha256"] != summary.source_sha256 or audio["asset_id"] != asset_id
        ):
            raise ValueError("CoSense upstream CoAudio source mismatch")
        shots = cokey_shots(asset_id, shot_results, boundary_guard_ms=150)
        evidence = _shot_evidence(shots, selection, audio)
        write_jsonl(output / "features" / f"{asset_id}.jsonl", features)
        write_jsonl(output / "shots" / f"{asset_id}.jsonl", evidence)
        input_hashes.append(
            {
                "asset_id": asset_id,
                "source_sha256": summary.source_sha256,
                "frame_index_sha256": summary.index_sha256,
                "selection_sha256": sha256_file(selected_path),
                "visual_use": "OWNER_APPROVED_INTERNAL_PUBLIC_ENGINEERING",
                "media_license": asset.license,
                "source_page": asset.source_page,
            }
        )
        summaries.append(
            {
                "asset_id": asset_id,
                "frames_streamed": summary.frame_count,
                "keyframe_count": seen_keys,
                "with_orb": sum(bool(row["orb_points"]) for row in features),
                "partial": sum(row["state"] == "PARTIAL" for row in features),
                "shot_rows": len(evidence),
                "shots_without_keyframes": sum(not row["keyframe_ids"] for row in evidence),
                "decode": asdict(timing),
            }
        )
        print(f"{len(summaries)}/17 {asset_id}: {seen_keys} exact visual frames", flush=True)
    if len(gallery) < 2 or not controls:
        raise ValueError("No usable controlled visual gallery")
    write_json(
        output / "visual-matching.json", _baseline_report(controls, gallery, visual, settings)
    )
    write_json(output / "vision-model.json", {"rows": model_rows})
    write_jsonl(output / "source-manifest.jsonl", input_hashes)
    result = {
        "schema_version": "coframe.cosense-run/v1",
        "algorithm_version": VERSION,
        "config_sha256": sha256_file(FROZEN),
        "visual_config_sha256": visual.sha256,
        "runtime": {
            "python": platform.python_version(),
            "opencv": cv2.__version__,
            "architecture": platform.machine(),
            "threads": 2,
        },
        "seconds": time.perf_counter() - started,
        "assets": summaries,
        "frames_streamed": sum(row["frames_streamed"] for row in summaries),
        "visual_keyframes": sum(row["keyframe_count"] for row in summaries),
        "vision_outcomes": dict(
            Counter(
                row["state"]
                for row in itertools.chain.from_iterable(batch["features"] for batch in model_rows)
            )
        ),
        "external_media_upload": False,
        "blind_test_accessed": False,
    }
    write_json(output / "summary.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path, default=BASE / "models")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    run(args.output, args.models)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
