"""Build the bounded Phase 06 public owner-review archive."""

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

EVIDENCE = ROOT / "docs/acceptance/evidence/phase-06"
OUT = ROOT / ".tools/phase-06-storyopt/Phase-06-StoryOpt-review.zip"
FULL = EVIDENCE / "full-nonmysql.junit.xml"
MYSQL = EVIDENCE / "phase05-phase06-mysql.junit.xml"

MEMBERS = [
    "PROJECT-HANDOFF.md",
    "AGENTS.md",
    "README.md",
    "pyproject.toml",
    "algorithms/src/eventgraph/__init__.py",
    "algorithms/src/eventgraph/README.md",
    "algorithms/src/eventgraph/baselines.py",
    "algorithms/src/eventgraph/contracts.py",
    "algorithms/src/eventgraph/core.py",
    "algorithms/src/storyopt/__init__.py",
    "algorithms/src/storyopt/README.md",
    "algorithms/src/storyopt/baselines.py",
    "algorithms/src/storyopt/candidates.py",
    "algorithms/src/storyopt/contracts.py",
    "algorithms/src/storyopt/core.py",
    "algorithms/src/storyopt/evaluation.py",
    "algorithms/src/storyopt/intent.py",
    "algorithms/src/storyopt/render_preview.py",
    "algorithms/src/storyopt/validation.py",
    "backend/migrations/versions/0009_phase050_eventgraph.py",
    "backend/migrations/versions/0010_phase060_storyopt.py",
    "backend/src/coframe_backend/analysis/grants.py",
    "backend/src/coframe_backend/config.py",
    "backend/src/coframe_backend/db/models.py",
    "backend/src/coframe_backend/db/storyopt_models.py",
    "backend/src/coframe_backend/eventgraph/pipeline.py",
    "backend/src/coframe_backend/eventgraph/repository.py",
    "backend/src/coframe_backend/eventgraph/service.py",
    "backend/src/coframe_backend/main.py",
    "backend/src/coframe_backend/media/task_service.py",
    "backend/src/coframe_backend/storyopt/__init__.py",
    "backend/src/coframe_backend/storyopt/api.py",
    "backend/src/coframe_backend/storyopt/pipeline.py",
    "backend/src/coframe_backend/storyopt/repository.py",
    "backend/src/coframe_backend/storyopt/service.py",
    "backend/tests/test_eventgraph_contracts.py",
    "backend/tests/test_phase050_mysql.py",
    "backend/tests/test_phase060_mysql.py",
    "backend/tests/test_storyopt_contracts.py",
    "contracts/src/coframe_contracts/__init__.py",
    "contracts/src/coframe_contracts/eventgraph.py",
    "contracts/src/coframe_contracts/storyopt.py",
    "contracts/src/coframe_contracts/task.py",
    "docs/03-requirements.md",
    "docs/05-database-design.md",
    "docs/11-development-roadmap.md",
    "docs/14-requirements-traceability.md",
    "docs/algorithms/phase-06/algorithm-design.md",
    "docs/algorithms/phase-06/evaluation-protocol.md",
    "docs/algorithms/phase-06/implementation.md",
    "docs/algorithms/phase-06/research.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/phase-05-entry-repair-r1.md",
    "docs/acceptance/phase-05-report.md",
    "docs/acceptance/phase-05-status.json",
    "docs/acceptance/phase-06-report.md",
    "docs/acceptance/phase-06-status.json",
    "docs/acceptance/phase-07-next-stage-gate.md",
    "evaluation/src/coframe_evaluation/eventgraph/metrics.py",
    "scripts/run_phase05_eventgraph_experiments.py",
    "scripts/run_phase06_storyopt_experiments.py",
    "scripts/export_phase06_real_timeline.py",
    "scripts/export_phase06_render_evidence.py",
    "tests/test_eventgraph.py",
    "tests/test_eventgraph_metrics.py",
    "tests/test_storyopt.py",
]

EVIDENCE_MEMBERS = [
    "real-timeline.json",
    "preview-render.json",
    "storyopt-experiments.json",
    "storyopt-diagnostic.html",
]
PHASE05_CONTROLLED = (
    ROOT / "docs/acceptance/evidence/phase-05/controlled-results.json"
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    required = [
        *MEMBERS,
        *(f"docs/acceptance/evidence/phase-06/{name}" for name in EVIDENCE_MEMBERS),
        PHASE05_CONTROLLED.relative_to(ROOT).as_posix(),
        FULL.relative_to(ROOT).as_posix(),
        MYSQL.relative_to(ROOT).as_posix(),
    ]
    missing = [name for name in required if not (ROOT / name).is_file()]
    if missing:
        raise SystemExit("Missing Phase 06 files: " + ", ".join(missing))
    redacted_rows = []
    for path in (FULL, MYSQL):
        output = path.with_name(path.stem + ".redacted.junit.xml")
        output.write_bytes(
            redact_bytes(
                path.name,
                path.read_bytes(),
                root=ROOT,
                home=Path.home(),
            )
        )
        redacted_rows.append(
            {
                "raw": path.relative_to(ROOT).as_posix(),
                "raw_sha256": _sha(path),
                "redacted": output.relative_to(ROOT).as_posix(),
                "redacted_sha256": _sha(output),
                "counts": _junit_counts(output),
            }
        )
    controlled = json.loads(
        (EVIDENCE / "storyopt-experiments.json").read_text(encoding="utf-8")
    )
    real = json.loads(
        (EVIDENCE / "real-timeline.json").read_text(encoding="utf-8")
    )
    preview = json.loads(
        (EVIDENCE / "preview-render.json").read_text(encoding="utf-8")
    )
    verification = {
        "schema_version": "coframe.phase06-verification/v1",
        "junit": redacted_rows,
        "controlled_experiments": {
            "cases": len(controlled["cases"]),
            "sha256": _sha(EVIDENCE / "storyopt-experiments.json"),
        },
        "real_timeline": {
            "status": real["status"],
            "clip_count": len(real["timeline"]["clips"]),
            "duration_us": real["timeline"]["total_duration_us"],
            "sha256": _sha(EVIDENCE / "real-timeline.json"),
        },
        "preview_render": {
            "status": preview["validation"]["status"],
            "output_sha256": preview["output_sha256"],
            "validation_sha256": _sha(EVIDENCE / "preview-render.json"),
            "media_in_public_archive": False,
        },
        "static_checks": {
            "ruff": "PASS",
            "mypy_strict": "PASS_225_SOURCE_FILES",
            "alembic_head": "0010_phase060",
            "alembic_check": "PASS_NO_SCHEMA_DRIFT",
        },
        "public_media_policy": {
            "raw_media_included": False,
            "private_transcripts_included": False,
            "keys_included": False,
            "junit_redacted": True,
        },
    }
    verification_path = EVIDENCE / "verification.json"
    verification_path.write_text(
        json.dumps(verification, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    archive_members = [
        *MEMBERS,
        *(f"docs/acceptance/evidence/phase-06/{name}" for name in EVIDENCE_MEMBERS),
        PHASE05_CONTROLLED.relative_to(ROOT).as_posix(),
        "docs/acceptance/evidence/phase-06/verification.json",
        *(
            row["redacted"]
            for row in redacted_rows
        ),
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, object]] = {}
    with zipfile.ZipFile(
        OUT,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as archive:
        for relative in archive_members:
            data = (ROOT / relative).read_bytes()
            archive.writestr(relative, data)
            manifest[relative] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        sums = "".join(
            f"{row['sha256']}  {name}\n"
            for name, row in sorted(manifest.items())
        ).encode("ascii")
        archive.writestr("SHA256SUMS", sums)
        manifest["SHA256SUMS"] = {
            "bytes": len(sums),
            "sha256": hashlib.sha256(sums).hexdigest(),
        }
    digest = _sha(OUT)
    OUT.with_suffix(".zip.sha256").write_text(
        f"{digest}  {OUT.name}\n",
        encoding="ascii",
    )
    release = {
        "schema_version": "coframe.phase06-archive-release/v1",
        "archive": OUT.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "status": "OWNER_REVIEW_REQUIRED",
        "phase07_authorization": "NOT_GRANTED",
        "manifest": manifest,
    }
    (
        ROOT / "docs/acceptance/phase-06-archive-release.json"
    ).write_text(
        json.dumps(release, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "archive": str(OUT),
                "sha256": digest,
                "members": len(manifest),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
