"""Build a reproducible candidate-file manifest without creating an archive."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _files() -> list[Path]:
    patterns = [
        "algorithms/src/coshot/**/*.py",
        "algorithms/src/coshot_explain/**/*.py",
        "algorithms/src/coshot_explain_v023/**/*.py",
        "algorithms/src/shot_baselines/**/*.py",
        "evaluation/src/coframe_evaluation/shot_dataset/**/*.py",
        "evaluation/src/coframe_evaluation/coshot*/**/*.py",
        "evaluation/configs/coshot/**/*.json",
        "evaluation/dependencies/*",
        "tests/test_coshot*.py",
        "tests/test_exact_matching.py",
        "tests/test_phase03124_scoring.py",
        "tests/test_gt_annotation.py",
        "tests/test_viewer_race.py",
        "tests/viewer_race.test.mjs",
        "tests/viewer_chromium_e2e.py",
        "docs/algorithms/phase-03/**/*.md",
        "docs/acceptance/phase-03-1-1-*-report.md",
        "docs/acceptance/phase-03-1-2-*.md",
        "docs/acceptance/phase-03-1-2-*.json",
        "docs/acceptance/phase-03-1-gt-01-*",
        "docs/acceptance/phase-03-1-next-stage-gate.md",
        "docs/acceptance/evidence/phase-03-1-gt-01/**/*",
        "scripts/measure_phase03124_perf01.py",
        "scripts/analyze_phase03124_*.py",
        "scripts/build_phase03124_*.py",
        "scripts/freeze_phase03124_config.py",
        "scripts/run_phase03124_*.py",
        "scripts/monitor_phase03124_device_trial.py",
        "scripts/diagnose_phase03124_*.py",
        "scripts/phase03124_audit.py",
        "scripts/phase03124_evidence_redaction.py",
        "scripts/build_phase031_gt01_archive_manifest.py",
        "AGENTS.md",
        "README.md",
        "pyproject.toml",
        "uv.lock",
        "infra/toolchains/ffmpeg.lock.json",
    ]
    selected: set[Path] = set()
    for pattern in patterns:
        selected.update(
            path
            for path in ROOT.glob(pattern)
            if path.is_file() and not path.name.startswith("archive-candidate-manifest")
        )
    return sorted(selected)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    files = _files()
    manifest = {
        "schema_version": "coframe.phase031-gt01-archive-candidate/v1",
        "created_at": "2026-12-06",
        "archive_created": False,
        "files": [
            {
                "path": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
            for path in files
        ],
        "total_files": len(files),
        "total_bytes": sum(path.stat().st_size for path in files),
        "must_exclude": [
            ".env and .env.test values",
            ".venv and package caches",
            ".git and generated pytest/cache directories",
            ".tools/phase-03-1-0-dataset/raw",
            ".tools/phase-03-1-0-dataset/annotations/blind_labels",
            "MySQL data directories",
            "private or unauthorized source media",
            "historical archive overwrite copies",
        ],
        "note": (
            "This is an archival candidate list only. It does not mark Phase 03.1 complete "
            "or create the archive."
        ),
    }
    args.output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(args.output), "files": len(files)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
