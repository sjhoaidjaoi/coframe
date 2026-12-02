"""Read-only local media catalog API."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from coframe_backend.config import ConfigurationError
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.derivatives import DerivativeService
from coframe_backend.media.errors import MediaError
from coframe_backend.media.repository import MediaRepository
from coframe_backend.media.storage import MediaStorage
from coframe_contracts.derivative import DerivativeRecord
from coframe_contracts.media import MediaAssetDetail, MediaListResponse

router = APIRouter(prefix="/api/v1/media", tags=["media"])


def _local_engine(request: Request) -> Engine:
    settings = request.app.state.settings
    if not settings.media_api_enabled or settings.app_env == "production":
        raise MediaError(
            code="MEDIA_API_DISABLED",
            message="Media API is disabled outside local development",
            status_code=403,
        )
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise MediaError(
            code="MEDIA_API_LOCAL_ONLY",
            message="Media API accepts loopback development requests only",
            status_code=403,
        )
    engine = request.app.state.engine
    if engine is None:
        try:
            engine = create_database_engine(settings)
        except (ConfigurationError, SQLAlchemyError, ValueError) as exc:
            raise MediaError(
                code="MEDIA_DATABASE_UNAVAILABLE",
                message="Media database configuration is unavailable",
                status_code=503,
            ) from exc
        request.app.state.engine = engine
        request.app.state.owns_engine = True
    return cast(Engine, engine)


@router.get("", response_model=MediaListResponse)
def list_media(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
) -> MediaListResponse:
    settings = request.app.state.settings
    engine = _local_engine(request)
    storage = MediaStorage(settings)
    factory = create_session_factory(engine)
    with factory() as session:
        repository = MediaRepository(session, storage)
        scope = repository.get_scope(settings.resolved_media_scope_code)
        if scope is None:
            return MediaListResponse(items=[], limit=limit, offset=offset, total=0)
        return repository.list_assets(scope.id, limit=limit, offset=offset)


@router.get("/{media_id}", response_model=MediaAssetDetail)
def get_media(request: Request, media_id: UUID) -> MediaAssetDetail:
    settings = request.app.state.settings
    engine = _local_engine(request)
    storage = MediaStorage(settings)
    factory = create_session_factory(engine)
    with factory() as session:
        repository = MediaRepository(session, storage)
        scope = repository.get_scope(settings.resolved_media_scope_code)
        detail = repository.get_asset_detail(scope.id, media_id) if scope is not None else None
    if detail is None:
        raise MediaError(
            code="MEDIA_NOT_FOUND",
            message="Media asset was not found",
            status_code=404,
        )
    return detail


def _derivatives(request: Request) -> DerivativeService:
    settings = request.app.state.settings
    engine = _local_engine(request)
    if settings.app_env != "development" and not settings.derivative_test_api_enabled:
        raise MediaError(
            code="DERIVATIVE_API_DISABLED", message="Derivative API is disabled", status_code=403
        )
    return DerivativeService(settings, engine)


@router.get("/{media_id}/derivatives", response_model=list[DerivativeRecord])
def list_derivatives(request: Request, media_id: UUID) -> list[dict[str, Any]]:
    return _derivatives(request).list(media_id)


@router.get("/{media_id}/derivatives/{derivative_id}", response_model=DerivativeRecord)
def derivative_metadata(request: Request, media_id: UUID, derivative_id: UUID) -> dict[str, Any]:
    result, _ = _derivatives(request).lookup(media_id, derivative_id)
    return result


@router.get("/{media_id}/derivatives/{derivative_id}/content")
def derivative_content(request: Request, media_id: UUID, derivative_id: UUID) -> FileResponse:
    result, path = _derivatives(request).lookup(media_id, derivative_id)
    return FileResponse(
        path,
        media_type="video/mp4" if result["kind"] == "proxy" else "image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )
