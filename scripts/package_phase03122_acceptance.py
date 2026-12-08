"""Audit frame identities, protected files and source isolation, then verify the stage ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / ".tools/phase-03-1-2-1"
WORK = ROOT / ".tools/phase-03-1-2-2"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", "utf-8")


def lines(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def identities(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if {"asset_id", "frame_index", "pts", "time_base_den", "source_sha256"} <= value.keys():
            yield value
        else:
            for part in value.values():
                yield from identities(part)
    elif isinstance(value, (list, tuple)):
        for part in value:
            yield from identities(part)


def run_sources() -> dict[str, Path]:
    sources = {
        "train": WORK / "new-train",
        "validation": WORK / "new-validation",
        "validation-repeat": WORK / "new-validation",
        "holdout": WORK / "holdout-data",
        "holdout-repeat": WORK / "holdout-data",
    }
    for split in ("train", "validation"):
        sources[f"legacy-{split}"] = BEFORE / "controls"
        sources[f"legacy-guard-{split}"] = BEFORE / "controls"
        sources[f"public-legacy-{split}"] = BEFORE / "public-final"
        sources[f"public-new-{split}"] = WORK / "public-new"
        sources[f"public-guard-legacy-{split}"] = BEFORE / "public-final"
        sources[f"public-guard-new-{split}"] = WORK / "public-new"
    return sources


def verify_results(sources: dict[str, Path]) -> dict[str, Any]:
    total: Counter[str] = Counter()
    repeat = {}
    queue = WORK / "public-review-queue.jsonl"
    with queue.open("w", encoding="utf-8", newline="\n") as review:
        for run, dataset in sources.items():
            document = read(WORK / run / "results.json")
            if not document["variants"]:
                raise ValueError("Empty experiment")
            for path in (WORK / run).glob("*/*/audit.json"):
                audit = read(path)
                total["audits"] += 1
                decisions = path.with_name("decisions.jsonl")
                if audit["status"] != "PASS":
                    if decisions.exists():
                        raise ValueError("An aborted run committed provisional evidence")
                    total["failed_assets"] += 1
                    continue
                frame_path = dataset / "indexes" / f"{audit['asset_id']}.jsonl"
                if digest(frame_path) != audit["index_sha256"]:
                    raise ValueError("Experiment used a different frame index")
                index = list(lines(frame_path))
                if audit["processed"] != len(index):
                    raise ValueError("Experiment processed an incorrect number of displayed frames")
                for decision in lines(decisions):
                    for row in identities(decision):
                        record = index[row["frame_index"]]
                        keys = (
                            "asset_id",
                            "source_sha256",
                            "frame_index",
                            "time_base_num",
                            "time_base_den",
                        )
                        if (
                            any(row[key] != record[key] for key in keys)
                            or int(row["pts"]) != record["pts"]
                        ):
                            raise ValueError(
                                "An evidence reference is not bound to the source frame"
                            )
                        total["verified_frame_references"] += 1
                    transition = decision.get("transition")
                    if transition:
                        start, end = transition["start_frame"], transition["end_frame"]
                        if int(transition["start_pts"]) != int(start["pts"]) or transition[
                            "time_base"
                        ] != [start["time_base_num"], start["time_base_den"]]:
                            raise ValueError("Transition timing differs from the observed start")
                        if end:
                            if int(transition["end_pts"]) != int(end["pts"]) or int(
                                end["pts"]
                            ) <= int(start["pts"]):
                                raise ValueError(
                                    "Exclusive right endpoint differs from the observed frame"
                                )
                            total["observed_exclusive_endpoints"] += 1
                        elif transition["end_pts"] is not None:
                            raise ValueError("A missing end frame cannot carry a fabricated PTS")
                    if run.startswith("public-guard-") and decision["continuation_of"] is None:
                        packet = {
                            "reference_state": "AI_ASSISTED_PROVISIONAL",
                            "split": audit["split"],
                            "decision_id": decision["decision_id"],
                            "anchor": decision["anchor"],
                            "category": decision["category"],
                            "candidate": decision["selected"],
                            "decision_artifact": f"{run}/full/{audit['asset_id']}/decisions.jsonl",
                        }
                        review.write(json.dumps(packet, ensure_ascii=False) + "\n")
                        total["public_review_items"] += 1
    for old, rerun in (("validation", "validation-repeat"), ("holdout", "holdout-repeat")):
        for expected in (WORK / old / "full").glob("*/decisions.jsonl"):
            replayed = WORK / rerun / "full" / expected.parent.name / expected.name
            value = digest(expected)
            if digest(replayed) != value:
                raise ValueError(f"Replay differs for {expected.parent.name}")
            repeat[f"{old}/{expected.parent.name}"] = value
    verdict = {"status": "PASS", **total, "repeat_files": repeat}
    write(WORK / "frame-and-replay-audit.json", verdict)
    return verdict


def verify_git() -> dict[str, Any]:
    begin, end = (read(WORK / f"{name}-worktree.json") for name in ("start", "end"))
    stage = hashlib.sha256("\0".join(begin["index"]).encode()).hexdigest()
    changed = sorted(
        name for name, value in begin["workspace"].items() if end["workspace"].get(name) != value
    )
    ignored = sorted(
        name
        for name, value in begin["ignored_protected"].items()
        if end["ignored_protected"].get(name) != value
    )
    if (
        begin["head"] != end["head"]
        or begin["index"] != end["index"]
        or ignored
        or set(changed) - {"pyproject.toml"}
    ):
        raise ValueError("Protected files or Git entries changed unexpectedly")
    results = {
        "status": "PASS",
        "head": begin["head"],
        "index_sha256": stage,
        "existing_worktree_files": len(begin["workspace"]),
        "protected_ignored_files": len(begin["ignored_protected"]),
        "authorized_modified": changed,
        "added": sorted(end["workspace"].keys() - begin["workspace"].keys()),
        "scope_exclusions": begin["excluded"],
        "changed_protected_ignored": ignored,
    }
    write(WORK / "git-audit.json", results)
    return results


def package() -> None:
    sources = run_sources()
    frame_audit = verify_results(sources)
    protection = verify_git()
    status = read(WORK / "final-status.json")
    files = {
        f"source/{name}": ROOT / name
        for name in (*protection["added"], *protection["authorized_modified"])
    }
    for path in sorted(WORK.iterdir()):
        if path.is_file() and path.suffix in {".log", ".json", ".jsonl", ".py"}:
            files[f"evidence/{path.name}"] = path
    for directory, location in (
        ("new-train", WORK / "new-train"),
        ("new-validation", WORK / "new-validation"),
        ("holdout-data", WORK / "holdout-data"),
        ("legacy-controls", BEFORE / "controls"),
        ("legacy-public", BEFORE / "public-final"),
        ("public-new", WORK / "public-new"),
    ):
        items = [*location.glob("*.json"), *location.glob("indexes/*.jsonl")]
        if "public" not in directory:
            items.extend(location.glob("*.mp4"))
        for path in items:
            files[f"datasets/{directory}/{path.relative_to(location).as_posix()}"] = path
    for run in sources:
        paths = [
            WORK / run / "results.json",
            *(WORK / run).glob("*/*/audit.json"),
            *(WORK / run).glob("*/*/decisions.jsonl"),
        ]
        for path in paths:
            files[f"experiments/{path.relative_to(WORK).as_posix()}"] = path
    for path in (WORK / "v020-source").rglob("*.py"):
        relative = path.relative_to(WORK / "v020-source").as_posix()
        files[f"predecessor/phase-0322-first-freeze/{relative}"] = path
    for path in (
        WORK / "search/search.json",
        WORK / "final-search/search.json",
        WORK / "pilot-search/search.json",
    ):
        files[f"experiments/{path.relative_to(WORK).as_posix()}"] = path
    for path in (WORK / "pytest-fusion-guard").glob("test_truncated*/out/*/audit.json"):
        files["evidence/truncated-decode-audit.json"] = path
    sums = dict((name, digest(path)) for name, path in sorted(files.items()))
    archive = WORK / "phase-03-1-2-2-acceptance.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=7) as bundle:
        for name, path in sorted(files.items()):
            bundle.write(path, name)
        bundle.writestr(
            "SHA256SUMS.txt", "".join(f"{value}  {name}\n" for name, value in sums.items())
        )
    with ZipFile(archive) as bundle:
        if bundle.testzip() is not None or set(bundle.namelist()) != {*sums, "SHA256SUMS.txt"}:
            raise ValueError("ZIP failed CRC or member verification")
        for member, expected in sums.items():
            hash_object = hashlib.sha256()
            with bundle.open(member) as stream:
                for part in iter(lambda: stream.read(1024 * 1024), b""):
                    hash_object.update(part)
            if hash_object.hexdigest() != expected:
                raise ValueError(f"Corrupt ZIP member {member}")
    result = {
        "status": "PASS",
        "sha256": digest(archive),
        "bytes": archive.stat().st_size,
        "verified_members": len(sums),
        "verified_frame_references": frame_audit["verified_frame_references"],
        "phase_status": status["PHASE_03_1_2_2_STATUS"],
    }
    write(WORK / "archive-verification.json", result)
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    package()
