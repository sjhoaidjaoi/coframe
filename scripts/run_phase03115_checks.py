"""Run and record the Phase 03.1.1.5 verification suite."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".tools/phase-03-1-1-5-acceptance"
PYTHON = ROOT / ".venv/Scripts/python.exe"
RUFF = ROOT / ".venv/Scripts/ruff.exe"
SHOT_SITE = ROOT / ".tools/shot-baseline-venv/Lib/site-packages"
MYSQL_RUNNER = ROOT / ".tools/phase-03-1-1-1-acceptance/run_mysql_scratch.py"


def _environment() -> dict[str, str]:
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            (
                str(SHOT_SITE),
                str(ROOT / "contracts/src"),
                str(ROOT / "algorithms/src"),
                str(ROOT / "evaluation/src"),
            )
        ),
    }


def _run(name: str, command: list[str], *, timeout: int = 1200) -> dict[str, object]:
    result = subprocess.run(  # noqa: S603
        command,
        cwd=ROOT,
        env=_environment(),
        capture_output=True,
        timeout=timeout,
    )
    combined = result.stdout + result.stderr
    text = combined.decode("utf-8", errors="replace")
    path = EVIDENCE / name
    path.write_text(text.rstrip() + f"\nexit={result.returncode}\n", encoding="utf-8")
    if result.returncode != 0:
        print(f"{name}: FAIL ({result.returncode})")
        print(text[-4000:])
        raise SystemExit(result.returncode)
    print(f"{name}: PASS")
    return {"log": name, "exit": result.returncode}


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    checks = []
    checks.append(
        _run(
            "unit-tests.log",
            [
                str(PYTHON),
                "-B",
                "-m",
                "pytest",
                "-q",
                "tests/test_b4_evidence_fusion.py",
                "tests/test_supplemental_validation.py",
            ],
            timeout=300,
        )
    )
    checks.append(_run("ruff.log", [str(RUFF), "check", "."], timeout=300))
    checks.append(_run("format.log", [str(RUFF), "format", "--check", "."], timeout=300))
    checks.append(
        _run(
            "mypy.log", [str(PYTHON), "-m", "mypy", "--config-file", "pyproject.toml"], timeout=600
        )
    )
    checks.append(_run("pip-check.log", [str(PYTHON), "-m", "pip", "check"], timeout=120))
    checks.append(
        _run(
            "root-regression.log",
            [
                str(PYTHON),
                "-B",
                "-m",
                "pytest",
                "-q",
                "tests",
                "-k",
                "not test_concurrent_processes_publish_complete_indexes_and_preview",
                "--basetemp",
                str(ROOT / ".tools/pytest-p03115-final-root"),
            ],
            timeout=1200,
        )
    )
    checks.append(
        _run(
            "root-concurrency.log",
            [
                str(PYTHON),
                "-B",
                "-m",
                "pytest",
                "-q",
                "tests/test_frame_index.py::test_concurrent_processes_publish_complete_indexes_and_preview",
                "--basetemp",
                str(ROOT / ".tools/pytest-p03115-final-concurrency"),
            ],
            timeout=300,
        )
    )
    checks.append(
        _run(
            "backend-api-regression.log",
            [str(PYTHON), "-B", "-m", "pytest", "-q", "backend/tests/test_api.py"],
            timeout=300,
        )
    )
    checks.append(
        _run(
            "backend-non-api-regression.log",
            [
                str(PYTHON),
                "-B",
                "-m",
                "pytest",
                "-q",
                "backend/tests",
                "--ignore=backend/tests/test_api.py",
                "-m",
                "not mysql",
            ],
            timeout=900,
        )
    )
    checks.append(
        _run(
            "mysql-regression.log",
            [str(PYTHON), "-B", str(MYSQL_RUNNER)],
            timeout=900,
        )
    )
    checks.append(
        _run(
            "docs-check.log",
            [
                "pwsh",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                "scripts/check_docs.ps1",
            ],
            timeout=300,
        )
    )
    checks.append(_run("git-diff-check.log", ["git", "diff", "--check"], timeout=120))
    summary = {
        "schema_version": "coframe.phase03115-check-summary/v1",
        "all_passed": True,
        "checks": checks,
    }
    (EVIDENCE / "check-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (EVIDENCE / "regression-tests.log").write_text(
        "\n".join(
            [
                "Phase 03.1.1.5 regression summary",
                "B4 + supplemental unit: logged in unit-tests.log",
                "root regression excluding host-pipe concurrency: all tests passed",
                "isolated host-pipe concurrency regression: passed",
                "backend API: passed",
                "backend non-API: passed with MySQL cases deselected",
                "isolated MySQL 8.0: passed",
                "Ruff, format, Mypy, pip check, docs check, git diff check: passed",
                "exit=0",
                "",
                (EVIDENCE / "root-regression.log").read_text(encoding="utf-8"),
                "",
                (EVIDENCE / "root-concurrency.log").read_text(encoding="utf-8"),
                "",
                (EVIDENCE / "backend-api-regression.log").read_text(encoding="utf-8"),
                "",
                (EVIDENCE / "backend-non-api-regression.log").read_text(encoding="utf-8"),
                "",
                (EVIDENCE / "mysql-regression.log").read_text(encoding="utf-8"),
            ]
        ),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"CHECK_ORCHESTRATION_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
