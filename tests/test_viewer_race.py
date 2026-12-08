from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_viewer_navigation_race_state_machine() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for the viewer race state-machine test"
    completed = subprocess.run(
        [node, "tests/viewer_race.test.mjs"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    report = json.loads(completed.stdout)
    assert report["status"] == "PASS"
    assert report["execution_mode"] == "NODE_ASYNC_STATE_MACHINE"
    assert report["real_browser_automation"] == "NOT_RUN"
    assert report["passed"] == report["test_count"]
    assert report["test_count"] >= 14
