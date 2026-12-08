"""Export a sanitized real StoryOpt timeline from one isolated MySQL run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import UUID

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import StoryOptRun
from coframe_backend.db.session import create_session_factory

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", type=UUID, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs/acceptance/evidence/phase-06/real-timeline.json",
    )
    args = parser.parse_args()
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        with create_session_factory(engine)() as session:
            run = session.get(StoryOptRun, args.run_id)
            if run is None:
                raise SystemExit("StoryOpt run not found")
            payload = dict(run.result_json)
    finally:
        engine.dispose()
    document = {
        "schema_version": "coframe.phase06-real-timeline-evidence/v1",
        "classification": "REAL_PUBLIC_ENGINEERING_DERIVATIVES",
        "run_id": str(args.run_id),
        "status": payload.get("status"),
        "timeline": payload.get("timeline"),
        "objective": payload.get("objective"),
        "constraints": payload.get("constraints", []),
        "unselected_candidates": payload.get(
            "unselected_candidates", []
        ),
        "warnings": payload.get("warnings", []),
        "validation_status": payload.get("validation_status"),
        "limitations": [
            "Public re-encoded derivatives do not represent independent phone captures.",
            "The timeline proves legal structural integration and authorization behavior.",
            "Music, filters, subtitles and non-zero transitions remain Phase 07/11 rendering work.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
