"""Create the bounded public Phase 03.6 review archive and hash manifest."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.phase03124_evidence_redaction import redact_bytes  # noqa: E402

MEMBERS = (
    "AGENTS.md",
    "README.md",
    "pyproject.toml",
    "uv.lock",
    "backend/migrations/versions/0006_phase036_analysis_features.py",
    "backend/src/coframe_backend/config.py",
    "backend/src/coframe_backend/db/models.py",
    "backend/src/coframe_backend/main.py",
    "backend/src/coframe_backend/worker/main.py",
    "backend/src/coframe_backend/media/control.py",
    "backend/src/coframe_backend/media/runner.py",
    "backend/src/coframe_backend/media/task_artifacts.py",
    "backend/src/coframe_backend/media/task_service.py",
    "backend/src/coframe_backend/media/windows_job.py",
    "backend/src/coframe_backend/analysis/__init__.py",
    "backend/src/coframe_backend/analysis/api.py",
    "backend/src/coframe_backend/analysis/cache.py",
    "backend/src/coframe_backend/analysis/decoder.py",
    "backend/src/coframe_backend/analysis/grants.py",
    "backend/src/coframe_backend/analysis/objects.py",
    "backend/src/coframe_backend/analysis/pipeline.py",
    "backend/src/coframe_backend/analysis/repository.py",
    "backend/src/coframe_backend/analysis/service.py",
    "backend/tests/test_analysis_contracts.py",
    "backend/tests/test_media_mysql_integration.py",
    "backend/tests/test_phase036_mysql.py",
    "backend/tests/test_rel01_mysql.py",
    "backend/tests/test_task_queue_mysql.py",
    "contracts/src/coframe_contracts/analysis.py",
    "contracts/src/coframe_contracts/task.py",
    "evaluation/src/coframe_evaluation/cosense/models.py",
    "evaluation/src/coframe_evaluation/shot_dataset/coshot_collection.py",
    "evaluation/src/coframe_evaluation/shot_dataset/jsonio.py",
    "evaluation/src/coframe_evaluation/shot_dataset/models.py",
    "tests/test_coshot_collection.py",
    "tests/test_cosense.py",
    "docs/11-development-roadmap.md",
    "docs/algorithms/phase-03/feature-contracts.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/phase-03-5-report.md",
    "docs/acceptance/phase-03-5-status.json",
    "docs/acceptance/phase-03-6-architecture.md",
    "docs/acceptance/phase-03-6-next-stage-gate.md",
    "docs/acceptance/phase-03-6-report.md",
    "docs/acceptance/phase-03-6-status.json",
    "docs/acceptance/phase-03-6-verification.json",
    "docs/acceptance/phase-03-7-next-stage-gate.md",
    "scripts/build_phase036_public_evidence.py",
    "scripts/package_phase036_acceptance.py",
)
EVIDENCE = (
    ".tools/phase-03-6-integration/full-nonmysql.junit.xml",
    ".tools/phase-03-6-integration/phase036-mysql.junit.xml",
    ".tools/phase-03-6-integration/history-mysql.junit.xml",
    ".tools/phase-03-6-integration/media-mysql.junit.xml",
    ".tools/phase-03-6-integration/public-evidence/phase-03-6-api-samples.json",
    ".tools/phase-03-6-integration/public-evidence/phase-03-6-database-evidence.json",
    ".tools/phase-03-6-integration/public-evidence/phase-03-6-worker-run-samples.json",
    ".tools/phase-03-6-integration/run-d13a091980ef4333bc073c78d3ae47e5/summary.json",
)
PUBLIC_README = """# CoFrame Phase 03.6 public review

This bounded archive contains Phase 03.6 source, migration, tests, reports,
status and redacted test evidence. It excludes private media, raw audio,
transcripts, model weights, database credentials, derived feature objects and
historical archives. Historical public archives remain identified by their
recorded SHA-256 values.

Status: OWNER_REVIEW_REQUIRED
Phase 03.7 authorization: NOT_GRANTED

## Requested material map

1. Final report: `docs/acceptance/phase-03-6-report.md`.
2. Machine status: `docs/acceptance/phase-03-6-status.json`.
3. CoSense entry repair and regressions:
   `evaluation/src/coframe_evaluation/cosense/models.py`, `tests/test_cosense.py`,
   `evidence/full-nonmysql.junit.xml`.
4. Worker source: `backend/src/coframe_backend/worker/main.py`,
   `backend/src/coframe_backend/media/task_service.py`.
5. Adapters and scheduling: `backend/src/coframe_backend/analysis/`.
6. SQLAlchemy models: `backend/src/coframe_backend/db/models.py`.
7. Migration: `backend/migrations/versions/0006_phase036_analysis_features.py`.
8. MySQL validation: `evidence/phase-03-6-database-evidence.json`, MySQL JUnit files.
9. Algorithm run record: `evidence/phase-03-6-worker-run-samples.json`, `evidence/summary.json`.
10. Persistence and object integrity: `evidence/phase-03-6-database-evidence.json`.
11. Cache and incremental invalidation: `evidence/summary.json`,
    `evidence/phase-03-6-worker-run-samples.json`.
12. Atomic publication and consistency: REL-01 JUnit, analysis tests, report.
13. Authorization and withdrawal: `evidence/summary.json`, database evidence, analysis tests.
14. Cancel/crash/retry recovery: `evidence/history-mysql.junit.xml`,
    `backend/tests/test_rel01_mysql.py`.
15. API request/response samples: `evidence/phase-03-6-api-samples.json`.
16. Added and modified tests: `backend/tests/`, `tests/test_cosense.py`,
    `tests/test_coshot_collection.py`.
17. JUnit evidence: `evidence/*.xml`; host names and local paths are redacted.
18. Full grouped results and not-run items: final report, verification JSON and status JSON.
19. Unified defect register: `docs/acceptance/phase-03-1-2-4-deferred-issues.json`.
20. Phase 03.7 gate: `docs/acceptance/phase-03-7-next-stage-gate.md`.
21. Per-file SHA-256: `SHA256SUMS`; the archive sidecar and release JSON are outside this ZIP.
"""


def _bytes(path: Path) -> bytes:
    return path.read_bytes()


def _redact_evidence(name: str, data: bytes) -> bytes:
    redacted = redact_bytes(name, data, root=ROOT, home=Path.home())
    if not name.lower().endswith(".xml"):
        return redacted
    tree = ET.parse(io.BytesIO(redacted))  # noqa: S314 - locally generated JUnit
    for element in tree.iter():
        if "hostname" in element.attrib:
            element.set("hostname", "<LOCAL_HOST>")
    output = io.BytesIO()
    tree.write(output, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    return output.getvalue()


def build(output: Path) -> dict[str, object]:
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {}
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in MEMBERS:
            path = ROOT / relative
            if not path.is_file():
                raise FileNotFoundError(path)
            data = _bytes(path)
            archive.writestr(relative, data)
            manifest[relative] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        for relative in EVIDENCE:
            path = ROOT / relative
            if not path.is_file():
                raise FileNotFoundError(path)
            data = _redact_evidence(path.name, _bytes(path))
            member = f"evidence/{path.name}"
            archive.writestr(member, data)
            manifest[member] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "source": relative,
                "redacted": True,
            }
        archive.writestr("PUBLIC_REVIEW.md", PUBLIC_README)
        manifest["PUBLIC_REVIEW.md"] = {
            "bytes": len(PUBLIC_README.encode()),
            "sha256": hashlib.sha256(PUBLIC_README.encode()).hexdigest(),
        }
        checksums = "".join(
            f"{entry['sha256']}  {name}\n" for name, entry in sorted(manifest.items())
        ).encode("ascii")
        archive.writestr("SHA256SUMS", checksums)
        manifest["SHA256SUMS"] = {
            "bytes": len(checksums),
            "sha256": hashlib.sha256(checksums).hexdigest(),
        }
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    release = {
        "schema_version": "coframe.phase036-archive-release/v1",
        "archive": output.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "public_media": False,
        "private_transcripts": False,
        "status": "VERIFIED",
        "manifest": manifest,
    }
    return release


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        nargs="?",
        type=Path,
        default=ROOT / ".tools/phase-03-6-integration/phase-03-6-integration-public.zip",
    )
    args = parser.parse_args()
    release = build(args.output.resolve())
    sidecar = args.output.with_suffix(args.output.suffix + ".sha256")
    sidecar.write_text(
        f"{release['sha256']}  {args.output.name}\n",
        encoding="ascii",
        newline="\n",
    )
    release_path = ROOT / "docs/acceptance/phase-03-6-archive-release.json"
    release_path.write_text(
        json.dumps(release, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps({"archive": str(args.output), "sha256": release["sha256"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
