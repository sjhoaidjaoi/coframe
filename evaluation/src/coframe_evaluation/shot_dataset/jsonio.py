"""Canonical JSON and JSONL helpers."""

from __future__ import annotations

import errno
import json
import sys
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


@contextmanager
def cache_file_lock(path: Path) -> Iterator[None]:
    """Serialize transactions sharing this local cache lock file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.seek(0)
        if sys.platform == "win32":
            deadline = time.monotonic() + 300
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    if exc.errno != errno.EACCES or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
                else:
                    break
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        # The OS releases the lock when this handle closes, including after a crash.
        yield


def write_bytes_atomic(path: Path, chunks: Iterable[bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as handle:
            temporary = Path(handle.name)
            handle.writelines(chunks)
        for attempt in range(20):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                # Windows scanners and delayed readers can briefly deny replace.
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"JSONL row {line_number} in {path.name} is not an object")
        rows.append(value)
    return rows


def canonical_json(value: Any) -> str:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            separators=(",", ": "),
        )
        + "\n"
    )


def write_json(path: Path, value: Any, *, overwrite: bool = True) -> None:
    if path.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite {path.name}")
    write_bytes_atomic(path, [canonical_json(value).encode("utf-8")])


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    write_bytes_atomic(
        path,
        (
            (
                json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
            ).encode("utf-8")
            for row in rows
        ),
    )
