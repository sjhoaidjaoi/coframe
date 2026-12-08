"""Independently verify Phase 03.3 outputs against frozen identities and source indexes."""

from __future__ import annotations

import argparse
import itertools
import json
import math
from pathlib import Path
from typing import Any, cast

from coframe_evaluation.cokey.config import load_frozen as load_cokey_frozen
from coframe_evaluation.cokey.dataset import authorized_assets
from coframe_evaluation.coquality.config import load_frozen as load_quality_frozen
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.contracts import FrameIdentity

HARD_TECHNICAL_RISKS = {"BLACK_SCREEN"}


def _load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _verify_quality_asset(
    asset_id: str,
    run: Path,
    shots: list[dict[str, Any]],
    frames: dict[int, dict[str, Any]],
    config_sha256: str,
    expected_summary: dict[str, Any],
) -> dict[str, Any]:
    document = _load(run / "quality" / f"{asset_id}.json")
    _require(document["config_sha256"] == config_sha256, f"{asset_id}: config mismatch")
    _require(
        document["asset_id"] == asset_id,
        f"{asset_id}: quality asset identity mismatch",
    )
    windows = document["windows"]
    quality_summary = expected_summary["quality"]
    _require(len(windows) == quality_summary["window_count"], f"{asset_id}: window count")
    _require(
        document["frames_processed"] == quality_summary["frames_processed"],
        f"{asset_id}: frame count",
    )
    _require(
        sum(int(row["sample_count"]) for row in windows) == document["frames_processed"],
        f"{asset_id}: quality windows do not cover every decoded frame exactly once",
    )
    _require(len({row["quality_window_id"] for row in windows}) == len(windows), "duplicate window")
    shot_map = {row["interval_id"]: row for row in shots}
    windows_by_shot: dict[str, list[dict[str, Any]]] = {}
    for window in windows:
        shot = shot_map[window["shot_interval_id"]]
        _require(window["start_us"] < window["end_us"], f"{asset_id}: empty half-open window")
        _require(
            shot["start_relative_us"]
            <= window["start_us"]
            < window["end_us"]
            <= shot["end_relative_us"],
            f"{asset_id}: quality window outside shot",
        )
        _require(
            shot["start_frame_index"]
            <= window["start_frame_index"]
            < window["end_frame_index_exclusive"]
            <= shot["end_frame_index_exclusive"],
            f"{asset_id}: quality frame span outside shot",
        )
        _require(
            window["end_frame_index_exclusive"] - 1 in frames,
            f"{asset_id}: quality window tail outside frozen frame index",
        )
        if window["state"] == "UNKNOWN":
            _require(
                window["technical_quality_score"] is None,
                f"{asset_id}: UNKNOWN quality carries a score",
            )
        windows_by_shot.setdefault(window["shot_interval_id"], []).append(window)
    for shot_id, rows in windows_by_shot.items():
        rows.sort(key=lambda row: row["start_us"])
        _require(
            rows[0]["start_us"] == shot_map[shot_id]["start_relative_us"],
            f"{asset_id}: first quality window does not start at shot",
        )
        _require(
            rows[-1]["end_us"] == shot_map[shot_id]["end_relative_us"],
            f"{asset_id}: last quality window does not end at shot",
        )
        _require(
            all(left["end_us"] == right["start_us"] for left, right in itertools.pairwise(rows)),
            f"{asset_id}: quality windows contain a gap or overlap",
        )
    window_map = {row["quality_window_id"]: row for row in windows}
    interval_map = {row["invalid_interval_id"]: row for row in document["invalid_intervals"]}
    for interval in document["invalid_intervals"]:
        _require(interval["disposition"] == "SUSPECTED", f"{asset_id}: automatic confirmation")
        _require(interval["start_us"] < interval["end_us"], f"{asset_id}: invalid range")
        supports = [window_map[row] for row in interval["supporting_window_ids"]]
        _require(bool(supports), f"{asset_id}: invalid interval without support")
        _require(
            all(
                row["shot_interval_id"] == interval["shot_interval_id"]
                and row["risk_indicators"][interval["reason"]] > 0
                for row in supports
            ),
            f"{asset_id}: invalid support identity mismatch",
        )
    formal_rows = [
        json.loads(line)
        for line in (run / "assets" / asset_id / "keyframes-formal-quality.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]
    result = _load(run / "assets" / asset_id / "result-formal-quality.json")
    _require(result["algorithm_version"] == "coframe.cokey/v0.1.1", f"{asset_id}: CoKey version")
    _require(
        len(formal_rows) == expected_summary["formal_quality_keyframes"],
        f"{asset_id}: KF count",
    )
    for row in formal_rows:
        frame = FrameIdentity.model_validate(row["frame"])
        frozen = frames[frame.frame_index]
        _require(
            (
                frame.asset_id,
                frame.source_sha256,
                frame.source_stream_index,
                frame.pts,
                frame.time_base_num,
                frame.time_base_den,
                frame.source_time_us,
                frame.relative_time_us,
            )
            == (
                frozen["asset_id"],
                frozen["source_sha256"],
                frozen["stream_index"],
                frozen["pts"],
                frozen["time_base_num"],
                frozen["time_base_den"],
                frozen["presentation_time_us"],
                frozen["relative_time_us"],
            ),
            f"{asset_id}: formal keyframe source identity mismatch",
        )
        formal = row["formal_quality"]
        _require(formal is not None, f"{asset_id}: formal keyframe has no quality reference")
        window = window_map[formal["quality_window_id"]]
        _require(
            window["start_us"] <= frame.relative_time_us < window["end_us"],
            f"{asset_id}: keyframe outside referenced quality window",
        )
        final_ids = formal.get("invalid_interval_ids", [])
        final_reasons = formal.get("final_risk_reasons", [])
        _require(
            bool(final_ids) == bool(final_reasons),
            f"{asset_id}: final risk reasons and interval identities disagree",
        )
        for interval_id in final_ids:
            interval = interval_map[interval_id]
            _require(
                interval["shot_interval_id"] == row["shot_interval_id"]
                and interval["start_us"] <= frame.relative_time_us < interval["end_us"],
                f"{asset_id}: keyframe final risk reference does not contain the frame",
            )
        _require(
            not (HARD_TECHNICAL_RISKS & set(final_reasons)),
            f"{asset_id}: selected keyframe carries a hard technical final risk",
        )
        if final_reasons:
            _require(
                formal["risk_scope"] == "FINAL_INTERVAL"
                and formal["selection_status"] == "RETAINED_WITH_RISK"
                and math.isclose(
                    formal["selection_quality_score"],
                    formal["technical_quality_score"] * 0.72,
                    rel_tol=0,
                    abs_tol=1e-12,
                ),
                f"{asset_id}: retained final-risk keyframe has inconsistent disposition",
            )
        else:
            _require(
                formal["risk_scope"] == "NONE"
                and formal["selection_status"] == "RELIABLE_AVAILABLE",
                f"{asset_id}: risk-free keyframe has inconsistent disposition",
            )
    single_window_risks = sum(bool(row["formal_quality"]["risk_flags"]) for row in formal_rows)
    final_interval_risks = sum(
        row["formal_quality"]["risk_scope"] == "FINAL_INTERVAL" for row in formal_rows
    )
    return {
        "asset_id": asset_id,
        "frames": document["frames_processed"],
        "windows": len(windows),
        "invalid_intervals": len(document["invalid_intervals"]),
        "formal_keyframes": len(formal_rows),
        "source_identity": "PASS",
        "half_open_and_partition": "PASS",
        "formal_quality_reference": "PASS",
        "single_window_risk_keyframes": single_window_risks,
        "final_interval_risk_keyframes": final_interval_risks,
        "hard_final_risk_keyframes": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--controlled", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    controlled_path = args.controlled.resolve()
    quality_frozen, quality_config = load_quality_frozen()
    cokey_frozen, cokey_config = load_cokey_frozen()
    natural = _load(run / "natural-results.json")
    controlled = _load(controlled_path / "controlled-results.json")
    _require(
        natural["quality_source_sha256"] == quality_frozen["source_sha256"]
        and natural["quality_config_sha256"] == quality_config.sha256,
        "Natural run does not match the frozen CoQuality identity",
    )
    _require(
        natural["cokey_source_sha256"] == cokey_frozen["source_sha256"]
        and natural["cokey_config_sha256"] == cokey_config.sha256,
        "Natural keyframes do not match the frozen CoKey identity",
    )
    _require(
        controlled["algorithm_source_sha256"] == quality_frozen["source_sha256"]
        and controlled["config_sha256"] == quality_config.sha256,
        "Controlled run does not match the frozen CoQuality identity",
    )
    target_risks = {
        "blur": "BLUR_SUSPECTED",
        "dark": "BLACK_SCREEN",
        "bright": "OVER_EXPOSED",
        "jitter": "MOTION_UNSTABLE",
        "freeze": "FREEZE_SUSPECTED",
        "black": "BLACK_SCREEN",
        "occlusion": "OCCLUSION_SUSPECTED",
    }
    for scenario, reason in target_risks.items():
        _require(
            controlled["scenarios"][scenario]["coquality"]["risk_counts"].get(reason, 0) >= 1,
            f"Controlled scenario {scenario} did not detect {reason}",
        )
    for scenario in ("normal", "pan", "static", "flash", "night", "low-texture"):
        _require(
            controlled["scenarios"][scenario]["coquality"]["invalid_interval_count"] == 0,
            f"Controlled negative scenario {scenario} produced invalid intervals",
        )
    engineering = _load(ROOT / ".tools/phase-03-1-final-engineering/engineering-results.json")
    source_shots = {row["asset_id"]: row["shot_intervals"] for row in engineering["assets"]}
    assets = authorized_assets()
    result_map = {row["asset_id"]: row for row in natural["assets"]}
    manifest = {
        row["asset_id"]: row
        for row in (
            json.loads(line)
            for line in (run / "media-manifest.jsonl").read_text(encoding="utf-8").splitlines()
            if line
        )
    }
    audits = []
    for asset in assets:
        asset_id = asset.asset.asset_id
        frames = {
            int(row["frame_index"]): row
            for row in (
                json.loads(line)
                for line in (ROOT / manifest[asset_id]["frame_index_path"])
                .read_text(encoding="utf-8")
                .splitlines()
                if line
            )
        }
        audits.append(
            _verify_quality_asset(
                asset_id,
                run,
                source_shots[asset_id],
                frames,
                quality_config.sha256,
                result_map[asset_id],
            )
        )
    r3_receipt = _load(ROOT / ".tools/phase-03-2-cokey/archive-verification-r3.json")
    r3_public = ROOT / ".tools/phase-03-2-cokey/phase-03-2-cokey-r3.zip"
    expected_r3 = r3_receipt["public"]["sha256"]
    document = {
        "schema_version": "coframe.coquality-independent-verification/v1",
        "status": "PASS",
        "quality_algorithm_version": quality_frozen["algorithm_version"],
        "quality_source_sha256": quality_frozen["source_sha256"],
        "quality_config_sha256": quality_config.sha256,
        "cokey_algorithm_version": cokey_frozen["algorithm_version"],
        "cokey_source_sha256": cokey_frozen["source_sha256"],
        "cokey_config_sha256": cokey_config.sha256,
        "asset_count": len(audits),
        "frames_processed": sum(row["frames"] for row in audits),
        "quality_windows": sum(row["windows"] for row in audits),
        "invalid_intervals": sum(row["invalid_intervals"] for row in audits),
        "formal_keyframes": sum(row["formal_keyframes"] for row in audits),
        "all_windows_partition_trusted_shots": True,
        "all_invalid_intervals_half_open_and_supported": True,
        "all_formal_keyframes_match_source_index": True,
        "all_formal_keyframes_reference_quality": True,
        "single_window_risk_keyframes": sum(row["single_window_risk_keyframes"] for row in audits),
        "final_interval_risk_keyframes": sum(
            row["final_interval_risk_keyframes"] for row in audits
        ),
        "hard_final_risk_keyframes": 0,
        "controlled_negative_scenarios_without_invalid_intervals": [
            "normal",
            "pan",
            "static",
            "flash",
            "night",
            "low-texture",
        ],
        "phase_03_2_r3_archive_sha256": sha256_file(r3_public),
        "phase_03_2_r3_archive_unchanged": sha256_file(r3_public) == expected_r3,
        "assets": audits,
        "blind_test_accessed": False,
        "external_model_called": False,
    }
    _require(document["phase_03_2_r3_archive_unchanged"], "Phase 03.2 R3 archive changed")
    if args.output:
        write_json(args.output, document)
    print(json.dumps(document, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
