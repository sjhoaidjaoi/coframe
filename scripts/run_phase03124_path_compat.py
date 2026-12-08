"""Run frozen CoShot from a dataset root containing Chinese characters and spaces."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATASET = ROOT / ".tools/phase-03-1-2-4/performance-long"
ASSET = "perf03124-10min-720p30"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--asset-id", default=ASSET)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("This compatibility case is registered for Windows")
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)

    from coframe_evaluation.coshot.experiment import load_split
    from coframe_evaluation.coshot_phase03123.performance import _in_process
    from coframe_evaluation.shot_dataset.coshot_collection import ROOT as DATASET_ROOT
    from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
    from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

    source_catalog = read_json(SOURCE_DATASET / "train.json")
    rows = [row for row in source_catalog["asset_rows"] if row["asset_id"] == args.asset_id]
    if len(rows) != 1:
        raise ValueError("Expected exactly one frozen source asset")
    row = rows[0]
    indexes = output / "indexes"
    indexes.mkdir()
    shutil.copyfile(SOURCE_DATASET / row["file"], output / row["file"])
    shutil.copyfile(
        SOURCE_DATASET / "indexes" / f"{args.asset_id}.jsonl",
        indexes / f"{args.asset_id}.jsonl",
    )
    write_json(
        output / "train.json",
        {
            "schema_version": "coframe.coshot-split/v1",
            "split": "train",
            "asset_rows": rows,
        },
    )
    write_json(
        output / "validation.json",
        {
            "schema_version": "coframe.coshot-split/v1",
            "split": "validation",
            "asset_rows": [],
        },
    )

    tools = MediaToolchain.load(DATASET_ROOT)
    loaded = load_split(output, "train")
    if len(loaded) != 1:
        raise ValueError("Compatibility dataset did not load exactly one asset")
    result = _in_process(loaded[0], output, tools)
    if result["processed"] != loaded[0].index.frame_count:
        raise ValueError("Compatibility run did not process the full verified frame index")
    report = {
        "schema_version": "coframe.phase03124-device-path-compat/v1",
        "status": "PASS",
        "dataset_root": str(output),
        "contains_chinese_characters": True,
        "contains_spaces": True,
        "relative_media_file": row["file"],
        "resolved_media_file": str((output / row["file"]).resolve()),
        "media_file_sha256": sha256_file(output / row["file"]),
        "index_file_sha256": sha256_file(indexes / f"{args.asset_id}.jsonl"),
        "ffmpeg": str(tools.ffmpeg),
        "ffprobe": str(tools.ffprobe),
        "result": result,
    }
    (output / "compatibility-result.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(output), "processed": result["processed"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
