"""Create the bounded Phase 03.7 public review archive and SHA-256 manifest."""

from __future__ import annotations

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

EVIDENCE_ROOT = ".tools/phase-03-7-integration"
MEMBERS = (
    "AGENTS.md",
    "README.md",
    "pyproject.toml",
    "uv.lock",
    "backend/migrations/versions/0006_phase036_analysis_features.py",
    "backend/migrations/versions/0007_phase037_artifact_references.py",
    "backend/src/coframe_backend/config.py",
    "backend/src/coframe_backend/db/engine.py",
    "backend/src/coframe_backend/db/models.py",
    "backend/src/coframe_backend/main.py",
    "backend/src/coframe_backend/worker/main.py",
    "backend/src/coframe_backend/media/task_service.py",
    "backend/src/coframe_backend/analysis/__init__.py",
    "backend/src/coframe_backend/analysis/access.py",
    "backend/src/coframe_backend/analysis/api.py",
    "backend/src/coframe_backend/analysis/cache.py",
    "backend/src/coframe_backend/analysis/decoder.py",
    "backend/src/coframe_backend/analysis/grants.py",
    "backend/src/coframe_backend/analysis/objects.py",
    "backend/src/coframe_backend/analysis/pipeline.py",
    "backend/src/coframe_backend/analysis/repository.py",
    "backend/src/coframe_backend/analysis/service.py",
    "backend/tests/test_analysis_contracts.py",
    "backend/tests/test_phase036_mysql.py",
    "backend/tests/test_phase037_mysql.py",
    "contracts/src/coframe_contracts/analysis.py",
    "contracts/src/coframe_contracts/task.py",
    "contracts/src/coframe_contracts/time.py",
    "evaluation/configs/coshot/phase03124-final.json",
    "evaluation/configs/coquality/frozen-v0.1.1.json",
    "evaluation/configs/cosense/frozen.json",
    "infra/toolchains/ffmpeg.lock.json",
    "docs/acceptance/phase-03-6-entry-repair.md",
    "docs/acceptance/phase-03-7-report.md",
    "docs/acceptance/phase-03-overall-report.md",
    "docs/acceptance/phase-03-7-status.json",
    "docs/acceptance/phase-03-overall-status.json",
    "docs/acceptance/phase-03-7-verification.json",
    "docs/acceptance/phase-03-7-feature-freeze.json",
    "docs/acceptance/phase-03-7-next-stage-gate.md",
    "docs/acceptance/phase-04-next-stage-gate.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/evidence/phase-03-7-failure-history.json",
    "scripts/finalize_phase037.py",
    "scripts/package_phase037_acceptance.py",
)
EVIDENCE = (
    f"{EVIDENCE_ROOT}/full-nonmysql.junit.xml",
    f"{EVIDENCE_ROOT}/phase036-regression.junit.xml",
    f"{EVIDENCE_ROOT}/phase037-mysql.junit.xml",
    f"{EVIDENCE_ROOT}/history-mysql.junit.xml",
    f"{EVIDENCE_ROOT}/media-mysql.junit.xml",
    f"{EVIDENCE_ROOT}/base-mysql.junit.xml",
    f"{EVIDENCE_ROOT}/run-6d451929be244a7584744cdcb001f1c0/summary.json",
)
PUBLIC_README = """# CoFrame Phase 03.7 public review

This bounded archive contains Phase 03.7 source patches, migration, tests,
reports, machine-readable status, redacted JUnit results and the real-source
integration summary. It excludes private media, raw audio, transcripts, model
weights, derived feature bytes, database credentials and historical archives.

Status: OWNER_REVIEW_REQUIRED
Phase 04 authorization: NOT_GRANTED

## Material map

1. Phase 03.6 entry repair: `docs/acceptance/phase-03-6-entry-repair.md`.
2. Phase 03.7 report: `docs/acceptance/phase-03-7-report.md`.
3. Phase 03 overall report: `docs/acceptance/phase-03-overall-report.md`.
4. Actual patches and migration: `backend/src/coframe_backend/analysis/`,
   `backend/migrations/versions/0007_phase037_artifact_references.py`.
5. Fault and MySQL evidence: `evidence/*.xml`, `evidence/summary.json`,
   `docs/acceptance/evidence/phase-03-7-failure-history.json`.
6. Real video closure: `evidence/summary.json`.
7. Trusted feature contract: `contracts/src/coframe_contracts/analysis.py`,
   `backend/src/coframe_backend/analysis/access.py`, `repository.py`.
8. Algorithm/config freeze: `docs/acceptance/phase-03-7-feature-freeze.json`.
9. Full grouped JUnit: `evidence/*.xml`.
10. Overall status: `docs/acceptance/phase-03-overall-status.json`.
11. Unified defect register:
    `docs/acceptance/phase-03-1-2-4-deferred-issues.json`.
12. Phase 04 gate: `docs/acceptance/phase-04-next-stage-gate.md`.
13. Per-file SHA-256: `SHA256SUMS`; archive-level sidecar is outside this ZIP.
"""


def _redact(name: str, data: bytes) -> bytes:
    redacted = redact_bytes(name, data, root=ROOT, home=Path.home())
    if not name.lower().endswith(".xml"):
        return redacted
    tree = ET.parse(io.BytesIO(redacted))  # noqa: S314 - locally generated JUnit
    for element in tree.iter():
        if "hostname" in element.attrib:
            element.set("hostname", "<LOCAL_HOST>")
    output = io.BytesIO()
    tree.write(
        output,
        encoding="utf-8",
        xml_declaration=True,
        short_empty_elements=True,
    )
    return output.getvalue()


def build(output: Path) -> dict[str, object]:
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {}
    with zipfile.ZipFile(
        output,
        "x",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as archive:
        for relative in MEMBERS:
            path = ROOT / relative
            if not path.is_file():
                raise FileNotFoundError(path)
            data = path.read_bytes()
            archive.writestr(relative, data)
            manifest[relative] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        for relative in EVIDENCE:
            path = ROOT / relative
            if not path.is_file():
                raise FileNotFoundError(path)
            data = _redact(path.name, path.read_bytes())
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
    return {
        "schema_version": "coframe.phase037-archive-release/v1",
        "status": "OWNER_REVIEW_REQUIRED",
        "archive": output.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "public_media": False,
        "private_transcripts": False,
        "release": "VERIFIED",
        "manifest": manifest,
    }


def main() -> int:
    default = ROOT / f"{EVIDENCE_ROOT}/phase-03-7-public-review.zip"
    output = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else default
    release = build(output)
    sidecar = output.with_suffix(output.suffix + ".sha256")
    sidecar.write_text(
        f"{release['sha256']}  {output.name}\n",
        encoding="ascii",
        newline="\n",
    )
    release_path = ROOT / "docs/acceptance/phase-03-7-archive-release.json"
    release_path.write_text(
        json.dumps(release, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        json.dumps(
            {
                "archive": str(output),
                "sha256": release["sha256"],
                "members": release["members"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
