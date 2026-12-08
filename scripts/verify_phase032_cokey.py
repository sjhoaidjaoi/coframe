"""Independently verify Phase 03.2 keyframes, budgets and frozen identities."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, cast

from coframe_evaluation.cokey.config import load_frozen, source_sha256
from coframe_evaluation.cokey.dataset import authorized_assets
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.contracts import FrameIdentity


def _load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def _verify_asset(
    asset_id: str,
    asset_dir: Path,
    intervals: list[dict[str, Any]],
    frames: dict[int, dict[str, Any]],
    config_sha256: str,
    budget: int,
) -> dict[str, Any]:
    path = asset_dir / "keyframes-cokey.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    interval_map = {row["interval_id"]: row for row in intervals}
    seen_ids = set()
    ranks: dict[str, list[int]] = {}
    for row in rows:
        frame = row["frame"]
        index = int(frame["frame_index"])
        if row["config_sha256"] != config_sha256:
            raise ValueError(f"Config mismatch in {asset_id}")
        if row["keyframe_id"] in seen_ids:
            raise ValueError(f"Duplicate keyframe ID in {asset_id}")
        seen_ids.add(row["keyframe_id"])
        model = FrameIdentity.model_validate(frame)
        expected_id = hashlib.sha256(
            (
                f"{row['algorithm_version']}:{config_sha256}:"
                f"{row['shot_interval_id']}:{model.model_dump_json()}"
            ).encode()
        ).hexdigest()
        if row["keyframe_id"] != expected_id:
            raise ValueError(f"Stable keyframe ID mismatch in {asset_id}")
        frozen_frame = frames.get(index)
        if frozen_frame is None:
            raise ValueError(f"Keyframe frame is outside index for {asset_id}")
        actual = (
            frame["asset_id"],
            frame["source_sha256"],
            frame["source_stream_index"],
            frame["frame_index"],
            int(frame["pts"]),
            frame["time_base_num"],
            frame["time_base_den"],
            int(frame["source_time_us"]),
            int(frame["relative_time_us"]),
            int(frame["duration_pts"]) if frame["duration_pts"] is not None else None,
        )
        expected = (
            frozen_frame["asset_id"],
            frozen_frame["source_sha256"],
            frozen_frame["stream_index"],
            frozen_frame["frame_index"],
            frozen_frame["pts"],
            frozen_frame["time_base_num"],
            frozen_frame["time_base_den"],
            frozen_frame["presentation_time_us"],
            frozen_frame["relative_time_us"],
            frozen_frame["duration_pts"],
        )
        if actual != expected:
            raise ValueError(f"Keyframe does not match exact source index in {asset_id}")
        interval = interval_map[row["shot_interval_id"]]
        if not (
            interval["start_frame_index"] <= index < interval["end_frame_index_exclusive"]
            and interval["start_relative_us"]
            <= model.relative_time_us
            < interval["end_relative_us"]
        ):
            raise ValueError(f"Keyframe is outside its half-open shot in {asset_id}")
        ranks.setdefault(row["shot_interval_id"], []).append(int(row["rank"]))
        if int(row["rank"]) > int(row["shot_budget"]) or int(row["shot_budget"]) > 5:
            raise ValueError(f"Per-shot rank or budget violation in {asset_id}")
    for shot_ranks in ranks.values():
        if sorted(shot_ranks) != list(range(1, len(shot_ranks) + 1)):
            raise ValueError(f"Non-contiguous ranks in {asset_id}")
    if len(rows) > budget:
        raise ValueError(f"Global budget exceeded in {asset_id}")
    return {
        "asset_id": asset_id,
        "keyframes": len(rows),
        "shots_with_keyframes": len(ranks),
        "budget": budget,
        "budget_satisfied": len(rows) <= budget,
        "source_identity": "PASS",
        "interval_membership": "PASS",
        "rank_contract": "PASS",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    frozen, config = load_frozen()
    run = args.run.resolve()
    natural = _load(run / "natural-results.json")
    if (
        natural["config_sha256"] != config.sha256
        or natural["algorithm_source_sha256"] != source_sha256()
        or natural["upstream_state"] != "PROVISIONAL_SHOT_OUTPUT"
    ):
        raise ValueError("Natural experiment is not bound to the frozen CoKey identity")
    results = _load(ROOT / ".tools/phase-03-1-final-engineering/engineering-results.json")
    assets = {item.asset.asset_id: item for item in authorized_assets()}
    manifest = [
        json.loads(line)
        for line in (run / "media-manifest.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    index_paths = {row["asset_id"]: ROOT / row["frame_index_path"] for row in manifest}
    source_rows = {row["asset_id"]: row for row in results["assets"]}
    result_rows = {row["asset_id"]: row for row in natural["assets"]}
    audits = []
    method_file_count = 0
    for asset_id in sorted(assets):
        frames = {
            int(row["frame_index"]): row
            for row in (
                json.loads(line)
                for line in index_paths[asset_id].read_text(encoding="utf-8").splitlines()
                if line
            )
        }
        budget = int(result_rows[asset_id]["coverage_first_budget"])
        audits.append(
            _verify_asset(
                asset_id,
                run / "assets" / asset_id,
                source_rows[asset_id]["shot_intervals"],
                frames,
                config.sha256,
                budget,
            )
        )
        method_file_count += len(list((run / "assets" / asset_id).glob("keyframes-*.jsonl")))
    document = {
        "schema_version": "coframe.cokey-independent-verification/v1",
        "status": "PASS",
        "algorithm_version": frozen["algorithm_version"],
        "source_sha256": frozen["source_sha256"],
        "config_sha256": config.sha256,
        "frozen_config_sha256": sha256_file(ROOT / "evaluation/configs/cokey/frozen.json"),
        "assets": audits,
        "asset_count": len(audits),
        "primary_keyframes": sum(row["keyframes"] for row in audits),
        "method_output_files": method_file_count,
        "all_keyframes_map_to_exact_source_index": True,
        "all_intervals_half_open": True,
        "all_budgets_satisfied": all(row["budget_satisfied"] for row in audits),
        "blind_test_accessed": False,
        "external_model_called": False,
    }
    if args.output:
        write_json(args.output, document)
    print(json.dumps(document, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
