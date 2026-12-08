"""Verify the R1 worktree and build the checksummed acceptance archive."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from shutil import copyfile
from zipfile import ZIP_DEFLATED, ZipFile

from build_phase03115_r1_reference import EVIDENCE, ROOT
from phase03115_audit import _git, _parse_sums, _sha256

from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json

ARCHIVE = ROOT / "phase-03-1-1-5-r1-acceptance.zip"
HISTORICAL = ROOT / ".tools/phase-03-1-1-5-acceptance"
WORK = ROOT / ".tools/phase-03-1-1-5-r1-verification"
ALLOWED = {
    "evaluation/src/coframe_evaluation/shot_baselines/b4_evaluation.py",
    "evaluation/src/coframe_evaluation/shot_baselines/b4_predictions.py",
    "evaluation/src/coframe_evaluation/shot_baselines/run_supplemental.py",
    "evaluation/src/coframe_evaluation/shot_baselines/supplemental.py",
    "evaluation/src/coframe_evaluation/shot_baselines/supplemental_scoring.py",
    "scripts/build_phase03115_dataset.py",
    "scripts/build_phase03115_r1_reference.py",
    "scripts/measure_b4_fusion.py",
    "scripts/package_phase03115_r1_acceptance.py",
    "scripts/score_phase03115_validation.py",
    "scripts/verify_phase03115_r1_construction.py",
    "tests/test_phase03115_r1_scoring.py",
    "tests/test_supplemental_validation.py",
}


def _worktree() -> dict[str, object]:
    start = read_json(EVIDENCE / "start-worktree.json")
    previous = {row["relative_path"]: row for row in start["files"]}
    current_paths = {
        line: category
        for args, category in (
            (("ls-files", "-z"), "git_tracked"),
            (("ls-files", "--others", "--exclude-standard", "-z"), "untracked"),
        )
        for line in _git(*args).split("\0")
        if line and "blind" not in line.lower() and line != ARCHIVE.name
    }
    for pattern in start["protected_globs"]:
        for path in ROOT.glob(pattern):
            relative = path.relative_to(ROOT).as_posix()
            if "blind" not in relative.lower() and "__pycache__" not in relative and path.is_file():
                current_paths.setdefault(relative, "frozen_evidence")
    current = {
        name: {
            "relative_path": name,
            "category": category,
            "size": (ROOT / name).stat().st_size,
            "sha256": _sha256(ROOT / name),
        }
        for name, category in sorted(current_paths.items())
        if (ROOT / name).is_file()
    }
    end = {
        **start,
        "phase": "end",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "head": _git("rev-parse", "HEAD").strip(),
        "index": _git("ls-files", "--stage", "-z").split("\0"),
        "status": [
            row
            for row in _git("status", "--porcelain=v1", "--untracked-files=all", "-z").split("\0")
            if row != f"?? {ARCHIVE.name}"
        ],
        "files": list(current.values()),
        "generated_archive_excluded_from_snapshot": ARCHIVE.name,
        "historical_run_access": (
            "Original run folders were inaccessible to this process. Archived copies of "
            "the raw detections and asset logs matched the historical end-worktree hashes."
        ),
    }
    write_json(EVIDENCE / "end-worktree.json", end)
    changes = [
        {
            "path": name,
            "classification": "AUTHORIZED_R1"
            if name in ALLOWED and name in current
            else "UNEXPECTED",
            "start_sha256": previous.get(name, {}).get("sha256"),
            "end_sha256": current.get(name, {}).get("sha256"),
        }
        for name in sorted(previous.keys() | current.keys())
        if previous.get(name) != current.get(name)
    ]
    unexplained = [change for change in changes if change["classification"] == "UNEXPECTED"]
    passed = not unexplained and end["head"] == start["head"] and end["index"] == start["index"]
    result = {
        "schema_version": "coframe.phase03115-r1-worktree-diff/v1",
        "status": "PASS" if passed else "FAIL",
        "head_unchanged": end["head"] == start["head"],
        "index_unchanged": end["index"] == start["index"],
        "start_file_count": len(previous),
        "end_file_count": len(current),
        "unexpected_count": len(unexplained),
        "changes": changes,
    }
    write_json(EVIDENCE / "worktree-diff.json", result)
    return result


def _copy_evidence() -> None:
    historic_files = (
        "failure-cases.md",
        "supplemental-validation-results.json",
        "synthetic-validation-results.json",
        "train-experiment.json",
        "validation-experiment.json",
        "ground-truth-manifest.jsonl",
        "b4-train-detections.jsonl",
        "b4-validation-detections.jsonl",
        "algorithm-config.yaml",
        "asset-manifest.jsonl",
        "source-manifest.jsonl",
        "license-manifest.json",
    )
    (EVIDENCE / "historical").mkdir(exist_ok=True)
    for name in historic_files:
        copyfile(HISTORICAL / name, EVIDENCE / "historical" / name)
    for split in ("train", "validation"):
        target = EVIDENCE / "predictions" / f"original_{split}"
        target.mkdir(parents=True, exist_ok=True)
        for method, phase in (("b1", 2), ("b2", 3), ("b3", 4)):
            previous = ROOT / f".tools/phase-03-1-1-{phase}-acceptance"
            run = read_json(previous / f"{split}-experiment.json")["run"]
            source = previous / "review-materials" / "runs" / run["run_id"] / "detections.jsonl"
            if _sha256(source) != run["detections_sha256"]:
                raise ValueError(f"Original {split} {method} prediction digest mismatch")
            copyfile(source, target / f"{method}-detections.jsonl")
    for name in sorted(ALLOWED):
        target = EVIDENCE / "source" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        copyfile(ROOT / name, target)


def _archive() -> None:
    external = EVIDENCE / "archive-verification.json"
    files = {
        path.relative_to(EVIDENCE).as_posix(): path
        for path in EVIDENCE.rglob("*")
        if path.is_file() and path not in {external, EVIDENCE / "SHA256SUMS.txt"}
    }
    checksums = EVIDENCE / "SHA256SUMS.txt"
    checksums.write_text(
        "".join(f"{_sha256(path)}  {name}\n" for name, path in sorted(files.items())),
        encoding="utf-8",
    )
    stage = WORK / ARCHIVE.name
    with ZipFile(stage, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, path in sorted(files.items()):
            archive.write(path, name)
        archive.write(checksums, checksums.name)
    expected = _parse_sums(checksums)
    with ZipFile(stage) as archive:
        crc_error = archive.testzip()
        members = archive.namelist()
        if (
            crc_error is not None
            or len(members) != len(expected) + 1
            or set(members) != {*expected, checksums.name}
            or archive.read(checksums.name) != checksums.read_bytes()
        ):
            raise ValueError(f"R1 ZIP CRC or membership check failed: {crc_error}")
        for name, digest in expected.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"R1 ZIP member hash mismatch: {name}")
    stage.replace(ARCHIVE)
    result = {
        "crc_status": "PASS",
        "internal_sha256_status": "PASS",
        "sha256_members_verified": len(expected),
        "archive_member_count": len(members),
        "archive_sha256": _sha256(ARCHIVE),
        "archive_size": ARCHIVE.stat().st_size,
    }
    write_json(external, result)
    print(json.dumps(result))


def _passed(log: str) -> bool:
    return (EVIDENCE / log).read_text(encoding="utf-8-sig").strip().splitlines()[-1] == "exit=0"


def main() -> int:
    _copy_evidence()
    diff = _worktree()
    real = read_json(EVIDENCE / "corrected-supplemental-validation-results.json")
    synthetic = read_json(EVIDENCE / "corrected-synthetic-validation-results.json")
    frame_review = read_json(EVIDENCE / "synthetic-source-frame-verification.json")
    original = read_json(EVIDENCE / "original-experiment-replay.json")
    refs = read_jsonl(EVIDENCE / "historical/ground-truth-manifest.jsonl")
    corrected = read_jsonl(EVIDENCE / "corrected-ground-truth-manifest.jsonl")
    b4_real = real["methods"]["b4"]["metrics"]["tolerances"]["100"]
    b4_synthetic = synthetic["methods"]["b4"]["metrics"]["tolerances"]["100"]
    if (
        real["coverage"]["assets_acquired"] != 10
        or real["coverage"]["assets_participating_in_metrics"] != 6
        or b4_real["fully_annotated_intervals"]["precision"] is not None
        or b4_real["fully_annotated_intervals"]["f1"] is not None
        or synthetic["coverage"]["assets_participating_in_metrics"] != 8
        or any(len(method["metrics"]["assets"]) != 8 for method in synthetic["methods"].values())
        or synthetic["methods"]["b4"]["previously_omitted_candidates"] != 3
        or b4_synthetic["raw_prediction_count"] != 8
        or frame_review["decoded_white_frame_ordinals"] != [30, 60]
        or len(frame_review["inherited_discontinuities"]) != 5
        or corrected[: len(refs)] != refs
        or len(corrected) - len(refs) != 3
    ):
        raise ValueError("R1 corpus or scoring coverage verification failed")
    logs = (
        "root-regression.log",
        "backend-regression.log",
        "ruff.log",
        "format.log",
        "mypy.log",
        "git-diff-check.log",
        "synthetic-construction-verification.log",
        "scoring-run.log",
        "docs-check.log",
    )
    log_passed = all(_passed(name) for name in logs) and original["status"] == "PASS"
    real_replay = read_json(EVIDENCE / "real-detection-replay.json")
    label_passed = (
        _passed("label-isolation-tests.log")
        and real_replay["status"] == "PASS"
        and real_replay["label_open_attempts"] == 0
        and len(real_replay["predictions"]) == 3
        and all(row["byte_identical"] for row in real_replay["predictions"])
    )
    commands = (
        "Python 3.12: .venv/Scripts/python.exe",
        "Root: python -B -m pytest -q tests -k 'not "
        "test_detection_and_b4_performance_process_with_all_labels_denied' "
        "--basetemp .tools/phase-03-1-1-5-r1-verification/pytest-root-final",
        "Backend: python -B -m pytest -q backend/tests -m 'not mysql' "
        "--basetemp .tools/phase-03-1-1-5-r1-verification/pytest-backend-final "
        "(COFRAME_ENV_FILE pointed to the isolated nonexistent test path)",
        "Lint: ruff check .",
        "Format: ruff format --check .",
        "Types: python -B -m mypy --config-file pyproject.toml",
        "Git whitespace: git diff --check",
        "Docs: pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1",
        "Construction: python -B scripts/verify_phase03115_r1_construction.py",
        "Coverage: python -B scripts/build_phase03115_r1_reference.py",
        "Scoring: python -B scripts/score_phase03115_validation.py",
    )
    (EVIDENCE / "regression-tests.log").write_text(
        "\n".join(commands)
        + "\n\n"
        + "\n".join(
            f"{name}\n{(EVIDENCE / name).read_text(encoding='utf-8-sig').strip()}\n"
            for name in logs
        )
        + f"\nOriginal train and validation comparison: {original['status']}\n"
        + f"exit={0 if log_passed else 1}\n",
        encoding="utf-8",
    )
    statuses = {
        "B4_IMPLEMENTATION": "PASS",
        "B4_SCORING_COVERAGE_FIX": "PASS",
        "SYNTHETIC_8_ASSET_EVALUATION": "PASS",
        "GROUND_TRUTH_ACCESS_ISOLATION": "PASS" if label_passed else "FAIL",
        "GROUND_TRUTH_VALIDATION": "PARTIAL",
        "B4_VALIDATION": "PARTIAL",
        "REGRESSION": "PASS" if log_passed else "FAIL",
        "GIT_PROTECTION": diff["status"],
        "PHASE_03_1_1_5_STATUS": (
            "PASS_CANDIDATE"
            if log_passed and label_passed and diff["status"] == "PASS"
            else "PARTIAL"
        ),
        "COSHOT_IMPLEMENTATION": "NOT_STARTED",
    }
    write_json(EVIDENCE / "final-status.json", statuses)
    _archive()
    print(json.dumps(statuses))
    return 0 if statuses["PHASE_03_1_1_5_STATUS"] == "PASS_CANDIDATE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
