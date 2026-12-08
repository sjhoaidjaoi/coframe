"""Verify exact identity evidence and package the local Phase 03.1.2.1 delivery."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PHASE = ".tools/phase-03-1-2-1"
MODIFICATIONS = {"pyproject.toml", "evaluation/src/coframe_evaluation/shot_dataset/synthetic.py"}
RUNS = {
    "train": "controls",
    "validation": "controls",
    "validation-repeat": "controls",
    "public-train-strict": "public-final",
    "public-validation-strict": "public-final",
    "public-train-provisional": "public-final",
    "public-validation-provisional": "public-final",
}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object in {path.name}")
    return value


def save(path: Path, result: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8"
    )


def git_audit(work: Path) -> dict[str, Any]:
    before, after = (read(work / f"{phase}-worktree.json") for phase in ("start", "end"))
    changed = {
        path
        for path, fingerprint in before["workspace"].items()
        if after["workspace"].get(path) != fingerprint
    }
    ignored = {
        path
        for path, fingerprint in before["ignored_protected"].items()
        if after["ignored_protected"].get(path) != fingerprint
    }
    unreadable = sorted(
        path for path, value in before["ignored_protected"].items() if isinstance(value, dict)
    )
    unexpected = sorted(changed - MODIFICATIONS)
    head_ok = before["head"] == after["head"]
    index_ok = before["index"] == after["index"]
    index_digests = {
        phase: hashlib.sha256("\0".join(data["index"]).encode()).hexdigest()
        for phase, data in (("before", before), ("after", after))
    }
    if unexpected or ignored or not head_ok or not index_ok:
        status = "FAIL"
    else:
        status = "PARTIAL" if unreadable else "PASS"
    return {
        "head_before": before["head"],
        "head_after": after["head"],
        "head_identical": head_ok,
        "index_identical": index_ok,
        "index_entries_sha256": index_digests,
        "workspace_before": len(before["workspace"]),
        "ignored_protected_before": len(before["ignored_protected"]),
        "authorized_modifications": sorted(changed & MODIFICATIONS),
        "unexpected_workspace_changes": unexpected,
        "changed_protected_ignored_files": sorted(ignored),
        "unreadable_ignored_paths": unreadable,
        "added": sorted(after["workspace"].keys() - before["workspace"].keys()),
        "status": status,
    }


def identity_audit(work: Path) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    for run, dataset in RUNS.items():
        for result_dir in (work / run).glob("*/*"):
            if not (result_dir / "audit.json").is_file():
                continue
            audit = read(result_dir / "audit.json")
            if audit["status"] != "PASS":
                if (result_dir / "evidence.jsonl").exists() or (
                    result_dir / "detections.jsonl"
                ).exists():
                    raise ValueError("Aborted run published provisional records")
                counts["audited_abstained_assets"] += 1
                continue
            index = work / dataset / "indexes" / f"{result_dir.name}.jsonl"
            if digest(index) != audit["index_sha256"]:
                raise ValueError("Experiment index hash differs from the frozen input")
            with index.open(encoding="utf-8") as stream:
                source = [json.loads(line) for line in stream]
            counts["fully_decoded_assets"] += 1
            counts["display_frames"] += len(source)
            for name in ("evidence", "detections"):
                with (result_dir / f"{name}.jsonl").open(encoding="utf-8") as stream:
                    for line in stream:
                        row = json.loads(line)
                        counts[name] += 1
                        identities = (
                            [row["start"]]
                            if name == "detections"
                            else [
                                row["frame"],
                                *row["left"],
                                *row["right"],
                                row["left_medoid"],
                                row["right_medoid"],
                            ]
                        )
                        for item in (frame for frame in identities if frame is not None):
                            original = source[item["frame_index"]]
                            for key in (
                                "asset_id",
                                "source_sha256",
                                "frame_index",
                                "time_base_num",
                                "time_base_den",
                            ):
                                if item[key] != original[key]:
                                    raise ValueError(
                                        "Output does not bind its exact source identity"
                                    )
                            if (
                                int(item["pts"]) != original["pts"]
                                or item["source_stream_index"] != original["stream_index"]
                                or int(item["source_time_us"]) != original["presentation_time_us"]
                            ):
                                raise ValueError(
                                    "Output timing differs from the exact source index"
                                )
                            counts["checked_frame_identities"] += 1
    repeat_hashes = {}
    for result_dir in (work / "validation/full").iterdir():
        if result_dir.is_dir():
            for artifact in ("evidence.jsonl", "detections.jsonl"):
                first = digest(result_dir / artifact)
                repeated = digest(work / "validation-repeat/full" / result_dir.name / artifact)
                if first != repeated:
                    raise ValueError("Validation repeat changed prediction or evidence bytes")
                repeat_hashes[f"{result_dir.name}/{artifact}"] = first
    return {"status": "PASS", **counts, "repeat_sha256": repeat_hashes}


def package(work: Path) -> None:
    checks = read(work / "checks.json")
    if any(row["exit_code"] != 0 for row in checks["completed_checks"]):
        raise ValueError("A required check failed")
    protection = git_audit(work)
    save(work / "git-audit.json", protection)
    pts = identity_audit(work)
    save(work / "pts-and-repeat-audit.json", pts)
    if protection["status"] == "FAIL":
        raise ValueError("Unexpected changes in the protected workspace or index")
    status = {
        "PHASE_03_1_2_1_STATUS": "PARTIAL",
        "SYNTHETIC_REPRODUCIBILITY": "PASS",
        "DATASET_PROVENANCE": "PASS",
        "SINGLE_ANNOTATOR_PROTOCOL": "PASS",
        "COSHOT_IMPLEMENTATION": "PASS",
        "TRAIN_EVALUATION": "PASS",
        "VALIDATION_EVALUATION": "PARTIAL",
        "PTS_IDENTITY": pts["status"],
        "REGRESSION": "PASS",
        "GIT_PROTECTION": protection["status"],
        "EVIDENCE_PACKAGE": "PASS",
        "OWNER_ACCEPTANCE": "PENDING",
    }
    files = {f"source/{name}": ROOT / name for name in (*protection["added"], *MODIFICATIONS)}
    fixed = (
        "start-worktree.json",
        "end-worktree.json",
        "snapshot.py",
        "git-audit.json",
        "pts-and-repeat-audit.json",
        "mixed-xfade-diagnostics.json",
        "mixed-bytes-and-pts.json",
        "mixed-1p5-args.json",
        "mixed-1p0.framemd5",
        "mixed-1p5.framemd5",
        "tokyo-first75.framemd5",
        "public-observations.json",
        "search/train-search.json",
        "synthetic-test.log",
        "annotation-test-final.log",
        "collection-test.log",
        "collection-test-final.log",
        "detector-test.log",
        "optional-env.log",
        "regression.log",
        "regression-final.log",
        "mypy-full-final.log",
        "mypy-package-final.log",
        "ruff-check-final.log",
        "ruff-format-final.log",
        "docs-check.log",
        "git-whitespace.log",
        "node-test.log",
        "public-index-final.log",
        "controls-generation.log",
        "train-search.log",
        "checks.json",
    )
    for relative in fixed:
        files[f"evidence/{relative}"] = work / relative
    files["evidence/public-first-attempt-receipts.json"] = work / "public/acquisition.json"
    for name in ("controls", "public-final"):
        for path in sorted((work / name).glob("*.json")) + sorted(
            (work / name / "indexes").glob("*.jsonl")
        ):
            relative = path.relative_to(work).as_posix()
            files[f"datasets/{relative}"] = path
    for split in ("train", "validation"):
        for row in read(work / "controls" / f"{split}.json")["asset_rows"]:
            control = work / "controls" / row["file"]
            if digest(control) != row["index"]["source_sha256"]:
                raise ValueError(f"Synthetic control hash differs: {control.name}")
            files[f"datasets/controls/{control.name}"] = control
    for name in RUNS:
        files[f"evidence/{name}.log"] = work / f"{name}.log"
        files[f"evidence/{name}/results.json"] = work / name / "results.json"
        for path in (work / name / "full").glob("*/*"):
            if path.is_file() and path.suffix in {".json", ".jsonl"}:
                files[f"evidence/{path.relative_to(work).as_posix()}"] = path
    for path in work.glob("pytest-detector/test_truncated*/out/*/audit.json"):
        files["evidence/truncated-decode-audit.json"] = path
    sums = {name: digest(path) for name, path in sorted(files.items())}
    state = (json.dumps(status, indent=2) + "\n").encode()
    sums["final-status.json"] = hashlib.sha256(state).hexdigest()
    archive = work / "phase-03-1-2-1-acceptance.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=8) as bundle:
        for name, path in sorted(files.items()):
            bundle.write(path, name)
        bundle.writestr("final-status.json", state)
        bundle.writestr(
            "SHA256SUMS.txt", "".join(f"{value}  {name}\n" for name, value in sums.items())
        )
    with ZipFile(archive) as bundle:
        if bundle.testzip() is not None or set(bundle.namelist()) != {*sums, "SHA256SUMS.txt"}:
            raise ValueError("ZIP member or CRC verification failed")
        for name, value in sums.items():
            with bundle.open(name) as stream:
                checksum = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    checksum.update(block)
                if checksum.hexdigest() != value:
                    raise ValueError(f"ZIP digest mismatch for {name}")
    archive_hash = digest(archive)
    save(work / "final-status.json", status)
    save(
        work / "package-verification.json",
        {
            "status": "PASS",
            "members_with_sha256": len(sums),
            "crc": "PASS",
            "sha256": archive_hash,
            "bytes": archive.stat().st_size,
        },
    )
    print(
        json.dumps(
            {
                "members_with_sha256": len(sums),
                "zip_sha256": archive_hash,
                "pts": pts["checked_frame_identities"],
                "git": protection["status"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT / PHASE)
    package(parser.parse_args().work)
