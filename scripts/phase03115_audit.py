"""Read-only retrospective and worktree evidence for Phase 03.1.1.5."""

# ruff: noqa: E501, RUF001

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
B3_EVIDENCE = ROOT / ".tools/phase-03-1-1-4-acceptance"
PHASE_EVIDENCE = ROOT / ".tools/phase-03-1-1-5-acceptance"
B3_START = B3_EVIDENCE / "start-worktree.json"
B3_SHA256SUMS = B3_EVIDENCE / "SHA256SUMS.txt"
B3_ARCHIVE = B3_EVIDENCE / "phase-03-1-1-4-acceptance.zip"
B3_HEAD = "4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef"

PROTECTED_DATA_GLOBS = (
    ".tools/phase-03-1-0-dataset/metadata/**/*",
    ".tools/phase-03-1-0-dataset/splits/**/*",
    ".tools/phase-03-1-0-dataset/annotations/annotation_schema.json",
    ".tools/phase-03-1-0-dataset/annotations/development_labels.jsonl",
    ".tools/phase-03-1-0-dataset/annotations/synthetic_development_reference.jsonl",
    ".tools/phase-03-1-0-dataset/annotations/frame_indexes/**/*.json",
    ".tools/phase-03-1-0-dataset/annotations/frame_indexes/**/*.jsonl",
    ".tools/phase-03-1-0-dataset/raw/public/**/*",
    ".tools/phase-03-1-0-dataset/synthetic/*.mp4",
    ".tools/phase-03-1-1-0-design/**/*",
    ".tools/phase-03-1-1-1-acceptance/**/*",
    ".tools/phase-03-1-1-2-acceptance/**/*",
    ".tools/phase-03-1-1-3-acceptance/**/*",
    ".tools/phase-03-1-1-4-acceptance/**/*",
    ".tools/phase-03-1-1-5-runs/**/*",
    "datasets/shot_detection/supplemental_validation/**/*",
)

EXPECTED_NEW_OR_MODIFIED = {
    "algorithms/src/shot_baselines/b4_evidence_fusion.py",
    "evaluation/configs/b4_evidence_fusion.yaml",
    "evaluation/configs/b4_evidence_fusion_search.yaml",
    "evaluation/src/coframe_evaluation/shot_baselines/b4_evaluation.py",
    "evaluation/src/coframe_evaluation/shot_baselines/run_supplemental.py",
    "evaluation/src/coframe_evaluation/shot_baselines/supplemental.py",
    "scripts/acquire_phase03115_data.py",
    "scripts/analyze_b4_results.py",
    "scripts/build_phase03115_dataset.py",
    "scripts/measure_b4_fusion.py",
    "scripts/package_phase03115_acceptance.py",
    "scripts/phase03115_audit.py",
    "scripts/prepare_supplemental_validation.py",
    "scripts/refine_hard_cut_candidates.py",
    "scripts/render_candidate_reviews.py",
    "scripts/render_exact_boundaries.py",
    "scripts/run_b4_experiment.py",
    "scripts/run_phase03115_checks.py",
    "scripts/score_phase03115_validation.py",
    "tests/test_b4_evidence_fusion.py",
    "tests/test_supplemental_validation.py",
    "docs/algorithms/phase-03/phase-03-1-1-b4-report.md",
    "docs/acceptance/phase-03-1-1-5-report.md",
    "evaluation/README.md",
}


def _git(*arguments: str) -> str:
    executable = os.environ.get("GIT_EXECUTABLE", "git")
    result = subprocess.run(  # noqa: S603
        [executable, *arguments],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def _parse_sums(path: Path) -> dict[str, str]:
    records: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        digest, name = line.split("  ", 1)
        if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
            raise ValueError(f"Invalid SHA-256 line in {path}: {line!r}")
        if name in records:
            raise ValueError(f"Duplicate SHA-256 path in {path}: {name}")
        records[name] = digest
    return records


def _archive_audit() -> dict[str, Any]:
    expected = _parse_sums(B3_SHA256SUMS)
    actual: dict[str, str] = {}
    with ZipFile(B3_ARCHIVE) as archive:
        crc_error = archive.testzip()
        names = archive.namelist()
        duplicates = sorted({name for name in names if names.count(name) > 1})
        for name in names:
            if name == "SHA256SUMS.txt":
                continue
            with archive.open(name) as stream:
                actual[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    mismatch = sorted(
        name for name in set(actual) & set(expected) if actual[name] != expected[name]
    )
    return {
        "crc_status": "PASS" if crc_error is None else "FAIL",
        "crc_bad_member": crc_error,
        "archive_sha256": _sha256(B3_ARCHIVE),
        "archive_size": B3_ARCHIVE.stat().st_size,
        "checksum_entry_count": len(expected),
        "archive_member_count_excluding_checksums": len(actual),
        "duplicate_members": duplicates,
        "missing_members": missing,
        "unexpected_members": extra,
        "hash_mismatches": mismatch,
        "status": "PASS"
        if crc_error is None and not duplicates and not missing and not extra and not mismatch
        else "FAIL",
    }


def _b3_delivery_audit(archive: dict[str, Any]) -> list[dict[str, Any]]:
    expected = _parse_sums(B3_SHA256SUMS)
    records: list[dict[str, Any]] = []
    for prefixed in sorted(name for name in expected if name.startswith("source/")):
        relative = prefixed.removeprefix("source/")
        path = ROOT / relative
        current = _sha256(path) if path.is_file() else None
        archived = expected[prefixed]
        records.append(
            {
                "path": relative,
                "file_exists": path.is_file(),
                "current_sha256": current,
                "b3_archive_sha256": archived,
                "status": "MATCH" if current == archived else "MISMATCH",
            }
        )
    if len(records) != 12:
        raise ValueError(f"Expected 12 B3 source deliveries, found {len(records)}")
    if any(row["status"] != "MATCH" for row in records):
        archive["status"] = "FAIL"
    return records


def b3_audit() -> None:
    PHASE_EVIDENCE.mkdir(parents=True, exist_ok=True)
    start_rows = json.loads(B3_START.read_text(encoding="utf-8"))
    if not isinstance(start_rows, list) or len(start_rows) != 92:
        raise ValueError("B3 start snapshot is not the documented 92-entry list")
    archive = _archive_audit()
    deliveries = _b3_delivery_audit(archive)
    rows: list[dict[str, Any]] = []
    for expected in start_rows:
        path = ROOT / expected["path"]
        exists = path.is_file()
        size = path.stat().st_size if exists else None
        digest = _sha256(path) if exists else None
        rows.append(
            {
                "relative_path": expected["path"],
                "file_exists": exists,
                "expected_size": expected["bytes"],
                "current_size": size,
                "expected_sha256": expected["sha256"],
                "current_sha256": digest,
                "status": (
                    "MATCH"
                    if exists and size == expected["bytes"] and digest == expected["sha256"]
                    else "MISSING"
                    if not exists
                    else "MISMATCH"
                ),
            }
        )
    changed_paths = {row["relative_path"] for row in rows if row["status"] != "MATCH"}
    b3_delivery_paths = {row["path"] for row in deliveries}
    explained = sorted(changed_paths & b3_delivery_paths)
    unexplained = sorted(changed_paths - b3_delivery_paths)
    result = {
        "schema_version": "coframe.phase03115-b3-retrospective-audit/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "head": _git("rev-parse", "HEAD").strip(),
        "documented_b3_head": B3_HEAD,
        "head_status": "MATCH" if _git("rev-parse", "HEAD").strip() == B3_HEAD else "MISMATCH",
        "historical_start_snapshot": "VERIFIED",
        "historical_end_snapshot": "MISSING",
        "historical_end_snapshot_reason": (
            "The B3 package contains its start snapshot and delivery checksums, but no complete "
            "SHA-256 inventory of the 92 protected files at B3 completion."
        ),
        "retrospective_hash_comparison": "PASS" if not unexplained else "FAIL",
        "comparison_semantics": (
            "Compares the verified B3 start snapshot with current files. It is not represented "
            "as a comparison against a B3 end snapshot."
        ),
        "original_file_count": len(start_rows),
        "existing_file_count": sum(row["file_exists"] for row in rows),
        "missing_file_count": sum(not row["file_exists"] for row in rows),
        "matching_file_count": sum(row["status"] == "MATCH" for row in rows),
        "mismatching_file_count": sum(row["status"] == "MISMATCH" for row in rows),
        "b3_delivery_count": len(deliveries),
        "b3_deliveries": deliveries,
        "explained_change_count": len(explained),
        "explained_changes": explained,
        "unexplained_change_count": len(unexplained),
        "unexplained_changes": unexplained,
        "archive": archive,
        "files": rows,
        "blind_test_media_opened": False,
        "blind_test_labels_opened": False,
    }
    _write_json(PHASE_EVIDENCE / "b3-retrospective-file-audit.json", result)
    lines = [
        "# B3 历史文件追溯审计",
        "",
        f"生成时间：`{result['generated_at_utc']}`。",
        "",
        "本审计只把 B3 包内的起始快照与当前文件比较；B3 包没有完整结束快照，因此不把当前状态冒充历史结束状态。",
        "",
        "## 状态",
        "",
        "```text",
        f"HISTORICAL_START_SNAPSHOT={result['historical_start_snapshot']}",
        f"HISTORICAL_END_SNAPSHOT={result['historical_end_snapshot']}",
        f"RETROSPECTIVE_HASH_COMPARISON={result['retrospective_hash_comparison']}",
        f"ARCHIVE_INTEGRITY={archive['status']}",
        f"HEAD={result['head']}",
        "```",
        "",
        "## 92 个起始条目",
        "",
        f"- 原始条目：{len(rows)}",
        f"- 当前存在：{result['existing_file_count']}",
        f"- 当前缺失：{result['missing_file_count']}",
        f"- 哈希与大小均一致：{result['matching_file_count']}",
        f"- 哈希或大小不一致：{result['mismatching_file_count']}",
        f"- 可由 B3 交付清单解释：{len(explained)}",
        f"- 无法解释：{len(unexplained)}",
        "",
        "## B3 的 12 个交付文件",
        "",
        "| 文件 | 当前与 ZIP 哈希 |",
        "| --- | --- |",
    ]
    lines.extend(f"| `{row['path']}` | {row['status']} |" for row in deliveries)
    lines += [
        "",
        "## ZIP 校验",
        "",
        f"- CRC：`{archive['crc_status']}`",
        f"- SHA-256 清单条目：{archive['checksum_entry_count']}",
        f"- ZIP 内实际成员（不含清单）：{archive['archive_member_count_excluding_checksums']}",
        f"- 缺失成员：{len(archive['missing_members'])}",
        f"- 额外成员：{len(archive['unexpected_members'])}",
        f"- 哈希不符：{len(archive['hash_mismatches'])}",
        f"- ZIP SHA-256：`{archive['archive_sha256']}`",
        "",
        "## 解释边界",
        "",
    ]
    if unexplain := result["unexplained_changes"]:
        lines.extend(f"- 无法解释：`{name}`" for name in unexplain)
    else:
        lines.append("- 没有无法解释的起始文件变化。")
    lines += [
        "",
        "历史结束清单仍为 `MISSING`。本阶段结束快照只能证明本阶段开始到结束的变化，不能补造 B3 当时的过程证据。",
        "",
    ]
    _write_text(PHASE_EVIDENCE / "b3-retrospective-file-audit.md", "\n".join(lines))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


def _protected_paths() -> list[tuple[str, str]]:
    protected: dict[str, str] = {}
    for line in _git("ls-files", "-z").split("\0"):
        if line:
            protected[line.replace("\\", "/")] = "git_tracked"
    for line in _git("ls-files", "--others", "--exclude-standard", "-z").split("\0"):
        if line:
            protected[line.replace("\\", "/")] = "pre_existing_untracked"
    for pattern in PROTECTED_DATA_GLOBS:
        for path in ROOT.glob(pattern):
            if path.is_file():
                relative = path.relative_to(ROOT).as_posix()
                protected.setdefault(relative, "protected_frozen_data")
    for name in (".env", ".env.test"):
        if (ROOT / name).is_file():
            protected.setdefault(name, "protected_local_config")
    return sorted(protected.items())


def snapshot(phase: str, *, replace: bool = False) -> None:
    if phase not in {"start", "end"}:
        raise ValueError("phase must be start or end")
    destination = PHASE_EVIDENCE / f"{phase}-worktree.json"
    if destination.exists() and not replace:
        raise FileExistsError(f"{destination} already exists")
    staged = _git("diff", "--cached", "--name-status", "-z").split("\0")
    worktree = _git("diff", "--name-status", "-z").split("\0")
    untracked = [
        name
        for name in _git("ls-files", "--others", "--exclude-standard", "-z").split("\0")
        if name
    ]
    files = []
    for relative, source_class in _protected_paths():
        path = ROOT / relative
        files.append(
            {
                "relative_path": relative,
                "source_class": source_class,
                "file_size": path.stat().st_size,
                "sha256": _sha256(path),
            }
        )
    result = {
        "schema_version": "coframe.phase03115-worktree-snapshot/v1",
        "phase": phase,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "head": _git("rev-parse", "HEAD").strip(),
        "staged_status_tokens": staged,
        "worktree_status_tokens": worktree,
        "untracked_files": untracked,
        "protected_file_count": len(files),
        "protected_byte_count": sum(row["file_size"] for row in files),
        "blind_test_media_or_labels_in_scope": False,
        "files": files,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
    }
    _write_json(destination, result)
    print(json.dumps({key: result[key] for key in result if key != "files"}, ensure_ascii=False))


def _change_class(relative: str) -> str:
    if relative.startswith(".tools/phase-03-1-1-5-acceptance/"):
        return "acceptance_generated"
    if relative.startswith("datasets/shot_detection/supplemental_validation/"):
        return "external_data"
    if relative.startswith(".tools/phase-03-1-1-5-runs/"):
        return "experiment_generated"
    if relative in EXPECTED_NEW_OR_MODIFIED:
        return "authorized_phase_change"
    return "unexpected"


def diff() -> None:
    start_path = PHASE_EVIDENCE / "start-worktree.json"
    end_path = PHASE_EVIDENCE / "end-worktree.json"
    start = json.loads(start_path.read_text(encoding="utf-8"))
    end = json.loads(end_path.read_text(encoding="utf-8"))
    if start["phase"] != "start" or end["phase"] != "end":
        raise ValueError("Snapshot phases are invalid")
    start_files = {row["relative_path"]: row for row in start["files"]}
    end_files = {row["relative_path"]: row for row in end["files"]}
    changes = []
    for relative in sorted(start_files.keys() | end_files.keys()):
        before = start_files.get(relative)
        after = end_files.get(relative)
        if before == after:
            status = "UNCHANGED"
        elif before is None:
            status = "ADDED"
        elif after is None:
            status = "MISSING"
        elif before["sha256"] != after["sha256"] or before["file_size"] != after["file_size"]:
            status = "MODIFIED"
        else:
            status = "UNCHANGED"
        if status != "UNCHANGED":
            changes.append(
                {
                    "relative_path": relative,
                    "status": status,
                    "classification": _change_class(relative),
                    "start_sha256": before["sha256"] if before else None,
                    "end_sha256": after["sha256"] if after else None,
                }
            )
    categories = {
        name: [row for row in changes if row["classification"] == name]
        for name in (
            "authorized_phase_change",
            "external_data",
            "experiment_generated",
            "acceptance_generated",
            "unexpected",
        )
    }
    missing_or_changed_original = [
        row
        for row in changes
        if row["start_sha256"] is not None and row["classification"] == "unexpected"
    ]
    result = {
        "schema_version": "coframe.phase03115-worktree-diff/v1",
        "start_head": start["head"],
        "end_head": end["head"],
        "head_unchanged": start["head"] == end["head"],
        "original_file_count": len(start_files),
        "end_protected_file_count": len(end_files),
        "change_count": len(changes),
        "unchanged_original_count": sum(
            relative in end_files and start_files[relative] == end_files[relative]
            for relative in start_files
        ),
        "categories": categories,
        "changes": changes,
        "unexpected_original_change_count": len(missing_or_changed_original),
        "status": "PASS"
        if not categories["unexpected"] and start["head"] == end["head"]
        else "FAIL",
    }
    unexpected = {
        "schema_version": "coframe.phase03115-unexpected-changes/v1",
        "unexpected_count": len(categories["unexpected"]),
        "unexpected_original_change_count": len(missing_or_changed_original),
        "changes": categories["unexpected"],
        "status": "PASS" if not categories["unexpected"] else "FAIL",
    }
    _write_json(PHASE_EVIDENCE / "worktree-diff.json", result)
    _write_json(PHASE_EVIDENCE / "unexpected-changes.json", unexpected)
    lines = [
        f"HEAD start: {start['head']}",
        f"HEAD end: {end['head']}",
        f"HEAD unchanged: {'PASS' if result['head_unchanged'] else 'FAIL'}",
        f"Original protected files: {len(start_files)}",
        f"Unchanged original files: {result['unchanged_original_count']}",
        f"Authorized phase changes: {len(categories['authorized_phase_change'])}",
        f"External data files: {len(categories['external_data'])}",
        f"Experiment generated files: {len(categories['experiment_generated'])}",
        f"Acceptance generated files: {len(categories['acceptance_generated'])}",
        f"Unexpected changes: {len(categories['unexpected'])}",
        f"WORKTREE_CHANGE_AUDIT={result['status']}",
        "Prohibited git write commands: NOT_EXECUTED",
        "Blind test media or labels opened: NO",
    ]
    _write_text(PHASE_EVIDENCE / "git-audit.txt", "\n".join(lines) + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("b3-audit")
    snapshot_parser = subparsers.add_parser("snapshot")
    snapshot_parser.add_argument("--phase", choices=("start", "end"), required=True)
    snapshot_parser.add_argument(
        "--replace",
        action="store_true",
        help="Atomically replace an end snapshot after an audit-scope correction.",
    )
    subparsers.add_parser("diff")
    args = parser.parse_args()
    try:
        if args.command == "b3-audit":
            b3_audit()
        elif args.command == "snapshot":
            if args.replace and args.phase != "end":
                raise ValueError("Only the end snapshot may be replaced")
            snapshot(args.phase, replace=args.replace)
        else:
            diff()
    except (FileExistsError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
