"""Run required Phase 03.1.0 checks and preserve each run separately."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from coframe_evaluation.shot_dataset.validation import SENSITIVE_PATTERN

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv/Scripts/python.exe"
RUFF = ROOT / ".venv/Scripts/ruff.exe"
MYPY = ROOT / ".venv/Scripts/mypy.exe"
REPORT_ROOT = ROOT / ".tools/phase-03-1-0-r4-r7"
PHASE_PATHS = (
    "AGENTS.md",
    "README.md",
    "docs/11-development-roadmap.md",
    "docs/14-requirements-traceability.md",
    "docs/acceptance/phase-03-1-0*.md",
    "docs/algorithms/phase-03/implementation-roadmap.md",
    "docs/algorithms/phase-03/overview.md",
    "docs/algorithms/phase-03/shot-*.md",
    "evaluation/README.md",
    "evaluation/configs/evaluation_config.yaml",
    "evaluation/configs/initial_acquisition_selection.json",
    "evaluation/configs/shot_public_media_candidates.json",
    "evaluation/templates/shot_annotation.example.json",
    "evaluation/templates/shot_arbitration.example.json",
    "evaluation/src/coframe_evaluation/shot_dataset/*.py",
    "pyproject.toml",
    "uv.lock",
    "scripts/check_phase0310.ps1",
    "scripts/run_phase0310_checks.py",
    "scripts/shot_dataset.ps1",
    "tests/test_frame_index.py",
    "tests/test_shot_dataset.py",
    "tests/test_viewer_race.py",
    "tests/test_phase0310_checks.py",
    "tests/viewer_race.test.mjs",
    "tests/viewer_chromium_e2e.py",
)
PHASE_PYTHON = [
    "tests/test_shot_dataset.py",
    "tests/test_frame_index.py",
    "tests/test_phase0310_checks.py",
    "tests/test_viewer_race.py",
]
VALIDATION_NAMES = {
    "data_manifest_schema",
    "license_fields",
    "sha256_integrity",
    "duplicate_files",
    "ffprobe_metadata",
    "full_decode",
    "pts_and_time_base",
    "frame_index_integrity",
    "annotation_schema",
    "annotation_frame_identity",
    "split_membership",
    "source_group_leakage",
    "synthetic_known_boundaries",
    "dataset_statistics",
    "git_sensitive_information",
    "documentation_links",
}
PYTEST_SUMMARY = re.compile(r"^=*\s*([0-9].*?)\s+in\s+\d+(?:\.\d+)?s.*$")
PYTEST_COUNTS = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected)\b")


def _text(data: bytes | None) -> str:
    return data.decode("utf-8", errors="replace") if data else ""


def _run(
    name: str, command: list[str], *, env: dict[str, str], timeout: int = 1800
) -> dict[str, Any]:
    started = time.perf_counter()
    exit_code = None
    stdout = stderr = ""
    try:
        completed = subprocess.run(  # noqa: S603
            command, cwd=ROOT, env=env, capture_output=True, timeout=timeout, check=False
        )
        exit_code = completed.returncode
        stdout, stderr = _text(completed.stdout), _text(completed.stderr)
        status = "PASS" if exit_code == 0 else "FAIL"
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = _text(exc.stdout), _text(exc.stderr)
        stderr += f"\nTimed out after {timeout} seconds.\n"
        status = "FAIL"
    except OSError as exc:
        stderr = f"{exc}\n"
        status = "NOT_RUN"
    return {
        "name": name,
        "command": command,
        "exit_code": exit_code,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "stdout": stdout,
        "stderr": stderr,
        "status": status,
    }


def _pytest_result(result: dict[str, Any]) -> None:
    summary = ""
    for line in reversed(result["stdout"].splitlines()):
        match = PYTEST_SUMMARY.fullmatch(line.strip())
        if match is not None:
            summary = match.group(1)
            break
    counts = dict.fromkeys(
        ("passed", "failed", "skipped", "errors", "xfailed", "xpassed", "deselected"), 0
    )
    for count, label in PYTEST_COUNTS.findall(summary):
        counts["errors" if label == "error" else label] = int(count)
    result["pytest"] = counts
    if result["status"] == "NOT_RUN":
        return
    if result["exit_code"] == 5:
        result["status"] = "NOT_RUN"
    elif result["exit_code"] != 0 or counts["failed"] or counts["errors"] or counts["xpassed"]:
        result["status"] = "FAIL"
    elif counts["skipped"] or counts["xfailed"]:
        result["status"] = "PARTIAL"
    elif not counts["passed"]:
        result["status"] = "NOT_RUN"


def _combined_status(statuses: list[str]) -> str:
    if "FAIL" in statuses:
        return "FAIL"
    return "PASS" if statuses and all(status == "PASS" for status in statuses) else "PARTIAL"


def _json_object(result: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(result["stdout"])
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _paths(result: dict[str, Any]) -> set[str]:
    return set(filter(None, result["stdout"].split("\0")))


def _phase_path(path: str) -> bool:
    return any(
        fnmatchcase(path, pattern) and path.count("/") == pattern.count("/")
        for pattern in PHASE_PATHS
    )


def _git_gate(results: dict[str, dict[str, Any]], env: dict[str, str]) -> dict[str, Any]:
    name_checks = ("git-staged", "git-staged-deleted", "git-worktree-files", "git-untracked")
    if any(results[name]["status"] != "PASS" for name in name_checks):
        return {"status": "NOT_RUN", "reason": "Git path inventory unavailable"}
    staged = _paths(results["git-staged"])
    worktree = _paths(results["git-worktree-files"]) | _paths(results["git-untracked"])
    outside = sorted(path for path in staged | worktree if not _phase_path(path))
    findings = []
    scanned = 0
    git = shutil.which("git")
    # Scope failures are reported before reading paths outside the phase, which may contain media.
    for location, paths in (("worktree", worktree), ("index", staged)):
        for filename in sorted(paths - set(outside)):
            path = ROOT / filename
            try:
                if location == "worktree":
                    if path.is_symlink():
                        findings.append(
                            {"file": filename, "location": location, "reason": "symlink"}
                        )
                        continue
                    if not path.is_file():
                        continue
                    data = path.read_text(encoding="utf-8")
                else:
                    # Staged deletions have no blob. Keep blob contents out of logs.
                    if git is None:
                        raise ValueError("Git executable unavailable")
                    blob = subprocess.run(  # noqa: S603
                        [git, "show", f":{filename}"],
                        cwd=ROOT,
                        env=env,
                        capture_output=True,
                        check=False,
                        timeout=20,
                    )
                    if blob.returncode != 0:
                        if filename not in _paths(results["git-staged-deleted"]):
                            raise ValueError("Index blob unreadable")
                        continue
                    data = blob.stdout.decode("utf-8")
            except (OSError, ValueError, subprocess.TimeoutExpired):
                findings.append({"file": filename, "location": location, "reason": "unreadable"})
                continue
            scanned += 1
            if SENSITIVE_PATTERN.search(data):
                findings.append(
                    {"file": filename, "location": location, "reason": "sensitive pattern"}
                )
    return {
        "status": "FAIL" if staged or outside or findings else "PASS",
        "staging": {"status": "FAIL" if staged else "PASS", "paths": sorted(staged)},
        "scope": {
            "status": "FAIL" if outside else "PASS",
            "out_of_scope": outside,
            "changed_paths": sorted(staged | worktree),
        },
        "sensitive_scan": {
            "status": "FAIL" if findings else "PARTIAL" if outside else "PASS",
            "scanned_text_blobs": scanned,
            "findings": findings,
        },
    }


def _commands(output: Path) -> list[tuple[str, list[str]]]:
    lint = [
        "evaluation/src",
        *PHASE_PYTHON,
        "tests/viewer_chromium_e2e.py",
        "scripts/run_phase0310_checks.py",
    ]
    pytest = [str(PYTHON), "-m", "pytest", "-q", "--tb=short"]
    return [
        ("ruff-format", [str(RUFF), "format", "--check", *lint]),
        ("ruff-check", [str(RUFF), "check", *lint]),
        ("mypy-strict", [str(MYPY), "--strict", "evaluation/src"]),
        ("phase0310-unit", [*pytest, *PHASE_PYTHON, "--basetemp", str(output / "pytest-unit")]),
        ("node-version", ["node", "--version"]),
        ("node-race", ["node", "tests/viewer_race.test.mjs"]),
        (
            "dataset-validate",
            [str(PYTHON), "-m", "coframe_evaluation.shot_dataset.cli", "validate"],
        ),
        (
            "docs-links",
            [
                shutil.which("pwsh") or "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                "Import-Module Microsoft.PowerShell.Utility -ErrorAction Stop; "
                "& './scripts/check_docs.ps1'",
            ],
        ),
        (
            "viewer-smoke",
            [str(PYTHON), "-m", "coframe_evaluation.shot_dataset.cli", "viewer-smoke"],
        ),
        (
            "python-regression",
            [*pytest, "-m", "not mysql", "--basetemp", str(output / "pytest-regression")],
        ),
        ("mysql-regression", [*pytest, "-m", "mysql", "--basetemp", str(output / "pytest-mysql")]),
        ("git-diff-check", ["git", "diff", "--check"]),
        ("git-staged-check", ["git", "diff", "--cached", "--check"]),
        ("git-status-short", ["git", "status", "--short", "--untracked-files=all"]),
        ("git-diff-stat", ["git", "diff", "--stat"]),
        ("git-worktree-files", ["git", "diff", "--no-renames", "--name-only", "-z"]),
        ("git-staged", ["git", "diff", "--cached", "--no-renames", "--name-only", "-z"]),
        ("git-staged-deleted", ["git", "diff", "--cached", "--diff-filter=D", "--name-only", "-z"]),
        ("git-untracked", ["git", "ls-files", "--others", "--exclude-standard", "-z"]),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--integration", action="store_true", help="Use the isolated .env.test MySQL configuration"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    output = (args.output or REPORT_ROOT / f"automation-{stamp}").resolve()
    output.mkdir(parents=True, exist_ok=False)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    test_env = ROOT / ".env.test"
    if args.integration and test_env.is_file():
        env.update(COFRAME_ENV_FILE=str(test_env), COFRAME_RUN_MYSQL_TESTS="1")
    elif args.integration:
        env.pop("COFRAME_RUN_MYSQL_TESTS", None)

    results = {}
    for name, command in _commands(output):
        result = _run(name, command, env=env)
        if name in {"phase0310-unit", "python-regression", "mysql-regression"}:
            _pytest_result(result)
        results[name] = result
        for stream in ("stdout", "stderr"):
            (output / f"{name}.{stream}.log").write_text(result[stream], encoding="utf-8")
        print(f"{name} {result['status']} ({result['duration_seconds']} s)", flush=True)

    node = _json_object(results["node-race"])
    if results["node-race"]["status"] == "PASS" and (
        node.get("status") != "PASS" or node.get("passed") != 10 or node.get("test_count") != 10
    ):
        results["node-race"]["status"] = "FAIL"
    val_result = results["dataset-validate"]
    validation = _json_object(val_result).get("checks", [])
    if val_result["status"] == "PASS" and (
        len(validation) != len(VALIDATION_NAMES)
        or {item.get("name") for item in validation} != VALIDATION_NAMES
        or any(item.get("status") != "PASS" for item in validation)
    ):
        val_result["status"] = "FAIL"
    git_gate = _git_gate(results, env)
    python_status = _combined_status(
        [
            results["python-regression"]["status"],
            results["mysql-regression"]["status"],
        ]
    )
    status = _combined_status(
        [git_gate["status"], *(result["status"] for result in results.values())]
    )
    report = {
        "schema_version": "coframe.phase0310-check-run/v2",
        "status": status,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "commands": list(results.values()),
        "python_full_regression": python_status,
        "mysql_integration_requested": args.integration
        or env.get("COFRAME_RUN_MYSQL_TESTS") == "1",
        "node_race": node,
        "validation_checks": validation,
        "git": git_gate,
    }
    (output / "automated_checks.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output / "git-audit.json").write_text(
        json.dumps(git_gate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    table = [
        "# Phase 03.1.0 自动检查",
        "",
        f"总状态 {status}，完整 Python 回归 {python_status}，Git 门禁 {git_gate['status']}。",
        "",
        "| 检查 | 状态 | 退出码 | 秒 | pytest 通过 / 失败 / 跳过 / 错误 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for name, result in results.items():
        counts = result.get("pytest")
        totals = (
            " / ".join(str(counts[key]) for key in ("passed", "failed", "skipped", "errors"))
            if counts
            else ""
        )
        table.append(
            f"| {name} | {result['status']} | {result['exit_code']} | "
            f"{result['duration_seconds']} | {totals} |"
        )
    (output / "automated_checks.md").write_text("\n".join(table) + "\n", encoding="utf-8")
    print(f"R6_AUTOMATION_GATE={status}")
    return {"PASS": 0, "FAIL": 1, "PARTIAL": 2}[status]


if __name__ == "__main__":
    raise SystemExit(main())
