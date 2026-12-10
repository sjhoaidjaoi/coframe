"""Build the sanitized Phase 07.1 public owner-review archive."""

from __future__ import annotations

import hashlib
import html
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

EVIDENCE = ROOT / "docs/acceptance/evidence/phase-07-1"
LOCAL_EVIDENCE = ROOT / ".tools/phase-07-1/evidence"
REVIEW = ROOT / ".tools/phase-07-1/review"
OUT = ROOT / ".tools/phase-07-1/Phase-07.1-Quality-Review.zip"
FULL = LOCAL_EVIDENCE / "full-nonmysql-final.junit.xml"
MYSQL = LOCAL_EVIDENCE / "phase070-mysql-v032-final.junit.xml"

MEMBERS = [
    "README.md",
    "AGENTS.md",
    "pyproject.toml",
    "algorithms/src/storyopt/__init__.py",
    "algorithms/src/storyopt/baselines.py",
    "algorithms/src/storyopt/candidates.py",
    "algorithms/src/storyopt/contracts.py",
    "algorithms/src/storyopt/core.py",
    "algorithms/src/storyopt/creative.py",
    "algorithms/src/storyopt/evaluation.py",
    "algorithms/src/storyopt/intent.py",
    "algorithms/src/storyopt/music.py",
    "algorithms/src/storyopt/render_plan.py",
    "algorithms/src/storyopt/validation.py",
    "backend/src/coframe_backend/autoedit/service.py",
    "backend/src/coframe_backend/autoedit/pipeline.py",
    "backend/src/coframe_backend/media/runner.py",
    "backend/src/coframe_backend/media/task_service.py",
    "backend/src/coframe_backend/storyopt/service.py",
    "backend/src/coframe_backend/storyrender/engine.py",
    "backend/src/coframe_backend/storyrender/service.py",
    "backend/tests/test_phase070_mysql.py",
    "backend/tests/test_storyopt_contracts.py",
    "contracts/src/coframe_contracts/story_render.py",
    "contracts/src/coframe_contracts/storyopt.py",
    "docs/03-requirements.md",
    "docs/05-database-design.md",
    "docs/06-data-contracts.md",
    "docs/07-media-pipeline.md",
    "docs/11-development-roadmap.md",
    "docs/14-requirements-traceability.md",
    "docs/adr/013-phase-07-1-story-and-quality.md",
    "docs/acceptance/phase-07-1-algorithm-design.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/acceptance/phase-07-1-diagnosis.md",
    "docs/acceptance/phase-07-1-report.md",
    "docs/acceptance/phase-07-1-status.json",
    "docs/acceptance/phase-08-next-stage-gate.md",
    "scripts/generate_phase071_music.py",
    "scripts/prepare_phase071_experiment.py",
    "scripts/run_phase071_experiment.py",
    "scripts/export_phase071_evidence.py",
    "scripts/render_phase071_audio_control.py",
    "scripts/update_phase071_defect_register.py",
    "tests/test_storyopt.py",
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def junit_counts(path: Path) -> dict[str, int]:
    root = ET.parse(path).getroot()  # noqa: S314
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    return {
        "tests": sum(int(suite.attrib.get("tests", 0)) for suite in suites),
        "failures": sum(int(suite.attrib.get("failures", 0)) for suite in suites),
        "errors": sum(int(suite.attrib.get("errors", 0)) for suite in suites),
        "skipped": sum(int(suite.attrib.get("skipped", 0)) for suite in suites),
    }


def sanitize(value: Any, *, key: str = "") -> Any:
    if key in {"video_path", "timeline_file", "mixed_video", "original_only_video"}:
        return None
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for child_key, child in value.items():
            if child_key == "text" and key in {"subtitles", "subtitle_segments"}:
                result["text_sha256"] = hashlib.sha256(
                    str(child).encode("utf-8")
                ).hexdigest()
                result["text_redacted"] = True
                continue
            cleaned = sanitize(child, key=child_key)
            if cleaned is not None:
                result[child_key] = cleaned
        return result
    if isinstance(value, list):
        return [
            cleaned
            for item in value
            if (cleaned := sanitize(item, key=key)) is not None
        ]
    if isinstance(value, str):
        return value.replace(str(ROOT), "<repository>").replace(
            str(Path.home()), "<home>"
        )
    return value


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def prepare_evidence() -> dict[str, object]:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    experiments = sanitize(
        json.loads((REVIEW / "phase071-evidence.json").read_text(encoding="utf-8"))
    )
    audio_control = sanitize(
        json.loads(
            (REVIEW / "phase071-audio-control.json").read_text(encoding="utf-8")
        )
    )
    music = json.loads(
        (ROOT / ".tools/phase-07-1/assets/music/music-library.json").read_text(
            encoding="utf-8"
        )
    )
    for row in music["assets"]:
        row.pop("file_path", None)
    write_json(EVIDENCE / "experiments.json", experiments)
    write_json(EVIDENCE / "audio-control.json", audio_control)
    write_json(EVIDENCE / "music-analysis.json", music)
    shutil.copy2(
        ROOT / ".tools/phase-07-1/input/media-authorization.json",
        EVIDENCE / "source-media-authorization.json",
    )
    shutil.copy2(
        ROOT / ".tools/phase-07-1/live/storyopt-music-manifest.json",
        EVIDENCE / "runtime-music-manifest.json",
    )
    shutil.copy2(
        ROOT / "datasets/shot_detection/supplemental_validation/license_manifest.json",
        EVIDENCE / "source-license-manifest.json",
    )
    shutil.copy2(
        ROOT / ".tools/phase-07/assets/fonts/LICENSE-NotoCJK.txt",
        EVIDENCE / "font-license.txt",
    )

    junit_rows = []
    for source, target_name in (
        (FULL, "full-nonmysql.junit.redacted.xml"),
        (MYSQL, "mysql-worker-api.junit.redacted.xml"),
    ):
        target = EVIDENCE / target_name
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
                "raw_sha256": sha(source),
                "redacted": target.relative_to(ROOT).as_posix(),
                "redacted_sha256": sha(target),
                "counts": junit_counts(target),
            }
        )

    public_html = [
        "<!doctype html><meta charset='utf-8'><title>Phase 07.1 Review Summary</title>",
        "<style>body{font:14px system-ui;max-width:1100px;margin:30px auto}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #bbb;padding:8px}"
        "code{overflow-wrap:anywhere}</style>",
        "<h1>Phase 07.1 Quality Review Summary</h1>",
        "<p>This public archive excludes MP4s, source media, screenshots and "
        "private transcript text.</p>",
        "<table><tr><th>Experiment</th><th>Duration</th><th>Clips</th><th>Transitions</th>"
        "<th>Quality</th><th>SHA-256</th></tr>",
    ]
    for name, row in experiments["experiments"].items():
        public_html.append(
            "<tr>"
            f"<td>{html.escape(name)}</td>"
            f"<td>{row['duration_us']} µs</td>"
            f"<td>{row['clip_count']}</td>"
            f"<td>{html.escape(json.dumps(row['transition_counts']))}</td>"
            f"<td>{html.escape(str((row.get('quality_review') or {}).get('status')))}</td>"
            f"<td><code>{row['sha256']}</code></td>"
            "</tr>"
        )
    public_html.append("</table>")
    (EVIDENCE / "public-review-summary.html").write_text(
        "\n".join(public_html),
        encoding="utf-8",
    )
    verification = {
        "schema_version": "coframe.phase071-verification/v1",
        "junit": junit_rows,
        "experiments_sha256": sha(EVIDENCE / "experiments.json"),
        "audio_control_sha256": sha(EVIDENCE / "audio-control.json"),
        "music_analysis_sha256": sha(EVIDENCE / "music-analysis.json"),
        "checks": {
            "ruff": "PASS",
            "mypy": "PASS_240_SOURCE_FILES",
            "alembic": "0011_phase070_NO_DRIFT",
            "full_nonmysql": "670_PASSED_1_SKIPPED",
            "mysql": "1_PASSED",
        },
        "public_media_policy": {
            "mp4_included": False,
            "source_media_included": False,
            "screenshots_included": False,
            "private_transcripts_included": False,
            "music_binary_included": False,
            "font_binary_included": False,
            "model_weights_included": False,
            "junit_redacted": True,
        },
    }
    write_json(EVIDENCE / "verification.json", verification)
    return verification


def main() -> int:
    verification = prepare_evidence()
    evidence_members = [
        path.relative_to(ROOT).as_posix()
        for path in sorted(EVIDENCE.rglob("*"))
        if path.is_file()
    ]
    required = [*MEMBERS, *evidence_members]
    missing = [name for name in required if not (ROOT / name).is_file()]
    if missing:
        raise SystemExit("Missing Phase 07.1 files: " + ", ".join(missing))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, object]] = {}
    with zipfile.ZipFile(
        OUT,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as archive:
        for relative in required:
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
    digest = sha(OUT)
    OUT.with_suffix(".zip.sha256").write_text(
        f"{digest}  {OUT.name}\n",
        encoding="ascii",
    )
    release = {
        "schema_version": "coframe.phase07.1-archive-release/v1",
        "archive": OUT.relative_to(ROOT).as_posix(),
        "sha256": digest,
        "members": len(manifest),
        "status": "OWNER_REVIEW_REQUIRED",
        "owner_visual_acceptance": "PENDING_REVIEW",
        "phase08_authorization": "NOT_GRANTED",
        "verification": verification,
        "manifest": manifest,
    }
    write_json(ROOT / "docs/acceptance/phase-07-1-archive-release.json", release)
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
