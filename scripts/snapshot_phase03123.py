"""Snapshot Git state and accessible protected inputs without reading secrets."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".tools/phase-03-1-2-3"


def _git(*args: str) -> str:
    return subprocess.check_output(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=ROOT,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    ).decode()


def _excluded(name: str) -> bool:
    return "blind" in name.casefold() or Path(name).name.casefold().startswith(".env")


def _digest(path: Path) -> list[int | str] | dict[str, int | str] | None:
    if not path.is_file():
        return None
    try:
        with path.open("rb") as stream:
            return [
                path.stat().st_size,
                hashlib.file_digest(stream, "sha256").hexdigest(),
            ]
    except PermissionError as error:
        return {"status": "ACCESS_DENIED", "errno": error.errno or 13}


def snapshot(phase: str) -> dict[str, Any]:
    workspace = {
        name
        for name in _git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        if name
    }
    protected = {
        "android/local.properties",
        "docs.zip",
        "infra/toolchains/ffmpeg.lock.json",
        ".tools/ffmpeg/9.1/bin/ffmpeg.exe",
        ".tools/ffmpeg/9.1/bin/ffprobe.exe",
    }
    roots = [
        path
        for path in (ROOT / ".tools").iterdir()
        if path.is_dir()
        and path.name != OUTPUT.name
        and path.name.startswith(
            (
                "phase-02",
                "phase-03",
                "coshot-",
                "shot-b1-runs",
                "shot-b2-runs",
                "shot-b3-runs",
                "shot-baseline-runs",
                "shot-input-fixtures",
                "vfr-fixture",
            )
        )
    ]
    roots.append(ROOT / "datasets/shot_detection")
    for folder in roots:
        for current, directories, files in os.walk(folder):
            directories[:] = [
                name
                for name in directories
                if not _excluded(name) and not name.startswith(("pytest", "mypy", "__pycache__"))
            ]
            for name in files:
                if _excluded(name) or name.endswith(".pyc"):
                    continue
                protected.add((Path(current) / name).relative_to(ROOT).as_posix())
    result = {
        "phase": phase,
        "utc": datetime.now(UTC).isoformat(),
        "head": _git("rev-parse", "HEAD").strip(),
        "index": _git("ls-files", "--stage", "-z").split("\0"),
        "status": _git("status", "--porcelain=v1", "--untracked-files=all", "-z").split("\0"),
        "workspace": {
            name: _digest(ROOT / name) for name in sorted(workspace) if not _excluded(name)
        },
        "protected": {
            name: _digest(ROOT / name) for name in sorted(protected) if not _excluded(name)
        },
        "excluded": "blind data, dotenv files, runtime caches and unscoped private media",
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("start", "end"))
    args = parser.parse_args()
    from coframe_evaluation.shot_dataset.jsonio import write_json

    result = snapshot(args.phase)
    write_json(OUTPUT / f"{args.phase}-snapshot.json", result)
    print(result["head"], len(result["workspace"]), len(result["protected"]))


if __name__ == "__main__":
    main()
