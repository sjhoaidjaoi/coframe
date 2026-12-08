"""Export sanitized metadata for a real Phase 06 preview render."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import UUID

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import EditPlanRecord, RenderRun
from coframe_backend.db.session import create_session_factory

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--render-id", type=UUID, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs/acceptance/evidence/phase-06/preview-render.json",
    )
    args = parser.parse_args()
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        with create_session_factory(engine)() as session:
            row = session.get(RenderRun, args.render_id)
            if row is None:
                raise SystemExit("Render run not found")
            plan = session.get(EditPlanRecord, row.plan_record_id)
            if plan is None:
                raise SystemExit("Render plan record not found")
            document = {
                "schema_version": "coframe.phase06-preview-render/v1",
                "classification": "REAL_PUBLIC_ENGINEERING_DERIVATIVES",
                "render_id": str(row.id),
                "status": row.status,
                "plan_id": str(plan.plan_id),
                "plan_version": plan.plan_version,
                "plan_hash": row.plan_hash.hex(),
                "output_sha256": (
                    row.output_sha256.hex()
                    if row.output_sha256 is not None
                    else None
                ),
                "output_size_bytes": row.output_size_bytes,
                "validation": row.validation_json,
                "timings": row.timings_json,
                "limitations": [
                    "The preview uses hard cuts and source audio only.",
                    "Planned music, filters, subtitles and non-zero overlaps "
                    "remain Phase 07/11 rendering work.",
                    "The MP4 contains public engineering derivatives and is "
                    "retained locally rather than distributed in the public ZIP.",
                ],
            }
    finally:
        engine.dispose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
