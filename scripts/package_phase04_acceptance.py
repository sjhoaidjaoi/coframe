"""Package bounded Phase 04 source, reports and redacted evidence."""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.phase03124_evidence_redaction import redact_bytes  # noqa: E402

OUT = ROOT / ".tools/phase-04-align/phase-04-public-review.zip"
MEMBERS = [
    "AGENTS.md",
    "pyproject.toml",
    "algorithms/src/coalign/__init__.py",
    "algorithms/src/coalign/contracts.py",
    "algorithms/src/coalign/matching.py",
    "algorithms/src/coalign/graph.py",
    "algorithms/src/coalign/core.py",
    "backend/migrations/versions/0008_phase040_artifact_auth_repair.py",
    "backend/src/coframe_backend/alignment/__init__.py",
    "backend/src/coframe_backend/alignment/service.py",
    "backend/src/coframe_backend/alignment/pipeline.py",
    "backend/src/coframe_backend/alignment/repository.py",
    "backend/src/coframe_backend/alignment/api.py",
    "backend/src/coframe_backend/analysis/access.py",
    "backend/src/coframe_backend/analysis/repository.py",
    "backend/src/coframe_backend/analysis/pipeline.py",
    "backend/src/coframe_backend/analysis/objects.py",
    "contracts/src/coframe_contracts/alignment.py",
    "contracts/src/coframe_contracts/analysis.py",
    "contracts/src/coframe_contracts/task.py",
    "backend/tests/test_phase04_mysql.py",
    "tests/test_coalign.py",
    "docs/algorithms/phase-04/coalign-research.md",
    "docs/algorithms/phase-04/coalign-implementation.md",
    "docs/algorithms/phase-04/evaluation-protocol.md",
    "docs/acceptance/phase-03-7-entry-repair-r2.md",
    "docs/acceptance/phase-04-report.md",
    "docs/acceptance/phase-04-status.json",
    "docs/acceptance/phase-05-next-stage-gate.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/evidence/phase-04/source-and-license.json",
    "docs/acceptance/evidence/phase-04/controlled-results.json",
    "docs/acceptance/evidence/phase-04/worker-summary.json",
    "docs/acceptance/evidence/phase-04/coalign-diagnostic.svg",
    "docs/acceptance/evidence/phase-04/coalign-diagnostic.html",
]


def main() -> int:
    manifest: dict[str, object] = {}
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in MEMBERS:
            data = (ROOT / relative).read_bytes()
            archive.writestr(relative, data)
            manifest[relative] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for source, target in (
            (".tools/phase-04-align/phase04-mysql.junit.xml", "evidence/phase04-mysql.junit.xml"),
            (".tools/phase-04-align/full-nonmysql.junit.xml", "evidence/full-nonmysql.junit.xml"),
            (".tools/phase-04-align/controlled-results.json", "evidence/controlled-results.json"),
        ):
            data = redact_bytes(
                Path(source).name, (ROOT / source).read_bytes(), root=ROOT, home=Path.home()
            )
            archive.writestr(target, data)
            manifest[target] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "redacted": True,
            }
        sums = "".join(
            f"{row['sha256']}  {name}\n" for name, row in sorted(manifest.items())
        ).encode()
        archive.writestr("SHA256SUMS", sums)
        manifest["SHA256SUMS"] = {"bytes": len(sums), "sha256": hashlib.sha256(sums).hexdigest()}
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    sidecar = OUT.with_suffix(".zip.sha256")
    sidecar.write_text(f"{digest}  {OUT.name}\n", encoding="ascii")
    release = {
        "schema_version": "coframe.phase04-archive-release/v1",
        "archive": OUT.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "status": "OWNER_REVIEW_REQUIRED",
        "manifest": manifest,
    }
    (ROOT / "docs/acceptance/phase-04-archive-release.json").write_text(
        json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"archive": str(OUT), "sha256": digest, "members": len(manifest)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
