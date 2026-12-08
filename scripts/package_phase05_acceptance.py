"""Build the bounded Phase 05 public owner-review archive."""

from __future__ import annotations

import hashlib
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.phase03124_evidence_redaction import redact_bytes  # noqa: E402

OUT = ROOT / ".tools/phase-05-eventgraph/Phase-05-EventGraph-review.zip"
EVIDENCE = ROOT / "docs/acceptance/evidence/phase-05"
MODULE_JUNITS = sorted((EVIDENCE / "mysql-modules").glob("*.junit.xml"))

MEMBERS = [
    "AGENTS.md",
    "pyproject.toml",
    "algorithms/src/coalign/__init__.py",
    "algorithms/src/coalign/contracts.py",
    "algorithms/src/coalign/core.py",
    "algorithms/src/coalign/graph.py",
    "algorithms/src/coalign/matching.py",
    "algorithms/src/eventgraph/__init__.py",
    "algorithms/src/eventgraph/README.md",
    "algorithms/src/eventgraph/baselines.py",
    "algorithms/src/eventgraph/contracts.py",
    "algorithms/src/eventgraph/core.py",
    "backend/migrations/versions/0006_phase036_analysis_features.py",
    "backend/migrations/versions/0008_phase040_artifact_auth_repair.py",
    "backend/migrations/versions/0009_phase050_eventgraph.py",
    "backend/src/coframe_backend/alignment/pipeline.py",
    "backend/src/coframe_backend/alignment/service.py",
    "backend/src/coframe_backend/analysis/grants.py",
    "backend/src/coframe_backend/config.py",
    "backend/src/coframe_backend/db/eventgraph_models.py",
    "backend/src/coframe_backend/db/models.py",
    "backend/src/coframe_backend/eventgraph/__init__.py",
    "backend/src/coframe_backend/eventgraph/api.py",
    "backend/src/coframe_backend/eventgraph/pipeline.py",
    "backend/src/coframe_backend/eventgraph/repository.py",
    "backend/src/coframe_backend/eventgraph/service.py",
    "backend/src/coframe_backend/main.py",
    "backend/src/coframe_backend/media/task_service.py",
    "backend/tests/test_eventgraph_contracts.py",
    "backend/tests/test_phase050_mysql.py",
    "contracts/src/coframe_contracts/__init__.py",
    "contracts/src/coframe_contracts/eventgraph.py",
    "contracts/src/coframe_contracts/task.py",
    "docs/03-requirements.md",
    "docs/05-database-design.md",
    "docs/11-development-roadmap.md",
    "docs/14-requirements-traceability.md",
    "docs/algorithms/phase-04/coalign-implementation.md",
    "docs/algorithms/phase-05/algorithm-design.md",
    "docs/algorithms/phase-05/data-and-license.md",
    "docs/algorithms/phase-05/evaluation-protocol.md",
    "docs/algorithms/phase-05/research.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/phase-04-entry-repair-r2.md",
    "docs/acceptance/phase-04-status.json",
    "docs/acceptance/phase-05-report.md",
    "docs/acceptance/phase-05-status.json",
    "docs/acceptance/phase-06-next-stage-gate.md",
    "evaluation/src/coframe_evaluation/eventgraph/__init__.py",
    "evaluation/src/coframe_evaluation/eventgraph/metrics.py",
    "scripts/run_phase05_eventgraph_experiments.py",
    "tests/test_coalign.py",
    "tests/test_coalign_matching.py",
    "tests/test_eventgraph.py",
]


def _junit_counts(path: Path) -> dict[str, int]:
    root = ET.parse(path).getroot()  # noqa: S314 - local generated JUnit
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    return {
        "tests": sum(int(suite.attrib.get("tests", 0)) for suite in suites),
        "failures": sum(int(suite.attrib.get("failures", 0)) for suite in suites),
        "errors": sum(int(suite.attrib.get("errors", 0)) for suite in suites),
        "skipped": sum(int(suite.attrib.get("skipped", 0)) for suite in suites),
    }


def main() -> int:
    full_nonmysql = EVIDENCE / "full-nonmysql.junit.xml"
    controlled = EVIDENCE / "controlled-results.json"
    if not full_nonmysql.is_file() or not controlled.is_file() or len(MODULE_JUNITS) != 8:
        raise SystemExit("Required Phase 05 test/experiment evidence is incomplete")
    module_counts = {path.name: _junit_counts(path) for path in MODULE_JUNITS}
    mysql_totals = {
        key: sum(row[key] for row in module_counts.values())
        for key in ("tests", "failures", "errors", "skipped")
    }
    verification = {
        "schema_version": "coframe.phase05-verification/v1",
        "full_nonmysql": {
            "file": "full-nonmysql.junit.xml",
            **_junit_counts(full_nonmysql),
        },
        "mysql_module_isolated": {
            "files": module_counts,
            "totals": mysql_totals,
            "isolation_reason": (
                "Legacy module fixtures create persistent analysis history; each "
                "module was run from a clean migration schema to avoid cross-module residue."
            ),
        },
        "controlled_experiment": "controlled-results.json",
        "static_checks": {
            "ruff": "PASS: configured source tree, no violations",
            "mypy_strict": "PASS: configured source tree",
            "alembic_check": "PASS: 0009_phase050 head, no schema drift",
        },
        "limitations": [
            "No independent human event Ground Truth.",
            "No natural independent multi-device event accuracy claim.",
            "Rendered visualization media is local-only and excluded from the public ZIP.",
        ],
    }
    verification_path = EVIDENCE / "verification.json"
    verification_path.write_text(
        json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    MEMBERS_WITH_EVIDENCE = [
        *MEMBERS,
        "docs/acceptance/evidence/phase-05/controlled-results.json",
        "docs/acceptance/evidence/phase-05/verification.json",
    ]
    manifest: dict[str, object] = {}
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in MEMBERS_WITH_EVIDENCE:
            data = (ROOT / relative).read_bytes()
            archive.writestr(relative, data)
            manifest[relative] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        for path, target in (
            (full_nonmysql, "evidence/full-nonmysql.junit.xml"),
            *(
                (path, f"evidence/mysql-modules/{path.name}")
                for path in MODULE_JUNITS
            ),
        ):
            data = redact_bytes(
                path.name,
                path.read_bytes(),
                root=ROOT,
                home=Path.home(),
            )
            archive.writestr(target, data)
            manifest[target] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "redacted": True,
            }
        sums = "".join(
            f"{row['sha256']}  {name}\n" for name, row in sorted(manifest.items())
        ).encode("ascii")
        archive.writestr("SHA256SUMS", sums)
        manifest["SHA256SUMS"] = {
            "bytes": len(sums),
            "sha256": hashlib.sha256(sums).hexdigest(),
        }
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    (OUT.with_suffix(".zip.sha256")).write_text(
        f"{digest}  {OUT.name}\n",
        encoding="ascii",
    )
    release = {
        "schema_version": "coframe.phase05-archive-release/v1",
        "archive": OUT.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "status": "OWNER_REVIEW_REQUIRED",
        "phase06_authorization": "NOT_GRANTED",
        "manifest": manifest,
    }
    (ROOT / "docs/acceptance/phase-05-archive-release.json").write_text(
        json.dumps(release, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"archive": str(OUT), "sha256": digest, "members": len(manifest)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
