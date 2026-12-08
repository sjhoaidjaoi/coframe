from __future__ import annotations

import pytest
from scripts import run_phase0310_checks as checks


@pytest.mark.parametrize(
    ("stdout", "exit_code", "expected", "totals"),
    [
        ("54 passed, 27 skipped, 2 warnings in 2.37s", 0, "PARTIAL", (54, 0, 27, 0)),
        ("27 skipped, 130 deselected in 1.00s", 0, "PARTIAL", (0, 0, 27, 0)),
        ("=== 3 failed, 9 passed, 2 errors in 10.1s ===", 1, "FAIL", (9, 3, 0, 2)),
        ("no tests ran in 0.01s", 5, "NOT_RUN", (0, 0, 0, 0)),
        (
            "\r\r\n27 passed, 130 deselected in 61.70s (0:01:01)\r\r\n",
            0,
            "PASS",
            (27, 0, 0, 0),
        ),
        ("", None, "NOT_RUN", (0, 0, 0, 0)),
    ],
)
def test_pytest_gate(stdout, exit_code, expected, totals) -> None:
    result = {
        "stdout": stdout,
        "exit_code": exit_code,
        "status": "NOT_RUN" if exit_code is None else "PASS" if exit_code == 0 else "FAIL",
    }
    checks._pytest_result(result)
    assert result["status"] == expected
    assert (
        tuple(result["pytest"][key] for key in ("passed", "failed", "skipped", "errors")) == totals
    )


def test_full_regression_requires_mysql_to_execute() -> None:
    assert checks._combined_status(["PASS", "NOT_RUN"]) == "PARTIAL"
    assert checks._combined_status(["PASS", "PARTIAL"]) == "PARTIAL"
    assert checks._combined_status(["PASS", "FAIL"]) == "FAIL"
    assert checks._combined_status(["PASS", "PASS"]) == "PASS"


def test_git_gate_evaluates_successful_commands_content(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(checks, "ROOT", tmp_path)
    changed = "docs/acceptance/phase-03-1-0-new.md"
    worktree_path = tmp_path / changed
    worktree_path.parent.mkdir(parents=True)
    staged = "evaluation/configs/evaluation_config.yaml"
    worktree_path.write_text("API_" + "KEY=dummy-value", encoding="utf-8")
    results = {
        "git-staged": {"status": "PASS", "stdout": staged + "\0"},
        "git-worktree-files": {"status": "PASS", "stdout": "backend/migrations/old.py\0"},
        "git-untracked": {"status": "PASS", "stdout": changed + "\0"},
        "git-staged-deleted": {"status": "PASS", "stdout": staged + "\0"},
    }

    def missing_index_blob(*args, **kwargs):
        return checks.subprocess.CompletedProcess(args, 128)

    monkeypatch.setattr(checks.subprocess, "run", missing_index_blob)
    gate = checks._git_gate(results, {})
    assert gate["status"] == "FAIL"
    assert gate["staging"]["paths"] == [staged]
    assert gate["scope"]["out_of_scope"] == ["backend/migrations/old.py"]
    assert gate["sensitive_scan"]["findings"] == [
        {"file": changed, "location": "worktree", "reason": "sensitive pattern"}
    ]
