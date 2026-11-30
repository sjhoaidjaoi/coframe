from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_algorithm_packages_import_without_backend_or_database() -> None:
    code = """
import sys
import coalign, deltaedit, eventgraph, storyopt
forbidden = {'fastapi', 'sqlalchemy', 'pymysql', 'coframe_backend'}
loaded = forbidden.intersection(sys.modules)
assert not loaded, loaded
print('algorithm-boundaries-ok')
"""
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "algorithm-boundaries-ok"


def test_no_sqlite_fallback_in_server_or_algorithm_sources() -> None:
    paths = [ROOT / "backend" / "src", ROOT / "algorithms" / "src", ROOT / "contracts" / "src"]
    matches: list[str] = []
    for base in paths:
        for path in base.rglob("*.py"):
            if "sqlite" in path.read_text(encoding="utf-8").lower():
                matches.append(str(path))
    assert matches == []
