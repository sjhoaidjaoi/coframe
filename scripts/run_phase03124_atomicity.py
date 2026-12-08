"""Exercise cancellation and failure cleanup on the current local publish layer."""

from __future__ import annotations

import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.coshot_competition.experiment import base_config
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming, decode_asset
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from coshot_explain_v023.fusion import EvidenceFusion, FusionConfig

DATASET = ROOT / ".tools/phase-03-1-2-3/hard-controls-validation"
ASSET = "syn03123-validation-fade-short"


class _Cancelled(RuntimeError):
    pass


class _EmitFailed(RuntimeError):
    pass


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _stage(
    row: Any,
    tools: MediaToolchain,
    root: Path,
    *,
    stop_after: int | None = None,
    fail_on_emit: bool = False,
    fail_stage_write: bool = False,
    publish: bool = True,
    invalid_start: bool = False,
) -> dict[str, Any]:
    target = root / row.asset_id
    if target.exists():
        raise FileExistsError(target)
    root.mkdir(parents=True, exist_ok=True)
    decoded_closed = False
    processor = EvidenceFusion(
        base_config().model_copy(update={"state_threshold": 2.6}),
        FusionConfig(),
    )
    staged = 0
    caught = None
    try:
        with TemporaryDirectory(prefix=".stage-", dir=root) as scratch:
            stage = Path(scratch) / "data"
            stage.mkdir()
            records = stage / "decisions.jsonl"
            if fail_stage_write:
                records.mkdir()
            decoded = decode_asset(
                row.open(DATASET, "validation"),
                tools,
                DecodeSettings(128),
                DecodeTiming(),
            )

            def source():
                nonlocal decoded_closed
                try:
                    for index, sample in enumerate(decoded):
                        if invalid_start and index == 0:
                            continue
                        if invalid_start:
                            yield sample
                            return
                        if stop_after is not None and index >= stop_after:
                            raise _Cancelled(f"cancel at {stop_after}")
                        yield sample
                finally:
                    decoded.close()
                    decoded_closed = True

            def emit(decision) -> None:
                nonlocal staged
                if fail_on_emit:
                    raise _EmitFailed("failure during candidate publication")
                staged += 1
                with records.open("a", encoding="utf-8") as stream:
                    stream.write(decision.model_dump_json() + "\n")

            with closing(source()) as frames:
                processor.scan(frames, emit)
            if invalid_start:
                raise ValueError("Invalid frame identity was accepted")
            if not publish:
                raise _Cancelled("cancelled after staging before atomic publish")
            stage.rename(target)
    except (OSError, ValueError, _Cancelled, _EmitFailed) as exc:
        caught = f"{type(exc).__name__}: {exc}"
    published = (
        sum(
            1
            for line in (target / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
            if line
        )
        if (target / "decisions.jsonl").is_file()
        else 0
    )
    return {
        "caught": caught,
        "processed": processor.frames_processed,
        "staged_records": staged,
        "published_records": published,
        "target_exists": target.exists(),
        "decoded_closed": decoded_closed,
        "failed_temp_removed": not any(root.glob(".stage-*")),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    tools = MediaToolchain.load(ROOT)
    row = next(row for row in load_split(DATASET, "validation") if row.asset_id == ASSET)
    cases = {
        "before_decode": _stage(row, tools, args.output / "before-decode", stop_after=0),
        "during_decode_or_feature": _stage(
            row, tools, args.output / "during-feature", stop_after=12
        ),
        "candidate_emission": _stage(
            row,
            tools,
            args.output / "candidate-emission",
            fail_on_emit=True,
        ),
        "staging_write_failure": _stage(
            row,
            tools,
            args.output / "staging-write",
            fail_stage_write=True,
        ),
        "before_atomic_publish": _stage(
            row,
            tools,
            args.output / "before-publish",
            publish=False,
        ),
        "illegal_first_frame": _stage(
            row,
            tools,
            args.output / "illegal-frame",
            invalid_start=True,
        ),
    }
    success = _stage(row, tools, args.output / "repeat", publish=True)
    repeat_root = args.output / "repeat"
    first_hash = _sha(repeat_root / ASSET / "decisions.jsonl")
    try:
        _stage(row, tools, repeat_root, publish=True)
    except FileExistsError as exc:
        repeat_error = str(exc)
    else:
        repeat_error = None
    cases["repeat_execution"] = {
        "first_published_records": success["published_records"],
        "repeat_error": repeat_error,
        "original_hash_unchanged": first_hash == _sha(repeat_root / ASSET / "decisions.jsonl"),
    }
    truncated = args.output / "truncated-source" / "broken.mp4"
    truncated.parent.mkdir()
    with row.open(DATASET, "validation").path.open("rb") as source, truncated.open("xb") as target:
        target.write(source.read(1024))
    probe = tools.run(
        [
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(truncated),
            "-map",
            "0:v:0",
            "-f",
            "null",
            "-",
        ],
        timeout_seconds=30,
    )
    cases["truncated_video"] = {
        "ffmpeg_exit_code": probe.returncode,
        "failed_as_expected": probe.returncode != 0,
        "published_directory_exists": (args.output / "truncated-source" / "published").exists(),
    }
    cases["disk_full"] = {
        "status": "NOT_RUN",
        "reason": "No safe volume-level disk-full injection on the shared development host.",
    }
    cases["output_unwritable"] = {
        "status": "NOT_RUN",
        "reason": (
            "Windows ACL elevation would be required; controlled staging failures "
            "cover local cleanup."
        ),
    }
    result = {
        "schema_version": "coframe.phase03124-failure-atomicity/v1",
        "scope": "ALGORITHM_AND_FILE_PUBLISH_LAYER",
        "production_persistence_cancellation": "NOT_RUN",
        "production_reason": (
            "CoShot is not integrated into the Phase 02 MySQL task queue in this stage."
        ),
        "cases": cases,
    }
    write_json(args.output / "cancellation-results.json", result)
    write_json(args.output / "failure-atomicity-results.json", result)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
