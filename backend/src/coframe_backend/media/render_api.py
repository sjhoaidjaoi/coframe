"""Loopback-only read API for validated render artifacts and mappings."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse

from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.media.renders import RenderService
from coframe_contracts.edit import RenderListResponse, RenderResult

router = APIRouter(prefix="/api/v1/renders", tags=["renders"])


def _service(request: Request) -> RenderService:
    settings = request.app.state.settings
    engine = _local_engine(request)
    if settings.app_env != "development" and not settings.render_test_api_enabled:
        raise MediaError(
            code="RENDER_API_DISABLED",
            message="Render API is disabled",
            status_code=403,
        )
    return RenderService(settings, engine)


@router.get("", response_model=RenderListResponse)
def list_renders(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
) -> RenderListResponse:
    return _service(request).list(limit, offset)


@router.get("/{render_id}", response_model=RenderResult)
def get_render(request: Request, render_id: UUID) -> dict[str, Any]:
    return _service(request).get(render_id)


@router.get("/{render_id}/mapping")
def get_render_mapping(request: Request, render_id: UUID) -> list[dict[str, Any]]:
    return _service(request).mapping(render_id)


@router.get("/{render_id}/content")
def get_render_content(request: Request, render_id: UUID) -> FileResponse:
    _result, path = _service(request).content(render_id)
    return FileResponse(
        path,
        media_type="video/mp4",
        headers={"Cache-Control": "private, no-store"},
    )
