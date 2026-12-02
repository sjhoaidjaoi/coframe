"""Synchronous local CLI for validated edit-plan execution and inspection."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.media.renders import RenderService


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "render"):
        command = sub.add_parser(name)
        command.add_argument("--plan", type=Path, required=True)
    clip = sub.add_parser("clip")
    clip.add_argument("--plan", type=Path, required=True)
    show = sub.add_parser("show")
    show.add_argument("render_id", type=UUID)
    mapping = sub.add_parser("mapping")
    mapping.add_argument("render_id", type=UUID)
    listing = sub.add_parser("list")
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--offset", type=int, default=0)
    sub.add_parser("check")
    args = parser.parse_args()
    settings = get_settings()
    engine = create_database_engine(settings)
    service = RenderService(settings, engine)
    try:
        result: object
        if args.command == "check":
            result = service.consistency()
        elif args.command == "list":
            if not 1 <= args.limit <= 100 or not 0 <= args.offset <= 1_000_000:
                parser.error("list bounds are invalid")
            result = service.list(args.limit, args.offset).model_dump(mode="json")
        elif args.command == "show":
            result = service.get(args.render_id)
        elif args.command == "mapping":
            result = service.mapping(args.render_id)
        else:
            plan = service.load_plan(args.plan)
            if args.command == "clip" and len(plan.clips) != 1:
                parser.error("clip requires a single-clip edit plan")
            result = service.validate(plan) if args.command == "validate" else service.create(plan)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if not isinstance(result, dict) or bool(result.get("consistent", True)) else 1
    except (MediaError, ValidationError) as exc:
        details = getattr(exc, "details", None)
        payload: dict[str, object] = {
            "error": exc.code if isinstance(exc, MediaError) else "EDIT_PLAN_INVALID"
        }
        if details is not None:
            payload["details"] = details
        print(json.dumps(payload, ensure_ascii=False))
        return 1
    except SQLAlchemyError:
        print(json.dumps({"error": "RENDER_DATABASE_UNAVAILABLE"}))
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
