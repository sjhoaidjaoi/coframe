"""Synchronous local entry point for derivative generation and inspection."""

import argparse
import json
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.media.derivatives import DerivativeService
from coframe_backend.media.errors import MediaError
from coframe_contracts.derivative import DerivativeProfile


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("thumbnail", "proxy", "list", "check"):
        command = sub.add_parser(name)
        if name != "check":
            command.add_argument("media_id", type=UUID)
        if name in ("thumbnail", "proxy"):
            command.add_argument(
                "--long-edge", type=int, default=480 if name == "thumbnail" else 640
            )
            command.add_argument("--quality", type=int, default=3 if name == "thumbnail" else 23)
            command.add_argument("--threads", type=int, default=2)
            command.add_argument("--max-pixels", type=int, default=1920 * 1080)
        if name == "thumbnail":
            command.add_argument("--time-us", type=int, nargs="+")
    args = parser.parse_args()
    settings = get_settings()
    engine = create_database_engine(settings)
    service = DerivativeService(settings, engine)
    try:
        if args.command == "check":
            report = service.consistency()
            print(json.dumps(report))
            return 0 if report["consistent"] else 1
        if args.command == "list":
            print(json.dumps(service.list(args.media_id)))
        else:
            times = getattr(args, "time_us", None) or [None]
            if len(times) > 100:
                parser.error("At most 100 time points per request")
            profiles = [
                DerivativeProfile(
                    kind=args.command,
                    long_edge=args.long_edge,
                    quality=args.quality,
                    threads=args.threads,
                    time_us=t,
                    max_pixels=args.max_pixels,
                )
                for t in times
            ]
            print(json.dumps([service.create(args.media_id, p) for p in profiles]))
        return 0
    except (MediaError, ValidationError) as exc:
        print(
            json.dumps(
                {"error": exc.code if isinstance(exc, MediaError) else "INVALID_DERIVATIVE_PROFILE"}
            )
        )
        return 1
    except SQLAlchemyError:
        print(json.dumps({"error": "DERIVATIVE_DATABASE_UNAVAILABLE"}))
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
