"""Run and persist Phase 03.1.2.3 static, documentation and evidence checks."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".tools/phase-03-1-2-3"


def _run(
    name: str, command: list[str], environment: dict[str, str] | None = None
) -> dict[str, Any]:
    result = subprocess.run(  # noqa: S603
        command,
        cwd=ROOT,
        env={**os.environ, **(environment or {})},
        capture_output=True,
        text=True,
        check=False,
    )
    log = WORK / "checks" / f"{name}.log"
    log.write_text(result.stdout + result.stderr, encoding="utf-8")
    return {
        "command": command,
        "exit_code": result.returncode,
        "status": "PASS" if result.returncode == 0 else "FAIL",
        "log": log.relative_to(ROOT).as_posix(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    (WORK / "checks").mkdir(parents=True, exist_ok=True)
    environment = {
        "PYTHONPATH": ";".join(
            str(ROOT / path)
            for path in ("backend/src", "algorithms/src", "contracts/src", "evaluation/src")
        )
    }
    checks = {
        "ruff": _run("ruff", [".venv/Scripts/ruff.exe", "check", "."]),
        "ruff_format": _run("ruff-format", [".venv/Scripts/ruff.exe", "format", "--check", "."]),
        "mypy": _run(
            "mypy",
            [
                ".venv/Scripts/mypy.exe",
                "backend/src",
                "contracts/src",
                "algorithms/src",
                "evaluation/src",
            ],
            environment,
        ),
        "docs": _run(
            "docs",
            [
                r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                "scripts/check_docs.ps1",
            ],
            {"PSModulePath": (r"C:\Windows\System32\WindowsPowerShell\v1.0\Modules")},
        ),
        "node": _run("node-viewer", ["node", "--test", "tests/viewer_race.test.mjs"]),
        "git_diff": _run("git-diff", ["git", "diff", "--check"]),
    }
    junit = WORK / "regression-junit.xml"
    junit_summary: dict[str, Any] = {"status": "NOT_RUN"}
    if junit.is_file():
        root = ElementTree.parse(junit).getroot()  # noqa: S314
        suite = root.find("testsuite") if root.tag == "testsuites" else root
        if suite is None:
            raise ValueError("JUnit report has no testsuite")
        junit_summary = {
            "status": "PASS" if int(suite.attrib.get("failures", 0)) == 0 else "FAIL",
            "tests": int(suite.attrib.get("tests", 0)),
            "failures": int(suite.attrib.get("failures", 0)),
            "errors": int(suite.attrib.get("errors", 0)),
            "skipped": int(suite.attrib.get("skipped", 0)),
        }
    smoke = read_json(WORK / "review-final/review-smoke.json")
    final_status = read_json(WORK / "final-status.json")
    status_values = {
        value
        for key, value in final_status.items()
        if key.startswith(
            (
                "PHASE_",
                "COLLIER_",
                "EOF_",
                "NATURAL_",
                "SINGLE_",
                "CANDIDATE_",
                "CLASSIFICATION_",
                "UNCERTAINTY_",
                "PERFORMANCE",
                "MEMORY",
                "PTS_",
                "ABLATION",
                "REGRESSION",
                "GIT_",
                "EVIDENCE_",
            )
        )
    }
    checks["regression_junit"] = junit_summary
    checks["review_smoke"] = {"status": smoke["status"], "checks": smoke["checks"]}
    checks["status_values_valid"] = {
        "status": "PASS"
        if status_values <= {"PASS", "PARTIAL", "FAIL", "NOT_RUN", "NOT_APPLICABLE", "PENDING"}
        else "FAIL",
        "values": sorted(status_values),
    }
    report = {
        "schema_version": "coframe.phase03123-verification/v1",
        "status": (
            "PASS"
            if all(
                item.get("status") == "PASS"
                for item in [
                    *checks.values(),
                ]
            )
            else "FAIL"
        ),
        "checks": checks,
    }
    write_json(WORK / "checks.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
