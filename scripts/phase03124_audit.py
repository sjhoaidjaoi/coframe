"""Record Phase 03.1.2.4 worktree and protected-evidence snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".tools/phase-03-1-2-4"


def _git(*args: str) -> bytes:
    return subprocess.check_output(  # noqa: S603
        [shutil.which("git") or "git", "--no-optional-locks", *args],
        cwd=ROOT,
    )


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _protected() -> list[Path]:
    paths = [
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/natural/AI-REVIEWED-reference.jsonl",
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/natural/PASS1/PASS1.jsonl",
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/natural/PASS2/PASS2.jsonl",
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/archive-verification.json",
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/review-status.json",
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/"
        "coframe-phase-03-1-2-3-r2-ai-review-complete-r4.zip",
        ROOT / ".tools/phase-03-1-2-3/ai-review-codex/coframe-phase-03-1-2-3-ai-review-partial.zip",
        ROOT / ".tools/phase-03-1-2-3/phase-03-1-2-3-acceptance.zip",
        ROOT / "evaluation/configs/coshot/frozen.json",
        ROOT / "evaluation/configs/coshot/competition-frozen.json",
        ROOT / "evaluation/configs/b1_grayscale_diff.yaml",
        ROOT / "evaluation/configs/b2_hsv_histogram.yaml",
        ROOT / "evaluation/configs/b3_pyscenedetect.yaml",
        ROOT / "evaluation/configs/b4_evidence_fusion.yaml",
        ROOT / ".tools/phase-03-1-0-dataset/annotations/annotation_schema.json",
    ]
    paths.extend(sorted((ROOT / "algorithms/src/coshot_explain").glob("*.py")))
    paths.extend(sorted((ROOT / ".tools/phase-03-1-2-1/public-final").glob("*")))
    paths.extend(sorted((ROOT / ".tools/phase-03-1-2-2/public-new").glob("*")))
    paths.extend(
        sorted((ROOT / ".tools/phase-03-1-2-3/ai-review-codex-r2/natural").glob("PASS*/seal.json"))
    )
    return [path for path in paths if path.is_file()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label", choices=("start", "end"))
    parser.add_argument(
        "--suffix",
        help="Optional filename suffix, for example r4, without changing earlier snapshots.",
    )
    args = parser.parse_args()
    if args.suffix is not None and not args.suffix.replace("-", "").isalnum():
        parser.error("--suffix must be alphanumeric with optional hyphens")
    OUT.mkdir(parents=True, exist_ok=True)
    status = _git("status", "--porcelain=v1", "-z", "--untracked-files=all")
    files = [row for row in status.split(b"\0") if row]
    protected = _protected()
    payload = {
        "schema_version": "coframe.phase03124-worktree/v1",
        "label": args.label,
        "git_head": _git("rev-parse", "HEAD").decode().strip(),
        "git_index_sha256": hashlib.sha256(_git("ls-files", "--stage", "-z")).hexdigest(),
        "git_status_sha256": hashlib.sha256(status).hexdigest(),
        "git_status_entries": len(files),
        "git_status": [row.decode("utf-8", errors="replace") for row in files],
        "protected": {
            path.relative_to(ROOT).as_posix(): {
                "sha256": _sha(path),
                "bytes": path.stat().st_size,
            }
            for path in sorted(protected)
        },
        "allowed_change_scopes": [
            "algorithms/src/coshot_explain_v023/",
            "evaluation/src/coframe_evaluation/coshot_phase03124/",
            "evaluation/configs/coshot/phase03124-*",
            "tests/test_coshot_phase03124_*",
            "scripts/*phase03124*",
            "docs/algorithms/phase-03/coshot-03-1-2-4-*",
            "docs/acceptance/phase-03-1-2-4-report.md",
            ".tools/phase-03-1-2-4/",
        ],
    }
    suffix = f"-{args.suffix}" if args.suffix else ""
    target = OUT / f"{args.label}-worktree{suffix}.json"
    if target.exists():
        raise FileExistsError(target)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps({"label": args.label, "status_entries": len(files), "protected": len(protected)})
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
