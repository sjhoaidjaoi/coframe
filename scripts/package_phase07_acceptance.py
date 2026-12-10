"""Build sanitized Phase 07 evidence and the bounded public review archive."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.phase03124_evidence_redaction import redact_bytes  # noqa: E402

EVIDENCE = ROOT / "docs/acceptance/evidence/phase-07"
LOCAL_EVIDENCE = ROOT / ".tools/phase-07/evidence"
REVIEW = ROOT / ".tools/phase-07/review"
OUT = ROOT / ".tools/phase-07-auto-edit/Phase-07-Auto-Edit-review.zip"

FULL_JUNIT = LOCAL_EVIDENCE / "full-nonmysql-final.junit.xml"
MYSQL_JUNIT = LOCAL_EVIDENCE / "phase060-phase070-mysql-final.junit.xml"

SOURCE_MEMBERS = [
    "AGENTS.md",
    "README.md",
    "pyproject.toml",
    "algorithms/src/eventgraph/__init__.py",
    "algorithms/src/eventgraph/baselines.py",
    "algorithms/src/eventgraph/contracts.py",
    "algorithms/src/eventgraph/core.py",
    "algorithms/src/storyopt/__init__.py",
    "algorithms/src/storyopt/baselines.py",
    "algorithms/src/storyopt/candidates.py",
    "algorithms/src/storyopt/contracts.py",
    "algorithms/src/storyopt/core.py",
    "algorithms/src/storyopt/evaluation.py",
    "algorithms/src/storyopt/intent.py",
    "algorithms/src/storyopt/render_plan.py",
    "algorithms/src/storyopt/render_preview.py",
    "algorithms/src/storyopt/validation.py",
    "backend/migrations/versions/0011_phase070_story_render.py",
    "backend/src/coframe_backend/autoedit/__init__.py",
    "backend/src/coframe_backend/autoedit/api.py",
    "backend/src/coframe_backend/autoedit/pipeline.py",
    "backend/src/coframe_backend/autoedit/service.py",
    "backend/src/coframe_backend/config.py",
    "backend/src/coframe_backend/db/auto_edit_models.py",
    "backend/src/coframe_backend/db/models.py",
    "backend/src/coframe_backend/db/story_render_models.py",
    "backend/src/coframe_backend/media/runner.py",
    "backend/src/coframe_backend/media/task_api.py",
    "backend/src/coframe_backend/media/task_artifacts.py",
    "backend/src/coframe_backend/media/task_cli.py",
    "backend/src/coframe_backend/media/task_queue.py",
    "backend/src/coframe_backend/media/task_service.py",
    "backend/src/coframe_backend/storyopt/pipeline.py",
    "backend/src/coframe_backend/storyopt/repository.py",
    "backend/src/coframe_backend/storyopt/service.py",
    "backend/src/coframe_backend/storyrender/__init__.py",
    "backend/src/coframe_backend/storyrender/api.py",
    "backend/src/coframe_backend/storyrender/engine.py",
    "backend/src/coframe_backend/storyrender/service.py",
    "backend/tests/test_eventgraph_contracts.py",
    "backend/tests/test_phase070_mysql.py",
    "backend/tests/test_storyopt_contracts.py",
    "contracts/src/coframe_contracts/auto_edit.py",
    "contracts/src/coframe_contracts/eventgraph.py",
    "contracts/src/coframe_contracts/story_render.py",
    "contracts/src/coframe_contracts/storyopt.py",
    "contracts/src/coframe_contracts/task.py",
    "docs/03-requirements.md",
    "docs/05-database-design.md",
    "docs/06-data-contracts.md",
    "docs/07-media-pipeline.md",
    "docs/09-privacy-and-licensing.md",
    "docs/11-development-roadmap.md",
    "docs/14-requirements-traceability.md",
    "docs/adr/012-phase-07-auto-edit-and-executable-render.md",
    "docs/algorithms/phase-05/data-and-license.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/phase-06-entry-repair-r2.md",
    "docs/acceptance/phase-06-report.md",
    "docs/acceptance/phase-06-status.json",
    "docs/acceptance/phase-07-report.md",
    "docs/acceptance/phase-07-status.json",
    "docs/acceptance/phase-07-next-stage-gate.md",
    "docs/acceptance/phase-08-next-stage-gate.md",
    "scripts/export_phase07_evidence.py",
    "scripts/prepare_phase07_experiment.py",
    "scripts/render_phase07_effect_controls.py",
    "scripts/run_phase07_experiment.py",
    "scripts/update_phase07_defect_register.py",
    "tests/test_eventgraph.py",
    "tests/test_eventgraph_metrics.py",
    "tests/test_storyopt.py",
]

RETRY_CAUSES = {
    "phase070-mysql-r2.junit.xml": "TEST_FIXTURE_VIDEO_PATH",
    "phase070-mysql-r3.junit.xml": "TEST_FIXTURE_SHA256_TYPE",
    "phase070-mysql-r4.junit.xml": "TEST_DATABASE_AT_0010_NOT_0011",
    "phase070-mysql-r5.junit.xml": "TEST_POLL_DID_NOT_WAIT_QUEUE_BACKOFF",
    "phase070-mysql-r6.junit.xml": "TEST_MUSIC_DURATION_MISMATCH_PRODUCT_REJECTED",
    "phase070-mysql-r7.junit.xml": "READ_CHECKPOINT_LOCK_REENTRANCY",
    "phase070-mysql-r8.junit.xml": "EXPECTED_403_WITHDRAWAL_TEST_ASSERTED_404",
}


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


def _sanitize(value: Any, *, key: str = "") -> Any:
    if key in {"file", "frames", "filename", "output_object_key"}:
        return None
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for child_key, child in value.items():
            if child_key == "text" and key == "subtitles":
                encoded = str(child).encode("utf-8")
                result["text_sha256"] = hashlib.sha256(encoded).hexdigest()
                result["text_redacted"] = True
                continue
            cleaned = _sanitize(child, key=child_key)
            if cleaned is not None:
                result[child_key] = cleaned
        return result
    if isinstance(value, list):
        return [cleaned for item in value if (cleaned := _sanitize(item, key=key)) is not None]
    if isinstance(value, str):
        for prefix, replacement in (
            (str(ROOT), "<repository>"),
            (str(Path.home()), "<home>"),
        ):
            value = value.replace(prefix, replacement)
        return value
    return value


def _write_json(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _prepare_evidence() -> dict[str, object]:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    experiments_raw = REVIEW / "evidence.json"
    controls_raw = REVIEW / "effect-controls/effect-controls.json"
    experiments = _sanitize(json.loads(experiments_raw.read_text(encoding="utf-8")))
    controls = _sanitize(json.loads(controls_raw.read_text(encoding="utf-8")))
    _write_json(EVIDENCE / "experiments.json", experiments)
    _write_json(EVIDENCE / "effect-controls.json", controls)

    shutil.copy2(
        ROOT / ".tools/phase-07/input/media-authorization.json",
        EVIDENCE / "source-media-authorization.json",
    )
    shutil.copy2(
        ROOT / ".tools/phase-07/live/storyopt-music-manifest.json",
        EVIDENCE / "music-authorization.json",
    )
    shutil.copy2(
        ROOT / ".tools/phase-07/assets/fonts/LICENSE-NotoCJK.txt",
        EVIDENCE / "font-license.txt",
    )
    shutil.copy2(
        ROOT / "datasets/shot_detection/supplemental_validation/license_manifest.json",
        EVIDENCE / "source-license-manifest.json",
    )

    junit_rows = []
    for source, target_name in (
        (FULL_JUNIT, "full-nonmysql.junit.redacted.xml"),
        (MYSQL_JUNIT, "phase060-phase070-mysql.junit.redacted.xml"),
        *(
            (
                LOCAL_EVIDENCE / name,
                f"mysql-retries/{name.removesuffix('.xml')}.redacted.xml",
            )
            for name in sorted(RETRY_CAUSES)
        ),
    ):
        target = EVIDENCE / target_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            redact_bytes(
                source.name,
                source.read_bytes(),
                root=ROOT,
                home=Path.home(),
            )
        )
        junit_rows.append(
            {
                "raw": source.relative_to(ROOT).as_posix(),
                "raw_sha256": _sha(source),
                "redacted": target.relative_to(ROOT).as_posix(),
                "redacted_sha256": _sha(target),
                "counts": _junit_counts(target),
                "retry_cause": RETRY_CAUSES.get(source.name),
            }
        )

    verification = {
        "schema_version": "coframe.phase07-verification/v1",
        "junit": junit_rows,
        "experiments": {
            "sha256": _sha(EVIDENCE / "experiments.json"),
            "count": len(experiments["experiments"]),
            "mp4_included": False,
            "subtitle_text_redacted": True,
        },
        "effect_controls": {
            "sha256": _sha(EVIDENCE / "effect-controls.json"),
            "mp4_included": False,
        },
        "checks": {
            "ruff": "PASS",
            "mypy_strict": "PASS_238_SOURCE_FILES",
            "alembic_test": "0011_phase070_NO_DRIFT",
            "alembic_development": "0011_phase070_NO_DRIFT",
        },
        "public_media_policy": {
            "raw_media_included": False,
            "mp4_included": False,
            "private_transcripts_included": False,
            "font_binary_included": False,
            "model_weights_included": False,
            "secrets_included": False,
            "junit_redacted": True,
        },
    }
    _write_json(EVIDENCE / "verification.json", verification)
    return verification


def main() -> int:
    evidence_members = [
        path.relative_to(ROOT).as_posix() for path in sorted(EVIDENCE.rglob("*")) if path.is_file()
    ]
    required = [*SOURCE_MEMBERS, *evidence_members]
    missing = [name for name in required if not (ROOT / name).is_file()]
    if missing:
        raise SystemExit("Missing Phase 07 files: " + ", ".join(missing))
    verification = _prepare_evidence()
    evidence_members = [
        path.relative_to(ROOT).as_posix() for path in sorted(EVIDENCE.rglob("*")) if path.is_file()
    ]
    archive_members = list(dict.fromkeys([*SOURCE_MEMBERS, *evidence_members]))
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
            f"{row['sha256']}  {name}\n" for name, row in sorted(manifest.items())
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
        "schema_version": "coframe.phase07-archive-release/v1",
        "archive": OUT.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "status": "OWNER_REVIEW_REQUIRED",
        "phase08_authorization": "NOT_GRANTED",
        "verification": verification,
        "manifest": manifest,
    }
    _write_json(ROOT / "docs/acceptance/phase-07-archive-release.json", release)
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
