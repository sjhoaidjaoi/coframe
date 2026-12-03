"""Create a portable, allowlisted Phase 02.4 evidence archive."""

from __future__ import annotations

import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".tools" / "phase-02-4-acceptance"
RECORDS = (
    "01-db-migration.json",
    "04-worker-claim-results-final.json",
    "05-real-media-task-results-final.json",
    "06-progress-events-final.json",
    "14-storage-consistency-final.json",
    "16-real-media-matrix-final.json",
    "17-machine.json",
    "17-performance-final.json",
    "18-test-results.json",
    "android-junit.json",
    "endpoint-final.json",
)
SENSITIVE = re.compile(
    r"(?i)(?:(?<![a-z0-9])[a-z]:[\\/]|\\\\[^\\\s]+\\|/home/|/Users/|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|mysql(?:\+\w+)?://|"
    r'"(?:[a-z_]*password|[a-z_]*token|[a-z_]*secret|source_path|'
    r'object_key|authorization_manifest)"\s*:)',
)


def main() -> None:
    safe: dict[str, str] = {}
    for filename in RECORDS:
        path = EVIDENCE / filename
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        content = json.dumps(data, ensure_ascii=False, indent=2)
        if SENSITIVE.search(content):
            raise ValueError(f"Private path or restricted field in {filename}")
        safe[filename] = content + "\n"
    destination = EVIDENCE / "phase-02-4-evidence.zip"
    temporary = destination.with_suffix(".zip.part")
    with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in safe.items():
            archive.writestr(name, content)
        archive.writestr(
            "README.md",
            "# CoFrame Phase 02.4 sanitized evidence\n\n"
            "The JSON records include their collection commands and timestamps where available. "
            "Full execution logs and authorized media remain in the local acceptance directory.\n",
        )
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError("Evidence archive failed CRC validation")
    temporary.replace(destination)
    print(f"Created {destination.name} with {len(safe) + 1} entries.")


if __name__ == "__main__":
    main()
