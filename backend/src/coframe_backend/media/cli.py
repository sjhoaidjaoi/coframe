"""Command-line entry points for authorized media import and read-only checks."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from coframe_backend.config import get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.errors import MediaError
from coframe_backend.media.manifest import (
    import_eligibility,
    load_manifest,
    resolve_manifest_path,
)
from coframe_backend.media.repository import MediaRepository
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import MediaStorage


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CoFrame local media tools")
    subcommands = parser.add_subparsers(dest="command", required=True)

    import_batch = subcommands.add_parser("import-batch", help="Import authorized manifest")
    import_batch.add_argument("--media-root", required=True, type=Path)
    import_batch.add_argument("--manifest", required=True, type=Path)
    import_batch.add_argument("--output", type=Path)

    import_one = subcommands.add_parser("import", help="Import one manifest entry")
    import_one.add_argument("--media-root", required=True, type=Path)
    import_one.add_argument("--manifest", required=True, type=Path)
    import_one.add_argument("--asset-id", required=True)

    list_command = subcommands.add_parser("list", help="List imported media")
    list_command.add_argument("--limit", type=int, default=50)
    list_command.add_argument("--offset", type=int, default=0)

    show = subcommands.add_parser("show", help="Show imported media metadata")
    show.add_argument("--media-id", required=True)

    check = subcommands.add_parser("check-consistency", help="Check DB/file consistency")
    check.add_argument("--output", type=Path)
    return parser


def _write_json(value: Any, output: Path | None = None) -> None:
    serialized = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    print(serialized)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(serialized + "\n", encoding="utf-8")


def _import_single(
    service: MediaImportService,
    media_root: Path,
    manifest_path: Path,
    asset_id: str,
) -> dict[str, object]:
    manifest, digest = load_manifest(manifest_path)
    entry = next((item for item in manifest.assets if item.id == asset_id), None)
    if entry is None:
        raise MediaError(code="MANIFEST_ASSET_NOT_FOUND", message="Asset ID is not in manifest")
    eligible, reason = import_eligibility(entry)
    if not eligible:
        raise MediaError(
            code=reason or "AUTHORIZATION_REJECTED",
            message="Asset is not authorized for internal import",
            status_code=403,
        )
    try:
        source_path = resolve_manifest_path(media_root, entry.path)
    except ValueError as exc:
        raise MediaError(
            code="MANIFEST_PATH_INVALID",
            message="Manifest asset path is invalid",
        ) from exc
    outcome = service.import_one(
        MediaImportRequest(
            source_path=source_path,
            sample_class=entry.sample_class,
            device_id=entry.device_id,
            original_status=entry.original_status,
            internal_use_authorized=entry.authorization.internal_use_authorized,
            photographer_authorization=entry.authorization.photographer_authorization,
            participant_consent=entry.authorization.participant_consent,
            derived_from=entry.derived_from,
            authorization_reference=f"{manifest.dataset_id}@{digest[:16]}:{entry.id}",
            retention_policy=entry.authorization.retention_policy,
        )
    )
    return {
        "asset_id": entry.id,
        "media_id": str(outcome.asset.id),
        "import_run_id": str(outcome.import_run_id),
        "deduplicated": outcome.deduplicated,
        "timings_ms": outcome.timings_ms,
    }


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    engine = create_database_engine(settings)
    storage = MediaStorage(settings)
    repository_factory = create_session_factory(engine)
    try:
        if args.command == "import-batch":
            service = MediaImportService(settings, engine, storage=storage)
            batch_result = service.import_manifest(args.manifest, args.media_root)
            _write_json(asdict(batch_result), args.output)
            return 0 if all(item.status != "FAILED" for item in batch_result.results) else 1

        if args.command == "import":
            service = MediaImportService(settings, engine, storage=storage)
            _write_json(_import_single(service, args.media_root, args.manifest, args.asset_id))
            return 0

        if args.command == "list":
            if not 1 <= args.limit <= 100 or args.offset < 0:
                raise MediaError(code="INVALID_PAGINATION", message="Invalid pagination parameters")
            with repository_factory() as session:
                repository = MediaRepository(session, storage)
                scope = repository.get_scope(settings.resolved_media_scope_code)
                if scope is None:
                    _write_json(
                        {"items": [], "limit": args.limit, "offset": args.offset, "total": 0}
                    )
                else:
                    list_result = repository.list_assets(scope.id, args.limit, args.offset)
                    _write_json(list_result.model_dump(mode="json"))
            return 0

        if args.command == "show":
            from uuid import UUID

            try:
                media_id = UUID(args.media_id)
            except ValueError as exc:
                raise MediaError(code="INVALID_MEDIA_ID", message="Media ID is invalid") from exc
            with repository_factory() as session:
                repository = MediaRepository(session, storage)
                scope = repository.get_scope(settings.resolved_media_scope_code)
                detail = (
                    repository.get_asset_detail(scope.id, media_id) if scope is not None else None
                )
            if detail is None:
                raise MediaError(
                    code="MEDIA_NOT_FOUND",
                    message="Media asset was not found",
                    status_code=404,
                )
            _write_json(detail.model_dump(mode="json"))
            return 0

        if args.command == "check-consistency":
            with repository_factory() as session:
                repository = MediaRepository(session, storage)
                scope = repository.get_scope(settings.resolved_media_scope_code)
                if scope is None:
                    report: dict[str, object] = {
                        "consistent": True,
                        "scope_exists": False,
                        "orphan_object_count": 0,
                    }
                else:
                    report = {
                        "scope_exists": True,
                        **repository.consistency_report(scope.id),
                    }
            _write_json(report, args.output)
            return 0 if report.get("consistent") else 1
    except MediaError as exc:
        _write_json(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                }
            }
        )
        return 1
    finally:
        engine.dispose()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
