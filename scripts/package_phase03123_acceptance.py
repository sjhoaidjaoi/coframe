"""Package source, exact-frame evidence, reports and hashes for Phase 03.1.2.3."""

from __future__ import annotations

import argparse
import hashlib
from collections.abc import Iterable
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tools/phase-03-1-2-3"


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _allowed(path: Path) -> bool:
    name = path.name.casefold()
    return (
        not name.startswith(".env")
        and "blind" not in name
        and path.suffix.casefold() not in {".mp4", ".webm", ".mov", ".mkv", ".wav", ".mp3"}
    )


def _tree(root: Path, suffixes: set[str]) -> Iterable[Path]:
    if not root.exists():
        return ()
    return (
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.casefold() in suffixes and _allowed(path)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    protection = read_json(WORK / "git-audit-final.json")
    status = read_json(WORK / "final-status.json")
    source_names = sorted(
        {
            *protection["authorized_existing_changes"],
            *protection["added_workspace_entries"],
        }
    )
    files: dict[str, Path] = {
        f"source/{name}": ROOT / name for name in source_names if _allowed(ROOT / name)
    }
    evidence_files = {
        WORK / "final-status.json",
        WORK / "frozen-v022-final.json",
        WORK / "git-audit-final.json",
        WORK / "end-snapshot.json",
        WORK / "checks.json",
        WORK / "regression-junit.xml",
        WORK / "review-final/review-status.json",
        WORK / "review-final/review-smoke.json",
        WORK / "performance-final/performance.json",
    }
    for path in evidence_files:
        files[f"evidence/{path.relative_to(WORK).as_posix()}"] = path
    evidence_roots = (
        WORK / "checks",
        WORK / "collier-baseline-v021-final",
        WORK / "collier-v022-start1778",
        WORK / "review-final",
        WORK / "hard-results-final",
        WORK / "experiments-final-2",
    )
    for directory in evidence_roots:
        for path in _tree(directory, {".json", ".jsonl", ".csv", ".png", ".log", ".xml"}):
            files[f"evidence/{path.relative_to(WORK).as_posix()}"] = path
    for directory in (WORK / "hard-controls-v2", WORK / "hard-controls-validation"):
        for path in _tree(directory, {".json", ".jsonl"}):
            files[f"datasets/{directory.name}/{path.relative_to(directory).as_posix()}"] = path
    for path in _tree(WORK / "performance-fixtures", {".json", ".jsonl"}):
        relative = path.relative_to(WORK / "performance-fixtures").as_posix()
        files[f"datasets/performance-fixtures/{relative}"] = path
    files["README.md"] = WORK / "acceptance-readme.md"
    sums = {name: _digest(path) for name, path in sorted(files.items())}
    archive = WORK / "phase-03-1-2-3-acceptance.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=7) as bundle:
        for name, path in sorted(files.items()):
            bundle.write(path, name)
        bundle.writestr(
            "SHA256SUMS.txt",
            "".join(f"{checksum}  {name}\n" for name, checksum in sums.items()),
        )
    with ZipFile(archive) as bundle:
        if bundle.testzip() is not None:
            raise ValueError("Acceptance ZIP failed CRC")
        expected = {*sums, "SHA256SUMS.txt"}
        if set(bundle.namelist()) != expected:
            raise ValueError("Acceptance ZIP member set differs from its manifest")
        for name, checksum in sums.items():
            if hashlib.sha256(bundle.read(name)).hexdigest() != checksum:
                raise ValueError(f"Corrupt ZIP member {name}")
    result = {
        "schema_version": "coframe.phase03123-archive-verification/v1",
        "status": "PASS",
        "sha256": _digest(archive),
        "bytes": archive.stat().st_size,
        "verified_members": len(sums),
        "phase_status": status["PHASE_03_1_2_3_STATUS"],
        "evidence_package": status["EVIDENCE_PACKAGE"],
    }
    write_json(WORK / "archive-verification.json", result)
    print(result)


if __name__ == "__main__":
    main()
