"""Audit explicit protected artifacts and the Git start/end state."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / ".tools/phase-03-1-2-2/end-worktree.json"
AFTER = ROOT / ".tools/phase-03-1-2-3/end-snapshot.json"
OUTPUT = ROOT / ".tools/phase-03-1-2-3/git-audit-final.json"

PROTECTED = (
    "algorithms/src/coshot/__init__.py",
    "algorithms/src/coshot/detector.py",
    "algorithms/src/coshot/features.py",
    "algorithms/src/shot_baselines/b1_grayscale_diff.py",
    "algorithms/src/shot_baselines/b2_hsv_histogram.py",
    "algorithms/src/shot_baselines/b3_pyscenedetect.py",
    "algorithms/src/shot_baselines/b4_evidence_fusion.py",
    "evaluation/configs/b1_grayscale_diff.yaml",
    "evaluation/configs/b2_hsv_histogram.yaml",
    "evaluation/configs/b3_pyscenedetect.yaml",
    "evaluation/configs/b4_evidence_fusion.yaml",
    "evaluation/configs/coshot/frozen.json",
    "evaluation/configs/coshot/competition-grid.json",
    ".tools/phase-03-1-2-1/public-final/provenance.json",
    ".tools/phase-03-1-2-1/public-final/train.json",
    ".tools/phase-03-1-2-1/public-final/validation.json",
    ".tools/phase-03-1-2-2/final-status.json",
    ".tools/phase-03-1-2-2/execution-summary.json",
    ".tools/phase-03-1-2-2/v020-frozen.json",
    ".tools/phase-03-1-2-2/public-review-queue.jsonl",
    ".tools/phase-03-1-2-2/phase-03-1-2-2-acceptance.zip",
    "datasets/shot_detection/supplemental_validation/dataset_manifest.json",
    "datasets/shot_detection/supplemental_validation/ground_truth_manifest.jsonl",
    "datasets/shot_detection/supplemental_validation/source_manifest.jsonl",
    "docs/acceptance/phase-03-1-2-2-report.md",
)

AUTHORIZED_WORKSPACE_CHANGES = (
    "algorithms/src/coshot_explain/__init__.py",
    "algorithms/src/coshot_explain/flash.py",
    "algorithms/src/coshot_explain/fusion.py",
    "algorithms/src/coshot_explain/transition.py",
    "pyproject.toml",
    "tests/test_coshot_explain_fusion.py",
    "tests/test_coshot_explain_transition.py",
)

ARCHIVE_MEMBERS = {
    ".tools/phase-03-1-2-2/execution-summary.json": "evidence/execution-summary.json",
    ".tools/phase-03-1-2-2/final-status.json": "evidence/final-status.json",
    ".tools/phase-03-1-2-2/public-review-queue.jsonl": "evidence/public-review-queue.jsonl",
    ".tools/phase-03-1-2-2/v020-frozen.json": "evidence/v020-frozen.json",
}


def _digest(path: Path) -> list[int | str] | dict[str, str | int] | None:
    if not path.is_file():
        return None
    try:
        with path.open("rb") as stream:
            return [
                path.stat().st_size,
                hashlib.file_digest(stream, "sha256").hexdigest(),
            ]
    except PermissionError:
        return {"status": "ACCESS_DENIED"}


def _archive_digest(path: Path, member: str) -> list[int | str] | None:
    archive = ROOT / ".tools/phase-03-1-2-2/phase-03-1-2-2-acceptance.zip"
    if not archive.is_file():
        return None
    with ZipFile(archive) as bundle:
        try:
            data = bundle.read(member)
        except KeyError:
            return None
    return [len(data), hashlib.sha256(data).hexdigest()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    before: dict[str, Any] = read_json(BEFORE)
    after: dict[str, Any] = read_json(AFTER)
    before_workspace = before["workspace"]
    after_workspace = after["workspace"]
    changed = sorted(
        name
        for name, value in before_workspace.items()
        if name in after_workspace and after_workspace[name] != value
    )
    added = sorted(set(after_workspace) - set(before_workspace))
    missing = sorted(set(before_workspace) - set(after_workspace))
    protected = {}
    for name in PROTECTED:
        prior = before["ignored_protected"].get(name, before_workspace.get(name))
        current = _digest(ROOT / name)
        baseline_source = "PREVIOUS_END_SNAPSHOT"
        if prior is None and name in ARCHIVE_MEMBERS:
            prior = _archive_digest(ROOT / name, ARCHIVE_MEMBERS[name])
            baseline_source = "VERIFIED_PHASE_03_1_2_2_ARCHIVE_MEMBER"
        if prior is None and name.endswith("phase-03-1-2-2-acceptance.zip"):
            verification = read_json(ROOT / ".tools/phase-03-1-2-2/archive-verification.json")
            prior = [
                int(verification["bytes"]),
                str(verification["sha256"]),
            ]
            baseline_source = "VERIFIED_PHASE_03_1_2_2_ARCHIVE_RECORD"
        protected[name] = {
            "before": prior,
            "after": current,
            "unchanged": prior is not None and current == prior,
            "baseline_source": baseline_source,
        }
    unauthorized = sorted(set(changed) - set(AUTHORIZED_WORKSPACE_CHANGES))
    failed_protected = sorted(name for name, row in protected.items() if not bool(row["unchanged"]))
    result = {
        "schema_version": "coframe.phase03123-git-audit/v1",
        "status": (
            "PASS"
            if before["head"] == after["head"]
            and before["index"] == after["index"]
            and not unauthorized
            and not failed_protected
            and not missing
            else "FAIL"
        ),
        "baseline": ".tools/phase-03-1-2-2/end-worktree.json",
        "head_before": before["head"],
        "head_after": after["head"],
        "staged_before": before["index"],
        "staged_after": after["index"],
        "existing_workspace_entries": len(before_workspace),
        "existing_workspace_changed": changed,
        "authorized_existing_changes": list(AUTHORIZED_WORKSPACE_CHANGES),
        "unauthorized_existing_changes": unauthorized,
        "added_workspace_entries": added,
        "missing_workspace_entries": missing,
        "protected": protected,
        "protected_failures": failed_protected,
        "excluded": before["excluded"],
        "access_denied_policy": "Recorded as ACCESS_DENIED; never represented as unchanged.",
    }
    write_json(OUTPUT, result)
    print(result["status"], len(changed), len(added), len(failed_protected))


if __name__ == "__main__":
    main()
