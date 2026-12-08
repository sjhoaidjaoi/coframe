"""Replay the final CoShot candidate on the frozen Collier tail fade."""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from pathlib import Path

from coframe_evaluation.coshot.experiment import _decode_provisional_colour, load_split
from coframe_evaluation.coshot_phase03124.config import load_final_config
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource
from coshot_explain_v023.fusion import EvidenceFusion

DATASET = ROOT / ".tools/phase-03-1-2-1/public-final"
ASSET_ID = "pub03121-collier-graduation"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    row = next(row for row in load_split(DATASET, "train") if row.asset_id == ASSET_ID)
    asset = row.open(DATASET, "train")
    source = VerifiedSource.verify(asset.path, row.index.source_sha256)
    decisions: list[dict] = []
    base, fusion = load_final_config()
    processor = EvidenceFusion(base, fusion)
    with closing(
        _decode_provisional_colour(asset, tools, DecodeSettings(128), DecodeTiming())
    ) as frames:
        processor.scan(frames, lambda decision: decisions.append(decision.model_dump(mode="json")))
    source.reverify()
    primary = [decision for decision in decisions if decision["continuation_of"] is None]
    tail = [decision for decision in primary if 1760 <= decision["anchor"]["frame_index"] <= 1799]
    match = [
        decision
        for decision in tail
        if decision["selected"]["kind"] == "FADE_OUT"
        and decision["selected"]["end_frame"] is not None
        and decision["anchor"]["frame_index"] == 1778
        and decision["selected"]["end_frame"]["frame_index"] == 1784
    ]
    result = {
        "schema_version": "coframe.phase03124-collier/v1",
        "asset_id": ASSET_ID,
        "source_sha256": row.index.source_sha256,
        "frame_count": row.index.frame_count,
        "processed": processor.frames_processed,
        "cache_peak_frames": processor.peak_cache,
        "status": "PASS" if match else "FAIL",
        "expected": {"kind": "FADE_OUT", "start": 1778, "end": 1784},
        "matches": match,
        "tail_decisions": tail,
        "provenance_status": "DEVELOPMENT_FAILURE_CASE_NOT_INDEPENDENT_VALIDATION",
        "historical_result_modified": False,
    }
    write_json(args.output / "collier-v023.json", result)
    print(json.dumps({"status": result["status"], "tail": tail}))
    return 0 if match else 1


if __name__ == "__main__":
    raise SystemExit(main())
